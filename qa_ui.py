"""Run the optional Edge layout tests against an isolated local controller."""
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from unittest.mock import patch

import app
import health
import task_tools
from test_folder_store import Phone


def make_clip():
    """Build a one-second WebM from ten Pillow VP8 intra frames."""
    import io
    import struct
    from PIL import Image
    def tag(code,data):
        return bytes.fromhex(code)+(0x4000+len(data)).to_bytes(2,'big')+data
    header=tag('1a45dfa3',tag('4282',b'webm')+tag('4287',b'\x02')+tag('4285',b'\x02'))
    info=tag('1549a966',tag('2ad7b1',bytes.fromhex('0f4240'))+tag('4489',struct.pack('>d',1000))
             +tag('4d80',b'qa')+tag('5741',b'qa'))
    video=tag('e0',tag('b0',b'\x80')+tag('ba',b'\x60'))
    track=tag('ae',tag('d7',b'\x01')+tag('73c5',b'\x01')+tag('83',b'\x01')+tag('86',b'V_VP8')+video)
    frames=tag('e7',b'\0')
    for n in range(10):
        buf=io.BytesIO()
        Image.new('RGB',(128,96),(20*n,100,120)).save(buf,'WEBP')
        raw=buf.getvalue()
        assert raw[12:16]==b'VP8 '
        frames+=tag('a3',struct.pack('>BHB',129,n*100,128)+raw[20:20+int.from_bytes(raw[16:20],'little')])
    return header+tag('18538067',info+tag('1654ae6b',track)+tag('1f43b675',frames))


def main():
    here = Path(__file__).resolve().parent
    output = here / '.local' / 'ui-review'
    output.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        phone = Phone(stack.enter_context(tempfile.TemporaryDirectory()))
        from PIL import Image
        import io
        sample=io.BytesIO()
        exif = Image.Exif()
        exif[271] = 'UI test device'
        Image.linear_gradient('L').resize((2800,1800)).convert('RGB').save(sample,'JPEG',exif=exif)
        phone.files['DCIM/Camera/a.jpg']=phone.files['DCIM/Camera/b.jpg']=sample.getvalue()
        phone.files['DCIM/Camera/test.webm']=make_clip()
        tile=io.BytesIO()
        Image.new('RGB',(80,60),'#23699b').save(tile,'JPEG')
        phone.files.update({f'Pictures/分页/{i:02}.jpg':tile.getvalue() for i in range(31)})
        ctrl = phone.install(stack)
        stack.enter_context(patch('mobile_index.favorites',return_value={'dcim/camera/a.jpg'}))
        ctrl.state.update(roots=['DCIM', 'Pictures'])
        stack.enter_context(patch.object(health, 'measure', return_value={
            'risk': False, 'smart': True, 'checked': '模拟数据', 'model': '测试磁盘',
            'number': 1, 'temperature': 39, 'attributes': {}, 'events': 0, 'recent': [],
            'status': 'Healthy', 'hot': False, 'notice': '',
        }))
        shutdown = stack.enter_context(patch.object(task_tools, 'shutdown'))
        stack.enter_context(patch.object(task_tools, 'notify'))
        ctrl.ping(force=True)
        for kind in ('scan', 'backup'):
            ctrl.start(dict(kind=kind, preview=(ctrl.state['preview'] or {}).get('id')))
            ctrl.worker.join(10)
            assert ctrl.state['job']['status'] == 'success'
        ctrl.state['job'] = None
        del phone.files['Pictures/微信/雪.jpg']
        phone.files['Pictures/假期/旅行照片.jpg'] = b'x' * 300000
        server = stack.enter_context(app.make_server(ctrl))
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            target=phone.root/'album-export'
            subprocess.run(['node', str(here/'qa_ui.cjs')], check=True, timeout=120,
                           env=dict(os.environ, TEST_URL=server.url, UI_SCREENSHOTS=str(output), TEST_EXPORT=str(target)))
            second=phone.root/'second-disk'
            assert (second/'当前备份/Pictures/假期/旅行照片.jpg').read_bytes()==b'x'*300000
            assert len(list((second/'.replica-albums').glob('*.catalog.gz')))==1
            for name in ('DCIM/Camera/a.jpg','DCIM/Camera/b.jpg','DCIM/Camera/test.webm'):
                assert (target/'假日影集'/name).read_bytes()==phone.files[name]
        finally:
            server.shutdown()
            ctrl.cancel()
            ctrl.worker.join(10)
        shutdown.assert_not_called()


if __name__ == '__main__':
    main()
