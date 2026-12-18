import gzip
from pathlib import Path

import backup as b
import destinations
import studio
from test_releases import ReleaseFixture
import test_virtual_albums as f


class StudioTests(ReleaseFixture):
    refresh=f.AlbumTests.refresh
    request=f.AlbumTests.request
    create=f.AlbumTests.create

    def setUp(self):
        super().setUp()
        self.attach=self.camera+'.xmp'
        self.phone.files[self.attach]=b'sidecar'
        self.apply()
        self.refresh()
        self.out=b.ROOT.parent/'out'

    def action(self,action,**opts):
        return self.request(action,version=self.c.state['collectionVersion'],**opts)

    def test_marks_draft_and_rules(self):
        rows=f.bits(self.rows[self.camera])
        self.action('mark',selection=rows,fields=dict(star=True,tags='旅行',rating=5))
        self.action('draft',selection=rows)
        self.action('rule',fields=dict(title='旅行',rating=5))
        self.refresh()
        obj=self.report['studio']
        self.assertEqual(obj['draft'],[self.rows[self.camera]])
        self.assertTrue(obj['marks'][self.rows[self.camera]]['star'])
        self.assertEqual(obj['rules'][0]['rating'],5)
        self.action('dropRule',index=0)
        with self.assertRaises(ValueError):
            self.action('mark',selection=rows,fields=dict(rating=6))
        with self.assertRaises(ValueError):
            self.request('mark',selection=rows,version='expired',fields={})

    def test_portable_snapshots(self):
        self.create(self.camera)
        src=self.request('share',folder=str(self.out))['file']
        self.assertTrue(self.request('history')['files'])
        self.action('import',file=src)
        self.assertEqual(len(self.refresh()),2)
        self.assertEqual(self.report['collections'][1]['rows'],[self.rows[self.camera]])
        with self.assertRaises(ValueError):
            self.request('share',folder=str(b.ROOT))
        Path(src).write_bytes(gzip.compress(b'{}'))
        with self.assertRaises(ValueError):
            self.action('import',file=src)
        self.assertEqual(len(self.refresh()),2)

    def test_export_attached(self):
        item=self.create(self.camera)
        plan=self.request('preview',item,companions=True,path=str(self.out),volume=destinations.volume(self.out))
        self.assertEqual(plan['attached'],[self.attach])
        self.job('exportAlbum',plan=plan['id'])
        self.assertEqual((Path(plan['path'])/Path(self.attach).name).read_bytes(),b'sidecar')
        self.assertEqual((self.live/self.camera).read_bytes(),b'original')

    def test_pairs(self):
        obj=studio.groups(['a/IMG.jpg','a/IMG.dng','a/IMG.mov','b/IMG.jpg','a/Z_BURST1.jpg','a/Z_BURST2.jpg'])
        self.assertEqual(len(obj['a/IMG.mov']),3)
        self.assertNotIn('b/IMG.jpg',obj)
        self.assertEqual(len(obj['a/Z_BURST1.jpg']),2)
