"""Regression coverage for scan decisions, offline playback and display-only filtering."""
import io
import time
from unittest.mock import patch

from PIL import Image
import backup as b
import folder_store as fs
import incremental as inc
import paged_library as pages
from sample_video import make_clip
from test_releases import ReleaseFixture
import unified
import test_virtual_albums as albums


class Strategy(ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.apply()
        self.path=inc.scope(self.c.settings,self.c.library_view.volume,self.c.connected,self.c.state)

    def test_small_auto_uses_walk_without_query(self):
        self.phone.files['DCIM/new.jpg']=b'today'
        with patch.object(inc,'hints',side_effect=AssertionError('unnecessary MediaStore call')):
            p=self.job('scan',strategy='adaptive')['preview']
        self.assertTrue(p['adaptive'])
        self.assertFalse(p['quick'])
        self.assertIn('直接扫描',p['scanNote'])
        self.assertEqual((p['new'],p['remove']),(1,0))

    def test_slow_walk_prefers_quick_but_respects_expiry(self):
        state=fs.load()
        now=time.time()
        inc.record(self.path,state,now,measurement=(9000,4.3))
        recent=b.Inventory([[self.chat,4,'1710000000.0']],fs.parents([self.chat]))
        with patch.object(inc,'hints',return_value=[self.chat]),patch.object(inc,'inspect',return_value=recent), \
             patch.object(b,'inventory',side_effect=AssertionError('unexpected full scan')):
            p=self.job('scan',strategy='adaptive')['preview']
            self.assertTrue(p['quick'])
            self.assertFalse(p['actions'])
        inc.record(self.path,state,now-604801)
        with patch.object(inc,'hints',side_effect=AssertionError('expired')):
            p=self.job('scan',strategy='adaptive')['preview']
        self.assertIn('7 天',p['scanNote'])
        self.assertFalse(p['quick'])

    def test_adaptive_is_opt_in_and_not_for_mirroring(self):
        self.select('mirror')
        self.job('scan','error',strategy='adaptive')
        self.assertFalse(self.scan()['quick'])


class Covers(ReleaseFixture):
    def test_offline_decoder_and_cache(self):
        self.phone.files['DCIM/测试.webm']=make_clip()
        self.apply()
        path=self.live/'DCIM/测试.webm'
        with Image.open(io.BytesIO(pages.video_frame(path))) as im:
            self.assertEqual(im.format,'JPEG')
            self.assertLessEqual(max(im.size),360)
        self.c.api(dict(op='cache',action='save',folder=str(b.ROOT.parent/'cache'),
                        enabled=True,encrypted=False,limit=16))
        self.job('warm',edge=360)
        self.assertEqual(self.c.api(dict(op='cache',action='coverage'))['video'],1)
        self.assertEqual(path.read_bytes(),self.phone.files['DCIM/测试.webm'])

    def test_playlist_is_not_opened_as_a_video(self):
        path=b.ROOT.parent/'playlist.mp4'
        path.write_bytes(b'#EXTM3U\\n#EXTINF:10,Video\\nclip.mp4')
        with patch('cv2.VideoCapture',side_effect=AssertionError('playlist reached decoder')):
            with self.assertRaises(ValueError):
                pages.video_frame(path)


class PlaceholderTests(ReleaseFixture):
    refresh=albums.AlbumTests.refresh
    request=albums.AlbumTests.request
    create=albums.AlbumTests.create

    def test_filters_preserve_originals_and_existing_album(self):
        name='Pictures/.app/blank.jpg'
        self.phone.files[name]=b'abc'
        self.phone.files['Pictures/.app/real.jpg']=b'x'*2048
        self.apply()
        self.refresh()
        self.create(name)
        before=(b.ROOT/fs.INDEX).read_bytes()
        original=self.c.album_db.read_bytes()
        self.job('album',paged=True)
        first=self.c.reports['album']
        self.assertEqual(first['page']['placeholderCount'],1)
        self.assertNotIn(name,{r[0] for r in first['items']})
        self.assertIn('Pictures/.app/real.jpg',{r[0] for r in first['items']})
        self.job('album',paged=True,placeholders=True,term='blank.jpg')
        self.assertEqual(self.c.reports['album']['items'][0][0],name)
        self.c.api(dict(op='replica',action='register',path=str(b.ROOT.parent/'empty')))
        token=self.job('unified')['unified']
        def search(**options):
            return self.c.api(dict(op='unionView',id=token,action='page',term='blank.jpg',**options))
        self.assertEqual(search()['total'],0)
        self.assertEqual(search(placeholders=True)['total'],1)
        with unified.database(self.c) as db:
            db.execute('drop index group_placeholders')
            db.execute('alter table groups_v1 drop column placeholder')
        with patch.object(unified,'index_rows',side_effect=AssertionError('unnecessary reimport')):
            token=self.job('unified')['unified']
        self.assertEqual(search()['total'],0)
        self.assertEqual(search(placeholders=True)['total'],1)
        item,=self.refresh()
        self.assertEqual(item['rows'],[self.rows[name]])
        self.assertEqual(self.report['placeholders'],item['rows'])
        self.assertEqual(self.c.album_db.read_bytes(),original)
        self.assertEqual((self.live/name).read_bytes(),b'abc')
        self.assertEqual((b.ROOT/fs.INDEX).read_bytes(),before)
