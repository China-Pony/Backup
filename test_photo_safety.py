from unittest.mock import patch
import os
import backup as b
import folder_store as fs
import photo_safety
import replicas
import test_redundancy as fixtures


class Guard(fixtures.f.replica.ReleaseFixture):
    def setUp(self):
        fixtures.CoverageTests.setUp(self)
        album=self.job('album',videos=True)['album']
        self.i=next(i for i,row in enumerate(self.c.reports['album']['entries']) if row[0]==self.camera)
        self.key=dict(id=album,index=self.i)

    plan=fixtures.CoverageTests.plan
    sync=fixtures.CoverageTests.sync

    def test_target_priority_and_distinct(self):
        self.c.api(dict(op='photoSafety',goal=4,**self.key))
        with patch('migration.same_disk',return_value=False):
            self.job('replica',mode='inspect',keys=self.keys,copies=2,percent=5)
            self.assertEqual(self.c.coverage['stale'],1)
            self.assertEqual(self.c.api(dict(op='photoSafety',**self.key))['count'],3)
            self.job('replica',mode='inspect',keys=self.keys,copies=2,percent=100)
            self.assertEqual(self.c.coverage['protected'],1)
        self.assertEqual(self.c.api(dict(op='photoSafety',**self.key))['count'],1)
        self.assertEqual(self.c.api(dict(op='photoSafety',**self.key))['goal'],4)

    def test_real_drill(self):
        before=(b.ROOT/fs.INDEX).read_bytes()
        self.job('drill',count=5)
        self.job('drill',**self.key)
        path=self.live/self.camera
        t=path.stat().st_mtime_ns
        path.write_bytes(b'corrupt!')
        os.utime(path,ns=(t,t))
        self.job('drill','error',**self.key)
        self.assertEqual(before,(b.ROOT/fs.INDEX).read_bytes())
        self.assertEqual(path.read_bytes(),b'corrupt!')

    def test_auto_hold_and_manual_gate(self):
        self.phone.files['DCIM/photo.jpg.locked']=b'suspect'
        self.c.auto_device=self.c.connected
        with patch.object(self.c,'measure_health',return_value={'risk':False}):
            self.job('auto','error')
        p=self.scan()
        self.assertTrue(p['risk'])
        for params in ({},{'ackRisk':p['id'],'relay':{'keys':self.keys}}):
            with self.assertRaises(ValueError):
                self.c.start(dict(kind='backup',preview=p['id'],**params))
        self.assertFalse((self.live/'DCIM/photo.jpg.locked').exists())

    def test_replica_guard(self):
        self.assertTrue(replicas.risk([['复制','photo.jpg.locked',8]]))
        self.assertTrue(replicas.risk([['更新并保留旧版','x',1]]*50))
        self.assertFalse(replicas.risk([['复制','a.jpg',3]]))
