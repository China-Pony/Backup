from unittest.mock import patch
import os
import test_mesh as fixture
import backup as b
import folder_store as fs
import relay


class RelayTests(fixture.replica.ReleaseFixture):
    setUp=fixture.MeshTests.setUp

    def send(self,stage=False,encrypt=False):
        self.cache=self.other.parent/'ssd'
        self.phone.files['DCIM/relay.jpg']=b'media'
        p=self.scan()
        return self.job('backup',preview=p['id'],relay=dict(keys=self.keys,stage=stage,
                        path=str(self.cache),encrypt=encrypt,limit=1))

    def test_parallel(self):
        self.send()
        for root in (self.other,self.dest):
            self.assertEqual((root/fs.LIVE/'DCIM/relay.jpg').read_bytes(),b'media')
            self.assertFalse((root/'.replica-albums').exists())
        self.assertFalse(relay.jobs(self.c))

    def offline(self,encrypt):
        moved=self.dest.with_name('detached')
        self.dest.rename(moved)
        self.send(True,encrypt)
        queued=relay.status(self.c)['rows'][0]
        self.assertEqual(queued['stored'],1)
        self.assertEqual(queued['targets'],[str(self.dest)])
        self.assertEqual((self.other/fs.LIVE/'DCIM/relay.jpg').read_bytes(),b'media')
        moved.rename(self.dest)
        return queued['id']

    def test_without_source(self):
        ticket=self.offline(False)
        fs.live('DCIM/relay.jpg').unlink()
        self.job('relayRetry',ticket=ticket)
        self.assertEqual((self.dest/fs.LIVE/'DCIM/relay.jpg').read_bytes(),b'media')
        self.assertFalse(list(self.cache.glob('*.pending')))

    def test_encrypted(self):
        if os.name!='nt':
            self.skipTest('Windows required')
        ticket=self.offline(True)
        self.assertNotEqual(next(self.cache.glob('*.pending')).read_bytes(),b'media')
        self.job('relayRetry',ticket=ticket)
        self.assertFalse(relay.jobs(self.c))

    def test_corrupt(self):
        ticket=self.offline(False)
        next(self.cache.glob('*.pending')).write_bytes(b'other')
        self.job('relayRetry','error',ticket=ticket)
        self.assertFalse((self.dest/fs.LIVE/'DCIM/relay.jpg').exists())
        self.assertTrue(relay.jobs(self.c))

    def test_capacity(self):
        with patch.object(relay,'stage',return_value=None):
            moved=self.dest.with_name('detached')
            self.dest.rename(moved)
            self.send(True)
        self.assertEqual(relay.status(self.c)['rows'][0]['stored'],0)
