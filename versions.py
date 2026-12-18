"""Offline file versions. Never use a path supplied by the browser."""
import base64
from datetime import datetime
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import time

import backup as b
import folder_store as fs
import destinations
import resume


TAG = re.compile(r'\d{8}-\d{6}-[0-9a-f]{10}(?:-未提交)?')


def bin_entries(root):
    base = destinations.native(fs.safe(fs.BIN,root))
    if not base.exists():
        return
    def walk(folder, prefix):
        with os.scandir(folder) as children:
            for ent in children:
                b.check(not ent.is_symlink() and not ent.is_junction(), '回收区包含链接，已停止。')
                name = prefix + ent.name
                if ent.is_dir(follow_symlinks=False):
                    yield from walk(folder/ent.name,name+'/')
                else:
                    fs.validate(name)
                    # Windows DirEntry.stat omits the file ID and link count.
                    s = os.stat(ent.path,follow_symlinks=False)
                    b.check(s.st_nlink==1 and ent.is_file(follow_symlinks=False),'回收区文件类型异常。')
                    yield name, [s.st_size,s.st_mtime_ns,s.st_ino]
        b.notify('checkpoint')
    for folder in base.iterdir():
        if TAG.fullmatch(folder.name) and fs.safe(fs.BIN+'/'+folder.name,root).is_dir():
            yield from walk(folder,folder.name+'/')


def snapshot():
    state = fs.load()
    rows = []
    for name,(size,stamp,digest,_,group) in state['files'].items():
        rows.append(dict(name=name, size=size, date=state['groups'][group]['created'],
                         kind='当前版本', tag='', digest=digest))
    for key,fp in bin_entries(b.ROOT):
        tag,name = key.split('/',1)
        info = state.get('versions',{}).get(key,{})
        date = datetime.strptime(tag[:15],'%Y%m%d-%H%M%S').isoformat()
        rows.append(dict(name=name,size=fp[0],date=date,kind=info.get('kind','历史副本'),
                         tag=tag,fp=fp,digest=info.get('sha','')))
    rows.sort(key=lambda r:r['date'],reverse=True)
    return dict(id=secrets.token_hex(12),revision=state['revision'],rows=rows,
                events=list(reversed(state.get('events',[]))))


def path_for(row):
    if row['tag']:
        path = fs.recycle(row['tag'],row['name'])
        s = path.stat()
        b.check([s.st_size,s.st_mtime_ns,s.st_ino]==row['fp'],'回收区已变化，请重新打开。')
    else:
        path = fs.live(row['name'])
    b.check(fs.fingerprint(path) is not None,'文件不存在，请刷新。')
    return path


def selection(report, params):
    ids = params.get('ids')
    b.check(report and params.get('report')==report['id'] and isinstance(ids,list)
            and 0<len(ids)<=500 and all(type(i)==int and 0<=i<len(report['rows']) for i in ids)
            and len(set(ids))==len(ids),'选择已过期或超过 500 项，请重新选择。')
    return [report['rows'][i] for i in ids]


def picture(row):
    path = path_for(row)
    b.check(path.suffix.lower() in ('.jpg','.jpeg','.png','.webp') and row['size']<=25*10**6,
            '仅支持预览 25 MB 内的 JPEG、PNG 和 WebP。')
    with path.open('rb') as f:
        data = f.read(25*10**6+1)
    b.check(len(data)==row['size'],'文件已变更。')
    return dict(data=base64.b64encode(data).decode('ascii'))


def apply(report,params):
    rows = selection(report,params)
    deleting = params['kind']=='purge'
    total = sum(r['size'] for r in rows)
    with resume.exclusive(b.ROOT):
        b.check(fs.load()['revision']==report['revision'] and not fs.safe(fs.JOURNAL).exists(),
                '备份记录已变化，请重新打开。')
        if deleting:
            b.check(all(r['tag'] for r in rows) and params.get('confirm')==report['id'],
                    '仅能在确认后清理回收区文件。')
            for row in rows:
                path=path_for(row)
                b.check(row['digest'] and fs.file_hash(path)==row['digest'],
                        '内容变化或缺少可信摘要，已取消本批清理，请先另存核对。')
            b.notify('phase',label='清理选中的回收区文件',size=total)
            done=0
            for row in rows:
                b.notify('checkpoint')
                current=path_for(row)
                b.check(fs.file_hash(current)==row['digest'],'清理期间内容已变化，已停止。')
                path_for(row).unlink()
                done+=row['size']
                b.notify('bytes',count=done)
            return None
        base=fs.safe('已恢复文件')
        base.mkdir(exist_ok=True)
        b.check(shutil.disk_usage(base).free > total+100000000,'恢复空间不足。')
        b.notify('phase',label='另存并回读历史版本',size=total)
        done=0
        with tempfile.TemporaryDirectory(dir=destinations.native(base),prefix='.pending-') as tmp:
            for row in rows:
                path=path_for(row)
                dest=Path(tmp)/(row['tag'] or fs.LIVE)/row['name']
                dest.parent.mkdir(parents=True,exist_ok=True)
                with dest.open('xb') as out:
                    digest=fs.file_hash(path,out)
                    out.flush()
                    os.fsync(out.fileno())
                b.check((not row['digest'] or row['digest']==digest) and fs.file_hash(dest)==digest,
                        '版本校验不符，未发布恢复文件：'+row['name'])
                s=path.stat()
                os.utime(dest,ns=(s.st_atime_ns,s.st_mtime_ns))
                done+=row['size']
                b.notify('bytes',count=done)
            result=base/(time.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4))
            Path(tmp).rename(result)
        return result
