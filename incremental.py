"""Disposable per-library catalog and conservative, opt-in MediaStore import."""
import ctypes
import os
import sqlite3
import time
import re
import shlex
import subprocess
from contextlib import closing
import backup as b
import folder_store as fs
import destinations as ds
import mobile_index as mobile
import policies

ERRORS=(OSError,ValueError,sqlite3.Error,subprocess.SubprocessError,OverflowError,TypeError)


def scope(settings,volume,device,state):
    token=mobile.key([str(b.ROOT),volume,device,mobile.policy(state)])
    return settings.parent/'scan-v1'/(token+'.sqlite3')


def guard_database(path,home):
    ds.check(home)
    b.check(not home.is_relative_to(b.ROOT) and
            not any((parent/marker).exists() for parent in (home,*home.parents)
                    for marker in (fs.INDEX,fs.JOURNAL,'.replica-id.json','vault-v1')),
            '索引目录与备份重叠。')
    for suffix in ('','-journal','-wal','-shm'):
        file=fs.safe(path.relative_to(home).as_posix()+suffix,home)
        b.check(not file.exists() or file.is_file() and file.stat().st_nlink==1,'索引文件路径异常。')


def validate(path):
    guard_database(path,path.parent.parent)


def record(path,state,stamp,previous=None,changed=None,measurement=None):
    validate(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path,timeout=1)) as db,db:
        db.execute('pragma trusted_schema=off')
        db.execute('create table if not exists anchor (id integer primary key, revision text, stamp real)')
        db.execute('create table if not exists known (name text primary key, bytes integer, modified text, sha text) without rowid')
        db.execute('begin immediate')
        baseline=db.execute('select revision from anchor where id=1').fetchone()
        if changed is not None and previous and baseline==(previous,):
            for name in changed:
                v=state['files'].get(name)
                if v:
                    db.execute('insert or replace into known values(?,?,?,?)',(name,v[0],str(v[1]),v[2]))
                else:
                    db.execute('delete from known where name=?',(name,))
        elif baseline!=(state['revision'],):
            db.execute('create temp table current as select * from known limit 0')
            db.executemany('insert into current values(?,?,?,?)',
                           ((n,v[0],str(v[1]),v[2]) for n,v in state['files'].items()))
            db.execute('delete from known where name not in (select name from current)')
            db.execute('insert or replace into known select * from current except select * from known')
        db.execute('insert or replace into anchor values(1,?,?)',(state['revision'],stamp))
        if measurement is not None:
            db.execute('create table if not exists sample (id integer primary key, items integer, seconds real)')
            db.execute('insert or replace into sample values(1,?,?)',measurement)
        db.execute('pragma optimize')


class StandardRequired(ValueError):
    """Only these reasons are safe to expose in a fallback notice."""


def prefer_standard(path,state):
    """A fast directory walk can cost less than a single MediaStore round trip."""
    validate(path)
    if not path.is_file():
        return '尚无此手机、位置和范围的扫描基线'
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('pragma trusted_schema=off')
        if db.execute("select 1 from sqlite_master where type='table' and name='sample'").fetchone():
            row=db.execute('select items,seconds from sample where id=1').fetchone()
            if row:
                count,seconds=row
                if 0<=seconds<0.75 or (count<=512 and 0<=seconds<1.3):
                    return f'上次枚举 {count} 项仅用 {seconds:.2f} 秒，直接扫描预计更快'
                return ''
    # A 3.7–3.10 baseline has no measured duration.
    if len(state['files'])<=512:
        return '已有文件较少，先测量完整目录的扫描时间'
    return ''


def recent(path,state,now):
    validate(path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('pragma trusted_schema=off')
        row=db.execute('select revision,stamp from anchor where id=1').fetchone()
        if not row or row[0]!=state['revision']:
            raise StandardRequired('备份清单与快速索引不一致')
        if not 0<=now-row[1]<604800:
            raise StandardRequired('上次标准扫描已超过 7 天或时间有变化')
        return int(row[1])


def hints(since,roots):
    clock=int(b.tool(b.shell('date +%s'),timeout=8).strip())
    b.check(abs(clock-time.time())<600,'手机时间差异过大')
    floor=since-86400
    cmd=('content query --uri content://media/external_primary/file --projection _data '
         f'--where "(media_type=1 OR media_type=3) AND is_pending=0 AND is_trashed=0 '
         f'AND (date_added>={floor} OR date_modified>={floor})"')
    output=b.tool(b.shell(cmd),timeout=40).decode().splitlines()
    if output==['No result found.'] or not output:
        raise StandardRequired('媒体库没有返回近期文件')
    if len(output)>3000:
        raise StandardRequired('近期候选超过 3,000 项')
    names=set()
    for i,line in enumerate(output):
        m=re.fullmatch(r'Row: (\d+) _data=/(?:storage/emulated/0|sdcard)/(.+)',line)
        b.check(m and int(m[1])==i and b.valid_folder(m[2]),'媒体库结果不完整')
        name=m[2]
        if mobile.media(name) and any(b.covers(root,name) for root in roots):
            fs.validate(name)
            names.add(name)
    if not names:
        raise StandardRequired('所选范围没有可核对的近期媒体')
    return sorted(names)


def inspect(names):
    rows=b.Inventory()
    for i in range(0,len(names),64):
        b.notify('checkpoint')
        part=names[i:i+64]
        args=' '.join(shlex.quote('./'+n) for n in part)
        b.check(len(args.encode())<24000,'路径批次过长')
        cmd=('cd /sdcard || exit 1; set -- '+args+
             r"""; for f do p=$f; while [ "$p" != . ]; do [ ! -L "$p" ] || exit 2; p=${p%/*}; done; done; """
             r"""toybox find "$@" -maxdepth 0 -type f -printf '%s %T@ ' -print0""")
        raw=b.binary_result(cmd,b'').split(b'\0')
        b.check(raw.pop()==b'' and len(raw)==len(part),'无法确认近期文件')
        for item,n in zip(raw,part):
            size,stamp,path=item.decode().split(' ',2)
            b.check(path=='./'+n and size.isdigit() and re.fullmatch(r'-?\d+(?:\.\d+)?',stamp),'媒体属性不完整')
            rows.append([n,int(size),stamp])
    rows.directories=fs.parents(names)
    return rows


def narrow(settings,view,device,state,*,adaptive=False):
    if state['mode']!='append' or state['allFiles']:
        raise StandardRequired('当前策略需要完整扫描')
    if view.state['device']!=device:
        raise StandardRequired('此手机尚无匹配的备份')
    if not b.features().get('media') or not b.features().get('scan'):
        raise StandardRequired('手机不支持快速媒体查询')
    if any(b.ROOT.glob('.resume-*/progress.json')):
        raise StandardRequired('检测到传输断点，需核对完整目录')
    path=scope(settings,view.volume,device,state)
    if adaptive:
        reason=prefer_standard(path,view.state)
        if reason:
            raise StandardRequired(reason)
    if not path.is_file():
        raise StandardRequired('尚无此手机、位置和范围的扫描基线')
    since=recent(path,view.state,time.time())
    rows=inspect(hints(since,b.normalize_roots(state['roots'])))
    b.check(b.connect()==device,'手机已改变')
    view.check_current()
    for name,size,stamp in rows:
        old=view.state['files'].get(name)
        if old and old[:2]!=[size,stamp]:
            raise StandardRequired('近期媒体存在同名更新')
    return policies.filtered(rows,state['rules']),since


class Watch:
    """Advisory Windows notifications only while a quick preview is awaiting approval."""
    def __init__(self,root):
        self.handle=None
        if os.name=='nt':
            k=ctypes.WinDLL('kernel32')
            fn=k.FindFirstChangeNotificationW
            fn.restype=ctypes.c_void_p
            fn.argtypes=(ctypes.c_wchar_p,ctypes.c_int,ctypes.c_ulong)
            h=fn(str(root),1,0x1f)
            if h and h!=ctypes.c_void_p(-1).value:
                self.handle=ctypes.c_void_p(h)
                self.kernel=k

    def changed(self):
        return self.handle is not None and self.kernel.WaitForSingleObject(self.handle,0)!=258

    def close(self):
        if self.handle is not None:
            self.kernel.FindCloseChangeNotification(self.handle)
            self.handle=None

    __del__=close


def track(plan):
    return sum(plan.local.get(n)!=[v[0],v[3]] for n,v in plan.state['files'].items())
