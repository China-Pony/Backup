import sqlite3
import time
from unittest.mock import patch
import backup as b
import desktop
import folder_store as fs
import incremental as inc
import test_releases as fixtures


class IncrementalTests(fixtures.ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.select('append')
        self.apply()
        self.path=inc.scope(self.c.settings,self.c.library_view.volume,self.c.connected,self.c.state)
        self.new="DCIM/相机/新 ' .jpg"
        self.phone.files[self.new]=b'new'
        self.enterContext(patch.object(inc,'hints',return_value=[self.new]))
        self.enterContext(patch.object(inc,'inspect',side_effect=self.recent))

    def recent(self,names):
        return b.Inventory([[n,len(self.phone.files[n]),'1710000000.0'] for n in names],fs.parents(names))

    def test_incremental_restart_and_no_scope_leak(self):
        self.c=desktop.Controller(self.c.settings)
        with patch.object(b,'inventory',side_effect=AssertionError):
            p=self.job('scan',strategy='quick')['preview']
            self.assertTrue(p['quick'])
            self.assertEqual((p['new'],p['absent']),(1,0))
            self.apply(p)
        self.assertEqual((self.live/self.new).read_bytes(),b'new')
        self.assertEqual(len(fs.load()['files']),3)
        self.select('append',['Pictures'])
        self.assertFalse(self.job('scan',strategy='quick')['preview']['quick'])

    def test_corrupt_catalog_falls_back(self):
        self.path.write_bytes(b'broken')
        p=self.job('scan',strategy='quick')['preview']
        self.assertTrue(p['scanNote'])
        self.assertFalse(p['quick'])

    def test_age_and_mirror(self):
        with self.assertRaises(ValueError):
            inc.recent(self.path,fs.load(),time.time()+604801)
        self.select('mirror')
        self.job('scan','error',strategy='quick')
        self.assertTrue((self.live/self.chat).exists())

    def test_detect_disk_change(self):
        (self.live/self.camera).unlink()
        p=self.job('scan',strategy='quick')['preview']
        self.assertFalse(p['quick'])
        self.assertEqual(p['localChanges'],1)

    def test_deep(self):
        self.phone.files[self.chat]=b'CHAT'
        self.assertEqual(self.scan()['changed'],0)
        p=self.job('scan',strategy='deep')['preview']
        self.assertTrue(p['deep'])
        self.assertEqual(p['changed'],1)


class MediaTests(fixtures.ReleaseFixture):
    def test_parser_and_incomplete(self):
        name="DCIM/a '中文.jpg"
        with patch.object(b,'tool',side_effect=[str(int(time.time())).encode(),
                ('Row: 0 _data=/storage/emulated/0/'+name+'\nRow: 1 _data=/sdcard/Music/x.jpg').encode()]):
            self.assertEqual(inc.hints(10,['DCIM']),[name])
        with patch.object(b,'binary_result',return_value=('2 3.4 ./'+name+'\0').encode()):
            self.assertEqual(inc.inspect([name]),[[name,2,'3.4']])
        with patch.object(b,'binary_result',return_value=b''):
            with self.assertRaises(ValueError):
                inc.inspect([name])
