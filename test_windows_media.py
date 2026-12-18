"""Regression coverage for native paths, media previews and cancelled HTTP requests."""
import base64
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import backup as b
import destinations
import folder_store as fs
import gallery
import health
import test_releases as fixture
import virtual_albums


class LongPathTests(fixture.ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory(dir=destinations.native(b.ROOT.parent))))
        # Use a normal drive-letter path just as the folder picker does.
        base = b.ROOT.parent / self.scratch.name
        self.target = base / '副本'
        self.exports = base / '导出'
        folder = base / 'primary'
        self.c.api(dict(op='destination', path=str(folder), volume=destinations.volume(folder)))
        self.long = 'DCIM/' + ('相册' * 25 + '/') * 4 + '照片😀' * 9 + '.jpg'
        self.phone.files = {self.long: b'original'}
        self.phone.dirs = {'DCIM'}

    def test_staging_boundary_and_regular_paths(self):
        prefix = b.ROOT/'.resume-00000000'/'files-00000000'/'DCIM'/'😀.jpg'
        self.phone.files = {'DCIM/'+'a'*(n-destinations.units(prefix))+'😀.jpg': str(n).encode()
                            for n in (259, 260, 261)}
        plan = self.scan()
        self.assertEqual(plan['longPaths'], 2)
        self.apply(plan)
        for name, data in self.phone.files.items():
            self.assertEqual(fs.live(name).read_bytes(), data)
        self.assertFalse(self.scan()['actions'])

    def test_deep_backup_verify_export_migration_mirror_restore(self):
        self.apply()
        self.job('verify')
        self.assertEqual(fs.live(self.long).read_bytes(), b'original')
        self.assertFalse(self.scan()['actions'])
        self.job('album', videos=True)
        report = self.c.reports['album']
        item = self.c.api(dict(op='collection', id=report['id'], action='create',
                               title='长路径', selection='AQ=='))['collections'][0]
        plan = self.c.api(dict(op='collection', id=report['id'], action='preview', collection=item['id'],
                              token=item['token'], path=str(self.exports), volume=destinations.volume(self.exports),
                              tree=True))
        self.job('exportAlbum', plan=plan['id'])
        self.assertEqual(fs.safe(self.long,Path(plan['path'])).read_bytes(), b'original')
        self.job('compare',path=str(self.target),volume=destinations.volume(self.target))
        self.job('migrate',report=self.c.reports['transfer']['id'])
        self.assertEqual(fs.safe(fs.LIVE+'/'+self.long, self.target).read_bytes(), b'original')
        self.phone.files.clear()
        self.select('mirror',['DCIM'])
        self.apply()
        self.assertFalse(fs.live(self.long).exists())
        self.job('versions')
        report = self.c.reports['versions']
        row = report['rows'][0]
        self.assertEqual(row['name'], self.long)
        self.job('recoverVersions', report=report['id'], ids=[0])
        self.assertEqual(fs.safe(row['tag']+'/'+self.long,self.c.restored).read_bytes(),b'original')

    def test_bad_component_rejected_before_transmission(self):
        with self.assertRaises(ValueError):
            fs.safe('DCIM/'+'😀'*128)
        with self.assertRaises(ValueError):
            fs.safe(self.long+'/../other')
        self.assertFalse(self.phone.received)

    @unittest.skipUnless(os.name=='nt','Windows device prefix')
    def test_extended_paths_internal_only(self):
        path=destinations.native(b.ROOT)
        self.assertEqual(path,destinations.native(path))
        with self.assertRaises(ValueError):
            destinations.parse(str(path))


class PreviewTests(unittest.TestCase):
    def test_remote_close_only_suppresses_network_errors(self):
        handler = Mock()
        handler.wfile.write.side_effect = ConnectionAbortedError()
        app.Handler.send_bytes(handler, 200, b'hello')
        self.assertTrue(handler.close_connection)
        handler.wfile.write.side_effect = OSError('unexpected')
        with self.assertRaises(OSError):
            app.Handler.send_bytes(handler, 200, b'hello')

    def test_smart_warning_has_reasons(self):
        d=dict(status='Healthy',events=500,errors=None,temp=33,hours=None)
        s=dict(smart_status=dict(passed=True),ata_smart_attributes=dict(table=[dict(id=187,raw=dict(value=23))]))
        info=health.report(d,s,'')
        self.assertTrue(info['risk'])
        self.assertIn('187',' '.join(info['reasons']))
        self.assertIn('500',' '.join(info['reasons']))

    @unittest.skipUnless(gallery.Image,'requires Pillow')
    def test_heic_previews(self):
        if not gallery.heif:
            self.skipTest('HEIC decoder unavailable')
        # A synthetic 32x32 solid green frame.
        raw=base64.b64decode(
            'AAAAHGZ0eXBoZWljAAAAAG1pZjFoZWljbWlhZgAAAX1tZXRhAAAAAAAAACFoZGxyAAAAAAAAAABwaWN0AAAAAAAA'
            'AAAAAAAAAAAAACJpbG9jAAAAAERAAAEAAQAAAAABoQABAAAAAAAAAB0AAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABo'
            'dmMxAAAAAA5waXRtAAAAAAABAAAA/WlwcnAAAADdaXBjbwAAAHZodmNDAQNwAAAAkAAAAAAAHvAA/P34+AAADwNgAAEAGEAB'
            'DAH//wNwAAADAJAAAAMAAAMAHroCQGEAAQAqQgEBA3AAAAMAkAAAAwAAAwAeoCCBBZbq5Ka5uAhoMCAAAAMDIAAAAwAhYgAB'
            'AAZEAcFzwIkAAAATY29scm5jbHgAAQANAAaAAAAAFGlzcGUAAAAAAAAAQAAAAEAAAAAoY2xhcAAAACAAAAABAAAAIAAAAAH////g'
            'AAAAAv///+AAAAACAAAAEHBpeGkAAAAAAwgICAAAABhpcG1hAAAAAAAAAAEAAQWBAgMFhAAAACVtZGF0AAAAGSgBrxOA9SeBP//ixUf/0fav/Nztfnny1PA=')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'测试.heic'
            p.write_bytes(raw)
            self.assertEqual(len(gallery.signature(p)),5)
            self.assertTrue(gallery.render(p,False)['data'])
            with gallery.Image.open(io.BytesIO(gallery.detail_image(p)[0])) as im:
                self.assertEqual(im.size,(32,32))
            self.assertEqual(p.read_bytes(),raw)

    @unittest.skipUnless(gallery.Image,'requires Pillow')
    def test_dng_without_embedded_thumbnail(self):
        try:
            import numpy as np
            import rawpy
        except ImportError:
            self.skipTest('rawpy unavailable')
        with tempfile.TemporaryDirectory() as d, patch.object(rawpy,'imread') as decoder:
            p=Path(d)/'相机.dng'
            p.write_bytes(b'fixture')
            raw=decoder.return_value.__enter__.return_value
            raw.sizes.raw_width=2048
            raw.sizes.raw_height=1024
            raw.postprocess.side_effect=lambda half_size, **kw: np.zeros(
                (512,1024,3) if half_size else (1024,2048,3), dtype=np.uint8)
            thumb=gallery.render(p,False)
            with gallery.Image.open(io.BytesIO(base64.b64decode(thumb['data']))) as im:
                self.assertEqual(im.size,(360,180))
            self.assertTrue(gallery.signature(p))
            with gallery.Image.open(io.BytesIO(gallery.detail_image(p)[0])) as im:
                self.assertEqual(im.size,(2048,1024))
            raw.sizes.raw_width=100000
            with self.assertRaises(ValueError):
                gallery.render(p,True)
            self.assertEqual(p.read_bytes(),b'fixture')
