from pathlib import Path
from unittest.mock import patch
import backup as b
import folder_store as fs
import mesh
import test_replicas as replica


class MeshTests(replica.ReleaseFixture):
    def setUp(self):
        replica.ReplicaTests.setUp(self)
        self.other=self.dest.parent/'third'
        self.keys=[x['id'] for x in self.c.api(dict(op='replica',action='register',path=str(self.other)))['rows'] if not x['source']]

    def plan(self,union=False):
        self.job('replica',mode='mesh',keys=self.keys,union=union)
        return self.c.replica_report

    def sync(self,status='success'):
        self.job('replica',status,mode='distribute',keys=self.keys,token=self.c.replica_report['id'])

    def test_three_and_increment(self):
        self.assertEqual(len(self.plan()['items']),4)
        self.sync()
        with patch.object(fs,'file_hash',side_effect=AssertionError):
            self.assertEqual(self.plan()['reuse'],4)
            self.sync()
        self.phone.files['DCIM/new.jpg']=b'new'
        self.apply()
        self.assertEqual(len(self.plan()['items']),2)
        self.sync()
        for root in (self.dest,self.other):
            self.assertEqual((root/fs.LIVE/'DCIM/new.jpg').read_bytes(),b'new')
            self.assertEqual(len(fs.load(root)['files']),3)

    def test_union(self):
        self.plan()
        self.sync()
        for root,name in zip([self.dest,self.other],['one.jpg','two.jpg']):
            state=fs.load(root)
            member=next(m for m in mesh.rp.book(self.c)[1].values() if Path(m['path'])==root)
            src=root/'tmp'
            src.write_bytes(name.encode())
            mesh.install(member,state,[(name,[len(name),123,fs.file_hash(src)],None,src)],set(),'fixture',mesh.tag())
        self.assertEqual(len(self.plan(True)['items']),4)
        self.sync()
        for root in [self.dest,self.other,b.ROOT]:
            self.assertEqual(len(fs.load(root)['files']),4)
            self.assertEqual((root/fs.LIVE/'one.jpg').read_bytes(),b'one.jpg')

    def test_divergence(self):
        self.plan()
        self.sync()
        self.phone.files[self.camera]=b'changed'
        self.apply()
        self.assertFalse(self.plan(True)['warning'])
        self.sync()
        self.assertEqual((self.dest/fs.LIVE/self.camera).read_bytes(),b'changed')

    def test_independent_edits(self):
        self.plan()
        self.sync()
        s=fs.load(self.dest)
        m=mesh.rp.book(self.c)[1][self.key]
        src=self.dest/'edit'
        src.write_bytes(b'edits')
        mesh.install(m,s,[(self.camera,[5,123,fs.file_hash(src)],mesh.mg.fingerprint(self.dest/fs.LIVE/self.camera),src)],set(),'fixture',mesh.tag())
        self.phone.files[self.camera]=b'changed'
        self.apply()
        self.assertTrue(self.plan(True)['warning'])
        self.sync('error')
        self.assertEqual((self.dest/fs.LIVE/self.camera).read_bytes(),b'edits')

    def test_preview_invalidated(self):
        token=self.plan()['id']
        self.phone.files[self.camera]=b'changed'
        self.apply()
        self.job('replica','error',mode='distribute',keys=self.keys,token=token)
