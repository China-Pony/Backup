"""Destination changes never touch a real backup or require a connected phone."""
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import backup as b
import desktop
import destinations
import folder_store as files
from test_folder_store import Phone


class DestinationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.phone = Phone(self.base)
        self.ctrl = self.phone.install(self.enterContext(ExitStack()))
        self.first = b.ROOT
        self.second = self.base/'另一个盘符下的目录 B'/'2026'

    def browse(self, path):
        return self.ctrl.api(dict(op='directory', path=str(path)))

    def select(self, path):
        info = self.browse(path)
        return self.ctrl.api(dict(op='destination', path=info['path'], volume=info['volume']))

    def job(self, kind, status='success', **opts):
        self.ctrl.start(dict(kind=kind, **opts))
        self.ctrl.worker.join(5)
        result = self.ctrl.snapshot()
        self.assertEqual(result['job']['status'], status, result['job'])
        return result

    def backup(self):
        return self.job('backup', preview=self.job('scan')['preview']['id'])

    def test_round_trip_existing_root_and_incremental_scan(self):
        self.backup()
        a = self.first/files.LIVE/'DCIM/相机/2026/雪.jpg'
        self.phone.files['Pictures/小雪.jpg'] = b'new'
        p = self.job('scan')['preview']
        self.assertEqual(p['new'], 1)
        s = self.select(self.second)
        self.assertFalse(self.second.exists())
        self.assertEqual(s['packs'], [])
        self.assertIsNone(s['preview'])
        self.assertEqual(s['root'], str(self.second/files.LIVE))
        self.assertEqual(s['binPath'], str(self.second/files.BIN))
        self.assertFalse(self.ctrl.api(dict(op='find', q='雪'))['hits'])
        with self.assertRaises(ValueError):
            self.ctrl.start(dict(kind='backup', preview=p['id']))
        self.backup()
        self.assertEqual(len(self.phone.received[-1]), 3)
        self.assertEqual((self.second/files.LIVE/'Pictures/小雪.jpg').read_bytes(), b'new')
        self.assertEqual(a.read_bytes(), b'original')
        self.assertFalse((self.first/files.LIVE/'Pictures/小雪.jpg').exists())
        info = self.browse(self.first/files.LIVE)
        self.assertEqual(info['path'], str(self.first))
        self.assertEqual(info['count'], 2)
        self.assertEqual(b.ROOT, self.second)
        with patch.object(b, 'inventory', side_effect=AssertionError('phone accessed')):
            self.ctrl.api(dict(op='pause'))
            restored = self.select(self.first)
            self.assertEqual(restored['packs'][0]['count'], 2)
            self.assertTrue(restored['paused'])
            self.assertEqual(len(self.ctrl.api(dict(op='find', q='雪'))['hits']), 2)
        self.ctrl.api(dict(op='resume'))
        self.backup()
        self.assertEqual(self.phone.received[-1], ['Pictures/小雪.jpg'])

    def test_originals_and_saved_preferences_survive_restart(self):
        self.select(self.second)
        self.ctrl.api(dict(op='save', roots=['DCIM'], check='fast', mode='mirror'))
        self.backup()
        b.ROOT = self.first
        self.ctrl = desktop.Controller(self.ctrl.settings)
        s = self.job('refresh')
        self.assertEqual(s['destination'], str(self.second))
        self.assertEqual(s['mode'], 'mirror')
        self.assertEqual(s['roots'], ['DCIM'])
        self.assertEqual(len(s['packs']), 1)
        self.assertFalse(self.job('scan')['preview']['actions'])
        hit = self.ctrl.api(dict(op='find', q='雪'))['hits'][0]
        self.job('restore', **hit)
        self.assertTrue(self.ctrl.restored.is_relative_to(self.second))
        self.select(self.first)
        self.assertIsNone(self.ctrl.restored)
        self.assertEqual(self.ctrl.state['recovered'], '')

    def test_active_task_and_stale_tab_cannot_redirect(self):
        location = self.ctrl.state['locationId']
        with patch.object(self.ctrl, 'busy', True), self.assertRaisesRegex(ValueError, '任务进行中'):
            self.ctrl.api(dict(op='destination', path=str(self.second), volume='old'))
        self.assertEqual(b.ROOT, self.first)
        self.select(self.second)
        with self.assertRaisesRegex(ValueError, '保存位置已变化'):
            self.ctrl.api(dict(op='start', kind='scan', locationId=location))
        self.assertFalse(self.second.exists())

    def test_same_letter_different_volume_requires_reselection(self):
        info = self.browse(self.second)
        with self.assertRaisesRegex(ValueError, '磁盘已更换'):
            self.ctrl.api(dict(op='destination', path=info['path'], volume='other'))
        self.assertEqual(b.ROOT, self.first)
        self.select(self.second)
        self.backup()
        with patch.object(destinations, 'volume', return_value='different'):
            s = self.ctrl.snapshot()
            self.assertIsNone(s['storage'])
            self.assertIn('磁盘已更换', s['diskIssue'])
            self.assertEqual(s['packs'], [])
            self.job('scan', 'error')
        s = self.ctrl.api(dict(op='ping'))
        self.assertEqual(s['packs'][0]['count'], 2)
        self.assertFalse(s['diskIssue'])

    def test_legacy_archives_and_pending_are_scoped_to_location(self):
        b.run(b.inventory(), b.connect(), verify_new=True)
        point = self.first/'.resume-test'
        point.mkdir()
        (point/'progress.json').touch()
        (point/'pack-000001.tar').touch()
        self.select(self.second)
        self.assertFalse(self.ctrl.state['resumeHint'])
        self.assertFalse(self.ctrl.state['legacy'])
        info = self.browse(self.first)
        self.assertTrue(info['legacy'] and info['pending'])
        self.assertEqual(info['count'], 2)
        s = self.select(self.first)
        self.assertTrue(s['resumeHint'] and s['legacy'])
        self.job('verify')

    def test_invalid_index_or_failed_settings_save_keeps_old_location(self):
        self.select(self.first)
        self.backup()
        settings = self.ctrl.settings.read_bytes()
        self.second.mkdir(parents=True)
        (self.second/files.INDEX).write_text('{}')
        self.assertTrue(self.browse(self.second)['error'])
        with self.assertRaises(ValueError):
            self.select(self.second)
        with patch.object(self.ctrl, 'write_settings', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.select(self.base/'new')
        self.assertEqual(self.ctrl.settings.read_bytes(), settings)
        self.assertEqual(b.ROOT, self.first)
        self.assertEqual(len(self.ctrl.state['packs']), 1)

    def test_browse_does_not_recover_journal_or_change_active_target(self):
        self.select(self.first)
        self.backup()
        self.second.mkdir(parents=True)
        log = self.second/files.JOURNAL
        log.write_bytes(files.envelope(dict(tag='test', before='wrong-index', moves=[])))
        self.assertTrue(self.browse(self.second)['interrupted'])
        self.assertTrue(log.exists())
        with self.assertRaisesRegex(ValueError, '版本异常'):
            self.select(self.second)
        self.assertEqual(b.ROOT, self.first)
        self.assertEqual(len(self.ctrl.state['packs']), 1)
        self.assertEqual(json.loads(self.ctrl.settings.read_text(encoding='utf8'))['destination'], str(self.first))
        log.write_bytes(files.envelope(dict(tag='test', before='', moves=[])))
        self.select(self.second)
        self.assertFalse(log.exists())

    def test_unplug_without_fallback_and_reload_when_back(self):
        self.select(self.second)
        self.backup()
        with patch.object(destinations, 'volume', side_effect=OSError('offline')):
            offline = self.ctrl.snapshot()
            self.assertFalse(offline['packs'])
            self.assertIsNone(offline['storage'])
            self.assertTrue(offline['diskIssue'])
            self.assertEqual(offline['destination'], str(self.second))
            self.assertFalse(self.first.exists())
        s = self.ctrl.api(dict(op='ping'))
        self.assertTrue(s['storage']['current'])
        self.assertEqual(s['packs'][0]['count'], 2)
        self.assertFalse(s['diskIssue'])

    def test_rejects_nested_and_unsupported_locations(self):
        self.backup()
        for path in ('', 'D:relative', 'relative/path', r'\\server\share\folder',
                     self.first/'..'/'tmp', self.first/'NUL', self.first/'abc.',
                     self.first/files.LIVE/'DCIM', self.first/files.BIN/'tag',
                     self.first/'pack-000011', self.first/'.resume-demo',
                     self.first/files.INDEX):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.browse(path)
        self.assertIn(self.first.name, self.browse(self.base)['children'])

    def test_changing_disk_refreshes_free_space_and_warning(self):
        vol = destinations.volume(self.first)
        self.ctrl.settings.with_name('volume-warning.json').write_text(
            json.dumps(dict(volume=int(vol), message='checked disk')))
        mock = shutil.disk_usage(self.base)._replace(free=212345678912)
        with patch.object(shutil, 'disk_usage', return_value=mock):
            s = self.select(self.second)
        self.assertEqual(s['storage']['free'], mock.free)
        self.assertEqual(s['volumeNotice'], 'checked disk')
        self.assertEqual(json.loads(self.ctrl.settings.read_text(encoding='utf8'))['destinationVolume'], vol)
