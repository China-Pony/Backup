import io
import hashlib
from unittest.mock import patch
import numpy as np
from PIL import Image

import backup as b
import vision
import vision_models as models
import vision_engine as engine
from test_releases import ReleaseFixture
from test_virtual_albums import bits


class AnalysisTests(ReleaseFixture):
    def setUp(self):
        super().setUp()
        for name,color in [(self.camera,'black'),(self.chat,'white')]:
            s=io.BytesIO()
            Image.new('RGB',(128,120),color).save(s,'PNG')
            self.phone.files[name]=s.getvalue()
        self.apply()
        self.album=self.job('album')['album']
        self.report=self.c.reports['album']

    def req(self,action,**kw):
        return self.c.api(dict(op='vision',id=self.album,action=action,**kw))

    def enable(self):
        self.req('save',enabled=True,threads=1)

    def test_offline_default_and_incremental(self):
        self.assertFalse(self.req('status')['settings']['enabled'])
        self.job('aiRun','error',features=['quality'],id=self.album)
        self.enable()
        self.job('aiRun',features=['quality'],selection=bits(0),id=self.album)
        self.assertEqual(self.req('status')['counts'],(1,0,0,0))
        with patch.object(engine,'pixels',wraps=engine.pixels) as decode:
            self.job('aiRun',features=['quality'],id=self.album)
            self.assertEqual(decode.call_count,1)
        self.assertEqual(set(self.req('search',mode='issues')['rows']),{0,1})
        self.report['groups']=[[0,1]]
        self.assertEqual(len(self.req('search',mode='best')['rows']),1)
        self.assertEqual(len(self.req('search',mode='ranked')['labels']),2)
        self.assertTrue(self.req('details',index=1)['quality'])
        self.req('save',enabled=False)
        with self.assertRaises(ValueError):
            self.req('search',mode='quality')
        self.req('clear')
        self.enable()
        self.assertEqual(self.req('status')['counts'],(0,0,0,0))
        self.assertEqual((self.live/self.camera).read_bytes(),self.phone.files[self.camera])

    def test_pause_then_continue(self):
        self.enable()
        original=engine.pixels
        def once(path):
            self.c.cancel()
            return original(path)
        with patch.object(engine,'pixels',side_effect=once):
            self.job('aiRun','stopped',id=self.album,features=['quality'])
        self.assertEqual(self.req('status')['counts'][0],1)
        self.job('aiRun',id=self.album,features=['quality'])
        self.assertEqual(self.req('status')['counts'][0],2)

    def test_people_corrections_and_ocr(self):
        self.enable()
        a,bvec=np.eye(2,dtype='float32')
        centers={}
        with vision.index(self.c.settings.parent,self.report['_scope']) as db:
            for i,entry in enumerate(self.report['entries']):
                db.execute('INSERT INTO photo(digest,words) VALUES(?,?)',(entry[2],'照片文字'+str(i)))
                vision.add_faces(db,entry[2],[(v,[1,2,3,4],False) for v in ([a,bvec] if i==0 else [a])],centers)
        self.assertEqual(self.req('search',mode='ocr',text='文字1')['rows'],[1])
        details=self.req('details',index=0)
        first,second=details['faces']
        self.assertEqual(self.req('search',mode='people',persons=[first[1],second[1]])['rows'],[0])
        self.req('rename',index=0,face=first[0],name='家人')
        self.assertEqual(self.req('details',index=1)['names'][first[1]],'家人')
        self.req('move',index=0,face=first[0],target=0)
        self.assertEqual(self.req('search',mode='people',persons=[first[1]])['rows'],[1])
        with self.assertRaises(ValueError):
            self.req('move',index=1,face=first[0],target=0)

    def test_model_integrity(self):
        folder=self.c.settings.parent/'models'
        folder.mkdir()
        payload=b'local only'
        spec=[('test.onnx',len(payload),hashlib.sha256(payload).hexdigest(),'https://example.invalid/')]
        with patch.dict(models.MODELS,check=spec),patch.object(models,'transfer',side_effect=lambda u,s,n:s.write(payload)):
            models.install(folder,'check')
            path=models.get(folder,'check')[0]
            path.write_bytes(b'broken')
            with self.assertRaises(ValueError):
                models.get(folder,'check')
            with self.assertRaises(ValueError):
                models.remove(folder,'check')
            path.write_bytes(payload)
            models.remove(folder,'check')
            self.assertFalse(path.exists())

    def test_literal_unicode_separator_in_vocabulary(self):
        vocab=self.c.settings.parent/'vocab.txt'
        vocab.write_text('[PAD]\n[UNK]\n[CLS]\n[SEP]\n\u2028\n宇\n航\n员\n',encoding='utf8')
        tokens=engine.tokens('宇航员',engine.vocabulary(vocab))
        self.assertEqual(tokens['input_ids'][0,:5].tolist(),[2,5,6,7,3])

    def test_scope_and_rules(self):
        self.enable()
        with self.assertRaises(ValueError):
            self.req('save',enabled=True,threads=999)
        with self.assertRaises(ValueError):
            self.c.api(dict(op='vision',action='clear',id='wrong'))
        self.job('aiRun','error',features=['semantic'],id=self.album)
        self.job('aiRun','error',features=['people'],id='wrong')
        self.assertEqual(engine.tokens('红色',dict(zip(['[CLS]','[SEP]','[UNK]','红','色'],range(1,6))))['input_ids'].shape,(1,52))
        self.assertIn('偏暗',engine.quality(np.zeros((40,40,3),np.uint8))['flags'])
