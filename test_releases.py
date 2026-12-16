import shutil
import unittest
from unittest.mock import patch

import backup as b
import disaster
import folder_store as fs
import migration
import test_folder_store as fixture


class ReleaseFixture(unittest.TestCase):
    setUp=fixture.FolderTests.setUp
    select=fixture.FolderTests.select
    job=fixture.FolderTests.job
    scan=fixture.FolderTests.scan
    apply=fixture.FolderTests.apply


class RescueTests(ReleaseFixture):
    def rescue(self,mode,**options):
        s=self.job('rescue',mode=mode,root=str(b.ROOT),**options)
        return self.c.api(dict(op='report',kind='rescue',id=s['rescue']))

    def test_lost_index(self):
        self.apply()
        key=self.c.api(dict(op='snapshots',root=str(b.ROOT)))['rows'][0][0]
        want=fs.load()
        fs.safe(fs.INDEX).write_bytes(b'damaged')
        r=self.rescue('index',key=key)
        self.job('applyRescue',report=r['id'])
        self.assertEqual(fs.load(),want)
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='applyRescue',report=r['id']))
        fs.safe(fs.INDEX).unlink()
        r=self.rescue('index')
        self.job('applyRescue',report=r['id'])
        self.assertEqual(fs.load()['files'].keys(),want['files'].keys())
        self.assertFalse(self.scan()['actions'])

    def test_export(self):
        self.apply()
        key=disaster.history(b.ROOT)[0][0]
        self.phone.files[self.camera]=b'changed version'
        self.apply()
        r=self.rescue('export',key=key,prefix='DCIM')
        self.assertEqual(r['count'],1,r)
        self.job('applyRescue',report=r['id'])
        self.assertEqual((self.c.restored/self.camera).read_bytes(),b'original')
        self.assertFalse((self.c.restored/self.chat).exists())
        self.assertEqual((self.live/self.camera).read_bytes(),b'changed version')

    def test_repair_and_stale_preview(self):
        self.apply()
        other=shutil.copytree(b.ROOT,b.ROOT.parent/'replica')
        target=self.live/self.camera
        target.write_bytes(b'bad')
        with patch.object(migration,'same_disk',return_value=False):
            r=self.rescue('repairDisk',other=str(other))
            self.assertEqual(r['count'],1)
            target.write_bytes(b'changed')
            self.job('applyRescue','error',report=r['id'])
            self.assertEqual(target.read_bytes(),b'changed')
            r=self.rescue('repairDisk',other=str(other))
            self.job('applyRescue',report=r['id'])
            self.assertEqual(target.read_bytes(),b'original')
            self.assertTrue(any(p.read_bytes()==b'changed' for p in self.bin.rglob('*.jpg')))

    def test_mirror_guard(self):
        more={'DCIM/%d.jpg'%i:b'x' for i in range(12)}
        self.phone.files.update(more)
        self.apply()
        for n in more:
            del self.phone.files[n]
        self.select('mirror')
        p=self.scan()
        self.assertTrue(p['danger'])
        with self.assertRaises(ValueError):
            self.apply(p)
        self.job('backup',preview=p['id'],confirm=p['id'],safety=p['id'])

class PolicyTests(ReleaseFixture):
    def test_excluded_mirror(self):
        self.apply()
        self.select('mirror')
        del self.phone.files[self.chat]
        self.phone.files[self.camera]=b'far too big'
        rules=dict(patterns=['微信','*.tmp'],max=9)
        self.job('ruleTest',rules=rules)
        self.assertEqual(len(self.c.reports['ruleTest']['rows']),1)
        self.c.api(dict(op='setRules',rules=rules))
        self.assertFalse(self.scan()['actions'])
        self.phone.files['DCIM/new.JPG']=b'test'
        self.apply()
        self.assertEqual((self.live/self.camera).read_bytes(),b'original')
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')
        self.assertEqual((self.live/'DCIM/new.JPG').read_bytes(),b'test')

    def test_profiles(self):
        self.apply()
        self.select('append',['DCIM'])
        key=self.c.api(dict(op='savePhone',name='测试'))['profiles'][0]['key']
        data=self.c.api(dict(op='exportPolicy'))
        self.assertNotIn('destination',data)
        self.select('mirror')
        with patch.object(b,'connect',return_value='other'),self.assertRaises(ValueError):
            self.c.api(dict(op='usePhone',key=key))
        state=self.c.api(dict(op='usePhone',key=key))
        self.assertEqual(state['roots'],['DCIM'])
        self.assertFalse(state['automatic'])
        self.assertFalse(self.c.api(dict(op='forgetPhone',key=key))['profiles'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='importPolicy',options=dict(data,autoDevice='bad')))
        self.select('mirror')
        self.assertEqual(self.c.api(dict(op='importPolicy',options=data))['mode'],'append')

    def test_patrol(self):
        self.apply()
        (self.live/self.chat).write_bytes(b'fail')
        self.c.api(dict(op='patrol',days=7))
        self.c.trigger_patrol()
        self.c.worker.join(5)
        self.assertEqual(self.c.reports['audit']['issues'][0][0],self.chat)
        previous=self.c.worker
        self.c.next_patrol=0
        self.c.trigger_patrol()
        self.assertIs(self.c.worker,previous)

class WindowTests(ReleaseFixture):
    def test_desktop_preferences(self):
        import desktop
        self.assertFalse(self.c.state['tray'])
        self.c.api(dict(op='appearance',theme='dark',standalone=False,welcome=False,tray=True))
        restored=desktop.Controller(self.c.settings)
        self.assertEqual(restored.state['theme'],'dark')
        self.assertTrue(restored.state['tray'])
        self.assertFalse(restored.state['standalone'])
        self.assertFalse(restored.state['welcome'])
        self.assertFalse(restored.state['automatic'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='appearance',theme='unknown'))

    def test_window_fallback_and_tray(self):
        import windowing
        from unittest.mock import Mock
        with patch.object(windowing.webbrowser,'open',return_value=True) as browser:
            self.assertTrue(windowing.open_window('test',False))
            browser.assert_called_once_with('test')
            tray=windowing.Tray()
            tray.proc=Mock()
            tray.proc.poll.return_value=None
            self.c.update(tray=True,standalone=False)
            self.c.busy=True
            tray.events.put('quit')
            self.assertEqual(tray.tick(self.c,'test'),'active')
            self.assertFalse(self.c.exiting)
            self.c.busy=False
            tray.events.put('quit')
            self.assertEqual(tray.tick(self.c,'test'),'quit')
            self.assertTrue(self.c.exiting)
