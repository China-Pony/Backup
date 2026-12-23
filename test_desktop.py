"""Controller integration tests with isolated archives and a simulated phone."""
from contextlib import ExitStack, redirect_stdout
import hashlib
import http.client
import io
import json
from pathlib import Path
import shlex
import tarfile
import tempfile
import threading
from types import SimpleNamespace
import unittest
import zipfile
from unittest.mock import patch

import app
import backup as b
import desktop as ui
import platform_tools as pt


class DemoPhone:
    """Only used by tests. The fixture includes binary metadata and a separate sidecar."""
    def __init__(self, root):
        self.root = Path(root)
        self.folder = 'DCIM/相机 01'
        self.files = {
            self.folder + '/IMG_A.jpg': b'\xff\xd8\xff\xe1Exif\x00\x00\x00GPS\x00\xfe\xff\xd9EmbeddedVideo',
            self.folder + '/IMG_A.xmp': b'<xmpmeta/>',
            'Pictures/WeiXin/IMG_2.heic': b'\x00' * 200,
        }
        self.received = []
        self.mismatch = False

    def tool(self, args, data=None, timeout=None):
        cmd = args[-1]
        if cmd == 'get-serialno':
            return b'simulated'
        if cmd == 'get-state':
            return b'device'
        if cmd==b.compat.PROBE:
            return ('\n'.join(b.compat.FEATURES)+'\nend\n').encode()
        if cmd==b.compat.PROPS:
            return b'Xiaomi\nXiaomi\n36\nXiaomi 14 Pro\nTest model\nOS3\n'
        if cmd.startswith('content query'):
            return b'No result found.'
        if cmd.startswith('getprop'):
            return (b'Xiaomi 14 Pro\nTest model\n16\nOS3\n  status: 2\n  level: 87\n  scale: 100\n'
                    b'/dev/fuse 480000000 200000000 280000000 41% /storage\n')
        if 'sha256sum' in cmd:
            return b''.join(hashlib.sha256(b'bad' if self.mismatch else self.files[x.decode()[2:]]).hexdigest().encode()+b'\n'
                            for x in data.split(b'\0') if x)
        if 'mindepth' in cmd:
            parent = shlex.split(cmd)[4].removeprefix('./')
            return b''.join(('./'+folder+'\0').encode() for folder in
                             {'':['DCIM','Pictures'],'DCIM':['相机 01'],'Pictures':['WeiXin']}.get(parent,[]))
        if 'printf' in cmd:
            folders = shlex.split(cmd.split('for d in ')[1].split('; do')[0])
            return b''.join(f'{len(blob)} 1710000000.0 ./{name}\0'.encode()
                            for name,blob in self.files.items()
                            if any(('./'+name).startswith(f+'/') for f in folders))
        raise AssertionError(cmd)

    def transfer(self, rows, output=None, local=False):
        self.received.append([r[0] for r in rows])
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w') as t:
            for name, size, stamp in rows:
                ti = tarfile.TarInfo(name)
                ti.size = size
                ti.mtime = int(stamp.split('.')[0])
                t.addfile(ti, io.BytesIO(self.files[name]))
        data.seek(0)
        return b.inspect(data, rows, output)

    def install(self, stack):
        stack.enter_context(patch.object(b, 'ROOT', self.root/'archives'))
        stack.enter_context(patch.object(b, 'adb_path', return_value='simulated'))
        stack.enter_context(patch.object(b, 'tool', self.tool))
        stack.enter_context(patch.object(b, 'binary_result', lambda cmd,data:self.tool([cmd],data)))
        stack.enter_context(patch.object(b, 'room'))
        stack.enter_context(patch.object(b, 'transfer', self.transfer))
        stack.enter_context(patch.object(b, 'CAPS', {}))
        stack.enter_context(patch.object(b, 'ADB', None))
        stack.enter_context(patch.object(b, 'SERIAL', None))
        return ui.Controller(self.root/'prefs.json')


class ControllerTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(redirect_stdout(io.StringIO()))
        self.phone = DemoPhone(tmp)
        self.ctrl = self.phone.install(self.enterContext(ExitStack()))

    def run_job(self, kind, expected='success', **kw):
        self.ctrl.start(dict(kind=kind, **kw))
        self.ctrl.worker.join(timeout=4)
        state = self.ctrl.snapshot()
        self.assertFalse(state['busy'])
        self.assertEqual(state['job']['status'], expected, state['job'])
        return state

    def choose(self):
        self.ctrl.api(dict(op='save', roots=[self.phone.folder], check='original', allFiles=True))

    def test_full_incremental_restore(self):
        s = self.run_job('refresh')
        self.assertEqual((s['connection'], s['phone']['battery']), ('online', 87))
        self.assertEqual(self.ctrl.api(dict(op='folders',parent='DCIM'))['folders'],[self.phone.folder])
        self.choose()
        self.assertEqual(ui.Controller(self.ctrl.settings).state['roots'], [self.phone.folder])
        p = self.run_job('scan')['preview']
        self.assertEqual(p['new'], 2)
        self.assertFalse(b.ROOT.exists())
        result = self.run_job('backup',preview=p['id'])
        self.assertTrue(result['packs'][0]['strict'])
        self.assertEqual(self.run_job('scan')['preview']['count'], 0)
        new = self.phone.folder+'/IMG_B.dng'
        self.phone.files[new] = b'NEW\x00RAW'
        p = self.run_job('scan')['preview']
        self.run_job('backup',preview=p['id'])
        self.assertEqual(self.phone.received[-1],[new])
        self.run_job('verify')
        hit = self.ctrl.api(dict(op='find',q='IMG_A.jpg'))['hits'][0]
        self.run_job('restore', **hit)
        self.assertEqual((self.ctrl.restored/'IMG_A.jpg').read_bytes(), self.phone.files[hit['name']])
        self.assertEqual(len(self.ctrl.api(dict(op='find',q='.xmp'))['hits']),1)

    def test_bad_original_not_published(self):
        self.choose()
        self.phone.mismatch = True
        p = self.run_job('scan')['preview']
        result = self.run_job('backup',expected='error',preview=p['id'])
        self.assertIn('不一致',result['job']['message'])
        self.assertNotIn('remaining', result['job'])
        self.assertFalse(self.ctrl.settings.with_name('timing.json').exists())
        self.assertEqual(b.catalog(),[])

    def test_restore_rejects_reserved_windows_names(self):
        for leaf in ('NUL.jpg', 'COM1', 'LPT¹.dat', 'CON.txt', 'AUX.png', 'CONIN$'):
            with self.subTest(leaf=leaf), self.assertRaisesRegex(ValueError, '文件名'):
                ui.recover((None, {'rows': [('DCIM/' + leaf, 0, 0)]}), 0)
        self.assertFalse((b.ROOT.parent/'已恢复文件').exists())

    def test_preview_delta_and_switch_check_without_rescan(self):
        p = self.run_job('scan')['preview']
        self.assertEqual(p['packs'], 1)
        self.assertGreater(p['estimate']['low'], 0)
        with patch.object(b, 'inventory', side_effect=AssertionError('second scan')):
            def change(mode):
                result = self.ctrl.api(dict(op='save', roots=p['roots'], check=mode))['preview']
                self.assertEqual(result['id'], p['id'])
                return result['estimate']['low']
            self.assertLess(change('fast'), p['estimate']['low'])
            self.assertGreater(change('original'), p['estimate']['low'])
        job = self.run_job('backup', preview=p['id'])['job']
        self.assertIn('elapsed', job)
        self.assertNotIn('remaining', job)
        current = self.run_job('scan')['preview']
        self.assertIsNone(current['estimate'])
        self.assertEqual(current['packs'], 0)
        self.phone.files['Pictures/WeiXin/IMG_2.heic'] = b'x'
        inc = self.run_job('scan')['preview']
        self.assertEqual((inc['new'], inc['changed'], inc['skipped']), (0, 1, 2))
        self.assertEqual(inc['estimate'], ui.timing.preview(1, 1, 1, 'files-original', {}))

    def test_live_estimate_across_real_controller_phases(self):
        self.choose()
        phases = []
        original = self.ctrl.progress
        def observe(event, **data):
            original(event, **data)
            if 'stage' in data:
                job = self.ctrl.snapshot()['job']
                self.assertGreater(job['remaining'], 0)
                self.assertGreaterEqual(job['elapsed'], 0)
                phases.append((job['index'], job['count'], data['stage']))
        with patch.object(b, 'PART_LIMIT', 1), patch.object(self.ctrl, 'progress', observe):
            p = self.run_job('scan')['preview']
            self.assertEqual(p['packs'], 2)
            self.run_job('backup', preview=p['id'])
        self.assertEqual(phases, [(i, 2, s) for i in (1, 2) for s in ('write', 'hash', 'local', 'phone')])
        self.assertNotIn('remaining', self.run_job('verify')['job'])

    def test_successful_probe_calibrates_next_scan_only(self):
        before = self.run_job('scan')['preview']
        def simulated_probe(rows):
            b.notify('phase', label='测试硬盘写入', size=600_000_000)
            b.notify('rate', speed=30_000_000, sample=(600_000_000, 200, 20))
        with patch.object(b, 'probe', simulated_probe):
            self.run_job('test')
        after = self.run_job('scan')['preview']
        self.assertFalse(before['estimate']['calibrated'])
        self.assertTrue(after['estimate']['calibrated'])
        self.assertGreater(after['estimate']['low'], before['estimate']['low'])
        self.assertFalse(b.ROOT.exists())

    def test_pause_resume_and_stale_scan(self):
        p = self.run_job('scan')['preview']
        self.assertTrue(self.ctrl.api(dict(op='pause'))['paused'])
        self.assertIsNone(self.ctrl.snapshot()['preview'])
        with self.assertRaises(ValueError):
            self.ctrl.api(dict(op='folders'))
        self.assertEqual(self.ctrl.api(dict(op='resume'))['connection'],'online')
        with self.assertRaises(ValueError):
            self.ctrl.start(dict(kind='backup', preview=p['id']))

    def test_interrupt_does_not_commit(self):
        p = self.run_job('scan')['preview']
        old = self.phone.transfer
        def stop(*args):
            digest = old(*args)
            self.ctrl.cancel()
            return digest
        with patch.object(b,'transfer',stop):
            job = self.run_job('backup','stopped',preview=p['id'])['job']
        self.assertNotIn('remaining', job)
        self.assertIn('elapsed', job)
        self.assertEqual(b.catalog(),[])

    def test_paths_and_status(self):
        for invalid in ('/sdcard', 'a/../x', './share', '', 'a\\b', 'ab\0cd'):
            with self.assertRaises(ValueError):
                b.normalize_roots([invalid])
        weird = "DCIM/猫's $(movie) & ."
        self.assertEqual(b.normalize_roots([weird, weird+'/more', 'DCIM2']),[weird,'DCIM2'])
        self.phone.files[weird+'/q.jpg'] = b'JPG'
        self.assertEqual(b.inventory([weird])[0][0],weird+'/q.jpg')
        self.assertEqual(ui.connection_error('error: device unauthorized')[0], 'authorize')
        self.assertEqual(ui.connection_error('more than one device')[0], 'multiple')
        self.assertEqual(ui.connection_error('no devices/emulators found')[0], 'offline')
        self.assertEqual(ui.connection_error('device offline')[0], 'interrupted')

    def test_space_block_and_selected_folder(self):
        self.choose()
        usage = SimpleNamespace(total=3*10**12, free=5*b.GB)
        with patch.object(ui.shutil, 'disk_usage', return_value=usage):
            p = self.run_job('scan')['preview']
            self.assertEqual(p['summary'][0]['count'], 2)
            self.assertIn('空间不足', p['warning'])
            with self.assertRaisesRegex(ValueError, '空间不足'):
                self.ctrl.start(dict(kind='backup', preview=p['id']))
            self.assertFalse(b.ROOT.exists())
            usage.free = 334730788864
            with patch.object(b, 'inventory', side_effect=AssertionError('unexpected rescan')):
                updated = self.ctrl.api({'op':'ping'})['preview']
                self.assertEqual(updated['id'], p['id'])
                self.assertEqual(updated['warning'], '')
                self.assertIn('空间不足', p['warning'])
                usage.free = b.GB
                with self.assertRaisesRegex(ValueError, '空间不足'):
                    self.ctrl.start(dict(kind='backup', preview=p['id']))
                usage.free = 334730788864
                self.run_job('backup', preview=p['id'])

    def test_disk_tracks_windows_without_catalog_scan_or_phone(self):
        usage = SimpleNamespace(total=3000260562944, free=181489037312)
        with patch.object(ui.shutil, 'disk_usage', return_value=usage), \
             patch.object(b, 'catalog', side_effect=AssertionError('unexpected catalog scan')):
            first = self.ctrl.api({'op':'pause'})
            self.assertEqual(first['storage']['free'], 181489037312)
            usage.free = 334730788864
            current = self.ctrl.api({'op':'ping'})
            self.assertEqual(current['storage']['free'], 334730788864)
            self.assertTrue(current['paused'])
            self.assertEqual(first['storage']['free'], 181489037312)
            with patch.object(self.ctrl, 'busy', True):
                usage.free -= 500000000
                self.assertEqual(self.ctrl.api({'op':'state'})['storage']['free'], usage.free)
            with patch.object(ui.shutil, 'disk_usage', side_effect=OSError('unavailable')):
                self.assertIsNone(self.ctrl.api({'op':'state'})['storage'])
            self.assertEqual(self.ctrl.api({'op':'state'})['storage']['free'], usage.free)

    def test_volume_notice_is_specific_to_checked_drive(self):
        path = self.ctrl.settings.with_name('volume-warning.json')
        volume = Path(b.ROOT.anchor).stat().st_dev
        path.write_text(json.dumps(dict(volume=volume+1, message='wrong drive')))
        self.assertEqual(self.ctrl.snapshot()['volumeNotice'], '')
        if volume:
            path.write_text(json.dumps(dict(volume=volume, message='check disk')))
            self.assertEqual(self.ctrl.snapshot()['volumeNotice'], 'check disk')

    def test_install_requires_explicit_opt_in(self):
        with patch.object(b, 'adb_path', return_value=None), patch.object(pt, 'install') as setup:
            with self.assertRaises(ValueError):
                self.ctrl.start({'kind':'install'})
            setup.assert_not_called()
            self.run_job('install', acceptTerms=True)
            setup.assert_called_once()

    def test_install_uses_checked_files_only(self):
        zipdata = io.BytesIO()
        with zipfile.ZipFile(zipdata,'w') as z:
            for name in ('adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll', 'NOTICE.txt',
                         'source.properties', 'unrelated.exe', '../bad.txt'):
                z.writestr('platform-tools/'+name,b'fixture')
        blob = zipdata.getvalue()
        info = ('platform-tools_r0.0.0-win.zip', len(blob), 'sha256', hashlib.sha256(blob).hexdigest())
        with patch.object(b, 'HERE', self.phone.root), patch.object(pt, 'stable_package', return_value=info), \
             patch.object(pt.urllib.request, 'urlopen',side_effect=[io.BytesIO(b'bad'),io.BytesIO(blob)]):
            with self.assertRaises(ValueError):
                pt.install()
            self.assertFalse((self.phone.root/'platform-tools').exists())
            pt.install()
            self.assertEqual((self.phone.root/'platform-tools'/'adb.exe').read_bytes(), b'fixture')
            self.assertFalse((self.phone.root/'bad.txt').exists())
            self.assertFalse((self.phone.root/'platform-tools'/'unrelated.exe').exists())

    def test_http_local_session(self):
        with app.make_server(self.ctrl) as srv:
            thread = threading.Thread(target=srv.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                def post(origin,key):
                    conn = http.client.HTTPConnection(srv.host, timeout=3)
                    conn.request('POST','/api',json.dumps(dict(op='state')),
                                 {'Content-Type':'application/json','Origin':origin,'X-Session': key})
                    response = conn.getresponse()
                    response.read()
                    conn.close()
                    return response.status
                origin = 'http://'+srv.host
                self.assertEqual(post(origin,srv.token),200)
                self.assertEqual(post('https://example.com',srv.token),403)
                self.assertEqual(post(origin,'missing'),403)
            finally:
                srv.shutdown()
