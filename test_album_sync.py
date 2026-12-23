import unittest
from unittest.mock import patch
import backup as b
import folder_store as fs
import album_sync as sync
import virtual_albums as va
import destinations
import test_replicas as replica
import test_virtual_albums as f


class ManualTests(replica.ReleaseFixture):
    setUp=replica.ReplicaTests.setUp
    preview=replica.ReplicaTests.preview
    copy=replica.ReplicaTests.copy
    refresh=f.AlbumTests.refresh
    request=f.AlbumTests.request
    create=f.AlbumTests.create

    def prepare(self):
        self.refresh()
        self.item=self.create(self.camera)
        self.preview()
        self.copy()
        self.scope=va.scope(destinations.volume(self.dest),fs.load()['device'],self.dest)
        with va.database(self.c.album_db) as db:
            self.assertIsNone(db.execute('SELECT id FROM album WHERE scope=?',(self.scope,)).fetchone())
        self.assertFalse((self.dest/'.replica-albums').exists())

    def manual(self,action='albumPreview',**extra):
        return self.c.api(dict(op='replica',action=action,keys=[self.key],**extra))

    def commit(self,**kw):
        self.manual('albumCommit',token=self.manual(**kw)['token'])

    def albums(self):
        with va.database(self.c.album_db) as db:
            return list(sync.read(db,self.scope)['albums'].values())

    def test_repeat_and_undo(self):
        self.prepare()
        old=(self.dest/fs.LIVE/self.camera).stat().st_mtime_ns
        self.commit()
        self.commit()
        self.assertEqual(len(self.albums()),1)
        self.request('rename',self.item,title='新名字')
        self.commit()
        self.assertEqual(self.albums()[0]['name'],'新名字')
        self.commit(action='albumUndo')
        self.assertEqual(self.albums()[0]['name'],'旅行精选')
        self.assertEqual((self.dest/fs.LIVE/self.camera).stat().st_mtime_ns,old)

    def test_stale_preview(self):
        self.prepare()
        token=self.manual()['token']
        self.create(self.chat,title='第二个')
        with self.assertRaises(ValueError):
            self.manual('albumCommit',token=token)
        self.assertFalse(self.albums())

    def test_rollback(self):
        self.prepare()
        with patch.object(sync.studio,'save',side_effect=OSError),self.assertRaises(OSError):
            self.commit()
        self.commit()
        self.assertEqual(len(self.albums()),1)

    def test_conflict(self):
        def doc(note):
            return dict(marks={'x':dict(note=note)},rules=[],albums={},draft=[])
        result,notes=sync.merge(doc('one'),doc('two'),doc('initial'),'merge',False)
        self.assertTrue(notes)
        self.assertEqual(result,doc('two'))
        self.assertEqual(sync.merge(doc('one'),doc('two'),{},'source',False)[0],doc('one'))
