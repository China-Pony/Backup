"""Regression tests for the read-only gallery workers and bounded tile decoder."""
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageOps

import backup as b
import desktop
import folder_store as fs
import gallery
import large_image
import media_tasks
from sample_video import make_clip
from test_releases import ReleaseFixture


def picture(i=1):
    out=io.BytesIO()
    Image.new('RGB',(100,90),(23*i,110,30)).save(out,'PNG')
    return out.getvalue()


class Tiles(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.p=self.folder/'测试.png'
        self.p.write_bytes(picture())

    def test_region_read_and_oversize_fallback(self):
        before=self.p.read_bytes()
        with patch.object(large_image,'LIMIT',8000):
            raw,mime=gallery.detail_image(self.p,tiles=True)
            self.assertEqual(mime,'application/json')
            self.assertEqual(json.loads(raw),{'width':100,'height':90})
            with Image.open(io.BytesIO(gallery.render_bytes(self.p,False))) as thumb:
                self.assertEqual(thumb.size,(100,90))
            raw,mime=gallery.detail_image(self.p,region=[30,10,60,35])
            with Image.open(io.BytesIO(raw)) as tile:
                self.assertEqual(tile.size,(60,35))
            self.assertEqual(media_tasks.inspect_media(self.p,'照片',len(before),True),'large')
        self.assertEqual(self.p.read_bytes(),before)

    def test_pixel_orientation(self):
        p=self.folder/'portrait.jpg'
        source=Image.linear_gradient('L').resize((300,200)).convert('RGB')
        for orientation in range(1,9):
            exif=Image.Exif()
            exif[274]=orientation
            source.save(p,'JPEG',quality=97,exif=exif)
            with Image.open(p) as original:
                expected=ImageOps.exif_transpose(original).getpixel((40,55))
            raw,_=large_image.render(p,150,[10,15,70,90])
            with Image.open(io.BytesIO(raw)) as tile:
                self.assertEqual(tile.size,(70,90))
                self.assertLessEqual(abs(tile.getpixel((30,40))[0]-expected[0]),4)

    def test_rejects_unbounded_requests(self):
        for r in ([-1,0,1,2],[0,0,0,1],[0,0,4,True],[0,0,101,40],[1,1],{'path':'x'}):
            with self.assertRaises(ValueError):
                large_image.render(self.p,100,r)
        for w,h in ((40000,40000),(100000,10),(0,50)):
            with self.assertRaises(ValueError):
                large_image.check_size(w,h)
        self.p.write_bytes(b'not an image')
        with self.assertRaises(ValueError):
            large_image.render(self.p,128)


class Background(ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.phone.files={
            'DCIM/1.png':picture(1),'DCIM/2.png':picture(2),'DCIM/dup.png':picture(1),
            'DCIM/zero.jpg':bytes(5200),'DCIM/bad.png':b'not a PNG',
            'DCIM/empty.png':b'', 'DCIM/v.webm':make_clip()}
        self.apply()
        self.refresh()
        self.cachePath=str(b.ROOT.parent/'preview')
        self.enable()
        self.addCleanup(self.shutdown_worker)

    def refresh(self):
        self.aid=self.job('album',videos=True)['album']
        self.ids={v[0]:i for i,v in enumerate(self.c.reports['album']['entries'])}

    def enable(self):
        self.c.api(dict(op='cache',action='save',enabled=True,limit=16,encrypted=True,
                        autoWarm=True,folder=self.cachePath))

    def action(self,action='status',**kwargs):
        return self.c.api(dict(op='mediaTask',action=action,**kwargs))

    def wait(self):
        self.c.media_tasks.thread.join(12)
        status=self.action()
        self.assertNotIn(status['status'],media_tasks.ACTIVE)
        return status

    def shutdown_worker(self):
        self.c.exiting=True
        if self.c.media_tasks.thread:
            self.c.media_tasks.thread.join(5)

    def test_read_only_health_and_filters(self):
        manifest=(b.ROOT/fs.INDEX).read_bytes()
        for deep in (False,True):
            self.action('begin',mode='health',deep=deep)
            r=self.wait()
            self.assertEqual(r['status'],'complete')
            self.assertEqual(r['counts'],dict(empty=1,zeros=1,format=1))
            self.assertEqual(self.action(filter='zeros')['rows'],[('zeros','DCIM/zero.jpg',5200)])
            self.assertFalse(self.action(page=1)['rows'])
        self.assertEqual((b.ROOT/fs.INDEX).read_bytes(),manifest)
        for name,raw in self.phone.files.items():
            self.assertEqual((self.live/name).read_bytes(),raw)

    def test_background_incremental_and_restart(self):
        self.action('begin',mode='warm')
        r=self.wait()
        self.assertEqual(r['created'],3)
        self.assertEqual(r['failed'],2)
        self.c=desktop.Controller(self.c.settings)
        self.refresh()
        self.action('begin',mode='warm',videos=True)
        self.assertEqual(self.wait()['skipped'],1)
        self.action('begin',mode='warm')
        self.assertEqual(self.wait()['created'],0)
        self.phone.files['DCIM/other.png']=picture(3)
        self.apply()
        self.refresh()
        self.action('begin',mode='warm')
        self.assertEqual(self.wait()['created'],1)

    def test_video_poster_checks_identity_and_survives_reopen(self):
        i=self.ids['DCIM/v.webm']
        request=dict(op='videoPoster',id=self.aid,index=i)
        raw=self.c.api(request)['data']
        self.assertTrue(base64.b64decode(raw).startswith(b'\xff\xd8'))
        self.c=desktop.Controller(self.c.settings)
        self.refresh()
        request.update(id=self.aid,index=self.ids['DCIM/v.webm'])
        with patch('paged_library.video_frame',return_value=b'wrong') as decode:
            self.assertEqual(self.c.api(request)['data'],raw)
            decode.assert_not_called()
        for args in (dict(index=-1),dict(id='old'),dict(index=self.ids['DCIM/1.png'])):
            with self.assertRaises(ValueError):
                self.c.api(dict(request,**args))
        (self.live/'DCIM/v.webm').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.c.api(request)

    def test_video_poster_allows_browser_fallback(self):
        with patch('paged_library.video_frame',side_effect=ValueError):
            response=self.c.api(dict(op='videoPoster',id=self.aid,index=self.ids['DCIM/v.webm']))
        self.assertIsNone(response['data'])

    def test_large_video_uses_browser_without_entering_stream_adapter(self):
        request=dict(op='videoPoster',id=self.aid,index=self.ids['DCIM/v.webm'])
        with patch('paged_library.STREAM_LIMIT',1),patch('paged_library.video_frame') as worker:
            self.assertIsNone(self.c.api(request)['data'])
            worker.assert_not_called()
        with patch('paged_library.STREAM_LIMIT',1),patch('cv2.VideoCapture') as capture, \
                patch('cv2.videoio_registry.hasBackend',return_value=False):
            import paged_library
            with self.assertRaises(ValueError):
                paged_library.video_frame(self.live/'DCIM/v.webm',quick=True)
            capture.assert_not_called()

    def test_tiles_revalidate_and_skip_changed_originals(self):
        self.action('begin',mode='warm')
        self.wait()
        i=self.ids['DCIM/1.png']
        v=self.ids['DCIM/v.webm']
        query=dict(op='cache',action='tiles',id=self.aid,indices=[i,v])
        data=self.c.api(query)['items']
        self.assertEqual(set(data),{i,v})
        for image in data.values():
            self.assertTrue(base64.b64decode(image).startswith(b'\xff\xd8'))
        for args in [dict(id='old'),dict(indices=[i]*49),dict(indices=[True]),dict(indices=[-1])]:
            with self.assertRaises(ValueError):
                self.c.api(dict(query,**args))
        (self.live/'DCIM/1.png').write_bytes(b'changed')
        self.assertNotIn(i,self.c.api(query)['items'])
        self.action('begin',mode='health')
        self.assertEqual(self.wait()['counts']['changed'],1)

    def test_stop_and_reject_stale_token(self):
        self.c.media_tasks.foreground()
        r=self.action('begin',mode='warm')
        self.action('pause',token=r['token'])
        with self.assertRaises(ValueError):
            self.action('resume',token='stale')
        with self.assertRaises(ValueError):
            self.action('begin',mode='health')
        with self.assertRaises(ValueError):
            self.c.api(dict(op='cache',action='clear'))
        self.action('resume',token=r['token'])
        self.action('stop',token=r['token'])
        self.assertEqual(self.wait()['status'],'stopped')
        self.assertFalse(self.c.busy)

    def test_location_change_cancels_and_hides_results(self):
        self.c.media_tasks.foreground()
        self.action('begin',mode='health')
        self.c.state['locationId']='changed'
        self.assertEqual(self.wait()['status'],'idle')
        self.assertFalse(self.c.media_tasks.active())

    def test_cache_full_retains_existing_entries(self):
        cache=self.c.cache
        self.assertEqual(cache.fill([('a',360,b'one'),('b',360,bytes(16*1024**2))],cache.config),(1,True))
        self.assertEqual(cache.get('a',binary=True),b'one')
        self.assertIsNone(cache.get('b'))
