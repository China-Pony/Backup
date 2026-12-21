"""Optional Edge freeze/restore test. Pass --long for the former four-minute limit."""
from contextlib import ExitStack
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import app
import health
import lifecycle
from PIL import Image
from test_folder_store import Phone


def main():
    with ExitStack() as stack:
        base=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        phone=Phone(base)
        buf=io.BytesIO()
        Image.new('RGB',(40,40),'green').save(buf,format='PNG')
        phone.files={f'DCIM/Camera/{n}.png':buf.getvalue() for n in range(40)}
        controller=phone.install(stack)
        controller.state.update(roots=['DCIM'],welcome=False)
        stack.enter_context(patch.object(health,'measure',return_value={'risk':False}))
        controller.ping(force=True)
        for k in ('scan','backup'):
            controller.start(dict(kind=k,preview=(controller.state['preview'] or {}).get('id')))
            controller.worker.join(10)
            assert controller.state['job']['status']=='success'
        srv=stack.enter_context(app.make_server(controller))
        srv.timeout=.05
        life=srv.desktop=lifecycle.Desktop(controller,srv.url,base,lifecycle.Events(base))
        life.mode='browser'
        life.start_time=time.monotonic()
        duration=246 if '--long' in sys.argv else 3
        proc=subprocess.Popen(['node',str(Path(__file__).with_suffix('.cjs'))],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            env=dict(os.environ,TEST_URL=srv.url,FREEZE_SECONDS=str(duration)))
        max_idle=0
        try:
            end=time.monotonic()+duration+65
            while proc.poll() is None and time.monotonic()<end:
                now=time.monotonic()
                max_idle=max(max_idle,now-srv.last_seen)
                assert not life.tick(now,'')
                srv.handle_request()
            out,_=proc.communicate(timeout=4)
            print(out.decode('utf8',errors='replace'))
            assert proc.returncode==0
            assert max_idle>=duration-1, max_idle
            print('Longest real heartbeat gap',round(max_idle,1),'s')
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(5)
            life.close()


if __name__=='__main__':
    main()
