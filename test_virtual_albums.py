"""End-to-end virtual album tests, using temporary backup and export directories."""
import base64
import os
from pathlib import Path
import shutil
from unittest.mock import patch

import backup as b
import desktop
import destinations
import test_releases as fixture
import virtual_albums as albums


def bits(*indices):
    raw = bytearray(max(indices, default=-1) // 8 + 1)
    for i in indices:
        raw[i // 8] |= 1 << (i % 8)
    return base64.b64encode(raw).decode()


class AlbumTests(fixture.ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.video = 'DCIM/假期.mp4'
        self.phone.files[self.video] = b'video'
        self.apply()
        self.dest = b.ROOT.parent/'导出目标'
        self.refresh()

    def refresh(self):
        self.album = self.job('album', videos=True)['album']
        self.report = self.c.api(dict(op='report', kind='album', id=self.album))
        self.rows = {row[0]: i for i, row in enumerate(self.report['items'])}
        return self.report['collections']

    def request(self, action, item=None, **kw):
        if item:
            kw.update(collection=item['id'], token=item['token'])
        return self.c.api(dict(op='collection', id=self.album, action=action, **kw))

    def create(self, *names, title='旅行精选'):
        result = self.request('create', title=title, selection=bits(*(self.rows[n] for n in names)))
        return result['collections'][-1]

    def plan(self, item, tree=False, parent=None):
        parent = parent or self.dest
        return self.request('preview', item, tree=tree, path=str(parent), volume=destinations.volume(parent))

    def test_management_persistence_and_no_backup_writes(self):
        def snapshot():
            return {f: (f.stat().st_mtime_ns, f.read_bytes()) for f in b.ROOT.rglob('*') if f.is_file()}
        old = snapshot()
        self.assertFalse(any(k.startswith('_') or k == 'entries' for k in self.report))
        item = self.create(self.video, self.camera)
        self.create(self.camera, title='其他')
        more = self.request('add', item, selection=bits(*self.rows.values()))
        self.assertEqual(more['changed'], 1)
        with self.assertRaises(ValueError):
            self.request('delete', item)
        item = self.request('rename', more['collections'][0], title='新名')['collections'][0]
        self.request('remove', item, selection=bits(self.rows[self.camera]))
        self.c = desktop.Controller(self.c.settings)
        item, second = self.refresh()
        self.assertEqual(item['title'], '新名')
        self.assertEqual(set(item['rows']), {self.rows[self.chat], self.rows[self.video]})
        self.assertEqual(second['rows'], [self.rows[self.camera]])
        self.request('delete', item)
        self.assertEqual(self.refresh(), [second])
        self.assertEqual(old, snapshot())
        self.assertFalse(self.dest.exists())

    def test_invalid_mutations_are_atomic(self):
        for name in ('', '  ', 'a/b', 'a\\b', 'CON', '..', 'x.', 'x' * 81):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.create(title=name)
        for value in (bits(3), bits(13), '!', False):
            with self.assertRaises(ValueError):
                self.request('create', title='x', selection=value)
        item = self.create(title='Summer')
        with self.assertRaises(ValueError):
            self.create(title=' summer ')
        with self.assertRaises(ValueError):
            self.plan(item)
        self.assertEqual(self.refresh(), [item])

    def test_flat_export_collision_and_preserved_metadata(self):
        item = self.create(*self.rows)
        existing = self.dest/item['title']
        existing.mkdir(parents=True)
        (existing/'雪.jpg').write_bytes(b'old')
        plan = self.plan(item)
        self.assertEqual((plan['count'], plan['videos'], plan['renamed']), (3, 1, 1))
        self.assertNotIn('_entries', plan)
        self.job('exportAlbum', plan=plan['id'])
        target = Path(plan['path'])
        self.assertEqual(target.name, '旅行精选 (2)')
        self.assertEqual((existing/'雪.jpg').read_bytes(), b'old')
        self.assertEqual({p.name for p in target.iterdir()}, {'雪.jpg', '雪 (2).jpg', '假期.mp4'})
        self.assertEqual({p.read_bytes() for p in target.iterdir()}, set(self.phone.files.values()))
        self.job('exportAlbum', 'error', plan=plan['id'])
        tree = self.plan(item, True)
        self.job('exportAlbum', plan=tree['id'])
        for name, data in self.phone.files.items():
            file = Path(tree['path']) / name
            self.assertEqual(file.read_bytes(), data)
            self.assertEqual(file.stat().st_mtime_ns, (self.live/name).stat().st_mtime_ns)

    def test_block_export_to_backup_and_vault(self):
        item = self.create(self.video)
        other = shutil.copytree(b.ROOT, self.dest/'其他备份')
        (self.dest/'加密'/'vault-v1').mkdir(parents=True)
        for path in (b.ROOT, self.live, self.bin, b.ROOT/'sub', other/'sub', self.dest/'加密'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.plan(item, parent=path)
        with self.assertRaises(ValueError):
            self.request('preview', item, path=str(self.dest), volume='another')

    def test_snapshot_and_destination_races(self):
        item = self.create(self.camera)
        plan = self.plan(item)
        Path(plan['path']).mkdir(parents=True)
        self.job('exportAlbum', 'error', plan=plan['id'])
        self.assertFalse(any(Path(plan['path']).iterdir()))
        plan = self.plan(item)
        self.request('rename', item, title='Changed')
        self.job('exportAlbum', 'error', plan=plan['id'])
        self.assertFalse(Path(plan['path']).exists())
        with self.assertRaises(ValueError):
            self.plan(item)

    def test_volume_and_root_isolation(self):
        item = self.create(self.video)
        original = b.ROOT
        duplicate = shutil.copytree(original, self.dest)
        for folder in (duplicate, original):
            self.c.api(dict(op='destination', path=str(folder), volume=destinations.volume(folder)))
            if folder == duplicate:
                self.assertEqual(self.refresh(), [])
                with self.assertRaises(ValueError):
                    self.request('delete', item)
            else:
                self.assertEqual(self.refresh(), [item])

    def test_renamed_then_changed_media(self):
        item = self.create(self.camera)
        new = 'DCIM/new.jpg'
        self.select('mirror')
        self.phone.files[new] = self.phone.files.pop(self.camera)
        self.apply()
        item, = self.refresh()
        self.assertEqual(item['rows'], [self.rows[new]])
        self.phone.files[new] = b'other photo'
        self.apply()
        item, = self.refresh()
        self.assertFalse(item['rows'])
        self.assertEqual(item['missing'][0][1], self.camera)
        with self.assertRaises(ValueError):
            self.plan(item)
        self.request('forget', item, member=item['missing'][0][0])
        self.assertFalse(self.refresh()[0]['missing'])

    def test_ambiguous_renames_stay_missing(self):
        self.create(self.camera)
        self.select('mirror')
        self.phone.files['DCIM/new.jpg'] = self.phone.files['DCIM/other.jpg'] = self.phone.files.pop(self.camera)
        self.apply()
        item, = self.refresh()
        self.assertEqual(len(item['missing']), 1)

    def test_offline_and_same_stat_corruption(self):
        item = self.create(*self.rows)
        path = self.live/self.camera
        modified = path.stat().st_mtime_ns
        plan = self.plan(item)
        path.write_bytes(b'tampered')
        os.utime(path, ns=(modified, modified))
        state = self.job('exportAlbum', 'error', plan=plan['id'])
        self.assertIn('SHA-256', state['job']['message'])
        self.assertIn(self.camera, state['job']['message'])
        self.assertFalse(any(self.dest.iterdir()))
        path.unlink()
        item, = self.refresh()
        self.assertEqual(item['missing'][0][1], self.camera)
        with self.assertRaises(ValueError):
            self.plan(item)

    def test_stop_disk_full_and_bad_copy(self):
        item = self.create(*self.rows)
        plan = self.plan(item)
        usage = shutil.disk_usage(b.ROOT)
        with patch.object(shutil, 'disk_usage', return_value=usage._replace(free=0)):
            with self.assertRaises(ValueError):
                self.plan(item)
            self.job('exportAlbum', 'error', plan=plan['id'])
        self.assertFalse(self.dest.exists())
        copy = albums.copy_hash

        def cancel(*args):
            self.c.cancel()
            return copy(*args)

        with patch.object(albums, 'copy_hash', side_effect=cancel):
            self.job('exportAlbum', 'stopped', plan=plan['id'])
        self.assertFalse(any(self.dest.iterdir()))
        with patch.object(albums, 'copy_hash', side_effect=lambda *args: copy(*args) if len(args)==3 else 'bad'):
            self.job('exportAlbum', 'error', plan=plan['id'])
        self.assertFalse(any(self.dest.iterdir()))
        self.job('exportAlbum', plan=plan['id'])
        self.assertTrue(Path(plan['path']).exists())

    def test_no_index_created_by_stale_preview(self):
        with self.assertRaises(ValueError):
            self.plan(dict(id='bad', token='bad'))
        self.assertFalse(self.c.album_db.exists())
        self.assertFalse(self.refresh())
        self.create(self.camera)

    def test_index_read_error_leaves_browsing_available(self):
        self.c.album_db.write_bytes(b'damaged')
        self.refresh()
        self.assertTrue(self.report['collectionError'])
        self.assertEqual(set(self.rows), set(self.phone.files))
        with self.assertRaises(ValueError):
            self.create()
        self.assertEqual(self.c.album_db.read_bytes(), b'damaged')

    def test_large_selection_and_collision_suffixes(self):
        self.assertEqual(albums.selection(bits(1, 65535, 300001), 300002), [1, 65535, 300001])
        rows = [('a/X.jpg',), ('b/x (2).jpg',), ('c/x.jpg',)]
        self.assertEqual(list(albums.output_names(rows, False))[-1], ('x (3).jpg', True))
