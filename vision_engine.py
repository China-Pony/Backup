"""CPU photo analysis. Optional DirectML acceleration for ONNX inference."""
import re
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image,ImageOps

import backup as b
import gallery
import vision_models as models


def session(path,threads,gpu):
    options=ort.SessionOptions()
    options.intra_op_num_threads=threads
    options.inter_op_num_threads=1
    options.enable_mem_pattern=False
    options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    providers=['CPUExecutionProvider']
    if gpu:
        providers.insert(0,'DmlExecutionProvider')
    s=ort.InferenceSession(str(path),sess_options=options,providers=providers)
    b.check(not gpu or s.get_providers()[0]=='DmlExecutionProvider','DirectML 不可用，请切回 CPU。')
    return s


def pixels(path):
    with gallery.decoders, gallery.open_pixels(path) as im:
        b.check(im.width*im.height<=85000000,'照片尺寸过大。')
        im.thumbnail((1600,1600))
        rgb=ImageOps.exif_transpose(im).convert('RGB')
        return cv2.cvtColor(np.asarray(rgb),cv2.COLOR_RGB2BGR)


def normalize(vec):
    a=vec.reshape(-1).astype('float32')
    return a/max(1e-9,float(np.linalg.norm(a)))


def tokens(query,vocab):
    ids=[]
    for word in re.findall(r'[a-z0-9]+|[^\s]',query.lower()):
        group=[]
        while word:
            for n in range(len(word),0,-1):
                piece=('##' if group else '')+word[:n]
                if piece in vocab:
                    group.append(vocab[piece])
                    word=word[n:]
                    break
            else:
                group=[vocab['[UNK]']]
                break
        ids.extend(group)
    seq=[vocab['[CLS]'],*ids[:50],vocab['[SEP]']]
    x=np.array([seq+[0]*(52-len(seq))],dtype=np.int64)
    return dict(input_ids=x,attention_mask=(x!=0).astype(np.int64))


def vocabulary(path):
    # U+2028 is itself a vocabulary token. splitlines() shifts every later id.
    return {w:i for i,w in enumerate(path.read_text(encoding='utf8').split('\n'))}


def query(folder,text,threads,gpu):
    _,model,vocab=models.get(folder,'semantic')
    words=vocabulary(vocab)
    return normalize(session(model,threads,gpu).run(None,tokens(text,words))[0])


def embed(model,image):
    rgb=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
    x=np.array(ImageOps.fit(rgb,(224,224),method=Image.Resampling.BICUBIC),dtype=np.float32)/255.
    x=(x-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711]
    return normalize(model.run(None,{'pixel_values':x.transpose(2,0,1)[None].astype('float32')})[0])


def quality(image):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    h,w=gray.shape
    if max(w,h)>800:
        gray=cv2.resize(gray,(max(1,round(w*800/max(h,w))),max(1,round(h*800/max(h,w)))),interpolation=cv2.INTER_AREA)
    sharp=cv2.Laplacian(gray,cv2.CV_32F).var()
    dark,light=(gray<18).mean(),(gray>242).mean()
    flags=[]
    if sharp<35:
        flags.append('疑似模糊')
    if dark>.52:
        flags.append('偏暗')
    if light>.52:
        flags.append('偏亮')
    score=round(70*min(1,np.log1p(float(sharp))/7)+30*(1-max(dark,light)))
    return dict(score=score,flags=flags)


def ocr(det,rec,image):
    h,w=image.shape[:2]
    scale=min(1.,960/max(h,w))
    dw,dh=[max(32,round(x*scale/32)*32) for x in (w,h)]
    x=cv2.resize(image,(dw,dh)).astype(np.float32)/255
    x=(x-[.485,.456,.406])/[.229,.224,.225]
    prob=det.run(None,{'x':x.transpose(2,0,1)[None].astype('float32')})[0][0,0]
    contours,_=cv2.findContours((prob>.3).astype(np.uint8),cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    words=['']+rec.get_modelmeta().custom_metadata_map['character'].split('\n')+[' ']
    lines=[]
    for c in sorted(contours,key=cv2.contourArea,reverse=True)[:180]:
        a,y,width,height=cv2.boundingRect(c)
        if min(width,height)<3 or prob[y:y+height,a:a+width].mean()<.35:
            continue
        margin=min(width,height)*.53
        patch=image[max(0,int((y-margin)*h/dh)):int((y+height+margin)*h/dh),
                    max(0,int((a-margin)*w/dw)):int((a+width+margin)*w/dw)]
        if not patch.size:
            continue
        ph,pw=patch.shape[:2]
        nw=max(8,min(960,round(pw*48/ph)))
        crop=np.zeros((48,max(320,nw),3),dtype=np.float32)
        crop[:,:nw,:]=cv2.resize(patch,(nw,48)).astype(np.float32)/127.5-1
        out=rec.run(None,{'x':crop.transpose(2,0,1)[None]})[0][0]
        last=0
        letters=[]
        for row in out:
            idx=int(row.argmax())
            if idx and idx!=last and idx<len(words) and row[idx]>.45:
                letters.append(words[idx])
            last=idx
        if letters:
            lines.append((y,a,''.join(letters)))
    return '\n'.join(t for _,_,t in sorted(lines))[:16000]


class Faces:
    def __init__(self,det,rec):
        self.det=cv2.FaceDetectorYN.create('onnx',np.frombuffer(det.read_bytes(),np.uint8),[], (320,320),.82,.3,100)
        self.rec=cv2.FaceRecognizerSF.create('onnx',np.frombuffer(rec.read_bytes(),np.uint8),[])
        xml=(Path(cv2.data.haarcascades)/'haarcascade_eye_tree_eyeglasses.xml').read_text('utf8')
        reader=cv2.FileStorage(xml,cv2.FILE_STORAGE_MEMORY|cv2.FILE_STORAGE_READ)
        self.eyes=cv2.CascadeClassifier()
        self.eyes.read(reader.getFirstTopLevelNode())
        reader.release()
        b.check(not self.eyes.empty(),'缺少眼部检测组件。')

    def detect(self,image):
        h,w=image.shape[:2]
        self.det.setInputSize((w,h))
        _,faces=self.det.detect(image)
        if faces is None:
            return
        for face in sorted(faces,key=lambda f:f[0])[:40]:
            aligned=self.rec.alignCrop(image,face)
            gray=cv2.cvtColor(aligned,cv2.COLOR_BGR2GRAY)
            eyes=self.eyes.detectMultiScale(gray[18:72],1.1,4,minSize=(12,12))
            suspect=len(eyes)==0 and face[2]>70
            yield normalize(self.rec.feature(aligned)),[round(float(x)) for x in face[:4]],bool(suspect)


class Engine:
    def __init__(self,folder,features,threads,gpu):
        cv2.setNumThreads(threads)
        self.features=features
        if 'semantic' in features:
            self.model=session(models.get(folder,'semantic')[0],threads,gpu)
        if 'ocr' in features:
            self.ocr=[session(p,threads,gpu) for p in models.get(folder,'ocr')]
        if 'people' in features:
            self.faces=Faces(*models.get(folder,'people'))
