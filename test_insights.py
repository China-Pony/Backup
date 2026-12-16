"""Statistics and read-only cleanup suggestions with disposable copies."""
import shutil
import time
import unittest
from unittest.mock import patch

import backup as b
import desktop
import destinations
import folder_store as fs
import health
import insights
import migration
import test_folder_store as fixture


class InsightsTests(unittest.TestCase):
    setUp=fixture.FolderTests.setUp
    job=fixture.FolderTests.job
    scan=fixture.FolderTests.scan
    apply=fixture.FolderTests.apply
    select=fixture.FolderTests.select

    def report(self,kind,**kw):
        s=self.job(kind,**kw)
        return self.c.api(dict(op='report',kind=kind,id=s[kind]))

    def secondary(self):
        path=b.ROOT.parent/'Second'
        shutil.copytree(b.ROOT,path)
        return dict(path=str(path),volume=destinations.volume(path))

    def check(self,other=None):
        with patch.object(migration,'same_disk',return_value=False),patch.object(self.c,'disk_warning',return_value=''):
            return self.report('space',days=0,**(other or {}))

    def test_stats_pending_and_offline(self):
        self.apply()
        self.phone.files['Pictures/extra.mp4']=b'video'
        s=self.report('stats')
        self.assertEqual((s['phone']['count'],s['local']['count'],s['pending'],s['pendingBytes']),(3,2,1,5))
        self.assertEqual(s['phone']['groups']['types'],[['照片',2,12],['视频',1,5]])
        self.assertEqual(s['phone']['largest'][0][0],self.camera)
        for group in s['phone']['groups'].values():
            self.assertEqual(sum(r[2] for r in group),17)
        self.c.api(dict(op='pause'))
        self.assertIsNone(self.report('stats')['phone'])

    def test_source_inference(self):
        self.assertEqual(insights.origin('DCIM/Camera/2025'),'相机')
        self.assertEqual(insights.origin('Android/media/com.tencent.mm/images'),'微信')
        self.assertEqual(insights.origin('Pictures/NotWeChat'),'其他或未知')

    def test_pause_expires_space_report(self):
        self.apply()
        self.check()
        self.c.api(dict(op='pause'))
        self.assertNotIn('space',self.c.reports)
        self.assertIsNone(self.c.state['stats'])

    def test_stats_bin_and_duplicates(self):
        self.apply()
        self.phone.files[self.chat]=b'original'
        self.apply()
        r=self.report('stats')
        self.assertEqual((r['duplicates'],r['extra'],r['trash'],r['trashCount']),(8,1,4,1))
        fs.live(self.camera).unlink()
        r=self.report('stats')
        self.assertEqual((r['abnormal'],r['pending'],r['local']['size']),(1,1,8))

    def test_single_disk_only_and_no_phone_changes(self):
        self.apply()
        before=dict(self.phone.files)
        r=self.check()
        self.assertEqual({x[0] for x in r['rows']},{'单盘已核对'})
        self.assertEqual(before,self.phone.files)
        self.assertEqual(len(self.phone.received),1)
        with self.assertRaises(ValueError):
            self.c.api(dict(op='deletePhone'))

    def test_two_disks_and_corrupt_secondary(self):
        self.apply()
        other=self.secondary()
        r=self.check(other)
        self.assertEqual([x[0] for x in r['rows']],['双盘已核对']*2)
        (b.ROOT.parent/'Second'/fs.LIVE/self.chat).write_bytes(b'CHAT')
        row=next(x for x in self.check(other)['rows'] if x[1]==self.chat)
        self.assertEqual((row[0],row[4]),('单盘已核对',['已核对','副本异常']))

    def test_same_physical_disk_not_accepted(self):
        self.apply()
        other=self.secondary()
        with patch.object(self.c,'disk_warning',return_value=''):
            self.assertIn('物理硬盘',self.job('space','error',**other)['job']['message'])

    def test_risk_or_missing_smart_cannot_recommend(self):
        self.apply()
        for check in ({'risk':True,'smart':True},{'risk':False,'smart':None}):
            with patch.object(health,'measure',return_value=check):
                r=self.report('space',days=0)
                self.assertEqual({x[0] for x in r['rows']},{'磁盘风险'})
                self.assertTrue(r['warnings'])

    def test_unverified_or_damaged_items(self):
        self.apply()
        self.phone.files[self.chat]=b'CHAT'
        fs.live(self.camera).write_bytes(b'corrupt!')
        self.phone.files['Pictures/new.png']=b'123'
        r=self.check()
        self.assertEqual({x[0] for x in r['rows']},{'副本异常','原件已变化','未备份'})

    def test_date_filter_unknown_time_and_sidecar(self):
        rows=[['DCIM/now.jpg',5,str(time.time())],['DCIM/future.png',1,str(time.time()+10000)],
              ['DCIM/old.mp4',100,'1510000000'],['DCIM/raw.xmp',1,'1510000000'],['DCIM/zero.jpg',0,'0']]
        r=insights.space(rows,'test',[(b.ROOT,destinations.volume(b.ROOT),'')],365)
        self.assertEqual((len(r['rows']),r['excluded']),(1,4))
        self.assertEqual(r['rows'][0][1],'DCIM/old.mp4')

    def test_activity_and_reminder_without_automation(self):
        state=self.c.api(dict(op='automatic',enabled=False,remind=7))
        self.assertTrue(state['due'])
        self.assertFalse(state['automatic'])
        self.apply()
        self.assertFalse(self.c.snapshot()['due'])
        self.job('audit',quick=True)
        self.assertNotIn('audit',self.c.snapshot()['activity'])
        self.job('audit')
        s=desktop.Controller(self.c.settings).snapshot()
        self.assertIn('audit',s['activity'])
        self.assertIn('backup',s['activity'])
        with patch.object(time,'time',return_value=time.time()+8*86400):
            self.assertTrue(self.c.snapshot()['due'])

    def test_auto_guards_and_interval(self):
        self.c.api(dict(op='automatic',enabled=True,batteryMin=60,chargingOnly=True,interval=6))
        self.c=desktop.Controller(self.c.settings)
        with patch.object(desktop,'phone_info',return_value={'charging':False,'battery':95}):
            self.c.ping(force=True)
        self.assertIn('充电',self.c.state['autoNote'])
        with patch.object(desktop,'phone_info',return_value={'charging':True,'battery':40}):
            self.c.ping(force=True)
        self.assertIn('电量',self.c.state['autoNote'])
        with patch.object(health,'measure',return_value={'risk':False}):
            self.c.ping(force=True)
            self.c.worker.join(5)
            self.assertEqual(len(self.phone.received),1)
            self.phone.files['DCIM/2.jpg']=b'new'
            self.c.ping(force=True)
            self.assertFalse(self.c.busy)
            self.c.next_auto=0
            self.c.ping(force=True)
            self.c.worker.join(5)
            self.assertEqual(self.phone.received[-1],['DCIM/2.jpg'])
        self.select('mirror')
        self.assertFalse(self.c.state['automatic'])

    def test_page_cannot_force_automatic_job_or_rebind_device(self):
        self.c.api(dict(op='automatic',enabled=True,batteryMin=80))
        with self.assertRaises(ValueError):
            self.c.api(dict(op='start',kind='auto'))
        bound=self.c.auto_device
        with patch.object(self.c,'phone',return_value='another-device'),self.assertRaises(ValueError):
            self.c.api(dict(op='automatic',enabled=True))
        self.assertEqual(self.c.auto_device,bound)
        self.assertFalse(self.phone.received)

    def test_invalid_settings_not_persisted(self):
        for data in (dict(interval=-1),dict(batteryMin=True),dict(remind=2)):
            with self.assertRaises(ValueError):
                self.c.api(dict(op='automatic',enabled=True,**data))
        self.assertFalse(self.c.settings.exists())
