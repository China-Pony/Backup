"""Rolling read-back receipts and manual multi-disk recovery plans."""
from collections import defaultdict
import math
import time
import secrets
import backup as b
import folder_store as fs
import migration as mg
import mesh
import replicas as rp
import photo_safety


def record(c,member):
    key=member['identity']['id']
    return fs.safe('inspection-'+key+'.json',c.settings.parent)


def previous(c,member):
    p=record(c,member)
    return fs.read(p) if p.exists() else {}


def config(c):
    p=c.settings.with_name('inspection-settings.json')
    return p,fs.read(p) if p.exists() else {}


def inspect(c,data):
    keys=data['keys']
    members=mesh.group(c,keys)
    local=[rp.path_of(m) for m in members]
    states=[mesh.valid(m) for m in members]
    goals=photo_safety.goals(c,states[0]['device'])[1]
    wanted=data.get('copies',2)
    pct=data.get('percent',5)
    b.check(wanted in (2,3,4,5) and pct in (5,10,25,100),'请检查份数和巡检比例。')
    setting,preferences=config(c)
    preferences[states[0]['device']]=dict(copies=wanted,percent=pct)
    rp.put(setting,preferences)
    def independent(i,j):
        return separate.get(tuple(sorted((i,j))),False)
    separate={(i,j):mg.same_disk(p,q) is False for i,p in enumerate(local) for j,q in enumerate(local) if i<j}
    versions=defaultdict(dict)
    disk_rows=[]
    now=time.time_ns()
    stale=set()
    for i,(root,m,state) in enumerate(zip(local,members,states)):
        old=previous(c,m).get('results',{})
        checks={}
        ledger=mesh.receipt(root)
        files=state['files']
        b.notify('phase',label='巡检 · '+str(root))
        for name,info in files.items():
            b.notify('checkpoint')
            path=fs.LIVE+'/'+name
            fp=mg.fingerprint(fs.safe(path,root))
            last=old.get(name)
            if last and last[:2]==[info[2],fp]:
                checks[name]=last
            else:
                matched=bool(fp and any(rows.get(path)==[info[2],fp] for rows in ledger.values()))
                checks[name]=[info[2],fp,'通过' if matched else '待检',0]
        # Never-checked items and older epochs get a turn even in large libraries.
        def priority(n):
            digest,fp,status,when=checks[n]
            return (when//(86400*10**9),status not in ('异常','缺失'),-goals.get(digest,0),when,n)
        names=sorted(files,key=priority)[:math.ceil(len(files)*pct/100)]
        b.notify('phase',label='回读原图 · '+str(root),size=sum(files[n][0] for n in names))
        done=0
        for name in names:
            b.notify('checkpoint')
            path=fs.safe(fs.LIVE+'/'+name,root)
            digest,fp,_,_=checks[name]
            result='缺失'
            if fp:
                result='通过' if fs.file_hash(path)==digest else '异常'
            b.check(mg.fingerprint(path)==fp,'巡检期间文件已变化。')
            checks[name]=[digest,fp,result,now]
            done+=files[name][0]
            b.notify('bytes',count=done)
        for n,(digest,fp,status,when) in checks.items():
            if fp is None:
                status='缺失'
            if not when or now-when>90*86400*10**9:
                stale.add((n,digest))
            versions[n,digest][i]=(status,fp)
        b.check(mesh.valid(m)['revision']==state['revision'],'巡检期间索引已变化。')
        stamp=time.strftime('%Y-%m-%d %H:%M:%S')
        rp.put(record(c,m),dict(results=checks,checked=stamp))
        disk_rows.append(dict(path=str(root),batch=len(names),total=len(files),checked=stamp))
    plan=defaultdict(list)
    rows=[]
    details=[]
    counts=[0]*6
    failure=0
    total=0
    for (name,digest),result in versions.items():
        good=[i for i,(status,_) in result.items() if status=='通过']
        bad=[i for i,(status,_) in result.items() if status in ('缺失','异常')]
        failure+=len(bad)
        verified=[]
        for i in good:
            if all(independent(i,j) for j in verified):
                verified.append(i)
        goal=max(wanted,goals.get(digest,0))
        count=len(verified)
        counts[min(count,5)]+=1
        rows.append(dict(path=name,sha=digest[:12],count=count,bad=len(bad),unique=len(result)==1,
                         goal=goal,stale=(name,digest) in stale,priority=digest in goals,
                         locations=' · '.join(str(local[i])+' '+value[0] for i,value in result.items())))
        if not verified:
            continue
        donor=verified[0]
        info=states[donor]['files'][name]
        sf=result[donor][1]
        planned=verified.copy()
        for i in [*bad,*[k for k,s in enumerate(states) if name not in s['files']]]:
            # Missing versions must never replace a different managed version.
            if i not in bad and (len(planned)>=goal or not all(independent(i,j) for j in planned)):
                continue
            if not independent(i,donor):
                continue
            path=fs.safe(fs.LIVE+'/'+name,local[i])
            df=mg.fingerprint(path)
            if i not in bad and df:
                continue
            if i in bad and df!=result[i][1]:
                continue
            op='replace' if df else 'copy'
            plan[i].append((op,name,donor,info,sf,df))
            details.append(['修复' if i in bad else '补齐',str(local[donor])+' → '+str(local[i]/name),info[0]])
            total+=info[0]
            if all(independent(i,j) for j in planned):
                planned.append(i)
    token=secrets.token_hex(16)
    c.mesh_plan=(token,keys,members,[s['revision'] for s in states],list(plan.items()),set(),[])
    report=dict(id=token,keys=keys,rows=rows,totals=counts,failed=failure,disks=disk_rows,copies=wanted,
                size=total,items=details,stale=len(stale),protected=sum(r['count']>=r['goal'] for r in rows),separate=all(separate.values()))
    c.coverage=report
    c.replica_report=None
    return f'巡检完成，{failure} 项缺失或异常。请打开多盘同步中心查看冗余报告。'
