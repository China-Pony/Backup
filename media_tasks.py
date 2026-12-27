"""Low-priority gallery maintenance. Never write to a library or the album database."""
from collections import Counter
import secrets
import threading
import time
import warnings

import backup as b
import destinations
import folder_store as fs
import gallery
import insights
import large_image
import paged_library
import previews
import virtual_albums

ACTIVE = ('running','paused','stopping')


def inspect_media(path, kind, size, deep, checkpoint=None):
    """A header warning is not evidence of lost pixels. Return only classifications."""
    if not size:
        return 'empty'
    with path.open('rb') as stream:
        head=stream.read(4096)
        if not head:
            return 'changed'
        if not head.strip(b'\x00'):
            while True:
                if checkpoint:
                    checkpoint()
                part=stream.read(1024*1024)
                if not part:
                    return 'zeros'
                if part.strip(b'\x00'):
                    break
    if kind=='视频':
        if not paged_library._container(head):
            return 'format'
        if deep:
            try:
                paged_library.video_frame(path,quick=True)
            except Exception:
                return 'decode'
        return ''
    large=warn=False
    try:
        if path.suffix.lower()=='.dng':
            with gallery.metadata(path):
                pass
        else:
            with warnings.catch_warnings(record=True) as notes:
                warnings.simplefilter('always')
                try:
                    with gallery.Image.open(path) as im:
                        large=im.width*im.height>large_image.LIMIT
                except gallery.Image.DecompressionBombError:
                    large=True
                warn=bool(notes)
            if large:
                large_image.render(path,360,describe=True)
    except Exception:
        return 'limit' if large else 'format'
    if deep:
        try:
            gallery.render_bytes(path,False)
        except Exception:
            return 'decode'
    return 'large' if large else 'metadata' if warn else ''


class Stopped(Exception):
    pass


class MediaTasks:
    """One worker per controller. All file names come from the captured manifest."""
    def __init__(self):
        self.lock=threading.RLock()
        self.thread=None
        self.view=None
        self.location=None
        self.mode=''
        self.status='idle'
        self.token=''
        self.quiet=0
        self.issues=[]
        self.counts=Counter()
        self.info={}

    def foreground(self):
        self.quiet=time.monotonic()+.35

    def active(self):
        return self.status in ACTIVE

    def api(self, c, data):
        # Called under controller lock. Worker never needs that lock.
        action=data.get('action')
        with self.lock:
            same=self.location==c.state['locationId']
            if action=='begin':
                b.check(not self.active() and not c.busy and not c.exiting
                        and not c.power.pending,'请先结束当前任务。')
                mode=data.get('mode')
                edge=data.get('edge',360)
                b.check(mode in ('warm','health') and type(edge) is int and edge in (180,360,1920),
                        '无效的图库任务。')
                if mode=='warm':
                    b.check(c.cache.config['enabled'],'请先启用预览缓存。')
                view=c.view_index(b.ROOT,destinations.check(b.ROOT,c.volume))
                self.begin(c,view,mode,edge,deep=data.get('deep') is True, videos=data.get('videos') is True)
                same=True
            elif action in ('pause','resume','stop'):
                b.check(same and data.get('token')==self.token and self.status in ('running','paused'),
                        '任务状态已变化，请刷新。')
                self.status={'pause':'paused','resume':'running','stop':'stopping'}[action]
            else:
                b.check(action=='status','未知的图库操作。')
            if not same:
                return dict(status='idle',mode='',rows=[],counts={})
            group=data.get('filter','')
            page=data.get('page',0)
            b.check(isinstance(group,str) and type(page) is int and 0<=page<1_000_000,'分页无效。')
            rows=[r for r in self.issues if r[0]==group] if group else self.issues
            return dict(self.info,mode=self.mode,status=self.status,token=self.token,
                        counts=dict(self.counts),totalIssues=len(self.issues),matches=len(rows),
                        rows=rows[page*40:page*40+40])

    def begin(self,c,view,mode,edge=360,names=None,*,deep=False,videos=False):
        with self.lock:
            b.check(not self.active(),'已有图库任务。')
            self.view=view
            self.location=c.state['locationId']
            self.mode=mode
            self.status='running'
            self.token=secrets.token_hex(8)
            self.issues=[]
            self.counts=Counter()
            self.info=dict(done=0,total=0,created=0,skipped=0,failed=0,edge=edge,deep=deep,
                           videos=videos,notice='',background=False)
            self.thread=threading.Thread(target=self._run,args=(c,c.cache.config,names),daemon=True)
            self.thread.start()

    def _checkpoint(self,c,config):
        while True:
            if (self.status=='stopping' or c.exiting or self.location!=c.state['locationId']
                    or b.ROOT!=self.view.root or c.power.pending
                    or self.mode=='warm' and config is not c.cache.config):
                raise Stopped()
            waiting=c.busy or time.monotonic()<self.quiet
            self.info['background']=waiting
            if self.status=='running' and not waiting:
                return
            time.sleep(.1)

    def _run(self,c,config,names):
        try:
            self._scan(c,config,names)
            status='complete'
            notice='任务完成'
        except Stopped:
            status='stopped'
            notice='任务已停止。已生成的缓存可继续使用。' if self.mode=='warm' else '检查已停止，以下为已检查部分。'
        except BufferError:
            status='full'
            notice='缓存容量不足，已保留现有进度。可增加容量后继续补齐。'
        except Exception:
            status='error'
            notice='任务中断，请检查备份盘、清单和缓存目录，然后重试。'
        with self.lock:
            self.info.update(notice=notice,background=False)
            self.status=status

    def _scan(self,c,config,names):
        view=self.view
        warm=self.mode=='warm'
        info=self.info
        files=view.state['files']
        scope=virtual_albums.scope(view.volume,view.state['device'],view.root)
        entries=[]
        for n in (files if names is None else names):
            if n not in files:
                continue
            kind=insights.category(n)
            if kind not in ('照片','视频') or warm and (insights.placeholder(n,files[n][0]) or
                                                      info['videos'] and kind!='视频'):
                continue
            entries.append((n,kind))
        # Prefer recent media when the cache is smaller than the entire collection.
        if warm:
            entries.sort(key=lambda x:float(files[x[0]][1]),reverse=True)
            with c.cache.lock,c.cache.connect(config) as db:
                known={r[0] for r in db.execute('select id from thumb')}
        info['total']=len(entries)
        pending=[]
        def commit():
            if pending:
                count,full=c.cache.fill(pending,config)
                info['created']+=count
                pending.clear()
                if full:
                    raise BufferError()
        for i,(name,kind) in enumerate(entries):
            if self.status!='running' or c.busy:
                commit()
            self._checkpoint(c,config)
            row=files[name]
            entry=(name,row[0],row[2],row[3])
            if warm:
                edge=360 if kind=='视频' else info['edge']
                k=previews.key(scope,entry,edge)
                if k in known:
                    info['skipped']+=1
                    info['done']=i+1
                    continue
            destinations.check(view.root,view.volume)
            problem=''
            raw=None
            try:
                path=fs.safe(fs.LIVE+'/'+name,view.root)
                expected=[row[0],row[3]]
                identity=fs.fingerprint(path,identity=True)
                if not identity or identity[:2]!=expected:
                    problem='changed'
                else:
                    if warm:
                        raw=(paged_library.video_frame(path,quick=True) if kind=='视频' else
                             gallery.render_bytes(path,edge==1920,edge==180))
                    else:
                        problem=inspect_media(path,kind,row[0],info['deep'],lambda:self._checkpoint(c,config))
                    if fs.fingerprint(path,identity=True)!=identity:
                        problem='changed'
            except Stopped:
                raise
            except Exception:
                problem='decode' if warm else 'changed'
            if problem:
                with self.lock:
                    self.issues.append((problem,name,row[0]))
                    self.counts[problem]+=1
                info['failed']+=1
            elif warm:
                pending.append((k,edge,raw))
                known.add(k)
                if len(pending)>=8 or sum(len(item[2]) for item in pending)>2*1024**2:
                    commit()
            info['done']=i+1
        commit()
        view.check_current()
