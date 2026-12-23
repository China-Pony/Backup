'use strict'
let replicaData
const checkedDrives=()=>Array.from(document.querySelectorAll('[name=replica]:checked'),e=>e.value)
function replicaSummary(r){
  if(!r)return ''
  return `<section class="panel"><h3>${esc(r.title)}</h3>
   ${(r.destinations||[]).map(p=>`<p class="sub">写入 · ${esc(p)}</p>`).join('')}
   <p>待处理 ${num(r.items.length)} 项 · ${size(r.size)}　跳过 ${num(r.skip)} 项 · 复用校验 ${num(r.reuse)} 项</p>
   ${r.warning?'<p class="alert warning">'+esc(r.warning)+'</p>':''}
   <details><summary>查看差异</summary>${r.items.map(([a,p,n])=>'<p>'+esc(a)+' · '+esc(p)+' · '+size(n)+'</p>').join('')}</details>
   ${!r.warning?button('replicaApply','确认增量同步','primary'):''}</section>`
}
async function replicaAction(act,i){
  if(act.startsWith('replicaAlbum'))return manualAlbums(act)
  let data={}
  if(act==='replicaRegister')data={action:'register',path:$('#replicaPath').value.trim()}
  if(act==='replicaForget')data={action:'forget',key:replicaData.rows[i].id}
  if(['replicaPreview','replicaApply','replicaUnion'].includes(act)){
    const r=replicaData.report,apply=act==='replicaApply'
    const keys=apply?r.keys:checkedDrives()
    if(!keys.length)throw Error('请先选择目标盘。')
    const deep=$('#replicaDeep').checked
    const union=act==='replicaUnion'
    const mode=apply?(r.mesh?'distribute':'apply'):(union||keys.length>1?'mesh':'preview')
    close()
    return start('replica',{mode,union,keys,token:apply?r.id:'',deep})
  }
  const d=replicaData=await call('replica',data)
  showDialog('多盘同步中心',`<p class="sub">同一手机的副本组成一组。当前来源 · ${esc(d.source)}</p>
    ${replicaSummary(d.report)}
    ${d.rows.map((m,j)=>`<div class="entry"><label class="grow pick"><input type="checkbox" name="replica" value="${esc(m.id)}" ${m.source||!m.online?'disabled':''}><span>${esc(m.path)}<br><small>${m.source?'当前来源 · ':''}${m.online?num(m.count)+' 项 · '+esc(m.version||'空副本')+(m.pending?' · 待续传':''):'离线或身份不符'}</small></span></label>${m.source?'':button('replicaForget','取消登记','link','',`data-i="${j}"`)}</div>`).join('')}
    <div class="searchbar"><input id="replicaPath" placeholder="目标备份根目录的完整路径"><button class="secondary" data-act="replicaRegister">登记副本</button></div>
    <p class="sub">增量同步只处理当前原图和目录。回收区及旧版归档请使用完整迁移。首次核对已有内容，以后复用记录。完成后重新打开本页查看预览。</p>
    <label class="pick"><input type="checkbox" id="replicaDeep">本次重新校验来源和目标原图</label>
    <div class="actions">${button('replicaPreview','预览增量分发','primary')}${button('replicaUnion','预览双向或多盘合并')}</div>
    <p class="sub">分发从当前库写入勾选的目标。合并还会将各盘独有原图补回当前库。同路径内容分叉时停止合并。</p>
    <h3>相册整理 · 仅手动执行</h3>
    <p class="sub">勾选上方目标，单独同步自建相册、成员、评分、标签、收藏、备注和动态规则。确认后会在各盘写入含明文路径的整理快照。</p>
    <select id="syncPolicy" aria-label="整理同步策略"><option value="merge">智能合并 · 冲突保留目标</option><option value="add">仅添加</option><option value="source">来源覆盖 · 包括整理删除</option></select>
    <label class="pick"><input id="syncDraft" type="checkbox">包含选片草稿</label>
    <div class="actions">${button('replicaAlbumPreview','预览整理差异')}${button('replicaAlbumUndo','预览撤销上次整理')}</div>
    <details><summary>来源最近 30 次变更</summary>${d.history.map(e=>`<p>${esc(e.date)} · ${esc(e.kind)} · 新增 ${e.added} · 修改 ${e.changed}</p>`).join('')}</details>`)
}
let manualPlan
async function manualAlbums(act){
  if(act==='replicaAlbumCommit'){
    if(!manualPlan)return
    const p=manualPlan
    manualPlan=null
    await call('replica',{action:'albumCommit',...p})
    close()
    return toast('整理记录已更新，原图未改动。')
  }
  const keys=checkedDrives()
  const undo=act==='replicaAlbumUndo'
  const r=await call('replica',{action:undo?'albumUndo':'albumPreview',keys,policy:$('#syncPolicy').value,draft:$('#syncDraft').checked})
  manualPlan={token:r.token,keys}
  showDialog(undo?'撤销整理同步':'核对相册整理',`<p>来源 · ${esc(replicaData.source)}　${undo?'恢复上次同步前的整理记录':esc($('#syncPolicy').selectedOptions[0].text)}</p>
   ${r.targets.map(t=>`<section class="panel"><h3>${esc(t.path)}</h3><p>标记变化 ${t.marks} 项 · 待关联 ${t.missing} 项 ${t.rules?' · 动态规则改变':''}${t.draft?' · 草稿改变':''}</p>${[...t.notes,...t.diffs].map(n=>'<p class="sub">'+esc(n)+'</p>').join('')}</section>`).join('')}
   <p>只写入整理索引和快照，原图保持不变。</p>
   <div class="actions">${button('close','取消')}${button('replicaAlbumCommit',undo?'确认撤销':'确认同步整理','primary')}</div>`)
}
