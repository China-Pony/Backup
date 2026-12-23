"""Phone album integration with an isolated device, library and cache."""
from contextlib import ExitStack,redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import backup as b
import destinations
import folder_store as fs
import mobile_index as mobile
from test_folder_store import Phone


class MobileTests(unittest.TestCase):
    def setUp(self):
        stack=self.enterContext(ExitStack())
        stack.enter_context(redirect_stdout(io.StringIO()))
        self.phone=Phone(stack.enter_context(tempfile.TemporaryDirectory()))
        self.c=self.phone.install(stack)
        self.a='Pictures/Gallery/owner/旅行'
        self.b='Pictures/Gallery/owner/其他'
        self.empty='Pictures/Gallery/owner/空相册'
        self.pic=self.a+'/照片 1.jpg'
        self.movie=self.b+'/片段.mp4'
        self.phone.files={self.pic:b'photo',self.movie:b'video','DCIM/Camera/x.jpg':b'camera',
                          self.a+'/照片 1.xmp':b'xmp','Pictures/hiddenAlbum/hidden.jpg':b'hidden'}
        self.phone.dirs.update([self.a,self.b,self.empty])
        self.c.state.update(roots=['DCIM','Pictures'])
        self.fav=stack.enter_context(patch.object(mobile,'favorites',return_value={self.pic.casefold()}))
        self.live=b.ROOT/fs.LIVE

    def job(self,kind,success=True,**params):
        self.c.start(dict(kind=kind,**params))
        self.c.worker.join(8)
        self.assertFalse(self.c.busy)
        j=self.c.state['job']
        self.assertEqual(j['status'],'success' if success else 'error',j['message'])
        return self.c.state.get('preview')

    def catalog(self,online=True):
        self.job('mobile',online=online)
        self.r=self.c.reports['album']
        self.groups={g['path'] or g['label']:g for g in self.r['mobile']['groups']}
        return self.groups

    def scan(self,*paths,mode='append',success=True):
        return self.job('scan',success,mobile=dict(paths=list(paths),id=self.r['id'],mode=mode))

    def apply(self,p):
        self.job('backup',preview=p['id'],confirm=p['id'],safety=p['id'])

    def test_unbacked_favorites_and_empty(self):
        g=self.catalog()
        self.assertEqual(g['全部媒体']['count'],3)
        self.assertEqual(g[self.empty]['count'],0)
        self.assertTrue(g[self.empty]['new'])
        self.assertEqual(g['手机收藏']['pending'],1)
        self.assertEqual(g[self.b]['videos'],1)
        self.assertNotIn('Pictures/hiddenAlbum',g)
        self.assertFalse(self.live.exists())
        self.apply(self.scan(self.empty))
        self.assertTrue((self.live/self.empty).is_dir())

    def test_selective_backup_sidecar_incremental_and_offline(self):
        self.catalog()
        p=self.scan(self.a)
        self.assertEqual(p['count'],2)
        self.apply(p)
        self.assertFalse((self.live/self.movie).exists())
        self.assertEqual(self.c.state['roots'],['DCIM','Pictures'])
        self.assertTrue((self.live/self.pic).is_file())
        self.assertEqual(self.catalog(False)['手机收藏']['rows'],[0])
        self.assertFalse(self.scan(self.a)['actions'])
        p=self.scan(self.a,self.b)
        self.assertEqual((p['skipped'],p['new']),(2,1))
        self.apply(p)
        self.assertEqual(self.catalog(False)[self.b]['pending'],0)
        self.c.api(dict(op='pause'))
        self.assertEqual(len(self.catalog(False)['全部媒体']['rows']),2)

    def test_scoped_mirror_recycles_only_selected_files(self):
        self.catalog()
        self.apply(self.scan(self.a,self.b))
        del self.phone.files[self.pic],self.phone.files[self.movie]
        self.catalog()
        keep=self.scan(self.a)
        self.assertEqual((keep['absent'],keep['remove']),(1,0))
        p=self.scan(self.a,mode='mirror')
        self.assertTrue(p['confirm'])
        self.assertEqual(p['remove'],1)
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='backup',preview=p['id']))
        self.apply(p)
        self.assertFalse((self.live/self.pic).exists())
        self.assertEqual((self.live/self.movie).read_bytes(),b'video')
        self.assertTrue(any(f.read_bytes()==b'photo' for f in (b.ROOT/fs.BIN).rglob('*.jpg')))
        self.assertEqual(self.c.state['mode'],'append')

    def test_refuse_tampering_and_stale_selections(self):
        self.catalog()
        for path in ['Pictures','../bad','Pictures/hiddenAlbum','Movies','手机收藏','DCIM/Camera/y']:
            self.scan(path,success=False)
            self.assertIsNone(self.c.preview)
        self.job('scan',False,mobile=None)
        self.job('scan',False,mobile=dict(id='expired',paths=[self.a]))
        self.scan(self.a,mode='invalid',success=False)
        self.c.state.update(roots=['DCIM'])
        self.scan(self.a,success=False)
        self.assertFalse(self.live.exists())

    def test_missing_album_blocks_mirror(self):
        self.catalog()
        self.apply(self.scan(self.a))
        self.catalog()
        self.phone.dirs.remove(self.a)
        self.phone.files={self.movie:b'video'}
        self.scan(self.a,self.b,mode='mirror',success=False)
        self.assertEqual((self.live/self.pic).read_bytes(),b'photo')

    def test_changed_device_fails_closed(self):
        self.catalog()
        self.apply(self.scan(self.a))
        self.catalog()
        with patch.object(b,'connect',return_value='other'):
            self.scan(self.a,success=False)
            self.job('mobile',False,online=True)
        self.assertEqual((self.live/self.pic).read_bytes(),b'photo')

    def test_favorites_unavailable_is_not_empty(self):
        self.catalog()
        self.fav.side_effect=ValueError('not available')
        self.assertEqual(self.catalog()['手机收藏']['count'],1)
        self.assertFalse(self.r['mobile']['favoritesOK'])
        self.fav.side_effect=None
        self.fav.return_value=set()
        self.assertEqual(self.catalog()['手机收藏']['count'],0)
        self.assertTrue(self.r['mobile']['favoritesOK'])

    def test_corrupt_or_wrong_cache(self):
        self.catalog()
        path=mobile.cache(self.c.settings,destinations.volume(b.ROOT))
        self.assertIsNone(mobile.read(path,'other',self.c.state))
        path.write_bytes(b'invalid')
        self.assertEqual(self.catalog(False)['全部媒体']['count'],0)
        self.assertFalse(self.r['mobile']['date'])

    def test_normal_scan_updates_snapshot(self):
        self.catalog()
        self.phone.files[self.a+'/new.png']=b'new'
        p=self.job('scan')
        self.assertIsNone(p['mobile'])
        self.assertEqual(self.catalog(False)[self.a]['count'],2)

    def test_external_edit_is_not_synced(self):
        self.catalog()
        self.apply(self.scan(self.a))
        (self.live/self.pic).write_bytes(b'changed')
        self.assertEqual(self.catalog(False)[self.a]['pending'],1)
        self.assertFalse(self.groups['手机收藏']['rows'])

    def test_rename_suggestion_never_approves_removal(self):
        self.catalog()
        self.apply(self.scan(self.a))
        self.phone.dirs.remove(self.a)
        self.phone.files={name.replace(self.a,self.a+'二'):blob for name,blob in self.phone.files.items()}
        g=self.catalog()
        renamed=g[self.a+'二']
        self.assertEqual(renamed['possibleSource'],self.a)
        self.assertTrue(g[self.a]['offlineOnly'])
        index=self.r['mobile']['groups'].index(renamed)
        diff=self.c.api(dict(op='mobileChanges',id=self.r['id'],index=index))
        self.assertEqual(len(diff['items']),1)
        p=self.scan(self.a+'二',mode='mirror')
        self.assertFalse(p['remove'])
        self.apply(p)
        self.assertTrue((self.live/self.pic).exists())

    def test_scope_update_invalidates_view(self):
        self.catalog()
        self.c.api(dict(op='save',roots=['DCIM'],check='disk',mode='append'))
        self.assertIsNone(self.c.state['album'])
        self.scan(self.a,success=False)

    def test_new_subfolder_cannot_expand_scope(self):
        self.phone.files[self.a+'/子集/1.jpg']=b'sub'
        self.catalog()
        self.assertEqual(self.groups[self.a]['count'],2)
        p=self.scan(self.a,self.a+'/子集')
        self.assertEqual(p['roots'],[self.a])
        self.assertEqual(p['count'],3)


class SystemFavoritesTests(unittest.TestCase):
    def test_permission_error_or_partial_result(self):
        for value in (b'Permission denied',b'Row: 1 _data=/sdcard/a.jpg',b''):
            with patch.object(b,'tool',return_value=value), self.assertRaises(ValueError):
                mobile.favorites()

    def test_empty_and_non_ascii(self):
        with patch.object(b,'tool',return_value=b'No result found.'):
            self.assertEqual(mobile.favorites(),set())
        text='Row: 0 _data=/storage/emulated/0/DCIM/旅 行.jpg\nRow: 1 _data=/sdcard/Movies/a.mp4'
        with patch.object(b,'tool',return_value=text.encode()):
            self.assertEqual(mobile.favorites(),{'dcim/旅 行.jpg','movies/a.mp4'})
