"""Content reuse and transactional moves on an isolated destination."""
import os
import unittest
from unittest.mock import patch

import backup as b
import desktop
import folder_store as fs
import resume
import test_folder_store as fixture


class ReuseTests(unittest.TestCase):
    setUp = fixture.FolderTests.setUp
    job = fixture.FolderTests.job
    scan = fixture.FolderTests.scan
    apply = fixture.FolderTests.apply
    select = fixture.FolderTests.select
    dest = 'Pictures/旅行/改名.jpg'

    def moved(self, mode='mirror'):
        self.apply()
        self.select(mode)
        self.phone.files[self.dest] = self.phone.files.pop(self.camera)
        return self.scan()

    def test_mirror_real_rename_no_copy_or_recycle(self):
        p = self.moved()
        self.assertEqual((p['usbBytes'],p['renames'],p['remove']), (0,1,0))
        self.assertTrue(p['confirm'])
        diff = self.c.api(dict(op='changes',preview=p['id']))
        self.assertEqual(diff['renames'],[[self.camera,self.dest]])
        before = fs.live(self.camera).stat().st_ino
        self.apply(p)
        self.assertEqual(fs.live(self.dest).stat().st_ino,before)
        self.assertFalse(fs.live(self.camera).exists())
        self.assertFalse(self.bin.exists())
        self.assertEqual(len(self.phone.received),1)
        self.job('verify')
        self.assertFalse(self.scan()['actions'])

    def test_append_rename_independent_copies(self):
        p = self.moved('append')
        self.assertEqual((p['usbCount'],p['copies'],p['renames']), (0,1,0))
        self.apply(p)
        self.assertEqual(len(self.phone.received),1)
        fs.live(self.dest).write_bytes(b'changed')
        self.assertEqual(fs.live(self.camera).read_bytes(),b'original')

    def test_first_backup_repeated_content_transfers_once(self):
        self.phone.files[self.dest]=b'original'
        self.phone.files['Pictures/2.jpg']=b'original'
        self.phone.files['Pictures/3.jpg']=b'distinct'
        p=self.scan()
        self.assertEqual((p['usbCount'],p['copies'],p['usbBytes']),(3,2,20))
        self.apply(p)
        self.assertEqual(len(self.phone.received[0]),3)
        for name,blob in self.phone.files.items():
            self.assertEqual(fs.live(name).read_bytes(),blob)
        self.job('verify')
        self.assertFalse(self.scan()['actions'])

    def test_changed_time_reuse(self):
        self.apply()
        self.phone.files[self.dest]=self.phone.files.pop(self.camera)
        rows=b.inventory(['DCIM','Pictures'])
        next(row for row in rows if row[0]==self.dest)[2]='1750000000.0'
        with patch.object(b,'inventory',return_value=rows):
            self.select('mirror')
            p=self.scan()
            self.assertEqual(p['renames'],1)
            self.apply(p)
            self.assertEqual(int(fs.live(self.dest).stat().st_mtime),1750000000)

    def test_duplicate_report_includes_only_same_content(self):
        self.phone.files[self.dest]=b'original'
        self.phone.files['Pictures/2.jpg']=b'distinct'
        self.phone.files['Pictures/empty']=b''
        self.phone.files['Pictures/empty2']=b''
        self.job('duplicates')
        r=self.c.api(dict(op='report',kind='duplicates',id=self.c.state['duplicates']))
        self.assertEqual((r['extra'],r['bytes'],r['checked']), (1,8,3))
        self.assertEqual(set(r['groups'][0]['paths']),{self.dest,self.camera})
        self.assertFalse(b.ROOT.exists())

    def test_mirror_ambiguous_move_recycles_old(self):
        self.moved()
        self.phone.files['Pictures/other.jpg']=b'original'
        p=self.scan()
        self.assertEqual((p['copies'],p['remove'],p['renames']),(2,1,0))
        self.apply(p)
        self.assertEqual(next(self.bin.glob('*/'+self.camera)).read_bytes(),b'original')
        self.assertFalse(self.scan()['actions'])

    def test_same_size_different_content_never_moved(self):
        self.moved()
        self.phone.files[self.dest]=b'distinct'
        p=self.scan()
        self.assertEqual((p['usbCount'],p['remove'],p['renames']),(1,1,0))
        self.apply(p)
        self.assertEqual(fs.live(self.dest).read_bytes(),b'distinct')

    def test_corrupt_local_before_scan_falls_back_to_usb(self):
        self.apply()
        path=fs.live(self.camera)
        stamp=path.stat().st_mtime_ns
        path.write_bytes(b'distinct')
        os.utime(path,ns=(stamp,stamp))
        self.phone.files[self.dest]=self.phone.files.pop(self.camera)
        p=self.scan()
        self.assertEqual(p['usbCount'],1)
        self.apply(p)
        self.assertEqual(fs.live(self.dest).read_bytes(),b'original')

    def test_changed_phone_after_preview_blocks_move(self):
        p=self.moved()
        self.phone.files[self.dest]=b'distinct'
        self.apply(p,'error')
        self.assertEqual(fs.live(self.camera).read_bytes(),b'original')
        self.assertFalse(fs.live(self.dest).exists())

    def test_index_failure_restores_renamed_file(self):
        p=self.moved()
        orig=resume.replace
        def fail(path,data):
            if path.name==fs.INDEX:
                raise OSError('disk full')
            orig(path,data)
        with patch.object(resume,'replace',fail):
            self.apply(p,'error')
        self.assertFalse(fs.live(self.dest).exists())
        self.assertEqual(fs.live(self.camera).read_bytes(),b'original')
        self.assertFalse((b.ROOT/fs.JOURNAL).exists())
        self.apply()
        self.job('verify')

    def test_multibatch_reuse_and_move(self):
        p=self.moved()
        self.phone.files['DCIM/copy.jpg']=b'chat'
        self.phone.files['DCIM/1.jpg']=b'one'
        self.phone.files['DCIM/2.jpg']=b'two'
        with patch.object(b,'PART_LIMIT',3):
            p=self.scan()
            self.assertEqual((p['packs'],p['copies'],p['renames']),(2,1,1))
            self.apply(p)
        self.assertEqual(self.phone.received[1:],[['DCIM/1.jpg'],['DCIM/2.jpg']])
        self.job('verify')
        self.assertFalse(self.scan()['actions'])

    def test_disconnect_during_copy_reuses_committed_source(self):
        self.phone.files[self.dest]=b'original'
        p=self.scan()
        original=fs.verify_phone_copies
        attempts=[]
        def once(plan, batch):
            attempts.append(1)
            if len(attempts)==1:
                raise desktop.Disconnected('USB lost')
            original(plan,batch)
        with patch.object(self.c.stop,'wait',return_value=False), patch.object(fs,'verify_phone_copies',once):
            self.apply(p)
        self.assertEqual(len(attempts),2)
        self.assertEqual(len(self.phone.received),1)
        self.job('verify')
        self.assertFalse(self.scan()['actions'])

    def test_existing_checkpoint_wins_over_new_sort_order(self):
        self.phone.files[self.dest]=b'original'
        p=self.scan()
        with patch.object(fs,'materialize',side_effect=OSError('interrupted')):
            self.apply(p,'error')
        self.phone.files['DCIM/000.jpg']=b'original'
        p=self.scan()
        self.assertTrue(p['partial']['ready'])
        self.assertEqual(p['copies'],2)
        self.apply(p)
        self.assertEqual(len(self.phone.received),1)
        self.job('verify')
        self.assertFalse(self.scan()['actions'])

    def test_restart_after_rename_before_index(self):
        self.moved()
        plan=self.c.preview[3]
        original=resume.replace
        def stop(path,data):
            if path.name==fs.INDEX:
                raise SystemExit()
            original(path,data)
        with patch.object(resume,'replace',stop),patch.object(fs,'rollback'),self.assertRaises(SystemExit):
            fs.publish(plan,{},finish=True)
        self.assertTrue(fs.live(self.dest).is_file())
        self.c=desktop.Controller(self.c.settings)
        self.job('refresh')
        self.assertTrue(fs.live(self.camera).is_file())
        self.assertFalse(fs.live(self.dest).exists())
        self.job('verify')
