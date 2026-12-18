"""Opt-in, local-only image index. One transaction per image for resumable jobs."""
from contextlib import closing,contextmanager
import json
import sqlite3
import time
from pathlib import Path

import backup as b
import destinations
import gallery
import virtual_albums as albums
import vision_models as models


def config(data):
    threads=data.get('threads',2)
    b.check(type(threads)==int and threads in (1,2,4,8),'无效计算线程数。')
    return dict(enabled=data.get('enabled') is True,threads=threads,
                gpu=data.get('gpu') is True,slow=data.get('slow') is True)


@contextmanager
def index(home,scope):
    directory=home/'vision'
    destinations.check(directory)
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(scope+'.sqlite3')
    for ext in ('','-journal','-wal','-shm'):
        item=Path(str(path)+ext)
        b.check(not item.is_symlink() and not item.is_junction() and
                (not item.exists() or item.is_file() and item.stat().st_nlink==1),'分析索引路径不安全。')
    try:
        with closing(sqlite3.connect(path)) as db,db:
            db.execute('PRAGMA secure_delete=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            db.executescript('''
              CREATE TABLE IF NOT EXISTS photo(digest TEXT PRIMARY KEY, quality TEXT, words TEXT, vector BLOB, detected INTEGER);
              CREATE TABLE IF NOT EXISTS person(id INTEGER PRIMARY KEY, name TEXT, vector BLOB);
              CREATE TABLE IF NOT EXISTS face(id INTEGER PRIMARY KEY, digest TEXT, person INTEGER, box TEXT, suspect INTEGER, vector BLOB);
              CREATE INDEX IF NOT EXISTS by_image ON face(digest);''')
            yield db
    except sqlite3.Error as exc:
        raise ValueError('本地分析索引不可用。') from exc


def add_faces(db,digest,faces,centers):
    import numpy as np
    used=set()
    for vector,box,suspect in faces:
        scores=[(float(vector@v),i) for i,v in centers.items() if i not in used]
        score,pid=max(scores,default=(-1,None))
        raw=vector.tobytes()
        if score<.46:
            pid=db.execute('INSERT INTO person(name,vector) VALUES(?,?)',('',raw)).lastrowid
            centers[pid]=vector
        used.add(pid)
        db.execute('INSERT INTO face(digest,person,box,suspect,vector) VALUES(?,?,?,?,?)',
                   (digest,pid,json.dumps(box),int(suspect),raw))
    db.execute('UPDATE photo SET detected=1 WHERE digest=?',(digest,))


def analyze(home,cfg,report,params):
    from vision_engine import Engine,embed,ocr,pixels,quality,np
    features=params.get('features')
    b.check(isinstance(features,list) and features and all(n in (*models.MODELS,'quality') for n in features),
            '请选择分析项目。')
    b.notify('phase',label='校验并加载本机模型')
    selected=albums.selection(params['selection'],len(report['entries'])) if 'selection' in params else range(len(report['entries']))
    photos=[report['entries'][i] for i in selected if report['kinds'][i]=='照片']
    b.check(photos,'当前范围没有照片。')
    engine=Engine(home/'models',features,cfg['threads'],cfg['gpu'])
    columns=('semantic','quality','ocr','people')
    copied=failed=0
    first=''
    with index(home,report['_scope']) as db:
        centers={pid:np.frombuffer(raw,dtype='float32') for pid,raw in db.execute('SELECT id,vector FROM person')}
        b.notify('phase',label='正在本机分析照片')
        for i,entry in enumerate(photos):
            b.notify('checkpoint')
            destinations.check(b.ROOT,report['_volume'])
            digest=entry[2]
            row=db.execute('SELECT vector,quality,words,detected FROM photo WHERE digest=?',(digest,)).fetchone()
            todo=set(features) if not row else {k for k,x in zip(columns,row) if x is None and k in features}
            if todo:
                try:
                    image=pixels(gallery.photo_path(entry))
                    with db:
                        db.execute('INSERT OR IGNORE INTO photo(digest) VALUES(?)',(digest,))
                        if 'quality' in todo:
                            db.execute('UPDATE photo SET quality=? WHERE digest=?',(json.dumps(quality(image)),digest))
                        if 'ocr' in todo:
                            db.execute('UPDATE photo SET words=? WHERE digest=?',(ocr(*engine.ocr,image),digest))
                        if 'semantic' in todo:
                            db.execute('UPDATE photo SET vector=? WHERE digest=?',(embed(engine.model,image).tobytes(),digest))
                        if 'people' in todo:
                            add_faces(db,digest,engine.faces.detect(image),centers)
                        gallery.photo_path(entry)
                    copied+=1
                except Exception as exc:
                    failed+=1
                    first=first or str(exc)[:130]
                    if 'people' in todo:
                        centers={pid:np.frombuffer(raw,dtype='float32') for pid,raw in db.execute('SELECT id,vector FROM person')}
                if cfg['slow']:
                    time.sleep(.2)
            b.notify('photos',count=i+1,total=len(photos))
    b.check(failed<len(photos),'本批照片分析未完成。'+first)
    return f'新增分析 {copied} 张，复用 {len(photos)-copied-failed} 张，失败 {failed} 张。'+first


def names(db):
    return {i:name or f'人物 {i}' for i,name in db.execute('SELECT id,name FROM person')}


def edit(db,report,data):
    i=data.get('index')
    b.check(type(i)==int and 0<=i<len(report['entries']),'请选择照片。')
    digest=report['entries'][i][2]
    fid=data.get('face')
    found=db.execute('SELECT person,vector FROM face WHERE digest=? AND id=?',(digest,fid)).fetchone()
    b.check(found,'请刷新照片。')
    if data['action']=='rename':
        name=data.get('name')
        b.check(isinstance(name,str) and 0<len(name.strip())<=50,'请填写人物名称。')
        db.execute('UPDATE person SET name=? WHERE id=?',(name.strip(),found[0]))
    else:
        target=data.get('target')
        b.check(type(target)==int and (target in names(db) or target==0),'人物不存在。')
        if not target:
            target=db.execute("INSERT INTO person(name,vector) VALUES('',?)",(found[1],)).lastrowid
        db.execute('UPDATE face SET person=? WHERE id=?',(target,fid))
        other=db.execute('SELECT vector FROM face WHERE person=? LIMIT 1',(found[0],)).fetchone()
        if other:
            db.execute('UPDATE person SET vector=? WHERE id=?',(other[0],found[0]))
        else:
            db.execute('DELETE FROM person WHERE id=?',(found[0],))


def search(db,report,data,home,cfg):
    import numpy as np
    mode=data.get('mode')
    text=data.get('text','')
    b.check(type(text)==str and len(text)<=180,'搜索词过长。')
    text=text.strip()
    wanted=data.get('persons',[])
    b.check(type(wanted)==list and all(type(x)==int for x in wanted),'人物条件无效。')
    if mode in ('semantic','ocr'):
        b.check(text,'请输入搜索词。')
    if mode=='semantic':
        from vision_engine import query
        vector=query(home/'models',text,cfg['threads'],cfg['gpu'])
    people={}
    for digest,pid,suspect in db.execute('SELECT digest,person,suspect FROM face'):
        people.setdefault(digest,{})[pid]=suspect
    scores={}
    fields='vector' if mode=='semantic' else 'words' if mode=='ocr' else 'NULL'
    for digest,q,extra in db.execute(f'SELECT digest,quality,{fields} FROM photo'):
        faces=people.get(digest,{})
        if not all(pid in faces for pid in wanted):
            continue
        quality=json.loads(q) if q else {}
        flags=quality.get('flags',[])
        if any(faces.values()):
            flags.append('疑似闭眼')
        if mode=='semantic':
            if not extra:
                continue
            rank=float(vector@np.frombuffer(extra,dtype='float32'))
        elif mode=='ocr':
            if text.casefold() not in (extra or '').casefold():
                continue
            rank=0
        else:
            if mode=='issues' and not flags or mode=='people' and not faces:
                continue
            if mode in ('quality','best','ranked') and not q:
                continue
            rank=quality.get('score',0)-(15 if any(faces.values()) else 0)
        scores[digest]=(rank,flags)
    matched={i:scores[e[2]] for i,e in enumerate(report['entries']) if e[2] in scores}
    order=sorted(matched,key=lambda i:matched[i][0],reverse=True)
    labels={}
    if mode in ('best','ranked'):
        order=[]
        for number,group in enumerate(report['groups'],1):
            ranked=sorted((i for i in group if i in matched),
                          key=lambda i:matched[i][0],reverse=True)
            for rank,i in enumerate(ranked[:1] if mode=='best' else ranked):
                order.append(i)
                labels[i]=f'第 {number} 组 · '+('推荐' if rank==0 else f'第 {rank+1} 名')
    if mode=='semantic':
        order=order[:100]
    return dict(rows=order,labels=labels,flags={i:matched[i][1] for i in order if matched[i][1]})


def api(home,cfg,report,data):
    op=data.get('action')
    folder=home/'models'
    b.check(report and report['id']==data.get('id') and report.get('_device'),'请先打开本地相册。')
    if op=='status':
        result=dict(settings=cfg,models=models.status(folder),names={},counts=[0]*4)
        if cfg['enabled']:
            with index(home,report['_scope']) as db:
                result.update(names=names(db),counts=db.execute(
                    'SELECT count(quality),count(vector),count(words),count(detected) FROM photo').fetchone())
        return result
    if op=='remove':
        models.remove(folder,data.get('model'))
        return {}
    b.check(cfg['enabled'] or op=='clear','请先启用本地分析。')
    with index(home,report['_scope']) as db:
        if op=='clear':
            db.executescript('BEGIN;DELETE FROM face;DELETE FROM person;DELETE FROM photo;COMMIT;')
            return {}
        if op=='search':
            return search(db,report,data,home,cfg)
        if op in ('rename','move'):
            edit(db,report,data)
            return {}
        if op=='details':
            i=data.get('index')
            b.check(type(i)==int and 0<=i<len(report['entries']),'请选择照片。')
            digest=report['entries'][i][2]
            row=db.execute('SELECT quality,words FROM photo WHERE digest=?',(digest,)).fetchone()
            faces=db.execute('SELECT id,person,box,suspect FROM face WHERE digest=? ORDER BY id',(digest,)).fetchall()
            return dict(quality=json.loads(row[0]) if row and row[0] else None,words=row[1] if row else '',
                        faces=faces,names=names(db) if faces else {})
    raise ValueError('未知分析操作。')
