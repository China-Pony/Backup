"""Desktop lifetime, independent of renderer timers and task progress."""
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import backup
import windowing


class Events:
    """Bounded event log. Never record URLs, tokens, paths or exception text."""
    def __init__(self, runtime):
        self.path = runtime/'lifecycle.log'
        self.lock = threading.Lock()

    def __call__(self, event):
        with self.lock:
            try:
                if self.path.is_symlink() or (self.path.exists() and self.path.stat().st_nlink != 1):
                    return
                if self.path.exists() and self.path.stat().st_size > 256*1024:
                    os.replace(self.path, self.path.with_suffix('.previous.log'))
                with self.path.open('a', encoding='utf8') as f:
                    f.write(time.strftime('%Y-%m-%d %H:%M:%S ')+event+'\n')
            except OSError:
                pass


def supervise(log, run=subprocess.run):
    """Only a dead worker is replaced. Never spawn a second worker on slow I/O."""
    command = [sys.executable]
    if not getattr(sys, 'frozen', False):
        command += ['-B','-X','utf8',str(backup.HERE/'app.py')]
    failures = deque()
    recovering = False
    while True:
        result = run(command + ['--recover' if recovering else '--worker'],
                     creationflags=backup.QUIET)
        if result.returncode in (0, 64):
            return result.returncode
        now = time.monotonic()
        while failures and failures[0] < now-120:
            failures.popleft()
        failures.append(now)
        log('worker-exit code='+str(result.returncode))
        if len(failures)>2:
            log('restart-limit')
            raise RuntimeError('后台连续异常退出，已停止自动重启。请查看 .local/lifecycle.log。')
        recovering = True
        time.sleep(len(failures))


def activate(url):
    if not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}/#[0-9a-f]{64}', url):
        raise RuntimeError('窗口正在启动，请稍后再试。')
    origin,token=url.split('/#')
    request=urllib.request.Request(origin+'/api',b'{"op":"activate"}',
            headers={'Content-Type':'application/json','Origin':origin,'X-Session':token})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request,timeout=5) as response:
        if not json.load(response).get('ok'):
            raise RuntimeError('窗口暂时无法打开。')


def host_path():
    if getattr(sys,'frozen',False):
        return backup.HERE/'window'/'BackupWindow.exe'
    return backup.HERE/'build'/'window'/'BackupWindow.exe'


class Host:
    def __init__(self, url, check=False, hidden=False):
        args=[str(host_path())]+(['--check'] if check else ['--hidden'] if hidden else [])
        self.events=queue.SimpleQueue()
        self.proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL,creationflags=backup.QUIET)
        self.started=time.monotonic()
        self.ready=False
        self.send(url)
        threading.Thread(target=self.receive,daemon=True).start()

    def receive(self):
        with self.proc.stdout as stream:
            for msg in stream:
                self.events.put(msg.strip().decode('ascii',errors='ignore'))

    def send(self, command):
        try:
            self.proc.stdin.write((command+'\n').encode('ascii'))
            self.proc.stdin.flush()
        except (OSError,ValueError):
            pass

    def close(self):
        self.send('quit')
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            # This helper owns only the web view. The backup worker is separate.
            self.proc.terminate()
            self.proc.wait(timeout=3)


def library(controller):
    raw=str(controller.volume or '')+'\0'+str(backup.ROOT).casefold()
    return hashlib.sha256(raw.encode('utf8')).hexdigest()


def checked_page(value):
    if not isinstance(value,dict) or value.get('view') not in (
            'home','phone','returnPhone','history','gallery','mobile','tools','settings','search','stats'):
        raise ValueError('无效页面。')
    result={'view':value['view']}
    for key in ('photoQ','photoMonth','photoFilter','photoOrder','collectionId','mobileScope'):
        text=value.get(key,'')
        if isinstance(text,str):
            result[key]=text[:2048] if key=='mobileScope' else text[:240]
    for key in ('photoStart','top','gridTop'):
        pos=value.get(key)
        if type(pos)==int and 0<=pos<=100000000:
            result[key]=pos
    if type(value.get('virtualMode'))==bool:
        result['virtualMode']=value['virtualMode']
    return result


class Desktop:
    def __init__(self, controller, url, runtime, log, recovering=False):
        self.controller=controller
        self.url=url
        self.log=log
        self.runtime=runtime
        self.host=None
        self.failures=0
        self.activate=threading.Event()
        self.closed=None
        self.mode=''
        self.clients=set()
        self.closed_clients=deque(maxlen=128)
        self.lock=threading.RLock()
        self.window_file=runtime/'window.json'
        self.start_time=time.monotonic()
        self.last_event={}
        controller.update(recoveryHold=recovering,windowMode='')
        if recovering:
            self.log('worker-recovered-schedules-paused')

    def open(self):
        with self.lock:
            self.closed=None
            if self.host and self.host.proc.poll() is None:
                self.host.send('show')
                return
            if self.host:
                self.host.close()
                self.host=None
            native=self.controller.state['standalone']
            if native and self.failures<2 and host_path().is_file():
                try:
                    self.host=Host(self.url)
                    self.mode='native'
                    self.log('window-native')
                    return
                except OSError:
                    self.log('native-unavailable')
            self.mode='browser'
            self.start_time=time.monotonic()
            self.log('browser-fallback' if native else 'browser-mode')
            try:
                if windowing.open_window(self.url,False):
                    return
            except OSError:
                pass
            self.log('browser-unavailable')
            # A presentation failure cannot tear down an active worker.
            if not self.controller.busy and not self.controller.state['tray']:
                raise RuntimeError('无法打开窗口，请检查默认浏览器。')

    def page(self, data):
        with self.controller.lock:
            self.controller.check_location(data)
            key=library(self.controller)
            if 'page' not in data:
                try:
                    obj=json.loads(self.window_file.read_text('utf8'))
                    if obj['library']==key:
                        return checked_page(obj['page'])
                except (ValueError,KeyError,TypeError,OSError):
                    pass
                return {}
            value=checked_page(data['page'])
            payload=json.dumps(dict(library=key,page=value),ensure_ascii=False)
            with tempfile.NamedTemporaryFile(dir=self.runtime,delete=False) as f:
                f.write(payload.encode('utf8'))
            try:
                os.replace(f.name,self.window_file)
            finally:
                Path(f.name).unlink(missing_ok=True)
            return {}

    def client(self, client, leaving=False):
        if not re.fullmatch(r'[0-9a-f]{32}',client):
            return
        with self.lock:
            if self.mode!='browser':
                return
            if leaving:
                self.clients.discard(client)
                self.closed_clients.append(client)
                if not self.clients:
                    self.closed=time.monotonic()
            elif client not in self.closed_clients:
                self.clients.add(client)
                self.closed=None

    def request(self, data):
        op=data['op']
        if op=='activate':
            self.activate.set()
            return dict(ok=True)
        if op=='windowState':
            return self.page(data)
        if op=='windowEvent':
            event=data.get('event')
            if event in ('hidden','visible','freeze','resume','restored','transport','http','session','render','timeout','leaving'):
                now=time.monotonic()
                if now-self.last_event.get(event,-100)>3:
                    self.log('page-'+event)
                    self.last_event[event]=now
            return {}
        if op=='exitApp':
            with self.controller.lock:
                backup.check(not self.controller.busy and not self.controller.power.pending and
                             not self.controller.updating.locked(),'请等待任务完成或取消关机倒计时。')
                self.controller.exiting=True
                self.log('explicit-exit')
            return {}
        return self.controller.api(data)

    def tick(self, now, tray):
        if self.activate.is_set():
            self.activate.clear()
            self.open()
        if self.host:
            while not self.host.events.empty():
                event=self.host.events.get()
                if event=='ready':
                    self.host.ready=True
                    self.log('native-ready')
                elif event=='renderer-restart':
                    self.log(event)
                elif event in ('terms','tools'):
                    path='studio/terms' if event=='terms' else 'tools/releases/platform-tools'
                    try:
                        windowing.open_window('https://developer.android.com/'+path,False)
                    except OSError:
                        self.log('browser-unavailable')
            code=self.host.proc.poll()
            timeout=code is None and not self.host.ready and now-self.host.started>35
            if code is not None or timeout:
                self.host.close()
                self.host=None
                if code==0:
                    self.closed=now
                    self.log('window-closed')
                else:
                    self.failures+=1
                    if code==2 or timeout:
                        self.failures=2
                    self.log('native-timeout' if timeout else 'native-exit code='+str(code))
                    self.open()
        ctl=self.controller
        if ctl.state['windowMode']!=self.mode:
            ctl.update(windowMode=self.mode)
        with self.lock:
            if self.mode=='browser' and not self.clients and self.closed is None and now-self.start_time>120:
                self.closed=now
                self.log('browser-not-connected')
            closed=self.closed
        if closed is None or now-closed<(1 if self.mode=='native' else 8):
            return False
        with ctl.lock:
            if ctl.power.pending or ctl.armed:
                ctl.api(dict(op='cancelPower'))
            with self.lock:
                if self.closed!=closed:
                    return False
            if tray or ctl.busy or ctl.updating.locked() or self.activate.is_set():
                return False
            ctl.exiting=True
            self.log('last-window-exit')
            return True

    def close(self):
        if self.host:
            self.host.close()
