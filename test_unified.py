import os
from pathlib import Path
from unittest.mock import patch
import backup as b
import folder_store as fs
import unified as u
import test_replicas as f


class UnifiedTests(f.ReleaseFixture):
    preview=f.ReplicaTests.preview
    copy=f.ReplicaTests.copy

    def setUp(self):
        f.ReplicaTests.setUp(self)
        self.preview()
        self.copy()
        self.out=b.ROOT.parent/'export'
        self.out.mkdir()
        self.refresh()

    def refresh(self):
        self.token=self.job('unified')['unified']

    def query(self,action='page',**data):
        return self.c.api(dict(op='unionView',action=action,id=self.token,**data))

    def save(self,rid,status='success',target=None):
        return self.job('unionExport',status,id=self.token,rid=rid,path=str(target or self.out),
                        volume=u.ds.volume(self.out),confirm=True)

    def test_collapse_and_warm(self):
        with patch.object(u,'index_rows',side_effect=AssertionError('unexpected rebuild')):
            self.refresh()
        p=self.query(filter='duplicate',disk=self.key,term='雪')
        self.assertEqual(p['total'],2)
        self.assertEqual(self.query(filter='only')['total'],0)
        self.assertEqual(len(self.query('detail',rid=p['rows'][0]['rid'])['rows']),2)
        self.phone.files['Pictures/alias.jpg']=b'original'
        self.apply()
        self.refresh()
        alias=self.query(term='ALIAS')['rows'][0]
        self.assertEqual((alias['paths'],alias['locations']),(3,2))
        self.assertEqual(self.query(filter='conflict')['total'],0)

    def test_conflicts_and_independent_export(self):
        self.phone.files[self.camera]=b'new version'
        self.apply()
        self.refresh()
        p=self.query(filter='conflict')
        self.assertEqual(p['total'],2)
        self.assertEqual(self.query(filter='only',disk=self.key)['total'],1)
        rid=p['rows'][0]['rid']
        self.assertEqual(len(self.query('detail',rid=rid)['rows']),2)
        self.c.album_db.write_bytes(b'album marker')
        before={p:p.read_bytes() for root in (b.ROOT,self.dest) for p in root.rglob('*') if p.is_file()}
        self.save(rid,target=self.dest,status='error')
        self.save(rid)
        self.assertEqual({p.read_bytes() for p in self.out.rglob('*.jpg')},{b'original',b'new version'})
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.assertEqual(self.c.album_db.read_bytes(),b'album marker')

    def test_offline_cache_and_identity(self):
        self.phone.files[self.camera]=b'new version'
        self.apply()
        self.refresh()
        rid=self.query(term='相机',disk=self.key)['rows'][0]['rid']
        m=self.c.union_view['members'][self.key]
        with u.database(self.c) as db:
            row=u.candidates(db,rid)[0]
        cache=self.c.cache
        cache.config=dict(cache.config,enabled=True,encrypted=False,volume=u.ds.volume(self.out),token='test')
        with cache.connect(cache.config,create=True):
            pass
        cache.put(u.key(m,row,180),180,b'jpeg',cache.config)
        self.c.union_view=None
        (self.dest/u.rp.IDENTITY).write_bytes(b'{}')
        with patch.object(u.ds,'drives',return_value=[]):
            self.refresh()
        p=self.query(disk=self.key)
        self.assertEqual(p['total'],2)
        self.assertFalse(next(d for d in p['drives'] if d['id']==self.key)['online'])
        self.assertTrue(self.query('image',rid=rid,large=True)['cached'])
        self.save(rid,'error')
        self.assertEqual((self.dest/fs.LIVE/self.camera).read_bytes(),b'original')

    def test_relocated_volume_and_cloned_identity(self):
        m=u.rp.book(self.c)[1][self.key]
        drive=dict(path=self.dest.anchor,volume=m['volume'],network=False)
        old=dict(m,path=str(Path('Z:/').joinpath(*self.dest.parts[1:])))
        self.assertEqual(Path(u.locate(old,[drive])['path']),self.dest)
        with self.assertRaises(ValueError):
            u.locate(old,[drive,drive])
        with self.assertRaises(ValueError):
            u.locate(old,[dict(drive,volume='different')])

    def test_fallback_and_swap_during_export(self):
        rid=self.query(term='微信')['rows'][0]['rid']
        (self.live/self.chat).unlink()
        self.save(rid)
        self.assertEqual(next(self.out.rglob('*.jpg')).read_bytes(),b'chat')
        original=fs.file_hash
        def swap(path,out=None):
            result=original(path,out)
            if out:
                (self.dest/u.rp.IDENTITY).write_bytes(b'{}')
            return result
        with patch.object(fs,'file_hash',side_effect=swap):
            self.save(rid,'error')
        self.assertEqual(len(list(self.out.rglob('*.jpg'))),1)

    def test_video_and_forget(self):
        self.phone.files['DCIM/test.mp4']=b'example'
        self.apply()
        self.refresh()
        rid=self.query(term='.mp4')['rows'][0]['rid']
        self.assertEqual(self.c.api(dict(op='video',id=self.token,index=rid))['size'],7)
        with self.c.video_file(self.token,rid) as fp:
            self.assertEqual(fp.read(),b'example')
        self.c.api(dict(op='replica',action='forget',key=self.key))
        with self.assertRaises(ValueError):
            self.query()
        self.refresh()
        self.assertEqual(self.query(disk=self.key)['total'],0)
        self.assertTrue((self.dest/fs.LIVE/self.chat).is_file())

    def test_no_index_inside_originals(self):
        with self.assertRaises(ValueError):
            u.incremental.guard_database(self.live/'test.db',self.live)
        tmp=self.out/'test.db'
        os.link(self.live/self.chat,tmp.with_name('test.db-journal'))
        with self.assertRaises(ValueError):
            u.incremental.guard_database(tmp,self.out)
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')

    def test_stale_session_and_tamper(self):
        token=self.token
        self.refresh()
        with self.assertRaises(ValueError):
            self.c.api(dict(op='unionView',action='page',id=token))
        rid=self.query(term='微信')['rows'][0]['rid']
        for path in (self.live/self.chat,self.dest/fs.LIVE/self.chat):
            stamp=path.stat().st_mtime_ns
            path.write_bytes(b'xxxx')
            os.utime(path,ns=(stamp,stamp))
        self.save(rid,'error')
        self.assertFalse(list(self.out.rglob('*.jpg')))
