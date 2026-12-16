import shutil
import unittest
from unittest.mock import patch

import backup as b
import disaster
import folder_store as fs
import migration
import test_folder_store as fixture


class ReleaseFixture(unittest.TestCase):
    setUp=fixture.FolderTests.setUp
    select=fixture.FolderTests.select
    job=fixture.FolderTests.job
    scan=fixture.FolderTests.scan
    apply=fixture.FolderTests.apply


class RescueTests(ReleaseFixture):
    def rescue(self,mode,**options):
        s=self.job('rescue',mode=mode,root=str(b.ROOT),**options)
        return self.c.api(dict(op='report',kind='rescue',id=s['rescue']))

    def test_lost_index(self):
        self.apply()
        key=self.c.api(dict(op='snapshots',root=str(b.ROOT)))['rows'][0][0]
        want=fs.load()
        fs.safe(fs.INDEX).write_bytes(b'damaged')
        r=self.rescue('index',key=key)
        self.job('applyRescue',report=r['id'])
        self.assertEqual(fs.load(),want)
        with self.assertRaises(ValueError):
            self.c.start(dict(kind='applyRescue',report=r['id']))
        fs.safe(fs.INDEX).unlink()
        r=self.rescue('index')
        self.job('applyRescue',report=r['id'])
        self.assertEqual(fs.load()['files'].keys(),want['files'].keys())
        self.assertFalse(self.scan()['actions'])

    def test_export(self):
        self.apply()
        key=disaster.history(b.ROOT)[0][0]
        self.phone.files[self.camera]=b'changed version'
        self.apply()
        r=self.rescue('export',key=key,prefix='DCIM')
        self.assertEqual(r['count'],1,r)
        self.job('applyRescue',report=r['id'])
        self.assertEqual((self.c.restored/self.camera).read_bytes(),b'original')
        self.assertFalse((self.c.restored/self.chat).exists())
        self.assertEqual((self.live/self.camera).read_bytes(),b'changed version')

    def test_repair_and_stale_preview(self):
        self.apply()
        other=shutil.copytree(b.ROOT,b.ROOT.parent/'replica')
        target=self.live/self.camera
        target.write_bytes(b'bad')
        with patch.object(migration,'same_disk',return_value=False):
            r=self.rescue('repairDisk',other=str(other))
            self.assertEqual(r['count'],1)
            target.write_bytes(b'changed')
            self.job('applyRescue','error',report=r['id'])
            self.assertEqual(target.read_bytes(),b'changed')
            r=self.rescue('repairDisk',other=str(other))
            self.job('applyRescue',report=r['id'])
            self.assertEqual(target.read_bytes(),b'original')
            self.assertTrue(any(p.read_bytes()==b'changed' for p in self.bin.rglob('*.jpg')))

    def test_mirror_guard(self):
        more={'DCIM/%d.jpg'%i:b'x' for i in range(12)}
        self.phone.files.update(more)
        self.apply()
        for n in more:
            del self.phone.files[n]
        self.select('mirror')
        p=self.scan()
        self.assertTrue(p['danger'])
        with self.assertRaises(ValueError):
            self.apply(p)
        self.job('backup',preview=p['id'],confirm=p['id'],safety=p['id'])

class PolicyTests(ReleaseFixture):
    def test_excluded_mirror(self):
        self.apply()
        self.select('mirror')
        del self.phone.files[self.chat]
        self.phone.files[self.camera]=b'far too big'
        rules=dict(patterns=['微信','*.tmp'],max=9)
        self.job('ruleTest',rules=rules)
        self.assertEqual(len(self.c.reports['ruleTest']['rows']),1)
        self.c.api(dict(op='setRules',rules=rules))
        self.assertFalse(self.scan()['actions'])
        self.phone.files['DCIM/new.JPG']=b'test'
        self.apply()
        self.assertEqual((self.live/self.camera).read_bytes(),b'original')
        self.assertEqual((self.live/self.chat).read_bytes(),b'chat')
        self.assertEqual((self.live/'DCIM/new.JPG').read_bytes(),b'test')

    def test_profiles(self):
        self.apply()
        self.select('append',['DCIM'])
        key=self.c.api(dict(op='savePhone',name='测试'))['profiles'][0]['key']
        data=self.c.api(dict(op='exportPolicy'))
        self.assertNotIn('destination',data)
        self.select('mirror')
        with patch.object(b,'connect',return_value='other'),self.assertRaises(ValueError):
            self.c.api(dict(op='usePhone',key=key))
        state=self.c.api(dict(op='usePhone',key=key))
        self.assertEqual(state['roots'],['DCIM'])
        self.assertFalse(state['automatic'])
        self.assertFalse(self.c.api(dict(op='forgetPhone',key=key))['profiles'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='importPolicy',options=dict(data,autoDevice='bad')))
        self.select('mirror')
        self.assertEqual(self.c.api(dict(op='importPolicy',options=data))['mode'],'append')

    def test_patrol(self):
        self.apply()
        (self.live/self.chat).write_bytes(b'fail')
        self.c.api(dict(op='patrol',days=7))
        self.c.trigger_patrol()
        self.c.worker.join(5)
        self.assertEqual(self.c.reports['audit']['issues'][0][0],self.chat)
        previous=self.c.worker
        self.c.next_patrol=0
        self.c.trigger_patrol()
        self.assertIs(self.c.worker,previous)

class WindowTests(ReleaseFixture):
    def test_desktop_preferences(self):
        import desktop
        self.assertFalse(self.c.state['tray'])
        self.c.api(dict(op='appearance',theme='dark',standalone=False,welcome=False,tray=True))
        restored=desktop.Controller(self.c.settings)
        self.assertEqual(restored.state['theme'],'dark')
        self.assertTrue(restored.state['tray'])
        self.assertFalse(restored.state['standalone'])
        self.assertFalse(restored.state['welcome'])
        self.assertFalse(restored.state['automatic'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='appearance',theme='unknown'))

    def test_window_fallback_and_tray(self):
        import windowing
        from unittest.mock import Mock
        with patch.object(windowing.webbrowser,'open',return_value=True) as browser:
            self.assertTrue(windowing.open_window('test',False))
            browser.assert_called_once_with('test')
            tray=windowing.Tray()
            tray.proc=Mock()
            tray.proc.poll.return_value=None
            self.c.update(tray=True,standalone=False)
            self.c.busy=True
            tray.events.put('quit')
            self.assertEqual(tray.tick(self.c,'test'),'active')
            self.assertFalse(self.c.exiting)
            self.c.busy=False
            tray.events.put('quit')
            self.assertEqual(tray.tick(self.c,'test'),'quit')
            self.assertTrue(self.c.exiting)

class GalleryTests(ReleaseFixture):
    def album(self,**params):
        s=self.job('album',videos=True,**params)
        return self.c.api(dict(op='report',kind='album',id=s['album']))

    def test_clusters(self):
        import gallery
        self.assertEqual(gallery.cluster({0:[0,100,0,0,0],1:[7,101,4,4,4],
                                          2:[15,100,0,0,0],3:[0,100,255,0,0]}),[[0,1]])

    def test_gallery_details(self):
        import gallery
        import io
        if not gallery.Image:
            self.skipTest('requires Pillow')
        meta=gallery.Image.Exif()
        meta[272]='test camera'
        for n,color in [(self.camera,'green'),('DCIM/Camera/b.jpg','green'),('Pictures/blue.jpg','blue')]:
            image=gallery.Image.new('RGB',(400,300),color)
            out=io.BytesIO()
            image.save(out,'JPEG',quality=89 if n==self.camera else 78,exif=meta)
            self.phone.files[n]=out.getvalue()
        self.apply()
        r=self.album(similar=True)
        self.assertEqual(len(r['groups']),1)
        self.assertEqual(len(r['groups'][0]),2)
        self.assertEqual(r['skipped'],1)
        self.assertIn('微信',r['origins'])
        index=r['groups'][0][0]
        details=self.c.api(dict(op='exif',id=r['id'],index=index))
        self.assertEqual(dict(details['rows'])['相机型号'],'test camera')
        self.assertEqual((self.live/self.camera).read_bytes(),self.phone.files[self.camera])
        self.assertEqual(self.album(similar=True)['groups'],r['groups'])

    def test_range_and_expiry(self):
        import app
        import json
        import http.client
        import threading
        self.phone.files['DCIM/Camera/movie.mp4']=b'0123456789'
        self.apply()
        r=self.album()
        server=self.enterContext(app.make_server(self.c))
        thread=threading.Thread(target=server.serve_forever,args=(.05,),daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        def request(path,headers=None,body=None):
            conn=http.client.HTTPConnection(server.host,timeout=5)
            try:
                conn.request('POST' if body else 'GET',path,body=body,headers=headers or {})
                res=conn.getresponse()
                return res.status,res.read()
            finally:
                conn.close()
        payload=json.dumps(dict(op='video',id=r['id'],index=r['kinds'].index('视频')))
        headers={'Origin':'http://'+server.host,'X-Session':server.token,'Content-Type':'application/json'}
        code,raw=request('/api',headers,payload)
        self.assertEqual(code,200,raw)
        url=json.loads(raw)['url']
        self.assertNotIn(server.token,url)
        self.assertEqual(request(url,{'Range':'bytes=2-4'}),(206,b'234'))
        self.assertEqual(request(url,{'Range':'bytes=-3'}),(206,b'789'))
        self.assertEqual(request(url,{'Range':'bytes=99-'})[0],416)
        self.assertEqual(request(url,{'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(request(url[:-1]+('1' if url[-1]=='0' else '0'))[0],403)
        self.album()
        self.assertEqual(request(url)[0],404)

class ProductTests(ReleaseFixture):
    def test_offline_diagnostics(self):
        import json
        self.apply()
        data=json.dumps(self.c.api(dict(op='diagnostics')),ensure_ascii=False)
        for private in (self.camera,'雪','simulated',self.c.connected,str(b.ROOT.parent)):
            self.assertNotIn(private,data)
        self.assertFalse(self.c.state['updates'])
        with self.assertRaises(ValueError):
            self.c.api(dict(op='appearance',language='invalid'))

    def test_verified_update(self):
        import product, io, hashlib
        name='Backup-v90.0.0-windows-x64.zip'
        asset=dict(name=name,state='uploaded',size=4,digest='sha256:'+hashlib.sha256(b'good').hexdigest(),
                   browser_download_url='https://github.com/China-Pony/Backup/releases/download/v90.0.0/'+name)
        data=dict(tag_name='v90.0.0',assets=[asset])
        release=product.metadata(data,False)
        for bad in (b'longer',b'evil'):
            with patch.object(product,'request',return_value=io.BytesIO(bad)),self.assertRaises(ValueError):
                product.download(release,self.phone.root)
            self.assertFalse((self.phone.root/name).exists())
        with patch.object(product,'request',return_value=io.BytesIO(b'good')):
            self.assertEqual(product.download(release,self.phone.root).read_bytes(),b'good')
        asset['browser_download_url']='https://example.org/wrong'
        with self.assertRaises(ValueError):
            product.metadata(data,False)
        self.assertGreater(product.version('v1.10.0'),product.version('v1.9.9'))

class EndpointTests(ReleaseFixture):
    def test_wireless_identity_and_pairing(self):
        import wireless
        with patch.object(b,'WIRELESS',None):
            usb=b.connect()
            with patch.object(b,'tool',return_value=b'Successfully paired') as tool:
                self.c.api(dict(op='wireless',action='pair',address='192.168.1.4:30333',code='123456'))
                self.assertNotIn('123456',tool.call_args.args[0])
                self.assertEqual(tool.call_args.args[1],b'123456\n')
            def fake(args,data=None,timeout=None):
                if args[-1]=='getprop ro.serialno':
                    return b'simulated\n'
                if 'connect' in args:
                    return b'connected'
                return self.phone.tool(args,data,timeout)
            with patch.object(b,'tool',side_effect=fake):
                self.c.api(dict(op='wireless',action='connect',address='192.168.1.4:30999'))
                self.assertEqual(b.connect(),usb)
                self.assertEqual(b.SERIAL,'192.168.1.4:30999')
                self.apply()
            for invalid in ['8.8.8.8:80','127.0.0.1:22','192.168.1.1:65536','localhost:5555']:
                with self.assertRaises(ValueError):
                    wireless.address(invalid)

    def test_network_identity(self):
        import destinations,ctypes,os
        if os.name!='nt':
            self.skipTest('Windows')
        def share(drive,buf,size):
            buf.value=self.share
            return 0
        with patch.object(ctypes.windll.kernel32,'GetDriveTypeW',return_value=4), \
             patch.object(ctypes.windll.mpr,'WNetGetConnectionW',side_effect=share):
            self.share=r'\\nas\photos'
            identity=destinations.check(b.ROOT)
            self.assertTrue(identity.startswith('nas-'))
            self.share=r'\\nas\second'
            with self.assertRaises(ValueError):
                destinations.check(b.ROOT,identity)

    def test_encrypted_versions_and_failure(self):
        import vault
        if not vault.AESGCM:
            self.skipTest('requires cryptography')
        self.phone.files['DCIM/large.mp4']=b'x'*(vault.BLOCK+1)
        self.phone.files['DCIM/empty.jpg']=b''
        self.apply()
        folder=self.phone.root/'encrypted'
        opts=self.c.api(dict(op='vaultList',path=str(folder)))
        opts.pop('rows')
        opts['password']='example-password'
        self.job('vaultSave',**opts)
        first=vault.history(folder)[0]
        self.job('vaultSave',**opts)
        self.assertEqual(len(list(folder.glob('*.blob'))),4)
        for p in folder.iterdir():
            self.assertNotIn(self.camera.encode(),p.read_bytes())
        self.phone.files[self.camera]=b'changed'
        self.apply()
        self.job('vaultSave',**opts)
        opts['snapshot']=first
        self.job('vaultCheck',**opts)
        self.job('vaultRestore','error',**dict(opts,password='wrong-password'))
        self.job('vaultRestore',**opts)
        self.assertEqual((self.c.restored/self.camera).read_bytes(),b'original')
        self.assertEqual((self.live/self.camera).read_bytes(),b'changed')
        self.assertEqual((self.c.restored/'DCIM/large.mp4').read_bytes(),self.phone.files['DCIM/large.mp4'])
        blob=max(folder.glob('*.blob'),key=lambda p:p.stat().st_size)
        with blob.open('r+b') as f:
            f.seek(200)
            f.write(b'broken')
        self.job('vaultRestore','error',**opts)
        self.assertEqual(len(list(self.c.restored.parent.iterdir())),1)
        self.assertEqual(len(vault.history(folder)),3)
        self.assertNotIn(opts['password'],str(self.c.snapshot()))
