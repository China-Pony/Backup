"""Phone-relative files for the desktop UI. TAR is only a resumable transport."""
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import stat
import tempfile
import time

import backup as b
import resume
import reuse
import policies
import destinations

LIVE = '当前备份'
BIN = '回收区'
INDEX = '.folder-index.json'
JOURNAL = '.folder-transaction.json'


_BAD_SEGMENT = re.compile(r'[<>:"|?*\x00-\x1f]')


def validate(name, checked=None):
    # Only repeated segments in this pass are cached. Filesystem checks are never cached here.
    b.check(b.valid_folder(name), '备份路径无效。')
    for part in name.split('/'):
        if checked is not None and part in checked:
            continue
        # A Unicode scalar takes at most two UTF-16 code units.
        if len(part)>127:
            b.check(destinations.units(part)<=255, '文件或目录名超过 Windows 的单段长度限制，请先改名：'+name)
        reserved = (os.path.isreserved(part) if hasattr(os.path, 'isreserved')
                    else PureWindowsPath(part).is_reserved())
        if reserved or part.endswith((' ', '.')) or _BAD_SEGMENT.search(part):
            raise ValueError('Windows 无法原样保存该名称，请先在手机上改名：' + name)
        if checked is not None and len(checked)<1024:
            checked.add(part)


def safe(name, root=None):
    """All destinations are under the dedicated root, without reparse hops."""
    validate(name)
    path = b.ROOT if root is None else root
    if destinations.units(path/name) >= 240:
        path = destinations.native(path)
    b.check(not path.is_symlink() and not path.is_junction(), '备份根目录不能是链接。')
    for part in name.split('/'):
        path = path / part
        b.check(not path.is_symlink() and not path.is_junction(), '备份路径包含链接：' + name)
    return path


def live(name):
    return safe(LIVE + '/' + name)


def envelope(obj):
    return resume.encode(dict(data=obj, sha256=hashlib.sha256(resume.encode(obj)).hexdigest()))


def read(path):
    return decode(path.read_bytes())


def decode(payload):
    raw = json.loads(payload)
    b.check(hashlib.sha256(resume.encode(raw['data'])).hexdigest() == raw['sha256'],
            '文件夹备份清单损坏，已停止以保护现有文件。')
    return raw['data']


def manifest(payload):
    if payload is None:
        return dict(version=1, device=None, seq=0, revision='', files={}, directories=[], groups={})
    data = decode(payload)
    b.check(data['version'] == 1 and data['device'], '无法识别文件夹备份清单。')
    return data


def load(root=None):
    path = safe(INDEX, root)
    return manifest(path.read_bytes() if path.exists() else None)


def parents(names):
    result = set()
    for name in names:
        while '/' in name:
            name = name.rsplit('/', 1)[0]
            result.add(name)
    return result


def directories(rows):
    folders = set(getattr(rows, 'directories', ()))
    return folders | parents(folders) | parents(row[0] for row in rows)


def fingerprint(path, *, identity=False):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return None
    b.check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, '有同名目录、链接或硬链接，已停止：' + path.name)
    result=[s.st_size, s.st_mtime_ns]
    if identity:
        result.append(s.st_ino)
    return result


def file_hash(path, out=None):
    sha = hashlib.sha256()
    with path.open('rb') as f:
        while data := f.read(1024*1024):
            sha.update(data)
            if out is not None:
                out.write(data)
            b.notify('checkpoint')
    return sha.hexdigest()


def records(root=None, state=None):
    """Group current originals by the operation that last imported them."""
    root = b.ROOT if root is None else root
    state = load(root) if state is None else state
    groups = {}
    checked = set()
    for name, (size, stamp, digest, _, group) in state['files'].items():
        validate(name,checked)
        if group not in groups:
            groups[group] = dict(state['groups'][group], rows=[], hashes={}, bytes=0,
                                 native=True, device=state['device'])
        meta = groups[group]
        meta['rows'].append([name, size, stamp])
        meta['hashes'][name] = digest
        meta['bytes'] += size
    result = []
    for group, meta in sorted(groups.items()):
        meta['sha256'] = hashlib.sha256(resume.encode(meta['hashes'])).hexdigest()
        result.append((root/LIVE/('原图批次 ' + group), meta))
    return result


def verify(meta, index=1, count=1):
    done = 0
    b.notify('phase', label='校验当前备份文件', size=meta['bytes'], index=index, count=count)
    for name, size, _ in meta['rows']:
        b.check(file_hash(live(name)) == meta['hashes'][name], '文件 SHA-256 不符：' + name)
        done += size
        b.notify('bytes', count=done)


def local_tree(root=None):
    files, dirs = {}, set()
    base = destinations.native(safe(LIVE,root))
    if not base.exists():
        return files, dirs
    b.check(base.is_dir(), '当前备份路径不是目录。')
    def visit(folder, prefix):
        with os.scandir(folder) as entries:
            for ent in entries:
                name = prefix + ent.name
                # On Windows the directory enumeration already contains the attributes,
                # size and timestamp. Calling is_junction for every photo reopens it.
                if os.name=='nt':
                    info=ent.stat(follow_symlinks=False)
                    if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        b.check(not ent.is_symlink() and not ent.is_junction(), '当前备份包含链接：' + name)
                else:
                    b.check(not ent.is_symlink(), '当前备份包含链接：' + name)
                if ent.is_dir(follow_symlinks=False):
                    dirs.add(name)
                    visit(folder/ent.name, name + '/')
                else:
                    s = ent.stat(follow_symlinks=False)
                    files[name] = [s.st_size, s.st_mtime_ns]
        b.notify('checkpoint')
    visit(base, '')
    return files, dirs


class Plan:
    def __init__(self, rows, device, roots, all_files, mode, fresh=False, *, checked=None, force=False, rules=None, verify_all=False, partial_scan=False):
        b.check(not partial_scan or mode=='append','快速增量只允许只增不删。')
        self.partial_scan=partial_scan
        self.verify_all=verify_all
        self.volume=destinations.volume(b.ROOT)
        self.rules=rules
        self.repair = force
        self.state = state = load()
        self.device = device
        self.mode = mode
        self.rows = rows
        self.roots = roots
        self.all_files = all_files
        b.check(state['device'] in (None, device), '当前备份属于另一部手机。')
        self.local, existing_dirs = local_tree()
        self.dirs = directories(rows)
        self.new_dirs = self.dirs - existing_dirs
        phone = {r[0]: r for r in rows}
        managed = state['files']
        mirror = mode == 'mirror'
        known_dirs = set(state['directories'])
        aliases = {}
        checked_parts=set()
        for name in set(phone) | self.dirs | set(self.local) | existing_dirs:
            validate(name,checked_parts)
            b.check(aliases.setdefault(name.casefold(), name) == name,
                    '存在 Windows 无法区分大小写的路径：' + name)
        b.check(not (set(phone) & existing_dirs or self.dirs & self.local.keys()),
                '手机和电脑存在文件与目录重名，请先核对当前备份。')
        prefixes = tuple(root + '/' for root in roots)
        def in_scope(name):
            size=managed.get(name,self.local.get(name,[0]))[0]
            return ((name.startswith(prefixes) or b.ROOT_MEDIA in roots and b.covers(b.ROOT_MEDIA,name)) and b.included(name, all_files)
                    and name not in getattr(rows,'ignored',()) and not policies.excluded(rules,name,size))
        if mirror:
            for root in roots:
                if not policies.excluded(rules,root) and root not in self.dirs and (root in known_dirs or any(
                        n.startswith(root + '/') for n in managed)):
                    raise ValueError('所选目录不可用，已停止镜像。请核对权限或恢复目录：' + root)
        for name in self.local.keys() - managed.keys():
            b.check(name not in phone and not (mirror and in_scope(name)),
                    '当前备份内有未托管文件，请先移到其他位置：' + name)
        absent = set() if partial_scan else {n for n in managed if n not in phone and in_scope(n)}
        self.absent = sorted(absent & self.local.keys())
        self.missing = sorted(absent - self.local.keys())
        self.remove = sorted(absent) if mirror else []
        self.prune = []
        if mirror:
            # A filtered-out file (e.g. Download/doc.txt) keeps its ancestors.
            retained = parents(self.local.keys() - absent) | parents(existing_dirs - known_dirs)
            self.prune = sorted((n for n in known_dirs - self.dirs - retained
                                 if n.startswith(prefixes) and not policies.excluded(rules,n)), reverse=True)
        self.delta = []
        self.new = 0
        unchanged = []
        for row in rows:
            name, size, stamp = row
            old = managed.get(name)
            if (not force and old and old[:2] == [size, stamp] and self.local.get(name) == [size, old[3]]):
                unchanged.append(row)
            else:
                self.delta.append(row)
                self.new += int(not old)
        # A retry can reuse checks from the same immutable phone scan.
        if (mirror or verify_all) and unchanged:
            if checked is None:
                self.delta.extend(self.compare(unchanged))
            else:
                self.delta.extend(r for r in unchanged if r[0] in checked
                                  and managed[r[0]][4] == checked[r[0]])
        self.delta.sort()
        self.checked = {r[0]: managed[r[0]][4] for r in self.delta if r[0] in managed}
        chain = [(None, dict(number=state['seq'], id='folders:' + state['revision']))]
        _, point = b.batches_for(self.delta, chain, device, fresh)
        pinned = {r[0] for r in point.rows} if point else set()
        def verified(name, digest):
            b.notify('phase', label='验证电脑端可复用的原图')
            return fingerprint(live(name)) == self.local[name] and file_hash(live(name)) == digest
        reuse.match(self, pinned, verified)
        moved = set(self.renames.values())
        self.recycled = [n for n in self.absent if n not in moved]
        self.remove = [n for n in self.remove if n not in moved]
        self.usb = [r for r in self.delta if r[0] not in self.copies and r[0] not in self.renames]
        self.copy_rows = [r for r in self.delta if r[0] in self.copies]
        self.rename_rows = [r for r in self.delta if r[0] in self.renames]
        self.batches, self.point = b.batches_for(self.usb, chain, device, fresh)
        self.extra = max((b.total(batch) for batch in self.batches), default=0)
        self.local_work = [(stage,b.total(group),len(group)) for stage,group in
                           [('copy',self.copy_rows),('rename',self.rename_rows)] if group]

    def compare(self, unchanged):
        total = b.total(unchanged)
        b.notify('phase', label='核对手机和本地文件内容', size=total)
        done = 0
        for group in b.groups(unchanged, 1024**3):
            for row, digest in zip(group, b.original_hashes(group)):
                name, size, _ = row
                if digest != self.state['files'][name][2] or file_hash(live(name)) != digest:
                    yield row
                done += size
                b.notify('bytes', count=done)

    @property
    def actions(self):
        return bool(self.delta or self.remove or self.new_dirs or self.prune)

    def check_phone(self):
        b.notify('phase', label='镜像变更前复查手机目录')
        b.check(b.connect() == self.device, '手机已更换，已停止镜像。')
        current = policies.filtered(b.inventory(self.roots, self.all_files),self.rules)
        b.check(policies.same(current,self.rows) and directories(current) == self.dirs,
                '手机清单已变化，未执行镜像移除。请重新扫描。')


def move(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    b.check(not dest.exists(), '目标已存在，请先核对：' + dest.name)
    src.rename(dest)


def recycle(tag, name):
    return safe(f'{BIN}/{tag}/{name}')


def pin_index(root,state,suffix='.json'):
    """Persist exactly the generation that a rollback needs, including between batches."""
    if not state.get('device'):
        return ''
    safe(HISTORY,root).mkdir(exist_ok=True)
    key=hashlib.sha256(resume.encode(state)).hexdigest()
    target=safe(HISTORY+'/'+key+suffix,root)
    if not target.exists():
        resume.replace(target,envelope(state))
    b.check(read(target)==state,'事务前索引快照无法回读，尚未移动文件。')
    return key


def recovery_revision(log):
    try:
        state=load()
        if state['device'] or not log.get('before'):
            return state['revision']
    except (ValueError,TypeError,KeyError,IndexError):
        if 'previous' not in log:
            raise
    key=log.get('previous')
    b.check(key is not None,'备份版本异常，索引缺失，请保留事务日志并核对备份。')
    index=safe(INDEX)
    if key:
        b.check(re.fullmatch('[a-f0-9]{64}',key),'事务快照标识无效。')
        old=read(safe(HISTORY+'/'+key+'.undo'))
        b.check(old['revision']==log['before'] and hashlib.sha256(resume.encode(old)).hexdigest()==key,
                '事务前索引快照不匹配，已保留现场。')
    else:
        b.check(not log['before'],'找不到事务前索引。')
    if index.exists():
        damaged=safe('.damaged-'+secrets.token_hex(12)+'.json')
        resume.replace(damaged,index.read_bytes())
        b.check(damaged.read_bytes()==index.read_bytes(),'损坏索引无法另存。')
    if key:
        resume.replace(index,envelope(old))
        b.check(load()==old,'事务前索引恢复失败。')
    else:
        index.unlink(missing_ok=True)
    return load()['revision']


def retire(log):
    journal=safe(JOURNAL)
    b.check(read(journal)==log,'事务日志被替换，保留现场。')
    journal.unlink()
    key=log.get('previous')
    if key and re.fullmatch('[a-f0-9]{64}',key):
        try:
            cached=safe(HISTORY+'/'+key+'.undo')
            if hashlib.sha256(resume.encode(read(cached))).hexdigest()==key:
                cached.unlink()
        except (OSError,ValueError,KeyError,TypeError):
            pass  # The completed transaction does not depend on cache cleanup.


def rollback():
    """The index replacement is the commit point. Keep interrupted new data recoverable."""
    path = safe(JOURNAL)
    if not path.exists():
        return
    log = read(path)
    tag = log['tag']
    revision = recovery_revision(log)
    prior_hashes=log.get('priorHashes',{})
    if revision==tag:
        state=load()
        for name,old,new in log['moves']:
            if old:
                prior=recycle(tag,name)
                b.check(fingerprint(prior) and (name not in prior_hashes or file_hash(prior)==prior_hashes[name]),
                        '已提交事务的历史文件缺失或损坏，保留日志。')
            if new:
                b.check(file_hash(live(name))==state['files'][name][2],'已提交文件损坏，保留日志。')
        for _,name,_,digest in log.get('renames',[]):
            b.check(file_hash(live(name))==digest,'移动后的文件异常，保留日志。')
    if revision != tag:
        b.check(revision == log['before'], '文件夹备份版本异常，暂停恢复。')
        for name in sorted(log.get('pruned', [])):
            live(name).mkdir(exist_ok=True, parents=True)
        for source, name, old, digest in reversed(log.get('renames', [])):
            origin, target = live(source), live(name)
            if not origin.exists():
                b.check(target.exists() and file_hash(target)==digest, '移动中断后文件有变化：'+name)
                move(target, origin)
            if fingerprint(origin) != old:
                b.check(file_hash(origin)==digest, '原路径文件有变化：'+source)
                os.utime(origin, ns=(origin.stat().st_atime_ns,old[1]))
        for name, old, new in reversed(log['moves']):
            dest, prior = live(name), recycle(tag, name)
            if old and not prior.exists():
                b.check(fingerprint(dest)==old and (name not in prior_hashes or file_hash(dest)==prior_hashes[name]),
                        '原路径和回滚副本无法核实，保留日志：'+name)
                continue
            if old:
                b.check(fingerprint(prior)==old and (name not in prior_hashes or file_hash(prior)==prior_hashes[name]),
                        '回滚副本已变化，保留日志：'+name)
            if new and dest.exists():
                b.check(fingerprint(dest) == new, '中断后发现本地改动，请核对：' + name)
                move(dest, recycle(tag + '-未提交', name))
            if old:
                move(prior, dest)
        for name in reversed(log.get('created', [])):
            folder = live(name)
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
    retire(log)


def recover_interrupted():
    if safe(JOURNAL).exists():
        with resume.exclusive(b.ROOT):
            rollback()


def publish(plan, updates, stage=None, *, strict=False, checked=False, finish=False):
    """Move only previewed, managed files. A crash can be rolled back from the journal."""
    destinations.check(b.ROOT,plan.volume)
    state = plan.state
    b.check(load()==state,'备份索引已变化，请重新扫描。')
    previous=pin_index(b.ROOT,state,'.undo')
    prior_hashes={}
    tag = time.strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(5)
    moves = []
    remove = plan.remove if finish else []
    renames = []
    if finish:
        for name,source in plan.renames.items():
            old = plan.local[source]
            b.check(fingerprint(live(source)) == old and not live(name).exists(),
                    '扫描后移动路径发生变化，请重新扫描：'+name)
            renames.append([source,name,old,plan.digests[name]])
    for name in [*updates, *remove]:
        old = plan.local.get(name)
        b.check(fingerprint(live(name)) == old, '扫描后本地文件发生变化，已停止：' + name)
        if old:
            b.check(name in state['files'], '拒绝替换未托管文件。')
            prior_hashes[name]=file_hash(live(name))
            b.check(fingerprint(live(name))==old,'读取旧版本时文件已变化。')
        new = updates.get(name)
        moves.append([name, old, [new[0], new[3]] if new else None])
    needed = plan.new_dirs if finish else parents(updates)
    created = sorted(name for name in needed if not live(name).exists())
    pruned = [name for name in plan.prune if live(name).is_dir()] if finish else []
    b.notify('checkpoint')
    journal = safe(JOURNAL)
    log=dict(before=state['revision'],tag=tag,moves=moves,previous=previous,priorHashes=prior_hashes,
             created=created,pruned=pruned,renames=renames)
    destinations.check(b.ROOT,plan.volume)
    b.check(not journal.exists(),'前一事务未完成。')
    resume.replace(journal,envelope(log))
    try:
        b.check(read(journal)==log,'事务日志回读异常，未移动原图。')
    except (ValueError,KeyError,TypeError):
        # No live file has been touched yet. Preserve this bad log separately.
        move(journal,safe('.damaged-journal-'+tag+'.json'))
        raise
    try:
        safe(LIVE).mkdir(exist_ok=True)
        for name in created:
            live(name).mkdir(exist_ok=True, parents=True)
        for name, old, new in moves:
            dest = live(name)
            if old:
                b.check(fingerprint(dest)==old,'本地旧版本已变化。')
                move(dest, recycle(tag, name))
                reason = '修复前副本' if plan.repair else '更新前版本' if new else '镜像移除'
                state.setdefault('versions',{})[tag+'/'+name] = dict(
                    kind=reason if prior_hashes[name]==state['files'][name][2] or plan.repair else '本地变更副本',
                    sha=prior_hashes[name])
            if new:
                move(stage/name, dest)
        for name,size,stamp in plan.rename_rows if finish else ():
            origin = plan.renames[name]
            target = live(name)
            move(live(origin), target)
            os.utime(target, ns=(time.time_ns(), int(Decimal(str(stamp))*10**9)))
            info = state['files'].pop(origin)
            state['files'][name] = [size,stamp,info[2],target.stat().st_mtime_ns,info[4]]
        if updates:
            state['seq'] += 1
            group = f"{state['seq']:06}"
            state['groups'][group] = dict(created=datetime.now().astimezone().isoformat(timespec='seconds'),
                                           checked=checked, originals_checked=strict)
            for name, info in updates.items():
                state['files'][name] = [*info, group]
        for name in remove:
            state['files'].pop(name)
        dirs = set(state['directories']) | parents(updates)
        if finish:
            dirs.update(plan.dirs)
            for name in plan.prune:
                path = live(name)
                if path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
                dirs.discard(name)
        if updates or remove or renames or pruned or created:
            state.setdefault('events',[]).append(dict(
                date=datetime.now().astimezone().isoformat(timespec='seconds'),
                tag=tag,kind='修复' if plan.repair else '镜像' if plan.mode=='mirror' else '只增不删',
                added=sum(bool(new and not old) for _,old,new in moves),
                changed=sum(bool(new and old) for _,old,new in moves),
                removed=len(remove),moved=len(renames),folders=len(pruned)+len(created),
                paths=[['更新' if old else '新增',name] if new else ['移出',name]
                       for name,old,new in moves]+[['移动',a+' → '+z] for a,z,_,_ in renames]))
        state.update(device=plan.device, revision=tag, directories=sorted(dirs))
        destinations.check(b.ROOT,plan.volume)
        resume.replace(safe(INDEX), envelope(state))
        b.check(load()==state,'备份索引回读不符，保留事务记录。')
    except BaseException:
        destinations.check(b.ROOT,plan.volume)
        rollback()
        raise
    retire(log)
    if updates and getattr(plan,'replicate',None):
        plan.replicate(updates,prior_hashes)


def materialize(plan, point, stage, strict, checked):
    updates = {}
    def write(name, source, size, stamp):
        # inspect() checks membership, file type, size and mtime first.
        validate(name)
        path = stage/name
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with path.open('xb') as out:
            while block := source.read(1024*1024):
                out.write(block)
                digest.update(block)
            out.flush()
            os.fsync(out.fileno())
        stamp_ns = int(Decimal(str(stamp))*10**9)
        os.utime(path, ns=(time.time_ns(), stamp_ns))
        info = path.stat()
        b.check(info.st_size == size, '本地原图未写完整：' + name)
        updates[name] = [size, stamp, digest.hexdigest(), info.st_mtime_ns]
    b.notify('phase', label='按手机目录保存原图', stage='hash' if strict else 'read', size=point.count)
    with point.path.open('rb') as stream:
        sha = b.inspect(stream, point.rows, unpack=write)
    b.check(sha == point.digest, '临时分包 SHA-256 不符，未发布。')
    if checked:
        b.notify('phase', label='回读校验原图', stage='local', size=b.total(point.rows))
        done = 0
        for name, (size, _, expected, _) in updates.items():
            b.check(file_hash(stage/name) == expected, '原图写入后校验不符：' + name)
            done += size
            b.notify('bytes', count=done)
    if strict:
        b.compare_originals(point.rows, {name: info[2] for name, info in updates.items()})
    b.check(all(info[2] == plan.digests.get(name,info[2]) for name,info in updates.items()),
            '重复组的首份文件已变化，请重新扫描。')
    if plan.repair:
        b.check(all(info[2] == plan.state['files'][name][2] for name, info in updates.items()),
                '手机原件已变化，停止修复。')
    publish(plan, updates, stage, strict=strict, checked=checked)


def verify_phone_copies(plan, batch):
    for row, digest in zip(batch,b.original_hashes(batch), strict=True):
        b.check(plan.digests[row[0]] == digest, '手机原件已变化，请重新扫描：'+row[0])


def reuse_files(plan):
    """Use independent copies, so editing one path cannot damage another."""
    done = 0
    if plan.copies:
        b.notify('phase', label='复制并回读本地原图', stage='copy',
                 index=len(plan.batches)+1, size=b.total(plan.copy_rows))
    for batch in b.groups(plan.copy_rows,b.PART_LIMIT):
        b.room(batch)
        updates = {}
        with tempfile.TemporaryDirectory(dir=destinations.native(b.ROOT), prefix='.pending-copy-') as tmp:
            stage = Path(tmp)
            for name,size,stamp in batch:
                source = plan.copies[name]
                dest = stage/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                with dest.open('xb') as out:
                    digest = file_hash(live(source),out)
                    out.flush()
                    os.fsync(out.fileno())
                b.check(digest==plan.digests[name] and file_hash(dest)==digest,
                        '本地副本校验失败，请重新扫描：'+name)
                os.utime(dest,ns=(time.time_ns(),int(Decimal(str(stamp))*10**9)))
                updates[name] = [size,stamp,digest,dest.stat().st_mtime_ns]
                done += size
                b.notify('bytes',count=done)
            verify_phone_copies(plan,batch)
            publish(plan,updates,stage,strict=True,checked=True)
    if plan.renames:
        b.notify('phase',label='移动前核对手机与电脑原件', stage='rename',
                 index=len(plan.batches)+len(plan.local_work), size=b.total(plan.rename_rows))
        done = 0
        for batch in b.groups(plan.rename_rows,1024**3):
            verify_phone_copies(plan,batch)
            for name,size,_ in batch:
                b.check(file_hash(live(plan.renames[name]))==plan.digests[name],
                        '移动前原文件已变化，请重新扫描：'+name)
                done += size
                b.notify('bytes',count=done)


HISTORY = '.index-history'


def snapshot_index(root):
    path = safe(INDEX,root)
    if not path.exists():
        return
    state = load(root)
    key=pin_index(root,state)
    folder=safe(HISTORY,root)
    target=safe(HISTORY+'/'+key+'.json',root)
    old = sorted((p for p in folder.iterdir() if re.fullmatch('[a-f0-9]{64}[.]json',p.name)
                  and p!=target and not p.is_symlink()),key=lambda p:p.stat().st_mtime_ns,reverse=True)
    for item in old[11:]:
        try:
            if item.stem==hashlib.sha256(resume.encode(read(item))).hexdigest():
                item.unlink()
        except (ValueError,KeyError,TypeError,OSError):
            continue


def run(plan, check_mode):
    destinations.check(b.ROOT,plan.volume)
    destinations.plain_target(b.ROOT)
    b.ROOT.mkdir(parents=True, exist_ok=True)
    with resume.exclusive(b.ROOT), resume.stay_awake():
        rollback()
        b.check(load()['revision'] == plan.state['revision'], '备份记录已变化，请重新扫描。')
        snapshot_index(b.ROOT)
        if plan.mode == 'mirror':
            plan.check_phone()
        point = plan.point
        if plan.batches or plan.copies:
            b.room(plan.usb + plan.copy_rows, (point.credit if point else 0) - plan.extra)
        if plan.batches or plan.local_work:
            b.notify('plan', batches=[(b.total(batch), len(batch)) for batch in plan.batches],
                     local_work=plan.local_work,
                     mode='files-'+check_mode, resume_bytes=point.count if point else 0,
                     ready=bool(point and point.ready))
        for i, batch in enumerate(plan.batches, 1):
            continuing = point is not None
            size = b.total(batch)
            b.room(batch, (point.credit if point else 0)-size)
            if not continuing:
                point = resume.Point.create(b.ROOT, batch, plan.state['seq']+1,
                                            plan.device, 'folders:'+plan.state['revision'])
            destinations.check(b.ROOT,plan.volume)
            b.fill_archive(point, continuing, i, len(plan.batches))
            destinations.check(b.ROOT,plan.volume)
            if b.WIRELESS:
                b.check(b.connect()==plan.device,'无线设备身份已改变。')
            strict = continuing or check_mode == 'original' or plan.mode == 'mirror' or not b.features()['tar']
            with tempfile.TemporaryDirectory(dir=destinations.native(point.folder), prefix='files-') as tmp:
                materialize(plan, point, Path(tmp), strict, strict or check_mode != 'fast')
            for path in (point.path, point.folder/'progress.json', point.folder/'batch.json'):
                path.unlink()
            if not any(point.folder.iterdir()):
                point.folder.rmdir()
            point = None
        reuse_files(plan)
        if plan.mode == 'mirror' and (plan.batches or plan.local_work):
            plan.check_phone()
        if plan.remove or plan.prune or plan.new_dirs or plan.renames:
            b.notify('phase', label='整理文件夹与回收区')
            publish(plan, {}, finish=True)
        snapshot_index(b.ROOT)
