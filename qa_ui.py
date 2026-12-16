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


def main():
    here = Path(__file__).resolve().parent
    output = here / '.local' / 'ui-review'
    output.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        phone = Phone(stack.enter_context(tempfile.TemporaryDirectory()))
        ctrl = phone.install(stack)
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
            subprocess.run(['node', str(here/'qa_ui.cjs')], check=True, timeout=120,
                           env=dict(os.environ, TEST_URL=server.url, UI_SCREENSHOTS=str(output)))
        finally:
            server.shutdown()
            ctrl.cancel()
            ctrl.worker.join(10)
        shutdown.assert_not_called()


if __name__ == '__main__':
    main()
