"""Durable transfer checkpoints shared by folder backups and legacy TAR archives."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat
import tarfile
import tempfile
import time


BLOCK = 1024 * 1024
INTERVAL = 128 * BLOCK


@contextmanager
def stay_awake():
    """Request system availability on this worker only. Allow display sleep."""
    previous = 0
    if os.name == 'nt':
        import ctypes
        set_state = ctypes.windll.kernel32.SetThreadExecutionState
        previous = set_state(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    try:
        yield
    finally:
        if previous:
            set_state(previous)


@contextmanager
def exclusive(root):
    """OS releases the byte lock even if the worker is killed."""
    lockfile=root/'.backup.lock'
    if root.is_symlink() or root.is_junction() or lockfile.is_symlink() or lockfile.is_junction():
        raise ValueError('备份目录或写锁指向链接。')
    with lockfile.open('a+b') as lock:
        if os.fstat(lock.fileno()).st_nlink!=1:
            raise ValueError('备份写锁包含硬链接。')
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('目标目录已有备份任务或无法加锁，请勿同时运行两个备份。') from exc
        yield


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf8')


def replace(path, raw):
    # A power loss leaves either the old or new record, never a partial JSON.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('断点文件类型异常。')
    return info.st_size


@dataclass
class Point:
    folder: Path
    rows: list
    number: int
    plan_hash: str
    count: int = 0
    digest: str = ''
    ready: bool = False

    @property
    def path(self):
        return self.folder/f'pack-{self.number:06}.tar'

    @property
    def credit(self):
        size = sum(r[1] for r in self.rows)
        # Exclude TAR overhead and a possible partial block from space credit.
        return size if self.ready else min(size, max(0, self.count - len(self.rows)*4096 - BLOCK))

    @classmethod
    def create(cls, root, rows, number, device, previous):
        folder = Path(tempfile.mkdtemp(dir=root, prefix='.resume-'))
        raw = encode(dict(version=1, rows=rows, number=number, device=device, previous=previous))
        replace(folder/'batch.json', raw)
        return cls(folder, rows, number, hashlib.sha256(raw).hexdigest())


def find(root, delta, number, device, previous):
    """Pin an interrupted batch even if new photos sort before its first row."""
    if not delta or not root.is_dir():
        return None
    current = {r[0]: r for r in delta}
    best = None
    newest = -1
    for folder in root.glob('.resume-*'):
        try:
            if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
                continue
            regular(folder/'batch.json')
            regular(folder/'progress.json')
            raw = (folder/'batch.json').read_bytes()
            plan = json.loads(raw)
            if (plan['version'], plan['device'], plan['number'], plan['previous']) != (
                    1, device, number, previous):
                continue
            rows = plan['rows']
            if (not rows or not all(current.get(r[0]) == r for r in rows)
                    or len({r[0] for r in rows}) != len(rows)):
                continue
            mark = json.loads((folder/'progress.json').read_bytes())
            if mark['plan'] != hashlib.sha256(raw).hexdigest():
                continue
            point = Point(folder, rows, number, mark['plan'], mark['count'], mark['sha256'], mark['ready'])
            modified = (folder/'progress.json').stat().st_mtime_ns
            if (type(point.count) is int and 512 <= point.count <= regular(point.path)
                    and type(point.ready) is bool and isinstance(point.digest, str)
                    and modified > newest):
                best = point
                newest = modified
        except (OSError, ValueError, IndexError, KeyError, TypeError, RecursionError):
            continue  # Unknown or incomplete state is never a published backup.
    return best


def check_open(file,point):
    # A checkpoint may have been exchanged since the scan. Validate the handle
    # immediately before a destructive operation, not just its former pathname.
    folder=point.folder
    st=os.fstat(file.fileno())
    if (folder.is_symlink() or folder.is_junction() or point.path.is_symlink()
            or not stat.S_ISREG(st.st_mode) or st.st_nlink!=1
            or st.st_size<point.count or not os.path.samestat(st,point.path.lstat())):
        raise ValueError('断点文件已替换、存在链接或长度异常，请重新检查。')


def boundary(file, point):
    """Find a TAR member boundary or a whole MiB within its payload.

    A partial header (including GNU long names) is fetched again with that file.
    Never extract paths from the archive or use them to form phone commands.
    """
    end = 0
    index = 0
    try:
        file.seek(0)
        with tarfile.open(fileobj=file, mode='r:', encoding='utf8') as tar:
            for item in tar:
                if item.offset_data > point.count or index == len(point.rows):
                    break
                name, size, stamp = point.rows[index]
                if not (item.isfile() and item.name == name and item.size == size
                        and item.mtime == int(str(stamp).split('.')[0])):
                    raise ValueError('断点内容与清单不一致，请重新传输本包。')
                if tar.offset > point.count:
                    offset = (point.count - item.offset_data) // BLOCK * BLOCK
                    if offset:
                        return item.offset_data + offset, index, offset
                    break
                end = tar.offset
                index += 1
                if end + 512 > point.count:
                    break
    except (tarfile.ReadError, EOFError):
        pass
    return end, index, 0


class Writer:
    """Sync data before publishing a checkpoint. Never credit an unflushed tail."""
    def __init__(self, file, point, notify):
        self.file, self.point, self.notify = file, point, notify
        self.digest = hashlib.sha256()
        self.count = 0
        self.last_sync = time.monotonic()
        self.failed = False

    def save(self, ready=False):
        if self.failed:
            raise OSError('备份盘写入失败，保留上一个已保存断点。')
        self.failed = True
        self.file.flush()
        os.fsync(self.file.fileno())
        digest = self.digest.hexdigest()
        replace(self.point.folder/'progress.json', encode(dict(
            plan=self.point.plan_hash, count=self.count, sha256=digest, ready=ready)))
        self.point.count, self.point.digest, self.point.ready = self.count, digest, ready
        self.last_sync = time.monotonic()
        self.failed = False
        self.notify('saved', count=self.count)

    def write(self, data):
        self.notify('incoming', size=len(data))
        self.failed = True
        if self.file.write(data) != len(data):
            raise OSError('备份盘写入不完整。')
        self.count += len(data)
        self.digest.update(data)
        self.failed = False
        if self.count - self.point.count >= INTERVAL or time.monotonic() - self.last_sync >= 15:
            self.save()
        return len(data)

    def recover(self):
        p = self.point
        self.notify('phase', label='核验本地断点', size=p.count, stage='resume')
        cut, index, offset = boundary(self.file, p)
        self.file.seek(0)
        done = 0
        digest = self.digest
        for limit in (cut, p.count):
            while done < limit:
                data = self.file.read(min(BLOCK, limit-done))
                if not data:
                    raise ValueError('断点文件不完整，请重新传输本包。')
                digest.update(data)
                done += len(data)
                self.notify('bytes', count=done)
            # Retain the hash at the exact append boundary. Only the copy
            # includes bytes past the boundary which will be fetched again.
            if limit == cut:
                digest = self.digest.copy()
        if digest.hexdigest() != p.digest:
            raise ValueError('断点 SHA-256 不符，已停止。请先检查备份盘，再选择重新传输本包。')
        self.count = cut
        # Publish a shorter, valid boundary before overwriting a partial header.
        if cut != p.count:
            self.save()
        self.file.seek(cut)
        check_open(self.file,p)
        self.file.truncate()
        return index, offset
