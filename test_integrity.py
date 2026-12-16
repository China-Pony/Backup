"""Data-loss regression cases. All jobs and destructive faults use temporary trees."""
import os
from pathlib import Path
import shutil
from unittest.mock import patch

import backup as b
import desktop
import folder_store as fs
import migration
import resume
import test_library as library
import test_releases as fixture
import versions


def silent_edit(path,payload):
    stamp=path.stat().st_mtime_ns
    assert path.stat().st_size==len(payload)
    path.write_bytes(payload)
    os.utime(path,ns=(stamp,stamp))


class IntegrityTests(fixture.ReleaseFixture):
    compare=library.LibraryTests.compare
    copy=library.LibraryTests.copy
    history=library.LibraryTests.history

    def test_strict_append_detects_same_metadata(self):
        self.apply()
        self.phone.files[self.chat]=b'CHAT'
        silent_edit(self.live/self.camera,b'corrupt!')
        self.c.api(dict(op='save',check='original',roots=['DCIM','Pictures'],mode='append'))
        self.assertEqual(self.scan()['changed'],2)
        self.apply()
        self.assertEqual((self.live/self.chat).read_bytes(),b'CHAT')
        self.assertEqual((self.live/self.camera).read_bytes(),b'original')

    def test_replaced_local_content_remains_restorable(self):
        self.apply()
        path=self.live/self.camera
        path.write_bytes(b'local edited picture')
        self.phone.files[self.camera]=b'new picture'
        self.apply()
        v=self.history()
        i=next(i for i,r in enumerate(v['rows']) if r['tag'])
        self.job('recoverVersions',ids=[i],report=v['id'])
        self.assertEqual((self.c.restored/v['rows'][i]['tag']/self.camera).read_bytes(),b'local edited picture')

    def test_silent_bin_change_blocks_purge(self):
        self.apply()
        self.phone.files[self.chat]=b'new picture'
        self.apply()
        v=self.history()
        i=next(i for i,r in enumerate(v['rows']) if r['tag'])
        path=versions.path_for(v['rows'][i])
        silent_edit(path,b'EDIT')
        self.job('purge','error',ids=[i],report=v['id'],confirm=v['id'])
        self.assertEqual(path.read_bytes(),b'EDIT')

    def test_skip_migration_rechecks_target_digest(self):
        self.apply()
        self.copy(self.compare())
        p=self.compare()
        silent_edit(self.target/fs.LIVE/self.chat,b'EDIT')
        before=b.ROOT
        self.copy(p,True,'error')
        self.assertEqual(before,b.ROOT)
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')

    def test_target_only_damage_blocks_merge(self):
        self.apply()
        self.copy(self.compare())
        self.select('mirror')
        del self.phone.files[self.chat]
        self.apply()
        p=self.compare()
        (self.target/fs.LIVE/self.chat).unlink()
        self.copy(p,True,'error')
        self.assertNotEqual(b.ROOT,self.target)

    def test_torn_journal_rejected_before_any_move(self):
        self.apply()
        self.phone.files[self.chat]=b'new picture'
        p=self.scan()
        write=resume.replace
        def bad(path,raw):
            write(path,b'bad' if path.name==fs.JOURNAL else raw)
        with patch.object(resume,'replace',bad):
            self.apply(p,'error')
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')

    def test_invalid_commit_keeps_recovery_evidence(self):
        self.apply()
        self.phone.files[self.chat]=b'new picture'
        p=self.scan()
        write=resume.replace
        def bad(path,raw):
            write(path,b'bad' if path.name==fs.INDEX else raw)
        with patch.object(resume,'replace',bad):
            self.apply(p,'error')
        self.assertTrue(fs.safe(fs.JOURNAL).exists())
        self.assertEqual(next(self.bin.glob('*/'+self.chat)).read_bytes(),b'chat')
        self.job('refresh')
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')
        self.assertFalse(fs.safe(fs.JOURNAL).exists())

    def test_missing_original_and_rollback_copy_blocks_cleanup(self):
        self.apply()
        tag='20261217-121212-1234567890'
        fp=fs.fingerprint(self.live/self.camera)
        (self.live/self.camera).unlink()
        journal=fs.safe(fs.JOURNAL)
        resume.replace(journal,fs.envelope(dict(tag=tag,before=fs.load()['revision'],moves=[[self.camera,fp,None]])))
        with self.assertRaises(ValueError):
            fs.recover_interrupted()
        self.assertTrue(journal.exists())

    def test_resume_rejects_swapped_hardlink(self):
        import hashlib
        b.ROOT.mkdir()
        point=resume.Point.create(b.ROOT,[[self.chat,4,'1']],1,'test','')
        source=b.ROOT/'precious.jpg'
        source.write_bytes(b'A'*2048)
        os.link(source,point.path)
        point.count=1024
        point.digest=hashlib.sha256(b'A'*1024).hexdigest()
        with patch.object(b,'transfer',side_effect=ValueError('simulated stop')):
            with self.assertRaises(ValueError):
                b.fill_archive(point,True,1,1)
        self.assertEqual(source.stat().st_size,2048)

    def test_restore_readback_failure(self):
        self.apply()
        record=next(r for r in self.c.records if self.camera in r[1]['hashes'])
        real=fs.file_hash
        def fail(path,out=None):
            if out is None and '已恢复文件' in path.parts:
                return '0'*64
            return real(path,out)
        with patch.object(fs,'file_hash',fail),self.assertRaises(ValueError):
            desktop.recover(record,0)

    def test_process_death_at_four_commit_boundaries(self):
        import subprocess
        import sys
        self.apply()
        program="""
import os,sys
from pathlib import Path
import backup as b, folder_store as fs,resume
b.ROOT=Path(sys.argv[1])
cut=sys.argv[2]
name=sys.argv[3]
old=fs.load()
rows=b.Inventory([[name,11,'1710000001.0']],['DCIM'])
plan=fs.Plan(rows,old['device'],['DCIM'],True,'append')
stage=b.ROOT/'staging'
p=stage/name
p.parent.mkdir(parents=True)
p.write_bytes(b'replacement')
new=[11,rows[0][2],fs.file_hash(p),p.stat().st_mtime_ns]
move,write=fs.move,resume.replace
def crash_move(src,dest):
    move(src,dest)
    if (cut=='old' and src==fs.live(name)) or (cut=='new' and dest==fs.live(name)):
        os._exit(43)
def crash_write(path,raw):
    write(path,raw)
    if path.name==cut:
        os._exit(43)
fs.move=crash_move
resume.replace=crash_write
with resume.exclusive(b.ROOT):
    fs.publish(plan,{name:new},stage)
"""
        for i,cut in enumerate([fs.JOURNAL,'old','new',fs.INDEX]):
            with self.subTest(cut=cut):
                folder=shutil.copytree(b.ROOT,self.phone.root/('crash'+str(i)))
                proc=subprocess.run([sys.executable,'-B','-X','utf8','-c',program,str(folder),cut,self.camera],
                                    cwd=b.HERE,timeout=15)
                self.assertEqual(proc.returncode,43)
                with patch.object(b,'ROOT',folder):
                    fs.recover_interrupted()
                    fs.recover_interrupted()
                    path=fs.live(self.camera)
                    self.assertEqual(path.read_bytes(),b'replacement' if cut==fs.INDEX else b'original')
                    self.assertEqual(fs.file_hash(path),fs.load()['files'][self.camera][2])
                    self.assertTrue(any(p.read_bytes()==b'original' for p in folder.rglob('雪.jpg')))
                    self.assertFalse(fs.safe(fs.JOURNAL).exists())

    def test_vault_is_never_plain_backup_destination(self):
        folder=self.phone.root/'vault'
        folder.mkdir()
        (folder/'vault-v1').write_bytes(b'x'*48)
        for target in (folder,folder/'nested'):
            with self.assertRaisesRegex(ValueError,'明文'):
                self.c.browse_destination(str(target))

    def test_vault_unverified_blob_is_not_published(self):
        import vault
        if not vault.AESGCM:
            self.skipTest('requires cryptography')
        self.apply()
        folder=self.phone.root/'encrypted'
        opts=self.c.api(dict(op='vaultList',path=str(folder)))
        with patch.object(vault,'decrypt',return_value='bad'):
            self.job('vaultSave','error',password='example-password',**opts)
        self.assertFalse(vault.history(folder))
        self.assertFalse(list(folder.glob('*.blob')))
        self.job('vaultSave',password='example-password',**opts)
        self.assertEqual(len(vault.history(folder)),1)

    def test_check_upgrade_requires_fresh_scan_when_skipping(self):
        self.apply()
        self.phone.files['DCIM/new.jpg']=b'new'
        self.assertTrue(self.scan()['skipped'])
        result=self.c.api(dict(op='save',roots=self.c.state['roots'],check='original'))
        self.assertIsNone(result['preview'])

    def test_no_retired_journal_for_lost_committed_copy(self):
        self.apply()
        self.phone.files[self.chat]=b'new'
        with patch.object(fs,'retire'):
            self.apply()
        (self.live/self.chat).unlink()
        with self.assertRaises((OSError,ValueError)):
            fs.recover_interrupted()
        self.assertTrue(fs.safe(fs.JOURNAL).exists())
        self.assertEqual(next(self.bin.glob('*/'+self.chat)).read_bytes(),b'chat')

    def test_cross_repair_never_replaces_intervening_edit(self):
        import disaster
        self.apply()
        other=shutil.copytree(b.ROOT,self.phone.root/'replica')
        path=self.live/self.chat
        path.write_bytes(b'damaged')
        with patch.object(migration,'same_disk',return_value=False):
            _,plan=disaster.plan(dict(root=str(b.ROOT),other=str(other),mode='repairDisk'))
        original=fs.move
        def edited(src,dst):
            if src==path:
                path.write_bytes(b'late edit')
            original(src,dst)
        with patch.object(fs,'move',edited),self.assertRaises(ValueError):
            disaster.apply(**plan)
        self.assertEqual(path.read_bytes(),b'late edit')
        self.assertEqual((other/fs.LIVE/self.chat).read_bytes(),b'chat')

    def test_truncated_vault_snapshot_never_restores_plaintext(self):
        import vault
        if not vault.AESGCM:
            self.skipTest('requires cryptography')
        self.apply()
        folder=self.phone.root/'vault'
        opts=self.c.api(dict(op='vaultList',path=str(folder)))
        opts['password']='example-password'
        self.job('vaultSave',**opts)
        tag=vault.history(folder)[0]
        path=folder/tag
        path.write_bytes(path.read_bytes()[:-16])
        self.job('vaultRestore','error',snapshot=tag,**opts)
        self.assertFalse(list((b.ROOT/'已恢复文件').iterdir()))
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')

    def test_change_after_batch_purge_preflight(self):
        self.apply()
        self.phone.files[self.chat]=b'new version'
        self.apply()
        report=self.history()
        i=next(i for i,r in enumerate(report['rows']) if r['tag'])
        path=versions.path_for(report['rows'][i])
        def mutate(event,**fields):
            if event=='phase':
                silent_edit(path,b'EDIT')
        with patch.object(b,'notify',mutate),self.assertRaises(ValueError):
            versions.apply(report,dict(kind='purge',report=report['id'],ids=[i],confirm=report['id']))
        self.assertEqual(path.read_bytes(),b'EDIT')
