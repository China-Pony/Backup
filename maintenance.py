"""Read-only reports and a narrowly scoped restore-from-phone operation."""
from pathlib import Path
import secrets
import time

import backup as b
import folder_store as fs
import policies
from adb_stream import Disconnected


def audit(quick):
    state = fs.load()
    items = state['files']
    b.check(items, '当前目录没有已建立索引的原图。旧版 TAR 请使用「全部校验」。')
    b.notify('phase', label='检查当前备份', size=sum(m[0] for m in items.values()))
    problems = []
    done = skipped = 0
    for name, (size, _, digest, stamp, _) in items.items():
        reason = ''
        try:
            path = fs.live(name)
            info = fs.fingerprint(path)
            if info is None:
                reason = '文件缺失'
            elif info[0] != size:
                reason = '大小异常'
            elif quick and info[1] == stamp:
                skipped += 1
            elif fs.file_hash(path) != digest:
                reason = '内容损坏'
        except OSError:
            reason = '读取失败'
        if reason:
            problems.append([name, reason, size])
        done += size
        b.notify('bytes', count=done)
    return dict(id=secrets.token_hex(12), quick=quick, total=len(items), skipped=skipped,
                issues=problems, revision=state['revision'], date=time.strftime('%Y-%m-%d %H:%M:%S'))


def sources(report, device):
    state = fs.load()
    b.check(state['revision'] == report['revision'] and state['device'] == device,
            '手机或备份记录已变化，请重新检查。')
    names = [n for n, reason, _ in report['issues'] if reason != '读取失败']
    roots = sorted({n.rsplit('/',1)[0] for n in names})
    inventory = {}
    for i in range(0, len(roots), 128):
        try:
            scan = b.inventory(roots[i:i+128], True)
        except ValueError as exc:
            if '未收到完整清单' not in str(exc):
                raise
            continue
        inventory.update((r[0],r) for r in scan)
    b.notify('phase', label='比对手机原件与备份时的 SHA-256')
    candidates = [inventory[n] for n in names if n in inventory and inventory[n][1] == state['files'][n][0]]
    rows = []
    for batch in b.groups(candidates, 1024**3):
        for row, digest in zip(batch,b.original_hashes(batch)):
            if digest == state['files'][row[0]][2]:
                rows.append(row)
    return rows, roots


def repair(report, device):
    rows, roots = sources(report, device)
    if rows:
        plan = fs.Plan(rows, device, roots, True, 'append', force=True)
        b.check(plan.state['revision'] == report['revision'], '备份记录已变化，请重新检查。')
        fs.run(plan, 'original')
    return len(rows)


def omissions(roots, all_files, rules=None):
    b.notify('phase', label='查找未选目录中的本地媒体')
    folders = [name for name in b.folders() if name != 'Android']
    if 'Android' not in roots:
        folders.append('Android/media')
    folders = [name for name in folders if name not in roots or any((rules or {}).values())]
    groups, unavailable = {}, []
    direct=[]
    excluded=0
    prefixes = tuple(root+'/' for root in roots)
    def collect(batch):
        nonlocal excluded
        try:
            rows = b.inventory(batch, True)
        except Disconnected:
            raise
        except (ValueError,OSError):
            if len(batch) == 1:
                unavailable.extend(batch)
                return
            mid = len(batch)//2
            collect(batch[:mid])
            collect(batch[mid:])
            return
        for name, size, _ in rows:
            if Path(name).suffix[1:].lower() not in b.MEDIA:
                continue
            if policies.excluded(rules,name,size):
                excluded+=1
                continue
            if name.startswith(prefixes) or '/' not in name and b.ROOT_MEDIA in roots:
                continue
            parent = name.rpartition('/')[0] or b.ROOT_MEDIA
            if parent==b.ROOT_MEDIA:
                direct.append([name,size])
            cache = parent!=b.ROOT_MEDIA and any(part.startswith('.') or 'cache' in part.lower() or 'thumb' in part.lower()
                        for part in parent.split('/'))
            entry = groups.setdefault(parent, dict(path=parent, count=0, size=0, cache=cache, example=name))
            entry['size'] += size
            entry['count'] += 1
    collect([b.ROOT_MEDIA])
    for i in range(0,len(folders),128):
        collect(folders[i:i+128])
    return dict(id=secrets.token_hex(12), folders=sorted(groups.values(),key=lambda g:(g['cache'],-g['size'])),
                unavailable=unavailable,direct=direct,excluded=excluded,
                count=sum(g['count'] for g in groups.values()),size=sum(g['size'] for g in groups.values()))


def move_hints(plan):
    """A unique disappearing path and new path with verified equal content."""
    return plan.moved


def changes(plan):
    old = plan.state['files']
    items = []
    hints = move_hints(plan)
    for name, size, _ in plan.delta:
        kind = '新增' if name not in old else '更新' if name in plan.local else '补传'
        if name in hints:
            source = hints[name]
            if name not in plan.renames:
                action = '复制并保留原件'
            elif Path(name).parent == Path(source).parent:
                action = '改名'
            elif Path(name).name == Path(source).name:
                action = '移动'
            else:
                action = '移动并改名'
            items.append([action, hints[name]+' → '+name, size, None])
        elif name in plan.copies:
            items.append([kind+' · 本地复制',plan.copies[name]+' → '+name,size,None])
        else:
            items.append([kind, name, size, old[name][0] if name in old else None])
    for name in plan.recycled:
        items.append(['移入回收区' if plan.mode=='mirror' else '原地保留',name,old[name][0],None])
    items.extend(['两端缺失',n,old[n][0],None] for n in plan.missing)
    items.extend(['新建目录',n,None,None] for n in sorted(plan.new_dirs))
    items.extend(['清理空目录',n,None,None] for n in plan.prune)
    return items
