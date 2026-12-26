import io
from PIL import Image
from unittest.mock import patch
import backup as b
import test_releases as fixtures
import paged_library
import virtual_albums


class Pages(fixtures.ReleaseFixture):
    def setUp(self):
        super().setUp()
        f=io.BytesIO()
        Image.new('RGB',(32,32),'red').save(f,'JPEG')
        self.phone.files.update({f'DCIM/Camera/旅途{i:03}.jpg':f.getvalue() for i in range(81)})
        self.apply()

    def test_pages(self):
        with patch.object(virtual_albums,'initialize',side_effect=AssertionError):
            a=self.job('album',paged=True,term='旅途',filter='照片')['album']
            first=self.c.reports['album']
            self.assertEqual(first['page']['total'],81)
            self.assertEqual(len(first['items']),60)
            self.assertTrue(self.c.api(dict(op='photo',id=a,index=0))['data'])
            with self.assertRaises(ValueError):
                self.c.api(dict(op='collection',id=a,action='create',title='test'))
            self.job('album',paged=True,term='旅途',offset=60)
            second=self.c.reports['album']
            self.assertEqual(len(second['items']),21)
            self.assertTrue(set(r[0] for r in second['items']).isdisjoint(r[0] for r in first['items']))
            with self.assertRaises(ValueError):
                self.c.api(dict(op='photo',id=a,index=0))
            self.job('album',paged=True,term='%')
            self.assertEqual(self.c.reports['album']['page']['total'],0)
        self.job('album',videos=True)
        self.assertTrue(self.c.reports['album']['canCollect'])

    def test_warm(self):
        self.c.api(dict(op='cache',action='save',folder=str(b.ROOT.parent/'previews'),
                        enabled=True,encrypted=True,limit=16,autoWarm=True))
        self.job('warm',edge=180)
        r=self.c.api(dict(op='cache',action='coverage'))
        self.assertEqual(r[180],81)
        self.assertEqual(r[1920],0)
        self.assertTrue(self.c.api(dict(op='cache',action='optimize'))['autoWarm'])
        self.phone.files['DCIM/another.jpg']=self.phone.files[self.camera]
        self.apply()
        self.assertEqual(self.c.pending_warm[1],['DCIM/another.jpg'])
        self.assertEqual((self.live/self.camera).read_bytes(),b'original')
