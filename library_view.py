"""Bounded read-only acceleration. No writer, verification or recovery uses a cached plan."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import time

import backup as b
import destinations
import folder_store as fs
import mobile_index as mobile
import previews


class LibraryView:
    """One decoded manifest and its derived UI records, never keyed by mtime alone."""

    def __init__(self, root, volume, payload, key):
        self.key = key
        self.root = root
        self.volume = volume
        try:
            self.state = fs.manifest(payload)
        except (TypeError, KeyError, IndexError, AttributeError, json.JSONDecodeError) as exc:
            raise ValueError('无法识别此位置的备份清单，请核对目录或检查清单是否损坏。') from exc
        self._records = None
        self.studio_keys = None
        self.gallery = None
        self.gallery_key = None

    @staticmethod
    def read(root, volume, previous=None):
        path = fs.safe(fs.INDEX,root)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            data = None
        key = (str(root),volume,hashlib.sha256(data).hexdigest() if data is not None else None)
        if previous is not None and key == previous.key:
            return previous
        return LibraryView(root,volume,data,key)

    def records(self):
        if self._records is None:
            self._records = fs.records(self.root,self.state)
        return self._records

    def check_current(self):
        destinations.check(self.root,self.volume)
        b.check(self.read(self.root,self.volume,self) is self,'备份内容已变化，请刷新。')


# Only the last statistics snapshot is persisted. Protect directory names and file rankings.
# The snapshot is a display aid, never a source of candidates for recovery or deletion.
MAX_BYTES = 8*1024*1024
MAX_AGE = 7*86400


def stats_key(view, device, state):
    return ['stats-1',*view.key,view.state['device'],device,mobile.policy(state)]


def stats_path(settings,root):
    folder=settings.parent
    for name in (fs.LIVE,fs.BIN):
        b.check(not folder.resolve().is_relative_to((root/name).resolve()),'统计快照不能存入原图目录。')
    return fs.safe('statistics.cache',folder)


def load_stats(settings,view,device,state):
    try:
        path=stats_path(settings,view.root)
        if not path.is_file() or path.stat().st_nlink!=1:
            return
        with path.open('rb') as f:
            data=f.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:
            return
        obj=json.loads(previews.protect(data,True))
        if obj['key']!=stats_key(view,device,state) or not 0<=time.time()-obj['saved']<MAX_AGE:
            return
        result=obj['report']
        if not isinstance(result,dict) or not isinstance(result.get('local'),dict):
            return
        return dict(result,cached=True,id=secrets.token_hex(12))
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return


def save_stats(settings,view,device,state,report):
    tmp=None
    try:
        path=stats_path(settings,view.root)
        if path.exists() and (not path.is_file() or path.stat().st_nlink!=1):
            return
        raw=json.dumps(dict(key=stats_key(view,device,state),saved=time.time(),report=report),
                       ensure_ascii=False,separators=(',',':')).encode()
        if len(raw)>MAX_BYTES-4096:
            return
        data=previews.protect(raw)
        path.parent.mkdir(exist_ok=True,parents=True)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(data)
        os.replace(tmp,path)
    except (OSError,ValueError,AttributeError,OverflowError):
        pass
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
