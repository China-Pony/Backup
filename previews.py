"""Disposable preview cache, isolated from backup state and integrity checks."""
import base64
from contextlib import closing, contextmanager
import ctypes
import hashlib
import io
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import time

import backup as b
import destinations
import virtual_albums

class Blob(ctypes.Structure):
    _fields_=[('length',ctypes.c_uint32),('data',ctypes.c_void_p)]


def protect(payload, decrypt=False):
    source=Blob(len(payload),ctypes.cast(ctypes.c_char_p(payload),ctypes.c_void_p))
    target=Blob()
    crypt=ctypes.windll.crypt32
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    b.check(fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)),
            '当前 Windows 用户无法加解密缓存。')
    try:
        return ctypes.string_at(target.data,target.length)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(target.data))


def key(scope,entry,edge):
    return hashlib.sha256(f'{scope}|{entry[2]}|{edge}'.encode()).hexdigest()


class Cache:
    def __init__(self,settings,pref):
        self.lock=threading.RLock()
        self.default=str(settings.parent/'previews')
        self.config=pref.get('previews') or dict(enabled=False,encrypted=True,folder=self.default,limit=1024)
        self.warning=''

    @contextmanager
    def connect(self,config,create=False):
        folder=destinations.parse(config['folder'])
        destinations.check(folder,config['volume'])
        path=folder/'Backup-previews-v1.sqlite3'
        if create:
            folder.mkdir(parents=True,exist_ok=True)
            destinations.check(folder,config['volume'])
        for suffix in ('','-journal','-shm','-wal'):
            file=Path(str(path)+suffix)
            b.check(not file.is_symlink() and not file.is_junction() and
                    (not file.exists() or file.is_file() and file.stat().st_nlink==1),'缓存文件路径不安全。')
        if create:
            with path.open('xb'):
                pass
        else:
            b.check(path.is_file(),'缓存不可用，请检查原磁盘和缓存目录。')
        try:
            with closing(sqlite3.connect(path,timeout=3)) as db, db:
                db.execute('PRAGMA trusted_schema=OFF')
                db.execute('PRAGMA secure_delete=ON')
                if create:
                    db.executescript('''PRAGMA auto_vacuum=FULL;
                        CREATE TABLE owner(id TEXT);
                        CREATE TABLE thumb(id TEXT PRIMARY KEY,edge INTEGER,seen INTEGER,bytes INTEGER,payload BLOB);
                        CREATE INDEX lru ON thumb(seen);
                        CREATE TABLE usage(total INTEGER);
                        INSERT INTO usage VALUES(0);
                        CREATE TRIGGER plus AFTER INSERT ON thumb BEGIN UPDATE usage SET total=total+NEW.bytes; END;
                        CREATE TRIGGER minus AFTER DELETE ON thumb BEGIN UPDATE usage SET total=total-OLD.bytes; END;''')
                    db.execute('INSERT INTO owner VALUES(?)',(config['token'],))
                b.check(db.execute('SELECT id FROM owner').fetchone()==(config['token'],),'缓存标识不匹配。')
                yield db
        except sqlite3.Error as exc:
            raise ValueError('缓存不可用，请选择独立的本地目录。') from exc

    @staticmethod
    def trim(db,limit):
        while db.execute('SELECT total FROM usage').fetchone()[0]>limit*1024**2:
            deleted=db.execute('DELETE FROM thumb WHERE id IN (SELECT id FROM thumb ORDER BY seen LIMIT 16)')
            if not deleted.rowcount:
                raise ValueError('缓存统计异常。')

    def settings(self,data,persist):
        with self.lock:
            op=data.get('action')
            old=self.config
            cfg=old.copy()
            count=used=0
            if op=='save':
                limit=data.get('limit')
                b.check(type(limit)==int and 16<=limit<=32768,'缓存容量需为 16 到 32768 MiB。')
                cfg.update(enabled=data.get('enabled') is True,limit=limit,autoWarm=data.get('autoWarm') is True)
                if cfg['enabled']:
                    folder=destinations.parse(data.get('folder') or self.default)
                    vol=destinations.volume(folder)
                    b.check(not vol.startswith('nas-'),'缓存请使用本地硬盘。')
                    virtual_albums.destination(folder,vol)
                    cfg.update(folder=str(folder),volume=vol,encrypted=data.get('encrypted') is True)
                    create='token' not in old or old['folder']!=str(folder)
                    prior_encryption=old['encrypted']
                    if create:
                        holders=dict(old.get('locations',{}))
                        name=vol+'|'+str(folder).casefold()
                        if 'token' in old:
                            holders[old['volume']+'|'+old['folder'].casefold()]=(old['token'],old['encrypted'])
                        cfg['locations']=holders
                        if name in holders and (folder/'Backup-previews-v1.sqlite3').exists():
                            create=False
                            cfg['token'],prior_encryption=holders[name]
                        else:
                            cfg['token']=secrets.token_hex(24)
                    with self.connect(cfg,create) as db:
                        if cfg['encrypted']!=prior_encryption:
                            b.check(not db.execute('SELECT 1 FROM thumb LIMIT 1').fetchone(),'切换加密方式前请清空旧缓存。')
                        self.trim(db,limit)
                persist(previews=cfg)
                self.config=cfg
                self.warning=''
            if 'token' in cfg:
                try:
                    with self.connect(cfg) as db:
                        if op=='optimize':
                            for k,blob in db.execute('select id,payload from thumb'):
                                try:
                                    self.decode(blob)
                                except (ValueError,OSError):
                                    db.execute('delete from thumb where id=?',(k,))
                            db.commit()
                            db.execute('pragma optimize')
                            db.execute('vacuum')
                            self.warning=''
                        if op=='clear':
                            db.execute('DELETE FROM thumb')
                            self.warning=''
                        if op=='browse':
                            b.check(cfg['enabled'],'请先启用缓存。')
                            page=data.get('page')
                            b.check(type(page)==int and 0<=page<=100000,'页码无效。')
                            rows=db.execute('SELECT payload,edge FROM thumb WHERE edge<=360 ORDER BY seen DESC LIMIT 25 OFFSET ?',(24*page,)).fetchall()
                            return dict(more=len(rows)>24,items=[self.decode(row[0]) for row in rows[:24]])
                        count,used=db.execute('SELECT count(*),coalesce(sum(bytes),0) FROM thumb').fetchone()
                except (ValueError,OSError) as exc:
                    if op not in ('info','save'):
                        raise
                    self.warning=str(exc)
            return dict(count=count,used=used,warning=self.warning,autoWarm=cfg.get('autoWarm',False),**{k:cfg[k] for k in ('folder','limit','enabled','encrypted')})

    def decode(self,blob,*,binary=False):
        raw=protect(blob,True) if self.config['encrypted'] else blob
        b.check(hashlib.sha256(raw[32:]).digest()==raw[:32],'缓存校验失败，已跳过。')
        return raw[32:] if binary else base64.b64encode(raw[32:]).decode()

    def get(self,k,*,binary=False):
        with self.lock:
            if self.config['enabled']:
                try:
                    with self.connect(self.config) as db:
                        row=db.execute('SELECT payload FROM thumb WHERE id=?',(k,)).fetchone()
                        if row:
                            result=self.decode(row[0],binary=binary)
                            db.execute('UPDATE thumb SET seen=? WHERE id=?',(time.time_ns(),k))
                            return result
                except (OSError,ValueError) as exc:
                    self.warning=str(exc)
        return None

    def put(self,k,edge,raw,config):
        with self.lock:
            if config is not self.config or not config['enabled']:
                return
            try:
                with self.connect(config) as db:
                    raw=hashlib.sha256(raw).digest()+raw
                    blob=protect(raw) if config['encrypted'] else raw
                    db.execute('INSERT OR IGNORE INTO thumb VALUES(?,?,?,?,?)',(k,edge,time.time_ns(),len(blob),blob))
                    self.trim(db,config['limit'])
            except (OSError,ValueError) as exc:
                self.warning=str(exc)

    def hits(self, requests):
        """Resolve a whole viewport in one transaction. Validate each payload."""
        with self.lock:
            if not self.config['enabled']:
                return {}
            result={}
            try:
                with self.connect(self.config) as db:
                    now=time.time_ns()
                    touch=[]
                    for index,keys in requests:
                        for k in keys:
                            row=db.execute('select payload,seen from thumb where id=?',(k,)).fetchone()
                            if not row:
                                continue
                            try:
                                result[index]=self.decode(row[0])
                            except (ValueError,OSError):
                                self.warning='预览校验失败，请在预览设置中清理损坏缓存。'
                                continue
                            if now-row[1]>60_000_000_000:
                                touch.append((now,k))
                            break
                    db.executemany('update thumb set seen=? where id=?',touch)
            except (OSError,ValueError) as exc:
                self.warning=str(exc)
            return result

    def fill(self, pending, config):
        """Commit one background batch without evicting the previous checkpoint."""
        with self.lock:
            b.check(self.config is config and config['enabled'],'缓存设置已更改。')
            with self.connect(config) as db:
                remaining=config['limit']*1024**2-db.execute('select total from usage').fetchone()[0]
                inserted=0
                for k,edge,data in pending:
                    if db.execute('select 1 from thumb where id=?',(k,)).fetchone():
                        continue
                    blob=hashlib.sha256(data).digest()+data
                    if config['encrypted']:
                        blob=protect(blob)
                    if len(blob)>remaining:
                        return inserted,True
                    db.execute('INSERT INTO thumb VALUES(?,?,?,?,?)',(k,edge,time.time_ns(),len(blob),blob))
                    inserted+=1
                    remaining-=len(blob)
                return inserted,False

    def cover(self,k,encoded):
        from PIL import Image
        raw=base64.b64decode(encoded,validate=True)
        b.check(len(raw)<=256*1024,'封面过大。')
        with Image.open(io.BytesIO(raw),formats=['JPEG']) as im:
            b.check(max(im.size)<=360,'封面尺寸无效。')
            out=io.BytesIO()
            im.convert('RGB').save(out,'JPEG',quality=80)
        self.put(k,360,out.getvalue(),self.config)
        return {}
