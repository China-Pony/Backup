"""Local backup controller. All phone and disk work runs on one background worker."""
from datetime import datetime
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time

import backup as b
from adb_stream import Disconnected
import destinations
import health
import insights
import library_view
import incremental
import paged_library
import media_tasks
import photo_safety
import unified
from types import SimpleNamespace
import gallery
import studio
import previews
import mobile_index as mobile
import android_compat as compat
import vision
import vision_models
import base64
import virtual_albums as albums
import task_tools
import maintenance
import migration
import replicas
import relay
import versions
import disaster
import policies
import product
import wireless
import vault
import reuse
import folder_store as files
import resume
import phone_restore as handback
import platform_tools
import timing


RECONNECT_SECONDS = 120
MAX_RETRIES = 3


def phone_info():
    # Use just the requested fields. Do not expose adb serials in browser responses.
    cmd = ('getprop ro.product.marketname; getprop ro.product.model; '
           'getprop ro.build.version.release; getprop ro.mi.os.version.name; '
           'dumpsys battery; df -k /sdcard/')
    data = b.tool(b.shell(cmd), timeout=10).decode('utf8', errors='replace').splitlines()
    market, model, android, os_version = (data+['']*4)[:4]
    info = dict(model=market.strip() or model.strip(), android=android.strip(), os=os_version.strip())
    fields = dict(line.strip().split(': ',1) for line in data[4:] if ': ' in line.strip())
    level, scale = fields.get('level',''), fields.get('scale','100')
    if level.isdigit() and scale.isdigit() and int(scale):
        info.update(battery=round(100*int(level)/int(scale)),
                    charging=fields.get('status') in ('2','5'))
    for line in data[4:]:
        match = re.search(r'^\S+\s+(\d+)\s+\d+\s+(\d+)\s+\d+%', line)
        if match:
            info.update(total=int(match[1])*1024, free=int(match[2])*1024)
    return info


def connection_error(message):
    raw = message.lower()
    if 'unauthorized' in raw or 'not authorized' in raw:
        return 'authorize', '请在手机上允许这台电脑进行 USB 调试。'
    if 'more than one' in raw or 'multiple devices' in raw:
        return 'multiple', '检测到多部 USB 手机，请只保留要备份的那一部。'
    if 'no device' in raw or 'not found' in raw:
        return 'offline', '请接入 USB 数据线，解锁手机并开启 USB 调试。'
    return 'interrupted', '连接未就绪。请解锁手机，重新插拔数据线后再检测。'


def describe(records):
    return [dict(id=i, name=path.stem, date=meta.get('created', ''),
                 count=len(meta['rows']), size=meta['bytes'], checked=meta.get('checked'),
                 native=bool(meta.get('native')),
                 strict=meta.get('originals_checked', False))
            for i, (path, meta) in reversed(list(enumerate(records)))]


def record_at(records, index):
    b.check(type(index) is int and 0 <= index < len(records), '请刷新备份记录。')
    return records[index]


def volume_notice(path, anchor):
    """Display a local inspection finding only while its volume is mounted."""
    try:
        if path.is_file():
            finding = json.loads(path.read_text(encoding='utf8'))
            if finding['volume'] and finding['volume'] == os.stat(anchor).st_dev:
                return str(finding['message'])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return ''


def local_catalog(root, view=None):
    """Only read manifests, including when previewing a different drive."""
    b.check(not files.safe(migration.MARK,root).exists(),'此位置迁移未完成，请从原位置重新比较并继续。')
    live = files.safe(files.LIVE, root)
    recycle = files.safe(files.BIN, root)
    journal = files.safe(files.JOURNAL, root).exists()
    for path in (live, recycle):
        b.check(not path.exists() or path.is_dir(), '备份目录与文件重名：' + path.name)
    try:
        state = view.state if view is not None else files.load(root)
        if live.exists() and not state['device'] and not journal:
            b.check(not any(live.iterdir()), '已有「当前备份」但缺少索引，请先找回 .folder-index.json。')
        records = b.catalog(root) + (view.records() if view is not None else files.records(root,state))
        number = state['seq'] + 1
        pending = any(p.is_file() and (p.parent/'progress.json').is_file()
                      for p in root.glob(f'.resume-*/pack-{number:06}.tar'))
        return records, dict(packs=describe(records), resumeHint=pending,
                             legacy=any(not m.get('native') for _, m in records),
                             indexed=bool(state['device']), interrupted=journal)
    except (TypeError, KeyError, IndexError, AttributeError, json.JSONDecodeError) as exc:
        raise ValueError('无法识别此位置的备份清单，请核对目录或检查清单是否损坏。') from exc


def recover(record, index):
    path, meta = record
    rows = meta['rows']
    b.check(type(index) is int and 0 <= index < len(rows), '请重新查找文件。')
    name, size, stamp = rows[index]
    # Never interpret an archive path as a local destination. No extractall or overwrite.
    leaf = name.split('/')[-1]
    reserved = (os.path.isreserved(leaf) if hasattr(os.path, 'isreserved')
                else PureWindowsPath(leaf).is_reserved())  # Python 3.12
    b.check(leaf and not re.search(r'[<>:"/\\|?*\x00-\x1f]', leaf)
            and not leaf.endswith((' ', '.')) and not reserved,
            '文件名不能在 Windows 使用，请用归档工具另存。')
    dest = files.safe('已恢复文件')
    dest.mkdir(exist_ok=True)
    b.check(shutil.disk_usage(dest).free > size + 100_000_000, '恢复空间不足。')
    b.notify('phase', label='校验并恢复文件', size=size if meta.get('native') else meta['bytes'])
    with tempfile.TemporaryDirectory(dir=destinations.native(dest), prefix='.pending-') as temp:
        stage = Path(temp)
        with (stage/leaf).open('xb') as out:
            if meta.get('native'):
                digest = files.file_hash(files.live(name), out)
                expected = meta['hashes'][name]
                b.notify('bytes', count=size)
            else:
                import hashlib
                content=hashlib.sha256()
                class Copy:
                    def write(self,block):
                        content.update(block)
                        return out.write(block)
                with path.open('rb') as src:
                    digest = b.inspect(src, rows, legacy=meta.get('legacy', False), restore=(name, Copy()))
                expected = meta['sha256']
            out.flush()
            os.fsync(out.fileno())
        b.check(digest == expected and (stage/leaf).stat().st_size == size,
                '文件校验未通过，没有发布恢复文件。')
        readback=files.file_hash(stage/leaf)
        if meta.get('native'):
            b.check(readback==expected,'恢复文件回读不符。')
        else:
            b.check(readback==content.hexdigest(),'归档恢复文件回读不符。')
        os.utime(stage/leaf, (time.time(), int(str(stamp).split('.')[0])))
        folder = dest/(time.strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(3))
        b.notify('checkpoint')
        stage.rename(folder)
    return folder


class Stopped(Exception):
    pass


class Controller:
    def __init__(self, settings=None):
        self.settings = settings or b.HERE/'.local'/'settings.json'
        pref = json.loads(self.settings.read_text(encoding='utf8')) if self.settings.is_file() else {}
        if 'destination' in pref:
            b.ROOT = destinations.parse(pref['destination'])
        self.volume = pref.get('destinationVolume')
        self.auto_device = pref.get('autoDevice') if self.volume else None
        self.auto_seen = False
        self.next_auto = 0
        self.exiting=False
        self.updating=threading.Lock()
        self.profiles=pref.get('profiles',{})
        self.routed=None
        self.next_patrol=0
        self.activity = pref.get('activity',{})
        self.history = task_tools.History(self.settings.with_name('tasks.json'))
        self.power = task_tools.Countdown()
        self.armed = False
        self.reports = {}
        self.return_scan=self.return_plan=self.return_result=None
        self.gallery_rows={}
        self.library_view=None
        self.stats_rows=None
        self.vision=vision.config(pref.get('vision',{}))
        self.pending_warm=None
        self.media_tasks=media_tasks.MediaTasks()
        self.cache=previews.Cache(self.settings,pref)
        self.album_db = self.settings.with_name('albums.sqlite3')
        self.album_plan = self.exported = None
        self.last_health = 0
        self.health_lock = threading.Lock()
        self.reload_catalog = False
        self.lock = threading.RLock()
        self.busy = False
        self.child = None
        self.stop = threading.Event()
        self.records = []
        self.preview = None
        self.profile = self.timer = None
        self.started = None
        self.restored = None
        self.last_ping = self.last_detail = 0
        self.connected = None
        self.device_info={}
        self.state = dict(**self.location_fields(), sources=b.ROOTS.split(), connection='checking',
                          wireless=bool(b.WIRELESS),version=product.VERSION,language=pref.get('language','zh'),
                          updates=pref.get('updates') is True,autoRestoreCheck=pref.get('autoRestoreCheck',True) is True,
                          tray=pref.get('tray') is True,trayStatus='',standalone=pref.get('standalone',True),
                          theme=pref.get('theme','system'),welcome=pref.get('welcome',not self.settings.exists()),
                          rules=policies.rules(pref.get('rules',{})),patrol=pref.get('patrol',0),
                          mode='mirror' if pref.get('mode') == 'mirror' else 'append',
                          phone={}, paused=False,
                          roots=pref.get('roots',b.ROOTS.split()), allFiles=pref.get('allFiles',False),
                          check=pref.get('check','disk'),
                          connectionInfo='', storage=None, packs=[], preview=None, job=None,
                          returnScan=None,returnPlan=None,returnResult=None,
                          recovered='', problem='', automatic=bool(self.auto_device),
                          album=None,alerts=pref.get('alerts') is True,limit=pref.get('limit',0),
                          stats=None,space=None,autoNote='',interval=pref.get('interval',0),
                          batteryMin=pref.get('batteryMin',0),chargingOnly=pref.get('chargingOnly',False),
                          remind=pref.get('remind',0),
                          audit=None, omissions=None, duplicates=None, health=None, transfer=None, versions=None)
        self.worker = None

    def location_fields(self):
        return dict(destination=str(b.ROOT), drive=b.ROOT.drive or b.ROOT.anchor,
                    root=str(b.ROOT/files.LIVE), binPath=str(b.ROOT/files.BIN),
                    locationId=secrets.token_hex(12))

    def write_settings(self, **changes):
        prefs = {key: self.state[key] for key in ('roots', 'allFiles', 'check', 'mode', 'destination')}
        prefs.update(destinationVolume=self.volume, autoDevice=self.auto_device,activity=self.activity)
        prefs.update({k:self.state[k] for k in ('interval','batteryMin','chargingOnly','remind','alerts','limit')})
        prefs.update(profiles=self.profiles,rules=self.state['rules'],patrol=self.state['patrol'])
        prefs.update({key:self.state[key] for key in ('theme','welcome','standalone','tray','language','updates','autoRestoreCheck')})
        prefs.update(previews=self.cache.config,vision=self.vision)
        prefs.update(changes)
        # Settings edits apply only to the active, explicitly linked library.
        if 'profiles' not in changes and 'destination' not in changes and any(k in changes for k in
                ('autoDevice','roots','rules','mode','allFiles','check','batteryMin','interval','chargingOnly')):
            profiles=dict(self.profiles)
            for key,saved in self.profiles.items():
                if (not saved.get('follow') or Path(saved['path'])!=b.ROOT or
                        saved['volume']!=prefs['destinationVolume']):
                    continue
                options=policies.portable({k:prefs[k] for k in ('roots','allFiles','check','mode','rules')})
                schedule={k:prefs[k] for k in ('interval','batteryMin','chargingOnly','remind')}
                profiles[key]=dict(saved,options=options,schedule=schedule,automatic=prefs.get('autoDevice')==key)
            prefs['profiles']=profiles
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings.with_suffix('.tmp')
        tmp.write_text(json.dumps(prefs, ensure_ascii=False), encoding='utf8')
        tmp.replace(self.settings)
        self.profiles=prefs['profiles']

    def view_index(self, root, volume):
        view=library_view.LibraryView.read(root,volume,self.library_view)
        # A directory picker preview must not evict the active library.
        if root==b.ROOT:
            self.library_view=view
        return view

    def browse_destination(self, value):
        root = destinations.backup_root(destinations.parse(value), files.LIVE, files.BIN)
        identity = destinations.volume(root)
        usage = shutil.disk_usage(root.anchor)
        info = dict(path=str(root), parent=str(root.parent), drive=root.drive or root.anchor,
                    exists=root.exists(), volume=identity, free=usage.free, total=usage.total,
                    notice=volume_notice(self.settings.with_name('volume-warning.json'), root.anchor),
                    children=destinations.children(root, {files.LIVE, files.BIN}), error='')
        try:
            _, fields = local_catalog(root,self.view_index(root,identity))
            info.update(count=sum(p['count'] for p in fields['packs']), batches=len(fields['packs']),
                        indexed=fields['indexed'], legacy=fields['legacy'],
                        pending=fields['resumeHint'], interrupted=fields['interrupted'])
        except (ValueError, OSError) as exc:
            info['error'] = str(exc)
        return info

    def switch_destination(self, data, options=None, *, automatic=None):
        root = destinations.backup_root(destinations.parse(data.get('path')), files.LIVE, files.BIN)
        b.check(isinstance(data.get('volume'), str), '请先检查目标磁盘。')
        identity = destinations.check(root, data['volume'])
        shutil.disk_usage(root.anchor)
        view=self.view_index(root,identity)
        records, fields = local_catalog(root,view)
        if fields['interrupted']:
            b.check(options is None,'请先手动选择保存位置并完成中断恢复。')
            # Only a confirmed selection may recover a journal. Keep the former
            # target and preferences if recovery or re-reading the records fails.
            previous = b.ROOT
            try:
                b.ROOT = root
                files.recover_interrupted()
                view=self.view_index(root,identity)
                records, fields = local_catalog(root,view)
            finally:
                b.ROOT = previous
        destinations.check(root, identity)
        if automatic:
            b.check(options and options['mode']=='append' and not identity.startswith('nas-')
                    and all(m.get('device',automatic)==automatic for _,m in records)
                    and files.load(root)['device'] in (None,automatic),'已暂停此设备的自动计划，请核对备份库。')
        self.write_settings(destination=str(root), destinationVolume=identity, autoDevice=automatic, **(options or {}))
        self.update(**(options or {}))
        self.auto_device=automatic
        self.auto_seen=False
        self.next_auto=0
        self.routed=self.connected
        self.reports.clear()
        self.album_plan=self.exported=None
        self.last_health = 0
        self.update(automatic=bool(automatic),autoNote='',album=None,stats=None,space=None,audit=None, omissions=None, duplicates=None, health=None,
                    transfer=None, versions=None)
        # No worker may own the process-wide transfer target during the switch.
        self.clear_return()
        self.return_result=None
        self.update(returnResult=None)
        self.album_transfer=self.mesh_plan=self.coverage=self.replica_report=self.replica_plan=None
        b.ROOT, self.volume = root, identity
        self.library_view=view
        self.gallery_rows={}
        self.stats_rows=None
        self.records = records
        self.preview = self.profile = self.timer = self.restored = None
        self.reload_catalog = False
        self.update(**self.location_fields(), **fields, preview=None, job=None,
                    recovered='', problem='', storage=None)

    def activity_key(self):
        return str(b.ROOT).casefold()+'|'+str(destinations.volume(b.ROOT))

    def remember(self,key):
        try:
            record=self.activity.setdefault(self.activity_key(),{})
            record[key]=int(time.time())
            self.write_settings()
        except (OSError,ValueError):
            pass

    def snapshot(self):
        with self.lock:
            self.refresh_storage()
            try:
                record=self.activity.get(self.activity_key(),{}) if self.state['storage'] else {}
            except (OSError,ValueError):
                record={}
            self.state['activity']=dict(record)
            last=record.get('backup',0)
            if not last and self.records and self.state['storage']:
                try:
                    latest=max(meta.get('created','') for _,meta in self.records)
                    last=int(datetime.fromisoformat(latest).timestamp())
                    self.state['activity']['backup']=last
                except (TypeError,ValueError,OverflowError,OSError):
                    pass
            days=self.state['remind']
            self.state['due']=bool(days and self.state['storage'] and time.time()-last>=days*86400)
            job = self.state['job']
            if job:
                job = dict(job)
                if self.busy:
                    now = time.monotonic()
                    job['elapsed'] = int(now - self.started)
                    if job.get('waiting'):
                        job['waitSeconds'] = max(0, int(self.reconnect_deadline - now))
                    if self.timer and not self.stop.is_set():
                        job['remaining'] = self.timer.remaining(now)
                        if job['remaining'] is None:
                            job['speed'] = 0
            remaining = max(0,int(self.power.deadline-time.monotonic()+.999)) if self.power.deadline else 120
            profiles=[dict(key=k,name=p['name'],path=p['path'],follow=p.get('follow',False),
                           automatic=p.get('automatic',False),connected=k==self.connected and self.state['connection']=='online')
                      for k,p in self.profiles.items()]
            return dict(self.state, profiles=profiles,busy=self.busy, job=job, armed=self.armed,
                        previewCache=self.cache.config['enabled'],
                        mediaActive=self.media_tasks.mode if self.media_tasks.active() else '',
                        albumDeferred=bool(self.state['album'] and self.reports.get('album',{}).get('deferred')),
                        hasMobileIndex=bool(self.state['album'] and self.reports.get('album',{}).get('mobile')
                                            and not self.reports['album'].get('_newerInventory')),
                        countdown=remaining if self.power.pending else None, logError=self.history.error)

    def factors(self):
        factors = dict(self.profile.factors)
        if self.state['limit']:
            factors['write'] = max(factors.get('write',1), timing.BASE['write'][0]/self.state['limit'])
        return factors

    def update_estimate(self):
        p = self.state['preview']
        if p:
            estimate = timing.preview(p['usbBytes'], p['usbCount'], p['packs'],
                                      'files-'+self.effective_check(p['mode']), self.factors(), p.get('partial'),
                                      p['localWork'])
            self.update(preview=dict(p, estimate=estimate))

    def effective_check(self,mode=None):
        return 'original' if (mode or self.state['mode'])=='mirror' or not b.features()['tar'] or not b.features()['scan'] else self.state['check']

    def refresh_storage(self):
        """Sample only volume metadata, including during transfers and when USB is paused."""
        issue = ''
        try:
            if self.volume is not None and destinations.volume(b.ROOT) != self.volume:
                raise ValueError('磁盘已更换，请在「保存位置」中重新核对选择。')
            usage = shutil.disk_usage(b.ROOT.anchor)
            disk = dict(free=usage.free, total=usage.total, exists=b.ROOT.is_dir(),
                        current=(b.ROOT/files.LIVE).is_dir(), recycle=(b.ROOT/files.BIN).is_dir())
        except (OSError, ValueError) as exc:
            disk = None
            if self.power.pending or self.armed:
                self.power.pending=self.armed=False
                self.history.add('power','warning','备份盘不可用，已取消关机。')
            issue = str(exc) if isinstance(exc, ValueError) else '无法读取备份盘，请检查连接或更改保存位置。'
            if not self.busy and not self.reload_catalog:
                self.reload_catalog = True
                self.library_view=None
                self.gallery_rows={}
                self.stats_rows=None
                self.records = []
                self.clear_return()
                self.preview = self.restored = None
                self.reports.clear()
                self.album_plan=self.exported=None
                self.last_health = 0
                self.update(album=None,stats=None,space=None,audit=None, omissions=None, duplicates=None, health=None, transfer=None, versions=None)
                self.update(packs=[], resumeHint=False, legacy=False, preview=None,
                            recovered='', locationId=secrets.token_hex(12))
                if (self.state['job'] or {}).get('status') != 'error':
                    self.update(job=None)
        self.state['storage'] = disk
        self.state['diskIssue'] = issue
        self.state['volumeNotice'] = volume_notice(self.settings.with_name('volume-warning.json'),
                                                   b.ROOT.anchor) if disk else ''
        p = self.state['preview']
        if p and p['actions'] and not self.busy:
            credit = p['partial']['credit'] if p.get('partial') else 0
            warning = ''
            if not disk:
                warning = issue
            elif p['count'] > p['renames']:
                warning = b.space_warning(p['size']-p['moveBytes']-credit+p['extra'],
                                          p['count']-p['renames'], disk['free'])
            if p['warning'] != warning:
                self.state['preview'] = dict(p, warning=warning)

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)
            if {'roots','allFiles','rules'} & fields.keys():
                report=self.reports.get('album')
                if report and report.get('mobile') and report['_mobileScope']!=mobile.policy(self.state):
                    self.reports.pop('album',None)
                    self.state['album']=None

    def alert(self, text):
        if not self.state['alerts']:
            return
        def send():
            try:
                task_tools.notify(text)
            except (OSError, subprocess.SubprocessError):
                with self.lock:
                    self.history.add('alert','error','Windows 通知发送失败。')
        threading.Thread(target=send,daemon=True).start()

    def progress(self, event, **d):
        if event=='incoming':
            if self.state['limit']:
                now=time.monotonic()
                self.next_chunk=max(now-.05,self.next_chunk)+d['size']/(self.state['limit']*1e6)
                delay=self.next_chunk-now
                if delay>=.02 and self.stop.wait(delay):
                    raise Stopped()
            return
        with self.lock:
            job = self.state['job']
            if event == 'photos':
                job.update(size=d['total'],done=d['count'])
                return
            if event == 'child':
                self.child = d['process']
            if event == 'saved':
                job['saved'] = d['count']
                return
            if self.stop.is_set():
                raise Stopped()
            if event == 'plan' and job['kind'] in ('backup','auto'):
                self.timer = timing.BackupTimer(d['batches'], d['mode'], self.factors(),
                                                d['resume_bytes'], d['ready'],d.get('local_work',()))
                job.update(index=1, count=len(self.timer.batches), saved=d['resume_bytes'], waiting=False)
            elif event == 'phase':
                self.start_time = time.monotonic()
                if d.get('stage') in ('write','copy','rename') and self.timer:
                    job.update(index=d.get('index',1),count=len(self.timer.batches))
                elif job['kind'] not in ('backup','auto'):
                    job.update(index=d.get('index', 1), count=d.get('count', 1))
                offset = d.get('offset', 0)
                job.update(label=d['label'], size=d.get('size', 0), done=offset, offset=offset, speed=0)
                if d.get('stage') == 'write':
                    job['saved'] = offset
                if self.timer and 'stage' in d:
                    self.timer.begin(d['stage'], job['index'], max(0, job['size']-offset), self.start_time)
            elif event == 'bytes':
                now = time.monotonic()
                job['done'] = d['count']
                received = max(0, d['count']-job.get('offset', 0))
                job['speed'] = int(received/max(.01, now-self.start_time))
                if self.timer:
                    self.timer.advance(received, now)
            elif event == 'rate' and job['kind'] == 'test':
                job['rates'] = {**job['rates'], job['label']: int(d['speed'])}
                if 'sample' in d:
                    self.test_sample = d['sample']

    def refresh_catalog(self):
        try:
            volume=destinations.check(b.ROOT, self.volume)
            files.recover_interrupted()
            records, fields = local_catalog(b.ROOT,self.view_index(b.ROOT,volume))
            destinations.check(b.ROOT,volume)
            with self.lock:
                self.records = records
                self.reload_catalog = False
                self.update(**fields, problem='')
        except Exception as exc:
            with self.lock:
                self.records = []
                self.update(packs=[], resumeHint=False, legacy=False, problem=str(exc))
            raise

    def invalidate_phone_views(self):
        # Explicit pause, unplug and switching devices end the live scan session.
        # Stored offline album snapshots remain available with their timestamps.
        self.stats_rows=None
        self.clear_return()
        self.invalidate_insights()

    def phone(self, required=True):
        self.last_ping = time.monotonic()
        if self.state['paused']:
            b.check(not required, '已暂停连接，请先在手机管理页恢复。')
            return
        if not b.adb_path():
            if self.connected:
                self.invalidate_phone_views()
                self.connected=None
            self.update(connection='missing', phone={}, omissions=None, connectionInfo='请先准备 Google 平台工具。')
            b.check(not required, '还没有找到 ADB，请先查看连接指南。')
            return
        try:
            device = b.connect()
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            state, tip = connection_error(str(exc))
            if self.connected:
                self.invalidate_phone_views()
                self.connected=None
            self.update(connection=state, phone={}, omissions=None, connectionInfo=tip)
            if required:
                raise ValueError(tip) from exc
            return
        if device != self.connected:
            self.invalidate_phone_views()
            self.reports.pop('omissions',None)
            self.update(omissions=None)
        if device!=self.connected or b.SERIAL not in b.CAPS or not self.device_info:
            self.device_info={}
            try:
                self.device_info=compat.identify(b.tool(b.shell(compat.PROPS),timeout=10))
            except (OSError,ValueError,subprocess.SubprocessError):
                pass
            try:
                probe=b.binary_result(compat.PROBE,b'')
                caps=compat.capabilities(probe)
                self.update(sources=compat.common(probe) or b.ROOTS.split())
            except (OSError,ValueError,subprocess.SubprocessError):
                caps=dict.fromkeys(compat.FEATURES,False)
                self.update(sources=b.ROOTS.split())
            b.CAPS[b.SERIAL]=caps
            self.device_info['features']=caps
        if device != self.connected or not self.state['phone'] or time.monotonic()-self.last_detail > 45:
            self.last_detail = time.monotonic()
            try:
                info = phone_info()
            except (OSError, ValueError, subprocess.SubprocessError):
                info = {}
            info.update({k:v for k,v in self.device_info.items() if v})
            self.update(phone=info)
        self.connected = device
        self.update(connection='online', connectionInfo='')
        return device

    def ping(self, force=False):
        if not self.busy and self.reload_catalog:
            self.refresh_storage()
            if self.state['storage']:
                self.reload_catalog = False
                try:
                    self.refresh_catalog()
                except (OSError, ValueError):
                    pass  # refresh_catalog already exposes the problem to the UI
        if not self.busy and (force or time.monotonic()-self.last_ping > 5):
            if force:
                self.last_detail = 0
            self.phone(required=False)
            if self.state['connection']!='online':
                self.routed=None
                self.auto_seen=False
            if self.return_scan and (self.state['connection']!='online' or self.connected!=self.return_scan['device']):
                self.clear_return()
            if self.return_plan and time.monotonic()-self.return_plan['created']>=handback.TTL:
                self.return_plan=None
                self.update(returnPlan=None)
            if self.preview and (self.state['connection'] != 'online' or self.preview[0] != self.connected):
                self.preview = None
                self.update(preview=None)

            if not self.state.get('recoveryHold') and not self.power.pending and not self.exiting and not self.updating.locked():
                if self.connected and self.state['connection']=='online':
                    if self.routed!=self.connected and not self.preview:
                        saved=self.profiles.get(self.connected)
                        if saved and saved.get('follow'):
                            try:
                                self.activate_profile(self.connected,saved)
                            except (ValueError,OSError,KeyError,TypeError) as exc:
                                self.update(autoNote='无法载入设备方案，已暂停计划。'+str(exc))
                                return
                        self.routed=self.connected
                    if self.auto_device:
                        self.trigger_auto()
                self.trigger_patrol()
                if self.pending_warm and not self.busy and not self.preview and self.state['storage'] and not self.media_tasks.active():
                    location,names=self.pending_warm
                    self.pending_warm=None
                    if location==self.state['locationId'] and self.cache.config['enabled'] and self.cache.config.get('autoWarm'):
                        view=self.view_index(b.ROOT,destinations.check(b.ROOT,self.volume))
                        self.media_tasks.begin(self,view,'warm',names=names)

    def trigger_patrol(self):
        days=self.state['patrol']
        if (not days or self.busy or self.preview or self.power.pending or not self.records
                or time.monotonic()<self.next_patrol):
            return
        self.next_patrol=time.monotonic()+300
        try:
            destinations.check(b.ROOT,self.volume)
            last=self.activity.get(self.activity_key(),{}).get('audit',0)
            if time.time()-last>=days*86400 and any(meta.get('native') for _,meta in self.records):
                self.start(dict(kind='audit',scheduled=True))
        except (ValueError,OSError):
            return

    def trigger_auto(self):
        interval=self.state['interval']
        if self.auto_device!=self.connected:
            self.auto_seen=False
            self.update(autoNote='当前手机与绑定设备不同，自动备份已暂停。')
            return
        if self.auto_seen and (not interval or time.monotonic()<self.next_auto):
            return
        if self.preview or self.return_plan or self.state['mode']!='append':
            self.update(autoNote='当前有待确认预览或处于镜像模式，暂不自动执行。')
            return
        phone=self.state['phone']
        if self.state['chargingOnly'] and not phone.get('charging'):
            self.update(autoNote='等待手机充电。')
            return
        if self.state['batteryMin'] and phone.get('battery',-1)<self.state['batteryMin']:
            self.update(autoNote='等待手机电量达到设定值。')
            return
        self.auto_seen=True
        self.next_auto=time.monotonic()+interval*3600
        self.update(autoNote='')
        self.start(dict(kind='auto'))

    def clear_return(self):
        self.return_scan=self.return_plan=None
        self.update(returnScan=None,returnPlan=None)

    def return_request(self,params):
        report=self.return_scan
        b.check(report and params.get('id')==report['id'],'请重新检查原手机。')
        return report

    def start(self, params):
        kind = params.get('kind')
        b.check(kind in ('refresh','scan','backup','verify','restore','test','install',
                         'audit','repair','omissions','duplicates','auto','compare','migrate','replica','relayRetry',
                         'returnScan','returnPlan','returnWrite','versions','recoverVersions','purge','stats','space','album','mobile','warm','drill','unified','unionExport','aiRun','aiDownload','exportAlbum','rescue','applyRescue','ruleTest','vaultSave','vaultRestore','vaultCheck'), '无效任务。')
        with self.lock:
            b.check(not self.exiting and not self.busy, '请等待当前任务结束。')
            self.check_location(params)
            b.check(not self.power.pending,'请先取消关机倒计时。')
            if kind in ('returnScan','returnPlan','returnWrite'):
                b.check(not self.state['paused'] and not self.state.get('recoveryHold'),'请恢复连接并核对计划后再操作。')
            if kind=='returnPlan':
                handback.pick(self.return_request(params),params.get('ids'))
                self.return_plan=None
                self.update(returnPlan=None)
            if kind=='returnWrite':
                report=self.return_request(params)
                plan=self.return_plan
                b.check(plan and plan['report']==report['id'] and plan['id']==params.get('plan')
                        and params.get('confirm') is True and time.monotonic()-plan['created']<handback.TTL,
                        '请先核对恢复清单并明确确认写入原手机。')
                # Bind a single-use, server-side selection. Never accept output paths.
                params=dict(kind=kind,report=report,plan=plan)
                self.clear_return()
                self.preview=self.album_plan=None
                self.invalidate_insights()
                for key in ('album','omissions'):
                    self.reports.pop(key,None)
                self.update(preview=None,album=None,omissions=None)
                self.last_detail=0
            if kind in ('returnScan','returnWrite'):
                self.return_result=None
                self.update(returnResult=None)
            if kind in ('returnScan','backup','auto','repair','migrate','relayRetry','purge','applyRescue','refresh','replica','scan'):
                self.clear_return()
            if kind in ('backup','auto','applyRescue','repair','migrate','relayRetry') or kind=='replica' and params.get('mode') in ('preview','mesh','inspect'):
                self.mesh_plan=self.coverage=self.replica_report=self.replica_plan=None
            if kind=='replica' and params.get('mode')=='distribute':
                self.reports.clear()
                self.preview=self.album_plan=None
                self.invalidate_insights()
                self.update(preview=None,album=None,versions=None,transfer=None,audit=None,rescue=None)
            if kind=='applyRescue':
                r=self.reports.get('rescue')
                b.check(r and r['id']==params.get('report') and r['count'],'请重新核验恢复清单。')
                self.reports.clear()
                self.album_plan=None
                self.preview=None
                self.update(preview=None,album=None,versions=None,transfer=None,audit=None,rescue=None)
                self.invalidate_insights()
            if kind=='migrate':
                plan=self.reports.get('transfer')
                b.check(plan and plan['id']==params.get('report') and not plan['warning'],'请重新比较目标位置。')
            if kind in ('purge','recoverVersions'):
                versions.selection(self.reports.get('versions'),params)
            if kind in ('backup','auto','repair','purge','compare','migrate'):
                if kind!='purge':
                    self.reports.pop('versions',None)
                    self.update(versions=None)
                if kind!='migrate':
                    self.reports.pop('transfer',None)
                    self.update(transfer=None)
            if kind == 'install':
                b.check(params.get('acceptTerms') is True and not b.adb_path(),
                        '请先阅读并同意 Android SDK 许可条款，或使用已有 ADB。')
            if kind == 'backup':
                self.refresh_storage()
                p = self.state['preview']
                if p and p['warning']:
                    raise ValueError(p['warning'])
                b.check(self.preview and p and p['id'] == params.get('preview')
                        and p['actions'] and not p['warning'] and p['mode']==self.preview[3].mode
                        and (p.get('mobile') or p['mode']==self.state['mode']),
                        '请先重新扫描，确认待备份清单。')
                if p.get('risk'):
                    b.check((params.get('ackRisk')==p['id'] or p.get('danger') and params.get('safety')==p['id']) and not params.get('relay'),'发现批量异常，请核对后单独备份主盘，不允许并行分发。')
                if p.get('danger'):
                    b.check(params.get('safety')==p['id'],'请再次确认大批量镜像移除。')
                if p['confirm']:
                    b.check(params.get('confirm') == p['id'], '请核对镜像移除明细并确认。')
            if kind == 'repair':
                report = self.reports.get('audit')
                b.check(report and report['id'] == params.get('report'), '请重新检查当前备份。')
            if (kind in ('scan','refresh','test','repair','auto','migrate') or
                    kind in ('album','mobile') and (self.state['preview'] or {}).get('mobile')):
                self.preview = None
                self.update(preview=None)
            if kind in ('refresh','repair','migrate','applyRescue','returnWrite'):
                self.stats_rows=None
            if kind in ('backup','auto','purge','repair','migrate','scan','refresh','space','stats'):
                self.invalidate_insights()
            expanding=kind=='album' and params.get('expand')
            if kind in ('backup','auto','repair','migrate','refresh','album','mobile') and not expanding:
                self.reports.pop('album',None)
                self.album_plan=None
                self.update(album=None)
            self.armed=kind=='backup' and params.get('shutdown') is True
            self.next_chunk=0
            self.busy = True
            self.started = time.monotonic()
            self.timer = self.test_sample = None
            self.stop.clear()
            self.update(job=dict(kind=kind, status='running', label='正在准备', size=0, done=0,
                                 index=1, count=1, speed=0, rates={}, message=''))
            self.worker = threading.Thread(target=self.work, args=(kind, params), daemon=False)
            self.worker.start()

    def cancel(self):
        with self.lock:
            if self.busy:
                self.armed=False
                self.stop.set()
                if self.child is not None and self.child.poll() is None:
                    self.child.kill()
                self.state['job'].update(label='正在暂停，请稍候' if self.state['job']['kind'] == 'backup'
                                         else '正在停止，请稍候', stopping=True, speed=0)

    def work(self, kind, params):
        status, message = 'success', ''
        old = b.notify
        try:
            b.notify = self.progress
            message = self.execute(kind, params)
            if self.timer:
                with self.lock:
                    self.timer.finish_phase(time.monotonic())
                samples=dict(self.timer.samples)
                if self.state['limit']:
                    samples.pop('write',None)
                self.profile.learn(samples)
            elif self.test_sample:
                size, files, elapsed = self.test_sample
                self.profile.learn({'write': (timing.cost('write', size, files), elapsed)})
        except Exception as exc:
            self.last_ping = 0
            if isinstance(exc, Stopped) or (self.stop.is_set() and (isinstance(exc, Disconnected) or kind=='returnWrite')):
                status = 'stopped'
                message = ('备份已暂停。重新扫描可继续，已完成的包会跳过。'
                           if kind == 'backup' else '已停止。')
            else:
                status, message = 'error', str(exc)[:800] or '任务未完成，请检查连接和磁盘。'
        finally:
            b.notify = old
            if kind in ('backup', 'restore', 'repair', 'auto', 'applyRescue','replica'):
                try:
                    self.refresh_catalog()
                except Exception as exc:
                    status, message = 'error', str(exc)
            with self.lock:
                if status=='success' and kind in ('backup','auto') and not (self.state['preview'] or {}).get('mobile'):
                    self.remember('backup')
                if status=='success' and kind in ('audit','repair') and not self.reports['audit']['quick']:
                    self.remember('audit')
                    if params.get('scheduled') and self.reports['audit']['issues']:
                        self.alert('定期巡检发现异常，请查看检查报告。')
                if kind=='auto':
                    self.next_auto=time.monotonic()+self.state['interval']*3600
                    self.update(autoNote=message)
                if kind=='migrate':
                    self.reports.pop('transfer',None)
                    self.update(transfer=None)
                if kind=='purge':
                    self.reports.pop('versions',None)
                    self.update(versions=None)
                if kind in ('backup','auto'):
                    self.reports.pop('audit',None)
                    self.update(audit=None)
                    self.preview = None
                    self.update(preview=None)
                if self.armed and status=='success' and not self.stop.is_set():
                    self.power.begin()
                    self.history.add('power','info','本次手动备份成功，等待页面确认关机倒计时。')
                self.armed=False
                if kind!='refresh' or status=='error':
                    self.history.add(kind,status,message,time.monotonic()-self.started)
                if status=='error':
                    self.alert('任务失败，请打开助手查看原因。')
                elif kind in ('backup','auto') and status=='success':
                    self.alert('备份完成。'+('两分钟后将关机，请保存工作。' if self.power.pending else ''))
                self.child = None
                self.busy = False
                self.state['job'].update(status=status, message=message, speed=0,
                                         elapsed=int(time.monotonic()-self.started))

    def measure_health(self, fresh=False):
        with self.health_lock:
            with self.lock:
                if not fresh and self.state['health'] and time.monotonic()-self.last_health < 300:
                    return self.state['health']
                root, location = b.ROOT, self.state['locationId']
                volume = self.volume or destinations.volume(root)
            notice = volume_notice(self.settings.with_name('volume-warning.json'),root.anchor)
            result = health.measure(root, volume, notice)
            with self.lock:
                b.check(location == self.state['locationId'], '位置已变化，请重新检查。')
                self.last_health = time.monotonic()
                if result['risk'] and self.state['space'] and not self.reports['space']['warnings']:
                    self.reports.pop('space',None)
                    self.update(space=None)
                if result['risk'] and not (self.state['health'] or {}).get('risk'):
                    self.alert('备份盘存在风险，请检查硬盘健康。')
                    self.history.add('health','warning','备份盘存在风险，请检查硬盘健康。')
                self.update(health=result)
            return result

    def save_report(self, kind, report):
        with self.lock:
            self.reports[kind] = report
            self.update(**{kind:report['id']})

    def invalidate_insights(self):
        self.reports.pop('space',None)
        self.reports.pop('stats',None)
        self.update(space=None,stats=None)

    def disk_warning(self,root,volume):
        notice=volume_notice(self.settings.with_name('volume-warning.json'),root.anchor)
        try:
            check=health.measure(root,volume,notice)
        except (ValueError,OSError,subprocess.SubprocessError):
            return f'{root.drive} 无法确认硬盘健康。'
        if notice:
            return f'{root.drive} {notice}'
        if check.get('hot'):
            return f"{root.drive} 温度 {check['temperature']} °C，达到助手的 55 °C 提醒值，暂不计入候选。"
        if check['risk']:
            return f'{root.drive} 硬盘健康检查发现风险，请查看硬盘健康报告。'
        if check.get('smart') is not True:
            return f'{root.drive} 无法确认 SMART 状态。'
        return ''

    def finish_gallery(self,report,volume,view,defer=False):
        destinations.check(b.ROOT,volume)
        report.update(deferred=defer,_viewKey=view.key)
        try:
            albums.initialize(self.album_db,report,volume,defer=defer)
            if not defer:
                studio.initialize(self.album_db,report,library=view)
        except ValueError as exc:
            report['collectionError']=str(exc)
        view.check_current()
        report['collectionVersion']=albums.token()
        report['canCollect']=bool(report['_device'] and not defer)
        with self.lock:
            self.update(collectionVersion=report['collectionVersion'])
            self.save_report('album',report)
        return f"相册已更新，共 {len(report['items'])} 项媒体。"

    def remember_inventory(self,device,volume,rows):
        # A recent list can populate labelled views. Never use it for backup.
        self.stats_rows=(str(b.ROOT),volume,device,mobile.policy(self.state),time.time(),rows)
        if self.reports.get('album',{}).get('mobile'):
            self.reports['album']['_newerInventory']=True

    def recent_inventory(self,device,volume):
        sample=self.stats_rows
        if (device and sample and sample[:4]==(str(b.ROOT),volume,device,mobile.policy(self.state))
                and 0<=time.time()-sample[4]<1800):
            return sample[4:]
        return None

    def observe_restore(self,device,volume,items):
        # The restore pass covers public top-level folders. A partial listing is
        # never a replacement for a larger or differently filtered selection.
        roots=b.normalize_roots(self.state['roots'])
        for r in roots:
            if r==b.ROOT_MEDIA:
                if r not in items.covered:
                    return
                continue
            top=r.partition('/')[0]
            if top not in items.tops:
                if top.casefold() in {p.casefold() for p in items.tops}:
                    return
                continue
            if not any(r==p or r.startswith(p+'/') for p in items.covered if p!='.'):
                return
        prefixes=tuple(r+'/' for r in roots if r!='.')
        loose='.' in roots
        rows=b.Inventory((r for r in items if (r[0].startswith(prefixes) or loose and b.covers('.',r[0]))
                          and b.included(r[0],self.state['allFiles'])),
                         (n for n in items.directories if n in roots or n.startswith(prefixes)))
        self.remember_inventory(device,volume,policies.filtered(rows,self.state['rules']))

    def insights_job(self,kind,params):
        root=b.ROOT
        volume=destinations.check(root,self.volume)
        quick=kind=='stats' and params.get('reuse') is True
        if quick:
            device=self.connected if self.state['connection']=='online' else None
        else:
            device=self.phone(required=kind=='space')
        view=self.view_index(root,volume) if kind=='stats' else None
        if device:
            insights.inspect_root(root,device,state=view.state if view else None)
        rows=sampled=None
        if quick:
            recent=self.recent_inventory(device,volume)
            if recent:
                sampled,rows=recent
            else:
                saved=library_view.load_stats(self.settings,view,device,self.state)
                if saved:
                    view.check_current()
                    self.save_report('stats',saved)
                    return '已显示上次统计，可随时刷新。'
        if device and not quick:
            self.progress('phase',label='读取所选手机目录')
            rows=self.inventory()
        if kind=='space':
            self.progress('phase',label='核对备份盘身份和健康状态')
            locations=[(root,volume,self.disk_warning(root,volume))]
            if params.get('path'):
                other=migration.root_for(params)
                b.check(migration.same_disk(root,other) is False,'请选择另一块可识别的物理硬盘。')
                locations.append((other,params['volume'],self.disk_warning(other,params['volume'])))
            result=insights.space(rows,device,locations,params.get('days',365))
            b.check(b.connect()==device and rows==self.inventory(),
                    '手机或文件清单已变化，请重新检查。')
        self.progress('phase',label='读取备份索引' if quick else '统计备份与回收区占用')
        report=insights.stats(rows,state=view.state if view else None,index_only=quick)
        destinations.check(root,volume)
        if kind=='space':
            self.save_report('space',result)
        else:
            view.check_current()
            if sampled is not None:
                report.update(fromScan=time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(sampled)))
            elif not quick and device:
                self.remember_inventory(device,volume,rows)
            if not quick:
                library_view.save_stats(self.settings,view,device,self.state,report)
        self.save_report('stats',report)
        return '只读检查完成，手机原件未改动。' if kind=='space' else '统计已更新。'

    def inventory(self):
        return policies.filtered(b.inventory(self.state['roots'],self.state['allFiles']),self.state['rules'])

    def execute(self, kind, params):
        if kind in ('returnScan','returnPlan','returnWrite'):
            device=self.phone()
            volume=destinations.check(b.ROOT,self.volume)
            with resume.exclusive(b.ROOT):
                if kind=='returnScan':
                    self.stats_rows=None
                    report=handback.scan(device,volume,self.settings,view=self.view_index(b.ROOT,volume),
                                         observe=lambda items:self.observe_restore(device,volume,items))
                    self.invalidate_insights()
                    with self.lock:
                        self.return_scan=report
                        self.update(returnScan=report['id'])
                    return ''
                if kind=='returnPlan':
                    report=self.return_request(params)
                    preview=handback.plan(report,params['ids'])
                    with self.lock:
                        self.return_plan=preview
                        self.update(returnPlan=preview['id'])
                    return ''
                receipt=dict(id=secrets.token_hex(12),completed=[],failed='',count=len(params['plan']['ids']))
                try:
                    return handback.restore(params['report'],params['plan'],receipt,self.settings)
                finally:
                    with self.lock:
                        self.return_result=receipt
                        self.update(returnResult=receipt['id'])
        if kind=='relayRetry':
            return relay.retry(self,params)
        if kind=='replica':
            return replicas.run(self,params)
        if kind in ('aiRun','aiDownload'):
            b.check(self.vision['enabled'],'请先启用本地分析。')
            report=self.reports.get('album')
            b.check(report and report['id']==params.get('id') and report.get('_device')
                    and not report.get('page') and not report.get('deferred'),'请刷新图库。')
            if kind=='aiDownload':
                return vision_models.install(self.settings.parent/'models',params.get('model'))
            destinations.check(b.ROOT,report['_volume'])
            return vision.analyze(self.settings.parent,self.vision,report,params)
        if kind in ('vaultSave','vaultRestore','vaultCheck'):
            volume=destinations.check(b.ROOT,self.volume)
            self.progress('phase',label='处理加密副本')
            message,folder=vault.execute(kind,params,volume)
            if folder:
                self.restored=folder
                self.update(recovered=str(folder))
            return message
        if kind=='ruleTest':
            rules=policies.rules(params['rules'])
            self.phone()
            rows=b.inventory(self.state['roots'],self.state['allFiles'])
            excluded=[['排除',name,size] for name,size,_ in rows if policies.excluded(rules,name,size)]
            self.save_report(kind,dict(rows=excluded,id=secrets.token_hex(12),rules=rules,total=len(rows)))
            return f'共 {len(rows)} 项，排除 {len(excluded)} 项。'
        if kind=='rescue':
            device=self.phone() if params['mode']=='index' and not params.get('key') else None
            report,self.recovery=disaster.plan(params,device)
            self.save_report('rescue',report)
            return f"已核验 {len(report['rows'])} 项，可执行 {report['count']} 项。"
        if kind=='applyRescue':
            folder=disaster.apply(**self.recovery)
            if folder:
                self.restored=folder
                self.update(recovered=str(folder))
                return f'已另存到 {folder}。'
            return '已按核验清单完成恢复，请全面检查备份。'
        if kind=='exportAlbum':
            report, plan = self.reports.get('album'), self.album_plan
            b.check(plan and plan['id']==params.get('plan') and report and plan['album']==report['id'],
                    '导出预览已过期，请重新选择相册和目标位置。')
            folder=albums.export(self.album_db,report,plan)
            with self.lock:
                self.exported=(folder,plan['volume'])
                self.album_plan=None
            return f"已导出并校验 {plan['count']} 个原件，保存到 {folder}"
        if kind=='unified':
            return unified.refresh(self)
        if kind=='unionExport':
            return unified.export(self,params)
        if kind=='drill':
            return photo_safety.drill(self,params)
        if kind=='warm':
            volume=destinations.check(b.ROOT,self.volume)
            view=self.view_index(b.ROOT,volume)
            return paged_library.warm(self.cache,view,params.get('edge',360),params.get('recent'))
        if kind in ('album','mobile'):
            volume=destinations.check(b.ROOT,self.volume)
            snapshot=None
            view=self.view_index(b.ROOT,volume)
            if kind=='album' and params.get('paged') is True:
                report=paged_library.page(self.settings,view,params)
                self.update(collectionVersion=report['collectionVersion'])
                self.save_report('album',report)
                return '分页图库已就绪。'
            if kind=='album' and params.get('expand'):
                # The mobile card view has no use for SQLite memberships. Add them
                # only once, retaining selection, thumbnail keys and group order.
                old=self.reports.get('album')
                b.check(old and old.get('deferred') and params['expand']==old['id']
                        and old['_viewKey']==view.key,'相册已变化，请刷新。')
                return self.finish_gallery(dict(old),volume,view)
            if kind=='mobile':
                path=mobile.cache(self.settings,volume)
                owner=view.state['device']
                if params.get('online') is True:
                    device=self.phone()
                    b.check(not owner or owner==device,'备份库属于另一部手机，请先切换保存位置。')
                    self.progress('phase',label='查找手机相册')
                    rows=self.inventory()
                    destinations.check(b.ROOT,volume)
                    snapshot=mobile.capture(path,device,self.state,rows)
                    self.remember_inventory(device,volume,rows)
                    self.invalidate_insights()
                    self.update(mobileWarning='')
                else:
                    snapshot=mobile.read(path,owner or self.connected,self.state)
                    recent=self.recent_inventory(self.connected,volume)
                    if (recent and owner in (None,self.connected) and self.state['connection']=='online'
                            and (snapshot or not path.exists())):
                        stamp,rows=recent
                        sample_date=time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(stamp))
                        if not snapshot or snapshot.get('date','')<=sample_date:
                            projection=mobile.from_inventory(rows,self.connected,stamp,snapshot)
                            # A second read in the same clock second can add or remove photos.
                            if not snapshot or snapshot.get('date','')<sample_date or (
                                    projection['items']!=snapshot['items'] or projection['dirs']!=snapshot['dirs']):
                                snapshot=projection
            report=gallery.scan(self.settings.with_name('photo-dates.json'),params.get('dates') is True,
                                kind=='mobile' or params.get('videos') is True,params.get('similar') is True,
                                self.gallery_rows,view=view)
            self.gallery_rows=report.pop('_indexed')
            if kind=='mobile':
                mobile.build(report,snapshot,self.state,disk=view.state,
                             index_only=params.get('browse') is True and params.get('online') is not True)
            defer=(kind=='mobile' and params.get('browse') is True and
                   not any(params.get(k) for k in ('online','dates','similar','withCollections')))
            return self.finish_gallery(report,volume,view,defer)
        if kind in ('stats','space'):
            return self.insights_job(kind,params)
        if kind in ('compare','migrate','versions','recoverVersions','purge'):
            destinations.check(b.ROOT,self.volume)
            b.check(not files.safe(migration.MARK).exists(),'请先完成该目录的迁移。')
            if kind=='compare':
                plan=migration.compare(params)
                plan['notice']=volume_notice(self.settings.with_name('volume-warning.json'),
                                             Path(plan['path']).anchor)
                self.save_report('transfer',plan)
                return '比较完成，请核对目标位置和差异。'
            if kind=='migrate':
                plan=self.reports['transfer']
                migration.execute(plan)
                if params.get('switch') is True:
                    with self.lock:
                        job=self.state['job']
                        self.switch_destination(plan)
                        self.update(job=job)
                    return '迁移校验完成，已切换到新位置。原位置完整保留。'
                return '复制和校验完成。源位置保持不变。'
            if kind=='versions':
                self.progress('phase',label='读取历史版本和回收区')
                self.save_report(kind,versions.snapshot())
                return '历史版本和回收区已更新。'
            folder=versions.apply(self.reports['versions'],params)
            if folder:
                self.restored=folder
                self.update(recovered=str(folder))
                return f'已另存 {len(params["ids"])} 个版本到 {folder}。'
            return f'已清理 {len(params["ids"])} 个选中的回收区文件。'
        if kind == 'duplicates':
            device = self.phone()
            self.progress('phase',label='扫描所选手机目录')
            rows = self.inventory()
            report = reuse.duplicates(rows)
            b.check(b.connect()==device, '手机已更换，请重新检查。')
            b.check(rows==self.inventory(),
                    '检查时手机文件发生变化，请重新检查。')
            report['date'] = time.strftime('%Y-%m-%d %H:%M:%S')
            self.save_report(kind,report)
            return f"检查完成，发现 {len(report['groups'])} 组相同内容。"
        if kind == 'auto':
            b.check(self.auto_device and self.state['mode']=='append', '自动备份未开启。')
            self.progress('phase', label='自动备份前检查目标磁盘')
            status = self.measure_health(True)
            b.check(not status['risk'], '磁盘有风险提示，已跳过自动备份。请查看硬盘健康。')
            self.execute('scan', {})
            device, _, volume, plan = self.preview
            b.check(device == self.auto_device, '手机已更换，跳过自动备份。')
            b.check(not self.state['preview'].get('risk'),'检测到异常，暂停本次自动备份。请手动扫描并核对。'+self.state['preview'].get('risk',''))
            if not plan.actions:
                return '自动扫描完成，没有新增或修改。'
            self.backup_with_reconnect(plan, volume)
            return '自动增量备份完成。'
        if kind in ('audit','repair','omissions'):
            destinations.check(b.ROOT, self.volume)
            if kind == 'omissions':
                device=self.phone()
                report=maintenance.omissions(self.state['roots'],self.state['allFiles'],self.state['rules'])
                b.check(b.connect()==device,'连接的手机已改变，请重新扫描。')
                self.save_report(kind, report)
                return f"发现 {len(report['folders'])} 处未选媒体，另有 {report['excluded']} 项被排除。"
            fixed = 0
            if kind == 'repair':
                fixed = maintenance.repair(self.reports['audit'], self.phone())
            report = maintenance.audit(kind == 'audit' and params.get('quick') is True)
            report['repairable'] = None
            if report['issues'] and self.state['connection']=='online':
                try:
                    rows, _ = maintenance.sources(report, self.phone())
                    report['repairable'] = [r[0] for r in rows]
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass  # Keep the local report if phone attribution fails.
            self.save_report('audit', report)
            return (f'已修复 {fixed} 个文件并完成复查。' if kind=='repair' else '') + f"检查完成，有 {len(report['issues'])} 项异常。"
        if kind == 'install':
            platform_tools.install()
            self.phone(required=False)
            return 'ADB 已准备好。请连接手机并在手机上允许 USB 调试。'
        if kind in ('scan','refresh'):
            self.progress('phase', label='读取备份记录')
            self.refresh_catalog()
        else:
            destinations.check(b.ROOT, self.volume)
        if kind in ('scan','refresh','backup','test'):
            self.progress('phase', label='检查 USB 连接')
            device = self.phone(required=kind != 'refresh')
        if kind == 'refresh':
            return ''
        if kind in ('scan', 'test', 'backup'):
            compat.require(b.features(),writing=True)
            self.profile = timing.Profile(self.settings.with_name('timing.json'), device, b.ROOT.anchor)
        if kind in ('scan','test'):
            roots = self.state['roots']
            self.progress('phase', label='正在扫描手机目录')
            scope=params.get('mobile') if kind=='scan' else None
            mode=self.state['mode']
            strategy=params.get('strategy','standard')
            b.check(strategy in ('standard','quick','deep','adaptive'),'未知扫描方式')
            started=time.time()
            partial=False
            measurement=None
            reason=''
            if kind=='scan' and 'mobile' in params:
                roots=mobile.selection(self.reports.get('album'),scope,device,self.state)
                rows=policies.filtered(b.inventory(roots,self.state['allFiles']),self.state['rules'])
                b.check(all(r==b.ROOT_MEDIA or r in rows.directories for r in roots),'所选相册已不可用，请重新读取手机相册。')
                b.check(b.connect()==device,'手机已更换，请重新扫描。')
                mode=scope.get('mode',mode)
                b.check(mode in ('append','mirror'),'未知相册同步模式。')
                scope=dict(id=scope['id'],paths=roots,mode=mode)
            elif kind=='scan' and strategy in ('quick','adaptive'):
                b.check(mode=='append','镜像必须完整扫描。')
                try:
                    view=self.view_index(b.ROOT,destinations.check(b.ROOT,self.volume))
                    rows,anchor=incremental.narrow(self.settings,view,device,self.state,adaptive=strategy=='adaptive')
                    partial=True
                except incremental.ERRORS as exc:
                    why=str(exc) if isinstance(exc,incremental.StandardRequired) else '索引或媒体库查询不可用'
                    reason=why+'，已使用标准扫描。'
            if not scope and not partial:
                t0=time.monotonic()
                rows=self.inventory()
                measurement=(len(rows),time.monotonic()-t0)
            if kind == 'test':
                b.probe(rows)
                return '样本测速完成。缓存会影响重复测试，以下为本次测量结果。'
            b.check(all(k==device or Path(p['path'])!=b.ROOT for k,p in self.profiles.items()),
                    '该位置已分配给另一部手机，请先选择独立的备份文件夹。')
            b.check(all(m.get('device',device) == device for _,m in self.records),
                    '手机与已有备份不匹配，请换回原手机。')
            volume=destinations.check(b.ROOT,self.volume)
            path=mobile.cache(self.settings,volume)
            if not partial and path.is_file():
                try:
                    mobile.capture(path,device,self.state,rows,roots if scope else None,refresh_labels=False)
                except OSError:
                    # A failure writing the optional view must not invalidate the backup.
                    self.update(mobileWarning='相册索引保存失败，请在手机相册页刷新。')
                else:
                    self.update(mobileWarning='')
                if not scope and self.reports.get('album',{}).get('mobile'):
                    self.reports.pop('album',None)
                    self.update(album=None)
            fresh = params.get('fresh') is True
            self.progress('phase', label='比较手机和电脑目录')
            watch=incremental.Watch(files.safe(files.LIVE)) if partial else None
            plan = files.Plan(rows, device, roots, self.state['allFiles'], mode, fresh,
                              rules=self.state['rules'],verify_all=strategy=='deep' or self.effective_check(mode)=='original' or not b.features()['scan'],
                              partial_scan=partial)
            plan.watch=watch
            plan.previous_revision=plan.state['revision']
            changed_local=incremental.track(plan)
            if partial and (changed_local or any(r[0] in plan.state['files'] for r in plan.delta)):
                return self.execute('scan',{'strategy':'standard','fallback':True,'adaptive':strategy=='adaptive'})
            plan.measurement=measurement
            plan.baseline=0 if scope else anchor if partial else started
            if not plan.actions and not scope and not partial and plan.state['device']:
                self.record_scan(plan,volume)
            delta, new = plan.delta, plan.new
            # Include both the transport staging tree and the final Explorer path.
            overhead=destinations.units(b.ROOT / '.resume-00000000' / 'files-00000000')+1
            long_paths=sum(overhead+destinations.units(row[0])>=260 for row in delta)
            summary = []
            for root in roots:
                group = [r for r in delta if b.covers(root,r[0])]
                summary.append(dict(root=root, count=len(group), size=b.total(group),
                                    absent=sum(b.covers(root,n) for n in plan.recycled),
                                    usb=b.total(r for r in plan.usb if b.covers(root,r[0])),
                                    seen=root==b.ROOT_MEDIA or root in plan.dirs))
            try:
                volume = destinations.check(b.ROOT,self.volume)
            except OSError:
                volume = None
            if not scope and not partial and volume:
                self.remember_inventory(device,volume,rows)
            with self.lock:
                self.preview = (device, rows, volume, plan)
                self.update(preview=dict(id=secrets.token_hex(12), quick=partial,deep=strategy=='deep',adaptive=strategy=='adaptive' or params.get('adaptive') is True,localChanges=changed_local,
                                         risk=photo_safety.risk(plan,changed_local),
                                         scanNote=reason or ('本地文件有变化，已转标准扫描。' if params.get('fallback') else ''), longPaths=long_paths, count=len(delta), size=b.total(delta),
                                         usbBytes=b.total(plan.usb), usbCount=len(plan.usb),
                                         copies=len(plan.copies), renames=len(plan.renames),
                                         moveBytes=b.total(plan.rename_rows),localWork=plan.local_work,
                                         new=new, changed=len(delta)-new, skipped=len(rows)-len(delta),
                                         roots=roots, mobile=scope, summary=summary, warning='', packs=len(plan.batches),
                                         mode=plan.mode, actions=plan.actions, absent=len(plan.absent),
                                         remove=len(plan.recycled) if plan.mode == 'mirror' else 0,
                                         missing=len(plan.missing), prune=len(plan.prune), create=len(plan.new_dirs),
                                         danger=bool(plan.remove) and (len(plan.remove)>=500 or
                                             len(plan.remove)>=10 and len(plan.remove)*10>=len(plan.state['files']) or
                                             sum(plan.state['files'][n][0] for n in plan.remove)>=20*1024**3),
                                         confirm=bool(plan.remove or plan.prune or plan.renames), extra=plan.extra,
                                         partial=b.partial_info(plan.point), fresh=fresh))
                self.update_estimate()
            return ''
        if kind == 'backup':
            saved_device, rows, volume, plan = self.preview
            b.check(device == saved_device, '连接的手机已改变，请重新扫描。')
            self.relay=None
            self.relay_errors=[]
            if params.get('relay'):
                self.relay=relay.configure(self,params['relay'],plan)
            try:
                self.backup_with_reconnect(plan, volume)
            finally:
                self.relay=None
            if self.relay_errors:
                self.armed=False
                return '主盘已完成。部分副本待补齐，请打开备份工具的分发队列。'+self.relay_errors[0][:180]
            return ('镜像已更新。移除的文件和同名旧版本可在回收区查找。' if plan.mode=='mirror'
                    else '备份完成。手机已删除的文件仍保留在当前备份中。')
        self.progress('phase', label='检查备份清单')
        records = b.catalog() + files.records()
        index = params.get('pack')
        if kind == 'verify':
            targets = records if index is None else [record_at(records, index)]
            b.check(targets, '没有可校验的备份。')
            for pos, record in enumerate(targets, 1):
                if record[1].get('native'):
                    files.verify(record[1], pos, len(targets))
                else:
                    b.verify([record])
            return f'已校验 {len(targets)} 个备份批次，SHA-256 均匹配。'
        record = record_at(records, index)
        b.check(record[1]['sha256'] == params.get('hash'), '备份已变化，请重新查找。')
        self.restored = recover(record, params.get('file'))
        self.update(recovered=str(self.restored))
        return f'文件已恢复到 {self.restored}，原有文件未被覆盖。'

    def record_scan(self,plan,volume):
        try:
            destinations.check(b.ROOT,volume)
            path=incremental.scope(self.settings,volume,plan.device,self.state)
            state=files.load()
            if state['revision']==plan.state['revision'] and not plan.repair:
                changed={r[0] for r in plan.delta}|set(plan.remove)|set(plan.renames.values())
                incremental.record(path,state,plan.baseline,plan.previous_revision,changed,plan.measurement)
        except incremental.ERRORS:
            self.update(mobileWarning='未更新快速索引，下次可用标准扫描。')

    def backup_with_reconnect(self, plan, volume):
        rows, device = plan.rows, plan.device
        if plan.partial_scan:
            if plan.watch.changed():
                current,dirs=files.local_tree()
                b.check(current==plan.local and not dirs.intersection(r[0] for r in plan.delta),'当前备份有变化，请重新扫描。')
            plan.watch.close()
        approved = (plan.absent, plan.missing, plan.prune, plan.renames)
        for attempt in range(MAX_RETRIES + 1):
            self.progress('phase', label='检查空间与备份清单')
            b.check(volume and destinations.check(b.ROOT,volume)==volume,'目标磁盘已改变，请重新扫描。')
            try:
                if getattr(self,'relay',None):
                    def forward(updates,before):
                        try:
                            self.relay_errors.extend(relay.batch(self,updates,before))
                        except Exception as exc:
                            self.relay_errors.append('请重新核对多盘差异：'+str(exc))
                    plan.replicate=forward
                files.run(plan, 'original' if plan.verify_all or plan.partial_scan else self.effective_check(plan.mode))
                if self.cache.config['enabled'] and self.cache.config.get('autoWarm') and plan.delta:
                    recent=[r[0] for r in plan.delta]
                    if self.pending_warm and self.pending_warm[0]==self.state['locationId']:
                        recent=list(dict.fromkeys(self.pending_warm[1]+recent))
                    self.pending_warm=(self.state['locationId'],recent)
                if getattr(plan,'baseline',0):
                    self.record_scan(plan,volume)
                return
            except Disconnected as exc:
                if attempt == MAX_RETRIES:
                    raise ValueError('USB 多次断开。请检查连接后重新扫描续传。') from exc
                with self.lock:
                    self.timer = None
                    self.reconnect_deadline = time.monotonic() + RECONNECT_SECONDS
                    self.state['job'].update(waiting=True, retries=attempt+1, speed=0, size=0,
                                             label='USB 已断开，等待原手机重新连接')
                    self.history.add(self.state['job']['kind'],'warning','USB 已断开，等待重新连接。')
                    self.alert('USB 已断开，请重新连接原手机。')
                    self.update(connection='interrupted', phone={})
                self.wait_for_phone(plan)
                plan = files.Plan(rows, device, plan.roots, plan.all_files, plan.mode, checked=plan.checked,rules=plan.rules,verify_all=plan.verify_all,partial_scan=plan.partial_scan)
                b.check(not plan.partial_scan or all(r[0] not in plan.state['files'] for r in plan.delta),'请标准扫描后续传。')
                if plan.mode == 'mirror':
                    b.check((plan.absent, plan.missing, plan.prune, plan.renames) == approved,
                            '镜像清单已变化，请重新扫描确认。')

    def wait_for_phone(self, plan):
        while time.monotonic() < self.reconnect_deadline:
            if self.stop.wait(3):
                raise Stopped()
            found = self.phone(required=False)
            if not found:
                continue
            b.check(found == plan.device, '连接了另一部手机，已停止续传。请接回原手机后重新扫描。')
            try:
                self.progress('phase', label='已重连，核对手机清单')
                scan = policies.filtered(b.inventory(plan.roots, plan.all_files),plan.rules)
            except Disconnected:
                continue
            if plan.mode == 'mirror':
                b.check(policies.same(scan,plan.rows) and files.directories(scan) == plan.dirs,
                        '断线期间手机目录或文件发生变化，请重新扫描确认镜像。')
            current = {r[0]: r for r in scan}
            b.check(all(current.get(r[0]) == r for r in plan.rows),
                    '断线期间手机文件发生变化，已停止。请重新扫描后确认清单。')
            return
        raise ValueError('等待手机重连超时。请重连原手机后扫描续传。')

    def search(self, params):
        q = str(params.get('q', '')).strip().casefold()
        b.check(0 < len(q) <= 256, '请输入 1 到 256 个字符。')
        offset = params.get('offset', 0)
        b.check(type(offset) is int and offset >= 0, '无效页码。')
        with self.lock:
            records = self.records
        hits, total = [], 0
        for i in reversed(range(len(records))):
            path, meta = records[i]
            for j, (name, size, _) in enumerate(meta['rows']):
                if q in name.casefold():
                    if offset <= total < offset+25:
                        hits.append(dict(pack=i, file=j, hash=meta['sha256'], name=name,
                                         archive=path.stem, size=size, date=meta.get('created', '')))
                    total += 1
        return dict(total=total, hits=hits)

    def check_location(self, data):
        b.check(data.get('locationId', self.state['locationId']) == self.state['locationId'],
                '保存位置已变化，请刷新页面并重新确认。')

    def video_file(self,album,index):
        with self.lock:
            if album and album==self.state.get('unified'):
                b.check(not self.busy,'请等待任务结束。')
                return unified.request(self,dict(action='video',id=album,rid=index)).open('rb')
            self.api(dict(op='video',id=album,index=index))
            if self.return_scan and album==self.return_scan['id']:
                return handback.original(handback.entry(self.return_scan,index)).open('rb')
            entry=self.reports['album']['entries'][index]
            return gallery.photo_path(entry).open('rb')

    def activate_profile(self,key,saved):
        target=destinations.parse(saved['path'])
        destinations.check(target,saved['volume'])
        records,fields=local_catalog(target)
        b.check(not fields['interrupted'],'此备份有未完成的事务，请手动选择保存位置后核对。')
        b.check(files.load(target)['device'] in (None,key) and
                all(m.get('device',key)==key for _,m in records),'目标目录已关联其他手机。')
        options=policies.portable(saved['options'])
        automatic=None
        if saved.get('follow'):
            schedule=saved.get('schedule',{})
            for k,allowed in [('interval',(0,1,6,12,24)),('batteryMin',(0,20,40,60,80)),('remind',(0,7,14,30))]:
                b.check(type(schedule.get(k))==int and schedule[k] in allowed,'设备计划无效。')
                options[k]=schedule[k]
            options['chargingOnly']=schedule.get('chargingOnly') is True
            if saved.get('automatic') is True:
                automatic=key
        b.check(self.phone()==key,'请连接所选方案的手机。')
        b.check(all(other==key or Path(p['path'])!=target for other,p in self.profiles.items()),
                '多部手机共用此位置，请先为每部手机设置独立的备份目录。')
        self.switch_destination(saved,options,automatic=automatic)
        self.update(autoNote='已载入设备方案 · '+saved['name'],profileLocation=self.state['locationId'])

    def policy(self,data):
        self.check_location(data)
        b.check(not self.busy and not self.power.pending,'请先等待当前操作结束。')
        op=data['op']
        options=policies.portable({k:self.state[k] for k in ('roots','check','mode','rules','allFiles')})
        if op=='exportPolicy':
            return options
        if op=='patrol':
            days=data.get('days')
            b.check(type(days)==int and days in (0,7,30,90),'无效的巡检周期。')
            self.write_settings(patrol=days)
            self.update(patrol=days)
            self.next_patrol=0
        elif op in ('savePhone','forgetPhone','usePhone','disableProfile'):
            profiles=dict(self.profiles)
            key=data.get('key')
            if op=='savePhone':
                key=self.phone()
                name=data['name'].strip()
                b.check(0<len(name)<=40,'请输入不超过 40 个字的设备名称。')
                volume=destinations.check(b.ROOT,self.volume)
                b.check(files.load()['device'] in (None,key) and
                        all(m.get('device',key)==key for _,m in self.records),'当前备份属于其他设备。')
                b.check(all(other==key or Path(p['path'])!=b.ROOT for other,p in profiles.items()),
                        '另一部手机已使用此位置，请为每部手机选择独立的备份目录。')
                follow=data.get('follow') is True
                schedule={k:self.state[k] for k in ('interval','batteryMin','chargingOnly','remind')}
                profiles[key]=dict(name=name,options=options,path=str(b.ROOT),volume=volume,
                                   follow=follow,schedule=schedule,automatic=follow and self.auto_device==key)
                self.routed=key
            else:
                b.check(key in profiles,'设备方案不存在。')
                saved=profiles[key]
                if op=='usePhone':
                    self.activate_profile(key,saved)
                    return self.snapshot()
                if op=='disableProfile':
                    profiles[key]=dict(saved,automatic=False)
                else:
                    del profiles[key]
                if self.auto_device==key:
                    self.write_settings(profiles=profiles,autoDevice=None)
                    self.auto_device=None
                    self.update(automatic=False,autoNote='')
                    return self.snapshot()
            self.write_settings(profiles=profiles)
            self.profiles=profiles
        else:
            if op=='importPolicy':
                options=policies.portable(data.get('options'))
            else:
                options['rules']=policies.rules(data.get('rules'))
            self.write_settings(**options,autoDevice=None)
            self.auto_device=self.preview=None
            self.invalidate_insights()
            self.reports.pop('duplicates',None)
            self.reports.pop('omissions',None)
            self.update(**options,preview=None,automatic=False,autoNote='',duplicates=None,omissions=None)
        return self.snapshot()

    def api(self, data):
        op = data.get('op')
        if op=='mediaTask':
            with self.lock:
                self.check_location(data)
                return self.media_tasks.api(self,data)
        if op in ('photo','photoBlob','detailImage','video'):
            self.media_tasks.foreground()
        if op=='unionView' or (op=='video' and self.state.get('unified') and data.get('id')==self.state.get('unified')):
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待任务结束。')
                if op=='video':
                    path=unified.request(self,dict(action='video',id=data['id'],rid=data['index']))
                    return dict(size=path.stat().st_size)
                b.check(data.get('action') in ('image','page','detail'),'未知图库操作。')
                if data.get('action')=='image':
                    c=SimpleNamespace(settings=self.settings,cache=self.cache,state=dict(self.state),
                                      union_view=getattr(self,'union_view',None))
                else:
                    return unified.request(self,data)
            return unified.request(c,data)
        if op in ('returnData','returnImage','returnPixels') or (
                op=='video' and self.return_scan and data.get('id')==self.return_scan['id']):
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待当前任务完成。')
                if op=='returnData' and data.get('part')=='receipt':
                    b.check(self.return_result and data.get('id')==self.return_result['id'],'本次恢复结果已过期。')
                    return self.return_result
                report=self.return_request(data)
                destinations.check(b.ROOT,report['volume'])
                if op=='returnData':
                    if data.get('part')=='preview':
                        b.check(self.return_plan and data.get('plan')==self.return_plan['id'],'恢复清单已过期。')
                        return self.return_plan
                    return report['public']
                row=handback.entry(report,data.get('index'))
                path=handback.original(row)
                if op=='video':
                    b.check(row['kind']=='视频','请选择视频。')
                    return dict(size=row['size'])
                b.check(row['kind']=='照片','请选择照片。')
            if op=='returnPixels':
                return gallery.detail_image(path,tiles=data.get('tiles') is True,region=data.get('region'))
            return gallery.render(path,data.get('large') is True)
        if op=='relayStatus':
            with self.lock:
                b.check(not self.busy,'请等待当前任务结束。')
                return relay.status(self)
        if op=='replica':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待任务结束。')
                if data.get('action') in ('register','forget'):
                    self.union_view=None
                    self.update(unified=None)
                return replicas.panel(self,data)
        if op=='mobileChanges':
            with self.lock:
                self.check_location(data)
                report=self.reports.get('album')
                index=data.get('index')
                b.check(not self.busy and report and report.get('mobile') and report['id']==data.get('id')
                        and type(index)==int and 0<=index<len(report['mobile']['groups']),'请刷新相册。')
                return dict(items=mobile.changes(report,index))
        if op=='vision':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待当前任务结束。')
                report=self.reports.get('album')
                if data.get('action')=='save':
                    cfg=vision.config(data)
                    self.write_settings(vision=cfg)
                    self.vision=cfg
                    return cfg
                return vision.api(self.settings.parent,self.vision,report,data)
        if op=='photoSafety':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待当前任务结束。')
                return photo_safety.detail(self,data)
        if op=='cache':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待当前任务结束。')
                if data.get('action')=='tiles':
                    self.media_tasks.foreground()
                    report=self.reports.get('album')
                    ids=data.get('indices')
                    b.check(report and report['id']==data.get('id') and isinstance(ids,list)
                            and len(ids)<=48 and all(type(i) is int and 0<=i<len(report['entries']) for i in ids),
                            '请刷新当前图库。')
                    if not self.cache.config['enabled']:
                        return dict(enabled=False,items={})
                    destinations.check(b.ROOT,report['_volume'])
                    requests=[]
                    for i in dict.fromkeys(ids):
                        entry=report['entries'][i]
                        try:
                            gallery.photo_path(entry)
                        except (ValueError,OSError):
                            continue
                        sizes=(180,360) if data.get('small') is True and report['kinds'][i]=='照片' else (360,)
                        requests.append((i,[previews.key(report['_scope'],entry,s) for s in sizes]))
                    return dict(enabled=True,items=self.cache.hits(requests))
                if data.get('action') in ('clear','save','optimize'):
                    b.check(not self.media_tasks.active() or self.media_tasks.mode!='warm','请先停止后台预览任务。')
                if data.get('action')=='coverage':
                    view=self.view_index(b.ROOT,destinations.check(b.ROOT,self.volume))
                    return paged_library.coverage(self.cache,view)
                return self.cache.settings(data,self.write_settings)
        if op=='videoPoster':
            self.media_tasks.foreground()
            with self.lock:
                self.check_location(data)
                report=self.reports.get('album')
                i=data.get('index')
                b.check(not self.busy and not self.exiting and report and report['id']==data.get('id')
                        and type(i) is int and 0<=i<len(report['entries']) and report['kinds'][i]=='视频',
                        '请重新选择当前图库中的视频。')
                root=b.ROOT
                destinations.check(root,report['_volume'])
                entry=report['entries'][i]
                path=gallery.photo_path(entry)
                identity=files.fingerprint(path,identity=True)
                k=previews.key(report['_scope'],entry,360)
                config=self.cache.config
            cached=self.cache.get(k)
            if cached:
                return dict(data=cached)
            if entry[1]>paged_library.STREAM_LIMIT:
                return dict(data=None)
            try:
                payload=paged_library.video_frame(path,quick=True)
            except Exception:
                # Browser fallback for containers unsupported by local decoders.
                return dict(data=None)
            with self.lock:
                b.check(not self.busy and root==b.ROOT and report is self.reports.get('album')
                        and files.fingerprint(gallery.photo_path(entry),identity=True)==identity,
                        '视频已经变化，请刷新。')
                destinations.check(root,report['_volume'])
            self.cache.put(k,360,payload,config)
            return dict(data=base64.b64encode(payload).decode('ascii'))
        if op=='collection':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy and not self.power.pending and not self.exiting,'请先结束当前任务。')
                report=self.reports.get('album')
                b.check(report and report['id']==data.get('id') and not report.get('collectionError'),
                        '请先刷新本地相册。')
                destinations.check(b.ROOT,report['_volume'])
                if data.get('action') in ('cover','saveCover'):
                    i=data.get('index')
                    b.check(type(i)==int and 0<=i<len(report['entries']) and report['kinds'][i]=='视频','请选择视频。')
                    entry=report['entries'][i]
                    gallery.photo_path(entry)
                    k=previews.key(report['_scope'],entry,360)
                    if data['action']=='cover':
                        return dict(data=self.cache.get(k),enabled=self.cache.config['enabled'])
                    return self.cache.cover(k,data.get('image',''))
                b.check(not report.get('page') and not report.get('deferred'),'请先打开完整图库并加载相册。')
                if data.get('action')=='preview':
                    self.album_plan=albums.plan(self.album_db,report,data)
                    return {k:v for k,v in self.album_plan.items() if not k.startswith('_')}
                if data.get('action') in ('draft','mark','rule','dropRule','share','history','import'):
                    result=studio.action(self.album_db,report,data)
                    if 'studio' not in result:
                        return result
                else:
                    studio.snapshot(self.album_db, report)
                    result=albums.edit(self.album_db,report,data)
                self.album_plan=None
                result['version']=report['collectionVersion']=albums.token()
                self.update(collectionVersion=result['version'])
                return result
        if op=='vaultList':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待当前任务完成。')
                folder=vault.directory(data['path'])
                volume=destinations.check(folder)
                return dict(path=str(folder),volume=volume,rows=vault.history(folder) if folder.exists() else [])
        if op=='recheckDevice':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy and not self.power.pending,'请等待任务结束。')
                self.device_info={}
                self.last_detail=0
                self.phone()
                self.preview=None
                self.update(preview=None)
                return self.snapshot()
        if op=='wireless':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy and not self.power.pending,'请先结束当前任务。')
                wireless.configure(data)
                if data['action']!='pair':
                    self.connected=self.preview=None
                    self.update(wireless=bool(b.WIRELESS),preview=None,paused=False,phone={})
                    self.invalidate_phone_views()
                    self.phone(required=False)
                return self.snapshot()
        if op=='diagnostics':
            with self.lock:
                return product.diagnostics(self)
        if op in ('checkUpdate','getUpdate'):
            b.check(self.updating.acquire(blocking=False),'正在检查更新。')
            try:
                release=product.latest()
                if op=='checkUpdate':
                    return release
                b.check(release['newer'] and data.get('tag')==release['tag'],'版本已变化，请重新检查。')
                path=product.download(release,self.settings.parent/'updates')
                with self.lock:
                    b.check(not self.busy and not self.power.pending and not self.exiting,'请先完成任务。')
                    if release['setup']:
                        os.startfile(str(path))
                        self.exiting=True
                    else:
                        os.startfile(str(path.parent))
                return dict(setup=release['setup'])
            finally:
                self.updating.release()
        if op=='resumeSchedules':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy and self.state.get('recoveryHold'),'当前无法恢复计划。')
                self.update(recoveryHold=False)
                return self.snapshot()
        if op=='appearance':
            with self.lock:
                self.check_location(data)
                options={k:data[k] for k in ('theme','welcome','standalone','tray','language','updates','autoRestoreCheck') if k in data}
                b.check(all((v in ('system','light','dark') if k=='theme' else v in ('en','zh') if k=='language' else type(v)==bool)
                            for k,v in options.items()),'无效的桌面设置。')
                self.write_settings(**options)
                self.update(**options)
                return self.snapshot()
        if op in ('exportPolicy','importPolicy','setRules','savePhone','forgetPhone','usePhone','disableProfile','patrol'):
            with self.lock:
                return self.policy(data)
        if op=='snapshots':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy,'请等待当前任务结束。')
                return dict(rows=disaster.history(disaster.root_of(data['root'])))
        if op in ('tasks','preferences','cancelPower','photo','photoBlob','exif','video','detailImage'):
            with self.lock:
                self.check_location(data)
                if op=='tasks':
                    return dict(rows=self.history.rows[::-1])
                if op=='cancelPower':
                    self.armed=self.power.pending=False
                    self.history.add('power','stopped','已取消自动关机。')
                    return self.snapshot()
                b.check(not self.busy,'请等待当前任务完成。')
                if op=='preferences':
                    limit=data.get('limit')
                    b.check(type(limit)==int and limit in (0,5,10,20,40,80),'无效的限速。')
                    settings=dict(limit=limit,alerts=data.get('alerts') is True)
                    self.write_settings(**settings)
                    self.update(**settings)
                    self.update_estimate()
                    if settings['alerts']:
                        self.alert('Windows 通知已开启。')
                    return self.snapshot()
                report=self.reports.get('album')
                index=data.get('index')
                b.check(report and data.get('id')==report['id'] and type(index)==int and
                        0<=index<len(report['entries']),'照片列表已更新，请重新加载。')
                destinations.check(b.ROOT,self.volume)
                entry=report['entries'][index]
                # Resolve against the selected root before releasing the controller lock.
                path=gallery.photo_path(entry)
                if op=='video':
                    b.check(report['kinds'][index]=='视频','请选择视频。')
                    return dict(size=entry[1])
                b.check(report['kinds'][index]=='照片','请选择照片。')
            if op=='detailImage':
                return gallery.detail_image(path,tiles=data.get('tiles') is True,region=data.get('region'))
            if op=='exif':
                return gallery.details(path)
            edge=1920 if data.get('large') is True else 180 if data.get('small') is True else 360
            k=previews.key(report.get('_scope',''),entry,edge)
            config=self.cache.config
            binary=op=='photoBlob'
            cached=self.cache.get(k,binary=binary)
            if cached:
                return (cached,'image/jpeg') if binary else dict(data=cached,cached=True)
            raw=gallery.render_bytes(path,edge==1920,edge==180)
            self.cache.put(k,edge,raw,config)
            if binary:
                return raw,'image/jpeg'
            return dict(data=base64.b64encode(raw).decode('ascii'))
        if op=='picture':
            with self.lock:
                self.check_location(data)
                destinations.check(b.ROOT,self.volume)
                rows=versions.selection(self.reports.get('versions'),data)
                b.check(len(rows)==1,'请选择一张图片。')
                return versions.picture(rows[0])
        if op == 'health':
            return self.measure_health(data.get('fresh') is True)
        if op == 'automatic':
            with self.lock:
                self.check_location(data)
                b.check(not self.busy, '请先等待任务结束。')
                device, volume = None, self.volume
                if data.get('enabled') is True:
                    b.check(self.state['mode']=='append', '自动备份仅支持只增不删。')
                    device = self.phone()
                    b.check(self.auto_device in (None,device),'请先关闭原手机的自动备份，再绑定新手机。')
                    volume = destinations.check(b.ROOT, self.volume)
                    b.check(not volume.startswith('nas-'),'网络盘无法核验硬盘健康，请执行手动备份。')
                    b.check(files.load()['device'] in (None,device) and all(k==device or Path(p['path'])!=b.ROOT for k,p in self.profiles.items()), '当前备份属于其他手机。')
                options={}
                for key,allowed in [('interval',(0,1,6,12,24)),('batteryMin',(0,20,40,60,80)),('remind',(0,7,14,30))]:
                    value=data.get(key,self.state[key])
                    b.check(type(value)==int and value in allowed,'无效的自动备份设置。')
                    options[key]=value
                options['chargingOnly']=data.get('chargingOnly',self.state['chargingOnly']) is True
                self.write_settings(autoDevice=device,destinationVolume=volume,**options)
                self.auto_device, self.volume, self.auto_seen = device, volume, True
                self.next_auto=time.monotonic()+options['interval']*3600
                self.update(automatic=bool(device),autoNote='',**options)
                return self.snapshot()
        if op in ('report','details'):
            with self.lock:
                self.check_location(data)
                if op == 'details':
                    b.check(self.preview and self.state['preview']['id']==data.get('preview')
                            and not self.busy, '预览已过期。')
                    return dict(items=maintenance.changes(self.preview[3]))
                report = self.reports.get(data.get('kind'))
                b.check(report and report['id']==data.get('id'), '请重新检查。')
                if data['kind']=='album':
                    return {k:v for k,v in report.items() if k!='entries' and not k.startswith('_')}
                if data['kind']=='transfer':
                    return dict(report,items=[r[:3] for r in report['items']])
                return report
        if op in ('drives', 'directory', 'destination'):
            with self.lock:
                b.check(not self.busy, '任务进行中，请在任务结束后更改保存位置。')
                self.check_location(data)
                if op == 'drives':
                    return dict(drives=destinations.drives())
                if op == 'directory':
                    return self.browse_destination(data.get('path'))
                b.check(not self.power.pending,'请先取消关机倒计时。')
                self.switch_destination(data)
                return self.snapshot()
        elif op in ('ping', 'pause', 'resume'):
            with self.lock:
                if op == 'pause':
                    b.check(not self.busy, '请先停止当前任务。')
                    self.connected = self.preview = b.SERIAL = None
                    self.invalidate_phone_views()
                    self.update(paused=True, connection='paused', phone={}, preview=None, omissions=None,
                                connectionInfo='本助手已停止检测。系统 USB 授权不受影响。')
                else:
                    if op == 'resume':
                        b.check(not self.busy, '请先等待任务结束。')
                        self.update(paused=False)
                    if self.power.pending:
                        self.refresh_storage()
                        result=self.power.tick(time.monotonic())
                        if result:
                            self.history.add('power','info',result)
                            if self.state['job']:
                                self.state['job']['message']=result
                    else:
                        self.ping(force=op=='resume')
        elif op == 'folders':
            with self.lock:
                b.check(not self.busy, '任务进行中，请稍后浏览。')
                self.phone()
                return dict(folders=b.folders(data.get('parent','')))
        elif op == 'save':
            with self.lock:
                b.check(not self.busy, '请在当前任务结束后设置。')
                mode = data.get('check')
                b.check(mode in ('fast', 'disk', 'original'), '未知校验设置。')
                policy = data.get('mode', self.state['mode'])
                b.check(policy in ('append', 'mirror'), '未知备份模式。')
                prefs = dict(roots=b.normalize_roots(data.get('roots')),
                             allFiles=data.get('allFiles') is True, check=mode, mode=policy)
                self.check_location(data)
                keep_auto = (prefs['roots']==b.normalize_roots(self.state['roots']) and
                             prefs['allFiles']==self.state['allFiles'] and policy=='append')
                self.write_settings(**prefs, autoDevice=self.auto_device if keep_auto else None)
                if not keep_auto:
                    self.auto_device = None
                    self.reports.pop('omissions',None)
                    self.reports.pop('duplicates',None)
                    self.invalidate_insights()
                    self.update(automatic=False,autoNote='',omissions=None,duplicates=None)
                strict_rescan=(mode=='original' and policy=='append' and self.state['check']!='original'
                               and (self.state['preview'] or {}).get('skipped'))
                if (strict_rescan or b.normalize_roots(self.state['roots']) != prefs['roots']
                        or self.state['allFiles'] != prefs['allFiles'] or policy != self.state['mode']):
                    self.preview = None
                    self.update(preview=None)
                self.update(**prefs)
                self.update_estimate()
        elif op == 'start':
            b.check(data.get('kind')!='auto','自动备份只能由已授权的计划触发。')
            self.start(data)
        elif op == 'stop':
            self.cancel()
        elif op == 'find':
            with self.lock:
                self.check_location(data)
                return self.search(data)
        elif op == 'changes':
            with self.lock:
                p = self.state['preview']
                b.check(p and p['id'] == data.get('preview') and self.preview and not self.busy,
                        '预览已失效，请重新扫描。')
                plan = self.preview[3]
                return dict(files=plan.recycled, missing=plan.missing, folders=plan.prune,
                            renames=[[src,dst] for dst,src in plan.renames.items()])
        elif op == 'open':
            with self.lock:
                self.check_location(data)
                target = data.get('target')
                if target != 'program':
                    destinations.check(b.ROOT, self.volume)
                path = {'backup': b.ROOT, 'current': b.ROOT/files.LIVE, 'bin': b.ROOT/files.BIN,
                        'program': b.HERE, 'restored': self.restored}.get(target)
                if target=='exported' and self.exported:
                    path,volume=self.exported
                    destinations.check(path,volume)
                b.check(path and path.is_dir(), '目录还不存在，首次备份时会自动创建。')
                os.startfile(str(path))
        else:
            b.check(op == 'state', '不支持的请求。')
        return self.snapshot()
