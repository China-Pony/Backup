"""Verified index recovery, point-in-time export and offline replica repair."""
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import time
from datetime import datetime

import backup as b
import destinations
import folder_store as fs
import migration
import resume
import versions


def root_of(raw):
    root=destinations.backup_root(destinations.parse(raw),fs.LIVE,fs.BIN)
    b.check(root.is_dir() and not fs.safe(fs.JOURNAL,root).exists()
            and not fs.safe(migration.MARK,root).exists(),'请选择有效且无待恢复操作的备份根目录。')
    return root


def history(root):
    folder=fs.safe(fs.HISTORY,root)
    rows=[]
    if folder.is_dir():
        for p in folder.iterdir():
            if re.fullmatch('[a-f0-9]{64}[.]json',p.name) and not p.is_symlink():
                rows.append((p.stat().st_mtime_ns,p.stem))
    return [[key,datetime.fromtimestamp(stamp/1e9).isoformat(' ',timespec='milliseconds')]
            for stamp,key in sorted(rows,reverse=True)]


def snapshot(root,key):
    b.check(any(key==k for k,_ in history(root)),'请重新选择快照。')
    state=fs.read(fs.safe(fs.HISTORY+'/'+key+'.json',root))
    b.check(hashlib.sha256(resume.encode(state)).hexdigest()==key,'快照摘要异常。')
    fs.records(root,state)
    return state


def original(root,name):
    return fs.safe(fs.LIVE+'/'+name,root)


def identity(path):
    return fs.file_hash(path) if fs.fingerprint(path) else None


def plan(params,device=None):
    root=root_of(params['root'])
    mode=params['mode']
    other=None
    index=fs.safe(fs.INDEX,root)
    old=identity(index)
    try:
        state=fs.load(root)
    except (ValueError,KeyError,TypeError):
        state=None
    rows=[]
    work=[]
    new=None
    if mode=='repairDisk':
        other=root_of(params['other'])
        b.check(migration.same_disk(root,other) is False,'需要两块不同的物理硬盘。')
        source=fs.load(other)
        b.check(state and state['device'] and state['device']==source['device'],'设备不一致或缺少索引。')
        for name,entry in state['files'].items():
            expected=entry[2]
            target=original(root,name)
            actual=identity(target)
            match=source['files'].get(name)
            if not match or match[2]!=expected:
                rows.append(['无相同版本',name,entry[0]])
                continue
            src=original(other,name)
            valid=identity(src)==expected
            if actual!=expected and valid:
                work.append((name,src,expected,actual,entry[3]))
                label='可修复'
            else:
                label='两盘一致' if valid else '来源副本异常' if actual==expected else '两盘均异常'
            rows.append([label,name,entry[0]])
    elif mode=='export':
        snap=snapshot(root,params['key'])
        sources={}
        for n,v in (state or snap)['files'].items():
            sources.setdefault(v[2],[]).append(original(root,n))
        for n,fp in versions.bin_entries(root):
            meta=(state or snap).get('versions',{}).get(n,{})
            if meta.get('sha'):
                sources.setdefault(meta['sha'],[]).append(fs.safe(fs.BIN+'/'+n,root))
        prefix=params.get('prefix','').strip('/')
        if prefix:
            fs.validate(prefix)
        for name,(size,stamp,digest,modified,_) in snap['files'].items():
            if prefix and not name.startswith(prefix+'/'):
                continue
            candidates=[original(root,name),*sources.get(digest,[])]
            src=next((p for p in dict.fromkeys(candidates) if identity(p)==digest),None)
            if src:
                work.append((name,src,digest,None,modified))
            rows.append(['可另存' if src else '原版本缺失',name,size])
    else:
        b.check(mode=='index' and not (state and state['device']),'仅允许修复损坏或缺失的索引。')
        local,dirs=fs.local_tree(root)
        b.check(local,'当前备份中没有可重建的文件。')
        if params.get('key'):
            new=snapshot(root,params['key'])
            for name in sorted(set(local)|set(new['files'])):
                entry=new['files'].get(name)
                ok=entry and identity(original(root,name))==entry[2]
                rows.append(['摘要匹配' if ok else '与快照不符',name,local.get(name,[0])[0]])
            if not all(r[0]=='摘要匹配' for r in rows):
                new=None
        else:
            b.check(device,'请连接原手机。')
            roots=b.normalize_roots(sorted({n.split('/')[0] for n in local if '/' in n}))
            inventory=b.inventory(roots,True)
            candidates=[r for r in inventory if r[0] in local and r[1]==local[r[0]][0]]
            files={}
            for group in b.groups(candidates,512*1024**2):
                for (n,size,stamp),digest in zip(group,b.original_hashes(group),strict=True):
                    if identity(original(root,n))==digest:
                        files[n]=[size,stamp,digest,local[n][1],'000001']
            b.check(b.connect()==device,'手机已更换。')
            rows=[['摘要匹配' if n in files else '待核实',n,v[0]] for n,v in local.items()]
            if len(files)==len(local):
                new=dict(files=files,device=device,seq=1,version=1,directories=sorted(dirs),
                         revision=secrets.token_hex(12),groups={'000001':dict(created=datetime.now().isoformat(),
                         checked=True,originals_checked=True)})
        if new:
            work=[(n,original(root,n),entry[2],None,entry[3]) for n,entry in new['files'].items()]
    rows.sort(key=lambda r:r[0] in ('两盘一致','摘要匹配','可另存'))
    public=dict(id=secrets.token_hex(12),mode=mode,root=str(root),other=str(other or ''),rows=rows,count=len(work))
    return public,dict(root=root,other=other,old=old,new=new,work=work,mode=mode,
                       volume=destinations.volume(root),sourceVolume=destinations.volume(other) if other else None)


def apply(root,other,old,new,work,mode,volume,sourceVolume):
    b.check(work,'没有可执行的项目。')
    destinations.check(root,volume)
    if other:
        destinations.check(other,sourceVolume)
        root_of(str(other))
    with resume.exclusive(root):
        root_of(str(root))
        index=fs.safe(fs.INDEX,root)
        b.check(identity(index)==old,'索引已变化，请重新检查。')
        if new:
            b.check(set(fs.local_tree(root)[0])==set(new['files']),'本地目录已变化。')
            for n,_,digest,_,_ in work:
                b.check(identity(original(root,n))==digest,'原图已变化，停止重建。')
            if old:
                resume.replace(fs.safe('.damaged-'+secrets.token_hex(12)+'.json',root),index.read_bytes())
            destinations.check(root,volume)
            b.check(identity(index)==old,'恢复期间索引已变化。')
            resume.replace(index,fs.envelope(new))
            b.check(fs.load(root)==new,'重建索引回读不符。')
            fs.snapshot_index(root)
            return
        tag=time.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(5)
        export=mode=='export'
        base=fs.safe('已恢复文件',root) if export else root
        base.mkdir(exist_ok=True)
        total=sum(src.stat().st_size for _,src,*_ in work)
        b.check(shutil.disk_usage(root).free>total+100000000,'剩余空间不足。')
        with tempfile.TemporaryDirectory(dir=destinations.native(base),prefix='.pending-') as tmp:
            for name,src,digest,previous,modified in work:
                fs.validate(name)
                fs.safe(destinations.native(src).relative_to(destinations.native(other or root)).as_posix(),other or root)
                dest=Path(tmp)/name
                dest.parent.mkdir(exist_ok=True,parents=True)
                with dest.open('xb') as f:
                    actual=fs.file_hash(src,f)
                    f.flush()
                    os.fsync(f.fileno())
                b.check(actual==digest==fs.file_hash(dest),'来源发生变化或写入校验失败。')
                os.utime(dest,ns=(time.time_ns(),modified))
                destinations.check(root,volume)
                if other:
                    destinations.check(other,sourceVolume)
                if not export:
                    target=original(root,name)
                    b.check(identity(target)==previous,'目标已发生变化。')
                    target.parent.mkdir(exist_ok=True,parents=True)
                    if previous:
                        quarantine=fs.safe(fs.BIN+'/'+tag+'/'+name,root)
                        quarantine.parent.mkdir(exist_ok=True,parents=True)
                        destinations.check(root,volume)
                        fs.move(target,quarantine)
                        try:
                            b.check(identity(quarantine)==previous,'原文件在隔离期间变化。')
                            fs.move(dest,target)
                        except BaseException:
                            if not target.exists():
                                fs.move(quarantine,target)
                            raise
                    else:
                        dest.rename(target)
            if export:
                folder=base/tag
                Path(tmp).rename(folder)
                return folder
