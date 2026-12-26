"""Local, non-destructive catalogue. External records never supply media paths to read."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import time

import backup as b
import destinations
import folder_store as fs
import virtual_albums as va


def groups(files):
    """Conservative filename associations, confined to one source directory."""
    buckets = {}
    for name in files:
        base, ext = os.path.splitext(name.casefold())
        if ext in ('.xmp', '.aae', '.thm', '.lrv', '.srt'):
            if os.path.splitext(base)[1] in ('.jpg','.jpeg','.heic','.dng','.mp4'):
                base = os.path.splitext(base)[0]
        elif ext not in ('.dng','.cr2','.nef','.arw','.raw','.jpg','.jpeg','.heic','.heif','.mov','.mp4','.webp','.png'):
            continue
        base = re.sub(r'[_-]burst[_-]?\d+(?:_cover)?$', '', base)
        buckets.setdefault(base, []).append(name)
    result = {}
    for members in buckets.values():
        if len(members)>1:
            for name in members:
                result[name] = members
    return result


def companions(report, entries):
    state = fs.load()
    b.check(state['revision']==report['_revision'] and state['device']==report['_device'], '备份已变化。')
    present = {r[0] for r in entries}
    extra = []
    for name in sorted({n for r in entries for n in report.get('_pairs',{}).get(r[0],())} - present):
        size, _, digest, modified, _ = state['files'][name]
        extra.append((name,size,digest,modified))
    return extra


def clean(fields, rule=False):
    limits = dict(tags=200, note=1000, color=12, status=12, rating=5, star=True)
    if rule:
        limits.update(title=80, year=4, kind=12, camera=120, days=36500, mb=1000000, loose=True)
    b.check(type(fields)==dict and fields.keys()<=limits.keys(),'未知整理字段。')
    for key, value in fields.items():
        limit=limits[key]
        if limit is True:
            ok=type(value)==bool
        elif key in ('rating','mb','days'):
            ok=type(value)==int and 0<=value<=limit
        else:
            ok=type(value)==str and len(value)<=limit
        b.check(ok,'请检查整理字段的长度和范围。')
    if rule:
        va.title(fields.get('title'))
    return fields


def key(row):
    return hashlib.sha256((row[0]+'\0'+row[2]).encode()).hexdigest()


def read(db, scope):
    db.execute('CREATE TABLE IF NOT EXISTS studio(scope TEXT PRIMARY KEY, value TEXT NOT NULL)')
    row=db.execute('SELECT value FROM studio WHERE scope=?',(scope,)).fetchone()
    return json.loads(row[0]) if row else dict(marks={},rules=[],draft=[])


def write(db, scope, obj):
    db.execute('INSERT OR REPLACE INTO studio VALUES(?,?)',(scope,json.dumps(obj,ensure_ascii=False)))


def document(db, scope, obj):
    albums=[]
    for aid, name in db.execute('SELECT id,title FROM album WHERE scope=?',(scope,)):
        albums.append([name,db.execute('SELECT path,size,digest FROM member WHERE album=? ORDER BY id',(aid,)).fetchall()])
    return dict(format='backup-studio-1', albums=albums, **obj)


def files(path, report):
    folder=path.parent/'album-history'/report['_scope']
    destinations.check(folder)
    return folder, sorted(folder.glob('*.catalog.gz'),reverse=True) if folder.exists() else []


def save(path,report,db,obj,folder=None):
    local=folder is None
    if local:
        folder, prior=files(path,report)
    folder.mkdir(parents=True,exist_ok=True)
    destinations.check(folder)
    payload=json.dumps(document(db,report['_scope'],obj),ensure_ascii=False).encode()
    b.check(len(payload)<=128*1024**2,'相册索引超过 128 MiB。')
    name=time.strftime('%Y%m%d-%H%M%S-')+str(time.time_ns())+'.catalog.gz'
    out=folder/name
    with out.open('xb') as stream:
        stream.write(gzip.compress(payload,compresslevel=1))
        stream.flush()
        os.fsync(stream.fileno())
    if local:
        for old in prior[19:]:
            if re.fullmatch(r'\d{8}-\d{6}-\d+\.catalog\.gz',old.name) and old.is_file() and not old.is_symlink():
                old.unlink()
    return str(out)


def unpack(source):
    try:
        destinations.check(source.parent)
        b.check(source.is_file() and not source.is_symlink() and not source.is_junction()
                and source.name.endswith('.catalog.gz') and source.stat().st_size<=132*1024**2,'请选择有效的 .catalog.gz 文件。')
        with gzip.open(source,'rb') as stream:
            payload=stream.read(128*1024**2+1)
        b.check(len(payload)<=128*1024**2,'索引太大。')
        doc=json.loads(payload)
        assert_format=doc['format']=='backup-studio-1'
        b.check(assert_format and type(doc['albums'])==list and type(doc['rules'])==list
                and type(doc['marks'])==dict and type(doc['draft'])==list,'索引格式错误。')
        for item in doc['rules']:
            clean(item,True)
        for ref in [*doc['marks'],*doc['draft']]:
            b.check(re.fullmatch('[a-f0-9]{64}',ref),'引用无效。')
        for item in doc['marks'].values():
            clean(item)
        for title, members in doc['albums']:
            va.title(title)
            b.check(type(members)==list,'相册格式错误。')
            for name,size,digest in members:
                fs.validate(name)
                b.check(type(size)==int and 0<=size<2**63 and re.fullmatch('[a-f0-9]{64}',digest),'引用无效。')
        return doc
    except Exception as exc:
        raise ValueError('相册索引文件无效或无法读取。') from exc


def view(obj, report):
    keys=report['_keys']
    return dict(marks={i:obj['marks'][k] for i,k in enumerate(keys) if k in obj['marks']},
                rules=obj['rules'],draft=[report['_positions'][k] for k in obj['draft'] if k in report['_positions']])


def initialize(path,report,*,library=None):
    # Static entry keys can be reused. Always reload drafts, marks and rules from SQLite.
    if library is not None and library.studio_keys and library.studio_keys[0] is report['entries']:
        _,report['_keys'],report['_positions']=library.studio_keys
    else:
        report['_keys']=[key(e) for e in report['entries']]
        report['_positions']={k:i for i,k in enumerate(report['_keys'])}
        if library is not None and library.gallery and library.gallery['entries'] is report['entries']:
            library.studio_keys=(report['entries'],report['_keys'],report['_positions'])
    if report.get('_device'):
        report['studio']=dict(marks={},rules=[],draft=[])
    if report.get('_device') and path.exists():
        with va.database(path,True) as db:
            report['studio']=view(read(db,report['_scope']),report)


def snapshot(path, report):
    if path.exists():
        with va.database(path,True) as db:
            save(path,report,db,read(db,report['_scope']))


def action(path,report,data):
    scope=report['_scope']
    op=data['action']
    b.check(report['_device'],'请先打开备份库。')
    with va.database(path,True) as db:
        obj=read(db,scope)
        if op=='history':
            return dict(files=[str(p) for p in files(path,report)[1]])
        if op=='share':
            folder=destinations.parse(data.get('folder'))
            va.destination(folder,destinations.volume(folder))
            return dict(file=save(path,report,db,obj,folder))
        if op=='draft':
            rows=va.selection(data.get('selection'),len(report['entries']))
            obj['draft']=[report['_keys'][i] for i in rows]
            write(db,scope,obj)
            report['studio']['draft']=rows
            return dict(draft=rows)
        b.check(data.get('version')==report['collectionVersion'],'相册已变化，请刷新。')
        save(path,report,db,obj)
        if op=='mark':
            patch=clean(data.get('fields'))
            rows=va.selection(data.get('selection'),len(report['entries']))
            b.check(rows,'请先选择照片。')
            for i in rows:
                obj['marks'].setdefault(report['_keys'][i],{}).update(patch)
        elif op=='rule':
            rule=clean(data.get('fields'),True)
            b.check(not any(r['title']==rule['title'] for r in obj['rules']),'规则名称已存在。')
            obj['rules'].append(rule)
        elif op=='dropRule':
            i=data.get('index')
            b.check(type(i)==int and 0<=i<len(obj['rules']),'规则已变化。')
            obj['rules'].pop(i)
        elif op=='import':
            doc=unpack(destinations.parse(data.get('file')))
            for title,members in doc['albums']:
                new=title
                n=1
                while db.execute('SELECT 1 FROM album WHERE scope=? AND folded=?',(scope,new.casefold())).fetchone():
                    n+=1
                    new=title[:63].rstrip()+f' ({n})'
                aid=va.token()
                db.execute('INSERT INTO album VALUES(?,?,?,?,?)',(aid,scope,new,new.casefold(),va.token()))
                db.executemany('INSERT INTO member(album,path,size,digest) VALUES(?,?,?,?)',((aid,*r) for r in members))
            obj['marks'].update(doc['marks'])
            obj['draft']=doc['draft']
            for rule in doc['rules']:
                if rule not in obj['rules']:
                    obj['rules'].append(rule)
        else:
            raise ValueError('未知整理操作。')
        write(db,scope,obj)
        result=dict(studio=view(obj,report),collections=va.read_all(db,report,inspected=va.MemberCheck()))
        save(path,report,db,obj)
    report.update(result)
    return result
