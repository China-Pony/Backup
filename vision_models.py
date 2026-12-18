"""Fixed model sources. Never load a model before checking its published digest."""
import hashlib
import io
from pathlib import Path
import os
import tempfile
import urllib.request
import zipfile

import backup as b
import destinations

CLIP='https://huggingface.co/felixdu/chinese-clip-vit-base-patch16-onnx/resolve/47080d16c631d8416d2e6b155c59f8fd2c322e98/'
BERT='https://huggingface.co/OFA-Sys/chinese-clip-vit-base-patch16/resolve/36e679e65c2a2fead755ae21162091293ad37834/'
ZOO='https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/'
OCR='https://files.pythonhosted.org/packages/b7/ef/0df9a58310895ab357f85df67935af6a8fb98f0965c7476cee6fcb966a7e/rapidocr_onnxruntime-1.2.3-py3-none-any.whl'
MODELS={
    'semantic':[
        ('cn_clip_vision.onnx',345839119,'980020bf226e528a202de26c6a6186df125b74c612b09cfcd797a082e046b628',CLIP),
        ('cn_clip_text.onnx',409585120,'5ddc2d8971b09acda8063048003d18cca9b587f089a1c0a4df7d35624bd0fcea',CLIP),
        ('vocab.txt',109540,'45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c',BERT)],
    'people':[
        ('face_detection_yunet_2023mar.onnx',232589,'8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',ZOO+'face_detection_yunet/'),
        ('face_recognition_sface_2021dec.onnx',38696353,'0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79',ZOO+'face_recognition_sface/')],
    'ocr':[
        ('ch_PP-OCRv3_det_infer.onnx',2432880,'3439588c030faea393a54515f51e983d8e155b19a2e8aba7891934c1cf0de526',OCR),
        ('ch_PP-OCRv3_rec_infer.onnx',10690752,'897a3ededb38fee0dae2c1ccee38241f37df202c9509e3abca02e9217c5ee615',OCR)]
}


def rows(kind):
    b.check(kind in MODELS,'未知模型。')
    return MODELS[kind]


def verify(path,size,digest):
    b.check(not path.is_symlink() and path.is_file() and path.stat().st_nlink==1
            and path.stat().st_size==size,'请先下载完整模型。')
    with path.open('rb') as source:
        b.check(hashlib.file_digest(source,'sha256').hexdigest()==digest,'模型校验失败，请将 .local/models 中的异常文件移出后重新下载。')


def get(folder,kind):
    destinations.check(folder)
    paths=[]
    for name,size,digest,_ in rows(kind):
        verify(folder/name,size,digest)
        paths.append(folder/name)
    return paths


def status(folder):
    destinations.check(folder)
    return {k:dict(size=sum(v[1] for v in parts),ready=all(
        (folder/n).is_file() and not (folder/n).is_symlink() and (folder/n).stat().st_size==s
        for n,s,_,_ in parts)) for k,parts in MODELS.items()}


def transfer(url,stream,size):
    b.notify('phase',label='下载本机分析模型',size=size)
    with urllib.request.urlopen(url,timeout=90) as response:
        done=0
        while chunk:=response.read(512*1024):
            done+=len(chunk)
            b.check(done<=size,'模型超出预期大小。')
            stream.write(chunk)
            b.notify('bytes',count=done)
        b.check(done==size,'模型下载不完整。')


def install(folder,kind):
    parts=rows(kind)
    destinations.check(folder)
    folder.mkdir(exist_ok=True,parents=True)
    destinations.check(folder)
    archive=None
    for name,size,digest,base in parts:
        path=folder/name
        if path.exists():
            verify(path,size,digest)
            continue
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as stream:
            tmp=Path(stream.name)
        try:
            with tmp.open('wb') as stream:
                if base==OCR:
                    if archive is None:
                        buf=io.BytesIO()
                        transfer(OCR,buf,12326259)
                        b.check(hashlib.sha256(buf.getbuffer()).hexdigest()=='c707d3a6eb72d13119afe9602d3cc36d8b2a4a4d74e9575cf1b0e67ed6a27819','文字模型下载校验失败。')
                        archive=zipfile.ZipFile(buf)
                    stream.write(archive.read('rapidocr_onnxruntime/models/'+name))
                else:
                    transfer(base+name,stream,size)
            verify(tmp,size,digest)
            destinations.check(folder)
            b.check(not os.path.lexists(path),'模型路径已占用。')
            tmp.rename(path)
        finally:
            tmp.unlink(missing_ok=True)
    return '已下载并校验模型。'


def remove(folder,kind):
    destinations.check(folder)
    for name,size,digest,_ in rows(kind):
        path=folder/name
        if path.exists():
            verify(path,size,digest)
            path.unlink()
