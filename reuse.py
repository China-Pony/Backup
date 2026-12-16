"""Match byte-identical files without using filenames or timestamps as proof."""
from collections import Counter, defaultdict
import secrets

import backup as b


def hash_candidates(rows, label):
    if not rows:
        return {}
    b.notify('phase', label=label, size=b.total(rows))
    result = {}
    done = 0
    for batch in b.groups(rows, 1024**3):
        result.update((r[0], digest) for r,digest in zip(batch, b.original_hashes(batch), strict=True))
        done += b.total(batch)
        b.notify('bytes', count=done)
    return result


def duplicates(rows):
    sizes = Counter(size for _, size, _ in rows if size)
    candidates = [r for r in rows if sizes[r[1]] > 1]
    hashes = hash_candidates(candidates, '核对手机上大小相同的文件')
    matches = defaultdict(list)
    for name,size,_ in candidates:
        matches[size, hashes[name]].append(name)
    groups = [dict(size=size, digest=digest, paths=names)
              for (size,digest),names in matches.items() if len(names)>1]
    groups.sort(key=lambda g: g['size']*(len(g['paths'])-1), reverse=True)
    return dict(id=secrets.token_hex(12), total=len(rows), checked=len(candidates), groups=groups,
                extra=sum(len(g['paths'])-1 for g in groups),
                bytes=sum(g['size']*(len(g['paths'])-1) for g in groups))


def match(plan, pinned, verified):
    """A source is either stable on disk or the first USB copy in this plan."""
    plan.copies, plan.renames, plan.moved, plan.digests = {}, {}, {}, {}
    if plan.repair or not plan.delta:
        return
    managed = plan.state['files']
    changed = {row[0] for row in plan.delta}
    absent = set(plan.absent)
    stable = defaultdict(list)
    sizes = Counter(row[1] for row in plan.delta)
    for name,(size,_,digest,stamp,_) in managed.items():
        if name not in changed and plan.local.get(name) == [size,stamp]:
            stable[size,digest].append(name)
            sizes[size] += 1
    candidates = [row for row in plan.delta if row[1] and sizes[row[1]]>1]
    hashes = hash_candidates(candidates, '核对新增文件与已有副本的内容')
    groups = defaultdict(list)
    for name,size,_ in candidates:
        groups[size,hashes[name]].append(name)
    for key,names in groups.items():
        sources = stable[key]
        # A checkpoint must keep exactly its original file list.
        source = next((n for n in names if n in pinned), None)
        if source is None:
            source = next((n for n in sorted(sources, key=lambda n:n in absent)
                           if verified(n,key[1])), names[0])
        targets = [n for n in names if n != source and n not in pinned]
        if not targets:
            continue
        if len(names)==1 and len(sources)==1 and source in absent and names[0] not in managed:
            plan.moved[names[0]] = source
            if plan.mode == 'mirror':
                plan.renames[names[0]] = source
        for name in targets:
            plan.digests[name] = key[1]
            if name not in plan.renames:
                plan.copies[name] = source
        if source in changed:
            plan.digests[source] = key[1]
