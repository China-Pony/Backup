"""Lifecycle tests run without a browser, a real disk target or a connected phone."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import backup
import lifecycle
from test_folder_store import Phone


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        from contextlib import ExitStack
        stack=self.enterContext(ExitStack())
        self.base=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.ctrl=Phone(self.base).install(stack)
        self.events=lifecycle.Events(self.base)
        self.life=lifecycle.Desktop(self.ctrl,'test',self.base,self.events)
        self.life.mode='browser'

    def test_no_expiry_during_freeze(self):
        self.life.client('a'*32)
        self.assertFalse(self.life.tick(self.life.start_time+86400,''))
        self.assertFalse(self.ctrl.exiting)

    def test_multiple_windows_and_reload(self):
        life=self.life
        life.client('a'*32)
        life.client('b'*32)
        life.client('a'*32,True)
        self.assertFalse(life.tick(life.start_time+500,''))
        life.client('b'*32,True)
        life.client('a'*32)  # late request from a closed tab
        now=life.closed
        self.assertFalse(life.tick(now+2,''))
        life.client('c'*32)
        self.assertFalse(life.tick(now+50,''))
        life.client('c'*32,True)
        self.assertTrue(life.tick(life.closed+9,''))

    def test_closed_window_cannot_stop_task(self):
        self.life.client('b'*32,True)
        later=self.life.closed+100
        self.ctrl.busy=True
        self.assertFalse(self.life.tick(later,''))
        with self.assertRaises(ValueError):
            self.life.request(dict(op='exitApp'))
        self.ctrl.busy=False
        self.assertFalse(self.life.tick(later,'active'))
        self.assertTrue(self.life.tick(later,''))

    def test_restore_scope_and_fields(self):
        request=self.life.request
        page=dict(view='gallery',photoQ='旅行',photoStart=30,private='ignored',top=-5)
        request(dict(op='windowState',page=page))
        saved=request(dict(op='windowState'))
        self.assertEqual(saved['photoQ'],'旅行')
        self.assertNotIn('private',saved)
        self.assertNotIn('top',saved)
        with patch.object(backup,'ROOT',self.base/'other'):
            self.assertEqual(request(dict(op='windowState')),{})
        with self.assertRaises(ValueError):
            request(dict(op='windowState',page=page,locationId='obsolete'))
        with self.assertRaises(ValueError):
            request(dict(op='windowState',page={'view':'erase'}))

    def test_keep_native_window_and_activate(self):
        life=self.life
        life.host=host=Mock(ready=True)
        host.proc.poll.return_value=None
        life.mode='native'
        life.request(dict(op='activate'))
        now=life.start_time+7200
        self.assertFalse(life.tick(now,''))
        host.send.assert_called_once_with('show')
        host.proc.poll.return_value=0
        self.assertFalse(life.tick(now+1,''))
        self.assertTrue(life.tick(now+3,''))

    def test_native_failover(self):
        life=self.life
        life.controller.state.update(standalone=True)
        with patch.object(lifecycle,'host_path') as path, patch.object(lifecycle,'Host') as host, \
             patch.object(lifecycle.windowing,'open_window',return_value=True) as browser:
            path.return_value.is_file.return_value=True
            host.return_value.proc.poll.return_value=1
            life.open()
            life.tick(life.start_time+1,'')
            self.assertEqual(host.call_count,2)
            life.tick(life.start_time+2,'')
            browser.assert_called_once_with('test',False)
            self.assertEqual(life.mode,'browser')

    def test_resume_requires_confirmation_and_invalidates_preview(self):
        c=self.ctrl
        c.update(recoveryHold=True)
        c.auto_device='fake'
        c.preview=('another-device',)
        with patch.object(c,'trigger_auto') as auto,patch.object(c,'trigger_patrol') as patrol:
            c.ping(force=True)
            self.assertIsNone(c.preview)
            auto.assert_not_called()
            patrol.assert_not_called()
            self.life.request(dict(op='resumeSchedules'))
            c.ping(force=True)
            auto.assert_called_once()
            patrol.assert_called_once()

    def test_failed_browser_cannot_kill_active_backup(self):
        self.ctrl.busy=True
        self.ctrl.state.update(standalone=False)
        with patch.object(lifecycle.windowing,'open_window',side_effect=OSError):
            self.life.open()
        self.assertFalse(self.life.tick(self.life.start_time+3600,''))
        self.assertFalse(self.ctrl.exiting)

    def test_restart_budget(self):
        run=Mock(return_value=Mock(returncode=1))
        with patch.object(lifecycle.time,'sleep'):
            with self.assertRaises(RuntimeError):
                lifecycle.supervise(self.events,run)
        self.assertEqual([c.args[0][-1] for c in run.call_args_list],['--worker','--recover','--recover'])

    def test_log_rollover_and_filter(self):
        self.events.path.write_bytes(b'x'*270000)
        self.life.request(dict(op='windowEvent',event='secret'))
        self.life.request(dict(op='windowEvent',event='resume'))
        data=self.events.path.read_text('utf8')
        self.assertIn('page-resume',data)
        self.assertNotIn('secret',data)
        self.assertTrue(self.events.path.with_suffix('.previous.log').exists())
