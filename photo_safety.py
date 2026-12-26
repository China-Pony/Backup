"""Per-content retention targets, risk signals and isolated restore exercises."""
from pathlib import Path
import secrets
import shutil
import tempfile
import time

import backup as b
import destinations
import folder_store as fs
import insights
import migration
import mobile_index
import replicas
import resume


def goals(c,device):
    path=fs.safe('goals-'+mobile_index.key(device)+'.json',c.settings.parent)
    data=fs.read(path) if path.exists() else {}
    b.check(isinstance(data,dict) and all(n in (2,3,4,5) for n in data.values()),'保护目标文件异常。')
    return path,data


def risk(plan,local_changes):
    count=len(plan.state['files'])
    indicators=[]
    if any(r[0].lower().endswith(('.locked','.encrypted','.crypt','.lockbit','.cryptolocker'))
           for r in plan.delta):
        indicators.append('发现疑似加密后缀')
    for label,n in [('手机路径消失',len(plan.absent)+len(plan.missing)),
                    ('同名更新或补传',len(plan.delta)-plan.new),('本地文件缺失或属性变化',local_changes)]:
        if n>=500 or n>=10 and n*10>=max(1,count):
            indicators.append(f'{label} {n} 项')
    return '，'.join(indicators)


def entry(c,data):
    album=c.reports.get('album')
    i=data.get('index')
    b.check(album and album['id']==data.get('id') and type(i)==int and 0<=i<len(album['entries']),
            '请重新打开照片。')
    root=b.ROOT
    destinations.check(root,album['_volume'])
    state=fs.load()
    name,size,digest,modified=album['entries'][i]
    v=state['files'].get(name)
    b.check(v and (v[0],v[2],v[3])==(size,digest,modified) and state['device']==album['_device'],
            '照片记录已变化，请刷新。')
    return state,name,digest


def detail(c,data):
    import redundancy
    state,name,digest=entry(c,data)
    device=state['device']
    path,targets=goals(c,device)
    if 'goal' in data:
        value=data['goal']
        b.check(type(value)==int and value in (0,2,3,4,5),'保护份数无效。')
        if value:
            targets[digest]=value
        else:
            targets.pop(digest,None)
        replicas.put(path,targets)
        c.coverage=c.mesh_plan=c.replica_report=None
    checked=[]
    locations=[]
    members=[m for m in replicas.book(c)[1].values() if m['identity']['device']==device]
    if all(Path(m['path'])!=b.ROOT for m in members):
        members.insert(0,None)
    for member in members:
        root=Path(member['path']) if member else b.ROOT
        status='离线或身份不符'
        last=''
        try:
            prev=redundancy.previous(c,member).get('results',{}).get(name) if member else None
            if prev and prev[0]==digest and prev[3]:
                last=time.strftime('%Y-%m-%d %H:%M',time.localtime(prev[3]/1e9))
            if member:
                replicas.path_of(member)
            target=fs.load(root) if root!=b.ROOT else state
            row=target['files'].get(name)
            if target['device']!=device or not row:
                status='未收录'
            elif row[2]!=digest:
                status='不同版本'
            else:
                fp=migration.fingerprint(fs.safe(fs.LIVE+'/'+name,root))
                if not fp:
                    status='文件缺失'
                elif fp[:2]!=[row[0],row[3]]:
                    status='属性已变化'
                elif prev and prev[:2]==[digest,fp] and prev[3]:
                    status=prev[2]+'（历史巡检）'
                    if prev[2]=='通过' and all(migration.same_disk(root,q) is False for q in checked):
                        checked.append(root)
                else:
                    status='已收录，待回读'
        except (ValueError,OSError,KeyError,TypeError):
            pass
        locations.append(dict(path=str(root),status=status,last=last))
    sample=c.recent_inventory(c.connected,destinations.volume(b.ROOT)) if c.connected==device else None
    phone='暂无近期记录'
    if sample:
        rec=next((r for r in sample[1] if r[0]==name),None)
        phone=('路径及属性匹配' if rec and rec[1:]==state['files'][name][:2] else '所选范围内未匹配')
        phone+=' · '+time.strftime('%Y-%m-%d %H:%M',time.localtime(sample[0]))
    return dict(name=name,sha=digest,goal=targets.get(digest,0),count=len(checked),locations=locations,
                phone=phone,date=state['groups'][state['files'][name][4]].get('created',''))


def drill(c,data):
    volume=destinations.check(b.ROOT,c.volume)
    if 'index' in data:
        state,name,_=entry(c,data)
        chosen=[name]
    else:
        state=fs.load()
        count=data.get('count',1)
        b.check(type(count)==int and count in (1,5,10),'抽样数量无效。')
        names=[n for n in state['files'] if insights.category(n) in ('照片','视频')]
        b.check(names,'当前备份没有可用的照片或视频。')
        chosen=secrets.SystemRandom().sample(names,min(len(names),count))
    b.check(not fs.safe(fs.JOURNAL).exists() and not fs.safe(migration.MARK).exists(),
            '请先完成待恢复的操作。')
    b.notify('phase',label='恢复演练 · 临时另存并回读')
    with tempfile.TemporaryDirectory(prefix='Backup-restore-') as tmp:
        output=Path(tmp)/'restored'
        for n in chosen:
            b.notify('checkpoint')
            destinations.check(b.ROOT,volume)
            size,_,digest,stamp,_=state['files'][n]
            b.check(shutil.disk_usage(tmp).free>size+100000000,'系统临时目录空间不足。')
            source=fs.live(n)
            b.check(fs.fingerprint(source)==[size,stamp],'原件已变化：'+n)
            with output.open('xb') as f:
                actual=fs.file_hash(source,f)
                f.flush()
                import os
                os.fsync(f.fileno())
            b.check(actual==digest and fs.file_hash(output)==digest and fs.fingerprint(fs.live(n))==[size,stamp],
                    '恢复演练未通过：'+n)
            output.unlink()
    destinations.check(b.ROOT,volume)
    b.check(fs.load()['revision']==state['revision'],'索引已变化。')
    return f'恢复演练通过 {len(chosen)} 项，临时副本已清理。'
