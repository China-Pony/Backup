"""A read-only comparison and an independently authorized restore to the original phone."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import time

import backup as b
import destinations
import folder_store as fs
import insights
import migration
import mobile_index
import resume
import studio
import versions
from adb_stream import Disconnected

RESERVE = 256 * 1024**2
TTL = 15 * 60
MAX_BATCH = 2000
READY = ('missing','elsewhere','trash')
EXTRA = {'xmp','aae','thm','lrv','srt'}


def supported(name,checked=None):
    """Only ordinary, visible media files in primary shared storage."""
    fs.validate(name,checked)
    parts=name.casefold().split('/')
    return (mobile_index.visible(name) and
            (parts[0]!='android' or len(parts)>2 and parts[1]=='media') and
            not any(p in ('lost.dir','trash','recyclebin') for p in parts[:-1]) and
            bool(parts[-1].rpartition('.')[0]) and parts[-1].rpartition('.')[2] in b.MEDIA|EXTRA)


def clean_state(view=None):
    b.check(not fs.safe(fs.JOURNAL).exists() and not fs.safe(migration.MARK).exists()
            and not any(b.ROOT.glob('.resume-*/progress.json')),
            '请先完成电脑备份的中断恢复或续传。')
    # Only the read-only discovery phase passes an index whose bytes have
    # just been checked. Preflight and publication always use a fresh load.
    state=view.state if view is not None else fs.load()
    b.check(state.get('device'),'请打开已有文件夹备份的根目录。旧 TAR 可在查找与恢复中另存。')
    return state


def sources(state):
    rows={}
    checked=set()
    for name,(size,stamp,digest,modified,_) in state['files'].items():
        if supported(name,checked):
            rows[name]=dict(name=name,size=size,stamp=str(stamp),sha=digest,tag='',modified=modified)
    # Only the latest tracked mirror removal is an eligible historical original.
    # Do not revive overwritten, uncommitted, repaired or unindexed versions.
    for key,meta in sorted(state.get('versions',{}).items(),reverse=True):
        tag,_,name=key.partition('/')
        if (meta.get('kind')!='镜像移除' or not versions.TAG.fullmatch(tag)
                or tag.endswith('-未提交') or name in rows or not supported(name)):
            continue
        path=fs.recycle(tag,name)
        try:
            fp=fs.fingerprint(path)
        except OSError:
            fp=None
        if fp:
            rows[name]=dict(name=name,size=fp[0],modified=fp[1],sha=meta.get('sha'),tag=tag,
                            stamp=str(Decimal(fp[1])/10**9))
    return rows


def original(row):
    name=row['name']
    b.check(supported(name),'只可恢复公开媒体目录中的原件。')
    path=fs.recycle(row['tag'],name) if row['tag'] else fs.live(name)
    b.check(fs.fingerprint(path)==[row['size'],row['modified']],'电脑原件发生变化或已缺失：'+name)
    return path


def timestamp(value):
    try:
        n=Decimal(str(value))
        if n.is_finite() and 0<n<253402300799:
            return int(n*10**9)
    except (InvalidOperation,ValueError,OverflowError):
        pass
    return None


def inventory(sources=None):
    """Check original roots first. Only missing candidates require a move search."""
    tops=b.folders()
    allowed=[x for x in tops if x.casefold()!='android' and mobile_index.visible(x)]
    failed=[]
    if 'Android' in tops:
        try:
            if 'Android/media' in b.folders('Android'):
                allowed.append('Android/media')
        except Disconnected:
            raise
        except (OSError,ValueError):
            failed.append('Android/media')
    items=b.Inventory()
    def collect(group):
        b.notify('checkpoint')
        try:
            batch=b.inventory(group,True)
        except Disconnected:
            raise
        except (ValueError,OSError,UnicodeError):
            if len(group)==1:
                failed.append(group[0])
            else:
                mid=len(group)//2
                collect(group[:mid])
                collect(group[mid:])
            return
        items.extend(batch)
        items.directories.update(batch.directories)
        # A vanished or unreadable root in an otherwise valid batch is ambiguous.
        failed.extend(r for r in group if r!='.' and r not in batch.directories)
    # Keep the top-level listing even when a whole original album disappeared.
    # Include case-only aliases so a moved directory cannot look empty.
    needed={n.partition('/')[0].casefold() for n in sources or () if '/' in n}
    first=[r for r in allowed if sources is None or r.partition('/')[0].casefold() in needed]
    deferred=[r for r in allowed if r not in first]
    items.covered=set()
    items.tops=set(tops)
    def collect_all(roots):
        for i in range(0,len(roots),48):
            group=roots[i:i+48]
            collect(group)
            items.covered.update(r for r in group if r not in failed)
    collect_all(['.'])
    collect_all(first)
    b.check(tops or items,'内部存储未就绪或为空，请解锁原手机并核对共享存储。')
    if deferred:
        # This closure is consumed once, before any result is exposed to the UI.
        items.remaining=lambda:collect_all(deferred)
    return items,failed


def match_moves(candidates,items):
    sizes={r['size'] for r in candidates}
    pool=[r for r in items if r[1] in sizes and Path(r[0]).suffix.lower()[1:] in b.MEDIA|EXTRA]
    found={}
    unknown=set()
    if not pool:
        return found,unknown
    b.notify('phase',label='按大小筛选后核对可能改名或移动的原件',size=sum(r[1] for r in pool))
    done=0
    for offset in range(0,len(pool),64):
        part=pool[offset:offset+64]
        b.notify('checkpoint')
        try:
            hashes=b.original_hashes(part)
            b.check(len(hashes)==len(part),'手机返回的摘要不完整。')
        except Disconnected:
            raise
        except (OSError,ValueError):
            unknown.update(r[1] for r in part)
        else:
            for (name,_,_),sha in zip(part,hashes):
                if sha not in found or mobile_index.visible(name):
                    found[sha]=name
        done+=sum(r[1] for r in part)
        b.notify('bytes',count=done)
    return found,unknown


def scan(device,volume,settings,*,observe=None,view=None):
    b.notify('phase',label='只读检查当前备份与镜像移除记录')
    destinations.check(b.ROOT,volume)
    state=clean_state(view)
    b.check(device==state['device'],'请连接此备份所属的原手机，不支持写入其他手机。')
    report=dict(id=secrets.token_hex(12),device=device,volume=volume,revision=state['revision'],root=str(b.ROOT))
    previous=pending_keys(settings,report)
    rows=sources(state)
    b.check(rows,'当前库没有可识别的媒体原件。')
    b.notify('phase',label='读取手机共享目录，核对原始路径')
    items,failed=inventory(rows)
    present={name.casefold():(name,size) for name,size,_ in items}
    dirs={d.casefold() for d in items.directories}
    ambiguous=defaultdict(int)
    for name in rows:
        ambiguous[name.casefold()]+=1
    candidates=[]
    result=[]
    existing=rechecked=0
    for name,row in rows.items():
        key=name.casefold()
        parts=key.split('/')
        status='missing'
        reason=''
        if key in present:
            if present[key][1]!=row['size']:
                status,reason='conflict','原路径已存在其他大小的文件'
            elif previous and item_key(row) in previous:
                # The connection may have dropped after publication but before the receipt.
                # Verify just these exceptional files, not every unchanged phone original.
                b.notify('checkpoint')
                try:
                    (digest,)=b.original_hashes([(present[key][0],row['size'],row['stamp'])])
                except Disconnected:
                    raise
                except (OSError,ValueError):
                    status,reason='blocked','上次写入未确认，无法核对手机文件内容'
                else:
                    if digest==row['sha']:
                        rechecked+=1
                        continue
                    status,reason='conflict','上次写入未确认，同名文件内容与备份不符'
            else:
                existing+=1
                continue
        elif key in dirs or any('/'.join(parts[:i]) in present for i in range(1,len(parts))):
            status,reason='conflict','文件与目录同名'
        elif any((x=='.' and '/' not in key) or key.startswith(x.casefold()+'/') for x in failed):
            status,reason='blocked','目录不可读，不能判断是否缺失'
        elif ambiguous[key]>1:
            status,reason='blocked','备份中有大小写冲突'
        elif not re.fullmatch('[a-f0-9]{64}',row['sha'] or '') or row['size']<=0:
            status,reason='blocked','缺少可信摘要或文件为空'
        else:
            try:
                original(row)
            except (ValueError,OSError):
                status,reason='blocked','电脑原件缺少或属性已变化'
            else:
                candidates.append(row)
        kind=insights.category(name)
        row.update(status=status,reason=reason,kind=kind if kind!='其他' else '配套文件')
        result.append(row)
    remaining=getattr(items,'remaining',None)
    if remaining:
        del items.remaining
        if candidates:
            b.notify('phase',label='发现原路径缺失，查找其他目录与回收区')
            remaining()
    found,unknown=match_moves(candidates,items) if candidates else ({},set())
    for r in candidates:
        same=found.get(r['sha'])
        if same:
            parts=same.casefold().split('/')
            if (parts[-1].startswith('.trashed-') or
                    any(p in ('.trash','trash','recyclebin','.globaltrash') for p in parts[:-1])):
                r.update(status='trash',reason='疑似仍在手机回收区，请先查看系统最近删除')
            else:
                r.update(status='elsewhere',reason='其他路径存在相同内容 · '+same)
        elif r['size'] in unknown:
            r.update(status='blocked',reason='同大小文件未核实，无法排除已移动')
    result.sort(key=lambda r:(-(timestamp(r['stamp']) or 0),r['name']))
    index={r['name']:i for i,r in enumerate(result)}
    pairs=studio.groups(index)
    public=[]
    for r in result:
        n=r['name']
        public.append(dict(name=n,size=r['size'],time=(timestamp(r['stamp']) or 0)//10**6,
                           kind=r['kind'],historical=bool(r['tag']),status=r['status'],reason=r['reason'],
                           related=[index[x] for x in pairs.get(n,()) if x!=n]))
    destinations.check(b.ROOT,volume)
    b.check(b.connect()==device and clean_state(view)['revision']==state['revision'],'扫描期间设备或索引已变化，请重新检查。')
    if view is not None:
        view.check_current()
    if observe and not failed and hasattr(items,'covered'):
        observe(items)
    unfinished=[i for i,r in enumerate(result) if previous and r['status']=='missing' and item_key(r) in previous]
    return dict(report,rows=result,public=dict(items=public,existing=existing,failed=failed,
                unfinished=unfinished,rechecked=rechecked,checked=time.strftime('%Y-%m-%d %H:%M:%S'),total=len(rows)))


def verify_source(report):
    b.check(str(b.ROOT)==report['root'],'当前备份库已切换，请重新扫描。')
    destinations.check(b.ROOT,report['volume'])
    state=clean_state()
    b.check(state['device']==report['device'] and state['revision']==report['revision'],'备份已变化，请重新扫描。')
    b.check(b.connect()==report['device'],'请连接此备份所属的原手机。')


def pending_path(settings,report):
    scope=[report['device'],report['volume'],report['root'].casefold()]
    return fs.safe('return-pending-'+mobile_index.key(scope)+'.json',settings.parent)


def item_key(row):
    return mobile_index.key([row['name'],row['sha'],row['tag']])


def pending_keys(settings,report):
    # Only a hint for explicit re-selection. Never store consent or a destination command.
    try:
        raw=fs.read(pending_path(settings,report))
        b.check(type(raw)==list and len(raw)<=MAX_BATCH,'无效清单。')
        return set(raw)
    except (OSError,ValueError,KeyError,TypeError):
        return set()


def entry(report,index):
    b.check(type(index)==int and 0<=index<len(report['rows']),'无效的恢复项。')
    return report['rows'][index]


def pick(report,ids):
    b.check(type(ids)==list and 0<len(ids)<=MAX_BATCH and all(type(i)==int for i in ids)
            and len(set(ids))==len(ids),'请选择 1 至 2000 项，且不能重复。')
    rows=[entry(report,i) for i in ids]
    b.check(all(r['status'] in READY for r in rows),'不能写入同名冲突或未核实的路径。')
    return rows


# All path components are positional, quoted literals taken from the trusted index.
# Check every component before descending. A missing parent is only created by the
# confirmed writer, never by the discovery or comparison steps.
CHECK = r"""
cd /sdcard || exit 1
check_path() (
    while [ "$#" -gt 1 ]; do
        d="./$1"
        [ ! -L "$d" ] && [ -r . ] && [ -x . ] || exit 2
        if [ ! -e "$d" ]; then [ -w . ] && exit 0; exit 2; fi
        cd -P "$d" || exit 2
        shift
    done
    [ -w . ] && [ -r . ] && [ -x . ] || exit 2
    [ ! -e "./$1" ] && [ ! -L "./$1" ] || exit 3
)
"""

SPACE = r"""
cd /sdcard || exit 1
set -C || exit 1
for x in cat stat sha256sum mkdir rm rmdir; do command -v "$x" >/dev/null || exit 1; done
df -k .
"""


def arguments(name):
    b.check(supported(name),'不支持恢复至此位置。')
    return ' '.join(shlex.quote(p) for p in name.split('/'))


def available():
    raw=b.binary_result(SPACE,b'').decode('utf8','replace')
    match=re.search(r'^\S+\s+\d+\s+\d+\s+(\d+)\s+\d+%',raw,re.M)
    b.check(match,'无法确认手机可用空间，请解锁后重试。')
    return int(match[1])*1024


def free_required(rows):
    # One private staging file must coexist with the exclusive final copy.
    return sum(r['size'] for r in rows)+max(r['size'] for r in rows)+RESERVE


def probe(rows):
    for i in range(0,len(rows),32):
        batch=rows[i:i+32]
        script=CHECK+''.join('check_path '+arguments(r['name'])+'; echo $?\n' for r in batch)
        if len(script.encode())>48000:
            mid=len(batch)//2
            probe(batch[:mid])
            probe(batch[mid:])
            continue
        codes=b.binary_result(script,b'').splitlines()
        b.check(len(codes)==len(batch),'手机未返回完整的目标路径检查结果。')
        for code,r in zip(codes,batch):
            b.check(code==b'0',('手机已存在同名项目：' if code==b'3' else '原目录不安全或不可写：')+r['name'])


def plan(report,ids):
    rows=pick(report,ids)
    verify_source(report)
    free=available()
    required=free_required(rows)
    b.check(free>=required,'手机空间不足，需要原件总量、最大单文件暂存空间和 256 MiB 余量。')
    probe(rows)
    size=sum(r['size'] for r in rows)
    b.notify('phase',label='回读电脑原件并核对备份 SHA-256',size=size)
    done=0
    for row in rows:
        digest=hashlib.sha256()
        with original(row).open('rb') as stream:
            for data in iter(lambda:stream.read(1024**2),b''):
                digest.update(data)
                done+=len(data)
                b.notify('bytes',count=done)
        b.check(digest.hexdigest()==row['sha'],'电脑原件校验不通过，未写入手机：'+row['name'])
    verify_source(report)
    return dict(id=secrets.token_hex(16),report=report['id'],ids=ids,free=free,size=size,
                required=required,created=time.monotonic())


# Some Android versions print a lazy Bundle instead of the scanned URI.
# Confirm a published, non-trashed row at the exact path, with the correct size.
MEDIA_CHECK = r"""
if [ "$indexed" = 0 ] && storage=$(cd /sdcard && pwd -P); then
    reply=$(content query --uri content://media/external/file --projection _id \
        --where "_data='$storage/$media_filter" 2>/dev/null)
    case "$reply" in 'Row: 0 _id='[0-9]*) indexed=1;; esac
fi
"""


def media_filter(row):
    name=row['name'].replace("'","''")
    return f"{name}' AND _size={int(row['size'])} AND is_trashed=0 AND is_pending=0"


# Use a unique, private staging directory. Never push to a final filename,
# unlink a user file or rely on a check-then-rename operation. Validate the
# shell's noclobber behavior on our own payload before creating the real file.
RECEIVE = r"""
umask 077
cd /sdcard || exit 10
hidden=0
while [ "$#" -gt 1 ]; do
    d="./$1"
    [ ! -L "$d" ] && [ -r . ] && [ -x . ] || exit 11
    if [ ! -e "$d" ]; then mkdir "$d" || exit 11; fi
    [ -d "$d" ] && [ ! -L "$d" ] && cd -P "$d" || exit 11
    if [ -f .nomedia ]; then hidden=1; fi
    shift
done
dst="./$1"
[ ! -e "$dst" ] && [ ! -L "$dst" ] || exit 12
mkdir "$tmp" || exit 13
trap 'rm -f "$tmp/data"; rmdir "$tmp"' EXIT
set -C || exit 14
cat > "$tmp/data" || exit 15
if ( : > "$tmp/data" ) 2>/dev/null; then exit 16; fi
sum=$(sha256sum < "$tmp/data") || exit 17
[ "${sum%% *}" = "$want" ] || exit 18
[ ! -e "$dst" ] && [ ! -L "$dst" ] || exit 12
# Device-local copy. Complete this verified item if the USB transport closes.
trap '' HUP
( set -C && cat "$tmp/data" > "$dst" ) || exit 19
timed=0
if [ -n "$when" ] && [ ! -L "$dst" ]; then
    touch -c -m -d "$when" "$dst" 2>/dev/null || TZ=UTC0 touch -c -m -t "$basic" "$dst" 2>/dev/null
    if [ "$(stat -c %Y "$dst")" = "$seconds" ]; then timed=1; fi
fi
[ -f "$dst" ] && [ ! -L "$dst" ] || exit 20
sum=$(sha256sum < "$dst") || exit 21
[ "${sum%% *}" = "$want" ] || exit 22
indexed=0
if [ "$hidden" = 0 ] && [ "$media" = 1 ] && command -v content >/dev/null; then
    result=$(content call --uri content://media --method scan_file --arg "$(pwd -P)/$1" 2>/dev/null)
    case "$result" in *content://media/*) indexed=1;; esac
""" + MEDIA_CHECK + r"""
fi
printf 'OK %s %s %s %s\n' "${sum%% *}" "$timed" "$indexed" "$hidden"
"""


def receive_command(row):
    stamp=timestamp(row['stamp'])
    when=basic=seconds=''
    if stamp:
        sec,ns=divmod(stamp,10**9)
        dt=datetime.fromtimestamp(sec,timezone.utc)
        when=dt.strftime('%Y-%m-%dT%H:%M:%S')+f'.{ns:09d}Z'
        basic=dt.strftime('%Y%m%d%H%M.%S')
        seconds=str(sec)
    b.check(re.fullmatch('[a-f0-9]{64}',row['sha']),'无效摘要。')
    values=dict(want=row['sha'],tmp='./.backup-restore-'+secrets.token_hex(16),media_filter=media_filter(row),
                when=when,basic=basic,seconds=seconds,media=str(int(row['kind']!='配套文件')))
    return ('\n'.join(k+'='+shlex.quote(v) for k,v in values.items())+
            '\nset -- '+arguments(row['name'])+'\n'+RECEIVE)


class Upload:
    """Bound the wait for the first reply while the phone consumes a large video."""
    def __init__(self,row,done):
        self.row=row
        self.done=done
        self.timeout=max(180,180+row['size']//(2*1024**2))

    def __iter__(self):
        return chunks(self.row,self.done)


def chunks(row,done):
    count=0
    with original(row).open('rb') as stream:
        while count<row['size']:
            data=stream.read(min(32768,row['size']-count))
            b.check(data,'原件读取中断。')
            count+=len(data)
            yield data
            if count%(512*1024)==0 or count==row['size']:
                b.notify('bytes',count=done+count)
        b.check(not stream.read(1),'上传期间电脑原件发生变化。')


def send(row,done):
    result=b.binary_result(receive_command(row),Upload(row,done)).decode('ascii').split()
    b.check(len(result)==5 and result[:2]==['OK',row['sha']] and set(result[2:])<={'0','1'},
            '未收到手机最终校验结果，请重新检查。')
    notes=[]
    if result[2]=='0':
        notes.append('修改时间未确认')
    if result[4]=='1':
        notes.append('目录含 .nomedia，系统图库可能隐藏')
    elif result[3]=='0' and row['kind']!='配套文件':
        notes.append('媒体库刷新未确认')
    return notes


def restore(report,preview,receipt,settings):
    rows=pick(report,preview['ids'])
    b.check(preview['report']==report['id'] and time.monotonic()-preview['created']<TTL,'确认已过期，请重新预检。')
    verify_source(report)
    b.check(available()>=free_required(rows),'手机可用空间已变化，请重新预检。')
    probe(rows)
    pending=pending_path(settings,report)
    pending.parent.mkdir(exist_ok=True,parents=True)
    resume.replace(pending,fs.envelope([item_key(row) for row in rows]))
    try:
        write_rows(report,preview,receipt,rows)
    finally:
        left=rows[len(receipt['completed']):]
        resume.replace(pending,fs.envelope([item_key(row) for row in left]))
    warnings=sum(bool(notes) for _,notes in receipt['completed'])
    return f'已恢复并核验 {len(rows)} 个文件。'+(f'其中 {warnings} 项的时间或图库显示需核对。' if warnings else '')


def write_rows(report,preview,receipt,rows):
    done=0
    with resume.stay_awake():
        for i,row in enumerate(rows,1):
            b.notify('checkpoint')
            destinations.check(b.ROOT,report['volume'])
            b.check(b.connect()==report['device'],'已断开原手机，停止写入。')
            b.notify('phase',label=f"恢复 {i} / {len(rows)} · "+row['name'].split('/')[-1],
                     size=preview['size'],offset=done)
            try:
                notes=send(row,done)
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                receipt['failed']=row['name']
                raise ValueError('未确认本项完整写入，请重新检查手机。已核验的原图会跳过。'+str(exc)) from exc
            receipt['completed'].append([row['name'],notes])
            done+=row['size']
