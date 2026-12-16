"""Isolated tests for offline versions, guarded cleanup and disk replication."""
import unittest
from unittest.mock import patch

import backup as b
import desktop
import destinations
import folder_store as fs
import test_folder_store as fixture


class LibraryTests(unittest.TestCase):
    setUp = fixture.FolderTests.setUp
    job = fixture.FolderTests.job
    scan = fixture.FolderTests.scan
    apply = fixture.FolderTests.apply
    select = fixture.FolderTests.select

    def compare(self, target=None):
        self.target=target or b.ROOT.parent/'second'
        self.job('compare',path=str(self.target),volume=destinations.volume(self.target))
        return self.c.reports['transfer']

    def copy(self,plan,switch=False,status='success'):
        return self.job('migrate',status,report=plan['id'],switch=switch)

    def history(self):
        self.job('versions')
        return self.c.reports['versions']

    def seed(self):
        self.apply()
        self.phone.files[self.camera]=b'new version'
        self.apply()
        self.select('mirror')
        self.phone.files.pop(self.chat)
        self.apply()

    def test_history_recovery_preserves_subpaths(self):
        self.seed()
        v=self.history()
        self.assertEqual({r['kind'] for r in v['rows']},{'当前版本','更新前版本','镜像移除'})
        self.assertTrue(any(e['removed'] for e in v['events']))
        self.job('recoverVersions',ids=[0,1,2],report=v['id'])
        for r in v['rows']:
            path=self.c.restored/(r['tag'] or fs.LIVE)/r['name']
            self.assertEqual(path.read_bytes(),{'当前版本':b'new version','更新前版本':b'original','镜像移除':b'chat'}[r['kind']])
        self.assertEqual(fs.live(self.camera).read_bytes(),b'new version')
        self.assertEqual(len(self.history()['rows']),3)

    def test_cleanup_only_selected_and_confirmed(self):
        self.seed()
        v=self.history()
        live=next(i for i,r in enumerate(v['rows']) if not r['tag'])
        old=next(i for i,r in enumerate(v['rows']) if r['tag'])
        self.job('purge','error',ids=[live],report=v['id'],confirm=v['id'])
        self.assertTrue(fs.live(self.camera).exists())
        v=self.history()
        self.job('purge','error',ids=[old],report=v['id'])
        v=self.history()
        self.job('purge',ids=[old],report=v['id'],confirm=v['id'])
        self.assertEqual(len(self.history()['rows']),2)
        self.job('verify')

    def test_replaced_bin_entry_blocks_cleanup(self):
        self.seed()
        v=self.history()
        i=next(i for i,r in enumerate(v['rows']) if r['tag'])
        row=v['rows'][i]
        path=fs.recycle(row['tag'],row['name'])
        path.write_bytes(b'altered after preview')
        self.job('purge','error',ids=[i],report=v['id'],confirm=v['id'])
        self.assertTrue(path.exists())

    def test_migrate_switch_and_source_intact(self):
        self.seed()
        source=b.ROOT
        p=self.compare()
        self.assertFalse(self.target.exists())
        self.assertEqual(len(p['items']),3)
        self.copy(p,True)
        self.assertEqual(b.ROOT,self.target)
        self.assertEqual((source/fs.LIVE/self.camera).read_bytes(),b'new version')
        self.assertEqual(len(self.history()['rows']),3)
        self.assertFalse(self.scan()['actions'])
        self.assertFalse(self.c.state['automatic'])
        self.job('verify')

    def test_recurring_backup_and_repair(self):
        self.apply()
        self.copy(self.compare())
        p=self.compare()
        self.assertEqual(p['size'],0)
        self.assertEqual(p['skipped'],2)
        (self.target/fs.LIVE/self.chat).write_bytes(b'bad!')
        (self.target/fs.LIVE/self.camera).unlink()
        self.phone.files['Pictures/New.mp4']=b'video'
        self.apply()
        p=self.compare()
        self.assertEqual(p['replaced'],1)
        self.copy(p)
        self.assertEqual((self.target/fs.LIVE/self.chat).read_bytes(),b'chat')
        self.assertEqual(self.compare()['size'],0)

    def test_destination_only_original_is_retained(self):
        self.apply()
        self.copy(self.compare())
        self.select('mirror')
        self.phone.files.pop(self.chat)
        self.apply()
        p=self.compare()
        self.assertEqual(p['extra'],[self.chat])
        self.copy(p,True)
        self.assertIn(self.chat,fs.load()['files'])
        self.assertTrue(fs.live(self.chat).is_file())
        self.job('verify')

    def test_conflict_and_nested_paths(self):
        self.apply()
        for target in (b.ROOT,b.ROOT.parent,b.ROOT/'other'):
            self.job('compare','error',path=str(target),volume=destinations.volume(target))
        target=b.ROOT.parent/'other'
        conflict=target/fs.LIVE/self.chat
        conflict.parent.mkdir(parents=True)
        conflict.write_bytes(b'local only')
        p=self.compare(target)
        self.assertTrue(p['warning'])
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='migrate',report=p['id']))
        self.assertEqual(conflict.read_bytes(),b'local only')

    def test_legacy_archive_and_native_side_by_side(self):
        b.run(b.inventory(),b.connect(),verify_new=True)
        self.apply()
        p=self.compare()
        self.copy(p,True)
        self.assertTrue(self.c.state['legacy'])
        self.job('verify')

    def test_interrupted_transfer_recompare_skips_completed(self):
        self.apply()
        p=self.compare()
        original=fs.move
        count=[]
        def fail(src,dst):
            if count:
                raise OSError('full')
            count.append(1)
            original(src,dst)
        with patch.object(fs,'move',fail):
            self.copy(p,status='error')
        with self.assertRaises(ValueError):
            desktop.local_catalog(self.target)
        p=self.compare()
        self.assertEqual(p['skipped'],1)
        self.assertTrue(p['resuming'])
        self.copy(p,True)
        self.job('verify')

    def test_source_damage_stops_copy(self):
        self.apply()
        path=fs.live(self.camera)
        path.write_bytes(b'corrupt!')
        p=self.compare()
        self.copy(p,True,'error')
        self.assertNotEqual(b.ROOT,self.target)
        self.assertFalse((self.target/fs.LIVE/self.camera).exists())

    def test_stale_source_does_not_redirect_destination(self):
        self.apply()
        p=self.compare()
        fs.live(self.camera).write_bytes(b'changed after scan')
        self.copy(p,True,'error')
        self.assertNotEqual(b.ROOT,self.target)
        self.assertFalse((self.target/fs.LIVE/self.camera).exists())

    def test_destination_changed_after_preview(self):
        self.apply()
        self.copy(self.compare())
        changed=self.target/fs.LIVE/self.chat
        changed.write_bytes(b'bad')
        p=self.compare()
        changed.write_bytes(b'user changed file')
        self.copy(p,status='error')
        self.assertEqual(changed.read_bytes(),b'user changed file')

    def test_target_unplug_or_different_volume(self):
        self.apply()
        p=self.compare()
        real=destinations.volume
        with patch.object(destinations,'volume',side_effect=lambda path:'new' if path==self.target else real(path)):
            self.copy(p,True,'error')
        self.assertFalse(self.target.exists())

    def test_stale_selections_and_wrong_device(self):
        self.seed()
        v=self.history()
        self.history()
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='purge',report=v['id'],confirm=v['id'],ids=[0]))
        self.copy(self.compare())
        state=fs.load(self.target)
        state['device']='other'
        (self.target/fs.INDEX).write_bytes(fs.envelope(state))
        self.job('compare','error',path=str(self.target),volume=destinations.volume(self.target))

    def test_old_bin_without_event_metadata(self):
        self.seed()
        state=fs.load()
        state.pop('events')
        state.pop('versions')
        (b.ROOT/fs.INDEX).write_bytes(fs.envelope(state))
        report=self.history()
        self.assertFalse(report['events'])
        self.assertEqual(sum(r['kind']=='历史副本' for r in report['rows']),2)
