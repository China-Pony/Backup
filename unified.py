"""Unified offline directory of registered libraries. Never modifies a member."""
import base64
from contextlib import contextmanager, closing
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time
import shutil

import backup as b
import destinations as ds
import folder_store as fs
import gallery
import insights
import incremental
import migration
import mobile_index
import previews
import replicas as rp
import virtual_albums as va

LIMIT=36


@contextmanager
def database(c):
    path=c.settings.parent/'unified-v1.sqlite3'
    incremental.guard_database(path,c.settings.parent)
    try:
        with closing(sqlite3.connect(path,timeout=3)) as db,db:
            db.row_factory=sqlite3.Row
            db.executescript('''
                pragma trusted_schema=off;
                pragma cache_size=-12288;
                create table if not exists source(id text primary key,generation text,seen text,items integer);
                create table if not exists media(
                  rid integer primary key,member text,name text,fold text,sha text,
                  bytes integer,stamp real,mtime integer,kind text,device text);
                create index if not exists path_index on media(device,fold,sha);
                create index if not exists content_index on media(sha,member);
                create index if not exists owners on media(member);
                create table if not exists session(token text);
            ''')
            yield db
    except sqlite3.Error as exc:
        raise ValueError('统一索引不可用。请退出后移走 .local/unified-v1.sqlite3 并重新收录。') from exc


def locate(m,drives):
    old=Path(m['path'])
    matches=[]
    for drive in drives:
        if drive['volume']!=m['volume'] or drive['network']:
            continue
        candidate=dict(m,path=str(Path(drive['path']).joinpath(*old.parts[1:])))
        try:
            rp.path_of(candidate)
            matches.append(candidate)
        except (OSError,ValueError,KeyError,TypeError):
            pass
    b.check(len(matches)==1,'离线或身份不唯一')
    return matches[0]


def index_rows(db,key,state):
    def rows():
        parts=set()
        for i,(n,v) in enumerate(state['files'].items()):
            if not i%2048:
                b.notify('checkpoint')
            fs.validate(n,parts)
            kind=insights.category(n)
            if kind in ('照片','视频'):
                b.check(len(v[2])==64 and bytes.fromhex(v[2]).hex()==v[2],'文件摘要异常')
                yield key,n,n.casefold(),v[2],v[0],float(v[1]),v[3],kind,state['device']
    db.execute('delete from media where member=?',(key,))
    return db.executemany('insert into media(member,name,fold,sha,bytes,stamp,mtime,kind,device) values(?,?,?,?,?,?,?,?,?)',rows()).rowcount


def regroup(db):
    db.execute('drop table if exists groups_v1')
    db.create_function('is_placeholder',2,insights.placeholder,deterministic=True)
    db.execute('''create table groups_v1 as
        select sha,coalesce(min(case when skip=0 then rid end),min(rid)) as first_id,
        count(distinct member) as disks,count(*) as paths,
        max(stamp) as newest,0 as conflict,min(skip) as placeholder from
        (select sha,rid,member,stamp,case when bytes<32 then is_placeholder(name,bytes)
            else 0 end as skip from media) group by sha''')
    db.execute('create index group_placeholders on groups_v1(placeholder,newest,first_id)')
    db.execute('create unique index groups_sha on groups_v1(sha)')
    db.execute('create index groups_time on groups_v1(newest,first_id)')
    db.execute('''update groups_v1 set conflict=1 where sha in
               (select m.sha from media m join
               (select device,fold from media group by device,fold having min(sha)<>max(sha)) p
               on p.device=m.device and p.fold=m.fold)''')


def refresh(c):
    registry=rp.book(c)[1]
    if not registry and not (c.settings.parent/'unified-v1.sqlite3').exists():
        raise ValueError('请先在多盘同步中心登记副本。')
    token=secrets.token_hex(12)
    members={}
    drives=None
    dirty=False
    with database(c) as db:
        db.execute('begin immediate')
        previous={r['id']:r for r in db.execute('select * from source')}
        for key in previous.keys()-registry.keys():
            db.execute('delete from media where member=?',(key,))
            db.execute('delete from source where id=?',(key,))
            dirty=True
        for key,m in registry.items():
            b.notify('phase',label='收录原图索引 · '+m['path'])
            old=previous.get(key)
            member=dict(m,online=False,seen=old['seen'] if old else '',items=old['items'] if old else 0)
            members[key]=member
            db.execute('savepoint per_disk')
            try:
                b.check(key==m['identity']['id'],'登记异常')
                try:
                    root=rp.path_of(m)
                except (ValueError,OSError,KeyError,TypeError):
                    if drives is None:
                        drives=ds.drives()
                    m=locate(m,drives)
                    root=rp.path_of(m)
                b.check(not fs.safe(fs.JOURNAL,root).exists() and not fs.safe(migration.MARK,root).exists(),
                        '未完成事务')
                path=fs.safe(fs.INDEX,root)
                raw=path.read_bytes() if path.exists() else None
                b.check(raw or not old or not old['items'],'有历史数据但索引已丢失')
                generation=mobile_index.key([m['identity'],m['volume'],hashlib.sha256(raw or b'').hexdigest()])
                count=member['items']
                if not old or generation!=old['generation']:
                    state=fs.manifest(raw)
                    b.check(state['device'] in (None,m['identity']['device']),'手机不符')
                    count=index_rows(db,key,state)
                    dirty=True
                    del state
                rp.path_of(m)
                seen=time.strftime('%Y-%m-%d %H:%M:%S')
                db.execute('insert or replace into source values(?,?,?,?)',(key,generation,seen,count))
                member.update(m,online=True,items=count,seen=seen)
            except (ValueError,OSError,KeyError,TypeError,OverflowError,IndexError):
                db.execute('rollback to per_disk')
            db.execute('release per_disk')
        if dirty or 'placeholder' not in {col[1] for col in db.execute('pragma table_info(groups_v1)')}:
            b.notify('phase',label='合并相同内容并检查同名冲突')
            regroup(db)
        db.execute('delete from session')
        db.execute('insert into session values(?)',(token,))
    c.union_view=dict(id=token,members=members,location=c.state['locationId'])
    c.update(unified=token)
    return '已更新统一图库，离线记录仅供浏览。'


def validate(c,data):
    view=getattr(c,'union_view',None)
    b.check(view and view['location']==c.state['locationId'] and data.get('id')==view['id'],'统一图库已变化，请重新打开。')
    return view


def item(row):
    return {k:row[k] for k in ('rid','member','name','bytes','kind','sha','stamp')}


def page(db,data):
    term=data.get('term','')
    mode=data.get('filter','all')
    offset=data.get('offset',0)
    b.check(isinstance(term,str) and len(term)<=256 and mode in ('all','only','conflict','duplicate')
            and type(offset)==int and 0<=offset<2**31,'筛选条件无效。')
    hidden=db.execute('select count(*) from groups_v1 where placeholder=1').fetchone()[0]
    conditions=[] if data.get('placeholders') is True or not hidden else ['g.placeholder=0']
    params=[]
    if term or data.get('disk'):
        q='select sha from media where instr(fold,?)>0'
        params.append(term.casefold())
        if data.get('disk'):
            q+=' and member=?'
            params.append(data['disk'])
        conditions.append('g.sha in ('+q+')')
    if mode!='all':
        conditions.append(dict(only='g.disks=1',conflict='g.conflict=1',duplicate='g.paths>1')[mode])
    source=' from groups_v1 g'+(' where '+' and '.join(conditions) if conditions else '')
    total=db.execute('select count(*)'+source,params).fetchone()[0]
    offset=min(offset,max(0,(total-1)//LIMIT*LIMIT))
    rows=[]
    for g in db.execute('select *'+source+' order by newest desc,first_id desc limit ? offset ?',(*params,LIMIT,offset)):
        r=db.execute('select * from media where rid=?',(g['first_id'],)).fetchone()
        rows.append(dict(item(r),locations=g['disks'],paths=g['paths'],conflict=bool(g['conflict'])))
    return dict(total=total,offset=offset,limit=LIMIT,rows=rows,placeholderCount=hidden)


def candidates(db,rid,related=False):
    b.check(type(rid)==int and 0<rid<2**63,'索引无效。')
    r=db.execute('select * from media where rid=?',(rid,)).fetchone()
    b.check(r,'该项已变化')
    if related:
        return db.execute('''select * from media where sha in
          (select y.sha from media x join media y on y.device=x.device and y.fold=x.fold where x.sha=?)
          order by sha,name,member''',(r['sha'],)).fetchall()
    return db.execute('select * from media where sha=? order by rid<>?',(r['sha'],rid)).fetchall()


def source(m,row,full=False):
    b.check(m['online'] and m['identity']['device']==row['device'],'副本离线')
    root=rp.path_of(m)
    b.check(not fs.safe(fs.JOURNAL,root).exists() and not fs.safe(migration.MARK,root).exists(),'副本事务未完成')
    if full:
        state=fs.load(root)
        v=state['files'].get(row['name'])
        b.check(state['device']==row['device'] and v and (v[0],v[2],v[3])==(row['bytes'],row['sha'],row['mtime']),
                '副本记录已更新，请刷新。')
    path=fs.safe(fs.LIVE+'/'+row['name'],root)
    b.check(fs.fingerprint(path)==[row['bytes'],row['mtime']],'文件已变化')
    return path


def resolve(view,rows):
    for row in rows:
        try:
            return row,source(view['members'][row['member']],row)
        except (OSError,ValueError,KeyError,TypeError):
            continue
    raise ValueError('没有可读的在线原件，请接入副本并刷新。')


def key(m,row,edge):
    scope=va.scope(m['volume'],row['device'],Path(m['path']))
    return previews.key(scope,(row['name'],row['bytes'],row['sha'],row['mtime']),edge)


def request(c,data):
    view=validate(c,data)
    action=data.get('action')
    members=view['members']
    with database(c) as db:
        b.check(db.execute('select 1 from session where token=?',(view['id'],)).fetchone(),'请重新打开统一图库。')
        if action=='page':
            return dict(page(db,data),id=view['id'],drives=[dict(id=k,**{f:m[f] for f in ('path','online','seen','items')})
                       for k,m in members.items()])
        rows=candidates(db,data.get('rid'),action=='detail')
    if action=='detail':
        return dict(rows=[item(row) for row in rows])
    if action=='video':
        row,path=resolve(view,rows)
        b.check(row['kind']=='视频','请选择视频。')
        return path
    b.check(action=='image','未知图库操作。')
    large=data.get('large') is True
    for row in rows:
        m=members[row['member']]
        for edge in ((1920,) if large else (360,180,1920)):
            payload=c.cache.get(key(m,row,edge))
            if payload:
                return dict(data=payload,cached=True,edge=edge)
    try:
        row,path=resolve(view,rows)
    except ValueError:
        if large:
            return request(c,dict(data,large=False))
        raise
    config=c.cache.config
    if row['kind']=='视频':
        import paged_library
        raw=paged_library.video_frame(path)
        edge=360
    else:
        raw=base64.b64decode(gallery.render(path,large)['data'])
        edge=1920 if large else 360
    b.check(source(members[row['member']],row)==path,'原件已变化，请刷新。')
    c.cache.put(key(members[row['member']],row,edge),edge,raw,config)
    return dict(data=base64.b64encode(raw).decode(),cached=False,edge=edge)


def export(c,data):
    view=validate(c,data)
    b.check(data.get('confirm') is True,'请先确认另存版本。')
    parent=ds.parse(data['path'])
    va.destination(parent,data['volume'])
    b.check(parent.is_dir() and not any((p/rp.IDENTITY).exists() for p in (parent,*parent.parents)),
            '请选择备份目录之外的现有文件夹。')
    with database(c) as db:
        b.check(db.execute('select 1 from session where token=?',(view['id'],)).fetchone(),'统一图库已变化。')
        rows=candidates(db,data.get('rid'),True)
    selected={}
    for r in rows:
        selected.setdefault(r['sha'],[]).append(r)
    b.check(shutil.disk_usage(parent).free>sum(v[0]['bytes'] for v in selected.values())+100000000,'空间不足。')
    output=parent/('版本对比-'+secrets.token_hex(6))
    output.mkdir()
    for i,group in enumerate(selected.values(),1):
        b.notify('checkpoint')
        va.destination(output,data['volume'])
        folder=output/str(i)
        folder.mkdir()
        for row in group:
            m=view['members'][row['member']]
            pending=folder/('.partial-'+secrets.token_hex(8))
            try:
                path=source(m,row,True)
                with pending.open('xb') as dest:
                    digest=fs.file_hash(path,dest)
                    dest.flush()
                    os.fsync(dest.fileno())
                b.check(digest==row['sha'] and fs.file_hash(pending)==digest,'另存校验失败')
                source(m,row,True)
                va.destination(folder,data['volume'])
                target=fs.safe(row['name'].split('/')[-1],folder)
                b.check(not target.exists(),'目标冲突')
                pending.rename(target)
                break
            except (OSError,ValueError,KeyError,TypeError):
                if pending.exists():
                    raise ValueError('另存未完成，原件未动。请核对临时文件：'+str(pending))
        else:
            raise ValueError('有版本离线或已变化，已停止。已完成副本保留在 '+str(output))
    return f'已校验并另存 {len(selected)} 个不同版本：{output}'
