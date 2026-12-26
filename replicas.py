"""Explicit replica membership, per-peer receipts and immutable preview tokens."""
from pathlib import Path
import secrets
import backup as b
import destinations as ds
import folder_store as fs
import migration as mg
import resume

IDENTITY='.replica-id.json'
RECEIPT='.replica-verified.json'


def put(path,data):
    resume.replace(path,fs.envelope(data))
    b.check(fs.read(path)==data,'副本记录回读失败。')


def path_of(member):
    root=ds.parse(member['path'])
    ds.check(root,member['volume'])
    b.check(ds.backup_root(root,fs.LIVE,fs.BIN)==root,'请选择备份根目录。')
    b.check(fs.read(fs.safe(IDENTITY,root))==member['identity'],'副本身份已变化，请重新登记。')
    return root


def book(c):
    path=c.settings.with_name('replicas.json')
    return path,fs.read(path) if path.exists() else {}


def register(c,value):
    ds.check(b.ROOT,c.volume)
    device=fs.load()['device']
    b.check(device,'请先打开已有原图备份。')
    path,members=book(c)
    for root in (b.ROOT,ds.parse(value)):
        volume=ds.check(root)
        b.check(ds.backup_root(root,fs.LIVE,fs.BIN)==root and root.parent!=root,'请指定独立备份文件夹。')
        for m in members.values():
            other=Path(m['path'])
            b.check(other==root or not (other.is_relative_to(root) or root.is_relative_to(other)),'备份目录不能嵌套。')
        root.mkdir(parents=True,exist_ok=True)
        with resume.exclusive(root):
            for name in (mg.MARK,fs.JOURNAL):
                b.check(not fs.safe(name,root).exists(),'请先恢复未完成的备份。')
            s=fs.load(root)
            b.check(s['device']==device or not s['device'] and all(p.name in (IDENTITY,'.backup.lock') for p in root.iterdir()),
                    '请使用同一手机的备份或空目录。')
            marker=fs.safe(IDENTITY,root)
            if not marker.exists():
                put(marker,dict(id=secrets.token_hex(16),device=device))
            ident=fs.read(marker)
            key=ident['id']
            b.check(ident['device']==device and len(key)==32 and all(x in '0123456789abcdef' for x in key),'副本标识不匹配。')
            if key in members and Path(members[key]['path'])!=root:
                b.check(volume==members[key]['volume'] and not Path(members[key]['path']).exists(),'检测到重复副本，请勿复制身份文件。')
            members[key]=dict(identity=ident,path=str(root),volume=volume)
            put(path,members)


def selected(c,keys):
    ds.check(b.ROOT,c.volume)
    device=fs.load()['device']
    members=book(c)[1]
    b.check(isinstance(keys,list) and keys and len(keys)==len(set(keys)),'请勾选目标副本。')
    src=fs.read(fs.safe(IDENTITY))
    b.check(src['device']==device and path_of(members[src['id']])==b.ROOT,'请重新登记来源。')
    rows=[members[k] for k in keys]
    b.check(all(m['identity']['device']==device and path_of(m)!=b.ROOT for m in rows),'请选择同组的其他副本。')
    return rows


def panel(c,data):
    op=data.get('action')
    if op in ('albumPreview','albumUndo','albumCommit'):
        import album_sync
        return album_sync.manual(c,data)
    if op=='register':
        register(c,data['path'])
    if op=='forget':
        path,members=book(c)
        members.pop(data['key'])
        put(path,members)
    ds.check(b.ROOT,c.volume)
    source=fs.load()
    import redundancy
    rows=[]
    for key,m in book(c)[1].items():
        if m['identity']['device']!=source['device']:
            continue
        row=dict(id=key,path=m['path'],source=Path(m['path'])==b.ROOT,online=False)
        try:
            row['checked']=redundancy.previous(c,m).get('checked','')
        except (ValueError,OSError):
            row['checked']='记录不可读'
        try:
            root=path_of(m)
            s=fs.load(root)
            row.update(online=True,count=len(s['files']),version=s['revision'],
                       changes=len(s.get('events',[])),pending=fs.safe(mg.MARK,root).exists())
        except (OSError,ValueError,KeyError):
            pass
        rows.append(row)
    return dict(rows=rows,inspection=redundancy.config(c)[1].get(source['device'],{}),safety=getattr(c,'coverage',None),report=getattr(c,'replica_report',None),source=str(b.ROOT),
                history=[{k:e.get(k) for k in ('date','kind','added','changed')} for e in source.get('events',[])[-30:][::-1]])


def risk(items):
    return (sum(r[0] in ('更新并保留旧版','替换并保留旧版') for r in items)>=50
            or any(r[1].lower().endswith(('.locked','.encrypted','.crypt','.lockbit','.cryptolocker')) for r in items))


def run(c,data):
    report=getattr(c,'replica_report',None)
    if data['mode'] in ('apply','distribute') and report and report.get('risk'):
        b.check(data.get('ackRisk')==report['id'],'同步变化异常，请核对后再次确认。')
    result=perform(c,data)
    if data['mode'] in ('mesh','preview'):
        c.replica_report['risk']=risk(c.replica_report['items'])
    return result


def perform(c,data):
    mode=data['mode']
    if mode=='inspect':
        import redundancy
        return redundancy.inspect(c,data)
    if mode in ('mesh','distribute'):
        import mesh
        return mesh.preview(c,data) if mode=='mesh' else mesh.apply(c,data)
    keys=data['keys']
    rows=selected(c,keys)
    if mode=='preview':
        b.check(len(rows)==1,'请选择一个目标。')
        m=rows[0]
        plan=mg.compare(dict(path=m['path'],volume=m['volume']),fast=True,deep=data.get('deep') is True)
        c.replica_plan=(keys,plan)
        c.replica_report=dict(keys=keys,id=plan['id'],title=m['path'],warning=plan['warning'],
                              size=plan['size'],skip=plan['skipped'],reuse=plan['reuse'],
                              items=[r[:3] for r in plan['items'] if r[0]!='跳过'])
        return '比较完成，打开多盘同步中心核对变化。'
    if mode=='apply':
        b.check(getattr(c,'replica_plan',None),'请重新预览。')
        saved,plan=c.replica_plan
        b.check(saved==keys and data.get('token')==plan['id'],'请重新预览。')
        c.replica_plan=None
        c.replica_report=None
        mg.execute(plan)
        return '增量同步完成。未改变相册整理记录。'
    raise ValueError('无效的同步操作。')
