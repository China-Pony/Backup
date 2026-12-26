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
  if(view==='mobile'||(view==='gallery'&&old.mobileScope)){
    try{await start('mobile')}catch(e){restorePage=null;toast(e.message)}
  }else if(view==='gallery'&&!state.album){
    // Rebuild only the read-only album report. Never replay pending jobs.
    try{await start('album',{videos:true})}catch(e){restorePage=null;toast(e.message)}
  }else if(view==='stats'&&!state.stats){
    restorePage=null
    view='home'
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
  const frame={view,location:state.locationId,heading:$('#dialog-title').textContent,
    nodes:[...body.childNodes],focus:document.activeElement,top:$('dialog').scrollTop,
    scroll:[...body.querySelectorAll('[id],.lib-tabs,.searchbar')].filter(e=>e.scrollTop||e.scrollLeft)
      .map(e=>[e,e.scrollTop,e.scrollLeft])}
  if($('#library'))frame.library={library,libRows,libPage,selected:new Set(selected)}
  if($('#vaultPath')&&!$('#vaultPassword'))frame.vault=true
  if($('#pcPicker'))frame.pc={pcFolder,pcDrives,comparing}
  if($('#visionPanel,#collectionTree,[data-act=mobileDiff]'))frame.album=state.album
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
  $('#dialogBody').replaceChildren(...frame.nodes)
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
