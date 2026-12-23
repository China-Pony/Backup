"""Two desktop policies exercised on a simulated phone and a temporary volume."""
from contextlib import ExitStack, redirect_stdout
import io
import os
import shlex
import tempfile
import unittest
from unittest.mock import patch

import backup as b
import desktop
import folder_store as fs
import resume
from test_desktop import DemoPhone


class Phone(DemoPhone):
    def __init__(self, tmp):
        super().__init__(tmp)
        self.dirs = {'DCIM', 'Pictures', 'Download', 'DCIM/空目录'}
        self.files = {'DCIM/相机/2026/雪.jpg': b'original', 'Pictures/微信/雪.jpg': b'chat'}
        self.reads = 0

    def tool(self, args, data=None, timeout=None):
        cmd = args[-1]
        if cmd==b.compat.PROBE:
            return super().tool(args,data,timeout)
        if 'find . -maxdepth 1 -type f' in cmd:
            return b''.join(f'{len(blob)} 1710000000.0 ./{name}\0'.encode()
                            for name,blob in self.files.items() if '/' not in name)
        raw = super().tool(args, data, timeout)
        if 'printf' in cmd:
            self.reads += 1
            roots = [n[2:] for n in shlex.split(cmd.split('for d in ')[1].split('; do')[0])]
            folders = self.dirs | fs.parents(self.files) | fs.parents(self.dirs)
            raw += b''.join(('D ./'+d+'\0').encode() for d in sorted(folders)
                            if any(d == root or d.startswith(root+'/') for root in roots))
        return raw


class FolderTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(redirect_stdout(io.StringIO()))
        self.phone = Phone(tmp)
        self.c = self.phone.install(self.enterContext(ExitStack()))
        self.live, self.bin = b.ROOT/fs.LIVE, b.ROOT/fs.BIN
        self.camera, self.chat = self.phone.files

    def job(self, kind, status='success', **data):
        self.c.start(dict(kind=kind, **data))
        self.c.worker.join(5)
        s = self.c.snapshot()
        self.assertFalse(s['busy'])
        self.assertEqual(s['job']['status'], status, s['job'])
        return s

    def select(self, mode, roots=None):
        return self.c.api(dict(op='save', mode=mode, check='disk',
                               roots=roots or ['DCIM', 'Pictures']))

    def scan(self):
        return self.job('scan')['preview']

    def apply(self, p=None, status='success'):
        p = p or self.scan()
        return self.job('backup', status, preview=p['id'], confirm=p['id'] if p['confirm'] else None)

    def test_append_then_mirror_deletion_only_and_reappearance(self):
        self.assertEqual(self.c.state['mode'], 'append')
        self.apply()
        self.assertTrue((self.live/'DCIM/空目录').is_dir())
        old = self.phone.files.pop(self.camera)
        self.assertEqual((self.live/self.camera).read_bytes(), old)
        self.assertEqual((self.live/self.chat).read_bytes(), b'chat')
        self.assertFalse(list(b.ROOT.rglob('*.tar')))
        p = self.scan()
        self.assertFalse(p['actions'])
        self.assertEqual((p['absent'],p['remove']), (1,0))
        self.assertIsNone(self.select('mirror')['preview'])
        self.assertEqual(desktop.Controller(self.c.settings).state['mode'], 'mirror')
        p = self.scan()
        self.assertTrue(p['actions'])
        self.assertEqual((p['count'],p['remove']), (0,1))
        self.assertEqual(self.c.api(dict(op='changes',preview=p['id']))['files'], [self.camera])
        with self.assertRaisesRegex(ValueError,'确认'):
            self.c.start(dict(kind='backup',preview=p['id']))
        self.apply(p)
        self.assertFalse((self.live/'DCIM/相机').exists())
        self.assertEqual(next(self.bin.glob('*/'+self.camera)).read_bytes(), old)
        self.assertFalse(self.scan()['actions'])
        self.assertEqual(len(self.phone.received), 1)
        self.phone.files[self.camera] = old
        p = self.scan()
        self.assertEqual(p['new'],1)
        self.apply(p)
        self.assertEqual(self.phone.received[-1],[self.camera])
        self.assertEqual((self.live/self.camera).read_bytes(),old)

    def test_only_changed_and_new_and_preserve_old_version(self):
        self.apply()
        self.phone.files[self.camera] = b'new'
        self.phone.files['Pictures/新目录/视频.mp4'] = b'video'
        p = self.scan()
        self.assertEqual((p['new'],p['changed'],p['skipped']), (1,1,1))
        self.apply(p)
        self.assertNotIn(self.chat,self.phone.received[-1])
        self.assertEqual(next(self.bin.glob('*/'+self.camera)).read_bytes(),b'original')
        self.assertEqual((self.live/self.camera).read_bytes(),b'new')
        self.job('verify')
        self.assertFalse(self.scan()['actions'])

    def test_empty_root_and_excluded_subtrees(self):
        self.apply()
        self.phone.files.clear()
        self.select('mirror',['Pictures'])
        p = self.scan()
        self.assertEqual((p['count'],p['remove']), (0,1))
        self.apply(p)
        self.assertTrue((self.live/'Pictures').is_dir())
        self.assertFalse((self.live/self.chat).exists())
        self.assertTrue((self.live/self.camera).is_file())
        self.assertFalse(self.scan()['actions'])

    def test_unavailable_root_and_changed_preview(self):
        self.apply()
        self.select('mirror')
        self.phone.files.pop(self.chat)
        p = self.scan()
        self.phone.dirs.remove('Pictures')
        self.apply(p, 'error')
        self.assertTrue((self.live/self.chat).exists())
        self.assertIn('不可用', self.job('scan','error')['job']['message'])
        self.assertFalse(self.bin.exists())

    def test_same_metadata_but_different_bytes(self):
        self.apply()
        self.phone.files[self.chat]=b'CHAT'
        self.select('mirror')
        p=self.scan()
        self.assertEqual(p['changed'],1)
        self.apply(p)
        self.assertEqual((self.live/self.chat).read_bytes(),b'CHAT')
        self.assertFalse(self.scan()['actions'])
        path = self.live/self.camera
        stamp = path.stat().st_mtime_ns
        path.write_bytes(b'corrupt!')
        os.utime(path,ns=(stamp,stamp))
        self.assertEqual(self.scan()['changed'],1)

    def test_failure_cannot_remove_missing_files(self):
        self.apply()
        self.select('mirror')
        self.phone.files.pop(self.camera)
        self.phone.files['Pictures/new.jpg']=b'new'
        p = self.scan()
        self.phone.mismatch = True
        self.apply(p, 'error')
        self.assertTrue((self.live/self.camera).exists())
        self.assertFalse((self.live/'Pictures/new.jpg').exists())
        self.assertFalse(self.bin.exists())

    def test_manifest_write_failure_rolls_back_moves(self):
        self.apply()
        self.select('mirror')
        self.phone.files.clear()
        self.phone.dirs.remove('DCIM/空目录')
        self.phone.dirs.add('Pictures/新建/空')
        p = self.scan()
        original = resume.replace
        def fail_index(path,raw):
            if path.name==fs.INDEX:
                raise OSError('disk full')
            original(path,raw)
        with patch.object(resume,'replace',fail_index):
            self.apply(p,'error')
        self.assertEqual((self.live/self.camera).read_bytes(),b'original')
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')
        self.assertTrue((self.live/'DCIM/空目录').is_dir())
        self.assertFalse((self.live/'Pictures/新建').exists())
        self.assertEqual(self.scan()['remove'],2)

    def test_restart_with_incomplete_mirror_transaction(self):
        self.apply()
        self.select('mirror')
        self.phone.files.pop(self.chat)
        p = self.scan()
        plan = self.c.preview[3]
        original = resume.replace
        def interrupt(path, raw):
            if path.name == fs.INDEX:
                raise SystemExit()
            original(path, raw)
        # Skip exception handling to emulate the process dying before the commit.
        with patch.object(resume, 'replace', interrupt), patch.object(fs, 'rollback'), self.assertRaises(SystemExit):
            fs.publish(plan, {}, finish=True)
        self.assertTrue((b.ROOT/fs.JOURNAL).is_file())
        self.assertFalse((self.live/self.chat).exists())
        self.c = desktop.Controller(self.c.settings)
        self.job('refresh')
        self.assertEqual((self.live/self.chat).read_bytes(), b'chat')
        self.assertFalse((b.ROOT/fs.JOURNAL).exists())
        self.assertEqual(self.scan()['remove'], p['remove'])
        self.assertEqual(self.c.state['mode'], 'mirror')

    def test_mirror_detects_addition_during_transfer_before_removing(self):
        self.apply()
        self.select('mirror')
        self.phone.files.pop(self.chat)
        self.phone.files['DCIM/1.jpg'] = b'1'
        p = self.scan()
        self.assertEqual((p['new'], p['remove']), (1, 1))
        def changed(*args, **kw):
            result = self.phone.transfer(*args, **kw)
            self.phone.files['DCIM/2.jpg'] = b'2'
            return result
        with patch.object(b, 'transfer', changed):
            self.assertIn('清单已变化', self.apply(p, 'error')['job']['message'])
        self.assertTrue((self.live/self.chat).exists())
        self.assertFalse(self.bin.exists())
        self.apply()
        self.assertEqual(self.phone.received[-1], ['DCIM/2.jpg'])
        self.assertFalse((self.live/self.chat).exists())
        self.assertEqual(next(self.bin.glob('*/'+self.chat)).read_bytes(), b'chat')
        self.assertFalse(self.scan()['actions'])

    def test_only_empty_folders_change(self):
        self.apply()
        self.select('mirror')
        self.phone.dirs.remove('DCIM/空目录')
        self.phone.dirs.add('Pictures/2026/新建')
        p = self.scan()
        self.assertEqual((p['count'], p['remove'], p['prune'], p['create']), (0, 0, 1, 2))
        self.assertTrue(p['confirm'])
        self.apply(p)
        self.assertFalse((self.live/'DCIM/空目录').exists())
        self.assertTrue((self.live/'Pictures/2026/新建').is_dir())
        self.assertFalse(self.scan()['actions'])

    def test_untracked_local_file_and_name_collision(self):
        self.apply()
        self.select('mirror')
        outsider = self.live/'DCIM/local.jpg'
        outsider.write_bytes(b'pc only')
        self.assertIn('未托管',self.job('scan','error')['job']['message'])
        self.assertEqual(outsider.read_bytes(),b'pc only')
        self.phone.files['DCIM/相机/2026/雪.JPG']=b'conflict'
        self.assertIn('大小写',self.job('scan','error')['job']['message'])
        for name in ('../escape','C:/dir/photo.jpg','a/CON.jpg','a/x.','x//y','a/x:y'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                fs.live(name)

    def test_mode_switch_rejects_old_confirmation(self):
        self.apply()
        self.phone.files.pop(self.chat)
        self.select('mirror')
        p = self.scan()
        self.select('append')
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='backup', preview=p['id'], confirm=p['id']))
        self.assertTrue((self.live/self.chat).is_file())

    def test_missing_local_copy_is_repaired(self):
        self.apply()
        (self.live/self.camera).unlink()
        p = self.scan()
        self.assertEqual(p['count'], 1)
        self.apply(p)
        self.assertEqual(self.phone.received[-1],[self.camera])
        self.assertTrue((self.live/self.camera).is_file())

    def test_missing_both_sides_is_not_reported_as_retained_or_recycled(self):
        self.apply()
        (self.live/self.camera).unlink()
        self.phone.files.pop(self.camera)
        p = self.scan()
        self.assertEqual((p['absent'], p['missing'], p['actions']), (0, 1, False))
        self.select('mirror')
        p = self.scan()
        self.assertTrue(p['confirm'])
        self.assertEqual(p['remove'], 0)
        self.assertEqual(self.c.api(dict(op='changes', preview=p['id']))['missing'], [self.camera])
        self.apply(p)
        self.assertNotIn(self.camera, fs.load()['files'])
        self.assertFalse(self.bin.exists())

    def test_filtered_files_retain_directories_until_in_scope(self):
        name = 'Download/文档/notes.txt'
        self.phone.files[name] = b'keep'
        self.c.api(dict(op='save', mode='append', roots=['Download'], check='disk', allFiles=True))
        self.apply()
        self.phone.files.pop(name)
        self.select('mirror', ['Download'])
        self.assertFalse(self.scan()['actions'])
        self.assertEqual((self.live/name).read_bytes(), b'keep')
        self.c.api(dict(op='save', mode='mirror', roots=['Download'], check='disk', allFiles=True))
        self.apply()
        self.assertFalse((self.live/'Download/文档').exists())
        self.assertEqual(next(self.bin.glob('*/'+name)).read_bytes(), b'keep')
