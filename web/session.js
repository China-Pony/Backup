'use strict'
// Only read requests are retried. A lost response never resubmits an operation.
const windowId=crypto.randomUUID().replaceAll('-','')
let polling=false, pollErrors=0, closedApp=false, wakeSoon=false, probing=false
let restorePage=null, restoreStarted=false, restoreLocation='', remembered='', saveTimer
const issue=(kind,message)=>Object.assign(new Error(message),{kind})
function windowEvent(event) {
  if(!session || closedApp)return
  call('windowEvent',{event}).catch(()=>{})
}
function linkNotice(kind,message) {
  const panel=$('#linkStatus')
  if(panel.dataset.kind!==kind)windowEvent(kind||'restored')
  panel.dataset.kind=kind
  panel.hidden=!kind
  if(!kind){panel.replaceChildren();return}
  panel.innerHTML=`<div class="alert error"><span class="grow">${esc(message)}</span>
    ${kind==='exit'?'':button('retryLink','重新连接')}</div>`
}
async function pollFailure(err){
  const kind=err.kind||'render'
  pollErrors++
  if(kind==='render')revision=''
  const explanations={
    render:'界面更新失败。请刷新窗口，后台任务可继续运行。',
    session:'当前窗口的会话已失效，请重新打开备份助手。',
    http:'本地接口返回错误。'+err.message,
    timeout:'本地服务响应较慢，正在重新查询任务状态。',
    transport:'暂时无法连接本地服务，正在重试。请勿重复提交任务。'
  }
  linkNotice(kind,explanations[kind]||err.message)
  if((kind==='timeout'||kind==='transport')&&!probing){
    probing=true
    try{
      const r=await call('probe')
      if(r.ok&&pollErrors)linkNotice('timeout','本地服务仍在线，正在等待任务状态更新。')
    }catch{
      if(pollErrors>=3)linkNotice('transport','未收到本地服务响应。若新窗口已打开，请关闭此旧窗口。否则请重新启动备份助手。')
    }finally{probing=false}
  }
}
function schedulePoll(delay){
  clearTimeout(pollTimer)
  if(!closedApp)pollTimer=setTimeout(poll,delay)
}
function wakePage(){
  if(closedApp)return
  wakeSoon=true
  if(!pending&&!polling)schedulePoll(0)
}
function storePage(immediate=false) {
  if(immediate&&draftTimer)saveDraft()
  clearTimeout(saveTimer)
  if(!state||restorePage||!restoreStarted||closedApp||state.busy||!state.storage)return
  const page={view,top:Math.round(window.scrollY),gridTop:$('#virtualPane')?.scrollTop||0}
  if(view==='gallery'&&album)Object.assign(page,{photoQ,photoMonth,photoOrder,photoFilter,photoStart,virtualMode,collectionId,mobileScope})
  const stamp=state.locationId+JSON.stringify(page)
  if(stamp===remembered)return
  const save=()=>{
    if(state.locationId+JSON.stringify(page)!==stamp)return
    call('windowState',{page}).then(()=>remembered=stamp).catch(()=>{})
  }
  if(immediate)save()
  else saveTimer=setTimeout(save,350)
}
async function loadPage(stamp){
  if(restoreStarted||state.busy)return
  restoreStarted=true
  restoreLocation=state.locationId
  const old=await call('windowState').catch(()=>null)
  if(stamp!==serial||!old||!Object.hasOwn(title,old.view)||!state.storage||state.problem)return
  restorePage=old
  view=old.view
  revision=''
  if((view==='mobile'||(view==='gallery'&&old.mobileScope))&&!state.hasMobileIndex){
    try{await start('mobile',{browse:true,withCollections:view==='gallery'})}catch(e){restorePage=null;toast(e.message)}
  }else if(view==='gallery'&&state.albumDeferred){
    try{await action('start',{kind:'album',expand:state.album})}catch(e){restorePage=null;toast(e.message)}
  }else if(view==='gallery'&&!state.album){
    // Rebuild only the read-only album report. Never replay pending jobs.
    try{await start('album',{videos:true,paged:preferPages()&&!old.collectionId&&!old.photoQ&&!old.photoFilter})}catch(e){restorePage=null;toast(e.message)}
  }else if(view==='stats'&&!state.stats){
    try{await start('stats',{reuse:true})}catch(e){restorePage=null;toast(e.message)}
  }
}
function applyPage(){
  if(!restorePage||state.busy)return
  const old=restorePage
  restorePage=null
  if(state.locationId!==restoreLocation)return
  if(view==='gallery'&&album){
    mobileScope=old.mobileScope||''
    photoQ=old.photoQ||''
    photoMonth=old.photoMonth||''
    photoOrder=['new','old','big'].includes(old.photoOrder)?old.photoOrder:'new'
    photoFilter=old.photoFilter||''
    photoStart=old.photoStart||0
    virtualMode=old.virtualMode??null
    collectionId=album.collections?.some(c=>c.id===old.collectionId)?old.collectionId:''
  }
  requestAnimationFrame(()=>{
    if(old.view!==view||state.locationId!==restoreLocation)return
    window.scrollTo(0,old.top||0)
    if($('#virtualPane'))$('#virtualPane').scrollTop=old.gridTop||0
  })
}
async function exitApp(){
  clearTimeout(pollTimer)
  storePage(true)
  try {
    await call('exitApp')
    closedApp=true
    close()
    linkNotice('exit','后台已退出，可以关闭此窗口。')
    $('#page').replaceChildren()
  }catch(e){schedulePoll(450);throw e}
}
function observeWindow(){
  addEventListener('pageshow',e=>{if(e.persisted)wakePage()})
  addEventListener('focus',wakePage)
  addEventListener('online',wakePage)
  document.addEventListener('resume',()=>{windowEvent('resume');wakePage()})
  document.addEventListener('freeze',()=>{storePage(true);windowEvent('freeze')})
  document.addEventListener('visibilitychange',()=>{
    windowEvent(document.hidden?'hidden':'visible')
    if(document.hidden)storePage(true)
    else wakePage()
  })
  addEventListener('pagehide',e=>{
    storePage(true)
    if(!e.persisted)windowEvent('leaving')
  })
  for(const event of ['input','click','change','scroll'])
    document.addEventListener(event,()=>queueMicrotask(()=>storePage()),event==='scroll')
}

// Only keep transient UI state. Back must never replay an action or re-submit a plan.
const pageTrail=[]
let dialogTrail=[], hiddenPreview='', galleryBase, addOrigin, resultOrigin

function positionHere(){
  const active=document.activeElement
  return {top:window.scrollY,grid:$('#virtualPane')?.scrollTop||0,
    tabs:$('.album-tabs')?.scrollLeft||0,months:$('.timeline')?.scrollLeft||0,
    action:active?.dataset.act,index:active?.dataset.i}
}
function restorePosition(pos){
  if($('#virtualPane'))$('#virtualPane').scrollTop=pos.grid
  if($('.album-tabs'))$('.album-tabs').scrollLeft=pos.tabs
  if($('.timeline'))$('.timeline').scrollLeft=pos.months
  window.scrollTo(0,pos.top)
  const el=pos.action&&[...document.querySelectorAll('main [data-act]')].find(
    x=>x.dataset.act===pos.action&&x.dataset.i===pos.index)
  ;(el||$('#page')).focus({preventScroll:true})
}
function rememberPage(next,menu){
  if(menu)pageTrail.length=0
  else if(next!==view){
    pageTrail.push({view,pos:positionHere(),scope:view==='gallery'?mobileScope:'',search:$('#query')?.value})
    if(pageTrail.length>10)pageTrail.shift()
  }
}
function clearGalleryTrail(){
  galleryBase=addOrigin=resultOrigin=null
}
function clearNavigation(){
  pageTrail.length=0
  dialogTrail=[]
  clearGalleryTrail()
  hiddenPreview=''
  wanted=null
}
function galleryOrigin(){
  return {id:album.id,collectionId,addingId,mobileScope,photoQ,photoMonth,photoFilter,
    photoOrder,photoStart,virtualMode,pos:positionHere(),picks:[...picked]}
}
function returnGallery(origin,id='',keepPicks=false){
  if(!origin||!album||origin.id!==album.id||album.id!==state.album){
    if(album&&album.id===state.album)switchCollection(id)
    return
  }
  clearTimeout(photoTimeout)
  if(!keepPicks){
    if(draftTimer)saveDraft()
    resetPicked()
    for(const i of origin.picks){
      picked.add(i)
      pickedBytes+=album.items[i][1]
    }
  }
  ;({collectionId,addingId,mobileScope,photoQ,photoMonth,photoFilter,photoOrder,photoStart,virtualMode}=origin)
  if(!currentCollection())collectionId=''
  if(!addingTo())addingId=''
  aiResult=null
  revision=''
  paint()
  restorePosition(origin.pos)
  storePage()
}
function leaveAdd(){
  const origin=addOrigin
  addOrigin=null
  returnGallery(origin,addingId)
}
function leaveAnalysis(){
  const origin=resultOrigin
  resultOrigin=null
  aiResult=null
  returnGallery(origin,'',origin&&!origin.mobileScope&&!origin.collectionId&&!origin.addingId)
}
function pageReturn(){
  if(view==='gallery'&&album&&state.album===album.id&&!state.busy){
    if(aiResult)return ['本地智能相册',()=>{
      const search=aiResult.search
      leaveAnalysis()
      return visionPanel(search)
    }]
    if(addingTo())return ['相册',leaveAdd]
    if(currentCollection())return ['全部原件',()=>{
      const origin=galleryBase
      clearGalleryTrail()
      returnGallery(origin)
    }]
    if(!mobileScope&&(photoFilter||photoMonth||photoQ))return ['全部原件',()=>{
      photoFilter=photoMonth=photoQ=''
      photoStart=0
      revision=''
      paint()
      window.scrollTo(0,0)
    }]
    if(mobileScope&&pageTrail.at(-1)?.view!=='mobile')return [title.mobile,()=>go('mobile',true)]
  }
  if(view==='search'&&results)return ['查找首页',()=>{
    query=''
    offset=0
    results=null
    $('#query').value=''
    revision=''
    paint()
    $('#query').focus()
  }]
  if(view==='home'&&state.preview&&!state.busy&&hiddenPreview!==state.preview.id){
    if(!state.preview.mobile)return [title.home,()=>togglePreview(false)]
    if(pageTrail.at(-1)?.view!=='mobile')return [title.mobile,()=>go('mobile',true)]
  }
  if(view==='returnPhone'&&!state.busy){
    if(rtReport&&state.returnScan===rtReport.id&&rtFilter.mode==='selected')
      return ['检查结果',()=>rtChangeMode(rtPrevious)]
    if(state.returnResult&&state.returnResult!==rtHidden)return [title.returnPhone,()=>rtShowReceipt(false)]
  }
  const last=pageTrail.at(-1)
  if(last)return [title[last.view],()=>{
    pageTrail.pop()
    openMenu(false)
    restorePage=null
    view=last.view
    mobileScope=last.scope
    revision=''
    paint()
    if(last.search!=null&&$('#query'))$('#query').value=last.search
    restorePosition(last.pos)
    storePage()
  }]
}
function togglePreview(show){
  hiddenPreview=show?'':state.preview.id
  revision=''
  paint()
  window.scrollTo(0,0)
}
function drawPageBack(){
  const el=$('#pageBack'), target=pageReturn()
  el.hidden=!target
  if(!target)return
  const name=target[0]
  const label=state.language==='en'?'Back to '+(enLabels[name]||name):'返回'+name
  if(el.textContent!==label)el.innerHTML=icon('back')+esc(label)
}

// A child keeps its parent's actual controls, not HTML copied from their initial values.
// Only explicitly designated, non-confirmation panels may be parents.
function captureDialog(){
  const body=$('#dialogBody')
  const frame={view,location:state.locationId,heading:$('.lightroom')?'媒体预览':$('#dialog-title').textContent,
    nodes:[...body.childNodes],focus:document.activeElement,top:$('dialog').scrollTop,
    scroll:[...body.querySelectorAll('[id],.lib-tabs,.searchbar')].filter(e=>e.scrollTop||e.scrollLeft)
      .map(e=>[e,e.scrollTop,e.scrollLeft])}
  if($('#library'))frame.library={library,libRows,libPage,selected:new Set(selected)}
  if($('#vaultPath')&&!$('#vaultPassword'))frame.vault=true
  if($('#pcPicker'))frame.pc={pcFolder,pcDrives,comparing}
  if($('#visionPanel,#collectionTree,[data-act=mobileDiff],#largePhoto,#sliceImage'))frame.album=state.album
  return frame
}
function dialogBackLabel(){
  const name=dialogTrail.at(-1)?.heading||title[view]
  const el=$('[data-act=dialogBack]')
  if(!el)return
  el.title=state.language==='en'?'Back to '+(enLabels[name]||name):'返回'+name
  el.setAttribute('aria-label',el.title)
}
function backDialog(){
  for(const video of document.querySelectorAll('#unionDetail video'))video.pause()
  const frame=dialogTrail.pop()
  if(!frame)return close()
  if(frame.view!==view||frame.location!==state.locationId||
      frame.album&&state.album!==frame.album||
      frame.library&&frame.library.library.id!==state.versions){
    close()
    return toast('内容已变化，请重新打开。')
  }
  if($('#pcPicker'))pcRequest++
  if($('#picker')){browsing++;loading=false}
  if($('.version-image')){URL.revokeObjectURL(imageUrl);imageUrl=null}
  if($('[data-act=replicaAlbumCommit]'))manualPlan=null
  if($('#collectionExport'))exportPreview=null
  if(frame.library)({library,libRows,libPage,selected}=frame.library)
  if(frame.vault)vaultSelection=null
  if(frame.pc)({pcFolder,pcDrives,comparing}=frame.pc)
  if(viewerRoot&&$('.lightroom'))leaveViewer()
  $('#dialogBody').replaceChildren(...frame.nodes)
  if($('#mediaTasks'))mediaJobRefresh().catch(e=>toast(e.message))
  if($('.lightroom'))lightbox(photoIndex)
  if($('#unionGrid,#unionDetail'))loadUnionImages()
  dialogBackLabel()
  $('dialog').scrollTop=frame.top
  for(const [el,top,left] of frame.scroll){el.scrollTop=top;el.scrollLeft=left}
  const focus=frame.focus?.isConnected&&!frame.focus.disabled?frame.focus:$('#dialog-title')
  focus.focus({preventScroll:true})
}
async function reportFromDialog(kind,open,params){
  const back=[...dialogTrail,captureDialog()]
  const source=back.at(-1)
  close()
  return runReport(kind,async()=>{
    if(source.view!==view||source.location!==state.locationId)return
    await open()
    if(!$('dialog').open||source.view!==view||source.location!==state.locationId)return
    dialogTrail=back
    dialogBackLabel()
  },params)
}
document.addEventListener('keydown',e=>{
  if(e.defaultPrevented||e.isComposing)return
  const dialog=$('dialog')
  if(e.altKey&&e.key==='ArrowLeft'&&!e.ctrlKey&&!e.shiftKey&&!e.metaKey){
    if(dialog.open){e.preventDefault();backDialog()}
    else{
      const target=pageReturn()
      if(target){e.preventDefault();$('#pageBack').click()}
    }
  }
})
document.querySelector('dialog').addEventListener('cancel',e=>{
  if(dialogTrail.length){e.preventDefault();backDialog()}
})

// Workspace navigation, keyboard access and progress display.

// Store only view preferences, never device identifiers, selections or album paths.
function uiPreference(key, fallback, value) {
  try {
    if(value!==undefined) localStorage.setItem('backup.ui.'+key, value)
    else return localStorage.getItem('backup.ui.'+key) ?? fallback
  } catch {}
  return fallback
}
const uiLabel=(zh,en)=>state?.language==='en'?en:zh

function setRail(compact) {
  document.documentElement.classList.toggle('compact-rail',compact)
  const toggle=$('#railToggle')
  toggle.setAttribute('aria-expanded',String(!compact))
  toggle.title=compact?uiLabel('展开侧栏','Expand navigation'):uiLabel('收起侧栏','Collapse navigation')
  toggle.setAttribute('aria-label',toggle.title)
}
function setupWorkspace(){
  for(const link of document.querySelectorAll('[data-nav],.help')){
    const label=document.createElement('span')
    label.className='nav-name'
    label.append(link.lastChild)
    link.append(label)
  }
  setRail(uiPreference('rail','wide')==='compact')
  $('#railToggle').onclick=()=>{
    const compact=!document.documentElement.classList.contains('compact-rail')
    setRail(compact)
    uiPreference('rail','wide',compact?'compact':'wide')
  }
  $('#jump').onclick=showJump
  $('#miniJob').onclick=()=>{
    $('#activity').scrollIntoView({block:'start'})
    $('#activity').focus({preventScroll:true})
  }
  const observer=new IntersectionObserver(([entry])=>{
    $('#miniJob').hidden=!entry.target.childElementCount||entry.boundingClientRect.bottom>0
  })
  observer.observe($('#activity'))
}
function labelWorkspace(){
  const label=uiLabel('快速前往','Quick jump')
  $('#jump').title=label+' (Ctrl+K)'
  $('#jump').setAttribute('aria-label',label)
  setRail(document.documentElement.classList.contains('compact-rail'))
  for(const link of document.querySelectorAll('[data-nav],.help')){
    const text=link.dataset.nav?title[link.dataset.nav]:'使用帮助'
    link.title=uiLabel(text,enLabels[text]||text)
    link.setAttribute('aria-label',link.title)
  }
}

// Quick jump navigates only. Even matching a command such as "mirror" cannot start it.
const jumpWords={
  home:'目录 只增不删 镜像 扫描 备份位置 自动 校验 扫描手机 drive source destination backup',
  phone:'连接 设备 USB WiFi adb 配对 电量 无线 mobile',
  returnPhone:'找回 写回 已删 原路径 手机恢复 recover restore',
  mobile:'同步手机相册 微信 截图 相机 phone albums',
  gallery:'原图 照片 视频 新建相册 选片 标签 收藏 智能相册 搜图 导出 library photos',
  stats:'容量 文件数 覆盖率 空间 占用 statistics',
  history:'批次 历史版本 回收区 旧版 归档 recycle',
  search:'文件名 查找 恢复到电脑 另存 搜索 find',
  tools:'管理 工具 检查 维护 tools',
  settings:'外观 偏好 主题 深色 浅色 帮助 语言 更新 诊断 退出 settings'
}
let jumpTargets=[], jumpMatches=[], jumpIndex=0
function showJump(){
  if(!state||$('dialog').open) return
  openMenu(false)
  jumpTargets=Array.from(document.querySelectorAll('[data-nav]'),link=>{
    const name=title[link.dataset.nav]
    return {view:link.dataset.nav,name,words:jumpWords[link.dataset.nav],symbol:link.querySelector('.ico').outerHTML}
  })
  const template=document.createElement('template')
  template.innerHTML=tools()
  for(const row of template.content.querySelectorAll('.toolsRow')){
    const name=row.querySelector('h3').textContent
    const words=(row.querySelector('[data-act=replicaOpen]')?'同步 迁移 多块硬盘 安全巡检 整理 副本 sync ':'')+row.querySelector('p').textContent+' '+Array.from(row.querySelectorAll('button'),b=>b.textContent).join(' ')
    jumpTargets.push({view:'tools',name,tool:true,words,symbol:row.querySelector('.ico').outerHTML})
  }
  showDialog('快速前往',`<div id="jumpPanel">
    <div class="jump-input">${icon('search')}<input id="jumpQuery" type="search" role="combobox" aria-expanded="true"
        aria-controls="jumpRows" aria-autocomplete="list" autocomplete="off" spellcheck="false"
        placeholder="${uiLabel('搜索页面和工具，例如「多盘」「找回」「主题」','Search pages and tools')}"></div>
    <div id="jumpRows" role="listbox" aria-label="${uiLabel('页面和工具','Pages and tools')}"></div>
    <p class="sub">${uiLabel('↑ ↓ 选择　 Enter 前往　 Esc 关闭','↑ ↓ Select　 Enter Open　 Esc Close')}</p></div>`)
  $('#jumpQuery').oninput=jumpFilter
  $('#jumpQuery').onkeydown=e=>{
    if(e.isComposing||e.keyCode===229)return
    if(e.key==='Escape'){
      e.preventDefault()
      close()
      return
    }
    if(!jumpMatches.length)return
    if(e.key==='Enter'){
      e.preventDefault()
      jumpTo(jumpIndex)
    }else if(['ArrowDown','ArrowUp'].includes(e.key)){
      e.preventDefault()
      jumpIndex=(jumpIndex+(e.key==='ArrowUp'?-1:1)+jumpMatches.length)%jumpMatches.length
      markJump()
    }
  }
  jumpFilter()
  $('#jumpQuery').focus()
}
function jumpFilter(){
  const q=$('#jumpQuery').value.trim().toLowerCase().split(/\s+/)
  const byName=[], byDescription=[]
  for(const t of jumpTargets){
    const name=[t.name,enLabels[t.name]||''].join(' ').toLowerCase()
    const text=name+' '+t.words.toLowerCase()
    if(q.every(v=>name.includes(v))) byName.push(t)
    else if(q.every(v=>text.includes(v))) byDescription.push(t)
  }
  jumpMatches=byName.concat(byDescription)
  jumpIndex=0
  $('#jumpRows').innerHTML=jumpMatches.map((t,i)=>button('jumpTo',
    t.symbol+'<span class="grow">'+esc(t.name)+'</span><small>'+(t.tool?'备份工具':'页面')+'</small>'+icon('arrow'),
    'jump-choice','',`tabindex="-1" role="option" id="jump-${i}" data-i="${i}"`)).join('')||
    '<p class="jump-empty" role="status">'+uiLabel('没有匹配的页面或工具','No matching page or tool')+'</p>'
  markJump()
}
function markJump(){
  const input=$('#jumpQuery')
  input.removeAttribute('aria-activedescendant')
  for(const row of document.querySelectorAll('.jump-choice')){
    const active=+row.dataset.i===jumpIndex
    row.setAttribute('aria-selected',String(active))
    if(active){
      row.scrollIntoView({block:'nearest'})
      input.setAttribute('aria-activedescendant',row.id)
    }
  }
}
function jumpTo(index){
  const target=jumpMatches[index]
  if(!target||!$('#jumpPanel'))return
  close()
  toolSection=-1
  if(target.view==='tools') toolQuery=target.tool?uiLabel(target.name,enLabels[target.name]||target.name):''
  go(target.view)
  if(target.tool) $('#toolQuery').focus()
  else $('#page').focus({preventScroll:true})
}
document.addEventListener('keydown',e=>{
  if(e.defaultPrevented||e.isComposing||e.altKey||e.shiftKey||$('dialog').open||!state)return
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
    e.preventDefault()
    showJump()
  }
})

// Sample the stage speed already reported by the backend. Discard earlier stages and long gaps.
let speedTrace=null
function stageChart(job){
  if(!['backup','auto'].includes(job.kind)||!job.size||job.waiting||job.stopping){
    speedTrace=null
    return ''
  }
  const phase=JSON.stringify([job.label,job.index,job.size,job.kind])
  const now=performance.now()
  if(!speedTrace||speedTrace.phase!==phase||now-speedTrace.time>8000||job.done<speedTrace.done)
    speedTrace={phase,done:0,time:-Infinity,values:[]}
  if(now-speedTrace.time>=480){
    speedTrace.values.push(Math.max(0,job.speed||0))
    speedTrace.time=now
    speedTrace.done=job.done
    if(speedTrace.values.length>40) speedTrace.values.shift()
  }
  const values=speedTrace.values, max=Math.max(1,...values)
  const points=values.map((v,i)=>(i*390/Math.max(1,values.length-1)).toFixed(1)+','+(49-v/max*42)).join(' ')
  return `<div class="stage-chart"><div><small>本阶段平均速度</small>
   <strong>${job.speed?size(job.speed)+'/s':'—'}</strong>
   <small>${uiLabel('最近采样','Recent samples')} · ${values.length}</small></div>
   <svg viewBox="0 0 390 52" preserveAspectRatio="none" aria-hidden="true">
     <path d="M0 8H390M0 29H390M0 50H390" stroke="var(--edge)" stroke-dasharray="3 4"/>
     ${values.length>1?`<polygon points="0,50 ${points} 390,50" fill="currentColor" opacity=".11"/>
     <polyline points="${points}" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke"/>`:''}
   </svg></div>`
}
let selectionAbove=false
const selectionObserver=new IntersectionObserver(entries=>{
  const bar=$('#selectionBar')
  for(const entry of entries)if(bar===entry.target){
    selectionAbove=entry.boundingClientRect.bottom<=0
    $('#toSelection').hidden=!picked.size||!selectionAbove
  }
})
function observeSelection(){
  selectionObserver.disconnect()
  selectionAbove=false
  $('#toSelection').hidden=true
  if($('#selectionBar'))selectionObserver.observe($('#selectionBar'))
}
function updateMiniJob(j,pct){
  $('#miniJob').hidden=$('#activity').getBoundingClientRect().bottom>0
  $('#miniJob').innerHTML=icon('speed')+'<span>'+esc(j.label)+'</span>'+(j.size?'<b>'+pct+'%</b>':'')+icon('up')
}
