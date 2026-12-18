"""Versioned encrypted secondary copies. No in-place decryption or pruning."""
from contextlib import contextmanager
from datetime import datetime
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time

import backup as b
import destinations
import folder_store as fs
import migration
import resume

try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
except ImportError:
    AESGCM=None

HEADER='vault-v1'
BLOCK=1024**2
PATTERN=r'\d{8}-\d{6}-[0-9a-f]{16}\.snapshot'


def directory(raw):
    path=destinations.backup_root(destinations.parse(raw),fs.LIVE,fs.BIN,encrypted=True)
    b.check(path!=b.ROOT and path not in b.ROOT.parents and b.ROOT not in path.parents
            and path!=Path(path.anchor),'请使用与普通备份互不包含的专用加密目录。')
    return path


def history(folder):
    return sorted((p.name for p in folder.iterdir() if re.fullmatch(PATTERN,p.name)),reverse=True)


def mac(key,data):
    return hmac.digest(key,data,'sha256')


@contextmanager
def staged(target):
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as out:
        tmp=Path(out.name)
        try:
            yield out
            out.flush()
            os.fsync(out.fileno())
            out.close()
            b.check(not target.exists(),'加密目录存在同名文件。')
            tmp.rename(target)
        finally:
            out.close()
            tmp.unlink(missing_ok=True)


def unlock(folder,password,create):
    b.check(AESGCM is not None,'请先安装 cryptography，或使用官方发行包。')
    b.check(isinstance(password,str) and 12<=len(password)<=512,'请使用 12 至 512 个字符的独立密码。')
    header=fs.safe(HEADER,folder)
    exists=header.exists()
    if exists:
        b.check(resume.regular(header)==48,'加密目录头损坏。')
        raw=header.read_bytes()
        salt=raw[:16]
    else:
        b.check(create and all(p.name=='.backup.lock' for p in folder.iterdir()),'请指定空目录或已有的加密目录。')
        salt=secrets.token_bytes(16)
    key=Scrypt(salt=salt,length=32,n=2**16,r=8,p=1).derive(password.encode())
    verifier=mac(key,b'Backup vault v1')
    if exists:
        b.check(hmac.compare_digest(raw[16:],verifier),'密码错误或加密目录损坏。')
    else:
        with staged(header) as f:
            f.write(salt+verifier)
            f.flush()
            os.fsync(f.fileno())
            b.check(Path(f.name).read_bytes()==salt+verifier,'加密目录头回读失败。')
    return key


def crypt(key,label,salt):
    return AESGCM(mac(key,b'v1:'+label.encode('ascii')+salt))


def encrypt(key,label,source,target):
    # Independent random subkey per write. An authenticated empty frame marks EOF.
    salt=secrets.token_bytes(32)
    cipher=crypt(key,label,salt)
    digest=hashlib.sha256()
    target.write(salt)
    i=0
    while True:
        b.notify('checkpoint')
        data=source.read(BLOCK)
        digest.update(data)
        target.write(cipher.encrypt(i.to_bytes(12,'big'),data,None))
        if len(data)<BLOCK:
            if data:
                target.write(cipher.encrypt((i+1).to_bytes(12,'big'),b'',None))
            break
        i+=1
    return digest.hexdigest()


def decrypt(key,label,path,size,out=None):
    b.check(type(size)==int and size>=0 and resume.regular(path)==32+size+16*((size+BLOCK-1)//BLOCK+1),
            '密文长度异常。')
    digest=hashlib.sha256()
    with path.open('rb') as source:
        cipher=crypt(key,label,source.read(32))
        i=0
        while True:
            b.notify('checkpoint')
            n=min(BLOCK,size)
            try:
                data=cipher.decrypt(i.to_bytes(12,'big'),source.read(n+16),None)
            except InvalidTag as exc:
                raise ValueError('密文校验未通过，已停止。') from exc
            b.check(len(data)==n,'密文分块长度异常。')
            if not n:
                break
            if out is not None:
                out.write(data)
            digest.update(data)
            size-=n
            i+=1
    return digest.hexdigest()


def object_path(folder,key,digest):
    name=mac(key,b'object:'+bytes.fromhex(digest)).hex()+'.blob'
    return fs.safe(name,folder)


def manifest(folder,key,tag):
    b.check(isinstance(tag,str) and re.fullmatch(PATTERN,tag),'请选择有效的加密快照。')
    path=fs.safe(tag,folder)
    n=resume.regular(path)-48
    b.check(0<n<256*1024**2,'加密清单大小异常。')
    size=n-16*((n+BLOCK+15)//(BLOCK+16))
    out=io.BytesIO()
    decrypt(key,tag,path,size,out)
    return json.loads(out.getvalue())


def save(folder,key,sourceVolume,volume):
    state=fs.load()
    files=state['files']
    b.check(files,'当前目录没有已备份的原图。')
    done=added=0
    b.notify('phase',label='加密并回读副本',size=sum(e[0] for e in files.values()))
    for name,(size,_,digest,_,_) in files.items():
        path=object_path(folder,key,digest)
        if not path.exists():
            with fs.live(name).open('rb') as src, staged(path) as out:
                b.check(encrypt(key,path.name,src,out)==digest,'当前原图与历史摘要不符。')
                out.flush()
                os.fsync(out.fileno())
                b.check(decrypt(key,path.name,Path(out.name),size)==digest,'加密副本回读失败。')
                destinations.check(folder,volume)
            added+=1
        else:
            b.check(decrypt(key,path.name,path,size)==digest,'加密副本摘要不符。')
        done+=size
        b.notify('bytes',count=done)
    destinations.check(b.ROOT,sourceVolume)
    destinations.check(folder,volume)
    b.check(fs.load()['revision']==state['revision'],'索引已改变。')
    tag=datetime.now().strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(8)+'.snapshot'
    raw=resume.encode(dict(files=files,device=state['device'],directories=state['directories']))
    b.check(len(raw)<255*1024**2,'加密清单过大。')
    with staged(fs.safe(tag,folder)) as out:
        encrypt(key,tag,io.BytesIO(raw),out)
        out.flush()
        os.fsync(out.fileno())
        b.check(decrypt(key,tag,Path(out.name),len(raw))==hashlib.sha256(raw).hexdigest(),'快照回读失败。')
    return f'已核验 {len(files)} 项，新增 {added} 个密文文件。',None


def recover(folder,key,tag,base,sourceVolume,volume):
    data=manifest(folder,key,tag)
    files=data['files']
    b.notify('phase',label='逐项验证加密副本',size=sum(e[0] for e in files.values()))
    done=0
    if base:
        for name in data['directories']:
            fs.safe(name,base).mkdir(parents=True,exist_ok=True)
    for name,(size,_,digest,stamp,_) in files.items():
        fs.validate(name)
        path=object_path(folder,key,digest)
        if base:
            dest=fs.safe(name,base)
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open('xb') as out:
                actual=decrypt(key,path.name,path,size,out)
                out.flush()
                os.fsync(out.fileno())
            b.check(actual==fs.file_hash(dest),'恢复回读失败。')
            os.utime(dest,ns=(time.time_ns(),stamp))
        else:
            actual=decrypt(key,path.name,path,size)
        b.check(actual==digest,'原图摘要不匹配。')
        done+=size
        b.notify('bytes',count=done)
    destinations.check(folder,volume)
    destinations.check(b.ROOT,sourceVolume)
    return len(files)


def execute(kind,params,sourceVolume):
    destinations.plain_target(b.ROOT)
    folder=directory(params['path'])
    volume=destinations.check(folder,params['volume'])
    save_mode=kind=='vaultSave'
    if save_mode:
        folder.mkdir(exist_ok=True,parents=True)
    b.check(folder.is_dir(),'找不到加密目录。')
    b.ROOT.mkdir(exist_ok=True,parents=True)
    with resume.exclusive(b.ROOT),resume.exclusive(folder),resume.stay_awake():
        b.check(not fs.safe(fs.JOURNAL).exists() and not fs.safe(migration.MARK).exists(),'请先完成未结束的操作。')
        key=unlock(folder,params.pop('password'),save_mode)
        if save_mode:
            return save(folder,key,sourceVolume,volume)
        tag=params['snapshot']
        if kind=='vaultCheck':
            count=recover(folder,key,tag,None,sourceVolume,volume)
            return f'已核验 {count} 项。',None
        base=fs.safe('已恢复文件')
        base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destinations.native(base),prefix='.pending-') as tmp:
            count=recover(folder,key,tag,Path(tmp),sourceVolume,volume)
            target=base/('vault-'+secrets.token_hex(10))
            Path(tmp).rename(target)
            return f'已另存 {count} 项到 {target}。',target
