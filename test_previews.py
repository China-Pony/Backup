import base64
import io
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import backup as b
import desktop
import gallery
from test_releases import ReleaseFixture


class CacheTests(ReleaseFixture):
    def config(self,op='info',**extra):
        return self.c.api(dict(op='cache',action=op,**extra))

    def setUp(self):
        super().setUp()
        data=io.BytesIO()
        Image.new('RGB',(600,450),'white').save(data,'JPEG')
        self.phone.files[self.camera]=data.getvalue()
        self.apply()
        self.load()
        self.folder=b.ROOT.parent/'cache'
        self.assertFalse(self.config()['enabled'])

    def load(self):
        aid=self.job('album')['album']
        r=self.c.api(dict(op='report',kind='album',id=aid))
        self.query=dict(op='photo',id=aid,index=next(i for i,v in enumerate(r['items']) if v[0]==self.camera))

    def enable(self,encrypted=True):
        self.config('save',enabled=True,encrypted=encrypted,limit=16,folder=str(self.folder))

    def test_binary_previews_share_verified_cache_and_validate_album(self):
        self.enable()
        query = dict(self.query, op='photoBlob', small=True)
        raw, mime = self.c.api(query)
        self.assertEqual(mime, 'image/jpeg')
        with patch.object(gallery, 'render_bytes', side_effect=AssertionError):
            self.assertEqual(raw, self.c.api(query)[0])
            self.assertEqual(raw, base64.b64decode(self.c.api(dict(self.query, small=True))['data']))
        with self.assertRaises(ValueError):
            self.c.api(dict(query, id='stale'))
        with self.assertRaises(ValueError):
            self.c.api(dict(query, index=-1))

    def test_jpeg_decode_preserves_orientation_and_resolution(self):
        exif = Image.Exif()
        exif[274] = 6
        path = self.folder.parent/'portrait.jpg'
        Image.new('RGB', (4000, 3000), 'white').save(path, exif=exif)
        before = path.read_bytes()
        for edge in (180, 360, 1920):
            data = gallery.render_bytes(path, edge == 1920, edge == 180)
            with Image.open(io.BytesIO(data)) as frame:
                self.assertEqual(frame.size, (edge * 3 // 4, edge))
        self.assertEqual(path.read_bytes(), before)

    def test_encrypted_cache_and_offline_browse(self):
        self.enable()
        pic=self.c.api(dict(self.query,small=True))
        raw=base64.b64decode(pic['data'])
        with Image.open(io.BytesIO(raw)) as img:
            self.assertEqual(img.width,180)
        self.assertNotIn(raw,next(self.folder.glob('*.sqlite3')).read_bytes())
        self.c=desktop.Controller(self.c.settings)
        self.load()
        with patch.object(gallery,'render_bytes',side_effect=AssertionError):
            self.assertTrue(self.c.api(dict(self.query,small=True))['cached'])
        with patch('destinations.volume',side_effect=Exception('offline')) as vol:
            vol.side_effect=None
            vol.return_value=self.c.cache.config['volume']
            with patch.object(gallery,'photo_path',side_effect=AssertionError):
                self.assertEqual(self.config('browse',page=0)['items'],[pic['data']])
        self.assertTrue(self.c.reports['album']['reused']==0)
        self.load()
        self.assertEqual(self.c.reports['album']['reused'],2)
        old=self.folder
        self.folder=b.ROOT.parent/'new-cache'
        self.enable()
        self.assertEqual(self.config()['used'],0)
        self.folder=old
        self.enable()
        self.assertGreater(self.config()['used'],0)
        self.assertEqual(self.config('clear')['used'],0)
        self.assertEqual(self.config('browse',page=0)['items'],[])

    def test_safety(self):
        with self.assertRaises(ValueError):
            self.config('save',enabled=True,folder=str(self.live),limit=16)
        self.enable(False)
        self.c.api(self.query)
        with self.assertRaises(ValueError):
            self.enable()
        (self.live/self.camera).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.c.api(self.query)

    def test_fallback_and_limit(self):
        self.enable(False)
        cache=self.c.cache
        for n in range(19):
            cache.put(str(n),360,bytes(1024*1024),cache.config)
        self.assertLessEqual(self.config()['used'],16*1024**2)
        self.assertIsNone(cache.get('0'))
        self.assertTrue(cache.get('18'))
        next(self.folder.glob('*.sqlite3')).write_bytes(b'corrupt')
        self.assertTrue(self.c.api(self.query)['data'])
        self.assertTrue(self.config()['warning'])
