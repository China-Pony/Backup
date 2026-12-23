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
