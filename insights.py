"""Read-only storage summaries and verified phone space recommendations."""
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import secrets
import time

import backup as b
import destinations
import folder_store as fs
import migration
import versions


VIDEO=set('mp4 m4v mov mkv avi webm flv 3gp 3gpp 3g2 ts mts m2ts mpeg mpg wmv vob asf rmvb insv 360'.split())


def category(name):
    # Media names are relative strings. Avoid constructing a WindowsPath per file.
    leaf=name.rpartition('/')[2].rpartition('\\')[2]
    stem,_,ext=leaf.rpartition('.')
    ext=ext.lower() if stem else ''
    if ext in VIDEO:
        return '视频'
    if ext in ('xmp','aae'):
        return '配套文件'
    return '照片' if ext in b.MEDIA else '其他'


def placeholder(name,size):
    """Presentation only. Never discard a path from a backup or a collection."""
    return size==0 or size<32 and (name.startswith('.') or '/.' in name)


def month(stamp):
    try:
        t=float(stamp)
        if t>0:
            date=datetime.fromtimestamp(t)
            return f'{date.year:04d}-{date.month:02d}'
    except (OSError,ValueError,OverflowError):
        pass
    return '未知'


def origin(folder):
    parts=set(folder.casefold().split('/'))
    if parts & {'com.tencent.mm','micromsg','wechat','weixin','微信'}:
        return '微信'
    if parts & {'com.tencent.mobileqq','qq','qq_images','qqfile_recv'}:
        return 'QQ'
    if parts & {'screenshots','screenshot','截屏'}:
        return '截图'
    if parts & {'screenrecorder','screenrecordings','录屏'}:
        return '录屏'
    if folder.casefold().startswith('dcim/camera/') or folder.casefold()=='dcim/camera':
        return '相机'
    return '其他或未知'


def summarize(rows):
    groups={key:defaultdict(lambda:[0,0]) for key in ('types','years','months','folders','sources','apps')}
    folders={}
    for name,size,stamp in rows:
        folder=name.rsplit('/',1)[0]
        key=month(stamp)
        if folder not in folders:
            parts=folder.split('/')
            source='/'.join(parts[:3] if folder.startswith('Android/media/') else parts[:2])
            folders[folder]=(source,origin(folder))
        source,app=folders[folder]
        for table,label in zip(groups.values(),(category(name),key[:4],key,folder,source,app),strict=True):
            entry=table[label]
            entry[0]+=1
            entry[1]+=size
    result={}
    for key,table in groups.items():
        data=[[label,*value] for label,value in table.items()]
        data.sort(key=lambda r:r[0] if key in ('months','years') else r[2],reverse=True)
        result[key]=data
    return dict(count=len(rows),size=b.total(rows),groups=result,
                largest=sorted(rows,key=lambda r:r[1],reverse=True)[:30])


def stats(rows=None, *, state=None, index_only=False):
    if state is None:
        state=fs.load()
    if not index_only:
        local,_=fs.local_tree()
    items=state['files']
    disk=[]
    content=Counter()
    for name,(size,stamp,digest,modified,_) in items.items():
        if index_only or local.get(name)==[size,modified]:
            disk.append([name,size,stamp])
            if size:
                content[size,digest]+=1
    trash=[] if index_only else [fp[0] for _,fp in versions.bin_entries(b.ROOT)]
    history=[g['created'] for g in state['groups'].values()]
    history.extend(e['date'] for e in state.get('events',[]))
    result=dict(id=secrets.token_hex(12),date=time.strftime('%Y-%m-%d %H:%M:%S'),
                local=summarize(disk),indexOnly=index_only,abnormal=len(items)-len(disk),trash=sum(trash),trashCount=len(trash),
                last=max(history,default=''),duplicates=sum((n-1)*key[0] for key,n in content.items()),
                extra=sum(n-1 for n in content.values()),phone=None)
    if rows is not None:
        pending=[]
        for name,size,stamp in rows:
            old=items.get(name)
            if not old or old[:2]!=[size,stamp] or not index_only and local.get(name)!=[size,old[3]]:
                pending.append([name,size,stamp])
        result.update(phone=summarize(rows),pending=len(pending),pendingBytes=b.total(pending))
    return result


def inspect_root(root,device,*,state=None):
    b.check(not fs.safe(fs.JOURNAL,root).exists() and not fs.safe(migration.MARK,root).exists(),
            '该位置有未完成的操作，请先恢复。')
    if state is None:
        state=fs.load(root)
    b.check(state['device'] in (None,device),'备份属于另一部手机，已停止核对。')
    return state


def match(root,state,row,digest):
    name,size,_=row
    entry=state['files'].get(name)
    if not entry:
        return '未备份'
    if size!=entry[0] or digest!=entry[2]:
        return '原件已变化'
    try:
        path=fs.safe(fs.LIVE+'/'+name,root)
        fp=fs.fingerprint(path)
        if fp is None:
            return '副本缺失'
        if fp[0]!=size or fs.file_hash(path)!=digest:
            return '副本异常'
    except (ValueError,OSError):
        return '无法读取'
    return '已核对'


def space(rows,device,locations,days):
    """Never use a cached successful scan as permission to remove an original."""
    b.check(type(days)==int and days in (0,90,180,365,730),'无效的时间范围。')
    states=[inspect_root(path,device) for path,_,_ in locations]
    now=time.time()
    chosen=[r for r in rows if r[1]>0 and category(r[0]) in ('照片','视频')
            and 0<float(r[2])<=now-days*86400]
    eligible=[r for r in chosen if r[0] in states[0]['files'] and
              states[0]['files'][r[0]][0]==r[1] and not locations[0][2]]
    b.notify('phase',label='逐个核对手机原件及本地副本',size=b.total(eligible))
    verified={}
    done=0
    for group in b.groups(eligible,512*1024**2):
        for row,digest in zip(group,b.original_hashes(group),strict=True):
            verified[row[0]]=[match(root,state,row,digest) if not warning else '磁盘风险'
                              for (root,_,warning),state in zip(locations,states)]
            done+=row[1]
            b.notify('bytes',count=done)
    items=[]
    for name,size,stamp in chosen:
        if name not in states[0]['files']:
            label='未备份'
        elif locations[0][2]:
            label='磁盘风险'
        elif name not in verified:
            label='原件已变化'
        else:
            matches=verified[name]
            label=matches[0]
            if label=='已核对':
                label='双盘已核对' if len(matches)==2 and matches[1]=='已核对' else '单盘已核对'
        items.append([label,name,size,month(stamp),verified.get(name,[])])
    for (root,volume,_),state in zip(locations,states):
        destinations.check(root,volume)
        b.check(inspect_root(root,device)['revision']==state['revision'],'备份记录已变化，请重新核对。')
    items.sort(key=lambda r:(r[0]!='双盘已核对',-r[2]))
    return dict(id=secrets.token_hex(12),date=time.strftime('%Y-%m-%d %H:%M:%S'),days=days,
                locations=[str(r) for r,_,_ in locations],warnings=[w for _,_,w in locations if w],
                rows=items,excluded=len(rows)-len(items))
