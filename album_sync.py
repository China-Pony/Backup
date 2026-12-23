"""Manual catalogue transfer. No media writes, no background entry point."""
import json
import time
from contextlib import ExitStack
import backup as b
import folder_store as fs
import replicas as rp
import resume
import studio
import virtual_albums as va


def read(db,scope):
    albums={}
    for aid,name,uid in db.execute('SELECT a.id,title,coalesce(u.uid,a.id) FROM album a LEFT JOIN lineage u ON u.id=a.id WHERE scope=? ORDER BY a.rowid',(scope,)):
        rows=db.execute('SELECT path,size,digest FROM member WHERE album=? ORDER BY id',(aid,))
        albums[uid]=dict(name=name,rows=[list(row) for row in rows])
    return dict(albums=albums,**studio.read(db,scope))


def write(db,scope,doc):
    db.execute('DELETE FROM album WHERE scope=?',(scope,))
    for uid,album in doc['albums'].items():
        aid=va.token()
        name=va.title(album['name'])
        db.execute('INSERT INTO album VALUES(?,?,?,?,?)',(aid,scope,name,name.casefold(),va.token()))
        db.execute('INSERT INTO lineage VALUES(?,?)',(aid,uid))
        db.executemany('INSERT INTO member(album,path,size,digest) VALUES(?,?,?,?)',
                       ((aid,*row) for row in album['rows']))
    studio.write(db,scope,{k:doc[k] for k in ('marks','rules','draft')})


def merge(src,dst,base,policy,draft):
    out=json.loads(json.dumps(dst))
    notes=[]
    def choose(left,right,old,label):
        if left==right or policy=='source':
            return left
        if policy=='add':
            return left if right is None else right
        if old==right:
            return left
        if left!=old:
            notes.append('冲突，保留目标 · '+label)
        return right
    for uid in set(src['albums'])|set(dst['albums']):
        a=src['albums'].get(uid)
        d=dst['albums'].get(uid)
        old=base.get('albums',{}).get(uid)
        if a and d:
            name=choose(a['name'],d['name'],old and old['name'],d['name'])
            rows=list(a['rows']) if policy=='source' else list(d['rows'])
            if policy!='source':
                prior=set(map(tuple,old['rows'])) if old and policy=='merge' else set()
                left=set(map(tuple,a['rows']))
                rows=[r for r in rows if tuple(r) not in prior-left]
                seen=set(map(tuple,rows))
                seen.update(prior)
                rows.extend(r for r in a['rows'] if tuple(r) not in seen)
            entry=dict(name=name,rows=rows)
        else:
            entry=choose(a,d,old,(a or d)['name'])
        if entry:
            out['albums'][uid]=dict(entry)
        else:
            out['albums'].pop(uid,None)
    used=set()
    for uid,x in sorted(out['albums'].items(),key=lambda p:p[0] not in dst['albums']):
        name=x['name']
        n=1
        while x['name'].casefold() in used:
            n+=1
            x['name']=name[:52]+' ('+str(n)+')'
        if name!=x['name']:
            notes.append('同名相册另存 · '+x['name'])
        used.add(x['name'].casefold())
    for key in set(src['marks'])|set(dst['marks']):
        a,d,old=[doc.get('marks',{}).get(key,{}) for doc in (src,dst,base)]
        fields={}
        for k in set(a)|set(d):
            value=choose(a.get(k),d.get(k),old.get(k),key[:10]+' · '+k)
            if value is not None:
                fields[k]=value
        if fields:
            out['marks'][key]=fields
        else:
            out['marks'].pop(key,None)
    a,d,old=[{r['title']:r for r in doc.get('rules',[])} for doc in (src,dst,base)]
    out['rules']=[value for k in dict.fromkeys([*d,*a]) if (value:=choose(a.get(k),d.get(k),old.get(k),k))]
    if draft:
        out['draft']=choose(src['draft'],dst['draft'],base.get('draft',[]),'草稿')
    return out,notes


def manual(c,data):
    keys=data['keys']
    rows=rp.selected(c,keys)
    action=data['action']
    apply=action=='albumCommit'
    if apply:
        plan=getattr(c,'album_transfer',None)
        b.check(plan and plan['id']==data.get('token') and keys==plan['keys'] and plan['source']==str(b.ROOT),'请重新预览整理差异。')
        c.album_transfer=None
        data=plan['request']
    undo=data['action']=='albumUndo'
    policy=data.get('policy','merge')
    b.check(policy in ('merge','source','add'),'无效的同步模式。')
    summaries=[]
    changes=[]
    src_scope=va.scope(rp.ds.check(b.ROOT,c.volume),fs.load()['device'])
    with ExitStack() as stack:
        for root in [b.ROOT]+[rp.path_of(m) for m in rows]:
            stack.enter_context(resume.exclusive(root))
            b.check(not any(fs.safe(x,root).exists() for x in (fs.JOURNAL,rp.mg.MARK)),'请先完成原图恢复。')
        db=stack.enter_context(va.database(c.album_db,True))
        db.execute('CREATE TABLE IF NOT EXISTS lineage(id TEXT PRIMARY KEY REFERENCES album(id) ON DELETE CASCADE,uid TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS transfers(src TEXT,dst TEXT,stamp INTEGER,prior TEXT,result TEXT,base TEXT)')
        src=read(db,src_scope)
        for m in rows:
            root=rp.path_of(m)
            device=m['identity']['device']
            index=fs.load(root)
            b.check(index['device']==device,'请先同步原图并核对手机身份。')
            scope=va.scope(m['volume'],device,root)
            b.check(scope!=src_scope,'请勿同步到同一个相册库。')
            dst=read(db,scope)
            last=db.execute('SELECT prior,result,base FROM transfers WHERE src=? AND dst=? ORDER BY rowid DESC LIMIT 1',(src_scope,scope)).fetchone()
            if undo:
                b.check(last and dst==json.loads(last[1]),'无可撤销的同步或目标已另行编辑，请查看历史快照。')
                result,notes=json.loads(last[0]),[]
            else:
                result,notes=merge(src,dst,json.loads(last[2]) if last else {},policy,data.get('draft') is True)
            changes.append((scope,dst,result))
            diffs=[]
            for uid in sorted(set(dst['albums'])|set(result['albums'])):
                before=dst['albums'].get(uid,{})
                after=result['albums'].get(uid,{})
                if before!=after:
                    a,z=[set(map(tuple,item.get('rows',[]))) for item in (before,after)]
                    diffs.append((before.get('name','新建')+' → '+after.get('name','移除'))+f' · +{len(z-a)} / −{len(a-z)}')
            missing=sum(index['files'].get(n,[0,0,None])[2]!=sha for x in result['albums'].values() for n,_,sha in x['rows'])
            marks=sum(dst['marks'].get(k)!=result['marks'].get(k) for k in set(dst['marks'])|set(result['marks']))
            summaries.append(dict(path=str(root),notes=notes,diffs=diffs,missing=missing,marks=marks,
                                  rules=dst['rules']!=result['rules'],draft=dst['draft']!=result['draft']))
            if apply:
                b.check(plan['src']==src and changes[-1]==plan['changes'][len(changes)-1],'整理记录已变化，请重新预览。')
                if result!=dst:
                    studio.save(c.album_db,dict(_scope=scope),db,studio.read(db,scope))
                    write(db,scope,result)
                    b.check(read(db,scope)==result,'相册回读失败。')
                    db.execute('INSERT INTO transfers VALUES(?,?,?,?,?,?)',(src_scope,scope,time.time_ns(),
                               json.dumps(dst),json.dumps(result),json.dumps({} if undo else src)))
                rp.path_of(m)
                folder=fs.safe('.replica-albums',root)
                studio.save(c.album_db,dict(_scope=scope),db,studio.read(db,scope),folder)
        if apply:
            studio.save(c.album_db,dict(_scope=src_scope),db,studio.read(db,src_scope),fs.safe('.replica-albums'))
            return dict(done=True)
        token=va.token()
        c.album_transfer=dict(id=token,keys=keys,source=str(b.ROOT),request=data,src=src,changes=changes)
        return dict(token=token,targets=summaries)
