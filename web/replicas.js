'use strict'
let fanPlan,queueRows
const fanRequest=id=>fanPlan?.preview===id?fanPlan:null
async function relayPanel(act,i){
  if(act==='replicaRetry'){
    close()
    return start('relayRetry',{ticket:queueRows[i].id})
  }
  if(act==='replicaQueue'){
    queueRows=(await call('relayStatus')).rows
    return showDialog('分发队列',queueRows.map((r,j)=>`<section class="panel"><h3>${esc(r.source)}</h3>
    <p>${r.count} 项 · 已暂存 ${r.stored} 项</p><p>${esc(r.targets.join(' · '))}</p><small>${esc(r.error)}</small>
    ${button('replicaRetry','补齐该批次','primary','',`data-i="${j}"`)}</section>`).join('')||'<p>没有待补齐批次。</p>')
  }
  if(act==='replicaConfigure'){
    const keys=checkedDrives()
    if($('#fanSave').dataset.preview!==state.preview?.id)throw Error('备份预览已变化。')
    fanPlan=keys.length?{keys,preview:state.preview.id,stage:$('#stageDisk').checked,path:$('#stagePath').value.trim(),
      limit:Number($('#stageLimit').value),encrypt:$('#stageEncrypt').checked}:null
    close()
    return toast(keys.length?'已设置本次分发。请核对后启动备份。':'本次仅写入主盘。')
  }
  const d=await call('replica')
  const prev=fanRequest(state.preview.id)
  showDialog('本次并行分发',`<p>仅分发本次手动备份中新增和更新的原图。旧照片请先通过多盘同步中心补齐。目标离线时保留队列。</p>
    ${d.rows.filter(m=>!m.source).map(m=>`<label class="pick"><input type="checkbox" name="replica" value="${esc(m.id)}" ${prev?.keys.includes(m.id)?'checked':''}>${esc(m.path)} · ${m.online?'在线':'离线'}</label>`).join('')||'请先在多盘同步中心登记目标。'}
    <label class="pick"><input type="checkbox" id="stageDisk" ${prev?.stage?'checked':''}>暂存增量，允许来源离线</label>
    <div class="searchbar"><input id="stagePath" placeholder="独立空目录或已有暂存目录" value="${esc(prev?.path||'')}"></div>
    <label>上限 GiB <input id="stageLimit" type="number" min="1" max="32768" value="${prev?.limit||32}"></label>
    <label class="pick"><input id="stageEncrypt" type="checkbox" ${prev?.encrypt===false?'':'checked'}>用当前 Windows 账户保护暂存内容</label>
    <p class="sub">暂存不足时需接回来源。每个目标校验成功后才清理暂存。取消全部勾选可恢复单盘备份。</p>
    ${button('replicaConfigure','仅本次使用','primary','',`id="fanSave" data-preview="${esc(state.preview.id)}"`)}`)
}
let safetyRows=[],safetyFilter='all',safetyPage=0
function safetyControls(d){
  const cfg=d.inspection||{}
  const options=(all,value,suffix)=>all.map(n=>`<option value="${n}" ${n===value?'selected':''}>${n}${suffix}</option>`).join('')
  return `<h3 class="sync-heading">数据安全中心</h3>
  <p class="sub">当前库与上方勾选的副本参与。轮换回读最久未核验的原图，单独记录各盘进度。暂存与离线盘不计入。</p>
  <div class="actions"><label>恢复演练 <select id="drillCount">${options([1,5,10],1,' 项')}</select></label>${button('guardSample','随机抽样演练')}</div>
  <p class="sub">随机复制到系统临时目录，回读核对 SHA-256 后清理。不会写入手机。</p>
  <div class="actions"><label>期望副本 <select id="safeCount">${options([2,3,4,5],cfg.copies||2,' 份')}</select></label>
   <label>本次巡检 <select id="safePercent">${options([5,10,25,100],cfg.percent||5,'%')}</select></label>
   ${button('replicaInspect','开始巡检')}${d.safety?button('replicaReport','冗余报告','primary'):''}</div>`
}
function drawSafety(){
  const r=replicaData.safety
  const filters={all:'全部',single:'仅一份通过',unique:'仅一库拥有',failed:'存在异常',none:'无已核实副本',plan:'补齐与修复',stale:'超期或未检',under:'未达目标',priority:'重点保护'}
  safetyRows=safetyFilter==='plan'?r.items:r.rows.filter(x=>safetyFilter==='all'||safetyFilter==='single'&&x.count===1||safetyFilter==='unique'&&x.unique||safetyFilter==='failed'&&x.bad||safetyFilter==='none'&&!x.count||safetyFilter==='stale'&&x.stale||safetyFilter==='under'&&x.count<x.goal||safetyFilter==='priority'&&x.priority)
  const offset=safetyPage*50
  showDialog('冗余报告',`<h3>达标（基础目标 ${r.copies} 份） · ${num(r.protected)} / ${num(r.rows.length)} 项　${r.rows.length?(100*r.protected/r.rows.length).toFixed(1)+'%':'—'}</h3>
   <p>超 90 天或未检 ${num(r.stale)} 项 · 异常或缺失 ${r.failed} 项 · 仅一份通过 ${r.totals[1]} 项 · 无已核实副本 ${r.totals[0]} 项</p>
   ${r.separate?'':'<p class="alert warning">有副本位于同盘或物理盘身份无法确认，未重复计数。</p>'}
   ${r.disks.map(x=>`<p class="sub">${esc(x.path)} · ${esc(x.checked)} · 本轮回读 ${num(x.batch)} / ${num(x.total)}</p>`).join('')}
   <p class="sub">结果是巡检时的快照，含文件属性未变化的历史校验记录。不能作为删除手机原件的依据。</p>
   <div class="actions">${Object.values(filters).map((n,i)=>button('replicaFilter',n,Object.keys(filters)[i]===safetyFilter?'primary':'secondary','',`data-i="${i}"`)).join('')}</div>
   <div class="actions">${button('replicaBack','上一页','secondary','',offset?'':'disabled')} 共 ${num(safetyRows.length)} 项 · 第 ${safetyPage+1} 页 ${button('replicaNext','下一页','secondary','',offset+50<safetyRows.length?'':'disabled')}</div>
   ${safetyFilter==='plan'&&r.items.length?`<p>将写入 ${size(r.size)}，替换前保留异常文件。确认将处理所有页。</p>${button('replicaRestore','确认补齐和修复 '+num(r.items.length)+' 项','primary')}`:''}
   ${safetyRows.slice(offset,offset+50).map(x=>Array.isArray(x)?`<p>${esc(x[0])} · ${esc(x[1])} · ${size(x[2])}</p>`:`<p><strong>${esc(x.path)}</strong> · ${x.count} / ${x.goal} 份 · ${esc(x.sha)}<br><small>${esc(x.locations)}</small></p>`).join('')}`,'#safeCount')
}

let replicaData
const checkedDrives=()=>Array.from(document.querySelectorAll('[name=replica]:checked'),e=>e.value)
function sameDrives(keys,checked=checkedDrives()){
  return !!keys?.length&&keys.length===checked.length&&keys.every(k=>checked.includes(k))
}
const syncPageSize=50
function syncChanges(r,offset=0){
  const controls=paging(offset,r.items.length,syncPageSize)
    .replace('data-act="prev"','data-act="replicaChanges" data-i="'+(offset-syncPageSize)+'"')
    .replace('data-act="next"','data-act="replicaChanges" data-i="'+(offset+syncPageSize)+'"')
  return controls+r.items.slice(offset,offset+syncPageSize).map(([a,p,n])=>
    '<p>'+esc(a)+' · '+esc(p)+' · '+size(n)+'</p>').join('')
}
function replicaSummary(r){
  if(!r)return ''
  return `<section class="panel"><h3>${esc(r.title)}</h3>
   ${(r.destinations||[]).map(p=>`<p class="sub">写入 · ${esc(p)}</p>`).join('')}
   <p>待处理 ${num(r.items.length)} 项 · ${size(r.size)}　跳过 ${num(r.skip)} 项 · 复用校验 ${num(r.reuse)} 项</p>
   ${r.risk?'<label class="alert warning"><input id="syncRisk" type="checkbox">大量更新或疑似加密文件。已核对差异，仍要同步。</label>':''}
   ${r.warning?'<p class="alert warning">'+esc(r.warning)+'</p>':''}
   ${r.items.length?'<details><summary>查看差异</summary><div id="syncChanges">'+syncChanges(r)+'</div></details>':''}
   ${!r.warning?`<p id="syncMismatch" role="status" class="alert warning" hidden></p>
     <div class="actions">${button('replicaSelect','选中预览中的目标')}
     ${button('replicaApply','确认增量同步','primary','','disabled')}</div>`:''}</section>`
}
function showSyncGroup(index){
  for(const tab of document.querySelectorAll('.sync-tabs button')){
    const active=+tab.dataset.i===index
    tab.setAttribute('aria-pressed',String(active))
    document.getElementById(tab.getAttribute('aria-controls')).hidden=!active
  }
  syncDestinations()
}
function syncDestinations(){
  const summary=$('#syncTargets')
  if(!summary)return
  const keys=new Set(checkedDrives())
  const chosen=replicaData.rows.filter(m=>keys.has(m.id))
  summary.textContent=chosen.length
    ? uiLabel('已选目标','Selected targets')+' · '+chosen.length+'　'+chosen.map(m=>m.path).join('、')
    :uiLabel('未选择目标盘','No destination selected')
  $('#syncRisk').hidden=$('#syncPolicy').value!=='source'
  const apply=$('[data-act=replicaApply]')
  if(!apply)return
  const report=replicaData.report
  const ready=sameDrives(report.keys,[...keys])
  const missing=report.keys.some(k=>!replicaData.rows.some(m=>m.id===k&&m.online&&!m.source))
  apply.disabled=!ready||missing
  $('[data-act=replicaSelect]').hidden=ready||missing
  const alert=$('#syncMismatch')
  alert.hidden=!apply.disabled
  alert.textContent=missing?uiLabel('预览中的目标已离线或不可用，请重新连接并预览。','A previewed drive is unavailable. Reconnect it and preview again.'):
    keys.size?uiLabel('目标与预览不一致。若要使用新选择，请重新预览。','The selected drives differ. Run a new preview to use them.'):
    uiLabel('请先核对写入路径并选中预览中的目标。','Review the paths and select the previewed drives.')
}
document.addEventListener('change',event=>{
  if(event.target.matches('[name=replica],#syncPolicy'))syncDestinations()
})
async function replicaAction(act,i){
  if(act==='replicaTab')return showSyncGroup(i)
  if(act==='replicaChanges'){
    const list=$('#syncChanges')
    if(!list||i<0||i>=replicaData.report.items.length)return
    list.innerHTML=syncChanges(replicaData.report,i)
    list.querySelector('button:not(:disabled)')?.focus({preventScroll:true})
    list.previousElementSibling.scrollIntoView({block:'nearest'})
    return
  }
  if(act==='replicaSelect'){
    for(const el of document.querySelectorAll('#syncVolumes input[name=replica]'))
      el.checked=!el.disabled&&replicaData.report.keys.includes(el.value)
    syncDestinations()
    return
  }
  if(act==='replicaInspect'){
    const keys=checkedDrives(),copies=Number($('#safeCount').value),percent=Number($('#safePercent').value)
    if(!replicaData.rows.some(m=>m.source))throw Error('请先登记副本。')
    close()
    return start('replica',{mode:'inspect',keys,copies,percent})
  }
  if(act==='replicaRestore'){
    const r=replicaData.safety
    close()
    return start('replica',{mode:'distribute',keys:r.keys,token:r.id})
  }
  if(['replicaFilter','replicaReport','replicaNext','replicaBack'].includes(act)){
    if(act==='replicaFilter'||act==='replicaReport'){
      safetyFilter=act==='replicaReport'?'all':['all','single','unique','failed','none','plan','stale','under','priority'][i]
      safetyPage=0
    }else safetyPage+=act==='replicaNext'?1:-1
    return drawSafety()
  }
  if(['replicaFan','replicaConfigure','replicaQueue','replicaRetry'].includes(act))return relayPanel(act,i)
  if(act.startsWith('replicaAlbum'))return manualAlbums(act)
  let data={}
  if(act==='replicaRegister')data={action:'register',path:$('#replicaPath').value.trim()}
  if(act==='replicaForget')data={action:'forget',key:replicaData.rows[i].id}
  if(['replicaPreview','replicaApply','replicaUnion'].includes(act)){
    const r=replicaData.report,apply=act==='replicaApply'
    if(apply&&(!sameDrives(r?.keys)||r.warning||$('#syncGroup0').hidden))
      throw Error(uiLabel('目标与预览不一致，请重新预览。','Drives changed. Run a new preview.'))
    if(apply&&r.risk&&!$('#syncRisk')?.checked)throw Error('请核对异常变化并明确确认。')
    const keys=apply?r.keys:checkedDrives()
    if(!keys.length)throw Error('请先选择目标盘。')
    const deep=$('#replicaDeep').checked
    const union=act==='replicaUnion'
    const mode=apply?(r.mesh?'distribute':'apply'):(union||keys.length>1?'mesh':'preview')
    close()
    return start('replica',{mode,union,keys,token:apply?r.id:'',ackRisk:apply&&r.risk?r.id:null,deep})
  }
  const d=replicaData=await call('replica',data)
  showDialog('多盘同步中心',`<div class="sync-source">${box('drive')}<div class="grow"><small>当前来源</small><h3 class="photo-path">${esc(d.source)}</h3></div></div>
    <div class="actions">${button('unionOpen','浏览统一图库')}</div>
    <div class="sync-tabs" role="group" aria-label="${uiLabel('操作类型','Operation')}">
      ${['原图同步','安全巡检','相册整理'].map((label,n)=>button('replicaTab',label,'',['layers','shield','photo'][n],
        `data-i="${n}" aria-controls="syncGroup${n}"`)).join('')}
    </div>
    <div id="syncVolumes"><h3>选择目标盘</h3>
    ${d.rows.map((m,j)=>`<div class="entry"><label class="grow pick"><input type="checkbox" name="replica" value="${esc(m.id)}" ${m.source||!m.online?'disabled':''}><span>${esc(m.path)}<br><small>${m.source?'当前来源 · ':''}${m.online?num(m.count)+' 项 · '+esc(m.version||'空副本')+(m.pending?' · 待续传':''):'离线或身份不符'}${m.checked?' · 最近巡检 '+esc(m.checked):''}</small></span></label>${m.source?'':button('replicaForget','取消登记','link','',`data-i="${j}"`)}</div>`).join('')}
    <div class="searchbar"><input aria-label="目标备份根目录" id="replicaPath" placeholder="目标备份根目录的完整路径"><button class="secondary" data-act="replicaRegister">登记副本</button></div>
    <div id="syncTargets" class="sub" aria-live="polite"></div></div>
    <section class="sync-group" id="syncGroup0">
    ${d.report?'<p class="sub">上一次的原图预览 · 确认后将处理预览中的所有页。</p>'+replicaSummary(d.report):''}
    <h3 class="sync-heading">原图增量同步</h3>
    <p class="sub">增量同步只处理当前原图和目录。回收区及旧版归档请使用完整迁移。首次核对已有内容，以后复用记录。完成后重新打开本页查看预览。</p>
    <label class="pick"><input type="checkbox" id="replicaDeep">下次预览时重新校验来源和目标原图</label>
    <div class="actions">${button('replicaPreview','预览增量分发','primary')}${button('replicaUnion','预览双向或多盘合并')}</div>
    <p class="sub">分发从当前库写入勾选的目标。合并还会将各盘独有原图补回当前库。同路径内容分叉时停止合并。</p>
    </section>
    <section class="sync-group" id="syncGroup1">${safetyControls(d)}</section>
    <section class="sync-group" id="syncGroup2">
    <h3 class="sync-heading">相册整理 <span class="pill caution">仅手动执行</span></h3>
    <p class="sub">勾选上方目标，单独同步自建相册、成员、评分、标签、收藏、备注和动态规则。确认后会在各盘写入含明文路径的整理快照。</p>
    <select id="syncPolicy" aria-label="整理同步策略"><option value="merge">智能合并 · 冲突保留目标</option><option value="add">仅添加</option><option value="source">来源覆盖 · 包括整理删除</option></select>
    <p class="alert warning" id="syncRisk" hidden>来源覆盖也会同步整理记录中的删除。请在预览中逐盘核对。</p>
    <label class="pick"><input id="syncDraft" type="checkbox">包含选片草稿</label>
    <div class="actions">${button('replicaAlbumPreview','预览整理差异')}${button('replicaAlbumUndo','预览撤销上次整理')}</div>
    </section>
    <details class="sync-changes"><summary>来源最近 30 次变更</summary>${d.history.map(e=>`<p>${esc(e.date)} · ${esc(e.kind)} · 新增 ${e.added} · 修改 ${e.changed}</p>`).join('')}</details>`)
  showSyncGroup(0)
}
let manualPlan,manualPreviewId=0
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
  const source=$('#syncPolicy')
  const undo=act==='replicaAlbumUndo'
  const id=++manualPreviewId, policy=source.value, draft=$('#syncDraft').checked
  const r=await call('replica',{action:undo?'albumUndo':'albumPreview',keys,policy,draft})
  if(id!==manualPreviewId||!source.isConnected||!$('dialog').open||$('#syncGroup2').hidden)return
  if(!sameDrives(keys)||source.value!==policy||$('#syncDraft').checked!==draft)
    return toast(uiLabel('目标或整理设置已变化，请重新预览。','Targets or options changed. Preview again.'))
  manualPlan={token:r.token,keys}
  showDialog(undo?'撤销整理同步':'核对相册整理',`<p>来源 · ${esc(replicaData.source)}　${undo?'恢复上次同步前的整理记录':esc($('#syncPolicy').selectedOptions[0].text)}</p>
   ${r.targets.map(t=>`<section class="panel"><h3>${esc(t.path)}</h3><p>标记变化 ${t.marks} 项 · 待关联 ${t.missing} 项 ${t.rules?' · 动态规则改变':''}${t.draft?' · 草稿改变':''}</p>${[...t.notes,...t.diffs].map(n=>'<p class="sub">'+esc(n)+'</p>').join('')}</section>`).join('')}
   <p class="alert">${icon('shield')}只写入整理索引和快照，原图保持不变。</p>
   <div class="actions">${button('dialogUp','取消')}${button('replicaAlbumCommit',undo?'确认撤销':'确认同步整理','primary')}</div>`,'#syncPolicy')
}

async function guardAction(act,index){
  if(act==='guardSample'){
    const count=+$('#drillCount').value
    close()
    return start('drill',{count})
  }
  const id=album.id
  if(act==='guardDrill'){
    close()
    return start('drill',{index,id})
  }
  const sourceStage=$('#largePhoto')
  const saving=act==='guardSave'
  const r=await call('photoSafety',{id,index,...(saving?{goal:+$('#guardGoal').value}:{})})
  if(album?.id!==id||!$('dialog').open||sourceStage&&!sourceStage.isConnected)return
  if(saving){
    toast('保护目标已保存，下次巡检生效')
    return
  }
  showDialog('副本与保护目标',`<p class="photo-path">${esc(r.name)}</p><small>备份时间 ${esc(r.date)} · 手机 ${esc(r.phone)}</small>
    <h3>有巡检通过记录的独立物理盘 · ${r.count} 份</h3>
    ${r.locations.map(m=>`<div class="setting"><div class="grow"><b>${esc(m.status)}</b><p class="photo-path">${esc(m.path)}</p><small>${m.last?'上次回读 '+esc(m.last):'没有回读记录'}</small></div></div>`).join('')}
    <p class="sub">按相同路径及内容匹配。历史记录不能作为删除依据。目标适用于同一手机的相同内容，只提高下次巡检的最低份数。</p>
    <div class="actions">${selectList('guardGoal','保护目标',[[0,'跟随全库'],[2,'至少 2 份'],[3,'至少 3 份'],[4,'至少 4 份'],[5,'至少 5 份']],r.goal)}
    ${button('guardSave','保存目标','primary','','data-i="'+index+'"')}${button('guardDrill','临时另存并核验','secondary','','data-i="'+index+'"')}
    ${button('dialogUp','返回预览','link')}</div>
    <details><summary>SHA-256</summary><p class="photo-path">${esc(r.sha)}</p></details>`, '#largePhoto,#sliceImage')
}

let unionData,unionRid,unionSeq=0
async function drawUnion(opts={}){
  const seq=++unionSeq
  const r=await call('unionView',{action:'page',id:state.unified,...opts})
  if(seq!==unionSeq||state.unified!==r.id||(opts.id&&!$('#unionGrid')))return
  unionData=r
  const disks=[['','全部位置'],...r.drives.map(d=>[esc(d.id),esc(d.path)])]
  const modes=[['all','全部内容'],['only','仅一个位置有'],['duplicate','多条路径'],['conflict','同路径冲突']]
  const count=r.drives.filter(d=>d.online).length
  showDialog('统一图库',`<div id="unionGrid">
    <details class="union-info"><summary>${count} / ${r.drives.length} 个位置在线 · 查看收录时间</summary>
      ${r.drives.map(d=>`<p>${d.online?'在线':'离线或待核对'} · ${esc(d.path)}<br>${num(d.items)} 条路径 · ${esc(d.seen||'尚未收录')}</p>`).join('')}
    </details>
    <p class="sub">按内容合并，点开查看所有路径。位置数含离线记录，不代表已校验的独立硬盘数。</p>
    ${placeholderOption('unionPlaceholders',r.placeholderCount,opts.placeholders)}
    <div class="union-find">
      <input id="unionQuery" maxlength="256" value="${esc(opts.term||'')}" placeholder="搜索所有原始路径或文件名">
      ${selectList('unionDisk','备份位置',disks,opts.disk||'')}
      ${selectList('unionFilter','内容类型',modes,opts.filter||'all')}
      ${button('unionFind','筛选','primary')}${button('unionRefresh','刷新索引')}
    </div>
    <div class="actions"><b>${num(r.total)} 项 · ${r.total?1+Math.floor(r.offset/r.limit):0} / ${Math.ceil(r.total/r.limit)} 页</b>
      ${button('unionPrev','上一页','secondary','',r.offset?'':'disabled')}
      ${button('unionNext','下一页','secondary','',r.offset+r.limit<r.total?'':'disabled')}</div>
    <div class="union-grid">${r.rows.map(a=>`<button class="union-tile" data-act="unionDetail" data-i="${a.rid}" title="${esc(a.name)}">
      <span class="union-image" data-union="${a.rid}">${a.kind}</span>
      <b>${esc(a.name.split('/').pop())}</b><small>${a.locations} 个位置 · ${num(a.paths)} 条路径</small>
      ${a.conflict?'<strong>同路径有不同版本</strong>':''}</button>`).join('')||'<p>暂无匹配内容。可调整筛选条件，或连接登记过的硬盘后刷新。</p>'}</div></div>`)
  if($('#unionPlaceholders'))$('#unionPlaceholders').onchange=()=>$('[data-act=unionFind]').click()
  $('#unionQuery').addEventListener('keydown',e=>{if(e.key==='Enter')$('[data-act=unionFind]').click()})
  loadUnionImages()
}
function loadUnionImages(){
  const id=unionData.id
  const queue=[...document.querySelectorAll('[data-union]:not([data-loaded])')]
  async function worker(){
    while(queue.length){
      const el=queue.shift()
      if(!el.isConnected||id!==unionData.id)return
      if(el.dataset.loaded)continue
      el.dataset.loaded='1'
      try{
        const r=await call('unionView',{id,action:'image',rid:+el.dataset.union,large:!!el.closest('#unionDetail')})
        const img=jpeg(r.data)
        img.alt=r.cached?'已缓存的预览':'原件预览'
        el.replaceChildren(img)
        el.title=img.alt
        const note=el.parentElement.querySelector('.union-caption')
        if(note)note.textContent=img.alt+' · '+r.edge+' px 档'
      }catch{el.textContent='暂无可用预览'}
    }
  }
  worker()
  worker()
}
async function unionAction(act,i){
  if(act==='unionOpen'||act==='unionRefresh'){
    const report=$('dialog').open&&act==='unionOpen'?reportFromDialog:runReport
    if(act==='unionRefresh')close()
    return report('unified',()=>drawUnion(),{})
  }
  const id=unionData.id
  if(act==='unionExport')return openDestination('union')
  if(act==='unionVideo'){
    const frame=$('#unionPlay'+i)
    const r=await call('video',{id,index:i})
    if(!frame.isConnected)return
    const video=document.createElement('video')
    video.controls=true
    video.src=r.url
    frame.replaceChildren(video)
    return video.play()
  }
  if(act==='unionDetail'){
    const r=await call('unionView',{id,action:'detail',rid:i})
    if(!$('#unionGrid')||id!==unionData.id)return
    unionRid=i
    const groups=new Map()
    for(const a of r.rows){
      if(!groups.has(a.sha))groups.set(a.sha,[])
      groups.get(a.sha).push(a)
    }
    const drives=new Map(unionData.drives.map(d=>[d.id,d]))
    showDialog('原件位置与版本对比',`<div id="unionDetail">
      <p>${groups.size} 种内容 · ${num(r.rows.length)} 条记录。显示相同内容的所有路径，以及同一手机在这些路径上的其他版本。离线位置以最近一次收录为准。</p>
      <div class="union-versions">${[...groups.values()].map((copies,j)=>{
        const a=copies[0]
        return `<article><b>版本 ${j+1} · ${size(a.bytes)}</b>
        <div class="union-image" data-union="${a.rid}">正在读取预览…</div><small class="union-caption"></small>
        ${a.kind==='视频'?`<div id="unionPlay${a.rid}">${button('unionVideo','播放在线原件','secondary','',`data-i="${a.rid}"`)}</div>`:''}
        <details><summary>SHA-256 · ${esc(a.sha.slice(0,10))}…</summary>${esc(a.sha)}</details>
        ${copies.map(row=>{
          const d=drives.get(row.member)
          return `<p>${d.online?'在线':'离线或待核对'} · ${esc(d.path)}<br><b>${esc(row.name)}</b><br>${esc(new Date(row.stamp*1000).toLocaleString())}</p>`
        }).join('')}</article>`
      }).join('')}</div>
      <div class="actions">${button('dialogUp','返回统一图库')}${button('unionExport',`校验并另存 ${groups.size} 个版本…`,'primary')}</div>
    </div>`,'#unionGrid')
    loadUnionImages()
    return
  }
  const offset=act==='unionFind'?0:unionData.offset+(act==='unionPrev'?-1:1)*unionData.limit
  return drawUnion({id,term:$('#unionQuery').value,disk:$('#unionDisk').value,filter:$('#unionFilter').value,placeholders:!!$('#unionPlaceholders')?.checked,offset})
}
