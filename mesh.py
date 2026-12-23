"""Snapshot-based union. Divergent originals require an explicit resolution outside the union."""
from contextlib import ExitStack
from datetime import datetime
import os
import secrets
import shutil
import tempfile

import backup as b
import destinations as ds
import folder_store as fs
import migration as mg
import replicas as rp
import resume


def group(c,keys):
    others=rp.selected(c,keys) if keys else []
    ds.check(b.ROOT,c.volume)
    main=rp.book(c)[1][fs.read(fs.safe(rp.IDENTITY))['id']]
    b.check(rp.path_of(main)==b.ROOT and main['identity']['device']==fs.load()['device'],'来源身份变化。')
    return [main,*others]


def valid(m):
    root=rp.path_of(m)
    b.check(not fs.safe(fs.JOURNAL,root).exists() and not fs.safe(mg.MARK,root).exists()
            and not any(root.glob('.resume-*/progress.json')),'有未完成的备份，请先恢复：'+str(root))
    s=fs.load(root)
    b.check(s['device'] in (None,m['identity']['device']),'手机身份不符。')
    return s


def receipt(root):
    p=fs.safe(rp.RECEIPT,root)
    return fs.read(p) if p.exists() else {}


def preview(c,data):
    keys=data['keys']
    group_rows=group(c,keys)
    shared=data.get('union') is True
    states=[valid(m) for m in group_rows]
    if data.get('deep') and not shared:
        for n,info in states[0]['files'].items():
            b.notify('checkpoint')
            b.check(fs.file_hash(fs.live(n))==info[2],'来源摘要不符：'+n)
    b.check(len(group_rows)>1,'请选择至少一个目标。')
    roots=[rp.path_of(m) for m in group_rows]
    names={}
    dirs=set()
    sources=states if shared else states[:1]
    for i,s in enumerate(sources):
        dirs.update(s['directories'])
        for name,info in s['files'].items():
            names.setdefault(name,{}).setdefault(info[2],i)
    ledgers=[receipt(root) for root in roots]
    # Resolve a single edited branch only when every participant can prove
    # the same per-path baseline with the same peer.
    winners={}
    for name,variants in names.items():
        if len(variants)<2:
            continue
        bases=set()
        holders=[i for i,s in enumerate(states) if name in s['files']]
        for anchor in holders:
            peer=group_rows[anchor]['identity']['id']
            proofs=[ledgers[i].get(peer,{}).get(fs.LIVE+'/'+name) for i in holders if i!=anchor]
            if all(proofs) and len({p[0] for p in proofs})==1:
                bases.add(proofs[0][0])
        if len(bases)==1 and len(variants)==2 and bases<=set(variants):
            winners[name]=(set(variants)-bases).pop()
    targets=[]
    details=[]
    total=skip=reused=0
    conflicts=[]
    for i,(root,state) in enumerate(zip(roots,states)):
        if not i and not shared:
            continue
        b.notify('phase',label='核对副本 · '+str(root))
        cache=ledgers[i]
        jobs=[]
        needed=0
        for name,variants in names.items():
            b.notify('checkpoint')
            if len(variants)>1 and name not in winners:
                conflicts.append(name)
                continue
            digest=winners.get(name,next(iter(variants)))
            j=variants[digest]
            info=states[j]['files'][name]
            path=fs.LIVE+'/'+name
            dst=fs.safe(path,root)
            fp=mg.fingerprint(dst)
            src=fs.safe(path,roots[j])
            sf=mg.fingerprint(src)
            b.check(sf and sf[0]==info[0],'来源丢失或大小异常：'+name)
            old=state['files'].get(name)
            peer=group_rows[j]['identity']['id']
            prior=cache.get(peer,{}).get(path)
            if fp:
                proof=cache.get('local',{}).get(path)
                trusted=not data.get('deep') and (prior==[digest,fp] or proof==[digest,fp])
                actual=digest if trusted else fs.file_hash(dst)
                if actual==digest and old and old[2]==digest:
                    skip+=1
                    reused+=int(trusted)
                    jobs.append(('skip',name,j,info,sf,fp))
                    continue
                if actual!=digest and not (old and old[2]==actual and (name in winners or not shared and prior and prior[0]==actual)):
                    conflicts.append(name)
                    continue
                op='index' if actual==digest else 'replace'
            else:
                op='copy'
            if data.get('deep'):
                b.check(fs.file_hash(src)==digest,'来源内容异常：'+name)
            if op!='index':
                needed+=info[0]
            jobs.append((op,name,j,info,sf,fp))
            details.append([{'index':'补登记','copy':'新增','replace':'更新并保留旧版'}[op],str(root/name),info[0]])
        b.check(shutil.disk_usage(root).free>needed+100000000,'目标空间不足：'+str(root))
        targets.append((i,jobs))
        total+=needed
    token=secrets.token_hex(14)
    unique=sorted(set(conflicts))
    c.mesh_plan=(token,keys,group_rows,[s['revision'] for s in states],targets,dirs,unique)
    c.replica_report=dict(keys=keys,id=token,mesh=True,title=('合并 · 含当前库' if shared else '分发 · 保留目标独有文件'),
                          destinations=[str(roots[i]) for i,_ in targets],
                          warning='同名内容分叉，已暂停。请先核对独有版本。' if unique else '',
                          size=total,skip=skip,reuse=reused,items=[['冲突',n,0] for n in unique]+details)
    return '请打开多盘同步中心确认各盘差异。'

def install(m,s,entries,dirs,label,tag):
    root=rp.path_of(m)
    b.check(fs.load(root)['revision']==s['revision'],'备份已变化，请重新预览。')
    previous=fs.pin_index(root,s,'.undo')
    moves=[]
    hashes={}
    for name,info,fp,part in entries:
        dst=fs.safe(fs.LIVE+'/'+name,root)
        b.check(mg.fingerprint(dst)==fp,'目标文件已改变：'+name)
        if part:
            b.check(fs.file_hash(part)==info[2],'写入后校验失败：'+name)
            if fp:
                hashes[name]=fs.file_hash(dst)
            moves.append([name,fp[:2] if fp else None,fs.fingerprint(part)])
    # Use the existing restore-on-open protocol. Only index replacement commits.
    journal=fs.safe(fs.JOURNAL,root)
    b.check(not journal.exists(),'请先打开目标库恢复上次事务。')
    log=dict(before=s['revision'],tag=tag,moves=moves,previous=previous,priorHashes=hashes,created=[])
    rp.path_of(m)
    rp.put(journal,log)
    added=changed=0
    paths=[]
    now=datetime.now().astimezone().isoformat(timespec='seconds')
    s['seq']+=1
    group=f"{s['seq']:06}"
    made=set(dirs)-set(s['directories'])
    for name in made:
        fs.safe(fs.LIVE+'/'+name,root).mkdir(parents=True,exist_ok=True)
    for name,info,fp,part in entries:
        b.notify('checkpoint')
        ds.check(root,m['volume'])
        dst=fs.safe(fs.LIVE+'/'+name,root)
        b.check(mg.fingerprint(dst)==fp,'目标文件已改变：'+name)
        if part:
            old=None
            if fp:
                digest=hashes[name]
                b.check(mg.fingerprint(dst)==fp,'旧版已改变。')
                old=fs.safe(fs.BIN+'/'+tag+'/'+name,root)
                fs.move(dst,old)
                s.setdefault('versions',{})[tag+'/'+name]=dict(kind='同步前副本',sha=digest)
            try:
                fs.move(part,dst)
            except BaseException:
                if old and not dst.exists():
                    fs.move(old,dst)
                raise
        else:
            b.check(fs.file_hash(dst)==info[2],'待登记内容不符。')
        if name in s['files']:
            changed+=1
            paths.append(['更新',name])
        else:
            added+=1
            paths.append(['新增',name])
        s['files'][name]=[*info[:3],dst.stat().st_mtime_ns,group]
    if entries:
        s['groups'][group]=dict(created=now,checked=True,originals_checked=False)
    s.update(revision=tag,device=m['identity']['device'],directories=sorted(set(s['directories'])|set(dirs)|fs.parents(s['files'])))
    s.setdefault('events',[]).append(dict(tag=tag,date=now,kind=label,added=added,changed=changed,
                                        removed=0,moved=0,folders=len(made),paths=paths))
    rp.path_of(m)
    rp.put(fs.safe(fs.INDEX,root),s)
    b.check(fs.read(journal)==log,'事务记录已变化。')
    journal.unlink()
    if previous:
        fs.safe(fs.HISTORY+'/'+previous+'.undo',root).unlink(missing_ok=True)
    fs.snapshot_index(root)


def tag():
    return datetime.now().strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(5)


def deliver(m,s,jobs,dirs,members):
    root=rp.path_of(m)
    ledger=receipt(root)
    entries=[]
    donors=[rp.path_of(member) for member in members]
    b.notify('phase',label='分发至 '+str(root),size=sum(x[3][0] for x in jobs if x[0] not in ('index','skip')))
    done=0
    with tempfile.TemporaryDirectory(dir=root,prefix='.pending-transfer-') as tmp:
        for op,name,j,info,sf,df in jobs:
            b.notify('checkpoint')
            path=fs.LIVE+'/'+name
            dst=fs.safe(path,root)
            b.check(mg.fingerprint(dst)==df,'预览后目标文件已改变：'+name)
            if op=='skip':
                continue
            src=fs.safe(path,donors[j])
            b.check(mg.fingerprint(src)==sf,'预览后来源文件已改变：'+name)
            part=None
            if op!='index':
                part=fs.safe(name,ds.parse(tmp))
                part.parent.mkdir(parents=True,exist_ok=True)
                with part.open('xb') as out:
                    actual=fs.file_hash(src,out)
                    out.flush()
                    os.fsync(out.fileno())
                b.check(actual==info[2],'来源摘要不符：'+name)
                os.utime(part,ns=(sf[1],sf[1]))
                done+=info[0]
                b.notify('bytes',count=done)
            entries.append((name,info,df,part))
        if entries or dirs-set(s['directories']):
            install(m,s,entries,dirs,'多盘同步',tag())
    for op,name,j,info,sf,df in jobs:
        path=fs.LIVE+'/'+name
        fp=mg.fingerprint(fs.safe(path,root))
        b.check(fp and (fp==df if op=='skip' else fp[:2]==[info[0],s['files'][name][3]]),'写入后文件已变化。')
        ledger.setdefault(members[j]['identity']['id'],{})[path]=[info[2],fp]
        ledger.setdefault('local',{})[path]=[info[2],fp]
    rp.path_of(m)
    rp.put(fs.safe(rp.RECEIPT,root),ledger)


def apply(c,data):
    b.check(getattr(c,'mesh_plan',None),'请重新预览。')
    token,keys,members,revs,targets,dirs,conflicts=c.mesh_plan
    b.check(not conflicts and token==data.get('token') and keys==data['keys'] and group(c,keys)==members,'请重新核对多盘预览。')
    c.coverage=c.mesh_plan=c.replica_report=None
    with ExitStack() as stack:
        stack.enter_context(resume.stay_awake())
        for m in members:
            stack.enter_context(resume.exclusive(rp.path_of(m)))
        states=[valid(m) for m in members]
        b.check(revs==[s['revision'] for s in states],'副本已更新，请重新比较。')
        for i,jobs in targets:
            deliver(members[i],states[i],jobs,dirs,members)
    return f'已处理 {len(targets)} 个副本，整理记录保持不变。'
