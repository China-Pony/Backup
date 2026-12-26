"""图形版共享的手机连接、媒体扫描、流式传输与归档校验。"""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import contextmanager

from adb_stream import BinaryShell
import resume
import android_compat as compat
from contextlib import closing

HERE = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
BASE = Path(r'F:\手机备份')
OLD = BASE / '小米14Pro-20261215'
ROOT = Path.home() / 'Pictures' / 'AndroidBackup'
for previous in (OLD,BASE/'小米14Pro'):
    if (previous/'plan.json').is_file() or (previous/'.folder-index.json').is_file():
        ROOT=previous
        break
if getattr(sys, 'frozen', False):
    ROOT = Path.home() / 'Pictures' / 'AndroidBackup'
ROOTS = 'DCIM Pictures Movies Download MIUI/Gallery/cloud/owner Tencent/MicroMsg/WeiXin Android/media'
OTHER = ('Download/', 'Android/media/')
MEDIA = set('jpg jpeg jpe heif heic avif png apng webp gif bmp tif tiff dng raw arw cr2 cr3 nef raf rw2 jxl mp4 m4v mov mkv avi webm flv 3gp 3gpp 3g2 ts mts m2ts mpeg mpg wmv vob asf rmvb insv 360 xmp aae'.split())
TAR = 'cd /sdcard && toybox tar -cf - --null -T -'
GB = 10**9
ADB = None
SERIAL = None
WIRELESS = None
CAPS = {}
ROOT_MEDIA = '.'


def features():
    return CAPS.get(SERIAL,dict.fromkeys(compat.FEATURES,True) | {'prune':False})


def covers(root,name):
    if root==ROOT_MEDIA:
        return '/' not in name and Path(name).suffix[1:].lower() in MEDIA
    return name.startswith(root+'/')

PART_LIMIT = 8 * GB
QUIET = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def notify(event, **data):
    """Optional synchronous UI hook. Only one backup worker runs at a time."""


def adb_path():
    portable = HERE/'platform-tools'/'adb.exe'
    return str(portable) if portable.is_file() else shutil.which('adb.exe')


def tool(args, data=None, timeout=None):
    with subprocess.Popen(args, stdin=subprocess.PIPE if data else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=QUIET) as p:
        try:
            notify('child', process=p)
            out, err = p.communicate(data, timeout=timeout)
        finally:
            if p.poll() is None:
                p.kill()
            notify('child', process=None)
        check(p.returncode == 0, err.decode(errors='replace').strip()[-800:] or '手机命令未完成。')
        return out


def check(ok, why):
    if not ok:
        raise ValueError(why)


def shell(command):
    return [ADB, '-s', SERIAL, 'shell', '-T', command]


@contextmanager
def binary_stream(command, data):
    with BinaryShell(SERIAL, command, data) as stream:
        try:
            notify('child', process=stream)
            yield stream
        finally:
            notify('child', process=None)


def binary_result(command, data):
    with binary_stream(command, data) as src:
        return b''.join(iter(lambda: src.read(256*1024), b''))


def connect():
    global ADB, SERIAL
    ADB = adb_path()
    check(ADB, '未找到 adb.exe，请将 Google 官方 platform-tools 文件夹放在脚本旁。')
    try:
        SERIAL = WIRELESS or tool([ADB, '-d', 'get-serialno'], timeout=30).decode().strip()
        check(SERIAL and SERIAL != 'unknown', '未找到手机。')
        check(tool([ADB, '-s', SERIAL, 'get-state'], timeout=15).strip() == b'device',
              '手机未就绪。')
    except ValueError as exc:
        raise ValueError('请只连接一部手机，解锁并授权 USB 调试后重试。' + str(exc)) from exc
    identity=SERIAL
    if WIRELESS:
        identity=tool(shell('getprop ro.serialno'),timeout=12).decode().strip()
        check(re.fullmatch(r'[a-zA-Z0-9_.-]{4,128}',identity) and identity.lower()!='unknown',
              '无线连接无法确认硬件序列号，请改用 USB。')
    return hashlib.sha256(identity.encode()).hexdigest()


def valid_folder(value):
    return (isinstance(value, str) and 0 < len(value) <= 2048 and '\0' not in value and
            '\\' not in value and all(x not in ('', '.', '..') for x in value.split('/')))


def normalize_roots(roots):
    check(isinstance(roots, list) and 0 < len(roots) <= 128 and all(r==ROOT_MEDIA or valid_folder(r) for r in roots),
          '请选 1 至 128 个手机内部存储目录。')
    selected = []
    for folder in sorted(set(roots)):
        if not any(folder.startswith(parent + '/') for parent in selected):
            selected.append(folder)
    return selected


def folders(parent=''):
    check(parent == '' or valid_folder(parent), '无效目录。')
    arg = shlex.quote('./' + parent)
    find='toybox find' if features()['scan'] else 'find'
    data = binary_result(f'cd /sdcard && cd {arg} && {find} . -mindepth 1 -maxdepth 1 -type d -print0', b'')
    result = []
    for raw in data.split(b'\0'):
        if raw:
            leaf = raw.decode().removeprefix('./')
            if valid_folder(leaf) and '/' not in leaf and leaf != '.thumbnails':
                result.append(parent + '/' + leaf if parent else leaf)
    return sorted(result, key=str.casefold)


class Inventory(list):
    """A successful scan distinguishes an empty directory from an absent one."""
    def __init__(self, rows=(), directories=()):
        super().__init__(rows)
        self.directories = set(directories)


def included(name, all_files):
    return ('.thumbnails' not in name.split('/') and
            (all_files or not name.startswith(OTHER) or Path(name).suffix.lower()[1:] in MEDIA))


def inventory(roots=None, all_files=False):
    roots = normalize_roots(ROOTS.split() if roots is None else roots)
    caps=features()
    compat.require(caps)
    directories=[x for x in roots if x!=ROOT_MEDIA]
    args = ' '.join(shlex.quote('./' + x) for x in directories)
    # Separate metadata and -print0 work even for names containing spaces/newlines.
    cmd = ("cd /sdcard || exit 1; set --; for d in " + args +
           """; do if [ -d "$d" ]; then [ -r "$d" ] && [ -x "$d" ] || exit 2; """
           """set -- "$@" "$d"; fi; done; [ "$#" -gt 0 ] && """
           """toybox find "$@" -type d -printf 'D ' -print0 -o -type f -printf '%s %T@ ' -print0""")
    start = time.monotonic()
    if not caps['scan']:
        cmd=cmd.split('toybox find')[0]+compat.fallback_find('"$@"')
    elif caps.get('prune'):
        # Already excluded by included() for every policy. Avoid asking Android
        # to stat, format and transmit thousands of system-generated thumbnails.
        cmd=cmd.replace('toybox find "$@" -type d','toybox find "$@" -name .thumbnails -prune -o -type d')
    data = binary_result(cmd, b'') if directories else b''
    check(not directories or data.endswith(b'\0'),'未收到完整目录清单，已停止。')
    if ROOT_MEDIA in roots:
        query=("toybox find . -maxdepth 1 -type f -printf '%s %T@ ' -print0"
               if caps['scan'] else compat.fallback_find('.',True))
        direct=binary_result('cd /sdcard && '+query,b'')
        check(not direct or direct.endswith(b'\0'),'根目录清单不完整。')
        loose=bytearray()
        for raw in direct.split(b'\0'):
            if not raw:
                continue
            _,_,path=raw.decode().split(' ',2)
            path=path.removeprefix('./')
            check(valid_folder(path) and '/' not in path,'根目录清单异常。')
            if covers(ROOT_MEDIA,path):
                loose.extend(raw+b'\0')
        data+=loose
        if not data:
            return Inventory()
    print(f'手机扫描并返回文件清单耗时 {time.monotonic()-start:.1f} 秒')
    check(data.endswith(b'\0'), '未收到完整清单，请检查 USB 授权及手机的 toybox find。')
    rows = Inventory()
    prefixes = tuple(root + '/' for root in directories)
    for record in data[:-1].split(b'\0'):
        text = record.decode()
        if text.startswith('D '):
            name = text[2:].removeprefix('./')
            check(valid_folder(name) and (name in roots or name.startswith(prefixes)), '目录路径异常。')
            if '.thumbnails' not in name.split('/'):
                rows.directories.add(name)
            continue
        size, stamp, name = text.split(' ', 2)
        name = name.removeprefix('./')
        check((name.startswith(prefixes) or ROOT_MEDIA in roots and covers(ROOT_MEDIA,name)) and
              valid_folder(name) and size.isdigit() and re.fullmatch(r'-?\d+(?:\.\d+)?',stamp) and
              '..' not in name.split('/') and '\\' not in name, '路径异常，停止。')
        if included(name, all_files):
            # Keep the whole timestamp from Toybox, including fractions of seconds.
            rows.append([name, int(size), stamp])
    check(rows or rows.directories, '未找到可读的媒体目录。')
    rows.sort()
    # Adjacent paths after sorting avoid a second full-size hash set.
    check(all(rows[i-1][0]!=rows[i][0] for i in range(1,len(rows))), '手机清单有重复路径，已停止。')
    for root in roots:
        selected = [r for r in rows if covers(root,r[0])]
        print(root, len(selected), '个', round(total(selected)/GB, 3), 'GB')
    print('合计', len(rows), '个', round(total(rows)/GB, 3), 'GB')
    return rows


def total(rows):
    return sum(r[1] for r in rows)


def groups(rows, limit=8*GB):
    batch, size = [], 0
    for row in rows:
        if batch and size + row[1] > limit:
            yield batch
            batch, size = [], 0
        batch.append(row)
        size += row[1]
    if batch:
        yield batch


class ArchiveReader:
    """One sequential pass through the incoming stream, with optional output."""
    def __init__(self, src, dst):
        self.src = src
        self.dst = dst
        self.journal = isinstance(dst, resume.Writer)
        self.digest = dst.digest if self.journal else hashlib.sha256()
        self.count = 0
        self.tail = b''
        self.reported = 0

    def read(self, n):
        block = self.src.read(n)
        if block:
            if self.dst is not None:
                self.dst.write(block)
            if not self.journal:
                self.digest.update(block)
            self.count += len(block)
            self.tail = (self.tail + block[-1024:])[-1024:]
            if time.monotonic() - self.reported >= .25:
                self.reported = time.monotonic()
                notify('bytes', count=self.dst.count if self.journal else self.count)
        return block


def inspect(src, rows, dst=None, legacy=False, restore=None, hashes=None, unpack=None):
    stream = ArchiveReader(src, dst)
    expected = {name: (size, stamp) for name, size, stamp in rows}
    check(len(expected) == len(rows), '清单存在重复路径。')
    with tarfile.open(fileobj=stream, mode='r|', bufsize=256*1024, encoding='utf-8') as t:
        for item in t:
            meta = expected.pop(item.name, None)
            check(item.isfile() and meta and meta[0] == item.size, '归档路径或大小不符：' + item.name)
            if not legacy:
                check(int(item.mtime) == int(str(meta[1]).split('.')[0]),
                      '文件时间与扫描结果不同，请等文件写完后重试：' + item.name)
            if unpack is not None:
                with t.extractfile(item) as source:
                    unpack(item.name, source, *meta)
            elif hashes is not None:
                with t.extractfile(item) as source:
                    hashes[item.name] = hashlib.file_digest(source, 'sha256').hexdigest()
            elif restore and item.name == restore[0]:
                with t.extractfile(item) as source:
                    shutil.copyfileobj(source, restore[1], 512*1024)
        end = t.offset
    while stream.read(1024*1024):
        pass
    check(not expected, f'归档缺少 {len(expected)} 个文件。')
    check(stream.count >= end + 1024 and stream.count % 512 == 0 and stream.tail == bytes(1024),
          'TAR 结尾不完整。')
    return stream.digest.hexdigest()


def transfer(rows, output=None, local=False):
    paths = b''.join(r[0].encode() + b'\0' for r in rows)
    start = time.monotonic()
    compat.require(features(),writing=True)
    if not features()['tar']:
        with closing(compat.CompatibleTar(rows,binary_stream)) as stream:
            digest=inspect(stream,rows,output)
    elif local:
        binary_result(TAR + ' >/dev/null', paths)
    else:
        with binary_stream(TAR, paths) as stream:
            digest = inspect(stream, rows, output)
    sec = max(time.monotonic()-start, 1e-6)
    print(f'{sec:.1f} 秒，{total(rows)/1e6/sec:.1f} MB/s，{len(rows)/sec:.1f} 文件/秒')
    notify('rate', speed=total(rows)/sec)
    if not local:
        return digest


def probe(rows):
    sample = [r for r in rows if Path(r[0]).suffix.lower() in
              ('.jpg','.jpeg','.heic','.png','.webp','.avif') and 0 < r[1] <= 25*10**6]
    check(sample, '没有合适的照片样本。')
    sample = next(groups(sample[:1000], 600*10**6))
    print('同一批照片', len(sample), '个', round(total(sample)/1e6, 1), 'MB')
    print('① 手机本地读和打包，丢弃输出')
    notify('phase', label='测试手机读取', size=0)
    transfer(sample, local=True)
    print('② 手机读和打包，经 USB 到电脑内存，丢弃输出')
    notify('phase', label='测试 USB 传输', size=total(sample))
    transfer(sample)
    print('③ 同一批照片写入所选备份盘临时文件，测试后自动移除')
    room(sample)
    start = time.monotonic()
    notify('phase', label='测试硬盘写入', size=total(sample))
    parent = next(p for p in (ROOT, *ROOT.parents) if p.is_dir())
    with tempfile.TemporaryFile(dir=parent) as f:
        transfer(sample, f)
        f.flush()
        os.fsync(f.fileno())
        elapsed = max(time.monotonic()-start, 1e-6)
        notify('rate', speed=total(sample)/elapsed, sample=(total(sample), len(sample), elapsed))
        print(f'含刷盘均速 {total(sample)/1e6/(time.monotonic()-start):.1f} MB/s')
    print(f'含刷盘和清单检查共 {time.monotonic()-start:.1f} 秒。缓存会影响重复测试。')


def space_warning(size, count, free):
    need = size + count*4096 + 10*GB
    if free < need:
        return f'空间不足，含 10 GB 预留需 {need/GB:.2f} GB，可用 {free/GB:.2f} GB。'
    return ''


def room(rows, credit=0):
    warning = space_warning(max(0, total(rows)-credit), len(rows), shutil.disk_usage(ROOT.anchor).free)
    check(not warning, warning)


def catalog(root=None):
    """Read compact local manifests only. Never infer success from a .tar alone."""
    root = ROOT if root is None else root
    records = []
    if not root.exists():
        return records
    plan = root/'plan.json'
    if plan.is_file():
        rows = json.loads(plan.read_text(encoding='utf8'))
        for i, batch in enumerate(groups(rows), 1):
            path = root/f'photos-{i:04}.tar'
            note = path.with_suffix('.json')
            if not path.exists() and not note.exists():
                continue  # The old plan may include batches that never ran.
            check(note.is_file(), f'旧包缺清单：{path}')
            meta = json.loads(note.read_text(encoding='utf8'))
            records.append((path, dict(meta, rows=batch, legacy=True)))
    else:
        check(not any(root.glob('photos-*.tar')), '发现旧版归档但缺少 plan.json，请先恢复旧清单。')
    folders = sorted(p for p in root.iterdir() if re.fullmatch(r'pack-\d{6}', p.name))
    previous = None
    for number, folder in enumerate(folders, 1):
        check(folder.name == f'pack-{number:06}', '备份包编号不连续，请检查是否移动了部分备份。')
        raw = (folder/'manifest.json').read_bytes()
        check(hashlib.sha256(raw).hexdigest() == (folder/'manifest.sha256').read_text().strip(),
              f'清单损坏：{folder}')
        meta = json.loads(raw)
        check(meta['format'] == 2 and meta['number'] == number and meta['rows']
              and meta['previous'] == previous, f'备份包顺序或清单异常：{folder}')
        previous = hashlib.sha256(raw).hexdigest()
        meta['id'] = previous
        records.append((folder/f'{folder.name}.tar', meta))
    for path, meta in records:
        check(path.is_file() and path.stat().st_size == meta['bytes'], f'归档缺失或大小异常：{path}')
    for pending in list(root.glob('.pending-*')) + list(root.glob('*.partial')):
        print('未完成的临时文件不计入备份，请核对：', pending)
    return records


def difference(rows, records):
    # An absent phone path never removes a PC version.
    latest = {}
    for _, meta in records:
        for name, size, stamp in meta['rows']:
            latest[name] = (size, stamp)
    delta = []
    new = 0
    for row in rows:
        name, size, stamp = row
        old = latest.get(name)
        if old is None:
            new += 1
        elif old[0] == size:
            # Version 1 saved only whole seconds.
            if old[1] == stamp or (isinstance(old[1], int) and
                                  old[1] == int(str(stamp).split('.')[0])):
                continue
        delta.append(row)
    return delta, new


def changes(rows, records):
    delta, new = difference(rows, records)
    print(f'新增 {new} 个，修改 {len(delta)-new} 个，跳过 {len(rows)-len(delta)} 个。')
    print(f'本次待传 {len(delta)} 个，{total(delta):,} 字节（{total(delta)/GB:.3f} GB）。')
    return delta


def original_hashes(batch):
    if not features()['hash']:
        compat.require(features(),writing=True)
        return list(compat.hashes(batch,binary_stream))
    names = b''.join(b'./' + row[0].encode() + b'\0' for row in batch)
    data = binary_result('cd /sdcard && toybox xargs -0 -n 64 toybox sha256sum -b', names)
    remote = data.decode('ascii').splitlines()
    check(len(remote) == len(batch), '手机未返回完整原件校验值。')
    check(all(re.fullmatch('[0-9a-f]{64}', h.strip()) for h in remote), '原件校验值异常。')
    return [h.strip() for h in remote]


def compare_originals(batch, hashes):
    notify('phase', label='手机端逐个核对原件', stage='phone', size=0)
    for (name, _, _), digest in zip(batch, original_hashes(batch)):
        check(hashes[name] == digest, '手机原件与归档不一致，请重新扫描：' + name)


def continue_file(row, offset, out):
    """Fetch only the missing part of a large TAR member, then align to 512."""
    name, size, _ = row
    check(0 < offset <= size and offset % resume.BLOCK == 0, '无效视频断点。')
    if not features()['seek']:
        for data in compat.chunks(row,binary_stream,offset):
            out.write(data)
            notify('bytes',count=out.count)
        out.write(bytes(-size % 512))
        return
    command = ('cd /sdcard && toybox dd if=' + shlex.quote('./' + name)
               + f' bs={resume.BLOCK} skip={offset // resume.BLOCK}')
    remaining = size - offset
    with binary_stream(command, b'') as src:
        while remaining:
            data = src.read(min(resume.BLOCK, remaining))
            check(data, '续传时源文件变短，请重新扫描。')
            out.write(data)
            remaining -= len(data)
            notify('bytes', count=out.count)
        check(not src.read(1), '续传时源文件变长，请重新扫描。')
    out.write(bytes(-size % 512))


def fill_archive(point, continuing, index, count):
    batch = point.rows
    if continuing:
        check(not point.folder.is_junction() and not point.folder.is_symlink(), '断点目录已变化。')
        resume.regular(point.path)
    if point.ready:
        # commit() will read the whole archive and compare every original.
        check(resume.regular(point.path) == point.count, '已接收的归档大小异常，停止续传。')
        return
    with point.path.open('r+b' if continuing else 'x+b') as file:
        if continuing:
            resume.check_open(file,point)
        out = resume.Writer(file, point, notify)
        start, offset = out.recover() if continuing else (0, 0)
        notify('phase', label=('续传 ' if continuing else '写入 ') + point.path.stem,
               stage='write', size=total(batch), index=index, count=count, offset=out.count)
        try:
            if offset:
                continue_file(batch[start], offset, out)
                start += 1
            if start < len(batch):
                transfer(batch[start:], out)
            else:
                out.write(bytes(1024))
            out.save(ready=True)
        except BaseException:
            # Includes a user pause and Ctrl+C. A failed disk write must never
            # advance the last known durable offset or be retried in this block.
            if not out.failed and out.count > point.count:
                out.save()
            raise


def commit(batch, number, device, previous, verify_new, strict=False, *,
           point=None, index=1, count=1):
    target = ROOT/f'pack-{number:06}'
    check(not target.exists(), f'备份包已存在，请勿同时运行两次：{target}')
    continuing = point is not None
    if not point:
        point = resume.Point.create(ROOT, batch, number, device, previous)
    fill_archive(point, continuing, index, count)
    # A resumed archive is always checked end-to-end against the phone,
    # including files that were already complete at the time of interruption.
    strict = strict or continuing
    verify_new = verify_new or strict
    meta = dict(format=2, number=number, previous=previous, device=device,
                created=datetime.now().astimezone().isoformat(timespec='seconds'),
                sha256=point.digest, bytes=point.count, rows=batch, checked=verify_new)
    if verify_new:
        hashes = {} if strict else None
        verify([(point.path, meta)], hashes)
        if strict:
            compare_originals(batch, hashes)
            meta['originals_checked'] = True
    raw = resume.encode(meta)
    token = hashlib.sha256(raw).hexdigest()
    resume.replace(point.folder/'manifest.json', raw)
    resume.replace(point.folder/'manifest.sha256', token.encode('ascii'))
    notify('checkpoint')
    point.folder.rename(target)
    # An interrupted cleanup leaves harmless metadata in the published folder.
    for name in ('batch.json', 'progress.json'):
        try:
            (target/name).unlink()
        except OSError:
            pass
    return token


def verify(records, hashes=None):
    check(records, '未找到已完成的备份。')
    for index, (path, meta) in enumerate(records, 1):
        print('回读校验', path.name, flush=True)
        notify('phase', label='校验 ' + path.stem, stage='hash' if hashes is not None else 'read',
               size=meta['bytes'], index=index, count=len(records))
        with path.open('rb') as f:
            digest = inspect(f, meta['rows'], legacy=meta.get('legacy', False), hashes=hashes)
        check(digest == meta['sha256'], f'归档 SHA-256 不符：{path}')
    print(f'{len(records)} 个归档回读校验通过。')


def partial_info(point):
    if point:
        return dict(size=total(point.rows), files=len(point.rows), saved=point.count,
                    ready=point.ready, credit=point.credit)


def batches_for(delta, records, device, fresh=False):
    last = records[-1][1] if records else {}
    point = None if fresh else resume.find(
        ROOT, delta, last.get('number', 0)+1, device, last.get('id'))
    if not point:
        return list(groups(delta, PART_LIMIT)), None
    pinned = {r[0] for r in point.rows}
    rest = (r for r in delta if r[0] not in pinned)
    return [point.rows, *groups(rest, PART_LIMIT)], point


def run(rows, device, preview=False, verify_new=False, strict=False, fresh=False):
    if preview:
        return run_plan(rows, device, preview, verify_new, strict, fresh)
    ROOT.mkdir(parents=True, exist_ok=True)
    with resume.exclusive(ROOT), resume.stay_awake():
        return run_plan(rows, device, preview, verify_new, strict, fresh)


def run_plan(rows, device, preview, verify_new, strict, fresh):
    records = catalog()
    check(all(meta.get('device', device) == device for _, meta in records),
          '已连接的手机与归档记录不同，停止以免混入其他设备。')
    delta = changes(rows, records)
    if not delta:
        print('没有要传的新文件，已有归档保持不变。')
        return
    batches, point = batches_for(delta, records, device, fresh)
    credit = point.credit if point else 0
    room(delta, credit)
    plan = [(total(batch), len(batch)) for batch in batches]
    mode = 'original' if strict else 'disk' if verify_new else 'fast'
    notify('plan', batches=plan, mode=mode, resume_bytes=point.count if point else 0,
           ready=bool(point and point.ready))
    if point:
        print(f'可续传，已保存 {point.count:,} 字节。续传包将核对手机原件。')
    if preview:
        return
    last = records[-1][1] if records else {}
    number = last.get('number', 0)
    previous = last.get('id')
    for i, batch in enumerate(batches, 1):
        room(batch, credit if i == 1 else 0)
        number += 1
        print(f'本次第 {i}/{len(batches)} 包，pack-{number:06}，{len(batch)} 个文件', flush=True)
        previous = commit(batch, number, device, previous, verify_new or strict, strict,
                          point=point if i == 1 else None, index=i, count=len(batches))
    print('已完成。请保留手机原件。')


def lookup(records, keyword):
    check(records, '未找到已完成的备份。')
    hits = 0
    for path, meta in reversed(records):
        for name, size, stamp in meta['rows']:
            if keyword.casefold() in name.casefold():
                hits += 1
                print(meta.get('created', '旧版'), path.relative_to(ROOT), name, f'{size:,} 字节')
    print('共找到', hits, '个版本，按归档从新到旧排列。')
