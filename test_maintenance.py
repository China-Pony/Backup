"""Isolated integrity, coverage, automation and disk telemetry tests."""
from contextlib import ExitStack, redirect_stdout
import io
import os
import tempfile
import unittest
from unittest.mock import patch

import backup as b
import desktop
import folder_store as fs
import health
import maintenance
from test_folder_store import Phone


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(redirect_stdout(io.StringIO()))
        self.phone = Phone(tmp)
        self.c = self.phone.install(self.enterContext(ExitStack()))
        self.camera, self.chat = self.phone.files

    def job(self, kind, status='success', **params):
        self.c.start(dict(kind=kind, **params))
        self.c.worker.join(5)
        j = self.c.snapshot()['job']
        self.assertEqual(j['status'], status, j)

    def backup(self):
        self.job('scan')
        self.job('backup', preview=self.c.state['preview']['id'])

    def audit(self, quick=False):
        self.job('audit',quick=quick)
        return self.c.api(dict(op='report',kind='audit',id=self.c.state['audit']))

    def test_deep_check_same_metadata_and_missing(self):
        self.backup()
        path = fs.live(self.camera)
        stamp = path.stat().st_mtime_ns
        path.write_bytes(b'corrupt!')
        os.utime(path,ns=(stamp,stamp))
        fs.live(self.chat).unlink()
        self.assertEqual(self.audit(True)['skipped'],1)
        r = self.audit()
        self.assertEqual(len(r['issues']),2)
        self.job('repair',report=r['id'])
        self.assertFalse(self.c.reports['audit']['issues'])
        self.assertEqual(path.read_bytes(), b'original')
        self.assertEqual(fs.live(self.chat).read_bytes(), b'chat')
        self.assertEqual(next((b.ROOT/fs.BIN).glob('*/'+self.camera)).read_bytes(), b'corrupt!')

    def test_changed_phone_is_never_substituted(self):
        self.backup()
        fs.live(self.chat).write_bytes(b'xx')
        self.phone.files[self.chat]=b'EDIT'
        fs.live(self.camera).unlink()
        self.phone.files.pop(self.camera)
        self.job('repair', report=self.audit()['id'])
        self.assertEqual(len(self.c.reports['audit']['issues']),2)
        self.assertEqual(fs.live(self.chat).read_bytes(),b'xx')
        self.assertEqual(len(self.phone.received),1)

    def test_repair_checks_digest_again_even_after_hash_match(self):
        self.backup()
        fs.live(self.chat).unlink()
        r = self.audit()
        def change(*a):
            self.phone.files[self.chat]=b'EDIT'
            return self.phone.transfer(*a)
        with patch.object(b,'transfer',change):
            self.job('repair','error',report=r['id'])
        self.assertFalse(fs.live(self.chat).exists())

    def test_stale_report_and_wrong_phone(self):
        self.backup()
        fs.live(self.camera).unlink()
        old=self.audit()
        current=self.audit()
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='repair',report=old['id']))
        with patch.object(b,'connect',return_value='another'):
            self.job('repair','error',report=current['id'])
        self.assertFalse(fs.live(self.camera).exists())

    def test_change_details_and_search_scope(self):
        self.backup()
        self.phone.files.pop(self.camera)
        self.phone.files[self.chat]=b'newest'
        self.phone.files['Pictures/照片/1.jpg']=b'new'
        self.job('scan')
        p=self.c.state['preview']
        items=self.c.api(dict(op='details',preview=p['id']))['items']
        self.assertIn(['更新',self.chat,6,4],items)
        self.assertIn(['原地保留',self.camera,8,None],items)
        self.assertIn(['新增','Pictures/照片/1.jpg',3,None],items)
        self.c.api(dict(op='save',roots=['DCIM'],check='disk'))
        with self.assertRaises(ValueError):
            self.c.api(dict(op='details',preview=p['id']))

    def test_non_selected_media_cache_and_non_media(self):
        self.phone.files['Pictures/cache/1.png']=b'img'
        self.phone.files['Pictures/2.doc']=b'doc'
        self.c.api(dict(op='save',roots=['DCIM'],check='disk'))
        self.job('omissions')
        groups = self.c.reports['omissions']['folders']
        self.assertEqual([g['path'] for g in groups],['Pictures/微信','Pictures/cache'])
        self.assertTrue(groups[1]['cache'])
        self.c.api(dict(op='save',roots=['DCIM','Pictures/微信'],check='disk'))
        self.assertIsNone(self.c.state['omissions'])

    def test_rename_hints_never_skip_files(self):
        self.backup()
        self.phone.files['DCIM/new.jpg']=self.phone.files.pop(self.camera)
        self.job('scan')
        plan=self.c.preview[3]
        self.assertEqual(maintenance.move_hints(plan),{'DCIM/new.jpg':self.camera})
        self.assertEqual(plan.new,1)
        self.assertEqual(plan.remove,[])
        self.phone.files['DCIM/duplicate.jpg']=b'original'
        self.job('scan')
        self.assertFalse(maintenance.move_hints(self.c.preview[3]))

    def test_auto_disconnect_reconnect_and_foreign_phone(self):
        self.c.api(dict(op='automatic',enabled=True))
        with patch.object(b,'connect',side_effect=ValueError('no devices')):
            self.c.ping(force=True)
        with patch.object(b,'connect',return_value='wrong-phone'):
            self.c.ping(force=True)
        self.assertFalse(self.c.busy)
        with patch.object(b,'connect',side_effect=ValueError('no devices')):
            self.c.ping(force=True)
        with patch.object(health,'measure',return_value={'risk':False}):
            self.c.ping(force=True)
            self.c.worker.join(5)
            self.assertEqual(len(self.phone.received),1)

    def test_auto_default_off_opt_in_restart_same_phone_once(self):
        self.assertFalse(self.c.state['automatic'])
        self.c.ping(force=True)
        self.assertFalse(self.c.busy)
        self.c.api(dict(op='automatic',enabled=True))
        self.c=desktop.Controller(self.c.settings)
        with patch.object(health,'measure',return_value={'risk':False}):
            self.c.ping(force=True)
            self.c.worker.join(5)
            self.assertEqual(self.c.state['job']['status'],'success',self.c.state['job'])
            self.assertEqual(len(self.phone.received),1)
            self.c.ping(force=True)
            self.assertFalse(self.c.busy)
        self.c.api(dict(op='automatic',enabled=False))
        self.assertFalse(desktop.Controller(self.c.settings).state['automatic'])

    def test_auto_rejects_risk_and_mirror(self):
        self.c.api(dict(op='automatic',enabled=True))
        with patch.object(health,'measure',return_value={'risk':True}):
            self.job('auto','error')
        self.assertFalse(self.phone.received)
        self.c.api(dict(op='save',roots=['DCIM'],check='disk',mode='mirror'))
        self.assertFalse(self.c.state['automatic'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='automatic',enabled=True))

    def test_passed_smart_does_not_hide_errors(self):
        d=dict(status='Healthy',events=0,errors=None,temp=None,hours=None)
        s=dict(smart_status=dict(passed=True),ata_smart_attributes=dict(table=[dict(id=187,raw=dict(value=32376))]))
        self.assertTrue(health.report(d,s,'')['risk'])
        self.assertTrue(health.report(d,{},'bad disk')['risk'])
        self.assertTrue(health.report(d,dict(temperature=dict(current=60)),'')['hot'])
        self.assertIsNone(health.report(d,{},'')['smart'])
