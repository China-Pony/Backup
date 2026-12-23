from unittest.mock import patch
import os
import backup as b
import folder_store as fs
import redundancy
import test_mesh as f


class CoverageTests(f.replica.ReleaseFixture):
    plan=f.MeshTests.plan
    sync=f.MeshTests.sync

    def setUp(self):
        f.MeshTests.setUp(self)
        self.plan()
        self.sync()

    def inspect(self,pct=100,distinct=True):
        with patch.object(redundancy.mg,'same_disk',return_value=not distinct):
            self.job('replica',mode='inspect',percent=pct,copies=3,keys=self.keys)
        return self.c.coverage

    def fix(self,r,status='success'):
        self.job('replica',status,mode='distribute',keys=self.keys,token=r['id'])

    def test_physical(self):
        self.assertEqual(self.inspect()['protected'],2)
        self.assertEqual(self.inspect(distinct=False)['totals'][1],2)

    def test_damaged(self):
        victim=self.other/fs.LIVE/self.camera
        original=victim.stat()
        victim.write_bytes(b'corrupt!')
        os.utime(victim,ns=(original.st_mtime_ns,)*2)
        (self.dest/fs.LIVE/self.chat).unlink()
        r=self.inspect()
        self.assertEqual(r['failed'],2)
        self.assertEqual(len(r['items']),2)
        self.fix(r)
        self.assertEqual(self.inspect()['protected'],2)
        self.assertEqual(next((self.other/fs.BIN).glob('*/'+self.camera)).read_bytes(),b'corrupt!')

    def test_missing_all(self):
        for root in (self.other,self.dest,b.ROOT):
            (root/fs.LIVE/self.camera).unlink()
        r=self.inspect()
        self.assertEqual(r['totals'][0],1)
        self.assertFalse(r['items'])

    def test_cursor(self):
        self.inspect(5)
        self.inspect(5)
        for member in redundancy.mesh.group(self.c,self.keys):
            results=redundancy.previous(self.c,member)['results']
            self.assertTrue(all(x[3]>0 for x in results.values()))

    def test_update_after_scan(self):
        victim=self.other/fs.LIVE/self.camera
        victim.unlink()
        r=self.inspect()
        victim.write_bytes(b'user edited')
        self.fix(r,'error')
        self.assertEqual(victim.read_bytes(),b'user edited')

    def test_interrupted_index_commit(self):
        victim=self.other/fs.LIVE/self.camera
        victim.write_bytes(b'bad')
        r=self.inspect()
        from replicas import put
        def fail(path,data):
            if path.name==fs.INDEX:
                raise OSError('simulated interruption')
            put(path,data)
        with patch.object(redundancy.rp,'put',side_effect=fail):
            self.fix(r,'error')
        self.assertTrue((self.other/fs.JOURNAL).exists())
        with patch.object(b,'ROOT',self.other):
            fs.recover_interrupted()
            self.assertEqual(victim.read_bytes(),b'bad')
            self.assertFalse((self.other/fs.JOURNAL).exists())
        self.fix(self.inspect())
        self.assertEqual(victim.read_bytes(),b'original')

    def test_fill(self):
        self.phone.files['Pictures/more.jpg']=b'new'
        self.apply()
        r=self.inspect()
        self.assertEqual(r['totals'][1],1)
        self.fix(r)
        self.assertEqual(self.inspect()['protected'],3)
