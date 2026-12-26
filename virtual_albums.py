"""User collections of immutable media references, kept outside backup storage."""
import base64
from collections import Counter
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import stat
import sqlite3
import tempfile

import backup as b
import destinations
import folder_store as fs
import gallery


def token():
    return secrets.token_hex(16)


def title(value):
    b.check(isinstance(value, str), '请填写相册名称。')
    value = value.strip()
    b.check(0 < len(value) <= 80 and '/' not in value and '\\' not in value,
            '相册名称应为 1 到 80 个字符，不能包含路径。')
    fs.validate(value)
    return value


def selection(encoded, count):
    """A bit per gallery row keeps even large multi-page selections small."""
    b.check(isinstance(encoded, str), '请选择照片或视频。')
    bits = base64.b64decode(encoded, validate=True)
    b.check(len(bits) <= (count + 7) // 8, '选择范围已过期。')
    rows = [8*i+k for i, byte in enumerate(bits) if byte for k in range(8) if byte & (1 << k)]
    b.check(not rows or rows[-1] < count, '选择范围已过期。')
    return rows


@contextmanager
def database(path, write=False):
    b.check(write or path.is_file(), '相册索引不存在，请刷新后重试。')
    b.check(not path.is_symlink() and not path.is_junction()
            and (not path.exists() or path.stat().st_nlink == 1)
            and not path.resolve().is_relative_to((b.ROOT / fs.LIVE).resolve())
            and not path.resolve().is_relative_to((b.ROOT / fs.BIN).resolve()),
            '相册索引必须位于独立的本地文件，不能链接到备份原件。')
    try:
        with closing(sqlite3.connect(path, timeout=3)) as db, db:
            db.execute('PRAGMA foreign_keys=ON')
            if write:
                db.execute('BEGIN IMMEDIATE')
                db.execute('''CREATE TABLE IF NOT EXISTS album(
                    id TEXT PRIMARY KEY, scope TEXT NOT NULL, title TEXT NOT NULL,
                    folded TEXT NOT NULL, token TEXT NOT NULL, UNIQUE(scope,folded))''')
                db.execute('''CREATE TABLE IF NOT EXISTS member(
                    id INTEGER PRIMARY KEY, album TEXT NOT NULL REFERENCES album(id) ON DELETE CASCADE,
                    path TEXT NOT NULL, size INTEGER NOT NULL, digest TEXT NOT NULL,
                    UNIQUE(album,path,digest))''')
            else:
                db.execute('BEGIN')
            yield db
    except sqlite3.IntegrityError as exc:
        raise ValueError('已有同名相册，请换一个名称。') from exc
    except sqlite3.Error as exc:
        raise ValueError('无法读写我的相册索引，请检查 .local/albums.sqlite3 和可用空间。') from exc


def scope(volume, device,root=None):
    root=root or b.ROOT
    relative = str(root.relative_to(root.anchor)).casefold()
    return hashlib.sha256(f'{volume}\0{relative}\0{device}'.encode()).hexdigest()


class MemberCheck:
    """Verify library references without repeatedly walking the same ancestors.

    One instance per read transaction. Only metadata is inspected here. Opening,
    exporting and verifying originals still use fresh path and volume checks.
    """
    def __init__(self):
        self.checked = set()
        self.parents = {}
        self.parts = set()

    def available(self, entry):
        name, size, _, modified = entry
        try:
            fs.validate(name,self.parts)
            folder, _, leaf = name.rpartition('/')
            if folder not in self.parents:
                prefix=fs.LIVE+'/'+folder if folder else fs.LIVE
                self.parents[folder]=destinations.native(fs.safe(prefix))
            # lstat is required for link count (not supplied by Windows scandir).
            info=(self.parents[folder]/leaf).lstat()
            return (stat.S_ISREG(info.st_mode) and info.st_nlink==1
                    and not getattr(info,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    and info.st_size==size and info.st_mtime_ns==modified)
        except (OSError,ValueError):
            return False


def initialize(path, report, volume, *, defer=False):
    report['_volume'] = volume
    report['_scope'] = scope(volume, report['_device'])
    report['_unavailable'] = set()
    report['collections'] = []
    if defer or not report['_device'] or not path.exists():
        return
    b.notify('phase', label='检查我的相册引用')
    with database(path) as db:
        report['collections'] = read_all(db, report, inspected=MemberCheck())
    destinations.check(b.ROOT, volume)


def resolve(db, report, key, inspected=None):
    entries = report['entries']
    if '_by_name' not in report:
        report['_by_name'] = {row[0]: i for i, row in enumerate(entries)}
        unique = {}
        for i, (_, size, digest, _) in enumerate(entries):
            pair = (size, digest)
            unique[pair] = i if pair not in unique else None
        report['_unique'] = unique
    members = db.execute('SELECT id,path,size,digest FROM member WHERE album=? ORDER BY id',
                         (key,)).fetchall()
    counts = Counter((size, digest) for _, _, size, digest in members)
    matched, missing = {}, []
    for member, name, size, digest in members:
        i = report['_by_name'].get(name)
        # Follow a rename only if neither side has an ambiguous match.
        if i is None and counts[size, digest] == 1:
            i = report['_unique'].get((size, digest))
        if i is not None and entries[i][1:3] == (size, digest):
            if inspected is not None and i not in inspected.checked:
                inspected.checked.add(i)
                b.notify('checkpoint')
                if not inspected.available(entries[i]):
                    report['_unavailable'].add(i)
            if i not in report['_unavailable']:
                matched[i] = member
                continue
        missing.append([member, name, size])
    return matched, missing


def read_all(db, report, inspected=None):
    result = []
    for key, name, revision in db.execute(
            'SELECT id,title,token FROM album WHERE scope=? ORDER BY rowid', (report['_scope'],)):
        matched, missing = resolve(db, report, key, inspected)
        result.append(dict(id=key, title=name, token=revision, rows=list(matched), missing=missing,
                           size=sum(report['entries'][i][1] for i in matched)))
    return result


def current(db, report, data):
    key = data.get('collection')
    b.check(isinstance(key, str), '请选择相册。')
    row = db.execute('SELECT title,token FROM album WHERE id=? AND scope=?',
                     (key, report['_scope'])).fetchone()
    b.check(row and row[1] == data.get('token'), '相册已变化，请刷新后重试。')
    return key, row[0]


def edit(path, report, data):
    action = data.get('action')
    entries = report['entries']
    b.check(report['_device'], '请先选择已建立索引的备份。')
    b.check(action in ('create', 'rename', 'delete', 'add', 'remove', 'forget'), '未知相册操作。')
    path.parent.mkdir(parents=True, exist_ok=True)
    with database(path, write=True) as db:
        changed = 0
        if action == 'create':
            key, name = token(), title(data.get('title'))
            db.execute('INSERT INTO album VALUES(?,?,?,?,?)',
                       (key, report['_scope'], name, name.casefold(), token()))
        else:
            key, _ = current(db, report, data)
            db.execute('UPDATE album SET token=? WHERE id=?', (token(), key))
        if action == 'rename':
            name = title(data.get('title'))
            db.execute('UPDATE album SET title=?,folded=? WHERE id=?', (name, name.casefold(), key))
        elif action == 'delete':
            db.execute('DELETE FROM album WHERE id=?', (key,))
        else:
            matched, missing = resolve(db, report, key)
            rows = selection(data.get('selection', ''), len(entries))
            if action == 'forget':
                member = data.get('member')
                b.check(type(member) is int and any(r[0] == member for r in missing),
                        '失效引用已变化，请刷新。')
                db.execute('DELETE FROM member WHERE album=? AND id=?', (key, member))
                changed = 1
            elif action == 'remove':
                b.check(rows and all(i in matched for i in rows), '请选择相册内的项目。')
                db.executemany('DELETE FROM member WHERE album=? AND id=?',
                               ((key, matched[i]) for i in rows))
                changed = len(rows)
            else:
                b.check(rows or action == 'create', '请选择照片或视频。')
                b.check(not report['_unavailable'].intersection(rows), '有原件不可用，请刷新后核对。')
                before = db.total_changes
                db.executemany('INSERT INTO member(album,path,size,digest) VALUES(?,?,?,?) '
                               'ON CONFLICT(album,path,digest) DO NOTHING',
                               ((key, *entries[i][:3]) for i in rows if i not in matched))
                changed = db.total_changes - before
        collections = read_all(db, report)
        if 'studio' in report:
            import studio
            studio.save(path,report,db,studio.read(db,report['_scope']))
    report['collections'] = collections
    return dict(collections=collections, id=key, changed=changed)


def destination(parent, volume):
    b.check(isinstance(volume, str), '请重新检查目标磁盘。')
    destinations.check(parent, volume)
    normalized = destinations.backup_root(parent, fs.LIVE, fs.BIN)
    b.check(normalized == parent and not parent.resolve().is_relative_to(b.ROOT.resolve()),
            '请在当前备份之外选择导出位置。')
    for folder in (parent, *parent.parents):
        b.check(not any((folder / marker).exists() for marker in
                        (fs.INDEX, fs.JOURNAL, '.migration.json', '.index-history')),
                '请勿将相册导出到备份库内。')


def output_names(entries, tree):
    used, counters = set(), {}
    for name, *_ in entries:
        fs.validate(name)
        filename = name if tree else name.rsplit('/', 1)[-1]
        candidate = filename
        folded = filename.casefold()
        n = counters.get(folded, 1)
        while candidate.casefold() in used:
            n += 1
            stem, ext = os.path.splitext(filename)
            candidate = f'{stem} ({n}){ext}'
        counters[folded] = n
        used.add(candidate.casefold())
        yield candidate, candidate != filename


def plan(path, report, data):
    parent = destinations.parse(data.get('path'))
    volume = data.get('volume')
    destination(parent, volume)
    with database(path) as db:
        key, name = current(db, report, data)
        matched, missing = resolve(db, report, key)
    b.check(not missing, f'相册有 {len(missing)} 个原件不可用，请先检查失效引用。')
    b.check(matched, '空相册无法导出。')
    name = title(name)
    final, n = parent / name, 1
    while os.path.lexists(final):
        n += 1
        final = parent / f'{name} ({n})'
    tree = data.get('tree') is True
    entries = [report['entries'][i] for i in matched]
    import studio
    extra=studio.companions(report,entries) if data.get('companions') is True else []
    entries.extend(extra)
    names = list(output_names(entries, tree))
    total = sum(e[1] for e in entries)
    videos = sum(report['kinds'][i] == '视频' for i in matched)
    free = shutil.disk_usage(parent.anchor).free
    b.check(total <= free, '目标磁盘剩余空间不足，请选择其他位置。')
    return dict(id=token(), album=report['id'], collection=key, token=data['token'],
                path=str(final), volume=volume, tree=tree, title=name, free=free,
                count=len(entries), attachments=len(extra), attached=[e[0] for e in extra], videos=videos, size=total, renamed=sum(r for _, r in names),
                _entries=entries, _names=names)


def check_source(path, report, preview):
    destinations.check(b.ROOT, report['_volume'])
    b.check(not fs.safe(fs.JOURNAL).exists(), '备份库有未完成的任务，请先恢复。')
    state = fs.load()
    b.check(state['device'] == report['_device'] and state['revision'] == report['_revision'],
            '备份清单已变化，请刷新相册。')
    with database(path) as db:
        current(db, report, preview)


def copy_hash(source, done, out=None):
    digest = hashlib.sha256()
    with source.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            if out is not None:
                out.write(chunk)
            done += len(chunk)
            b.notify('bytes', count=done)
    return digest.hexdigest()


def export(path, report, preview):
    """Only publish a new folder after every original and its copy verify."""
    final = Path(preview['path'])
    parent, volume = final.parent, preview['volume']
    check_source(path, report, preview)
    destination(parent, volume)
    b.check(not os.path.lexists(final), '导出目录已被占用，请重新预览。')
    b.check(preview['size'] <= shutil.disk_usage(parent.anchor).free, '目标磁盘剩余空间不足。')
    parent.mkdir(parents=True, exist_ok=True)
    destination(parent, volume)
    staging = Path(tempfile.mkdtemp(dir=parent, prefix='.pending-album-'))
    identity = staging.stat()
    try:
        done = 0
        b.notify('phase', label='复制并回读校验相册原件', size=preview['size'] * 2)
        for entry, (relative, _) in zip(preview['_entries'], preview['_names'], strict=True):
            name, size, digest, modified = entry
            b.notify('checkpoint')
            try:
                b.check(os.path.samestat(identity, staging.lstat()), '导出临时目录已变化。')
                source = gallery.photo_path(entry)
                target = fs.safe(relative, staging)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as out:
                    b.check(copy_hash(source, done, out) == digest, '原件 SHA-256 与备份记录不符。')
                    out.flush()
                    os.fsync(out.fileno())
                gallery.photo_path(entry)
                done += size
                b.check(copy_hash(target, done) == digest, '副本回读校验失败。')
                os.utime(target, ns=(target.stat().st_atime_ns, modified))
                done += size
            except (OSError, ValueError) as exc:
                raise ValueError(f'未完成导出，文件 {name} · {exc}') from exc
        check_source(path, report, preview)
        destination(parent, volume)
        b.check(os.path.samestat(identity, staging.stat()) and not os.path.lexists(final),
                '目标位置已变化，请重新预览。')
        b.notify('checkpoint')
        staging.rename(final)
        return final
    finally:
        # Never remove a replacement directory after a disk disconnect or path swap.
        if staging.exists():
            destinations.check(staging, volume)
            if os.path.samestat(identity, staging.stat()):
                shutil.rmtree(destinations.native(staging))
