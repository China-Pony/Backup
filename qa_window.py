"""Optional Windows WebView2 smoke test in a temporary profile with a simulated phone."""
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import app
import backup
import health
import lifecycle
from test_folder_store import Phone


def worker(base, recovering):
    with ExitStack() as stack:
        exe=lifecycle.host_path()
        assert exe.is_file(), 'Run build_window.py first'
        host=lifecycle.Host
        stack.enter_context(patch.object(backup,'HERE',base))
        stack.enter_context(patch.object(lifecycle,'host_path',return_value=exe))
        stack.enter_context(patch.object(lifecycle,'Host',lambda url:host(url,hidden=True)))
        stack.enter_context(patch.object(lifecycle.windowing,'open_window',side_effect=AssertionError('fallback')))
        stack.enter_context(patch.object(health,'measure',return_value={'risk':False}))
        controller=Phone(base).install(stack)
        controller.state.update(standalone=True,tray=False,updates=False,welcome=False)
        stack.enter_context(patch.object(app,'Controller',return_value=controller))
        orig=app.make_server
        def create(ctl):
            server=orig(ctl)
            def check():
                try:
                    def wait(predicate):
                        deadline=time.monotonic()+25
                        while not predicate():
                            if time.monotonic()>deadline:
                                raise TimeoutError()
                            time.sleep(.1)
                    wait(lambda:getattr(server,'desktop',None) and server.desktop.host and server.desktop.host.ready)
                    life=server.desktop
                    wait(lambda:life.window_file.exists() and life.clients==set())
                    assert controller.state['recoveryHold']==recovering
                    if not recovering:
                        first=life.host
                        # Minimize only the hidden window owned by this fixture.
                        import ctypes
                        from ctypes import wintypes
                        user=ctypes.windll.user32
                        windows=[]
                        @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
                        def find(hwnd,_):
                            pid=wintypes.DWORD()
                            user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
                            if pid.value==first.proc.pid and user.IsWindowVisible(hwnd):
                                windows.append(hwnd)
                            return True
                        user.EnumWindows(find,0)
                        assert len(windows)==1,windows
                        hwnd=wintypes.HWND(windows[0])
                        user.ShowWindowAsync(hwnd,6)
                        wait(lambda:user.IsIconic(hwnd))
                        server.last_seen-=3600
                        time.sleep(.8)
                        app.launch()
                        wait(lambda:not life.activate.is_set() and not user.IsIconic(hwnd))
                        assert first is life.host
                        first.proc.terminate()
                        wait(lambda:life.host and life.host is not first and life.host.ready)
                        assert life.failures==1
                        print('Native window relaunched with the same backend',flush=True)
                        os._exit(9)
                    wait(lambda:not controller.busy)
                    assert controller.state['job']['kind']=='refresh'
                    life.request(dict(op='exitApp'))
                except BaseException:
                    import traceback
                    traceback.print_exc()
                    os._exit(64)
            threading.Thread(target=check,daemon=True).start()
            return server
        stack.enter_context(patch.object(app,'make_server',create))
        app.launch(recovering)


if __name__=='__main__':
    if sys.argv[1:2]==['--fixture']:
        worker(Path(sys.argv[2]),sys.argv[3]=='--recover')
    else:
        with tempfile.TemporaryDirectory() as tmp:
            records=[]
            def run(command,**opts):
                return subprocess.run([sys.executable,'-B',__file__,'--fixture',tmp,command[-1]],
                                      timeout=85,**opts)
            assert lifecycle.supervise(records.append,run)==0
            assert records==['worker-exit code=9'],records
            log=(Path(tmp)/'.local/lifecycle.log').read_text('utf8')
            assert log.count('native-ready')==3 and 'worker-recovered-schedules-paused' in log,log
            assert '127.0.0.1' not in log
            print('Worker recovered once, plans on hold, clean exit')
