"""Brand fixtures, capability degradation, loose files and device routing."""
from contextlib import ExitStack, contextmanager, redirect_stdout
import hashlib
import io
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch

import android_compat as compat
import backup as b
import desktop
import destinations
import folder_store as fs
import maintenance
import mobile_index as mobile
import resume
from test_folder_store import Phone


class AndroidCompatibility(unittest.TestCase):
    def test_brands_without_model_allowlist(self):
        for brand,k,v,label in [('Xiaomi','hyper','OS3.0','HyperOS'),('Redmi','miui','V14','MIUI'),
                ('Samsung','one','60100','One UI 6.1'),('HONOR','magic','8.0','MagicOS'),
                ('HUAWEI','emui','EmotionUI_12','EMUI'),('OPPO','color','V14','ColorOS'),
                ('vivo','origin','OriginOS 5','OriginOS'),('OnePlus','oxygen','14','OxygenOS'),
                ('realme','realme','6','realme UI'),('iQOO','display','OriginOS 4','OriginOS'),
                ('Meizu','display','Flyme 11','Flyme'),('Google','display','build',''),
                ('Motorola','display','android','')]:
            with self.subTest(brand=brand):
                props=dict(brand=brand,product='Example',sdk='34')
                props[k]=v
                x=compat.identify('\n'.join(props.get(k,'') for k in compat.PROPERTIES).encode())
                self.assertEqual((x['brand'],x['model'],x['sdk']),(brand,'Example',34))
                self.assertTrue(x['os'].startswith(label))

    def test_invalid_or_missing_friendly_name(self):
        for model in ['CON','...','../P:1','x\\..\\x','']:
            props=dict(product=model)
            s=compat.identify('\n'.join(props.get(k,'') for k in compat.PROPERTIES).encode())['suggested']
            fs.validate(s)
            self.assertNotIn('/',s)

    def test_probe_cannot_assume_success_on_partial_output(self):
        with self.assertRaises(ValueError):
            compat.capabilities(b'storage\nscan\n')
        caps=compat.capabilities(b'storage\nstat\nend\n')
        compat.require(caps)
        with self.assertRaises(ValueError):
            compat.require(caps,True)
        with self.assertRaises(ValueError):
            compat.require(compat.capabilities(b'end\n'))

    def test_media_store_cannot_expand_selection(self):
        text='Row: 0 relative_path=Pictures/Foo/, bucket_display_name=旅行\nRow: 1 relative_path=Other/, bucket_display_name=Unknown'
        with patch.object(b,'tool',return_value=text.encode()):
            self.assertEqual(mobile.buckets(['Pictures/Foo/img.jpg']),{'Pictures/Foo':'旅行'})
        self.assertTrue(mobile.personal('Pictures/旅行'))
        self.assertTrue(mobile.personal('MIUI/Gallery/cloud/owner/旅行'))
        self.assertFalse(mobile.personal('DCIM/Camera'))

    def test_no_provider(self):
        with patch.object(b,'tool',side_effect=ValueError):
            self.assertEqual(mobile.buckets(['Pictures/Album/a.jpg']),{})

    def test_folder_scope_rejects_bad_marker(self):
        for root in ('./','..','./DCIM','/','DCIM/..'):
            with self.assertRaises(ValueError):
                b.normalize_roots([root])
        self.assertEqual(b.normalize_roots(['.','Pictures','Pictures/test']),['.','Pictures'])
        self.assertTrue(b.covers('.','file.mp4'))
        self.assertFalse(b.covers('.','sub/file.jpg'))
        self.assertFalse(b.covers('.','todo.txt'))

    def test_wrong_depth_rejected(self):
        with patch.object(b,'binary_result',return_value=b'1 1 ./DCIM/file.jpg\0'),self.assertRaises(ValueError):
            b.inventory(['.'])


class TransferCompatibility(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(b,'CAPS',{b.SERIAL:dict.fromkeys(compat.FEATURES,False)|
                              dict(storage=True,stat=True,cat=True)}))
        self.enterContext(patch.object(b,'binary_stream',self.read))
        self.name="DCIM/夏天 ' $() "+'花'*40+'.mp4'
        self.blob=bytes(range(256))*8500
        self.row=[self.name,len(self.blob),'1700000000']

    @contextmanager
    def read(self,cmd,data):
        self.assertEqual(shlex.split(cmd),['cd','/sdcard','&&','cat','./'+self.name])
        yield io.BytesIO(self.blob)

    def test_streamed_compatibility_archive(self):
        f=io.BytesIO()
        digest=b.transfer([self.row],f)
        self.assertEqual(digest,hashlib.sha256(f.getvalue()).hexdigest())
        f.seek(0)
        hashes={}
        b.inspect(f,[self.row],hashes=hashes)
        self.assertEqual(hashes[self.name],hashlib.sha256(self.blob).hexdigest())
        b.compare_originals([self.row],hashes)

    def test_replay_without_dd(self):
        class Out(io.BytesIO):
            @property
            def count(self):
                return self.tell()
        out=Out()
        b.continue_file(self.row,resume.BLOCK,out)
        self.assertEqual(out.getvalue(),self.blob[resume.BLOCK:]+bytes(-len(self.blob)%512))

    def test_truncation_and_growth_are_not_accepted(self):
        for n in (len(self.blob)-1,len(self.blob)+1):
            row=[self.name,n,self.row[2]]
            with self.assertRaises(ValueError):
                b.transfer([row],io.BytesIO())
            with self.assertRaises(ValueError):
                b.original_hashes([row])

    def test_stat_fallback_retains_spaces_and_newlines(self):
        with patch.object(b,'binary_result',return_value=b'D ./DCIM\0' + b'2 123 ./DCIM/a b\nc.jpg\0') as read:
            self.assertEqual(b.inventory(['DCIM']),[['DCIM/a b\nc.jpg',2,'123']])
            self.assertIn('stat -c',read.call_args.args[0])


class RoutingTests(unittest.TestCase):
    def setUp(self):
        stack=self.enterContext(ExitStack())
        stack.enter_context(redirect_stdout(io.StringIO()))
        self.phone=Phone(stack.enter_context(tempfile.TemporaryDirectory()))
        self.c=self.phone.install(stack)
        self.c.ping(force=True)
        self.key=self.c.connected
        self.first=b.ROOT
        self.second=self.first.parent/'other'
        self.c.api(dict(op='save',roots=['DCIM'],check='disk',mode='append'))

    def job(self,kind,**params):
        self.c.start(dict(kind=kind,**params))
        self.c.worker.join(8)
        j=self.c.state['job']
        self.assertEqual(j['status'],'success',j['message'])
        return self.c.state['preview']

    def save_pair(self):
        self.c.api(dict(op='savePhone',name='first',follow=True))
        self.c.api(dict(op='automatic',enabled=True,interval=6,batteryMin=40))
        with patch.object(b,'connect',return_value='two'):
            self.c.phone()
            self.c.api(dict(op='destination',path=str(self.second),volume=destinations.volume(self.second)))
            self.c.api(dict(op='save',roots=['Pictures'],check='fast',mode='append'))
            self.c.api(dict(op='savePhone',name='second',follow=True))
            self.c.api(dict(op='automatic',enabled=True,interval=12,batteryMin=60))

    def test_routes_on_reconnect_with_independent_schedules(self):
        self.save_pair()
        with patch.object(self.c,'trigger_auto') as trigger:
            self.c.ping(force=True)
            self.assertEqual(b.ROOT,self.first)
            self.assertEqual(self.c.auto_device,self.key)
            self.assertEqual(self.c.state['roots'],['DCIM'])
            self.assertEqual((self.c.state['interval'],self.c.state['batteryMin']),(6,40))
            with patch.object(b,'connect',return_value='two'):
                self.c.ping(force=True)
            self.assertEqual(b.ROOT,self.second)
            self.assertEqual((self.c.state['interval'],self.c.state['batteryMin']),(12,60))
            self.assertEqual(self.c.auto_device,'two')
            self.assertEqual(self.c.state['roots'],['Pictures'])
            self.assertEqual(trigger.call_count,2)

    def test_no_routing_without_opt_in(self):
        self.c.api(dict(op='savePhone',name='not linked'))
        self.c.api(dict(op='destination',path=str(self.second),volume=destinations.volume(self.second)))
        self.c.routed=None
        self.c.ping(force=True)
        self.assertEqual(b.ROOT,self.second)
        self.assertFalse(self.c.auto_device)

    def test_duplicate_folder_blocked_even_if_empty(self):
        self.c.api(dict(op='savePhone',name='first',follow=True))
        with patch.object(b,'connect',return_value='two'),self.assertRaises(ValueError):
            self.c.api(dict(op='savePhone',name='second',follow=True))

    def test_automatic_permission_withdrawal_persists(self):
        self.save_pair()
        self.c.api(dict(op='automatic',enabled=False))
        self.assertFalse(self.c.profiles['two']['automatic'])
        self.assertTrue(self.c.profiles[self.key]['automatic'])
        with patch.object(self.c,'trigger_auto'):
            self.c.ping(force=True)
        self.c.api(dict(op='save',roots=['Pictures'],check='disk',mode='append'))
        self.assertFalse(self.c.profiles[self.key]['automatic'])

    def test_disable_disconnected_plan(self):
        self.save_pair()
        self.c.api(dict(op='disableProfile',key=self.key))
        self.assertFalse(self.c.profiles[self.key]['automatic'])
        self.assertTrue(self.c.profiles['two']['automatic'])
        self.assertEqual(self.c.auto_device,'two')
        self.c.ping(force=True)
        self.assertEqual(b.ROOT,self.first)
        self.assertFalse(self.c.auto_device)
        self.assertFalse(self.c.busy)

    def test_wrong_volume_suspends_schedule(self):
        self.save_pair()
        self.c.profiles[self.key]['volume']='wrong'
        with patch.object(self.c,'trigger_auto') as run:
            self.c.ping(force=True)
            run.assert_not_called()
        self.assertEqual(b.ROOT,self.second)
        self.assertIn('暂停',self.c.state['autoNote'])

    def test_hold_suppresses_switch(self):
        self.save_pair()
        self.c.update(recoveryHold=True)
        self.c.ping(force=True)
        self.assertEqual(b.ROOT,self.second)

    def test_only_root_media_joins_then_recycles(self):
        self.phone.files.update({'single.jpg':b'image','ignore.txt':b'text'})
        report=maintenance.omissions(['DCIM'],False)
        self.assertEqual(report['direct'],[['single.jpg',5]])
        self.c.api(dict(op='save',roots=['DCIM','.'],check='disk',mode='append'))
        self.job('backup',preview=self.job('scan')['id'])
        self.assertEqual((self.first/fs.LIVE/'single.jpg').read_bytes(),b'image')
        self.assertFalse((self.first/fs.LIVE/'ignore.txt').exists())
        self.c.api(dict(op='save',roots=['.'],check='disk',mode='mirror'))
        del self.phone.files['single.jpg']
        p=self.job('scan')
        self.assertEqual(p['remove'],1)
        self.job('backup',preview=p['id'],confirm=p['id'])
        self.assertTrue((self.first/fs.LIVE/'DCIM/相机/2026/雪.jpg').exists())
        self.assertFalse((self.first/fs.LIVE/'single.jpg').exists())

    def test_rules_are_counted_separately(self):
        rules=dict(patterns=['*.jpg'],min=0,max=0)
        report=maintenance.omissions(['DCIM'],False,rules)
        self.assertGreaterEqual(report['excluded'],2)
        self.assertEqual(report['folders'],[])
