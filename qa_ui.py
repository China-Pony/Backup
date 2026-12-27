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
from sample_video import make_clip


def main():
    here = Path(__file__).resolve().parent
    output = here / 'build' / 'ui-review'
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
