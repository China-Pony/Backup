"""Read-only phone album catalog. Only folder_store can publish backup files."""
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import backup as b
import folder_store as fs
import insights
import policies

OWNERS=('Pictures/Gallery/owner','MIUI/Gallery/cloud/owner')
SYSTEM={'dcim/camera':'相机','dcim/screenshots':'截图','pictures/screenshots':'截图',
        'dcim/screenrecorder':'录屏','movies/screenrecordings':'录屏',
        'dcim/screen recordings':'录屏','movies/screen recordings':'录屏',
        'pictures/screenrecord':'录屏','dcim/screenrecord':'录屏','dcim/screenrecords':'录屏',
        'movies/screenrecorder':'录屏','pictures/screenrecordings':'录屏',
        'pictures/screenshots and screen recordings':'截图与录屏','pictures/screenshot':'截图',
        'dcim/screenshot':'截图','dcim/100andro':'相机','dcim/100media':'相机',
        'download':'下载','downloads':'下载','.':'内部存储根目录'}
APP_NAMES={'weixin':'微信','wechat':'微信','qq':'QQ','qq_images':'QQ','qqfile_recv':'QQ',
           'whatsapp images':'WhatsApp 图片','whatsapp video':'WhatsApp 视频',
           'telegram':'Telegram','instagram':'Instagram','facebook':'Facebook'}


def parent_of(name):
    return name.rpartition('/')[0] or b.ROOT_MEDIA


def buckets(items):
    """MediaStore supplies display hints only. It can never add a path to a backup."""
    allowed={parent_of(n).casefold():parent_of(n) for n in items}
    if not b.features()['media']:
        return {}
    cmd=('content query --uri content://media/external_primary/file --projection relative_path:bucket_display_name '
         '--where "(media_type=1 OR media_type=3) AND is_pending=0 AND is_trashed=0"')
    try:
        raw=b.tool(b.shell(cmd),timeout=45).decode()
    except (OSError,ValueError,subprocess.SubprocessError):
        return {}
    result={}
    for line in raw.splitlines():
        match=re.fullmatch(r'Row: \d+ relative_path=(.+)/, bucket_display_name=([^/\\]{1,180})',line)
        if match and match[1].casefold() in allowed and match[2] not in ('NULL','.','..'):
            result[allowed[match[1].casefold()]]=match[2]
    return result


def key(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def policy(state):
    return key([b.normalize_roots(state['roots']),state['allFiles'],state['rules']])


def cache(settings, volume):
    return settings.parent/('mobile-'+key([str(b.ROOT).casefold(),volume])+'.json')


def visible(path):
    return all(not part.startswith('.') and part.casefold() not in ('hiddenalbum','secretalbum')
               for part in path.split('/'))


def personal(path):
    if any(path.casefold().startswith(base.casefold()+'/') for base in OWNERS):
        return True
    root,_,leaf=path.casefold().partition('/')
    return (root in ('dcim','pictures') and bool(leaf) and '/' not in leaf and path.casefold() not in SYSTEM
            and leaf not in APP_NAMES and leaf not in ('gallery','download','cache','thumbnails','camera')
            and '.' not in leaf)


def media(name):
    return insights.category(name) in ('照片','视频') and visible(name)


def favorites():
    command=('content query --uri content://media/external_primary/file --projection _data '
             '--where "(media_type=1 OR media_type=3) AND is_trashed=0 AND is_pending=0 AND is_favorite=1"')
    text=b.tool(b.shell(command),timeout=45).decode().strip()
    if text=='No result found.':
        return set()
    b.check(text,'未收到收藏清单。')
    names=set()
    for i,line in enumerate(text.splitlines()):
        match=re.fullmatch(r'Row: (\d+) _data=/(?:storage/emulated/\d+|sdcard)/(.+)',line)
        b.check(match and int(match[1])==i and b.valid_folder(match[2]),'系统收藏列表不可读。')
        names.add(match[2].casefold())
    return names


def read(path, device, state):
    try:
        obj=fs.read(path)
        if (obj['version']==1 and obj['scope']==policy(state) and
                (not device or obj['device']==device)):
            return obj
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return None


def capture(path, device, state, rows, subset=None, *, refresh_labels=True):
    """Collect only selected media metadata. Never use this cache as a backup plan."""
    items={n:[s,t] for n,s,t in rows if media(n)}
    old=read(path,device,state)
    prior={parent_of(n) for n in (old or {}).get('items',{})}
    prior.update((old or {}).get('dirs',()))
    dirs={n for n in rows.directories if visible(n) and (personal(n) or n.casefold() in SYSTEM or n in prior)}
    if subset:
        if not old:
            return
        prefixes=tuple(r+'/' for r in subset)
        items.update({n:v for n,v in old['items'].items() if not n.startswith(prefixes)
                      and not (b.ROOT_MEDIA in subset and '/' not in n)})
        dirs.update(n for n in old['dirs'] if n not in subset and not n.startswith(prefixes))
    b.notify('phase',label='读取手机相册与系统收藏')
    try:
        b.check(b.features()['media'],'系统媒体库不可用。')
        stars=favorites()
        favorites_ok=True
    except (OSError,ValueError,subprocess.SubprocessError):
        stars={n.casefold() for n in old['stars']} if old else set()
        favorites_ok=False
    # The MediaStore labels query returns one line per photo. A normal backup
    # already has an authoritative file list. Only the explicit album refresh
    # needs to discover display aliases. New paths get their real folder names.
    if subset or not refresh_labels:
        folders={parent_of(name) for name in items}
        labels={p:v for p,v in (old or {}).get('labels',{}).items() if p in folders}
    else:
        labels=buckets(items)
    b.notify('checkpoint')
    b.check(b.connect()==device,'手机已更换，未保存本次相册清单。')
    data=dict(version=1,device=device,scope=policy(state),items=items,dirs=sorted(dirs),labels=labels,
              stars=sorted(n for n in items if n.casefold() in stars),favoritesOK=favorites_ok,
              date=old['date'] if subset else time.strftime('%Y-%m-%d %H:%M:%S'))
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        name=Path(tmp.name)
    try:
        name.write_bytes(fs.envelope(data))
        os.replace(name,path)
    finally:
        name.unlink(missing_ok=True)
    return data


def selection(report, request, device, state):
    """A scope is valid only for the active album report, library and policy."""
    b.check(report and isinstance(request,dict) and request.get('id')==report['id']
            and report.get('_mobileDevice')==device and report.get('_mobileScope')==policy(state),
            '手机、设置或相册清单已变化，请重新读取手机相册。')
    paths=b.normalize_roots(request.get('paths'))
    allowed={g['path'] for g in report['mobile']['groups'] if g['selectable']}
    roots=b.normalize_roots(state['roots'])
    b.check(all(p in allowed and (p==b.ROOT_MEDIA or visible(p)) and not policies.excluded(state['rules'],p)
                and any(p==r or p.startswith(r+'/') for r in roots) for p in paths),
            '只能选择当前备份范围内的手机实体相册。')
    return paths


def from_inventory(rows,device,stamp,old):
    """In-memory, display-only projection of a recent complete inventory."""
    items={n:[size,modified] for n,size,modified in rows if media(n)}
    previous=old or {}
    prior=set(previous.get('dirs',()))
    dirs={n for n in rows.directories if visible(n) and (personal(n) or n.casefold() in SYSTEM or n in prior)}
    return dict(device=device,items=items,dirs=sorted(dirs),
                stars=[n for n in previous.get('stars',()) if n in items],
                favoritesOK=False,fromScan=True,labels=previous.get('labels',{}),
                date=time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(stamp)))


def build(report, snapshot, state, *, disk=None, index_only=False):
    if disk is None:
        disk=fs.load()
    b.check(disk['revision']==report['_revision'],'备份内容已变化，请刷新。')
    files=disk['files']
    if index_only:
        local,local_dirs=files,set(disk['directories'])
    else:
        local,local_dirs=fs.local_tree()
    actual={name:i for i,(name,size,digest,mtime) in enumerate(report['entries'])
            if (index_only or local.get(name)==[size,mtime]) and visible(name)}
    items=snapshot['items'] if snapshot else {}
    stars=set(snapshot['stars']) if snapshot else set()
    roots=b.normalize_roots(state['roots'])
    prefixes=tuple(r+'/' for r in roots if r!=b.ROOT_MEDIA)
    loose=b.ROOT_MEDIA in roots
    def in_scope(name):
        return (name.startswith(prefixes) or loose and b.covers(b.ROOT_MEDIA,name)) and not policies.excluded(state['rules'],name,files[name][0])
    saved={n for n in actual if in_scope(n)}
    matched={n for n in items if n in actual and files[n][:2]==items[n]}
    todo=items.keys()-matched
    groups=[]
    changes={}
    if snapshot:
        for name in todo:
            status='新增' if name not in files else '已变化' if name in local else '待补传'
            changes[name]=[status,name,items[name][0],files[name][0] if name in files else None]
        for name in saved-items.keys():
            changes[name]=['仅电脑',name,files[name][0],None]
    report['_mobileChanges']=changes
    report['_mobileStars']=stars
    # A file can occur in the summary, videos, favorites and several ancestors.
    videos={name for name in items.keys()|saved if insights.category(name)=='视频'}
    def group(label,category,path,phone,pc,selectable=False):
        pending=phone & todo
        indices=sorted((actual[n] for n in pc),key=lambda i:report['items'][i][2],reverse=True)
        cover=next((i for i in indices if report['kinds'][i]=='照片'),indices[0] if indices else None)
        basis=phone if snapshot else pc
        video_count=len(basis & videos)
        size=sum(items[n][0] if snapshot else files[n][0] for n in basis)
        groups.append(dict(label=label,category=category,path=path,rows=indices,cover=cover,
                           offlineOnly=bool(snapshot and path and not selectable),
                           count=len(basis),videos=video_count,size=size,pending=len(pending),
                           pendingBytes=sum(items[n][0] for n in pending),
                           extra=len(pc-phone) if snapshot else 0,selectable=selectable,
                           new=bool(path and path!=b.ROOT_MEDIA and path not in local_dirs and selectable)))
    all_phone=set(items)
    group('全部媒体','汇总','',all_phone,saved)
    group('手机收藏','汇总','',stars,stars & matched)
    group('视频','汇总','',all_phone & videos,saved & videos)
    directories=set(snapshot['dirs'] if snapshot else ())
    offline_dirs={p for p in local_dirs.intersection(disk['directories']) if personal(p) and visible(p)
                  and any(p==r or p.startswith(r+'/') for r in roots) and not policies.excluded(state['rules'],p)}
    current=directories | {parent_of(n) for n in items}
    paths=current | offline_dirs | {parent_of(n) for n in saved}
    # Include descendants in folder totals because the backup engine recurses.
    def folders(names):
        result=defaultdict(set)
        for name in names:
            parent=parent_of(name)
            while parent:
                if parent in paths:
                    result[parent].add(name)
                parent=parent.rpartition('/')[0]
        return result
    phone,pc=folders(items),folders(saved)
    for path in sorted(paths):
        label=SYSTEM.get(path.casefold())
        category='我的相册' if personal(path) else '系统相册' if label else '其他应用'
        if not label:
            leaf=path.split('/')[-1]
            label=APP_NAMES.get(leaf.casefold()) or (snapshot or {}).get('labels',{}).get(path) or leaf
        group(label,category,path,phone[path],pc[path],path in current)
    # Folder suggestions use relative names and sizes. They never authorize a move.
    former=defaultdict(list)
    incoming=defaultdict(list)
    if snapshot:
        for g in groups:
            path=g['path']
            if not path:
                continue
            if g['offlineOnly'] and pc[path]:
                former[tuple(sorted((n[len(path):],files[n][0]) for n in pc[path]))].append(path)
            if g['new'] and phone[path]:
                incoming[tuple(sorted((n[len(path):],items[n][0]) for n in phone[path]))].append(g)
        for signature,candidates in incoming.items():
            if len(candidates)==1 and len(former[signature])==1:
                candidates[0]['possibleSource']=former[signature][0]
    report['_mobileDevice']=snapshot['device'] if snapshot else None
    report['_mobileScope']=policy(state)
    report['mobile']=dict(date=snapshot['date'] if snapshot else '',groups=groups,indexOnly=index_only,
                          fromScan=bool(snapshot and snapshot.get('fromScan')),
                          favoritesOK=bool(snapshot and snapshot['favoritesOK']),
                          matched=len(matched),saved=len(saved),roots=roots)


def changes(report,index):
    group=report['mobile']['groups'][index]
    def include(name):
        if group['path']:
            return b.covers(group['path'],name)
        if group['label']=='手机收藏':
            return name in report['_mobileStars']
        if group['label']=='视频':
            return insights.category(name)=='视频'
        return True
    return [row for name,row in sorted(report['_mobileChanges'].items()) if include(name)]
