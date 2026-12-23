"""One-shot manual fan-out and durable pending destinations, independent of albums."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import backup as b
import destinations as ds
import folder_store as fs
import mesh
import migration as mg
import replicas as rp
import resume
import vault
import previews


def folder(c):
    path=c.settings.parent/'relay'
    ds.check(path)
    path.mkdir(exist_ok=True)
    return path


def jobs(c):
    return sorted(folder(c).glob('*.json'))


def status(c):
    rows=[]
    for p in jobs(c):
        j=fs.read(fs.safe(p.name,folder(c)))
        rows.append(dict(id=p.name,source=j['source']['path'],count=len(j['items']),
                         stored=sum('blob' in item for item in j['items'].values()),
                         targets=[m['path'] for m in j['targets']],error=j.get('error','')))
    return dict(rows=rows)


def configure(c,data,plan):
    b.check(plan.mode=='append','多盘分发仅用于只增不删。')
    members=rp.book(c)[1]
    ident=fs.read(fs.safe(rp.IDENTITY))
    source=members[ident['id']]
    b.check(rp.path_of(source)==b.ROOT and ident['device']==plan.device,'请先登记来源。')
    keys=data['keys']
    b.check(keys and len(set(keys))==len(keys) and ident['id'] not in keys,'请勾选其他硬盘。')
    targets=[members[k] for k in keys]
    b.check(all(m['identity']['device']==plan.device for m in targets),'请核对手机身份。')
    cache=None
    if data.get('stage') is True:
        limit=data['limit']
        b.check(type(limit)==int and 1<=limit<=32768,'暂存上限应为 1 至 32768 GiB。')
        root=ds.backup_root(ds.parse(data['path']),fs.LIVE,fs.BIN)
        for m in members.values():
            other=Path(m['path'])
            b.check(not root.is_relative_to(other) and not other.is_relative_to(root),'暂存目录应与备份分开。')
        b.check(root!=Path(root.anchor) and root!=c.settings.parent and root!=folder(c),'请选择独立暂存目录。')
        root.mkdir(parents=True,exist_ok=True)
        marker=fs.safe('.relay-id',root)
        if not marker.exists():
            b.check(not any(root.iterdir()),'请使用空暂存目录。')
            rp.put(marker,secrets.token_hex(16))
        cache=dict(path=str(root),volume=ds.volume(root),id=fs.read(marker),limit=limit*1024**3)
        if data.get('encrypt') is True:
            cache['key']=previews.protect(os.urandom(32)).hex()
    return dict(source=source,targets=targets,cache=cache)


def cache_root(conf):
    root=ds.parse(conf['path'])
    ds.check(root,conf['volume'])
    b.check(fs.read(fs.safe('.relay-id',root))==conf['id'],'暂存目录已改变。')
    return root


def stage(job):
    cfg=job['cache']
    root=cache_root(cfg)
    used=sum(p.stat().st_size for p in root.glob('*.pending'))
    source=rp.path_of(job['source'])
    key=previews.protect(bytes.fromhex(cfg['key']),True) if 'key' in cfg else None
    for n,item in job['items'].items():
        size,_,digest=item['info'][:3]
        budget=size+64+16*(size//vault.BLOCK+1)
        if used+budget>cfg['limit'] or shutil.disk_usage(root).free<budget+100000000:
            continue
        blob=secrets.token_hex(20)+'.pending'
        path=fs.safe(blob,root)
        with vault.staged(path) as out:
            src=fs.safe(fs.LIVE+'/'+n,source)
            if key:
                with src.open('rb') as raw:
                    check=vault.encrypt(key,digest,raw,out)
            else:
                check=fs.file_hash(src,out)
            b.check(check==digest,'暂存来源发生变化。')
        check=vault.decrypt(key,digest,path,size) if key else fs.file_hash(path)
        b.check(check==digest,'暂存校验失败。')
        item['blob']=blob
        used+=path.stat().st_size


def stream(job,n,item,out):
    size,_,digest=item['info'][:3]
    cfg=job['cache']
    if 'blob' not in item:
        src=fs.safe(fs.LIVE+'/'+n,rp.path_of(job['source']))
        return fs.file_hash(src,out)
    path=fs.safe(item['blob'],cache_root(cfg))
    if 'key' in cfg:
        return vault.decrypt(previews.protect(bytes.fromhex(cfg['key']),True),digest,path,size,out)
    return fs.file_hash(path,out)

def write_one(job,m):
    root=rp.path_of(m)
    with resume.exclusive(root),tempfile.TemporaryDirectory(prefix='.pending-transfer-',dir=root) as tmp:
        state=mesh.valid(m)
        ledger=mesh.receipt(root)
        peer=job['source']['identity']['id']
        entries=[]
        for name,item in job['items'].items():
            b.notify('checkpoint')
            info=item['info']
            path=fs.LIVE+'/'+name
            dst=fs.safe(path,root)
            old=state['files'].get(name)
            fp=mg.fingerprint(dst)
            part=None
            found=fs.file_hash(dst) if fp else None
            if found==info[2] and old and old[2]==found:
                continue
            if found!=info[2]:
                proof=ledger.get(peer,{}).get(path)
                b.check(not fp or old and old[2]==found and (found==item['before'] or proof and proof[0]==found),
                        '有待核对的同名文件：'+name)
                part=fs.safe(name,Path(tmp))
                part.parent.mkdir(exist_ok=True,parents=True)
                with part.open('xb') as out:
                    digest=stream(job,name,item,out)
                    out.flush()
                    os.fsync(out.fileno())
                b.check(digest==info[2],'暂存或来源摘要变化。')
                os.utime(part,ns=(info[3],info[3]))
            entries.append((name,info,fp,part))
        if entries:
            mesh.install(m,state,entries,fs.parents(job['items']),'并行分发',mesh.tag())
        for name,item in job['items'].items():
            path=fs.LIVE+'/'+name
            dst=fs.safe(path,root)
            fp=mg.fingerprint(dst)
            b.check(fp and fs.file_hash(dst)==item['info'][2] and mg.fingerprint(dst)==fp,'副本回读异常。')
            ledger.setdefault(peer,{})[path]=[item['info'][2],fp]
        rp.path_of(m)
        rp.put(fs.safe(rp.RECEIPT,root),ledger)


def deliver(path,job):
    errors=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending=[(m,pool.submit(write_one,job,m)) for m in job['targets']]
        for m,task in pending:
            try:
                task.result()
            except Exception as exc:
                errors.append(m['path']+' · '+str(exc)[:150])
            else:
                job['targets'].remove(m)
                rp.put(path,job)
    job['error']=' / '.join(errors)
    rp.put(path,job)
    if not errors:
        for item in job['items'].values():
            if 'blob' in item:
                import re
                b.check(re.fullmatch('[0-9a-f]{40}[.]pending',item['blob']),'无效暂存标识。')
                fs.safe(item['blob'],cache_root(job['cache'])).unlink(missing_ok=True)
        path.unlink()
    return errors


def retry(c,data):
    files={p.name:p for p in jobs(c)}
    b.check(data.get('ticket') in files,'待补齐批次已改变。')
    path=fs.safe(data['ticket'],folder(c))
    job=fs.read(path)
    b.notify('phase',label='补齐已选择的副本')
    errors=deliver(path,job)
    b.check(not errors,'仍有待处理目标：'+' / '.join(errors))
    return '该批次已补齐。'


def batch(c,updates,before):
    import copy
    job=copy.deepcopy(c.relay)
    path=folder(c)/(str(__import__('time').time_ns())+'-'+secrets.token_hex(8)+'.json')
    job['items']={n:dict(info=info,before=before.get(n)) for n,info in updates.items()}
    rp.put(path,job)
    if job['cache']:
        try:
            stage(job)
        except (OSError,ValueError) as exc:
            job['error']=str(exc)
        rp.put(path,job)
    return deliver(path,job)
