"""Exercise the complete UI with real thumbnails and an isolated, memory-only target."""
from contextlib import ExitStack
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from unittest.mock import patch
from PIL import Image,ImageOps

import app
import folder_store as fs
import phone_restore as pr
from qa_ui import make_clip
from test_folder_store import Phone


def main():
    here=Path(__file__).resolve().parent
    output=here/'.local'/'ui-review'
    output.mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack:
        phone=Phone(stack.enter_context(tempfile.TemporaryDirectory()))
        colors=['#355f94','#a25035','#395943','#703360','#027b86','#8b5e25','#505a86','#795343','#b75f76']
        for i,c in enumerate(colors):
            image=Image.linear_gradient('L').resize((1024,768))
            raw=io.BytesIO()
            ImageOps.colorize(image,c,'#f2edd1').save(raw,'JPEG')
            phone.files[f'DCIM/Camera/IMG_{i:04}.jpg']=raw.getvalue()
        pair='DCIM/Camera/IMG_0000.jpg'
        movie='Movies/旅行.webm'
        phone.files[pair+'.xmp']=b'XMP sample'
        phone.files[movie]=make_clip()
        phone.dirs.add('Movies')
        ctrl=phone.install(stack)
        ctrl.state['roots']=['DCIM','Pictures','Movies']
        ctrl.ping(True)
        for kind in ('scan','backup'):
            ctrl.start(dict(kind=kind,preview=(ctrl.state['preview'] or {}).get('id')))
            ctrl.worker.join(10)
            assert ctrl.state['job']['status']=='success'
        original=dict(phone.files)
        phone.files={'Pictures/微信/雪.jpg':b'other','DCIM/Camera/relocated.jpg':original['DCIM/Camera/IMG_0008.jpg']}
        before=fs.load()
        def upload(row,done):
            data=b''.join(pr.chunks(row,done))
            assert row['name'] not in phone.files
            assert hashlib.sha256(data).hexdigest()==row['sha']
            phone.files[row['name']]=data
            return []
        stack.enter_context(patch('backup.folders',return_value=['DCIM','Movies','Pictures']))
        stack.enter_context(patch.object(pr,'send',side_effect=upload))
        stack.enter_context(patch.object(pr,'available',return_value=65536*1024**2))
        stack.enter_context(patch.object(pr,'probe'))
        server=stack.enter_context(app.make_server(ctrl))
        thread=threading.Thread(target=server.serve_forever,args=(.05,),daemon=True)
        thread.start()
        try:
            subprocess.run(['node',str(here/'qa_return.cjs')],check=True,timeout=90,
                           env=dict(os.environ,TEST_URL=server.url,UI_SCREENSHOTS=str(output)))
            assert all(phone.files[n]==original[n] for n in (pair,pair+'.xmp',movie))
            assert phone.files['Pictures/微信/雪.jpg']==b'other'
            assert len(phone.files)==5 and fs.load()==before
        finally:
            server.shutdown()
            ctrl.cancel()
            ctrl.worker.join(10)


if __name__=='__main__':
    main()
