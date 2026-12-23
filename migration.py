"""Verified, additive migration. A marker blocks use of an incomplete destination."""
from datetime import datetime
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time

import backup as b
import destinations
import folder_store as fs
import health
import resume
import versions

MARK = '.migration.json'


def same_disk(source,target):
    if source.drive==target.drive:
        return True
    if os.name!='nt' or any(destinations.volume(p).startswith('nas-') for p in (source,target)):
        return None
    shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    cmd=("$a=Get-Partition -DriveLetter "+source.drive[0]+"; "
         "$b=Get-Partition -DriveLetter "+target.drive[0]+"; "
         "if ($a -and $b) {($a.DiskNumber -eq $b.DiskNumber) | ConvertTo-Json}")
    try:
        return health.read_json([str(shell),'-NoProfile','-NonInteractive','-Command',cmd])
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return None


def fingerprint(path):
    info=fs.fingerprint(path)
    return info+[path.stat().st_ino] if info else None


def sources(root,state):
    for name,(size,_,digest,_,_) in state['files'].items():
        yield fs.LIVE+'/'+name,size,digest
    for key,fp in versions.bin_entries(root):
        yield fs.BIN+'/'+key,fp[0],state.get('versions',{}).get(key,{}).get('sha')
    sidecars=set()
    for path,meta in b.catalog(root):
        b.check(not state['device'] or meta.get('device',state['device'])==state['device'],
                '源目录混有不同手机的备份。')
        yield path.relative_to(root).as_posix(),meta['bytes'],meta['sha256']
        if meta.get('legacy'):
            sidecars.update([root/'plan.json',path.with_suffix('.json')])
        else:
            sidecars.update([path.parent/'manifest.json',path.parent/'manifest.sha256'])
    for path in sorted(sidecars):
        yield path.relative_to(root).as_posix(),path.stat().st_size,None


def root_for(params):
    path=destinations.backup_root(destinations.parse(params.get('path')),fs.LIVE,fs.BIN)
    b.check(params.get('volume'),'请重新选择目标盘。')
    destinations.check(path,params['volume'])
    a,z=b.ROOT.resolve(),path.resolve()
    b.check(not a.is_relative_to(z) and not z.is_relative_to(a),
            '源目录和目标目录不能相同或互相包含。')
    b.check(not fs.safe(fs.JOURNAL,path).exists(),'目标目录存在待恢复的操作，请先打开该备份。')
    return path


def compare(params,fast=False,deep=False):
    source=b.ROOT
    target=root_for(params)
    volume=destinations.check(source)
    b.check(not fs.safe(MARK).exists() and not fs.safe(fs.JOURNAL).exists(),'源目录尚未完成恢复。')
    state,prior=fs.load(),fs.load(target)
    marker=fs.safe(MARK,target)
    if marker.exists():
        check_marker(fs.read(marker),source,volume,state)
    if target.exists():
        b.check(not any(target.glob('.resume-*/progress.json')),
                '目标目录存在未完成的备份断点，请先完成续传或选择新目录。')
    b.check(prior['device'] in (None,state['device']), '目标备份属于另一部手机或源索引缺失。')
    entries=([(fs.LIVE+'/'+n,v[0],v[2]) for n,v in state['files'].items()] if fast else list(sources(source,state)))
    cache={}
    peer=None
    reused=0
    if fast:
        from replicas import IDENTITY,RECEIPT
        peer=fs.read(fs.safe(IDENTITY,source))['id']
        receipt=fs.safe(RECEIPT,target)
        if receipt.exists():
            cache=fs.read(receipt).get(peer,{})
        entries=[e for e in entries if e[0].startswith(fs.LIVE+'/')]
    b.check(entries or state['device'],'当前保存位置没有可迁移的备份。')
    b.notify('phase',label='比较两处备份并检查目标文件 SHA-256',size=sum(n for _,n,_ in entries))
    done=0
    items=[]
    for name,size,digest in entries:
        src,dst=fs.safe(name),fs.safe(name,target)
        sf,df=fingerprint(src),fingerprint(dst)
        b.check(sf and sf[0]==size,'源文件缺失或大小异常：'+name)
        if not digest:
            digest=fs.file_hash(src)
        action='新增'
        saved=cache.get(name)
        trusted=bool(fast and not deep and df and saved==[digest,df] and df[0]==size)
        if fast and deep:
            b.check(fs.file_hash(src)==digest,'来源校验失败：'+name)
        if df:
            if trusted:
                reused+=1
                action='跳过'
            elif df[0]==size and fs.file_hash(dst)==digest:
                action='跳过'
            elif name.startswith(fs.LIVE+'/') and name.split('/',1)[1] in prior['files']:
                if fast and (not saved or saved[0]==digest or fs.file_hash(dst)!=saved[0]):
                    action='冲突'
                else:
                    action='替换并保留旧版'
            elif name.endswith('.tar') and name.startswith(('pack-','photos-')):
                # Only replace an archive identified by its matching manifest.
                meta=dst.with_suffix('.json') if name.startswith('photos-') else dst.parent/'manifest.json'
                relative=destinations.native(meta).relative_to(destinations.native(target)).as_posix()
                trusted=fs.safe(relative,target)
                action=('替换并保留旧版' if trusted.is_file() and
                        fs.file_hash(trusted)==fs.file_hash(fs.safe(relative)) else '冲突')
            else:
                action='冲突'
        items.append([action,name,size,digest,sf,df])
        done+=size
        b.notify('bytes',count=done)
    missing=set(prior['files'])-state['files'].keys()
    different=[r for r in items if r[0]!='跳过']
    required=sum(r[2] for r in different)
    free=shutil.disk_usage(target.anchor).free
    conflict=any(row[0]=='冲突' for row in items)
    warning='存在未托管或历史文件冲突，请另选目录。' if conflict else ''
    if required+len(items)*4096+100000000>free:
        warning='目标空间不足，请另选目录或释放空间。'
    return dict(fast=fast,peer=peer,reuse=reused,id=secrets.token_hex(12),path=str(target),volume=params['volume'],source=str(source),
                sourceVolume=volume,revision=state['revision'],previous=prior['revision'],
                sameVolume=volume==params['volume'],sameDisk=same_disk(source,target),items=items,extra=sorted(missing),
                size=required,free=free,warning=warning,skipped=len(items)-len(different),
                replaced=sum(r[0]=='替换并保留旧版' for r in items),resuming=marker.exists())


def check_marker(marker,source,volume,state):
    b.check(marker['source']==str(source) and marker['volume']==volume and marker['device']==state['device'],
            '上次迁移来自其他位置，请使用原源目录继续。')


def merge(state,prior,target):
    """Preserve destination-only originals and their group references."""
    originals=set(state['files'])
    groups={}
    for name,info in prior['files'].items():
        if name in state['files']:
            continue
        group=info[4]
        path=fs.safe(fs.LIVE+'/'+name,target)
        fp=fs.fingerprint(path)
        b.check(fp and fp[0]==info[0] and fs.file_hash(path)==info[2],
                '目标独有文件损坏或缺失，不能完成合并：'+name)
        if group not in groups:
            state['seq']+=1
            groups[group]=f"{state['seq']:06}"
            state['groups'][groups[group]]=prior['groups'][group]
        state['files'][name]=[*info[:4],groups[group]]
    state['directories']=sorted(set(state['directories'])|set(prior['directories']))
    state['versions']={**prior.get('versions',{}),**state.get('versions',{})}
    events={e['tag']:e for s in (prior,state) for e in s.get('events',[])}
    state['events']=sorted(events.values(),key=lambda e:e['date'])
    for folder in state['directories']:
        fs.safe(fs.LIVE+'/'+folder,target).mkdir(exist_ok=True,parents=True)
    for name in originals:
        info=state['files'][name]
        path=fs.safe(fs.LIVE+'/'+name,target)
        fp=fs.fingerprint(path)
        b.check(fp and fp[0]==info[0],'目标文件不存在或大小异常：'+name)
        info[3]=fp[1]


def execute(plan):
    b.check(not plan['warning'],plan['warning'])
    source=b.ROOT
    target=root_for(plan)
    b.check(str(source)==plan['source'],'源位置已更改。')
    destinations.check(source,plan['sourceVolume'])
    target.mkdir(parents=True,exist_ok=True)
    with resume.exclusive(source),resume.exclusive(target),resume.stay_awake():
        state,prior=fs.load(),fs.load(target)
        b.check(not fs.safe(fs.JOURNAL).exists() and not fs.safe(MARK).exists()
                and not any(target.glob('.resume-*/progress.json')), '发现其他未完成的备份操作，请重新检查。')
        b.check(state['revision']==plan['revision'] and prior['revision']==plan['previous'],
                '备份记录已变化，请重新比较。')
        marker=fs.safe(MARK,target)
        if marker.exists():
            check_marker(fs.read(marker),source,plan['sourceVolume'],state)
        b.check(shutil.disk_usage(target.anchor).free>plan['size']+100000000,'目标剩余空间已不足。')
        def mark():
            if not marker.exists():
                data=dict(source=str(source),volume=plan['sourceVolume'],device=state['device'])
                fs.pin_index(target,prior)
                resume.replace(marker,fs.envelope(data))
                b.check(fs.read(marker)==data,'迁移标记回读不符，未移动文件。')
        done=0
        tag=time.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(5)
        b.notify('phase',label='复制差异并回读校验',size=plan['size'])
        for action,name,size,digest,sf,df in plan['items']:
            b.notify('checkpoint')
            src,dst=fs.safe(name),fs.safe(name,target)
            b.check(fingerprint(src)==sf and fingerprint(dst)==df,'比较后文件已变化，请重新比较：'+name)
            if action=='跳过':
                if plan.get('fast'):
                    continue
                b.check(fs.file_hash(dst)==digest,'已匹配的目标副本发生变化：'+name)
                continue
            destinations.check(target,plan['volume'])
            dst.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target,prefix='.pending-transfer-') as temp:
                part=Path(temp)/'data'
                with part.open('xb') as out:
                    actual=fs.file_hash(src,out)
                    out.flush()
                    os.fsync(out.fileno())
                b.check(actual==digest and fs.file_hash(part)==digest,'迁移校验失败：'+name)
                os.utime(part,ns=(sf[1],sf[1]))
                b.check(fingerprint(dst)==df,'目标文件已变化：'+name)
                mark()
                if df:
                    old=fs.safe(fs.BIN+'/'+tag+'/'+name,target)
                    fs.move(dst,old)
                try:
                    fs.move(part,dst)
                    if plan.get("fast"):
                        plan.setdefault("written",{})[name]=fingerprint(dst)
                except BaseException:
                    if df and not dst.exists():
                        fs.move(old,dst)
                    raise
            done+=size
            b.notify('bytes',count=done)
        destinations.check(target,plan['volume'])
        destinations.check(source,plan['sourceVolume'])
        b.catalog(target)
        if state['device']:
            if plan.get('fast'):
                state['versions']=prior.get('versions',{})
            merge(state,prior,target)
            mark()
            state['revision']=tag
            state['events'].append(dict(tag=tag,date=datetime.now().astimezone().isoformat(timespec='seconds'),
                kind='跨盘复制',added=len(plan['items'])-plan['skipped']-plan['replaced'],
                changed=plan['replaced'],removed=0,moved=0,folders=0,
                paths=[[action,name] for action,name,*_ in plan['items'] if action!='跳过']))
            destinations.check(target,plan['volume'])
            index=fs.safe(fs.INDEX,target)
            resume.replace(index,fs.envelope(state))
            try:
                b.check(fs.load(target)==state,'目标索引校验失败。')
            except (ValueError,KeyError,TypeError):
                destinations.check(target,plan['volume'])
                if index.exists():
                    fs.move(index,fs.safe('.damaged-'+tag+'.json',target))
                if prior['device']:
                    resume.replace(index,fs.envelope(prior))
                raise
            fs.snapshot_index(target)
        marker.unlink(missing_ok=True)
        if plan.get('fast'):
            from replicas import put,RECEIPT
            ledger=fs.safe(RECEIPT,target)
            data=fs.read(ledger) if ledger.exists() else {}
            entries={}
            for action,name,size,digest,sf,df in plan['items']:
                expected=df if action=='跳过' else plan['written'][name]
                b.check(fingerprint(fs.safe(name,target))==expected,'目标已变化，请重新核对。')
                entries[name]=[digest,expected]
            data[plan['peer']]=entries
            put(ledger,data)
