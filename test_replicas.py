import unittest
from unittest.mock import patch
import backup as b
import folder_store as fs
import replicas as rp
from test_releases import ReleaseFixture


class ReplicaTests(ReleaseFixture):
    def setUp(self):
        ReleaseFixture.setUp(self)
        self.apply()
        self.dest=b.ROOT.parent/'second'
        self.key=self.c.api(dict(op='replica',action='register',path=str(self.dest)))['rows'][1]['id']

    def preview(self,**kw):
        self.job('replica',mode='preview',keys=[self.key],**kw)
        return self.c.replica_report

    def copy(self):
        self.job('replica',mode='apply',keys=[self.key],token=self.c.replica_report['id'])

    def test_cached_delta(self):
        self.preview()
        self.copy()
        with patch.object(fs,'file_hash',side_effect=AssertionError('unexpected read')):
            self.assertEqual(self.preview()['reuse'],2)
            self.copy()
        self.phone.files[self.camera]=b'changed'
        self.apply()
        self.assertEqual(self.preview()['reuse'],1)
        self.copy()
        self.assertEqual((self.dest/fs.LIVE/self.camera).read_bytes(),b'changed')
        self.assertEqual(self.preview(deep=True)['reuse'],0)

    def test_collision(self):
        self.preview()
        self.copy()
        (self.dest/fs.LIVE/self.chat).write_bytes(b'other')
        self.assertTrue(self.preview()['warning'])

    def test_stale(self):
        p=self.preview()
        (self.dest/fs.LIVE).mkdir()
        (self.dest/fs.LIVE/self.camera).parent.mkdir(parents=True)
        (self.dest/fs.LIVE/self.camera).write_bytes(b'other')
        self.job('replica','error',mode='apply',keys=[self.key],token=p['id'])
        self.assertEqual((self.dest/fs.LIVE/self.camera).read_bytes(),b'other')

    def test_volume(self):
        path,m=rp.book(self.c)
        m[self.key]['volume']='bad'
        rp.put(path,m)
        self.job('replica','error',mode='preview',keys=[self.key])
