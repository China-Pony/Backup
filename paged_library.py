"""Read-only slices for large libraries. Content is always resolved from the live index."""
from contextlib import closing
from datetime import datetime
import base64
import secrets
import sqlite3

import backup as b
import destinations
import gallery
import incremental
import insights
import mobile_index
import previews
import virtual_albums

LIMIT=60
ORDERS={'new':'stamp desc,id desc','old':'stamp,id','big':'bytes desc,id desc'}


def media(files):
    for i,(name,row) in enumerate(files.items()):
        if not i%1024:
            b.notify('checkpoint')
        kind=insights.category(name)
        if kind in ('照片','视频'):
            yield name,row,kind


def prepare(db,view):
    db.execute('pragma trusted_schema=off')
    db.execute('pragma cache_size=-8192')
    db.execute('create table if not exists meta (key text)')
    fingerprint=mobile_index.key(view.key)
    if db.execute('select key from meta').fetchone()==(fingerprint,):
        return
    b.notify('phase',label='首次生成分页索引')
    db.execute('begin immediate')
    db.execute('drop table if exists media')
    db.execute('create table media(id integer primary key,name text,fold text,stamp real,bytes integer,kind text)')
    db.executemany('insert into media(name,fold,stamp,bytes,kind) values(?,?,?,?,?)',
                   ((name,name.casefold(),float(v[1]),v[0],k) for name,v,k in media(view.state['files'])))
    db.execute('create index newest on media(stamp,id)')
    db.execute('create index largest on media(bytes,id)')
    db.execute('create index types on media(kind,stamp,id)')
    db.execute('delete from meta')
    db.execute('insert into meta values(?)',(fingerprint,))
    db.commit()


def page(settings,view,params):
    order=params.get('order','new')
    offset=params.get('offset',0)
    term=params.get('term','')
    kind=params.get('filter','')
    b.check(order in ORDERS and type(offset)==int and 0<=offset<2**31
            and isinstance(term,str) and len(term)<=256 and kind in ('','照片','视频'),'分页条件无效。')
    path=settings.parent/'scan-v1'/('pages-'+mobile_index.key(view.key[:2])+'.sqlite3')
    incremental.validate(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with closing(sqlite3.connect(path,timeout=1)) as db,db:
            prepare(db,view)
            cond=[]
            values=[]
            if kind:
                cond.append('kind=?')
                values.append(kind)
            if term:
                cond.append('instr(fold,?)>0')
                values.append(term.casefold())
            source=' from media'+(' where '+' and '.join(cond) if cond else '')
            total=db.execute('select count(*)'+source,values).fetchone()[0]
            offset=min(offset,max(0,(total-1)//LIMIT*LIMIT))
            names=db.execute('select name'+source+' order by '+ORDERS[order]+' limit ? offset ?',
                             (*values,LIMIT,offset)).fetchall()
    except sqlite3.Error as exc:
        raise ValueError('分页索引异常。可打开完整图库，退出后清理 .local/scan-v1。') from exc
    items=[]
    entries=[]
    kinds=[]
    for (name,) in names:
        v=view.state['files'].get(name)
        b.check(v is not None,'分页索引已变化，请刷新。')
        entries.append((name,v[0],v[2],v[3]))
        kinds.append(insights.category(name))
        try:
            date=datetime.fromtimestamp(float(v[1])).isoformat(' ',timespec='seconds')
        except (OSError,OverflowError,ValueError):
            date=''
        items.append([name,v[0],date,False])
    view.check_current()
    return dict(id=secrets.token_hex(12),items=items,entries=entries,kinds=kinds,collections=[],
                canCollect=False,collectionVersion=secrets.token_hex(12),_device=view.state['device'],
                _scope=virtual_albums.scope(view.volume,view.state['device']),_volume=view.volume,
                page=dict(total=total,offset=offset,limit=LIMIT,order=order,term=term,filter=kind))


def video_frame(path):
    # Windows Media Foundation only. Do not interpret a playlist through FFmpeg.
    import cv2
    cap=cv2.VideoCapture(str(path),cv2.CAP_MSMF)
    try:
        b.check(cap.isOpened(),'无法打开视频')
        width,height=cap.get(3),cap.get(4)
        b.check(0<width*height<=35000000,'视频尺寸无效')
        count=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        best=None
        score=-1
        for pos in (.12,.35,.62):
            if count>1:
                cap.set(cv2.CAP_PROP_POS_FRAMES,int(count*pos))
            ok,frame=cap.read()
            if ok:
                h,w=frame.shape[:2]
                ratio=min(1,360/max(h,w))
                small=cv2.resize(frame,(max(1,int(w*ratio)),max(1,int(h*ratio))))
                contrast=cv2.cvtColor(small,cv2.COLOR_BGR2GRAY).std()
                if contrast>score:
                    score,best=contrast,small
        b.check(best is not None,'没有可读画面')
        ok,jpeg=cv2.imencode('.jpg',best)
        b.check(ok,'无法编码预览')
        return jpeg.tobytes()
    finally:
        cap.release()


def warm(cache,view,edge,names=None):
    config=cache.config
    b.check(config['enabled'] and edge in (180,360,1920),'请先启用磁盘缓存并选择尺寸。')
    scope=virtual_albums.scope(view.volume,view.state['device'])
    files=view.state['files']
    if names is not None:
        files={n:files[n] for n in names if n in files}
    b.notify('phase',label='预生成缺失的照片和视频封面')
    done=failed=0
    with cache.lock,cache.connect(config) as db:
        known={k for k, in db.execute('select id from thumb where edge in (?,360)',(edge,))}
    for i,(name,v,kind) in enumerate(media(files)):
        b.notify('checkpoint')
        if not i%16:
            b.notify('photos',count=i,total=len(files))
        entry=(name,v[0],v[2],v[3])
        size=360 if kind=='视频' else edge
        key=previews.key(scope,entry,size)
        if key in known:
            continue
        destinations.check(view.root,view.volume)
        path=None
        try:
            path=gallery.photo_path(entry)
            raw=(video_frame(path) if kind=='视频' else
                 base64.b64decode(gallery.render(path,size==1920,size==180)['data']))
            gallery.photo_path(entry)
        except Exception:
            failed+=1
            continue
        cache.put(key,size,raw,config)
        b.check(not cache.warning,cache.warning)
        known.add(key)
        done+=1
    view.check_current()
    return f'生成 {done} 个预览，跳过 {failed} 个不可解码或已变化的文件。'


def coverage(cache,view):
    config=cache.config
    b.check(config['enabled'],'请先启用缓存。')
    scope=virtual_albums.scope(view.volume,view.state['device'])
    with cache.lock,cache.connect(config) as db:
        present={k for k, in db.execute('select id from thumb')}
    counts={k:0 for k in (180,360,1920,'video','photos','videos')}
    for n,v,kind in media(view.state['files']):
        entry=(n,v[0],v[2],v[3])
        if kind=='视频':
            counts['videos']+=1
            counts['video']+=int(previews.key(scope,entry,360) in present)
        else:
            counts['photos']+=1
            for edge in (180,360,1920):
                counts[edge]+=int(previews.key(scope,entry,edge) in present)
    return counts
