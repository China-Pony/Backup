"""Guard scan counts, cache boundaries and live validation using a simulated handset."""
import os
import time
import unittest
from unittest.mock import patch

import backup as b
import desktop
import destinations
import folder_store as fs
import library_view
import mobile_index as mobile
import test_releases as fixtures
from test_virtual_albums import bits


class PerformanceTests(fixtures.ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.select('append')
        self.apply()

    def test_browse_does_not_walk_phone_disk_or_trash(self):
        self.c.stats_rows=None
        with patch.object(b,'inventory',side_effect=AssertionError), \
             patch.object(fs,'local_tree',side_effect=AssertionError), \
             patch('versions.bin_entries',side_effect=AssertionError):
            self.job('stats',reuse=True)
            stats=self.c.reports['stats']
            self.assertTrue(stats['indexOnly'])
            self.assertEqual(stats['local']['count'],2)
            self.assertIsNone(stats['phone'])
            self.job('mobile',browse=True)
            self.assertTrue(self.c.reports['album']['mobile']['indexOnly'])
            self.assertEqual(self.c.reports['album']['mobile']['saved'],2)

    def test_one_phone_scan_covers_three_views_but_never_backup(self):
        self.phone.dirs.add('Music')
        self.phone.files['DCIM/new.jpg']=b'new'
        with patch.object(b,'folders',return_value=['DCIM','Pictures','Music']), \
             patch.object(b,'inventory',wraps=b.inventory) as spy:
            self.job('returnScan')
            self.assertEqual(self.c.return_scan['public']['existing'],2)
            self.assertEqual([call.args[0] for call in spy.call_args_list],[['.'],['DCIM','Pictures']])
            with patch.object(fs,'local_tree',side_effect=AssertionError):
                self.job('mobile',browse=True)
                self.assertEqual(self.c.reports['album']['mobile']['matched'],2)
                self.job('stats',reuse=True)
                self.assertEqual(self.c.reports['stats']['phone']['count'],3)
                self.assertTrue(self.c.reports['stats']['fromScan'])
            self.assertEqual(spy.call_count,2)
            self.phone.files['Pictures/after.jpg']=b'later'
            self.assertEqual(self.scan()['new'],2)
            self.assertGreater(spy.call_count,2)
            self.assertIsNone(self.c.return_scan)

    def test_move_search_expands_only_for_candidates(self):
        self.phone.dirs.add('Music')
        self.phone.files['Music/move.jpg']=self.phone.files.pop(self.camera)
        with patch.object(b,'folders',return_value=['DCIM','Pictures','Music']), \
             patch.object(b,'inventory',wraps=b.inventory) as spy:
            self.job('returnScan')
            self.assertIn(['Music'],[call.args[0] for call in spy.call_args_list])
            self.assertEqual(self.c.return_scan['public']['items'][0]['status'],'elsewhere')
            del self.phone.files['Music/move.jpg']
            self.job('returnScan')
            self.assertEqual(self.c.return_scan['public']['items'][0]['status'],'missing')

    def test_partial_restore_scan_and_mismatched_identity_not_shared(self):
        self.phone.dirs.add('Music')
        self.select('append',['DCIM','Music'])
        with patch.object(b,'folders',return_value=['DCIM','Pictures','Music']):
            self.job('returnScan')
        self.assertIsNone(self.c.stats_rows)
        self.job('stats')
        device,volume=self.c.connected,destinations.volume(b.ROOT)
        self.assertIsNotNone(self.c.recent_inventory(device,volume))
        self.assertIsNone(self.c.recent_inventory('other',volume))
        self.assertIsNone(self.c.recent_inventory(device,'other'))
        with patch.object(time,'time',return_value=time.time()+1801):
            self.assertIsNone(self.c.recent_inventory(device,volume))
        self.select('append')
        self.assertIsNone(self.c.recent_inventory(device,volume))

    def test_explicit_refresh_checks_files_and_label_query(self):
        self.phone.files['DCIM/fresh.jpg']=b'new'
        (self.live/self.chat).unlink()
        with patch.object(mobile,'buckets',wraps=mobile.buckets) as labels:
            self.job('stats')
            self.assertEqual(self.c.reports['stats']['abnormal'],1)
            self.assertEqual(self.c.reports['stats']['phone']['count'],3)
            self.job('mobile',browse=True)
            self.assertEqual(labels.call_count,0)
            self.job('mobile',online=True)
            self.assertEqual(labels.call_count,1)
            report=self.c.reports['album']['mobile']
            self.assertFalse(report['indexOnly'])
            self.assertEqual(report['matched'],1)

    @unittest.skipUnless(os.name=='nt','Windows user data protection')
    def test_statistics_restart_expiration_corruption_and_manual_refresh(self):
        self.job('stats')
        path=self.c.settings.with_name('statistics.cache')
        raw=path.read_bytes()
        self.assertNotIn(self.camera.encode(),raw)
        self.phone.files['Pictures/another.jpg']=b'new'
        self.c=desktop.Controller(self.c.settings)
        self.c.phone()
        with patch.object(b,'inventory',side_effect=AssertionError), \
             patch.object(fs,'local_tree',side_effect=AssertionError):
            self.job('stats',reuse=True)
            report=self.c.reports['stats']
            self.assertTrue(report['cached'])
            self.assertEqual(report['phone']['count'],2)
            args=(self.c.settings,self.c.library_view,self.c.connected,self.c.state)
            with patch.object(time,'time',return_value=time.time()+library_view.MAX_AGE+1):
                self.assertIsNone(library_view.load_stats(*args))
            self.assertIsNone(library_view.load_stats(*args[:2],'other',args[3]))
            path.write_bytes(raw[:-4])
            self.job('stats',reuse=True)
            self.assertTrue(self.c.reports['stats']['indexOnly'])
            self.assertIsNone(self.c.reports['stats']['phone'])
        self.job('stats')
        self.assertEqual(self.c.reports['stats']['phone']['count'],3)

    def test_reused_manifest_validates_actual_bytes_and_volume(self):
        self.c.refresh_catalog()
        view=self.c.library_view
        with patch.object(fs,'manifest',side_effect=AssertionError):
            self.c.refresh_catalog()
            self.assertIs(view,self.c.library_view)
        self.assertIsNot(view,library_view.LibraryView.read(b.ROOT,'other',view))
        p=b.ROOT/fs.INDEX
        meta=p.stat()
        raw=p.read_bytes()
        p.write_bytes(raw.replace(b'.jpg',b'.png',1))
        os.utime(p,ns=(meta.st_atime_ns,meta.st_mtime_ns))
        with self.assertRaises(ValueError):
            self.c.refresh_catalog()
        self.assertEqual(self.c.records,[])
        p.write_bytes(raw)
        self.c.refresh_catalog()
        self.assertFalse(self.c.state['problem'])

    def test_card_view_defers_membership_checks_until_opening_gallery(self):
        album=self.job('album',videos=True)['album']
        self.c.api(dict(op='collection',id=album,action='create',title='旅行',selection=bits(0)))
        with patch('virtual_albums.MemberCheck.available',side_effect=AssertionError):
            state=self.job('mobile',browse=True)
        self.assertTrue(state['albumDeferred'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='collection',id=state['album'],action='create',title='x',selection=bits(0)))
        with patch.object(fs,'local_tree',side_effect=AssertionError), \
             patch.object(b,'inventory',side_effect=AssertionError):
            expanded=self.job('album',expand=state['album'])
        self.assertFalse(expanded['albumDeferred'])
        self.assertEqual(expanded['album'],state['album'])
        self.assertEqual(self.c.reports['album']['collections'][0]['rows'],[0])

    def test_warm_gallery_rechecks_members_and_hardlinks(self):
        album=self.job('album',videos=True)['album']
        names=[r[0] for r in self.c.reports['album']['items']]
        self.c.api(dict(op='collection',id=album,action='create',title='旅行',
                        selection=bits(names.index(self.camera))))
        os.link(self.live/self.camera,b.ROOT.parent/'alias.jpg')
        self.job('album',videos=True)
        item=self.c.reports['album']['collections'][0]
        self.assertEqual(item['rows'],[])
        self.assertEqual(item['missing'][0][1],self.camera)

    def test_restore_check_preference_persists_and_manual_scan_works(self):
        self.assertTrue(self.c.state['autoRestoreCheck'])
        self.c.api(dict(op='appearance',autoRestoreCheck=False))
        self.c=desktop.Controller(self.c.settings)
        self.assertFalse(self.c.state['autoRestoreCheck'])
        self.job('returnScan')
        self.assertEqual(self.c.return_scan['public']['existing'],2)

    def test_pausing_connection_ends_live_scan_session(self):
        self.job('returnScan')
        self.assertIsNotNone(self.c.stats_rows)
        self.c.api(dict(op='pause'))
        self.assertIsNone(self.c.return_scan)
        self.assertIsNone(self.c.stats_rows)
        self.c.api(dict(op='resume'))
        self.assertIsNone(self.c.state['returnScan'])

    def test_new_inventory_same_second_refreshes_mobile_card_count(self):
        with patch.object(time,'time',return_value=1767210000), \
             patch.object(time,'strftime',return_value='2026-01-01 04:20:00'):
            self.job('mobile',online=True)
            self.phone.files['DCIM/extra.jpg']=b'new'
            self.job('stats')
            self.job('mobile',browse=True)
        report=self.c.reports['album']['mobile']
        self.assertTrue(report['fromScan'])
        self.assertEqual(report['groups'][0]['count'],3)

    def test_replacement_during_restore_check_is_rejected(self):
        original=b.inventory
        def replace(*args,**kwargs):
            result=original(*args,**kwargs)
            state=fs.load()
            state['seq']+=1
            (b.ROOT/fs.INDEX).write_bytes(fs.envelope(state))
            return result
        with patch.object(b,'inventory',side_effect=replace):
            self.job('returnScan','error')
        self.assertIsNone(self.c.return_scan)
        self.assertIsNone(self.c.stats_rows)

    def test_prune_only_used_when_supported(self):
        self.phone.files['DCIM/.thumbnails/not-an-original.jpg']=b'cache'
        for enabled in (False,True):
            with patch.object(b,'features',return_value=dict(b.features(),prune=enabled)), \
                 patch.object(b,'binary_result',wraps=b.binary_result) as cmd:
                rows=b.inventory(['DCIM'],True)
                self.assertEqual([r[0] for r in rows],[self.camera])
                self.assertEqual('-prune' in cmd.call_args.args[0],enabled)
