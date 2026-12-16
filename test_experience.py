"""No test may send a real notification or request a system shutdown."""
import base64
import io
import time
import unittest
from unittest.mock import patch

import desktop
import gallery
import task_tools
import test_folder_store as fixture


class ExperienceTests(unittest.TestCase):
    job=fixture.FolderTests.job
    apply=fixture.FolderTests.apply
    scan=fixture.FolderTests.scan

    def setUp(self):
        fixture.FolderTests.setUp(self)
        self.shutdown=self.enterContext(patch.object(task_tools,'shutdown'))
        self.notify=self.enterContext(patch.object(task_tools,'notify'))

    def album(self,dates=False):
        s=self.job('album',dates=dates)
        return self.c.api(dict(op='report',kind='album',id=s['album']))

    @unittest.skipUnless(gallery.Image,'requires Pillow')
    def test_capture_cache_thumbnails_and_original_bytes(self):
        im=gallery.Image.new('RGB',(800,400),'green')
        meta=gallery.Image.Exif()
        meta[36867]='2020:06:28 10:30:20'
        stream=io.BytesIO()
        im.save(stream,'JPEG',exif=meta)
        self.phone.files[self.camera]=stream.getvalue()
        self.phone.files['Pictures/movie.mp4']=b'video'
        self.apply()
        self.c.api(dict(op='pause'))
        r=self.album(True)
        self.assertEqual(len(r['items']),2)
        self.assertNotIn('entries',r)
        idx=next(i for i,item in enumerate(r['items']) if item[0]==self.camera)
        self.assertEqual(r['items'][idx][2:],['2020-06-28 10:30:20',True])
        for large,width in [(False,360),(True,800)]:
            pic=self.c.api(dict(op='photo',id=r['id'],index=idx,large=large))
            with gallery.Image.open(io.BytesIO(base64.b64decode(pic['data']))) as thumb:
                self.assertEqual(thumb.width,width)
                self.assertFalse(thumb.getexif())
        self.assertEqual((self.live/self.camera).read_bytes(),stream.getvalue())
        self.assertEqual(self.album()['items'],r['items'])

    def test_stale_album_and_invalid_keys(self):
        self.apply()
        r=self.album()
        for index in [-1,2,True,'../file.jpg']:
            with self.assertRaises(ValueError):
                self.c.api(dict(op='photo',id=r['id'],index=index))
        self.album()
        with self.assertRaises(ValueError):
            self.c.api(dict(op='photo',id=r['id'],index=0))

    def test_missing_changed_and_bad_image(self):
        self.apply()
        r=self.album()
        for idx,row in enumerate(r['items']):
            with self.assertRaises(ValueError):
                self.c.api(dict(op='photo',id=r['id'],index=idx))
            (self.live/row[0]).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'变化'):
                self.c.api(dict(op='photo',id=r['id'],index=idx))

    def test_failure_never_arms_power(self):
        p=self.scan()
        with patch('folder_store.run',side_effect=ValueError('故障测试')):
            self.job('backup','error',preview=p['id'],shutdown=True)
        self.assertFalse(self.c.armed or self.c.power.pending)
        self.assertEqual(self.c.api(dict(op='tasks'))['rows'][0]['status'],'error')
        self.shutdown.assert_not_called()

    def test_pause_never_arms_power(self):
        p=self.scan()
        with patch('folder_store.run',side_effect=desktop.Stopped()):
            self.job('backup','stopped',preview=p['id'],shutdown=True)
        self.assertFalse(self.c.armed or self.c.power.pending)

    def test_cancel_countdown_is_single_use(self):
        p=self.scan()
        s=self.job('backup',preview=p['id'],shutdown=True)
        self.assertEqual(s['countdown'],120)
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='scan'))
        self.c.api(dict(op='cancelPower'))
        self.assertIsNone(self.c.snapshot()['countdown'])
        self.phone.files['DCIM/new.jpg']=b'new'
        self.apply()
        self.assertFalse(self.c.power.pending)
        self.shutdown.assert_not_called()
        self.notify.assert_not_called()

    def test_missing_disk_cancels_shutdown(self):
        self.c.power.begin()
        with patch('desktop.shutil.disk_usage',side_effect=OSError()):
            self.c.snapshot()
        self.assertFalse(self.c.power.pending)
        self.shutdown.assert_not_called()

    def test_countdown_expires_exactly_once(self):
        power=self.c.power
        power.begin()
        now=power.last
        for dt in (0,60,119):
            power.tick(now+dt)
            self.shutdown.assert_not_called()
        power.tick(now+120)
        power.tick(now+130)
        self.shutdown.assert_called_once_with()

    def test_countdown_lost_page(self):
        for connected in (False,True):
            self.c.power.begin()
            if connected:
                self.c.power.tick(self.c.power.last+1)
            self.assertIn('取消',self.c.power.tick(self.c.power.last+125))
            self.assertFalse(self.c.power.pending)
        self.shutdown.assert_not_called()

    def test_countdown_system_failure(self):
        self.shutdown.side_effect=OSError()
        power=self.c.power
        power.begin()
        for dt in (0,60,60):
            result=power.tick(power.last+dt)
        self.assertIn('未成功',result)
        self.assertFalse(power.pending)

    def test_notifications_limit_and_history_persist(self):
        self.assertFalse(self.c.snapshot()['alerts'])
        self.c.api(dict(op='preferences',alerts=True,limit=20))
        self.apply()
        other=desktop.Controller(self.c.settings)
        self.assertTrue(other.state['alerts'])
        self.assertEqual(other.state['limit'],20)
        self.assertEqual(other.api(dict(op='tasks'))['rows'][0]['kind'],'backup')
        for _ in range(100):
            if self.notify.call_count>=2:
                break
            time.sleep(.01)
        self.assertGreaterEqual(self.notify.call_count,2)
        with self.assertRaises(ValueError):
            self.c.api(dict(op='preferences',limit=-1))

    def test_rate_wait_is_interruptible(self):
        self.c.api(dict(op='preferences',limit=5))
        self.c.next_chunk=0
        with patch.object(self.c.stop,'wait',return_value=True) as wait:
            with self.assertRaises(desktop.Stopped):
                self.c.progress('incoming',size=5000000)
            self.assertAlmostEqual(wait.call_args.args[0],.95,places=3)

    def test_log_failure_does_not_fail_backup(self):
        self.c.settings.write_text('{}',encoding='utf8')
        self.c.history.path=self.c.settings/'invalid.json'
        self.apply()
        self.assertTrue(self.c.snapshot()['logError'])
