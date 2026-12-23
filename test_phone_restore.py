"""Synthetic devices, test-only filesystem and loopback transports. Never touch a real phone."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import backup as b
import folder_store as fs
import phone_restore as pr
import test_backup
import test_releases as fixtures


class RestoreTests(fixtures.ReleaseFixture):
    def setUp(self):
        super().setUp()
        self.known=dict(self.phone.files)
        self.apply()
        self.phone.files.pop(self.camera)
        self.free=self.enterContext(patch.object(pr,'available',return_value=2**38))
        self.probe=self.enterContext(patch.object(pr,'probe'))
        self.send=self.enterContext(patch.object(pr,'send',side_effect=self.send_row))

    def send_row(self,row,done):
        self.assertNotIn(row['name'],self.phone.files)
        data=b''.join(pr.chunks(row,done))
        self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha'])
        self.phone.files[row['name']]=data
        return []

    def find(self):
        self.scan_id=self.job('returnScan')['returnScan']
        self.report=self.c.api(dict(op='returnData',id=self.scan_id))
        self.items=self.report['items']
        self.by_name={r['name']:i for i,r in enumerate(self.items)}
        return self.report

    def plan(self,status='success',ids=None):
        self.token=self.job('returnPlan',status,id=self.scan_id,ids=ids if ids is not None else [0])['returnPlan']

    def send_all(self,status='success'):
        return self.job('returnWrite',status,id=self.scan_id,plan=self.token,confirm=True)

    def test_read_only_before_consent(self):
        before=fs.load()
        self.assertEqual(self.find()['existing'],1)
        self.assertEqual(self.items[0]['status'],'missing')
        self.plan()
        self.assertFalse(self.send.called)
        for args in (dict(confirm=False,plan=self.token),dict(confirm=True,plan='stale'),dict(plan=self.token)):
            with self.assertRaises(ValueError):
                self.c.start(dict(kind='returnWrite',id=self.scan_id,**args))
        self.assertNotIn(self.camera,self.phone.files)
        self.send_all()
        self.assertEqual(self.known,self.phone.files)
        self.assertEqual(fs.load(),before)
        with self.assertRaises(ValueError):
            self.send_all()
        self.assertEqual(self.find()['items'],[])

    def test_moved_copy_and_same_size_different_content(self):
        self.phone.files['Pictures/renamed.jpg']=self.known[self.camera]
        self.find()
        self.assertEqual(self.items[0]['status'],'elsewhere')
        self.phone.files['Pictures/renamed.jpg']=b'12345678'
        self.find()
        self.assertEqual(self.items[0]['status'],'missing')

    def test_recycle_folder(self):
        self.phone.files['DCIM/.trashed-123-foo.jpg']=self.known[self.camera]
        self.find()
        self.assertEqual(self.items[0]['status'],'trash')

    def test_xiaomi_global_trash_and_visible_duplicate(self):
        data=self.known[self.camera]
        self.phone.files['DCIM/.globalTrash/.original.jpg']=data
        self.find()
        self.assertEqual(self.items[0]['status'],'trash')
        self.phone.files['Pictures/travel.jpg']=data
        self.find()
        self.assertEqual(self.items[0]['status'],'elsewhere')

    def test_conflict_never_allowed(self):
        self.phone.files[self.camera.upper()]=b'different'
        self.find()
        self.assertEqual(self.items[0]['status'],'conflict')
        with self.assertRaises(ValueError):
            self.plan()
        self.assertFalse(self.send.called)

    def test_missing_root_and_companions(self):
        name='top.jpg'
        self.phone.files[name]=b'image'
        self.phone.files['DCIM/pixel.jpg']=b'image1'
        self.phone.files['DCIM/pixel.jpg.xmp']=b'xmp'
        self.select('append',['.','DCIM','Pictures'])
        self.apply()
        for path in (name,'DCIM/pixel.jpg','DCIM/pixel.jpg.xmp'):
            del self.phone.files[path]
        self.find()
        self.assertIn(name,self.by_name)
        self.assertEqual(self.items[self.by_name['DCIM/pixel.jpg']]['related'],[self.by_name['DCIM/pixel.jpg.xmp']])
        self.plan(ids=[self.by_name[name]])
        self.send_all()
        self.assertEqual(self.phone.files[name],b'image')
        self.assertNotIn('DCIM/pixel.jpg.xmp',self.phone.files)

    def test_mirror_recycle_recovery(self):
        self.select('mirror')
        self.apply()
        self.assertFalse(fs.live(self.camera).exists())
        self.find()
        self.assertTrue(self.items[0]['historical'])
        self.plan()
        self.send_all()
        self.assertEqual(self.phone.files,self.known)
        self.assertFalse(fs.live(self.camera).exists())
        self.assertTrue(next(self.bin.glob('*/'+self.camera)).is_file())

    def test_mirror_recycle_only(self):
        self.phone.files.clear()
        self.select('mirror')
        self.apply()
        self.assertEqual(self.c.state['packs'],[])
        self.assertTrue(self.c.state['indexed'])
        self.find()
        self.assertEqual(len(self.items),2)
        self.assertTrue(all(r['historical'] for r in self.items))
        self.plan(ids=[0,1])
        self.send_all()
        self.assertEqual(self.phone.files,self.known)
        self.assertFalse(fs.load()['files'])

    def test_foreign_device(self):
        self.find()
        self.plan()
        with patch.object(b,'connect',return_value='foreign'):
            self.send_all('error')
            self.job('returnScan','error')
        self.assertFalse(self.send.called)

    def test_history_change(self):
        self.find()
        self.plan()
        state=fs.load()
        state['revision']='changed'
        fs.safe(fs.INDEX).write_bytes(fs.envelope(state))
        self.send_all('error')
        self.assertFalse(self.send.called)

    def test_changes_during_confirmation(self):
        self.find()
        self.plan()
        self.probe.side_effect=ValueError('同名占用')
        self.send_all('error')
        self.assertFalse(self.send.called)

    def test_change_between_preview_and_send(self):
        self.find()
        self.plan()
        source=fs.live(self.camera)
        source.write_bytes(b'other')
        self.send_all('error')
        self.assertNotIn(self.camera,self.phone.files)

    def test_out_of_space(self):
        self.find()
        self.free.return_value=12
        self.plan('error')
        self.assertFalse(self.send.called)
        self.free.return_value=2**38
        self.plan()
        self.free.return_value=50
        self.send_all('error')
        self.assertFalse(self.send.called)

    def test_no_browser_supplied_paths(self):
        self.find()
        for ids in ([],[0,0],[True],[-1],[9999],['../photo.jpg'],list(range(2001))):
            with self.assertRaises(ValueError):
                self.plan(ids=ids)
        self.plan()
        self.job('returnWrite',id=self.scan_id,confirm=True,plan=self.token,path='../bad',ids=[32])
        self.assertEqual(self.known,self.phone.files)

    def test_reject_corrupt_local(self):
        self.find()
        f=fs.live(self.camera)
        original=f.stat().st_mtime_ns
        f.write_bytes(b'corrupt!')
        os.utime(f,ns=(original,original))
        self.plan('error')
        self.assertFalse(self.send.called)

    def test_interrupted_only_retry_unfinished(self):
        self.phone.files.pop(self.chat)
        self.find()
        self.plan(ids=[0,1])
        def fail(row,done):
            if done:
                raise pr.Disconnected('connection lost')
            return self.send_row(row,done)
        self.send.side_effect=fail
        st=self.send_all('error')
        result=self.c.api(dict(op='returnData',id=st['returnResult'],part='receipt'))
        self.assertEqual(len(result['completed']),1)
        self.assertEqual(result['failed'],self.items[1]['name'])
        self.assertEqual(len(self.find()['items']),1)
        self.assertEqual(self.report['unfinished'],[0])
        self.assertIsNone(self.c.return_plan)
        self.send.side_effect=self.send_row
        self.plan()
        self.send_all()
        self.assertEqual(self.phone.files,self.known)

    def test_lost_receipt_rechecks_same_size_before_skip(self):
        self.find()
        self.plan()
        def fail_after_publish(row,done):
            self.send_row(row,done)
            raise pr.Disconnected('lost receipt')
        self.send.side_effect=fail_after_publish
        self.send_all('error')
        self.assertEqual(self.find()['rechecked'],1)
        self.assertEqual(self.items,[])
        self.phone.files[self.camera]=b'wrong!!!'
        self.find()
        self.assertEqual(self.items[0]['status'],'conflict')
        with self.assertRaises(ValueError):
            self.plan()

    def test_incomplete_directory_and_unreadable_hash(self):
        with patch.object(pr,'inventory',return_value=(b.Inventory(),['DCIM'])):
            self.find()
            self.assertEqual(self.items[0]['status'],'blocked')
            with self.assertRaises(ValueError):
                self.plan()
        self.phone.files['Pictures/match.jpg']=b'12345678'
        with patch.object(b,'original_hashes',side_effect=ValueError):
            self.find()
            self.assertEqual(self.items[0]['status'],'blocked')

    def test_device_disconnect_invalidates_selection(self):
        self.find()
        self.plan()
        with patch.object(b,'connect',side_effect=ValueError('no device')):
            self.c.ping(force=True)
        with self.assertRaises(ValueError):
            self.send_all()
        self.assertFalse(self.send.called)

    def test_expired_or_cancelled(self):
        self.find()
        self.plan()
        self.c.return_plan['created']-=pr.TTL+1
        with self.assertRaises(ValueError):
            self.send_all()
        self.assertFalse(self.send.called)

    def test_non_media_private_or_unsafe_paths(self):
        for name in ('Android/data/app/foo.jpg','ANDROID/OBB/b.jpg','.private/a.jpg',
                     'Movies/a.exe','../a.jpg','/a.jpg','DCIM/../a.jpg','DCIM\\a.jpg',
                     'a\nb.jpg','DCIM/CON.jpg','MIUI/Gallery/secretAlbum/x.png'):
            with self.assertRaises(ValueError):
                pr.arguments(name)
        self.assertTrue(pr.supported('Android/media/com.chat/Pictures/x.png'))


class RestoreShellTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        if os.name=='nt':
            git=shutil.which('git')
            self.sh=Path(git).parents[1]/'bin/bash.exe' if git else None
        else:
            self.sh=Path('/bin/bash')
        if not self.sh or not self.sh.is_file():
            self.skipTest('POSIX shell unavailable')
        self.body=bytes(range(256))*1024+b'END\\x00'
        self.name="DCIM/相册 A's/$(false) #9&x.jpg"
        self.row=dict(name=self.name,kind='照片',sha=hashlib.sha256(self.body).hexdigest(),
                      stamp='1667891234.1',size=len(self.body))

    def shell(self,command,body=b''):
        # Restrict the Android shell script to a temporary test working directory.
        command='content() { echo "Bundle[{uri=content://media/1}]"; }\n'+command.replace('cd /sdcard ','cd . ')
        return subprocess.run([str(self.sh),'--noprofile','--norc','-c',command],
            input=body,cwd=self.root,timeout=15,capture_output=True)

    def test_timestamps_and_binary_data(self):
        cmd=pr.receive_command(self.row)
        check=pr.CHECK+'check_path '+pr.arguments(self.name)+'; echo $?'
        self.assertEqual(self.shell(check).stdout.strip(),b'0')
        self.assertFalse(any(self.root.iterdir()))
        result=self.shell(cmd,self.body)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(result.stdout.strip().endswith(b'1 1 0'),result.stdout)
        target=self.root/self.name
        self.assertEqual(target.read_bytes(),self.body)
        self.assertEqual(target.stat().st_mtime_ns,1667891234100000000)
        self.assertEqual(self.shell(check).stdout.strip(),b'3')
        self.assertNotEqual(self.shell(cmd,b'wrong').returncode,0)
        self.assertEqual(target.read_bytes(),self.body)

    def test_opaque_scan_result_checks_media_row(self):
        self.assertIn("A''s/",pr.media_filter(self.row))
        stub="""content() {
            if [ "$1" = call ]; then echo 'Bundle[{STREAM=Supplier}]'
            elif [ "$7" = "_data='$(pwd -P)/$media_filter" ]; then echo 'Row: 0 _id=77'; fi
        }
        """
        result=self.shell(stub+pr.receive_command(self.row),self.body)
        self.assertTrue(result.stdout.strip().endswith(b'1 1 0'),result)

    def test_unconfirmed_scan_retains_warning(self):
        result=self.shell("content() { echo 'No result found.'; }\n"+pr.receive_command(self.row),self.body)
        self.assertTrue(result.stdout.strip().endswith(b'1 0 0'),result)

    def test_truncated_stream(self):
        result=self.shell(pr.receive_command(self.row),self.body[:60])
        self.assertNotEqual(result.returncode,0)
        self.assertFalse((self.root/self.name).exists())
        self.assertFalse(list(self.root.rglob('.backup-restore-*')))

    def test_race_before_publication(self):
        cmd=pr.receive_command(self.row).replace('trap \'\' HUP','trap \'\' HUP\nprintf changed > "$dst"')
        self.assertNotEqual(self.shell(cmd,self.body).returncode,0)
        self.assertEqual((self.root/self.name).read_bytes(),b'changed')

    def test_symlink_parent(self):
        other=self.root/'other'
        other.mkdir()
        try:
            (self.root/'DCIM').symlink_to(other,target_is_directory=True)
        except OSError:
            self.skipTest('Symlink creation unavailable')
        self.assertNotEqual(self.shell(pr.receive_command(self.row),self.body).returncode,0)
        self.assertFalse(any(other.iterdir()))


class UploadFrames(unittest.TestCase):
    framed=test_backup.BinaryTransfer.framed

    def test_binary_upload(self):
        data=bytes(range(256))*2048+b'\n\x1a\r\n'
        self.framed(b'OK',data)
        chunks=(data[i:i+32768] for i in range(0,len(data),32768))
        self.assertEqual(b.binary_result('upload-test',chunks),b'OK')
