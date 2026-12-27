'use strict'
const $ = (s) => document.querySelector(s)
const session = /^#[0-9a-f]{64}$/.test(location.hash) ? location.hash.slice(1) : sessionStorage.getItem('key')
sessionStorage.setItem('key', session)
history.replaceState(null, '', '/')
const paths = {
  rail: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 4v16',
  play: 'M7 4l13 8-13 8Z',
  up: 'M12 20V4M5 11l7-7 7 7',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  layers: 'm2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  bin: 'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  fit: 'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  chart: 'M3 3v18h18M7 17v-5m5 5V6m5 11V9',
  home: 'M3 10 12 3l9 7v10H3z M9 20v-7h6v7',
  archive: 'M3 4h18v5H3z M5 9v11h14V9 M10 13h4',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  phone: 'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4Q5 2 7 2 M11 18h2',
  tool: 'M20 4a6 6 0 0 1-7 8L6 20a2 2 0 1 1-3-3l8-7a6 6 0 0 1 8-7l-5 5 2 2 5-5',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 4 3q-1 .5-1 2 M12 17h.01',
  drive: 'M3 13 6 4h12l3 9 M3 13h18v7H3z M7 16.5h.1M11 16.5h.1',
  folder: 'M2 6q0-2 2-2h6l2 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z M3 10h18',
  photo: 'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5Q3 3 5 3 M3 17l6-6 5 5 3-3 4 4 M16 8a1 1 0 1 0 .01 0',
  shield: 'M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 12l3 3 5-6',
  check: 'M5 12l4 5L20 6',
  more: 'M9 5l7 7-7 7',
  back: 'M15 5l-7 7 7 7',
  refresh: 'M21 11a9 9 0 0 0-16-5L3 9m0-6v6h6M3 13a9 9 0 0 0 16 5l2-3m0 6v-6h-6',
  sliders: 'M3 6h4m4 0h10M3 12h11m4 0h3M3 18h6m4 0h8 M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M13 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  arrow: 'M3 12h18m-7-7 7 7-7 7',
  close: 'M5 5l14 14M19 5 5 19',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 6v6l4 2',
  speed: 'M3 18a10 10 0 1 1 18 0H3 M12 15l5-6 M6 12h1M11 7l1 1',
  down: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  cable: 'M8 3v5m8-5v5M5 8h14v2q0 7-7 7t-7-7z M12 17v5',
  battery: 'M2 6h17v12H2z M22 10v4M6 10v4M10 10v4M14 10v4',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 11v6M12 7h.01',
}
const icon = (i) => `<svg class="ico${i==='more'?' chevron':''}" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[i]}"/></svg>`
document.querySelectorAll('[data-icon]').forEach((el) => (el.outerHTML = icon(el.dataset.icon)))
const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (k) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[k],
  )
const size = (n) => {
  if (!n) return '0 B'
  const i = Math.max(0, Math.min(4, Math.floor(Math.log10(n) / 3)))
  return +(n / 1000 ** i).toFixed(i === 0 ? 0 : 2) + ' ' + ['B', 'KB', 'MB', 'GB', 'TB'][i]
}
const num = (n) => Number(n).toLocaleString('zh-CN')
const gib = (bytes) => (bytes / 2 ** 30).toFixed(2) + ' GiB'
const diskFree = (disk) => disk ? gib(disk.free) + '（' + size(disk.free) + '）' : '暂时无法读取'
const date = (s) => (s ? s.slice(0, 16).replace('T', ' ') : '早期备份')
function duration(seconds) {
  if (seconds < 60) return seconds + ' 秒'
  const mins = Math.floor(seconds / 60)
  if (mins < 60) return mins + ' 分钟' + (seconds % 60 ? ' ' + (seconds % 60) + ' 秒' : '')
  return Math.floor(mins / 60) + ' 小时' + (mins % 60 ? ' ' + (mins % 60) + ' 分' : '')
}
function timeRange({ low, high }) {
  if (high < 60) return '不到 1 分钟'
  const step = low >= 1800 ? 300 : 60
  const from = Math.floor(low / step) * step
  const to = Math.ceil(high / step) * step
  return from ? duration(from) + ' 至 ' + duration(to) : duration(to) + ' 以内'
}
function finishTime(seconds) {
  const now = new Date()
  const end = new Date(now.getTime() + seconds * 1000)
  const tomorrow = new Date(now)
  tomorrow.setDate(now.getDate() + 1)
  const day = end.toDateString() === now.toDateString() ? ''
    : end.toDateString() === tomorrow.toDateString() ? '明天 '
    : (end.getMonth() + 1) + ' 月 ' + end.getDate() + ' 日 '
  return day + end.toTimeString().slice(0, 5)
}
const statusNames = {
  checking: '正在检测',
  missing: 'ADB 待配置',
  paused: '连接已暂停',
  online: '手机已连接',
  offline: '未连接手机',
  authorize: '等待手机授权',
  multiple: '多台设备',
  interrupted: '连接中断',
}
const descriptions = { original: '逐文件核对手机原件', disk: '写入后回读校验', fast: '写入时计算摘要' }
const checkLabel = () => state.mode === 'mirror' ? '镜像逐文件核对原件' : descriptions[state.check]
const labels = {
  DCIM: '相机与截图',
  Pictures: '图片',
  Movies: '视频',
  Download: '下载',
  'Android/media': '应用媒体',
  'Tencent/MicroMsg/WeiXin': '微信',
  'MIUI/Gallery/cloud/owner': '小米相册',
}
let state,
  view = 'home',
  revision = '',
  serial = 0,
  toastTimer,
  pollTimer,
  historyPage = 0
let query = '',
  results = null,
  offset = 0,
  chooser = [],
  parent = '',
  subfolders = [],
  allFiles = false,
  choiceError = '',
  pending = false
const title = {
  home: '备份概览',
  phone: '手机管理',
  returnPhone:'恢复到手机',
  mobile: '手机相册',
  gallery: '照片浏览',
  stats: '统计中心',
  history: '备份记录',
  search: '查找与恢复',
  tools: '备份工具', settings:'设置中心',
}
const disabled = () => (state.busy ? 'disabled' : '')
const button = (act, text, css = 'secondary', symbol = '', extra = '') =>
  `<button class="${css}" data-act="${act}" ${extra}>${symbol ? icon(symbol) : ''}${text}</button>`
const box = (symbol, color = '') => `<span class="iconbox ${color}">${icon(symbol)}</span>`
const empty = (heading, desc) => `<div class="empty">
<svg width="92" height="68" viewBox="0 0 92 68" fill="none" aria-hidden="true">
<ellipse cx="46" cy="60" rx="32" ry="4" fill="#e6eeeb"/>
<path d="M17 47V20q0-4 4-4h18l6 6h27q3 0 3 4v24" stroke="#84b3a4" stroke-width="1.5" fill="#d1eae1"/>
<g transform="rotate(9 50 25)"><rect x="32" y="8" width="37" height="33" rx="3" stroke="#8eb9ae" stroke-width="1.3" fill="white"/><circle cx="57" cy="17" r="4" fill="#efbe6c"/><path d="m35 35 11-14 7 8 5-5 8 11" fill="#80baa9"/></g>
<path d="M14 31q0-3 4-3h57q3 0 3 3l-4 23q-1 4-5 4H23q-4 0-5-4z" fill="#e8f5ef" stroke="#86b4a7" stroke-width="1.5"/>
<path d="M41 39h11" stroke="#75a99a" stroke-width="3" stroke-linecap="round"/>
</svg><h3>${heading}</h3><p>${desc}</p></div>`
async function call(op, data = {}) {
  const timeout={state:15000,ping:20000,probe:3000,windowState:5000,report:60000}[op]
  const controller=new AbortController()
  const timer=timeout?setTimeout(()=>controller.abort(),timeout):null
  try{
    const r=await fetch('/api',{
      method:'POST',signal:controller.signal,keepalive:op==='windowEvent'||op==='windowState'||
        (op==='collection'&&data.action==='draft'&&data.selection?.length<40000),
      headers:{'Content-Type':'application/json','X-Session':session,'X-Window':windowId},
      body:JSON.stringify({op,locationId:state?.locationId,...data})
    })
    if(r.status===403)throw issue('session','会话已失效，请重新打开备份助手。')
    if(r.ok&&(op==='detailImage'||op==='returnPixels'))return await r.blob()
    const body=await r.json()
    if(!r.ok)throw issue('http',body.error||'本地接口返回异常。')
    return body
  }catch(e){
    if(e.kind)throw e
    if(e.name==='AbortError')throw issue('timeout','等待本地服务响应超时。')
    if(e.name==='SyntaxError')throw issue('http','本地服务返回的数据格式异常。')
    throw issue('transport','与本地服务通信失败，请先确认操作结果。')
  }finally{clearTimeout(timer)}
}
function toast(msg) {
  const node = $('dialog').open ? $('#feedback') : $('#toast')
  node.hidden = false
  node.textContent = msg
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (node.hidden = true), 4800)
}
function showDialog(heading, body, from='') {
  if (!$('dialog').open) dialogTrail=[]
  else if(from&&$('#dialogBody').querySelector(from)){
    dialogTrail.push(captureDialog())
    if(dialogTrail.length>10)dialogTrail.shift()
  }
  $('#dialogBody').innerHTML =
    `<div class="headline">${button('dialogBack','返回','back-link','back','aria-keyshortcuts="Alt+ArrowLeft"')}<h2 id="dialog-title">${heading}</h2>${button('close', '', 'circle', 'close', 'aria-label="关闭"')}</div>${body}<p id="feedback" role="alert" hidden></p>`
  dialogBackLabel()
  $('dialog').scrollTop=0
  if (!$('dialog').open) $('dialog').showModal()
  for (const el of document.querySelectorAll('dialog input[placeholder]:not([aria-label])')) el.setAttribute('aria-label',el.placeholder)
  $('#dialog-title').tabIndex=-1
  $('#dialog-title').focus({preventScroll:true})
}
const close = () => {
  for(const video of document.querySelectorAll('#unionDetail video'))video.pause()
  dialogTrail=[]
  $('dialog').close()
}
const restoreIntro='核对电脑备份中在原路径找不到的文件，选定后再写回原手机。'
function openMenu(open) {
  $('aside').classList.toggle('expanded',open)
  $('#menu').setAttribute('aria-expanded',String(open))
}
$('#menu').onclick=()=>openMenu(!$('aside').classList.contains('expanded'))
document.addEventListener('keydown',e=>{
  if (e.key==='Escape' && $('aside').classList.contains('expanded')) {
    openMenu(false)
    $('#menu').focus()
  }
})
let hiddenMessage='', diskMarkup='', noticeMarkup=''
function updatePower(s) {
  const status=s.armed?'本次备份成功后将倒计时关机。':s.countdown!=null?'电脑将在约 '+s.countdown+' 秒后关机，请保存工作。':''
  const pane=$('#power')
  if (!status) return pane.replaceChildren()
  if (!pane.firstChild) pane.innerHTML=`<div class="alert error">${icon('clock')}<b class="grow"></b>${button('cancelPower','取消关机','secondary')}</div>`
  pane.querySelector('b').textContent=status
}
function go(next,menu=false) {
  rememberPage(next,menu)
  if(menu&&next==='history') { historyPage=0; batchTerm=''; batchKind='all' }
  if(menu&&next==='tools') { toolQuery=''; toolSection=-1 }
  openMenu(false)
  restorePage=null
  if(next!=='gallery') { mobileScope=''; showGalleryTools=false }
  view = next
  // When navigating during a long check, load the requested read-only view
  // once that task finishes. Never repeat an interrupted task or launch a write.
  pendingLibrary=state.busy&&['mobile','gallery','stats'].includes(next)&&
    ({mobile:'mobile',gallery:'album',stats:'stats'})[next]!==state.job?.kind?next:''
  revision = ''
  paint()
  window.scrollTo(0, 0)
  storePage()
  if(next==='returnPhone'&&state.autoRestoreCheck!==false&&rtReady()&&!state.returnScan&&!state.returnResult)start('returnScan').catch(e=>toast(e.message))
  if(next==='mobile'&&!state.busy&&(!state.hasMobileIndex||state.preview?.mobile))
    start('mobile',{browse:true}).catch(e=>toast(e.message))
  if(next==='gallery'&&!state.busy){
    if(state.albumDeferred)action('start',{kind:'album',expand:state.album}).catch(e=>toast(e.message))
    else if(!state.album)start('album',{videos:true,paged:preferPages()}).catch(e=>toast(e.message))
  }
  if(next==='stats'&&!state.stats&&!state.busy)start('stats',{reuse:true}).catch(e=>toast(e.message))
  if(!state.busy&&!pending&&(
      (['mobile','gallery'].includes(next)&&state.album&&state.album!==album?.id)||
      (next==='stats'&&state.stats&&dashboard?.id!==state.stats)||
      (next==='returnPhone'&&state.returnScan&&rtReport?.id!==state.returnScan)))wakePage()
}
let showPlaceholders=false
let scanStrategy='standard'
let pendingLibrary=''
async function update(op = 'state', data = {}) {
  const stamp = ++serial
  const next = await call(op, data)
  if (stamp !== serial) return
  if(state&&(state.locationId!==next.locationId||state.mode!==next.mode||state.allFiles!==next.allFiles)){
    scanStrategy='standard'
  }
  if (state && state.locationId !== next.locationId) {
    showPlaceholders=false
    clearNavigation()
    pendingLibrary=next.profileLocation===next.locationId&&['gallery','mobile'].includes(view)?view:''
    mobileScope=''
    results = null
    historyPage = offset = 0
    batchTerm=''
    batchKind='all'
    findSerial++
    revision = ''
    if ($('dialog').open && !$('#pcPicker')) close()
  }
  if (state?.space && state.space!==next.space && reportData?.id===state.space && $('dialog').open && $('#detailRows')) close()
  if(state && (state.preview?.id!==next.preview?.id||state.album!==next.album))hiddenPreview=''
  if (state?.album && state.album!==next.album) {
    clearGalleryTrail()
    album=null
    nearby.clear()
    filmCache.clear()
    clearThumbnailMemory()
    photoRangeKey=''
    photoRangeAnalysis=filteredSelection=null
    photoRows=[]
    aiResult=null
    if($('#visionPanel')) close()
    clearTimeout(draftTimer)
    draftTimer=null
    if($('#studioEdit,#comparePhotos,#catalogFile')) close()
    resetPicked()
    collectionId=addingId=''
    if($('#collectionEdit,#collectionExport')||($('#pcPicker')&&comparing==='collection')) close()
    photoQ=photoMonth=photoFilter=''
    photoStart=0
    if ($('#largePhoto')) close()
  }
  const enteredOnline=state?.connection!=='online'&&next.connection==='online'
  if((state?.returnScan!==next.returnScan||state?.returnPlan!==next.returnPlan)&&$('#rtConfirm,#rtMedia'))close()
  state = next
  await loadPage(stamp)
  if(stamp!==serial)return
  if(pendingLibrary&&!state.busy){
    const target=pendingLibrary
    pendingLibrary=''
    if(target===view&&!state.problem&&state.storage){
      if(view==='stats'&&!state.stats){
        await start('stats',{reuse:true})
        return
      }
      if(!state.preview&&(view==='mobile'?!state.hasMobileIndex:view==='gallery'&&!state.album)){
        await start(view==='mobile'?'mobile':'album',{videos:true,browse:true})
        return
      }
    }
  }
  setLanguage(state.language)
  if(state.updates&&!checkedRelease&&!state.busy){
    checkedRelease=true
    checkRelease(false).catch(()=>{})
  }
  if(view==='stats'&&enteredOnline&&!state.busy&&!state.stats&&!state.problem&&state.storage&&op==='ping'){
    await start('stats',{reuse:true})
    return
  }
  if(view==='gallery'&&!state.busy&&state.albumDeferred&&state.job?.kind==='mobile'){
    await action('start',{kind:'album',expand:state.album})
    return
  }
  if (['gallery','mobile'].includes(view) && state.album && (state.album!==album?.id||state.collectionVersion!==album?.collectionVersion) && !state.busy) {
    const report=await call('report',{kind:'album',id:state.album})
    if (stamp!==serial) return
    if(album?.id===report.id&&album.collectionVersion!==report.collectionVersion){
      clearGalleryTrail()
      resetPicked()
      if($('#largePhoto')) close()
      if($('#collectionEdit,#collectionExport')||($('#pcPicker')&&comparing==='collection')) close()
    }
    if(report.id!==album?.id)resetMobile()
    album=report
    if(!currentCollection()) collectionId=''
    if(!addingTo()) addingId=''
    revision=''
  }
  if (state.stats && state.stats!==dashboard?.id && !state.busy && view==='stats') {
    const report=await call('report',{kind:'stats',id:state.stats})
    if (stamp!==serial) return
    dashboard=report
    revision=''
  }
  if(view==='returnPhone'&&!state.busy){
    if(enteredOnline&&state.autoRestoreCheck!==false&&rtReady()&&!state.returnScan&&!state.returnResult&&op!=='start'){
      await start('returnScan')
      return
    }
    await rtLoad(stamp)
    if(stamp!==serial)return
  }
  applyPage()
  paint()
  if(!state.busy&&wanted&&state.job?.kind===wanted.kind&&state.job.status!=='success')wanted=null
  if (!state.busy && !pendingReportOpen && wanted && state.job?.status==='success' &&
      state.job.kind===wanted.kind && !$('dialog').open) {
    const request=wanted
    wanted=null
    pendingReportOpen=true
    try { await request.open() } catch(e) {toast(e.message)} finally {pendingReportOpen=false}
  }
}
async function poll() {
  if(polling||pending||closedApp)return
  polling=true
  const force=wakeSoon||pollErrors>0
  wakeSoon=false
  try {
    await update(force||!state||state.busy||$('#picker')?'state':'ping')
    if(pollErrors){pollErrors=0;linkNotice('','')}
    storePage()
    if (state?.storage && !state.busy && !pending && (monitorId!==state.locationId || Date.now()>monitorAt)) {
      monitorId=state.locationId
      monitorAt=Date.now()+301000
      call('health').catch(()=>{})
    }
  } catch (e) {
    await pollFailure(e)
  } finally {
    polling=false
    const fast=state?.busy&&['album','mobile','stats','returnScan','refresh'].includes(state.job?.kind)&&state.job.elapsed<2
    if(!pending)schedulePoll(wakeSoon?0:pollErrors?Math.min(12000,800*2**Math.min(pollErrors,4)):fast?150:state?.busy?550:2800)
  }
}
let monitorId='', monitorAt=0
async function action(op, data = {}) {
  pending = true
  clearTimeout(pollTimer)
  try {
    await update(op, data)
  } finally {
    pending = false
    schedulePoll(state?.busy&&['album','mobile','stats','returnScan','refresh'].includes(state.job?.kind)?90:450)
  }
}
function start(kind, extra = {}) {
  if(kind==='album'&&view==='gallery'&&mobileScope)kind='mobile'
  return action('start', { kind, ...extra })
}
function plannedTime(p) {
  if (!p.estimate) return ''
  const source = p.estimate.calibrated ? '参考本机历史速度' : '按参考速度粗估'
  return `<div class="timing">
    <div class="label">${icon('clock')}<span>预计耗时</span><strong>${timeRange(p.estimate)}</strong></div>
    <div class="sub">${p.packs ? num(p.packs)+' 个临时分包 · '+(p.partial ? '续传包核对手机原件' : checkLabel()) : '本地处理并核对原件'} · ${source}，开始后实时调整</div>
  </div>`
}
function liveTime(job) {
  if (!['backup','auto'].includes(job.kind) || job.stopping) return ''
  const seconds = job.remaining
  let text = job.waiting ? `第 ${job.retries} 次重连 · 请接回原手机并解锁（等待 ${job.waitSeconds} 秒）` : '正在估算整次备份时间…'
  if (!job.waiting&&seconds === null) text = '等待进度更新，暂时无法估算'
  if (!job.waiting&&Number.isFinite(seconds)) {
    const rounded = seconds >= 60 ? Math.ceil(seconds / 60) * 60 : seconds
    text = `整次备份还需约 <strong>${duration(rounded)}</strong>`
    if (seconds >= 60) text += `<span>预计 ${finishTime(seconds)} 完成</span>`
  }
  return `<div class="timing live"><div class="label">${icon('clock')}${text}</div>
    <span>已用 ${duration(job.elapsed)}</span></div>`
}
function renderStorage(disk) {
  const title = `<div class="between"><div class="label">${icon('drive')}磁盘 ${esc(state.drive)}</div>
    ${button('changeDrive',esc(uiLabel('更改','Change')), 'link', '', `${disabled()} title="${esc(state.drive)} · ${routeSpace(disk)}"`)}
    <button class="mini-drive" data-act="changeDrive" ${disabled()} title="${esc(state.drive)} · ${routeSpace(disk)}" aria-label="${esc(state.drive)} · ${routeSpace(disk)}">${icon('drive')}<span>${esc(state.drive)}</span></button></div>`
  const readout=title + (disk
    ? `<progress class="${disk.free < 20e9 ? 'low' : ''}" max="${disk.total}" value="${disk.total - disk.free}" aria-label="磁盘已用量"></progress>
       <strong>${gib(disk.free)} 可用</strong><small>总容量 ${gib(disk.total)} · 已用 ${Math.round((1-disk.free/disk.total)*100)}%</small>`
    : '<small>暂时无法读取磁盘空间</small>')
  if (diskMarkup!==readout) {
    $('#disk').innerHTML=readout
    diskMarkup=readout
  }
  const free = $('#pc-free')
  if (free) free.textContent = disk ? gib(disk.free) : '—'
  if($('#routeFree')) $('#routeFree').textContent=routeSpace(disk)
}
const systemDark=window.matchMedia('(prefers-color-scheme: dark)')
function applyTheme(){
  document.documentElement.classList.toggle('dark',state?.theme==='dark'||(state?.theme==='system'&&systemDark.matches))
}
systemDark.addEventListener('change',applyTheme)
function diskRisk(h) {
  const detail=h?.reasons?.join('。')
  return (detail?detail+'。':'备份盘存在风险记录。')+'请保留手机原件，优先选用健康磁盘。'
}
function paint() {
  applyTheme()
  const s = state,
    j = s.job,
    disk = s.storage
  $('#status').textContent = statusNames[s.connection]
  $('#status').className = s.connection
  $('#status').dataset.act = 'phone'
  $('[data-act="refresh"]').disabled = s.busy
  $('h1').textContent = title[view]
  $('#intro').textContent=view==='returnPhone'?restoreIntro:''
  if(!revision||$('#page').dataset.view!==view) labelWorkspace()
  $('#page').dataset.view=view
  drawPageBack()
  updatePower(s)
  document.querySelectorAll('[data-nav]').forEach((el) => {
    if (el.dataset.nav === view) el.setAttribute('aria-current', 'page')
    else el.removeAttribute('aria-current')
  })
  renderStorage(disk)
  const messageKey=JSON.stringify([j?.kind,j?.message,j?.status])
  if (s.busy) hiddenMessage=''
  const report = j?.message && !s.busy && hiddenMessage!==messageKey && (j.status!=='success' || !['stats','album','mobile','versions'].includes(j.kind))
  const notices =
    (s.recoveryHold?`<div class="alert warning"><span class="grow">后台已恢复，未重做上次操作。自动计划已暂停。若备份中断，请重新扫描并确认续传。</span>${button('reviewRecovery','核对计划','secondary','',disabled())}</div>`:'')+
    (s.logError?'<p class="alert error">'+esc(s.logError)+'</p>':'') +
    (s.due ? `<div class="alert">${icon('clock')}<div class="grow">${s.activity.backup?'距离上次成功备份已超过 '+s.remind+' 天。':'此位置暂无成功备份记录。'}请安排备份。</div></div>` : '') +
    (s.health?.risk && !s.volumeNotice ? `<div class="alert warning">${icon('info')}<div class="grow">${esc(diskRisk(s.health))}</div>${button('health','健康详情','link','more',disabled())}</div>` : '') +
    (s.diskIssue ? `<div class="alert error">${icon('info')}<div class="grow">${esc(s.diskIssue)}</div>${button('changeDrive', '更改位置', 'link', '', disabled())}</div>` : '') +
    (s.volumeNotice ? `<div class="alert warning">${icon('info')}<div class="grow">${esc(s.volumeNotice)}</div>${button('health','健康详情','link','more',disabled())}</div>` : '') +
    (s.problem ? `<div class="alert error">备份记录读取失败，${esc(s.problem)}</div>` : '') +
    (report
      ? `<div class="alert ${j.status === 'error' ? 'error' : j.status==='success'?'success':''}">${icon(j.status === 'success' ? 'check' : 'info')}<div class="grow">${esc(j.message)}${j.kind === 'backup' ? '　实际用时 ' + (j.elapsed ? duration(j.elapsed) : '不到 1 秒') : ''}
 ${
   j.kind === 'test'
     ? Object.entries(j.rates)
         .map(([k, v]) => `<div>${esc(k)}　${size(v)}/s</div>`)
         .join('')
     : ''
 }</div>
 ${['recoverVersions','restore','vaultRestore','exportAlbum'].includes(j.kind) && j.status === 'success' ? button(j.kind==='exportAlbum'?'exported':'openRestore', '打开目录', 'link') : ''}${button('dismiss','','circle','close','aria-label="关闭任务消息"')}</div>`
      : '')
  if (noticeMarkup!==notices) {
    $('#notice').innerHTML=notices
    noticeMarkup=notices
  }
  if (s.busy && j.kind !== 'refresh') {
    const pct = j.size?Math.max(0,Math.min(100,Math.floor(((j.done||0)/j.size)*100))):0
    updateMiniJob(j,pct)
    const focusedStop=document.activeElement?.dataset.act==='stop'
    const transferring=['backup','auto'].includes(j.kind)
    const waiting=['relayRetry','replica','verify','migrate','compare','audit','versions','recoverVersions','restore','purge','album','aiRun','aiDownload','exportAlbum'].includes(j.kind)?'正在处理本地文件':'请保持手机连接'
    $('#activity').innerHTML =
      `<div class="panel job${j.waiting?' job-waiting':''}"><div class="between"><div class="job-name">${box(j.waiting?'cable':'speed')}<div class="grow"><small>${esc(taskNames[j.kind]||'当前任务')}</small><h2>${esc(j.label)}</h2></div></div>${button('stop', j.kind === 'backup' ? '暂停备份' : j.kind==='aiRun'?'暂停分析':'停止任务', 'danger', '', j.stopping ? 'disabled' : '')}</div>
   ${transferring?`<div class="job-route">${icon('drive')}<span class="end-path">${esc(s.root)}</span></div>`:''}
   <progress aria-label="本阶段进度" max="100" ${j.size ? 'value="' + pct + '"' : ''}></progress><div class="between sub">
   <span>${(transferring || j.kind === 'verify')&&j.index&&j.count ? `第 ${j.index} / ${j.count} 包　` : ''}${['album','aiRun'].includes(j.kind)?(j.size?num(j.done)+' / '+num(j.size)+' 张':'读取本地照片'):j.size ? size(Math.min(j.done, j.size)) + ' / ' + size(j.size) : waiting}</span>
   <b>${j.size ? (!transferring&&j.speed ? size(j.speed) + '/s　' : '') + pct + '%' : ''}</b></div>${stageChart(j)}${liveTime(j)}
   ${transferring ? `<p class="checkpoint">${icon('shield')}${j.saved ? '本包断点已保存 ' + size(j.saved) : '自动保存断点'} · 中断后可重新扫描续传</p>` : ''}</div>`
    if (focusedStop) $('[data-act=stop]').focus({preventScroll:true})
  } else {
    $('#activity').replaceChildren()
    $('#miniJob').hidden=true
    speedTrace=null
  }
  const rev = JSON.stringify([
    view,
    s.connection,
    // Battery and free-space telemetry must not rebuild a gallery or lose its scroll position.
    ['gallery','mobile','stats','history','search'].includes(view)?null:s.phone,s.profiles,
    s.locationId,s.wireless,s.language,s.updates,s.theme,s.welcome,s.standalone,s.tray,s.trayStatus,s.windowMode,s.recoveryHold,s.patrol,s.rules,
    s.mobileWarning,s.album,s.alerts,s.limit,s.stats,s.space,s.autoNote,s.interval,s.chargingOnly,s.batteryMin,s.remind,s.activity,
    s.autoRestoreCheck,s.returnScan,s.returnPlan,s.returnResult,s.audit, s.omissions, s.duplicates, s.automatic, s.health?.checked, s.transfer, s.versions,
    s.storage?.exists,
    s.storage?.current,
    s.storage?.recycle,
    s.mode,
    s.legacy,
    s.packs,
    s.busy,
    s.preview?.id,
    s.preview?.warning,
    s.resumeHint,
    s.roots,
    s.check,
    s.allFiles,
    s.problem,
    historyPage,
  ])
  if (rev === revision) return
  const keepPower=$('#shutdown')?.checked && $('#shutdown').dataset.preview===s.preview?.id
  revision = rev
  const active=document.activeElement
  const focused = $('#page').contains(active) && active.id && active.id!=='page' ? active.id : ''
  const val = $('#query')?.value
  const keepIndexInfo=$('.index-info')?.open
  const showChosen=$('.chosen-albums')?.open
  const expanded = $('.preview details')?.open && $('.preview')?.dataset.preview===s.preview?.id
  $('#page').innerHTML = { home, phone, returnPhone:returnPage, history: historyView, search: searchView, tools, settings:settingsPage, stats:statsPage, gallery:galleryPage, mobile:mobilePage }[view]()
  if($('#scanStrategy'))$('#scanStrategy').value=scanStrategy
  if(view==='tools') filterTools()
  if(view==='returnPhone')drawReturn()
  else rtObserver?.disconnect()
  if(view==='gallery'&&$('#pageSlice')) drawSlice()
  if (view==='gallery'&&$('#photos')) drawPhotos()
  else observeSelection()
  if (view==='mobile') drawMobile()
  else coverObserver?.disconnect()
  if(keepIndexInfo&&$('.index-info')) $('.index-info').open=true
  if(showChosen&&$('.chosen-albums')) $('.chosen-albums').open=true
  if (keepPower && $('#shutdown')) $('#shutdown').checked=true
  if (expanded && $('.preview details')) $('.preview details').open=true
  if (val!=null && $('#query')) $('#query').value=val
  if (focused) document.getElementById(focused)?.focus({preventScroll:true})
}
const illustration=kind=>`<img alt="" class="hardware" src="/media.svg#${kind}" width="160" height="148">`
const routeSpace=disk=>disk?gib(disk.free)+uiLabel(' 可用',' available'):uiLabel('暂时无法读取磁盘空间','Space unavailable')
function routeEndpoints(){
  const s=state,linked=s.connection==='online'
  const names=s.roots.map(sourceName)
  const target=s.destination?.split(/[\\/]/).filter(Boolean).pop()||s.drive
  const model=linked?(s.phone.model||'Android 手机'):'等待连接手机'
  return `<div class="endpoints">
    <button class="endpoint" data-act="choose" title="${esc(names.join('、'))}" ${disabled()}>
      ${illustration('phone')}
      <span class="end-info">
        <small>${uiLabel('来源','Source')} · ${linked?(s.wireless?'Wi-Fi':'USB'):esc(statusNames[s.connection])}</small>
        <strong>${esc(model)}</strong>
        <span class="end-path">${names.length?esc(names.slice(0,3).join('、')+(names.length>3?' …':'')):'未选择目录'}</span>
        <span class="end-edit">${icon('folder')}${uiLabel('选择目录','Folders')} · ${num(names.length)}${icon('more')}</span>
      </span>
    </button>
    <div class="flow" aria-hidden="true">${icon('arrow')}</div>
    <button class="endpoint" data-act="destination" title="${esc(s.root)}" ${disabled()}>
      ${illustration('disk')}
      <span class="end-info">
        <small>${uiLabel('目标','Destination')} · ${esc(s.drive)} <span id="routeFree">${routeSpace(s.storage)}</span></small>
        <strong>${esc(target)}</strong>
        <span class="end-path">${esc(s.root)}</span>
        <span class="end-edit">${icon('drive')}<span>更改位置</span>${icon('more')}</span>
      </span>
    </button>
  </div>`
}
function hero() {
  const s = state,
    linked = s.connection === 'online',
    initial = !s.packs.some(p => p.native),
    paused = s.paused
  const nextStep = {missing:'配置手机连接',paused:'手机检测已暂停',authorize:'请在手机上授权',
    offline:'连接手机开始备份',checking:'正在检测手机',multiple:'请只连接一部手机',interrupted:'等待手机重连'}
  const text = linked && s.resumeHint
    ? '检测到未完成的备份。扫描后会核对原手机和文件清单，确认可续传的进度。'
    : linked
    ? '先扫描手机，确认文件变化、传输量和预计耗时。'
    : paused
      ? '恢复连接后，即可重新检测手机。'
      : s.connection === 'missing'
        ? '先配置 ADB 并连接手机，即可将原图和视频备份到电脑。'
        : s.connection==='authorize' ? '解锁手机，在 USB 调试提示中允许这台电脑连接。'
        : '请连接 USB 数据线，解锁手机并允许 USB 调试。'
  const heading=nextStep[s.connection] || (s.resumeHint ? '有未完成的备份' : s.mode === 'mirror' ? '准备镜像备份' : initial ? '准备首次备份' : '准备增量备份')
  return `<section class="hero panel">
    <div class="headline"><div class="grow"><h2>${heading}</h2><p>${text}</p></div>
      ${s.activity?.backup?`<div class="last-run">${icon('clock')}<span>上次成功备份</span> ${when(s.activity.backup)}</div>`:''}</div>
    ${routeEndpoints()}
    <div class="run-bar">
      <div class="actions">${button('original','原图备份','link','shield')}${button('prefs','传输与通知','link','speed',disabled())}</div>
      <div class="actions">${linked?'':button('phone','手机管理','secondary','phone')}
      ${button(linked ? 'scan' : paused ? 'resume' : 'guide', linked ? s.resumeHint ? '扫描并检查断点' : '扫描手机' : paused ? '恢复连接' : s.connection === 'missing' ? '配置连接' : '连接指南', 'primary', linked ? 'search' : 'cable', disabled())}</div>
    </div>
  </section>`
}
function modes() {
  const mirror = state.mode === 'mirror'
  const choice=(key,symbol,name)=>`<button data-act="${key}" class="mode-option" aria-pressed="${state.mode===key}" ${disabled()}>${icon(symbol)}${name}${state.mode===key?icon('check'):''}</button>`
  return `<div class="modes${mirror?' mirror':''}"><h3>备份模式</h3>
    <div class="mode-options" role="group" aria-label="备份模式">
    ${choice('append','shield','只增不删')}${choice('mirror','refresh','镜像模式')}</div>
    <div class="policy-note">${icon('info')}<div class="grow">
      <p>${mirror?'同步所选目录，多余副本移入回收区。':'传输新增和修改项，保留手机已删的原图。'}</p>
      <p>${mirror?'确认后才会移入回收区。逐个核对文件可能较久，手机和未选目录不受影响。':'原图按手机目录保存，可直接打开。同名文件更新前，旧版本移入回收区。'}</p>
    </div></div>
    ${state.legacy ? '<p class="alert warning">旧 TAR 归档独立保留。首次生成普通文件夹需要重新传输原件，请核对空间。</p>' : ''}</div>`
}
function preview() {
  const p = state.preview
  const partial = p.partial
  const mirror = p.mode === 'mirror'
  const initial = !state.packs.some(row => row.native)
  const heading = partial ? '断点续传预览' : mirror ? '镜像备份预览' : initial ? '首次备份预览' : '增量备份预览'
  const startLabel = p.confirm ? '核对镜像变更' : partial ? '继续备份' : mirror ? '开始镜像备份' : initial ? '开始首次备份' : '开始增量备份'
  return `<section class="panel preview${mirror?' mirror':''}" data-preview="${esc(p.id)}"><div class="headline"><h2>${heading}</h2><span class="pill">${p.actions ? '等待确认' : p.quick?'近期无新增':'已是最新'}</span></div>
 ${p.risk?`<div class="alert warning"><div><b>异常变化 · 已暂停自动写入和并行分发</b><p>${esc(p.risk)}。请确认不是误删或异常加密。</p><label class="pick"><input type="checkbox" id="riskAck">我已核对明细，仅执行本次主盘备份</label></div></div>`:''}
 ${p.quick?'<p class="alert">仅导入近期媒体库中的新增原件，可能遗漏隐藏、未收录及配套文件。请定期标准扫描。</p>':''}
 <p class="sub" id="scanResultMode">${p.adaptive?'智能选择 · ':''}本次使用${p.deep?'深度核验 · 按内容比对手机与电脑原件':p.quick?'快速增量':'标准扫描'}</p>
 ${p.scanNote?'<p class="sub">'+esc(p.scanNote)+'</p>':''}
 ${p.localChanges?'<p class="alert">已有 '+num(p.localChanges)+' 项电脑文件属性变化或缺失，请检查变更明细。</p>':''}
 ${p.mobile?'<div class="alert"><div><b>仅同步所选相册 · '+(mirror?'镜像':'只增不删')+'</b><p>'+p.roots.map(r=>esc(sourceName(r))).join('、')+'</p><small>包含子目录及配套文件。其他目录和常规备份设置保持不变。</small></div></div>':''}
 <div class="metrics">${[
   [partial ? '预计还需传输' : 'USB 待传数据', size(p.usbBytes - (partial?.credit || 0))],
   ['新增文件', num(p.new)],
   ['修改文件', num(p.changed)],
   ['已跳过', num(p.skipped)],
 ]
   .map(([k, v]) => `<div><p>${k}</p><b>${v}</b></div>`)
   .join('')}</div>
 <div class="transfer-route">${icon('drive')}<span class="grow">${esc(state.phone?.model||'Android')}　→　<b class="end-path">${esc(state.root)}</b></span>${button('destination','更改位置','link','folder',disabled())}</div>
 ${plannedTime(p)}
 ${p.copies || p.renames ? `<div class="pc-summary"><strong>预计少传 ${size(p.size-p.usbBytes)} 原文件数据</strong>
 <p class="sub">USB 传输 ${num(p.usbCount)} 个 · 本地复制 ${num(p.copies)} 个 · 移动或改名 ${num(p.renames)} 个</p>
 <p class="sub">按 SHA-256 匹配。复制会占用独立空间，移动直接调整路径。预计新增文件占用 ${size(p.size-p.moveBytes)}，不含临时包。</p></div>` : ''}
 <div class="between space"><b>文件与目录变更</b><div class="actions">${p.mobile?'':button('choose','选择目录','link','folder',disabled())}${button('details','查看全部变更','link','more',disabled())}</div></div>
 ${p.missing ? `<p class="alert error">有 ${num(p.missing)} 个历史文件在手机和当前备份中都找不到，请查看明细。${mirror ? '确认镜像会清除这些失效记录。' : ''}</p>` : ''}
 ${p.absent || p.prune || p.missing ? `<div class="changes between ${mirror?'warning':''}"><span>${mirror
   ? `${p.renames ? '移动或改名 '+num(p.renames)+' 个 · ' : ''}待移入回收区 ${num(p.remove)} 个文件${p.prune ? ' · 清理 ' + num(p.prune) + ' 个空目录' : ''}`
   : `手机已删除，电脑保留 ${num(p.absent)} 个文件`}</span>
   ${button('changes', '查看明细', 'link', 'more', disabled())}</div>` : ''}
 ${p.create ? `<p class="sub">将建立 ${num(p.create)} 个目录，包含空目录。</p>` : ''}
 ${partial ? `<div class="resume-note"><h3>已保存 ${size(partial.saved)} · ${partial.ready ? '本包已接收，继续校验' : '可从断点继续'}</h3>
 <p>会先检查本地数据，再与手机原件逐文件核对。其他包按当前设置校验。</p>
 ${button('freshScan', '忽略断点，重新计算整包传输', 'link', '', disabled())}</div>`
 : state.resumeHint ? `<div class="resume-note">${p.fresh ? '本次忽略断点，将重新传输未完成的包。原断点保留。' : '没有与本次清单匹配的可用断点。请检查手机和所选目录，旧断点会保留。'}</div>` : ''}
 <details ${p.summary.some((r) => !r.seen) ? 'open' : ''}><summary>查看目录明细</summary>${p.summary.map((r) => `<div class="between entry"><div class="grow">${esc(sourceName(r.root))}</div><small>${r.seen ? num(r.count) + ' 个 · ' + size(r.size) + ' · USB ' + size(r.usb) : '目录不可用'}${r.absent ? (mirror ? ' · 移出 ' : ' · 保留 ') + num(r.absent) + ' 个' : ''}</small></div>`).join('')}</details>
 ${state.health?.risk || state.volumeNotice ? `<p class="alert error space">${esc(state.health?.risk?diskRisk(state.health):state.volumeNotice)}${button('changeDrive','更换位置','secondary','',disabled())}</p>` : ''}
 ${p.longPaths ? `<p class="alert warning space">${num(p.longPaths)} 项的临时或最终路径较长，助手会使用 Windows 扩展路径。为方便在其他软件中打开，建议使用较短的备份根目录。</p>` : ''}
 ${p.warning ? `<div class="alert error space">${esc(p.warning)}</div>` : ''}
 ${p.actions&&!p.risk&&!state.busy&&state.mode==='append'&&!p.mobile?button('replicaFan',fanRequest(p.id)?'已选 '+fanRequest(p.id).keys.length+' 个分发目标':'本次并行分发…','secondary','drive'):''}
 ${p.actions && !state.busy?`<label class="pick"><input type="checkbox" id="shutdown" data-preview="${esc(p.id)}">仅本次备份成功后倒计时 120 秒关机</label><div class="sub">请保持页面打开。当前接收速度${state.limit?'上限 '+state.limit+' MB/s':'不限'}。${button('prefs','传输与通知','link')}</div>`:''}
 <div class="actions space">${button('backup', startLabel, 'primary', 'archive', p.warning || !p.actions || state.busy ? 'disabled' : '')}${button(p.mobile?'mobileAgain':'scan', '重新扫描', 'secondary', 'refresh', disabled())}${p.mobile?button('mobile','返回手机相册','link'):''}</div></section>`
}
function home() {
  const s=state
  const collapsed=s.preview&&hiddenPreview===s.preview.id
  const top=s.preview && !s.busy && !collapsed ? preview() : s.busy && s.job?.kind!=='refresh' ? '' : hero()
  const welcome=s.welcome&&!s.packs.length&&!s.preview&&!s.busy?`<div class="alert">${icon('info')}<div class="grow">第一次备份？从连接手机到核对清单，只需三步。</div>${button('wizard','开始引导','secondary')}${button('finishWizard','跳过','link')}</div>`:''
  if(s.preview?.mobile&&!s.busy)return top+'<section class="panel between"><p>本次仅处理已选相册。如需改为常规备份，请重新扫描全部目录。</p>'+button('scan','扫描全部目录','secondary','refresh')+'</section>'
  const resume=collapsed&&!s.busy?`<div class="alert">${icon('info')}<span class="grow">已保留本次预览，重新扫描将更新清单。</span>${button('showPreview','查看备份预览','secondary')}</div>`:''
  const originals=s.packs.filter(p=>p.native)
  const count=originals.reduce((total,p)=>total+p.count,0)
  const bytes=originals.reduce((total,p)=>total+p.size,0)
  return resume + top + welcome + `<div class="overview"><section class="panel route">
    <div class="headline"><h2>备份设置</h2>${button('policyPanel','备份策略','link','sliders',disabled())}</div>
    ${modes()}
    <div class="setting"><label class="grow" for="scanStrategy">扫描方式</label>
    <select id="scanStrategy" ${disabled()}><option value="standard">标准扫描</option>${s.mode==='append'&&!s.allFiles?'<option value="adaptive">智能选择</option><option value="quick">快速增量 · 近期新增</option>':''}<option value="deep">深度核验</option></select></div>
    <small>${s.mode!=='append'||s.allFiles?'当前模式需要扫描完整目录。':'智能选择按上次扫描耗时和文件数选择标准或快速。快速增量只查近期媒体新路径，请定期标准扫描。'}</small>
    <button class="setting" data-act="checks" ${disabled()}>${icon('shield')}<span class="grow">完整性校验</span><span class="sub">${checkLabel()}</span>${icon('more')}</button>
    <div class="setting automation">${icon('clock')}<div class="grow">
      ${button('autoSettings','自动备份与提醒','plain','more','title="设置自动备份与提醒" '+disabled())}
      <p>${esc(s.autoNote || (s.automatic?(s.interval?'重连或每 '+s.interval+' 小时':'启动或重连时执行'):'可单独开启备份提醒'))}</p></div>${autoSwitch()}</div>
    </section>
    <section class="panel history">
    <div class="headline"><h2>当前备份库</h2>${button('gallery','照片浏览','link','photo',disabled())}</div>
    <div class="totals">
      <div><small>已收录文件</small><strong>${s.problem||!s.storage?'—':num(count)}</strong></div>
      <div><small>文件大小</small><strong>${s.problem||!s.storage?'—':size(bytes)}</strong></div>
    </div>
    ${s.legacy?'<small>统计不含旧版 TAR 归档。</small>':''}
    <div class="actions library-links">
      ${button('open','打开目录','link','folder',s.storage?.exists?'':'disabled')}
      ${button('current','当前备份','link','layers',s.storage?.current?'':'disabled')}
      ${button('bin','回收区','link','bin',s.storage?.recycle?'':'disabled')}
    </div>
    <div class="headline"><h3>最近备份</h3>${button('history','全部记录','link','more')}</div>
    ${s.packs.length?s.packs.slice(0,2).map(p=>entry(p,true)).join(''):empty('暂无备份记录','完成首次备份后，这里会显示已保存原图的批次。')}</section></div>`
}
function entry(p, compact = false) {
  return `<div class="entry">${box('archive', '')}<div class="grow"><h3>${esc(p.name)}</h3><p>${esc(date(p.date))} · ${num(p.count)} 个文件</p></div>
 <div class="meta"><span class="num">${size(p.size)}</span>
 ${compact ? '' : `<small class="pill ${p.strict||p.checked?'ok':''}">${p.strict ? '已核对原件' : p.checked ? '已回读校验' : '已记录摘要'}</small>${button('one', '校验', 'link', 'shield', `data-i="${p.id}" ${disabled()}`)}`}</div></div>`
}
let batchTerm='',batchKind='all'
function batchList(){
  const term=batchTerm.trim().toLowerCase()
  const matches=state.packs.filter(p=>
    (batchKind==='all'||(batchKind==='folders'&&p.native)||(batchKind==='archive'&&!p.native)||
     (batchKind==='checked'&&(p.strict||p.checked))||(batchKind==='recorded'&&!p.strict&&!p.checked))&&
    (!term||[p.name,date(p.date)].some(v=>v.toLowerCase().includes(term))))
  if(historyPage>=matches.length||historyPage<0)historyPage=0
  if(!matches.length)return empty('没有匹配的批次','换个日期或批次名试试。')+button('allBatches','清空筛选','secondary')
  return `<div class="batch-count between"><small>${num(matches.length)} / ${num(state.packs.length)} 个批次</small>
     ${term||batchKind!=='all'?button('allBatches','清空筛选','link','close'):''}</div>
     ${matches.slice(historyPage,historyPage+15).map(p=>entry(p)).join('')}
     ${paging(historyPage,matches.length,15)}`
}
function drawBatches(){
  batchTerm=$('#batchTerm').value
  batchKind=$('#batchKind').value
  historyPage=0
  $('#batchList').innerHTML=batchList()
}
function historyView() {
  const packs=state.packs
  return `<div class="records"><section class="panel"><div class="headline"><h2>备份批次</h2>${button('open','打开目录','secondary','folder',state.storage?.exists?'':'disabled')}</div>
    ${packs.length?`<p>批次按写入时间排列。被替换或移出的文件可在回收区查找。</p>
      <div class="searchbar space">
        <input type="search" id="batchTerm" placeholder="${uiLabel('批次名称或日期，如 2026-06','Batch name or date')}" aria-label="${uiLabel('查找批次','Search batches')}" value="${esc(batchTerm)}">
        ${selectList('batchKind','筛选批次',[['all','全部批次'],['folders','当前原图'],['archive','旧版归档'],['checked','已回读或核对原件'],['recorded','仅记录摘要']],batchKind)}
      </div>
      <div id="batchList">${batchList()}</div>`:
      empty('暂无备份记录','连接手机并完成首次备份后再来查看。')}
    </section>${libraryTools()}</div>`
}
function paging(start, total, step) {
  return total <= step
    ? ''
    : `<div class="between space">${button('prev', '上一页', 'secondary', '', start === 0 ? 'disabled' : '')}<small>${start + 1} – ${Math.min(start + step, total)} / ${total}</small>${button('next', '下一页', 'secondary', '', start + step >= total ? 'disabled' : '')}</div>`
}
const searchRoots=()=>state.roots.filter(r=>r!=='.'&&r.length<256).slice(0,6)
function searchView() {
  const roots=searchRoots()
  return `<section class="panel recovery${results?'':' search-start'}">
 <div class="headline"><h2>查找文件</h2><div class="actions">
 ${button('returnPhone','恢复到手机','link','phone')}
 ${button('bin', '打开回收区查找旧版本', 'link', 'archive', state.storage?.recycle ? '' : 'disabled')}
 </div></div>
 ${results?'':`<div class="search-welcome">${illustration('prints')}<h2>查找照片和视频</h2><p>搜索当前原图和旧版归档，恢复时另存副本。</p></div>`}
 <form class="searchbar" id="find"><input type="search" id="query" placeholder="输入文件名或目录，例如 IMG_2026、DCIM/Camera" aria-label="搜索文件名或目录" value="${esc(query)}" required maxlength="256">
 <button class="primary">${icon('search')}查找</button></form>
 ${roots.length?`<div class="actions quick-roots"><small>按目录名查找</small>${roots.map((r,i)=>button('findRoot',esc(r),'chip','folder',`data-i="${i}"`)).join('')}</div>`:''}
 ${results&&!results.total?empty('没有匹配的文件','试试部分文件名，或从回收区查找移出的版本。'):results ? `<small>找到 ${num(results.total)} 个版本，按备份时间倒序排列</small>${results.hits.map((h, i) => `<div class="entry">${box('photo', 'blue')}<div class="grow"><h3>${esc(h.name)}</h3><p>${esc(date(h.date))} · ${esc(h.archive)} · ${size(h.size)}</p></div>${button('restore', '恢复', 'link', 'down', `data-i="${i}" ${disabled()}`)}</div>`).join('')}${paging(offset, results.total, 25)}` : ''}</section>`
}

function toolRow(sym, heading, desc, buttons) {
  return `<div class="toolsRow">${box(sym)}<div class="grow"><h3>${heading}</h3><p>${esc(desc)}</p></div>${buttons}</div>`
}
function phone() {
  const s = state,
    p = s.phone,
    online = s.connection === 'online'
  const meter=(label,value,max)=>value!=null&&max>0
    ? `<progress aria-label="${label}" max="${max}" value="${value}" class="${value/max<.15?'low':''}"></progress>` : ''
  return `<section class="panel device">
  <div class="device-row">${illustration('phone')}<div class="grow"><small>${s.wireless?'无线设备':'USB 设备'}</small>
  <h2>${esc(p.model||p.brand||'Android 手机')}</h2>
  <p>${esc(online?[p.brand,s.wireless?'已通过 Wi-Fi 连接':'已通过 USB 连接',p.android?'Android '+p.android:'',p.os].filter(Boolean).join(' · '):s.connectionInfo)}</p></div>
  <div class="actions">${button('wirelessPanel','无线连接','secondary','phone',disabled())}
    ${button(s.paused?'resume':'detect',s.paused?'恢复连接':'重新检测','secondary','refresh',disabled())}</div></div>
 ${
   online
     ? `<div class="metrics"><div><p>${icon('battery')}剩余电量</p><b>${p.battery == null ? '—' : p.battery + '%'}</b>${meter('剩余电量',p.battery,100)}<small>${p.battery == null ? '' : p.charging ? '充电中或已充满' : '未充电'}</small></div>
 <div><p>${icon('phone')}手机可用</p><b>${p.total ? size(p.free) : '—'}</b>${meter('手机可用空间',p.free,p.total)}</div>
 <div><p>${icon('archive')}手机总容量</p><b>${p.total ? size(p.total) : '—'}</b>${p.total?`<small>已用 ${size(p.total-p.free)}</small>`:''}</div><div><p>${icon('drive')}电脑可用</p><b id="pc-free">${s.storage ? gib(s.storage.free) : '—'}</b><small>${esc(s.drive)}</small></div></div>`
     : ''
 }
 <div class="actions space">${online ? button('choose', '浏览手机目录', 'primary', 'folder', disabled()) : button('guide', '连接指南', 'primary', 'cable')}
 ${online ? button('scan', '扫描备份', 'secondary', 'search', disabled()) : ''}</div></section>
 ${connectionFeatures()}${deviceCenter()}
 <section class="panel"><h2>连接管理</h2>
 ${toolRow('refresh', '自动检测', '空闲时约每 6 秒检查一次 USB 连接。暂停只影响本助手，不会撤销手机授权。', button(s.paused ? 'resume' : 'pause', s.paused ? '恢复检测' : '暂停连接', 'secondary', '', disabled()))}
 ${toolRow('help', '连接故障排查', '找不到手机、授权窗口未出现或更换数据线后无法识别。', button('guide', '查看步骤', 'link', 'more'))}
 </section>`
}
async function rescuePanel(root=state.destination) {
  let rows=[],warning=''
  try { rows=(await call('snapshots',{root})).rows } catch(e){ warning=e.message }
  showDialog('灾难恢复中心',`<p>指定备份根目录后，先核验内容。核验期间不会写入文件。</p>
  <div class="searchbar"><input aria-label="备份根目录" id="resRoot" value="${esc(root)}">${button('resRefresh','读取快照')}</div>
  <p class="sub">${esc(warning||'最近 12 份索引快照仅包含记录，恢复依赖当前原图和回收区。')}</p>
  <p>操作 <select id="resMode"><option value="export">按快照另存文件</option><option value="repairDisk">用另一块盘修复当前备份</option><option value="index">重建损坏或丢失的索引</option></select></p>
  <p>快照 <select id="resKey">${rows.map(([key,date])=>`<option value="${key}">${date} · ${key.slice(0,7)}</option>`).join('')}<option value="">用已连接手机重建索引</option></select></p>
  <p>另存范围 <input id="resPrefix" placeholder="留空为全部，或 DCIM/Camera"></p>
  <p>修复来源 <input id="resOther" placeholder="另一块盘的备份根目录"></p>
  ${button('resCheck','开始核验','primary')}`)
}
async function rescueResult() {
  const r=await call('report',{kind:'rescue',id:state.rescue})
  const msg={index:'全部原图匹配后重建索引，保留损坏索引。',export:'仅另存匹配项到「已恢复文件」，缺失的版本会跳过。',repairDisk:'仅修复匹配项，原异常文件将隔离到回收区。'}
  showDialog('核验完成 · 可执行 '+num(r.count)+' 项',`<p>${msg[r.mode]}</p><p class="path-pair">${esc(r.root)}<br>${esc(r.other)}</p>
    ${itemTable(r.rows)}<div class="actions">${button('close','取消')}${r.count?button('applyRescue','确认执行','primary','',`data-report="${r.id}"`):''}</div>`)
  displayItems()
}
function rescueTool(){
  return toolRow('drive','灾难恢复中心','重建索引、从另一块硬盘修复，或按时间点批量另存。',button('rescuePanel','打开','secondary','',disabled()))
}
function libraryTools(multiDisk=false) {
  return `<section class="panel"><h2>${multiDisk?'多盘同步与副本':'副本与历史版本'}</h2>
  ${multiDisk?`${toolRow('drive','多盘同步中心','管理备份组，复用已校验的副本记录。',button('replicaOpen','管理副本','primary','',disabled())+button('unionOpen','统一图库','secondary','',disabled()))}
  ${toolRow('clock','分发队列','查看离线目标，使用暂存或来源补齐。',button('replicaQueue','查看队列','secondary','',disabled()))}`:''}
  ${toolRow('shield','加密副本','使用独立密码增量加密当前备份，核验或恢复到新目录。',button('vaultPanel','管理加密副本','secondary','',disabled()))}
  ${multiDisk?'':rescueTool()}
  ${toolRow('drive','完整迁移与换盘','全量校验，含回收区与归档。日常增量请用备份工具中的多盘同步中心。',
    `<div class="actions">${state.transfer?button('transferReport','查看差异','link','',disabled()):''}${button('compare','选择目标','secondary','',disabled())}</div>`)}
  ${toolRow('clock','历史版本与回收区','按时间和路径浏览多个版本、查看变更记录，或批量另存。',`<div class="actions">${button('versions','历史版本','secondary','',disabled())}${button('bin','回收区','link','',disabled())}</div>`)}
  </section>`
}
let photoFilter='',groupByPhoto=new Map()
let album, photoRows=[], previewRows=[], photoStart=0, photoQ='', photoMonth='', photoOrder='new', photoIndex=0
let showGalleryTools=false
const gridSizes=[110,136,158,196,238,300]
const storedSize=Number(uiPreference('tile',2))
let gridSize=Number.isInteger(storedSize)&&gridSizes[storedSize]?storedSize:2
function applyGridSize(){
  const area=$('#photos')
  if(!area) return
  area.style.setProperty('--thumb',gridSizes[gridSize]+'px')
  area.dataset.density=gridSize
  const slider=$('#tileSize')
  const mode=uiLabel('缩略图大小','Thumbnail size')
  slider.setAttribute('aria-valuetext',mode+' '+(gridSize+1)+' / '+gridSizes.length)
  slider.title=slider.getAttribute('aria-valuetext')
  $('#virtualPane')?.resizeTiles()
}
document.addEventListener('input',e=>{
  if(e.target.id!=='tileSize')return
  gridSize=+e.target.value
  applyGridSize()
  uiPreference('tile',2,gridSize)
})
function preferPages(){
  return state.packs.reduce((n,p)=>n+(p.native?p.count:0),0)>3000
}
function galleryPage() {
  if(!state.busy&&album?.page&&album.id===state.album)return pageGrid()
  const ready=!state.busy&&!state.albumDeferred&&state.album&&state.album===album?.id
  const head=`<section class="panel library"><div class="headline"><h2>本地相册</h2>
    ${ready?button('galleryTools','图库工具','link','sliders',`aria-controls="galleryActions" aria-expanded="${showGalleryTools}"`):''}
    <div class="actions" id="galleryActions">
    ${album?.canCollect?button('aiPanel','本地智能相册','secondary','search',disabled()):''}
    ${button('pageStart','分页快览','secondary','grid',disabled())}
    ${button('previewOptions','预览与缓存')}
    ${button('reloadAlbum','刷新','secondary','refresh',disabled())}
    ${button('similar','查找相似照片','secondary','search',disabled())}
    ${button('readDates','读取拍摄时间','secondary','clock',disabled())}
    ${button('open','打开目录','link','folder',state.storage?.exists?'':'disabled')}</div></div>`
  if (!ready)
    return head+`<p>${state.busy?'任务结束后可浏览。':'刷新后浏览当前备份中的照片。'}</p></section>`
  const group=activeMobile()
  if(mobileScope&&!group)return head+empty('这个相册已变化','请返回手机相册重新选择。')+button('mobile','返回手机相册')+'</section>'
  const shelf=group?'<div class="between shelf"><h3>'+esc(group.label)+' · '+num(group.rows.length)+' 项</h3><div class="actions">'+button('newCollection','新建相册','secondary','folder')+button('mobile','返回手机相册','link')+'</div></div>':collectionShelf()
  if (!album.items.length) return head+shelf+empty('还没有已备份的照片','选择含目录式备份的文件夹，或先完成一次备份。')+'</section>'
  const hidden=currentCollection()||showPlaceholders?new Set():new Set(album.placeholders)
  const counts=new Map()
  for(const i of collectionRows()){
    if(hidden.has(i))continue
    const r=album.items[i]
    const m=r[2].slice(0,7)
    if(m) counts.set(m,(counts.get(m)||0)+1)
  }
  const months=[...counts.keys()].sort().reverse()
  groupByPhoto=new Map()
  album.groups.forEach((members,id)=>members.forEach(i=>groupByPhoto.set(i,id+1)))
  const filters=[['','全部媒体'],['photos','仅照片'],['videos','仅视频'],['large','大于 100 MB'],
    ...[...new Set(album.origins)].map(origin=>[origin,origin])]
  filters.push(...studioFilters())
  if(album.analyzed) filters.push(['similar','相似照片 · '+album.groups.length+' 组'])
  if(!filters.some(([id])=>id===photoFilter)) photoFilter=''
  const videoCount=album.kinds.filter(t=>t==='视频').length
  if (!months.includes(photoMonth)) photoMonth=''
  return head+`<details class="index-info"><summary>全库 · ${num(album.items.length-videoCount)} 张照片 · ${num(videoCount)} 个视频</summary>
    <p class="sub">${num(album.items.filter(r=>r[3]).length)} 张有拍摄时间，其余按修改时间显示。复用 ${num(album.reused||0)} 项索引。首次读取拍摄时间可能较久。</p></details>
    ${!album.decoder?'<p class="alert error">当前 Python 缺少 Pillow，无法生成预览。</p>':''}
    ${album.analyzed?`<div class="alert">找到 ${num(album.groups.length)} 组相似照片，跳过 ${num(album.skipped)} 张无法解析的照片。分组仅供人工比对。${button('showSimilar','查看分组','link')}</div>`:''}
    ${shelf}${!album.canCollect||album.collectionError||group||addingTo()?studioBar():''}${aiSummary()}
    ${currentCollection()?'':placeholderOption('showPlaceholders',album.placeholders?.length,showPlaceholders)}
    <div class="timeline" aria-label="按月浏览">${months.map((m,i)=>`<button class="secondary" aria-pressed="${photoMonth===m}" data-act="timeline" data-i="${i}">${esc(m)} <small>${num(counts.get(m))}</small></button>`).join('')}</div>
    <div class="searchbar space">
    ${selectList('photoFilter','智能相册',filters,photoFilter)}
    <input id="photoQ" type="search" aria-label="搜索相册" placeholder="文件名、目录、标签或备注" value="${esc(photoQ)}">
    ${selectList('photoMonth','筛选月份',[['','全部月份'],...months.map(m=>[m,m])],photoMonth)}
    ${selectList('photoOrder','照片排序',[['new','最新在前'],['old','最早在前'],['big','最大在前']],photoOrder)}
    <div id="browseMode"></div>
    <label class="density">${icon('grid')}<input type="range" id="tileSize" aria-label="${uiLabel('缩略图大小','Thumbnail size')}" value="${gridSize}" min="0" max="${gridSizes.length-1}" step="1">${icon('photo')}</label></div>
    <div id="photos"></div></section>`
}
function highlightMonth(){
  document.querySelectorAll('.timeline button').forEach((el,i)=>el.setAttribute('aria-pressed',String($('#photoMonth').options[i+1].value===photoMonth)))
}
function drawPhotos() {
  if (!$('#photos')) return
  drawPageBack()
  const q=photoQ.toLowerCase().trim()
  const pane=$('#virtualPane')
  const filterKey=JSON.stringify([album.id,album.collectionVersion,collectionId,addingId,mobileScope,q,photoOrder,photoFilter,photoMonth,showPlaceholders])
  const sameRows=photoRangeKey===filterKey&&photoRangeAnalysis===aiResult
  const anchor=sameRows?pane?.topTile():0
  if(!sameRows) rangeStart=null
  photoRangeKey=filterKey
  photoRangeAnalysis=aiResult
  if(!sameRows||photoFilter.startsWith('rule-')){
    const extra=studioMatch()
    const matches=i=>!photoFilter||photoFilter===album.origins[i]||extra(i)||
      (photoFilter==='photos'&&album.kinds[i]==='照片')||(photoFilter==='videos'&&album.kinds[i]==='视频')||
      (photoFilter==='large'&&album.items[i][1]>100000000)||(photoFilter==='similar'&&groupByPhoto.has(i))
    const hidden=currentCollection()||showPlaceholders?new Set():new Set(album.placeholders)
    photoRows=collectionRows().filter(i=>!hidden.has(i)&&(!aiResult||aiResult.rank.has(i))&&matches(i)&&album.items[i][2].startsWith(photoMonth)&&
      (!q||[album.items[i][0],markOf(i).tags,markOf(i).note].some(v=>v?.toLowerCase().includes(q))))
    photoRows.sort((a,b)=>photoOrder==='big'?album.items[b][1]-album.items[a][1]:
      album.items[a][2].localeCompare(album.items[b][2])*(photoOrder==='old'?1:-1))
    if(photoFilter==='similar')photoRows.sort((a,b)=>groupByPhoto.get(a)-groupByPhoto.get(b))
    if(aiResult)photoRows.sort((a,b)=>aiResult.rank.get(a)-aiResult.rank.get(b))
    filteredSelection=(photoRows.length===album.items.length||!canFilterPicks())?null:new Set(photoRows)
  }
  // Selection may also be restored by the back button.
  hiddenPicks=0
  if(filteredSelection)for(const id of picked)if(!filteredSelection.has(id))hiddenPicks++
  if (photoStart>=photoRows.length) photoStart=0
  const virtual=virtualMode??photoRows.length>300
  const page=virtual?[]:photoRows.slice(photoStart,photoStart+30)
  const canPick=canFilterPicks()
  const emptyResult=addingTo()?.rows.length===album.items.length
    ?empty('已全部加入','当前备份中的照片和视频已全部在这个相册里。')
    :empty('没有匹配的照片','尝试更换月份或清空搜索条件。')
  const top=button('virtualMode',virtual?'切换分页':'连续滚动','link',virtual?'layers':'grid','aria-pressed="'+String(virtual)+'"')
  $('#browseMode').innerHTML=top
  $('#photos').innerHTML=`${canPick?'<div class="between" id="selectionBar"></div>':''}${photoRows.length||currentCollection()?.rows.length===0?'':emptyResult}<div class="photo-grid">`+
    page.map(tile).join('')+'</div>'+(virtual?'':paging(photoStart,photoRows.length,30).replace('data-act="prev"','data-act="photoPrev"').replace('data-act="next"','data-act="photoNext"'))
  function tile(i,k){
      const [name,n,stamp]=album.items[i]
      return `<div class="photo-tile">${canPick?`<label class="photo-select"><input type="checkbox" data-pick="${i}" aria-label="勾选 ${esc(name)}" ${picked.has(i)?'checked':''}></label>`:''}
        <button data-act="photo" data-i="${photoStart+k}" title="${esc(name)}"><span class="photo-box" data-index="${i}">加载中</span>
        <b>${esc(aiResult?.labels?.[i]||'')} ${marker(i)}${photoFilter==='similar'?'第 '+groupByPhoto.get(i)+' 组 · ':''}${esc(name.split('/').pop())}</b><small>${esc(stamp.slice(0,10))} · ${size(n)}${aiFlag(i)}</small></button></div>`
    }
  applyGridSize()
  observeSelection()
  if(virtual&&photoRows.length) return mountGrid(tile,anchor)
  selectionBar()
  loadTiles()
}
// Cap concurrent reads across scroll events, not per screenful. Drop off-screen work.
let tileQueue=[],tileReads=0
function loadTiles(){
  tileQueue=[...document.querySelectorAll('#photos .photo-box:not([data-loading])')]
  const pane=$('#virtualPane')
  if(pane){
    const top=pane.getBoundingClientRect().top
    const positions=new Map(tileQueue.map(box=>[box,box.getBoundingClientRect()]))
    const middle=top+pane.clientHeight/2
    const priority=box=>Math.abs((positions.get(box).top+positions.get(box).bottom)/2-middle)
    tileQueue.sort((a,b)=>priority(a)-priority(b))
  }
  flushTiles()
}
function flushTiles(){
  if(performance.now()<tilesAfter)return
  while(tileReads<2&&tileQueue.length){
    const box=tileQueue.shift()
    if(!box.isConnected||!album)continue
    box.dataset.loading='true'
    tileReads++
    fillPhoto(box,+box.dataset.index,false).finally(()=>{tileReads--;flushTiles()})
  }
}
async function fillPhoto(box,index,large) {
  try {
    if(album.kinds[index]==='视频'){
      if(!large) return await videoCover(box,index)
      const r=await call('video',{id:album.id,index})
      if(!box.isConnected) return
      const video=document.createElement('video')
      video.controls=true
      video.preload='metadata'
      video.onerror=()=>{box.textContent='当前浏览器无法播放此格式，请从备份目录打开原件。'}
      video.src=r.url
      box.replaceChildren(video)
      videoScrub(box,video,r.url)
      return
    }
    const r=await previewData(index,large,box.clientWidth*devicePixelRatio<=180)
    if (!box.isConnected) return
    const pixels=Uint8Array.fromBase64?Uint8Array.fromBase64(r.data):Uint8Array.from(atob(r.data),c=>c.charCodeAt(0))
    const url=URL.createObjectURL(new Blob([pixels],{type:'image/jpeg'}))
    const img=new Image()
    img.alt=album.items[index][0]
    img.onload=img.onerror=()=>URL.revokeObjectURL(url)
    img.src=url
    await img.decode()
    if(!box.isConnected) return
    box.replaceChildren(img)
    if(large){enableZoom(box,index,img);preloadNearby(index)}
  } catch(e) { box.textContent=large?e.message:'无法预览' }
}
function filmstrip(index){
  const start=Math.max(0,Math.min(index-3,previewRows.length-7))
  return previewRows.slice(start,start+7).map((id,k)=>{
    const item=album.items[id],n=start+k
    const label=esc(item[0])
    return `<button data-act="film" data-i="${n}" data-film="${id}" aria-current="${n===index}" title="${label}" aria-label="${label}">
      ${icon(album.kinds[id]==='视频'?'play':'photo')}</button>`
  }).join('')
}
// Reuse only a small window of thumbnails while this viewer is open.
const filmCache=new Map()
function filmImage(id){
  const key=album.id+'-'+id
  if(!filmCache.has(key)){
    const request=previewData(id,false,true)
    filmCache.set(key,request)
    request.catch(()=>{if(filmCache.get(key)===request)filmCache.delete(key)})
    if(filmCache.size>16)filmCache.delete(filmCache.keys().next().value)
  }
  return filmCache.get(key)
}
async function loadFilm(){
  const strip=$('#film')
  if(!strip) return
  const pending=Array.from(strip.children)
  async function next(){
    while(strip.isConnected&&pending.length){
      const tile=pending.shift()
      if(album.kinds[+tile.dataset.film]==='视频') continue
      try {
        const r=await filmImage(+tile.dataset.film)
        if(tile.isConnected&&r.data) tile.replaceChildren(jpeg(r.data))
      } catch { /* The button remains usable even when this thumbnail is unavailable. */ }
    }
  }
  await Promise.all([next(),next()])
}
function lightbox(index) {
  if (index<0 || index>=previewRows.length || state.album!==album?.id) return
  photoIndex=index
  const i=previewRows[index], [name,n,stamp,taken]=album.items[i]
  const video=album.kinds[i]==='视频'
  showDialog(video?'视频预览':'照片预览',`<div class="viewer"><div class="viewer-main">
    <div id="largePhoto" class="${video?'':'zoom-stage'}">正在读取…</div>
   <div class="between photo-controls">${button('backPhoto','上一张','secondary','back',index?'':'disabled')}
   <small>${index+1} / ${previewRows.length}</small>
   ${button('forwardPhoto','下一张','secondary','more',index+1<previewRows.length?'':'disabled')}
   ${album.canCollect&&!album.collectionError?button('pickLarge','勾选此项','secondary','',`data-i="${i}"`) :''}</div>
   ${video?'':`<div class="actions zoom-tools"><button class="secondary" id="zoomOut" aria-label="缩小" disabled>−</button>
     <small id="zoomLevel"></small><button class="secondary" id="zoomIn" aria-label="放大" disabled>＋</button>
     <button class="link" id="zoomNative" disabled>100%</button><button class="link" id="zoomFit" disabled>适应窗口</button>
     <small>滚轮或双击缩放，拖动查看细节</small></div>`}
   ${previewRows.length>1?'<div id="film">'+filmstrip(index)+'</div>':''}
   </div><div class="inspector"><h3>${icon(video?'archive':'photo')}${video?'视频信息':'照片信息'}</h3>
   <p class="photo-path">${marker(i)} ${esc(name)} ${esc(markOf(i).tags||'')} ${esc(markOf(i).note||'')}</p>
   ${button('guardPhoto','副本与保护目标','link','shield','data-i="'+i+'"')}
   ${album.pairs?.[i]?`<details><summary>关联文件（最多显示 50 项）</summary>${album.pairs[i].map(f=>`<p class="photo-path">${esc(f)}</p>`).join('')}</details>`:''}
   <p class="sub">${taken?'拍摄':'修改'}时间 ${esc(stamp)} · ${size(n)}</p>
   ${video?'':`<div id="aiImage">${button('aiDetail','查看本地分析详情','link','',`data-i="${i}"`)}</div>`}
   ${video?'':'<details id="exif"><summary>EXIF 与图片信息</summary><div>读取中…</div></details>'}
   <div class="viewer-keys">
     <div><kbd>←</kbd><kbd>→</kbd> <span>切换文件</span></div>
     ${album.canCollect&&!album.collectionError?'<div><kbd>P</kbd> <span>勾选或取消</span></div>':''}
     ${video?'':'<div><kbd>Z</kbd> <span>原大 / 适应</span></div>'}
     <div><kbd>Esc</kbd> <span>返回</span></div>
   </div></div></div>`)
  selectionBar()
  fillPhoto($('#largePhoto'),i,true)
  loadFilm()
  const detail=$('#exif div')
  if(detail) call('exif',{id:album.id,index:i}).then(r=>{
    detail.innerHTML=r.rows.map(([key,value])=>`<div class="entry"><small>${esc(key)}</small><b>${esc(value)}</b></div>`).join('')
  }).catch(e=>{detail.textContent=e.message})
}
document.addEventListener('keydown',e=>{
  if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||e.isComposing||!$('dialog[open] #largePhoto')||
     e.target.closest('input,textarea,select,video,[contenteditable=true]'))return
  if(!e.repeat&&e.key.toLowerCase()==='p'){
    e.preventDefault()
    $('[data-act=pickLarge]')?.click()
  }
  if(!e.repeat&&e.key.toLowerCase()==='z'){
    e.preventDefault()
    $('#largePhoto.enlarged')?$('#zoomFit')?.click():$('#zoomNative')?.click()
  }
  if (['ArrowLeft','ArrowRight'].includes(e.key)) {
    e.preventDefault()
    lightbox(photoIndex+(e.key==='ArrowLeft'?-1:1))
  }
})
let photoTimeout
document.addEventListener('input',e=>{
  if (e.target.id==='photoQ') {
    photoQ=e.target.value
    photoStart=0
    clearTimeout(photoTimeout)
    photoTimeout=setTimeout(drawPhotos,220)
  }
})
function wirelessPanel(){
  showDialog('无线连接',`<p>在受信任的局域网中打开手机的开发者选项 → 无线调试。首次连接请选择「使用配对码配对设备」。</p>
    <div class="searchbar"><input id="pairAddress" placeholder="配对 IP:端口"><input id="pairCode" inputmode="numeric" type="password" maxlength="6" autocomplete="off" placeholder="六位配对码">${button('pair','配对')}</div>
    <p>配对后返回无线调试主页，填写该页显示的连接地址。连接端口通常与配对端口不同。</p>
    <div class="searchbar"><input id="wifiAddress" placeholder="连接 IP:端口">${button('connect','连接 Wi-Fi','primary')}</div>
    <p class="sub">仅本次运行使用无线连接。完成后请关闭手机无线调试。</p>${button('usb','切回 USB')}`)
}
let vaultSelection
async function vaultPanel(path=''){
  const source=$('#vaultPath')
  const info=path?await call('vaultList',{path}):null
  if(path&&(!source?.isConnected||!$('dialog').open))return
  vaultSelection=info
  showDialog('加密副本',`<p>仅加密「当前备份」的副本，不会加密或移除原目录。可选择本地目录或已映射的 NAS 盘。</p>
    <div class="searchbar"><input id="vaultPath" placeholder="独立加密目录的完整路径" value="${esc(info?.path)}">${button('vaultList','读取目录')}</div>
    ${info?`<p>${esc(info.path)} · ${num(info.rows.length)} 份快照</p>
    <p class="alert warning">忘记密码无法恢复。仅使用独立长密码，建议在另一块盘上保存副本。</p>
    <div class="searchbar"><input id="vaultPassword" autocomplete="new-password" type="password" placeholder="至少 12 个字符"><input id="vaultRepeat" autocomplete="new-password" type="password" placeholder="保存时重复密码"></div>
    <div class="actions space">${button('vaultSave','创建加密快照','primary')}</div>
    ${info.rows.length?`<h3>核验或恢复快照</h3><p>恢复目标为 ${esc(state.destination)} 下的「已恢复文件」新目录。</p>
      ${selectList('vaultSnapshot','加密快照',info.rows.map(k=>[k,k.slice(0,-9)]),info.rows[0])}
      <div class="actions space">${button('vaultCheck','核验快照')}${button('vaultRestore','解密另存')}</div>`:''}`:''}`,info&&!$('#vaultPassword')?'#vaultPath':'')
}
function policyPanel() {
  showDialog('备份策略',`<p>策略文件只包含所选手机目录、排除规则、校验和备份模式。导入策略会关闭当前自动备份。</p>
    <div class="actions">${button('rulesPanel','排除规则','primary')}${button('exportPolicy','导出策略')}</div>
    <div class="searchbar space"><input type="file" id="policyFile" accept=".json" aria-label="策略文件">${button('importPolicy','导入策略')}</div>
    ${profileControls()}
    <h3>定期巡检</h3><p>运行期间空闲时全面核验当前备份。无巡检记录会尽快开始。异常可在工具中查看。</p>
    <div class="actions">${selectList('patrolDays','巡检周期',[0,7,30,90].map(n=>[n,n?'每 '+n+' 天':'关闭']),state.patrol)}${button('patrol','保存周期')}</div>`)
}
function rulesPanel(r=state.rules) {
  showDialog('排除规则',`<p>每行一条，匹配文件名、目录名或手机相对路径，忽略大小写。* 匹配任意字符，? 匹配单个字符。</p>
    <textarea id="patterns" aria-label="排除列表" rows="5" placeholder="*.tmp&#10;DCIM/Cache&#10;Screenshots">${esc(r.patterns.join('\n'))}</textarea>
    <p>仅包含此大小范围内的文件，单位为字节，0 表示不限。</p>
    <div class="searchbar"><input id="ruleMin" aria-label="最小字节数" type="number" min="0" value="${r.min}">至<input id="ruleMax" aria-label="最大字节数" type="number" min="0" value="${r.max}"></div>
    <p>镜像时保留被排除的本地文件。保存后会关闭自动备份。</p>
    <div class="actions">${button('ruleTest','预览排除项')}${button('setRules','保存规则','primary')}</div>`,'[data-act=rulesPanel]')
}
async function ruleResult(){
  const r=await call('report',{kind:'ruleTest',id:state.ruleTest})
  reportData=r
  showDialog('共 '+num(r.total)+' 项，排除 '+num(r.rows.length)+' 项',itemTable(r.rows)+button('editRules','返回编辑'))
  displayItems()
}
let checkedRelease=false,releaseInfo
async function checkRelease(manual){
  if(manual) toast('正在检查更新…')
  const r=await call('checkUpdate')
  releaseInfo=r
  if(!manual&&!r.newer) return
  if(!manual&&$('dialog').open) return toast('发现新版本 '+r.tag)
  showDialog('Backup '+esc(r.tag),`<p>${r.newer?'发现新版本':'已是最新版本'}</p>
    <pre class="diff-paths">${esc(r.notes)}</pre>${r.newer?`<p>${esc(r.name)} · ${size(r.size)}</p>
    <p class="sub">${r.setup?'校验成功后将关闭助手并启动安装程序。':'校验后打开下载目录。解压到新文件夹，保留原有配置。'}</p>
    ${button('getUpdate',r.setup?'下载并安装':'下载便携包','primary','down',disabled())}`:''}`)
}
function settingsPage(){
  const s=state
  return `<div class="tool-grid settings"><section class="panel"><h2>外观与窗口</h2>
    <fieldset class="themes"><legend>界面主题</legend>
      ${[['system','跟随系统'],['light','浅色'],['dark','深色']].map(([key,name])=>`<label>
        <span class="swatch swatch-${key}" aria-hidden="true"><i></i></span>
        <span><input type="radio" name="scheme" id="theme-${key}" value="${key}" ${s.theme===key?'checked':''}>${name}</span>
      </label>`).join('')}
    </fieldset>
    <label class="pick"><input id="standalone" type="checkbox" ${s.standalone?'checked':''}>优先使用 WebView2 原生窗口</label>
    <p class="sub">下次启动时生效。原生窗口不可用时改用默认浏览器。</p>
    <label class="pick"><input id="autoRestoreCheck" type="checkbox" ${s.autoRestoreCheck!==false?'checked':''}>进入「恢复到手机」时自动检查原手机</label>
    <label class="pick"><input id="tray" type="checkbox" ${s.tray?'checked':''}>关闭窗口后继续在系统托盘运行</label>
    <p class="sub">${esc(s.trayStatus)} 仅运行你已开启的计划，右键托盘图标可退出。关机倒计时需要保持窗口打开。</p>
    <div class="between space"><small>当前使用 ${s.windowMode==='native'?'WebView2 原生窗口':'浏览器兼容模式'}</small>
      ${button('exitApp','退出助手','secondary','',disabled())}</div>
    </section><section class="panel"><h2>常用设置</h2>
    ${toolRow('shield','备份策略','管理手机、排除规则和巡检。',button('policyPanel','管理','secondary','',disabled()))}
    ${toolRow('clock','自动备份',s.automatic?'已开启':'已关闭',button('autoSettings','计划与提醒','secondary','',disabled()))}
    ${toolRow('speed','传输与通知',s.limit?s.limit+' MB/s':'不限速',button('prefs','设置','secondary','',disabled()))}
    ${toolRow('help','首次备份','重新查看三步引导。',button('wizard','查看引导'))}
    </section><section class="panel about"><div><h2>Backup v${esc(s.version)}</h2>
    ${toolRow('menu','语言 / Language','',selectList('language','Language',[['zh','简体中文'],['en','English']],s.language))}
    </div><div><label class="pick"><input type="checkbox" id="updates" ${s.updates?'checked':''}>启动时通过 GitHub 检查更新</label>
    <div class="actions">${button('checkUpdate','检查更新','secondary','refresh')}${button('diagnostics','导出诊断报告')}</div>
    <p class="sub">仅在本地导出系统版本、连接状态和任务计数，不含路径、序列号或日志正文。</p></div></section></div>`
}
document.addEventListener('change',async e=>{
  const el=e.target
  if(el.name==='scheme'){
    try { await action('appearance',{theme:el.value}) }
    catch(err){revision='';paint();toast(err.message)}
    return
  }
  if(!['standalone','tray','language','updates','autoRestoreCheck'].includes(el.id)) return
  try { await action('appearance',{[el.id]:el.tagName==='SELECT'?el.value:el.checked}); if(el.id==='language') location.reload() }
  catch(err){revision='';paint();toast(err.message)}
})
function wizard(step=0){
  const steps=[['连接手机','用数据线接入一部手机，打开 USB 调试，在手机上确认这台电脑。','guide','连接帮助'],
    ['选定范围','勾选相机、微信等手机目录，选择电脑上的备份根目录。可以在概览随时调整。','choose','选择手机目录'],
    ['核对首次备份','建议先用只增不删。点击扫描手机，核对变更和剩余容量，再开始备份。','destination','选择保存位置']]
  const [heading,text,act,label]=steps[step]
  showDialog('<span data-step="'+step+'">'+(step+1)+' / 3　'+heading+'</span>',`<p>${text}</p><p class="sub">${esc([statusNames[state.connection],state.roots.join('、'),state.destination][step])}</p>
    <div class="actions">${button(act,label,'secondary','',disabled())}${step?button('wizard','上一步','link','',`data-i="${step-1}"`):''}
    ${step===2?button('finishWizard','完成','primary'):button('wizard','下一步','primary','',`data-i="${step+1}"`)}</div>`,'[data-act=wizard]')
}
function preferences() {
  showDialog('传输与通知',`<div class="between space"><b>手机传输限速</b>${selectList('speedCap','手机传输限速',[0,5,10,20,40,80].map(n=>[n,n?n+' MB/s':'不限速']),state.limit)}</div>
    <p class="sub">仅限制备份接收数据的平均速度。本地校验和复制仍按原速运行。</p>
    <label class="pick"><input id="alerts" type="checkbox" ${state.alerts?'checked':''}>启用 Windows 通知</label>
    <p>备份完成、USB 中断、任务失败或检测到磁盘风险时提醒。Windows 通知设置可能影响显示。开启并保存后会发送测试通知。</p>
    <div class="actions">${button('close','取消')}${button('savePrefs','保存设置','primary')}</div>`)
}
const taskNames={unified:'统一图库',unionExport:'另存版本',drill:'恢复演练',warm:'生成预览',returnScan:'检查手机缺失项',returnPlan:'预检恢复清单',returnWrite:'恢复到手机',relayRetry:'补齐副本',replica:'多盘同步',mobile:'手机相册',aiRun:'本地分析',aiDownload:'下载模型',exportAlbum:'导出相册',vaultSave:'加密快照',vaultCheck:'加密核验',vaultRestore:'解密另存',ruleTest:'规则预览',rescue:'恢复核验',applyRescue:'灾难恢复',backup:'手动备份',auto:'自动备份',scan:'扫描',space:'空间检查',stats:'统计',album:'相册',power:'关机',alert:'通知',health:'硬盘健康',refresh:'刷新',test:'测速',repair:'修复',audit:'完整性检查',verify:'校验',restore:'恢复',migrate:'复制迁移',compare:'比较',duplicates:'重复检查',omissions:'遗漏检查',versions:'历史版本',purge:'清理回收区',recoverVersions:'恢复版本',install:'安装工具'}
async function taskHistory() {
  reportData=await call('tasks')
  const labels={success:'完成',error:'失败',stopped:'已取消',warning:'警告',info:'提示'}
  const rows=reportData.rows.map(r=>[labels[r.status]||r.status,r.date+' · '+(taskNames[r.kind]||r.kind)+' · '+r.seconds+' 秒\n'+r.destination+'\n'+r.message,null])
  showDialog('任务日志',`<p>最近 500 条本机记录，包含保存位置和错误信息。导出前请留意个人路径。</p>
    ${itemTable(rows)}<div class="actions">${button('exportReport','导出日志','primary','down')}</div>`)
  displayItems()
}
function manualBackup(preview,confirm) {
  if(state.preview?.risk&&!$('#riskAck')?.checked)throw Error('请核对异常变化并勾选确认。')
  const shutdown=!!$('#shutdown')?.checked
  if (shutdown) {
    showDialog('确认本次备份后关机',`<div class="alert warning">${icon('clock')}备份成功后将倒计时 120 秒，然后请求 Windows 关机。</div>
      <p>请先保存其他工作，保持助手页面打开。传输和倒计时期间均可取消关机，失败或暂停时不会关机。</p>
      <div class="actions">${button('close','返回预览')}${button('approvePower','开始备份并启用关机','primary','clock',`data-id="${esc(preview)}" data-confirm="${esc(confirm)}"`)}</div>`)
    return
  }
  close()
  return start('backup',{preview,confirm,safety:confirm,shutdown:false,ackRisk:$('#riskAck')?.checked?preview:null,relay:fanRequest(preview)})
}
let toolQuery='',toolSection=-1
function filterTools(){
  const input=$('#toolQuery')
  if(!input) return
  toolQuery=input.value
  const term=toolQuery.trim().toLocaleLowerCase()
  const grid=$('#toolGrid')
  const tabs=$('#toolTabs')
  if(!tabs.children.length){
    const labels=['全部工具',...Array.from(grid.children,section=>section.querySelector('h2').textContent)]
    tabs.innerHTML=labels.map((label,i)=>button('toolSection',esc(label),'','',`data-i="${i-1}"`)).join('')
  }
  for(const tab of tabs.children) tab.setAttribute('aria-pressed',String(+tab.dataset.i===toolSection))
  const keys=el=>{
    const name=el.textContent
    return [name,enLabels[name]||''].join(' ').toLocaleLowerCase()
  }
  let total=0
  for(const [i,section] of Array.from(grid.children).entries()){
    const group=keys(section.querySelector('h2'))
    let matches=0
    for(const row of section.querySelectorAll('.toolsRow')){
      row.hidden=(toolSection!==-1&&i!==toolSection)||
        (!group.includes(term)&&!keys(row.querySelector('h3')).includes(term)&&!row.textContent.toLocaleLowerCase().includes(term))
      if(!row.hidden) matches++
    }
    total+=matches
    section.hidden=!matches
  }
  grid.hidden=!total
  grid.classList.toggle('filtered',!!term||toolSection!==-1)
  $('#toolEmpty').hidden=!!total
  $('#toolCount').textContent=state.language==='en'?total+' tools':total+' 项工具'
}
function tools() {
  const s = state
  const h = s.health
  return `<div class="searchbar tool-search">${icon('search')}
    <input type="search" id="toolQuery" aria-label="搜索备份工具" placeholder="${s.language==='en'?'Search tools':'搜索工具名称或用途，例如「同步」「校验」'}" value="${esc(toolQuery)}">
    <small role="status" id="toolCount"></small></div>
    <div id="toolTabs" role="group" aria-label="${uiLabel('工具分组','Tool category')}"></div>
    <section class="panel" hidden id="toolEmpty">${empty('没有匹配的工具','请尝试其他关键词。')}${button('clearTools','查看全部工具','secondary')}</section>
    <div id="toolGrid" class="tool-grid">
<section class="panel"><h2>检查与修复</h2>
 ${toolRow('drive','硬盘健康 · '+esc(s.drive),h?h.model+' · '+(h.temperature==null?'温度未知':h.temperature+' °C')+' · '+(h.risk?'有风险记录':'查看详细数据'):'读取物理磁盘、SMART、温度与 Windows 异常记录。',button('health','健康详情','secondary','',disabled()))}
 ${toolRow('shield','原图完整性检查与修复','定位异常文件，可从原手机修复。',button('auditPanel',s.audit?'查看检查报告':'检查原图','primary','',disabled()))}
 ${toolRow('photo','媒体遗漏检查','查找未选目录，核对后批量加入备份。',button(s.omissions?'omissionReport':'omissions',s.omissions?'查看扫描结果':'扫描遗漏','secondary','',disabled()))}
 ${toolRow('shield', '校验所有备份', '回读当前原图与旧版归档并比对 SHA-256。可离线运行，不含回收区。', button('verify', '全部校验', 'secondary', '', state.packs.length ? disabled() : 'disabled'))}
 ${rescueTool()}
</section>
${libraryTools(true)}
<section class="panel"><h2>整理相册</h2>
 ${toolRow('chart','空间释放助手','只读核对原件，支持双盘检查。',button('spaceOptions','检查空间','secondary','',disabled()))}
 ${toolRow('search','重复文件检查','按内容分组，不删除手机文件。',button(s.duplicates?'duplicateReport':'duplicates',s.duplicates?'查看重复组':'检查重复文件','secondary','',disabled()))}
 ${toolRow('search', '恢复照片与视频', '查找并另存原图或旧版归档文件。', button('search', '进入查找', 'link', 'more'))}
 ${toolRow('photo', '原图与元数据', '查看文件格式和拍摄信息的保留范围。', button('original', '了解详情', 'link', 'more'))}
</section>
<section class="panel"><h2>传输与计划</h2>
 ${toolRow('shield','备份策略与手机方案','排除规则、设备切换、定期巡检与导入导出。',button('policyPanel','管理策略','secondary','',disabled()))}
 ${toolRow('speed','传输与通知',(s.limit?s.limit+' MB/s':'不限速')+' · Windows 通知'+(s.alerts?'已开启':'已关闭'),button('prefs','设置','secondary','',disabled()))}
 ${toolRow('refresh','自动备份与提醒',s.autoNote || '界面或托盘运行时生效，仅使用只增不删。',`<div class="actions">${button('autoSettings','计划与提醒','link','',disabled())}${autoSwitch()}</div>`)}
 ${toolRow('speed', '照片传输测速', '抽样测量手机读取、USB 传输和硬盘写入。测试文件不会计入备份。', button('test', '开始测速', 'secondary', '', disabled() || (!state.paused ? '' : 'disabled')))}
 ${toolRow('clock','任务日志','查看任务耗时、异常、断线和关机记录。',button('tasks','查看日志'))}
</section>
</div>`
}
let dashboard, chartKey='types', chartSource='phone'
const selectList=(id,label,values,value)=>`<select aria-label="${label}" id="${id}">${values.map(([k,v])=>`<option value="${k}" ${k===value?'selected':''}>${v}</option>`).join('')}</select>`
const when=t=>t?new Date(t*1000).toLocaleString('zh-CN',{hour12:false}):'暂无记录'
function statsPage() {
  const r=state.stats===dashboard?.id?dashboard:null
  const head=`<section class="panel stats-summary"><div class="headline"><h2>相册与备份</h2><div class="actions">${button('statsRefresh','刷新统计','secondary','refresh',disabled())}${button('spaceOptions','空间释放助手','primary','phone',disabled())}</div></div>
    <p class="sub">${esc(state.destination)} ${r?' · '+esc(r.date):''}</p>
    ${r?.indexOnly?`<p class="sub" id="statsIndex">${uiLabel('快速浏览 · 按备份索引汇总，未遍历硬盘或手机。点「刷新统计」核对实时占用及手机变化。','Index only. Refresh statistics to check both devices.')}</p>`:''}
    ${r?.cached||r?.fromScan?`<p class="alert" id="statsSnapshot">${icon('clock')}<span>${r.cached?uiLabel('上次统计','Last snapshot'):uiLabel('沿用本次手机清单','Recent phone scan')} · ${esc(r.fromScan||r.date)}　${uiLabel('如有文件变动，请点「刷新统计」重新核对。','Refresh statistics to check for changes.')}</span></p>`:''}`
  if (!r) return head+`<p class="space">${state.busy?'正在读取目录…':'刷新统计可查看当前备份，连接手机后还可查看所选目录的备份覆盖率。'}</p></section>`
  const p=r.phone, d=r.local
  const source=p && chartSource==='phone'?p:d
  const rate=p?.count?100*(p.count-r.pending)/p.count:null
  const percent=rate===null?'':rate<100&&rate>99.99?'>99.99':rate>0&&rate<0.01?'<0.01':String(+rate.toFixed(2))
  const cards=[['手机所选目录',p?size(p.size):state.connection==='online'?'待刷新':'未连接',p?num(p.count)+' 个文件':'当前显示本地统计'],
    ['当前备份',size(d.size),num(d.count)+' 个文件'],['重复数据',size(r.duplicates),num(r.extra)+' 份额外副本'],['回收区',r.indexOnly?'—':size(r.trash),r.indexOnly?'刷新后显示':num(r.trashCount)+' 个版本']]
  const bars=source.groups[chartKey]
  const graph=bars.length?bars.slice(0,12).map(([name,count,bytes])=>`<div class="stat-bar"><div class="between"><b class="grow">${esc(name)}</b><small>${(100*bytes/(source.size||1)).toFixed(1)}% · ${num(count)} 项 · ${size(bytes)}</small></div><progress aria-label="${esc(name)}占用空间" value="${bytes}" max="${source.size||1}"></progress></div>`).join(''):'<p>没有可显示的文件。</p>'
  return head+`<div class="stat-cards">${cards.map(([k,v,n])=>`<div><span>${icon(({'手机所选目录':'phone','当前备份':'drive','重复数据':'photo','回收区':'archive'})[k])}${k}</span><strong>${v}</strong><small>${n}</small></div>`).join('')}</div>
    <div class="coverage">
      ${rate===null?'':`<div class="coverage-ring" role="img" aria-label="按文件数估算覆盖率 ${esc(percent)}%">
        <svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="44"/>
          <circle cx="50" cy="50" r="44" pathLength="100" stroke-dasharray="${rate} 100"/></svg>
        <strong>${esc(percent)}%</strong>
      </div>`}
      <div class="grow">
        ${rate!==null?`<h3>预计已覆盖 ${num(p.count-r.pending)} / ${num(p.count)} 个文件</h3>
          <p class="sub">按路径、大小和修改时间估算，未重新校验内容。</p>`:
          `<h3>${p?'所选目录暂无文件':'当前为本地统计'}</h3><p class="sub">${state.connection==='online'?'点击「刷新统计」可查看所选目录的备份覆盖率。':'连接手机并刷新统计后可查看所选目录的备份覆盖率。'}</p>`}
        <p class="sub">当前备份含历史保留项，重复量来自本地索引。${r.abnormal?'<b class="issue">未计入 '+num(r.abnormal)+' 项本地异常。</b>':''}</p>
      </div>
      ${rate===null?'':`<div class="pending-summary"><small>待备份</small><b>${num(r.pending)} 项 · ${size(r.pendingBytes)}</b></div>`}
    </div>
    <div class="stat-dates"><span>最近成功备份　${state.activity.backup?when(state.activity.backup):esc(r.last?date(r.last):'暂无记录')}</span><span>最近全面检查　${when(state.activity.audit)}</span></div>
    <div class="actions">${button('autoSettings','自动备份与提醒','link','clock',disabled())}${state.space?button('spaceReport','查看空间报告','link','more',disabled()):''}</div></section>
    <section class="panel distribution"><div class="headline"><h2>空间分布</h2><div class="actions">
    ${p?selectList('chartSource','统计范围',[['phone','手机所选目录'],['local','当前备份']],chartSource):''}
    ${selectList('chartKey','分组方式',[['types','文件类型'],['years','年份'],['months','月份'],['apps','来源应用'],['sources','来源目录'],['folders','完整目录']],chartKey)}</div></div>
    <p class="sub">日期按文件修改时间，来源应用按目录名推测。条形长度表示容量占比。${bars.length>12?'仅列前 12 项。':''}</p><div class="distribution-list">${graph}</div>
    <div class="actions space">${button('largeFiles','大文件排行','secondary','more')}${button('exportStats','导出完整统计','link','down')}</div></section>`
}
function spaceOptions() {
  showDialog('空间释放助手',`<p>按文件修改时间筛选所选目录中的照片和视频，核对手机与已备份原图的 SHA-256。大相册可能耗时较长。</p>
  <div class="pc-summary"><strong>只生成建议，不删除手机文件</strong><p class="sub">单盘检查用于查漏。仅两块独立硬盘均通过健康检查且内容一致时，才列为优先候选。请保留配套文件，注意云相册同步删除。</p></div>
  <div class="between space"><b>检查范围</b>${selectList('spaceDays','检查范围',[[365,'1 年前'],[730,'2 年前'],[180,'180 天前'],[90,'90 天前'],[0,'全部时间']],spaceDays)}</div>
  <div class="actions">${button('singleCheck','仅核对当前盘')}${button('doubleCheck','选第二块盘核对','primary')}</div>`)
}
async function spacePanel() {
  const r=await call('report',{kind:'space',id:state.space})
  reportData=r
  const ready=r.rows.filter(row=>row[0]==='双盘已核对')
  const single=r.rows.filter(row=>row[0]==='单盘已核对')
  showDialog('手机空间检查报告',`<p class="sub">${esc(r.date)} · ${r.days?r.days+' 天前':'全部时间'} · ${num(r.rows.length)} 项</p>
    <p class="sub">${r.locations.map(esc).join('<br>')}</p>
    <div class="pc-summary"><strong>双盘核对通过 ${num(ready.length)} 项 · 候选容量 ${size(ready.reduce((n,row)=>n+row[2],0))}</strong><p>仅单盘通过 ${num(single.length)} 项 · ${size(single.reduce((n,row)=>n+row[2],0))}，建议保留手机原件。</p></div>
    ${r.warnings.map(w=>`<p class="alert error">${esc(w)}</p>`).join('')}
    <p class="sub">仅反映检查时的状态。助手不会删除手机文件。日期、类型等条件排除了 ${num(r.excluded)} 项。${state.mode==='mirror'?'镜像下次会移出手机已删文件，建议先切回只增不删。':''}</p>
    ${itemTable(r.rows.map(([label,name,n,m,checks])=>[label,name+'\n'+m+(checks.length>1?' · 第二盘 '+checks[1]:''),n]))}
    <div class="actions">${button('spaceOptions','重新检查')}${button('exportReport','导出报告','primary')}</div>`)
  displayItems()
}
function autoPanel(enable) {
  const s=state
  showDialog('自动备份与提醒',`<p>仅在界面或托盘运行时执行。绑定当前手机、目录和磁盘，使用只增不删。遇到磁盘风险时跳过。</p>
    <div class="pc-summary">${esc(s.root)}</div>
    <label class="pick"><input type="checkbox" id="enableAuto" ${enable?'checked':''}>允许自动写入备份，无需逐次确认</label>
    <div class="between space"><b>自动执行</b>${selectList('period','执行间隔',[[0,'启动或重连时'],[1,'另每 1 小时'],[6,'另每 6 小时'],[12,'另每 12 小时'],[24,'另每 24 小时']],s.interval)}</div>
    <div class="between space"><b>最低电量</b>${selectList('minimum','最低电量',[0,20,40,60,80].map(x=>[x,x?x+'%':'不限']),s.batteryMin)}</div>
    <label class="pick"><input type="checkbox" id="chargingOnly" ${s.chargingOnly?'checked':''}>仅在手机充电时执行</label>
    <div class="between space"><b>页面提醒</b>${selectList('reminder','提醒间隔',[[0,'关闭'],[7,'7 天未备份'],[14,'14 天未备份'],[30,'30 天未备份']],s.remind)}</div>
    <p class="sub">提醒可单独开启。更改范围或切换镜像会关闭自动执行。切换位置后，其他设备方案的已授权计划仍会保留，可在设备方案内停用。</p>
    <div class="actions">${button('close','取消')}${button('enableAuto','保存设置','primary')}</div>`)
}
function autoSwitch() {
  return `<button data-act="automatic" class="auto-toggle" role="switch" aria-label="自动备份" aria-checked="${state.automatic}" ${disabled()}><span></span>${state.automatic?'已开启':'已关闭'}</button>`
}
let reportData, currentItems, reportOffset, shownItems
function downloadReport() {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(reportData,null,2)], {type:'application/json'}))
  link.download = reportData.system?'Backup-diagnostics.json':reportData.roots?'备份策略.json':reportData.rows && !reportData.locations?'任务日志.json':reportData.locations?'空间检查报告.json':reportData.local?'相册统计.json':reportData.groups ? '重复文件报告.json' : reportData.items ? '备份变更预览.json' : '备份检查报告.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
function displayItems(reset=true) {
  if (reset) reportOffset = 0
  const filter = $('#detailType').value, q = $('#detailQuery').value.toLowerCase()
  shownItems = currentItems.filter(([type,name])=>(!filter || type===filter) && name.toLowerCase().includes(q))
  $('#detailRows').innerHTML = shownItems.slice(reportOffset,reportOffset+60).map(([type,name,n,old])=>
    `<div class="entry"><span class="pill${(reportData?.locations && type!=='双盘已核对') || ['警告','失败'].includes(type)?' caution':''}">${esc(type)}</span><span class="grow">${esc(name)}</span><small>${old==null?'':size(old)+' → '}${n==null?'':size(n)}</small></div>`).join('') || '<p>没有匹配的记录</p>'
  $('#detailRows').scrollTop=0
  $('#detailPage').innerHTML=`<small>共 ${num(shownItems.length)} 项</small>${paging(reportOffset,shownItems.length,60).replace('data-act="prev"','data-act="detailPrev"').replace('data-act="next"','data-act="detailNext"')}`
}
function itemTable(rows) {
  currentItems=rows
  return `<div class="searchbar space"><select id="detailType" aria-label="类别"><option value="">全部类别</option>${[...new Set(rows.map(r=>r[0]))].map(k=>`<option>${esc(k)}</option>`).join('')}</select>
    <input id="detailQuery" aria-label="搜索路径" placeholder="搜索路径或文件名"></div><div id="detailRows"></div><div id="detailPage"></div>`
}
async function duplicatePanel() {
  const r = await call('report',{kind:'duplicates',id:state.duplicates})
  reportData = r
  const rows = r.groups.map((g,i)=>['重复组','第 '+num(i+1)+' 组 · '+g.paths.length+' 份\n'+g.paths.join('\n'),g.size,null])
  showDialog('手机重复文件',`<div class="pc-summary"><strong>${num(r.groups.length)} 组 · 重复副本 ${num(r.extra)} 个 · ${size(r.bytes)}</strong>
  <p class="sub">${esc(r.date)} · 扫描 ${num(r.total)} 项，核对 ${num(r.checked)} 项内容。每组右侧显示单个文件大小。重复量按每组扣除一份计算。</p></div>
  <p>仅列出字节完全相同的非空文件。不会删除原件，备份仍保留每个目录。</p>
  ${rows.length?itemTable(rows):'<p class="space">未发现重复文件。</p>'}
  <div class="actions">${button('duplicates','重新检查')}${button('exportReport','导出报告','primary')}</div>`)
  if (rows.length) displayItems()
}
async function auditPanel() {
  const r=state.audit ? await call('report',{kind:'audit',id:state.audit}) : null
  reportData=r
  showDialog('原图完整性检查',`<p>快速检查核对路径与大小，修改时间变化时再校验内容。全面检查逐文件回读 SHA-256，不含回收区和旧版 TAR。</p>
    <div class="actions">${button('quickAudit','快速检查')}${button('deepAudit','全面检查','primary')}</div>
    ${r?`<div class="pc-summary"><strong>${r.quick?'快速':'全面'}检查 · ${esc(r.date)}</strong>
    <p>共 ${num(r.total)} 项 · 异常 ${num(r.issues.length)} 项 · 跳过内容校验 ${num(r.skipped)} 项</p>
    ${r.issues.length?`<p>${r.repairable==null?'手机原件未核对，请连接原手机。':'可从手机修复 '+num(r.repairable.length)+' 项'}</p>`:''}</div>
    ${r.issues.length?itemTable(auditItems(r))+'<p class="sub">只修复与历史 SHA-256 一致的手机原件。原件已变化、找不到或本地读取失败时跳过。修复后全面复查。</p>':''}
    <div class="actions">${button('exportReport','导出报告')}${r.issues.length?button('repair','修复可恢复项','primary'):''}</div>`:''}`)
  if (r?.issues.length) displayItems()
}
function auditItems(r) {
  const available = new Set(r.repairable || [])
  return r.issues.map(([n,t,s])=>[t+(r.repairable==null?'':available.has(n)?' · 可修复':' · 无匹配原件'),n,s])
}
async function omissionsPanel() {
  reportData=await call('report',{kind:'omissions',id:state.omissions})
  const r=reportData
  showDialog('媒体遗漏检查',`<p>当前范围外有 ${num(r.count)} 项 · ${size(r.size)}，分布在 ${num(r.folders.length)} 个位置。另有 ${num(r.excluded)} 项被规则排除。</p>
  ${r.direct.length?`<details class="space"><summary>根目录散落媒体 · ${num(r.direct.length)} 项</summary>${r.direct.map(([name,n])=>`<p class="sub">${esc(name)} · ${size(n)}</p>`).join('')}</details>`:''}
  <p class="sub">目录会递归加入，根目录选项只包含该层媒体及配套文件。此报告比较选择范围，未逐一核对电脑副本。</p>
  <p class="sub">不含应用私有区、Android/data、obb 和 .thumbnails。疑似缓存按目录名判断，请核对。</p>
  ${r.unavailable.length?`<p class="alert error">未能检查 ${esc(r.unavailable.map(sourceName).join('、'))}</p>`:''}
  <div id="missed">${r.folders.map((g,i)=>`<label class="pick"><input type="checkbox" data-missed="${i}"><span class="grow">${esc(sourceName(g.path))} ${g.cache?'<b>疑似缓存</b>':''}<p class="sub">${g.count} 项 · ${size(g.size)} · ${esc(g.example.split('/').pop())}</p></span></label>`).join('')}</div>
  <div class="actions">${button('omissions','重新扫描')}${button('includeMissed','加入选中目录','primary','',r.folders.length?'':'disabled')}</div>`)
}
async function healthPanel(fresh=false) {
  showDialog('硬盘健康','<p>正在读取所选磁盘的健康数据…</p>')
  const h=await call('health',{fresh})
  if (!$('dialog').open || !['硬盘健康','Drive health'].includes($('#dialog-title').textContent)) return
  const values={'Windows 状态':h.status,'SMART 总体状态':h.smart==null?'未获取':h.smart?'通过':'未通过','温度':h.temperature==null?'未获取':h.temperature+' °C','通电时间':h.powerHours==null?'未获取':h.powerHours+' 小时','未纠正读取错误':h.errors??'未获取',...h.attributes}
  showDialog('硬盘健康',`<b>${esc(state.drive)} · 物理磁盘 ${h.number} · ${esc(h.model)}</b><p class="sub">${esc(h.checked)} · 页面打开时约每 5 分钟更新</p>
   ${h.risk?`<p class="alert error">${esc(diskRisk(h))}${esc(h.notice)}</p>`:''}
   ${Object.entries(values).map(([k,v])=>`<div class="between health-row"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}
   <p class="sub">近 30 天磁盘事件 7 / 51 / 153 中，最近 500 条按磁盘编号匹配 ${h.events} 条。编号可能复用。${esc(h.recent.join('，'))}</p>
   <p class="sub">部分硬盘或权限下数据不完整。通过总体检查仍可能存在错误。</p><div class="actions">${button('healthRefresh','重新读取','primary','refresh')}</div>`)
}
function guide() {
  showDialog(
    '连接手机',
    `${
      state.connection === 'missing'
        ? `<section class="installer">
 <h3>配置 ADB</h3><p class="sub">从 Google 下载稳定版平台工具，核对发布清单后，将 ADB 放在本程序目录。不会更改系统环境变量。</p>
 <label class="pick"><input id="license" type="checkbox"><span>我已阅读并同意 <a href="https://developer.android.com/studio/terms" target="_blank" rel="noopener noreferrer">Android SDK 许可条款</a></span></label>
 ${button('install', '下载并配置 ADB', 'primary', 'down', 'disabled')}</section>`
        : ''
    }
 <ol><li>也可从 <a href="https://developer.android.com/tools/releases/platform-tools" target="_blank" rel="noopener noreferrer">Google 官方下载页</a> 获取 Windows 版 Platform-Tools。将解压出的 <code>platform-tools</code> 文件夹放在程序目录中，确保里面有 <code>adb.exe</code>。<div>${button('program', '打开程序目录', 'link', 'folder')}</div></li>
 <li>在「关于手机」中连续点按版本号或系统版本以启用开发者选项，再搜索「USB 调试」并开启。小米通常在「更多设置」，三星可在「软件信息」中找到版本号。</li>
 <li>用数据线连接一台手机并解锁，只接受自己信任的电脑发出的调试请求。若无提示，请尝试另一根数据线或 USB 口。</li>
 <li>连接后选好手机目录，先扫描，再确认首次或增量备份。用完可在手机上关闭 USB 调试。</li></ol>
 <div class="actions">${button('close', '关闭')}${button('detect', '重新检测', 'primary', 'refresh', disabled())}</div>`, '[data-act=wizard]',
  )
}
function settings() {
  if (state.mode === 'mirror') {
    showDialog('镜像校验', `<p>镜像模式会逐文件核对原件并回读新写入的文件。切回只增不删后可调整校验方式。</p>
      <div class="actions">${button('close', '知道了', 'primary')}</div>`,'[data-act=checks]')
    return
  }
  showDialog(
    '完整性校验',
    `<p>所有模式按原字节备份。仅逐文件核对会在扫描时重新计算未变更文件的摘要。</p>
 ${[
   ['original', '扫描时也逐个核验已有文件，能发现大小和时间相同的内容变化。大型相册会明显更慢。'],
   ['disk', '回读新写入的原图并比对 SHA-256，平衡速度与可靠性。'],
   ['fast', '保存原图时计算 SHA-256，之后可在备份工具中手动回读。'],
 ]
   .map(
     ([mode, hint]) =>
       `<label class="pick"><input type="radio" name="check" value="${mode}" ${state.check === mode ? 'checked' : ''}><div>${descriptions[mode]}<p class="sub">${hint}</p></div></label>`,
   )
   .join('')}
 <div class="actions">${button('close', '取消')}${button('setCheck', '保存', 'primary')}</div>`, '[data-act=checks]',
  )
}
function openPicker() {
  chooser = [...state.roots]
  parent = ''
  allFiles = state.allFiles
  choiceError = ''
  subfolders = []
  showDialog('选择手机目录', '<div id="picker"></div>','[data-act=wizard]')
  drawPicker()
  if (state.connection === 'online') browse('')
}
let browsing = 0,
  loading = false
async function browse(path) {
  const n = ++browsing
  parent = path
  subfolders = []
  choiceError = ''
  loading = true
  drawPicker()
  try {
    const data = await call('folders', { parent: path })
    if (n === browsing) subfolders = data.folders
  } catch (e) {
    if (n === browsing) choiceError = e.message
  } finally {
    if (n === browsing) {
      loading = false
      drawPicker()
    }
  }
}
const beneath = (path, ancestor) => path.startsWith(ancestor + '/')
function toggleRoot(path) {
  if (chooser.includes(path)) chooser = chooser.filter((x) => x !== path)
  else if (!chooser.some((x) => beneath(path, x)))
    chooser = [...chooser.filter((x) => !beneath(x, path)), path]
  drawPicker()
}
function drawPicker() {
  if (!$('#picker')) return
  const online = state.connection === 'online'
  const children = online ? subfolders : state.sources
  const pane = $('#folders')
  const scroll = pane?.scrollTop || 0
  $('#picker').innerHTML =
    `<div class="between"><b>已选 ${chooser.length} 个目录</b><div class="actions">${button('defaults', '常用目录', 'link')}${button('clear', '清空', 'link')}</div></div>
 <div class="chips">${chooser.map((path, i) => button('remove', esc(sourceName(path)), 'chip', 'close', `data-i="${i}"`)).join('')}</div>
 <p class="sub">勾选父目录会包含其所有子目录。只想备份部分子目录时，请先取消父目录。</p>
 <div class="trail">${parent ? button('up', '上一级', 'back-link', 'back', 'aria-label="返回上一级"') : icon('phone')}<b>${online ? '内部存储' + esc(parent ? '/' + parent : '') : '常用目录 · 连接后可逐层浏览'}</b></div>
 <div id="folders">${
   loading
     ? '正在读取目录…'
     : choiceError
       ? esc(choiceError)
       : !children.length
         ? '这里没有可浏览的子目录。'
         : children
             .map((path, i) => {
               const inherited = chooser.some((x) => beneath(path, x)),
                 checked = chooser.includes(path) || inherited
               return `<div class="folderRow"><input type="checkbox" data-root="${i}" aria-label="选择 ${esc(path)}" ${checked ? 'checked' : ''} ${inherited ? 'disabled' : ''}>
 <button data-act="enter" data-i="${i}">${icon('folder')}<div class="grow">${esc(online ? path.split('/').pop() : path)} <small>${inherited ? '已包含' : labels[path] || ''}</small></div>${online ? icon('more') : ''}</button></div>`
             })
             .join('')
 }</div>
 <label class="pick"><input type="checkbox" id="looseFiles" ${chooser.includes('.')?'checked':''}>内部存储根目录的散落图片、视频与配套文件（不含子目录）</label>
 <label class="pick"><input type="checkbox" id="allFiles" ${allFiles ? 'checked' : ''}>保留下载和应用媒体目录内的其他文件</label>
 <p class="sub">默认在 Download 和 Android/media 下筛选常见媒体及 XMP、AAE 等文件。勾选可保留其他配套文件，也会包含非媒体内容。跳过 .thumbnails 缓存。</p>
 <div class="actions">${button('close', '取消')}${button('save', '保存选择', 'primary', '', chooser.length ? '' : 'disabled')}</div>`
  $('#folders').scrollTop = scroll
}
let pcDrives = [], pcFolder = null, pcRequest = 0, comparing=false, spaceDays=365
const pcJoin = (base, name) => base.replace(/[\\/]+$/, '') + '\\' + name
async function openDestination(copy=false) {
  comparing=copy
  pcDrives = []
  pcFolder = null
  showDialog(copy==='union'?'另存所有不同版本':copy==='collection'?'选择相册导出位置':copy==='space'?'选择第二份备份':copy?'选择副本或迁移目标':'选择电脑备份位置', `<div id="pcPicker">
    ${copy==='union'?'<p>请在备份库外选择已有文件夹。确认后，每种内容将校验并复制一份到新的「版本对比」子目录。原件与相册均保留。</p>':copy==='collection'?`<p class="sub">选择父文件夹，导出时会新建「${esc(currentCollection().title)}」文件夹。</p>
      <label class="label"><input id="collectionTree" type="checkbox">保留手机目录结构</label><label class="label"><input type="checkbox" id="withCompanions">同时导出同目录的配套文件与连拍组（请核对预览）</label>`:copy==='space'?'<p>选择另一块物理硬盘上包含「当前备份」和索引的文件夹。只读取，不切换位置。</p>':copy?`<p class="sub">源位置 · ${esc(state.destination)}。请选择独立的目标文件夹。</p>`:''}
    <div class="between"><b>本地、移动硬盘和已映射 NAS</b>${button('driveRefresh', '刷新磁盘', 'link', 'refresh')}</div>
    <div id="drives">正在检测磁盘…</div>
    <div class="searchbar"><button class="back-link" data-act="pcUp" disabled aria-label="上一级文件夹">${icon('back')}上一级</button>
      <input id="pcPath" aria-label="备份文件夹完整路径" autocomplete="off" spellcheck="false" placeholder="输入或粘贴完整路径">
      ${button('pcGo', '查看', 'secondary')}</div>
    ${suggestedFolder()}<div id="pcContents"></div>
    <div class="actions">${button('close', '取消')}${button('pcSave', copy==='union'?'确认校验并另存':copy==='collection'?'预览导出':copy==='space'?'核对两块硬盘':copy?'比较两处备份':'使用此位置', 'primary', 'check', 'disabled')}</div>
  </div>`,'[data-act=wizard],#spaceDays,#unionDetail')
  $('#pcPath').value = ['collection','union'].includes(copy) ? state.destination.replace(/([\\/])[^\\/]+[\\/]?$/,'$1') : state.destination
  await refreshDrives()
}
async function refreshDrives() {
  const n = ++pcRequest
  const { drives } = await call('drives')
  if (n !== pcRequest || !$('#pcPicker')) return
  pcDrives = drives
  $('#drives').innerHTML = drives.map((d, i) =>
    `<button class="pc-drive" data-act="pcDrive" data-i="${i}" aria-pressed="false">
      <span class="label">${icon('drive')}${esc(d.drive)}${d.network?' · NAS':''}</span>
      <progress class="${d.free<20e9?'low':''}" max="${d.total}" value="${d.total - d.free}" aria-label="已用空间"></progress>
      <small>${gib(d.free)} 可用${d.free<20e9?' · 较少':''}</small>
    </button>`).join('') || '<p>没有找到可用磁盘</p>'
  await pcBrowse($('#pcPath').value)
}
async function pcBrowse(path) {
  const n = ++pcRequest
  pcFolder = null
  $('#feedback').hidden = true
  $('#pcPath').value = path
  $('#pcContents').innerHTML = '<p class="space">正在读取目录和备份清单…</p>'
  $('[data-act=pcSave]').disabled = $('[data-act=pcUp]').disabled = true
  let info
  try {
    info = await call('directory', { path })
  } catch (e) {
    if (n === pcRequest && $('#pcPicker')) {
      $('#pcContents').innerHTML = `<p class="alert error">${esc(e.message)}</p>`
    }
    return
  }
  if (n !== pcRequest || !$('#pcPicker')) return
  pcFolder = info
  $('#pcPath').value = info.path
  $('[data-act=pcUp]').disabled = info.parent === info.path
  $('[data-act=pcSave]').disabled = comparing==='space' ? !info.indexed || info.path===state.destination : comparing ? info.path===state.destination : !!info.error
  document.querySelectorAll('.pc-drive').forEach((el, i) => {
    const active = pcDrives[i].drive.toLowerCase() === info.drive.toLowerCase()
    el.setAttribute('aria-pressed', String(active))
    if (active) {
      el.querySelector('small').textContent = gib(info.free) + ' 可用'
      el.querySelector('progress').value = info.total - info.free
    }
  })
  let summary = info.indexed || info.batches
    ? `已识别 ${num(info.batches)} 个备份批次 · ${num(info.count)} 个文件${info.legacy ? '（含旧版归档）' : ''}`
    : info.exists ? '未发现本助手的备份记录' : '新位置 · 首次备份时自动创建'
  if (info.pending) summary += ' · 有未完成的分包'
  if (info.interrupted) summary += ' · 切换后将检查中断的操作'
  $('#pcContents').innerHTML = `
    <div class="between pc-head"><b>子文件夹</b>${button('pcNew', '新建文件夹', 'link', 'folder')}</div>
    <div class="searchbar" id="pcNewRow" hidden><input id="pcName" placeholder="输入新文件夹名" aria-label="新文件夹名" autocomplete="off">
      ${button('pcCreate', '确认', 'secondary')}</div>
    <div id="pcFolders">${info.children.map((name, i) =>
      `<div class="folderRow"><button data-act="pcChild" data-i="${i}">${icon('folder')}<span class="grow">${esc(name)}</span>${icon('more')}</button></div>`).join('') ||
      '<p class="sub">没有可浏览的子文件夹</p>'}</div>
    ${info.notice ? `<p class="alert error">${esc(info.notice)}</p>` : ''}
    ${['union','collection'].includes(comparing)?`<section class="pc-summary"><b>${esc(info.path)}</b><p>${diskFree(info)} 可用</p></section>`:info.error ? `<p class="alert error">${esc(info.error)}</p>` : `<section class="pc-summary">
      <strong>${summary}</strong><p class="sub">${esc(info.drive)} 可用 ${diskFree(info)}</p>
      <p class="sub">原图将保存到 ${esc(pcJoin(info.path, '当前备份'))}</p>
    </section>`}
    <p class="sub">${comparing==='union'?'若某版本离线或校验失败，将停止并保留已完成的副本。':comparing==='collection'?'请在备份库外选择位置。已有文件夹会保留，新文件夹自动加序号。':comparing==='space'?'需选择已建立原图索引的备份目录。':comparing?'比较不会写入文件。若上次迁移中断，请选择同一目标重新比较。':'回收区与当前备份同级。切换位置不会搬移原有文件，备份前请重新扫描手机。'}</p>`
}
async function saveDestination() {
  if (!pcFolder || (!comparing && pcFolder.error) || $('#pcPath').value !== pcFolder.path) return
  if (comparing==='union'){
    const data={id:unionData.id,rid:unionRid,path:pcFolder.path,volume:pcFolder.volume,confirm:true}
    close()
    return start('unionExport',data)
  }
  if (comparing==='collection') return previewCollection()
  if (comparing) {
    if (comparing==='space') return reportFromDialog('space',spacePanel,{days:spaceDays,path:pcFolder.path,volume:pcFolder.volume})
    return reportFromDialog('compare',transferPanel,{path:pcFolder.path,volume:pcFolder.volume})
  }
  $('[data-act=pcSave]').disabled = true
  try {
    await action('destination', { path: pcFolder.path, volume: pcFolder.volume })
    close()
    go('home',true)
    toast(`保存位置已更新，已识别 ${num(state.packs.length)} 个备份批次。`)
  } catch (e) {
    if ($('#pcPicker')) $('[data-act=pcSave]').disabled = false
    throw e
  }
}
let findSerial=0
async function find(startAt) {
  const id = state.locationId,stamp=++findSerial,term=query
  const r = await call('find', { q: term, offset: startAt })
  if (id !== state.locationId||stamp!==findSerial||term!==query||view!=='search') return
  offset = startAt
  results = r
  revision = ''
  paint()
}
function savePrefs(change) {
  return action('save', { roots: state.roots, allFiles: state.allFiles, check: state.check, mode: state.mode, ...change }).then(
    () => {
      close()
      toast('设置已保存在这台电脑上')
    },
  )
}
async function changeList(confirm) {
  const p = state.preview
  const diff = await call('changes', { preview: p.id })
  if (state.preview?.id !== p.id) return
  const mirror = p.mode === 'mirror'
  showDialog(mirror ? '核对镜像变更' : '电脑上的备份变更',
    `<p class="${mirror?'alert warning':''}">${mirror ? `${diff.files.length ? num(diff.files.length)+' 个文件将按原目录移入回收区。' : '没有文件需要移入回收区。'}仅清理已空的目录，手机上的文件不会被删除。`
       : '手机上已没有下列文件，电脑副本将继续保留。'}</p>
     ${diff.files.length || diff.folders.length ? `<pre class="diff-paths">${diff.files.map(esc).join('\n')}${diff.folders.length ? (diff.files.length ? '\n\n' : '') + '空目录\n' + diff.folders.map(esc).join('\n') : ''}</pre>` : ''}
     ${diff.renames.length ? `<p>以下原图直接移动或改名，旧路径不再保留，无需移入回收区。</p><pre class="diff-paths">${diff.renames.map(pair=>pair.map(esc).join(' → ')).join('\n')}</pre>` : ''}
     ${diff.missing.length ? `<p>两端都找不到的文件${mirror ? '，确认后仅移除备份记录' : '，请检查其他副本'}</p>
     <pre class="diff-paths">${diff.missing.map(esc).join('\n')}</pre>` : ''}
     ${mirror ? `<p class="sub">回收区位于 ${esc(state.binPath)}，不会自动清空。</p>` : ''}
     ${confirm && p.danger ? '<label class="alert warning"><input id="mirrorSafety" type="checkbox">大批量移除，请核实手机目录均可访问。我已核对清单。</label>':''}
     <div class="actions">${button('close', confirm ? '取消' : '关闭')}
     ${confirm ? button('confirmMirror', '确认变更并执行镜像', 'primary', 'check', `data-preview="${esc(p.id)}"`) : ''}</div>`)
}
let wanted=null, pendingReportOpen=false, library, selected, libPage, libRows, imageUrl
async function runReport(kind,open,opts={}) {
  wanted={kind,open}
  try { await start(kind,opts) } catch(e) { wanted=null; throw e }
}
async function transferPanel() {
  const r=await call('report',{kind:'transfer',id:state.transfer})
  reportData=r
  const rows=r.items.filter(a=>a[0]!=='跳过').concat(r.extra.map(n=>['仅目标保留',n,null]))
  showDialog('核对迁移与副本',`<div class="path-pair">从 ${esc(r.source)}<br>到 ${esc(r.path)}</div>
   <div class="pc-summary"><strong>待复制 ${num(r.items.length-r.skipped)} 项 · ${size(r.size)}</strong>
   <p>已匹配 ${num(r.skipped)} 项 · 替换 ${num(r.replaced)} 项 · 目标可用 ${diskFree(r)}</p></div>
   ${r.sameDisk?'<p class="alert error">源和目标在同一物理硬盘，无法防范整盘故障。</p>':r.sameDisk==null?'<p class="sub">无法确认物理硬盘，请核对目标盘。</p>':''}
   ${r.notice?`<p class="alert error">${esc(r.notice)}</p>`:''}
   ${r.resuming?'<p>已识别中断的迁移，将跳过匹配文件。</p>':''}
   <p class="sub">包括当前原图、历史回收区、旧版归档及索引，不含临时断点和已恢复文件。替换前把目标旧文件移入目标回收区。目标独有的原图保留。</p>
   ${rows.length?itemTable(rows):'<p>文件内容一致，可完成索引同步。</p>'}
   ${r.warning?`<p class="alert error">${esc(r.warning)}</p>`:''}
   <label class="pick"><input type="checkbox" id="afterCopy">校验完成后切换到目标位置并关闭自动备份</label>
   <p class="sub">两种操作都保留源盘。中断后请从原位置重新比较并继续。</p>
   <div class="actions">${button('close','取消')}${button('migrate','复制并校验','primary','check',r.warning?'disabled':'')}</div>`)
  if (rows.length) displayItems()
}
async function libraryPanel(binOnly) {
  library=await call('report',{kind:'versions',id:state.versions})
  selected=new Set()
  drawLibrary(binOnly?'bin':'all')
}
function drawLibrary(tab,query='',from='') {
  const old=library.rows.filter(r=>r.tag)
  showDialog('历史版本与回收区',`<div id="library">
    <div class="lib-tabs">${[['all','全部版本'],['bin','回收区'],['events','变更时间线']].map(([k,label])=>button('lib'+k,label,k===tab?'primary':'secondary')).join('')}</div>
    <p class="sub">当前版本 ${num(library.rows.length-old.length)} 项 · 回收区 ${num(old.length)} 项 · ${size(old.reduce((s,r)=>s+r.size,0))}</p>
    <div class="searchbar space"><input id="libQuery" placeholder="搜索文件路径、日期或变更类型" aria-label="筛选历史版本" value="${esc(query)}" data-tab="${tab}"></div>
    <div id="libRows"></div><div id="libPages"></div>
    ${tab==='events'?'<p class="sub">按提交批次记录。早期备份可能没有操作明细。</p>':`
    <div class="between"><span id="picked"></span>${button('libSelect','选中本页','link')}${button('libClear','清空选择','link')}</div>
    <div class="actions">${tab==='bin'?button('libDelete','清理所选','danger'):''}${button('libRecover','另存所选','primary')}</div>
    <p class="sub">每次最多 500 项。另存到「已恢复文件」，按版本和原路径分开，不覆盖现有文件。旧版 TAR 请在查找与恢复中提取。</p>`}
    </div>`,from)
  filterLibrary()
}
function filterLibrary() {
  const tab=$('#libQuery').dataset.tab, q=$('#libQuery').value.toLowerCase()
  libPage=0
  libRows=[]
  selected.clear()
  const rows=tab==='events'?library.events:library.rows
  rows.forEach((r,i)=>{
    if (tab==='bin' && !r.tag) return
    if (!q || [r.name,r.date,r.kind].some(x=>x?.toLowerCase().includes(q)) ||
        r.paths?.some(a=>a[1].toLowerCase().includes(q))) libRows.push(i)
  })
  renderLibrary()
}
function renderLibrary() {
  const events=$('#libQuery').dataset.tab==='events'
  $('#libRows').innerHTML=libRows.slice(libPage,libPage+30).map(i=>{
    if (events) {
      const e=library.events[i]
      return `<div class="entry"><div class="grow"><b>${esc(date(e.date))} · ${esc(e.kind)}</b><p>新增 ${num(e.added)} · 更新 ${num(e.changed)} · 移出 ${num(e.removed)} · 移动 ${num(e.moved)} · 目录 ${num(e.folders)}</p></div>${button('eventPaths','明细','link','',`data-i="${i}"`)}</div>`
    }
    const r=library.rows[i]
    return `<div class="entry"><input type="checkbox" data-version="${i}" aria-label="选择 ${esc(r.name)}" ${selected.has(i)?'checked':''}><div class="grow"><b>${esc(r.name)}</b>
      <p>${esc(date(r.date))} · ${esc(r.kind)} · ${size(r.size)}</p></div>
      ${/\.(jpe?g|png|webp)$/i.test(r.name)&&r.size<=25e6?button('picture','预览','link','',`data-i="${i}"`):''}
      ${button('byPath','同路径','link','',`data-i="${i}"`)}</div>`
  }).join('') || '<p class="space">没有匹配的记录。</p>'
  $('#libRows').scrollTop=0
  $('#libPages').innerHTML=paging(libPage,libRows.length,30).replace('data-act="prev"','data-act="libPrev"').replace('data-act="next"','data-act="libNext"')
  updateSelection()
}
function updateSelection() {
  if (!$('#picked')) return
  $('#picked').textContent=`已选 ${selected.size} 项 · ${size([...selected].reduce((s,i)=>s+library.rows[i].size,0))}`
  for (const el of document.querySelectorAll('[data-act=libRecover],[data-act=libDelete]')) el.disabled=!selected.size
}
async function handle(act, i) {
  if(act.startsWith('union'))return unionAction(act,i)
  if(['pageStart','pageApply','pageFull','pagePrev','pageNext','pageOpen','pageJump'].includes(act))return sliceAction(act,i)
  if(['cacheOptimize','cacheCoverage','cacheWarm'].includes(act))return previewHandle(act,i)
  if(act==='jumpTo') return jumpTo(i)
  if(act==='toSelection')return $('#selectionBar')?.scrollIntoView({block:'center'})
  if(act==='galleryTools'){
    showGalleryTools=!showGalleryTools
    $('[data-act=galleryTools]').setAttribute('aria-expanded',String(showGalleryTools))
    return
  }
  if(act==='findRoot'){
    const root=searchRoots()[i]
    if(root){
      $('#query').value=root+'/'
      $('#find').requestSubmit()
    }
    return
  }
  if(act==='allBatches'){
    $('#batchTerm').value=''
    $('#batchKind').value='all'
    drawBatches()
    $('#batchTerm').focus()
    return
  }
  if(act==='toolSection'){
    toolSection=i
    filterTools()
    return
  }
  if(act==='clearTools'){
    toolSection=-1
    $('#toolQuery').value=''
    filterTools()
    $('#toolQuery').focus()
    return
  }
  if(act.startsWith('rt'))return rtHandle(act,i)
  if(act.startsWith('guard'))return guardAction(act,i)
  if(act.startsWith('replica'))return replicaAction(act,i)
  if (Object.hasOwn(title, act)) {
    close()
    const back=pageReturn()
    if(pageTrail.at(-1)?.view===act&&back?.[0]===title[act])return back[1]()
    go(act)
    return
  }
  if(act.startsWith('mobile'))return mobileAction(act,i)
  if(act.startsWith('ai'))return aiHandle(act,i)
  switch (act) {
    case 'dialogUp':
    case 'dialogBack':return backDialog()
    case 'pageBack':return pageReturn()?.[1]()
    case 'showPreview':return togglePreview(true)
    case 'retryLink':return wakePage()
    case 'exitApp':return showDialog('退出助手','<p>所有窗口和托盘服务将停止。下次可双击程序重新打开。</p>'+button('close','返回')+button('exitConfirmed','确认退出','primary'))
    case 'exitConfirmed':return exitApp()
    case 'reviewRecovery':return showDialog('恢复前确认',`<p>自动备份${state.automatic?'已开启，恢复后可能立即执行':'已关闭'}。定期巡检${state.patrol?'每 '+state.patrol+' 天执行':'已关闭'}。上次的手动操作不会重做。</p>${button('close','暂不恢复')}${button('resumeSchedules','确认并继续','primary')}`)
    case 'resumeSchedules':await action('resumeSchedules');return close()
    case 'dismiss':
      hiddenMessage=JSON.stringify([state.job?.kind,state.job?.message,state.job?.status])
      return paint()
    case 'wirelessPanel': return wirelessPanel()
    case 'pair': case 'connect': case 'usb': {
      const code=$('#pairCode').value
      $('#pairCode').value=''
      await action('wireless',{action:act,code:act==='pair'?code:undefined,address:$(act==='pair'?'#pairAddress':'#wifiAddress').value})
      if(act==='pair') return toast('配对成功，请填写无线调试主页上的连接端口。')
      return close()
    }
    case 'vaultPanel': return vaultPanel()
    case 'vaultList': return vaultPanel($('#vaultPath').value.trim())
    case 'vaultSave': case 'vaultCheck': case 'vaultRestore': {
      const {path,volume}=vaultSelection
      if($('#vaultPath').value!==path) throw Error('路径已更改，请重新读取目录。')
      const password=$('#vaultPassword').value,snapshot=$('#vaultSnapshot')?.value
      if(password.length<12||act==='vaultSave'&&password!==$('#vaultRepeat').value) throw Error('请检查密码长度及两次输入。')
      close()
      return start(act,{path,volume,password,snapshot})
    }
    case 'diagnostics':
      reportData=await call('diagnostics')
      return downloadReport()
    case 'checkUpdate': return checkRelease(true)
    case 'getUpdate': {
      const el=$('[data-act=getUpdate]')
      el.disabled=true
      try {
        const r=await call('getUpdate',{tag:releaseInfo.tag})
        close()
        toast(r.setup?'正在启动安装程序。':'更新包已校验。')
      } finally {el.disabled=false}
      return
    }
    case 'wizard':
      if($('#dialog-title [data-step]')&&i<+$('#dialog-title [data-step]').dataset.step)return backDialog()
      return wizard(i||0)
    case 'finishWizard': close();return action('appearance',{welcome:false})
    case 'policyPanel': return policyPanel()
    case 'rulesPanel': return rulesPanel()
    case 'editRules': return dialogTrail.length?backDialog():rulesPanel(reportData.rules)
    case 'exportPolicy':
      reportData=await call(act)
      return downloadReport()
    case 'importPolicy': {
      const file=$('#policyFile').files[0]
      if(!file||file.size>2000000) throw Error('请选择小于 2 MB 的策略文件。')
      await action(act,{options:JSON.parse(await file.text())})
      close()
      return toast('策略已导入，请核对范围和备份模式。')
    }
    case 'setRules': case 'ruleTest': {
      const rules={patterns:$('#patterns').value.split('\n').map(p=>p.trim()).filter(Boolean),min:+$('#ruleMin').value,max:+$('#ruleMax').value}
      if(act==='ruleTest'){
        return reportFromDialog(act,ruleResult,{rules})
      }
      await action(act,{rules})
      close()
      return toast('已保存规则。')
    }
    case 'recheckDevice':
      return action('recheckDevice')
    case 'suggestPhone':
      if(!pcFolder||comparing||!state.phone.suggested)return toast('请先查看父目录。')
      return pcBrowse(pcJoin(pcFolder.path,state.phone.suggested))
    case 'savePhone': case 'forgetPhone': case 'usePhone': case 'disableProfile': case 'patrol':
      await action(act,{key:state.profiles[i]?.key,name:$('#phoneName')?.value,follow:!!$('#followPhone')?.checked,days:+$('#patrolDays')?.value})
      if(act==='usePhone'){close();return toast('已切换设备方案。')}
      if(act==='disableProfile'){policyPanel();return toast('已停用该手机的自动备份。')}
      policyPanel()
      return toast('已保存。')
    case 'rescuePanel': return rescuePanel()
    case 'resRefresh': return rescuePanel($('#resRoot').value)
    case 'resCheck': {
      const params={mode:$('#resMode').value,root:$('#resRoot').value,key:$('#resKey').value,other:$('#resOther').value,prefix:$('#resPrefix').value}
      if(params.mode==='export'&&!params.key) throw Error('请选择快照。')
      return reportFromDialog('rescue',rescueResult,params)
    }
    case 'applyRescue': {
      const report=$('dialog [data-report]').dataset.report
      close()
      return start('applyRescue',{report})
    }
    case 'similar': return start('album',{videos:true,similar:true})
    case 'showSimilar':
      photoQ=photoMonth=''
      photoFilter='similar'
      photoStart=0
      revision=''
      return paint()
    case 'timeline': {
      const month=$('#photoMonth').options[i+1].value
      photoMonth=photoMonth===month?'':month
      $('#photoMonth').value=photoMonth
      photoStart=0
      drawPhotos()
      return highlightMonth()
    }
    case 'collectionTab':
      if(i<0&&currentCollection()&&galleryBase)return pageReturn()[1]()
      if(i>=0&&!currentCollection()&&!aiResult)galleryBase=galleryOrigin()
      return switchCollection(album.collections[i]?.id||'')
    case 'collectMore':addOrigin=galleryOrigin();return switchCollection('',collectionId)
    case 'cancelAdd': return leaveAdd()
    case 'acceptAdd': return saveCollection(null,true)
    case 'newCollection': return chooseCollection('create')
    case 'renameCollection': return chooseCollection('rename')
    case 'deleteCollection': return chooseCollection('delete')
    case 'addCollection': return chooseCollection('add')
    case 'removeMembers': return chooseCollection('remove')
    case 'saveCollection': return saveCollection()
    case 'missingMembers': return missingMembers()
    case 'forgetMember': return saveCollection(i)
    case 'exportCollection': return openDestination('collection')
    case 'confirmExport':
      close()
      return start('exportAlbum',{plan:exportPreview.id})
    case 'pickLarge': {
      if(state.album!==album?.id||previewRows[photoIndex]!==i) return
      setPicked(i,!picked.has(i))
      return selectionBar()
    }
    case 'virtualMode': virtualMode=!$('#virtualPane');photoStart=0;return drawPhotos()
    case 'cacheSave':case 'previewOptions':case 'cacheClear':case 'cachedPage':case 'doClear':return previewHandle(act,i)
    case 'compareFit':case 'compareOne':return
    case 'draftLoad':case 'markEditor':case 'ruleEditor':case 'markSave':case 'ruleSave':case 'dropRule':case 'catalog':case 'catalogOut':case 'catalogIn':case 'comparePhotos':return studioHandle(act)
    case 'pickNone': resetPicked();saveDraft();return selectionBar()
    case 'pickPage': case 'pickAll':
      for(const row of act==='pickAll'?photoRows:photoRows.slice(photoStart,photoStart+($('#virtualPane')?virtualCount:30))) setPicked(row,true)
      return selectionBar()
    case 'reloadAlbum': saveDraft();await draftQueue;return start('album',{videos:true})
    case 'readDates': return start('album',{dates:true,videos:true})
    case 'photoPrev': case 'photoNext':
      photoStart+=act==='photoPrev'?-30:30
      drawPhotos()
      return $('#photos').scrollIntoView({block:'start'})
    case 'photo':
      // A debounced search can redraw the grid while the viewer is open.
      previewRows=photoRows
      return lightbox(i)
    case 'reviewPicks':
      if(!picked.size||album?.id!==state.album)return
      previewRows=[...picked]
      return lightbox(0)
    case 'film': return lightbox(i)
    case 'backPhoto': return lightbox(photoIndex-1)
    case 'forwardPhoto': return lightbox(photoIndex+1)
    case 'prefs': return preferences()
    case 'tasks': return taskHistory()
    case 'savePrefs':
      await action('preferences',{alerts:$('#alerts').checked,limit:+$('#speedCap').value})
      return close()
    case 'cancelPower': return action('cancelPower')
    case 'compare':
      return openDestination(true)
    case 'transferReport':
      return transferPanel()
    case 'migrate': {
      const change=$('#afterCopy').checked
      close()
      return start('migrate',{report:reportData.id,switch:change})
    }
    case 'versions':
    case 'bin':
      return runReport('versions',()=>libraryPanel(act==='bin'))
    case 'libbin':
    case 'liball':
    case 'libevents':
      return drawLibrary(act.slice(3))
    case 'byPath':
      if($('#libQuery').dataset.tab==='all'&&$('#libQuery').value===library.rows[i].name)return
      return drawLibrary('all',library.rows[i].name,'#library')
    case 'eventPaths':
      showDialog('批次变更',itemTable(library.events[i].paths)+`<div class="actions">${button('dialogUp','返回时间线')}</div>`,'#library')
      return displayItems()
    case 'libPrev':
    case 'libNext':
      libPage+=act==='libNext'?30:-30
      return renderLibrary()
    case 'libSelect':
      for (const index of libRows.slice(libPage,libPage+30)) if (selected.size<500) selected.add(index)
      return renderLibrary()
    case 'libClear':
      selected.clear()
      return renderLibrary()
    case 'picture': {
      const r=library.rows[i], source=$('#library')
      const img=await call('picture',{report:library.id,ids:[i]})
      if (!source?.isConnected||!$('dialog').open) return
      URL.revokeObjectURL(imageUrl)
      imageUrl=URL.createObjectURL(new Blob([Uint8Array.from(atob(img.data),c=>c.charCodeAt(0))]))
      showDialog('版本预览',`<img class="version-image" src="${imageUrl}" alt="无法显示图片"><p class="path-pair">${esc(r.name)} · ${esc(date(r.date))}</p><div class="actions">${button('dialogUp','返回列表')}</div>`,'#library')
      break
    }
    case 'libDelete':
      showDialog('永久清理回收区',`<p>即将永久删除 ${selected.size} 个回收区文件，不经过 Windows 回收站。请先核对路径和版本。</p>
        <pre class="diff-paths">${[...selected].map(n=>esc(library.rows[n].tag+'/'+library.rows[n].name)).join('\n')}</pre>
        <div class="actions">${button('dialogUp','取消')}${button('confirmPurge','确认永久删除','danger')}</div>`,'#library')
      break
    case 'libRecover':
    case 'confirmPurge':
      close()
      return start(act==='libRecover'?'recoverVersions':'purge',{ids:[...selected],report:library.id,confirm:act==='confirmPurge'?library.id:null})
    case 'duplicates':
      close()
      return start('duplicates')
    case 'duplicateReport':
      return duplicatePanel()
    case 'automatic':
      if (state.automatic) return action('automatic',{enabled:false})
      return autoPanel(true)
    case 'autoSettings':
      return autoPanel(state.automatic)
    case 'enableAuto':
      await action('automatic',{enabled:$('#enableAuto').checked,interval:+$('#period').value,batteryMin:+$('#minimum').value,chargingOnly:$('#chargingOnly').checked,remind:+$('#reminder').value})
      close()
      return
    case 'statsRefresh':
      return start('stats')
    case 'spaceOptions':
      return spaceOptions()
    case 'spaceReport':
      return spacePanel()
    case 'singleCheck':
    case 'doubleCheck':
      spaceDays=+$('#spaceDays').value
      if (act==='doubleCheck') return openDestination('space')
      return reportFromDialog('space',spacePanel,{days:spaceDays})
    case 'largeFiles': {
      const rows=(dashboard[chartSource] || dashboard.local).largest
      showDialog('大文件排行 · 前 30 项',itemTable(rows.map(([name,n])=>['文件',name,n])))
      return displayItems()
    }
    case 'exportStats':
      reportData=dashboard
      return downloadReport()
    case 'health':
    case 'healthRefresh':
      return healthPanel(act==='healthRefresh')
    case 'auditPanel':
      return auditPanel()
    case 'quickAudit':
    case 'deepAudit':
      close()
      return start('audit',{quick:act==='quickAudit'})
    case 'repair':
      close()
      return start('repair',{report:reportData.id})
    case 'exportReport':
      return downloadReport()
    case 'omissions':
      close()
      return start('omissions')
    case 'omissionReport':
      return omissionsPanel()
    case 'includeMissed': {
      const selected=[...document.querySelectorAll('[data-missed]:checked')].map(e=>reportData.folders[+e.dataset.missed].path)
      if (!selected.length) return toast('请先勾选想要加入的目录。')
      return savePrefs({roots:[...state.roots,...selected]})
    }
    case 'details': {
      const preview=state.preview.id
      const diff=await call('details',{preview})
      if (preview!==state.preview?.id) return
      reportData={mode:state.preview.mode,destination:state.destination,items:diff.items}
      showDialog('逐项变更预览','<p>箭头从来源指向新路径。移动和本地复制均核对 SHA-256。其他新增、更新和补传从手机读取。</p>'+itemTable(diff.items)+'<div class="actions">'+button('exportReport','导出全部变更','secondary')+'</div>')
      return displayItems()
    }
    case 'detailPrev':
    case 'detailNext':
      reportOffset+=act==='detailNext'?60:-60
      return displayItems(false)
    case 'close':
      close()
      break
    case 'guide':
      guide()
      break
    case 'choose':
      openPicker()
      break
    case 'clear':
      chooser = []
      drawPicker()
      break
    case 'defaults':
      chooser = [...state.sources]
      drawPicker()
      break
    case 'remove':
      toggleRoot(chooser[i])
      break
    case 'up':
      return browse(parent.split('/').slice(0, -1).join('/'))
    case 'enter':
      return state.connection === 'online' ? browse(subfolders[i]) : toggleRoot(state.sources[i])
    case 'save':
      return savePrefs({ roots: chooser, allFiles })
    case 'setCheck':
      return savePrefs({ check: $('input[name=check]:checked').value })
    case 'checks':
      settings()
      break
    case 'append':
    case 'mirror': {
      if (state.mode === act) return
      const rescan = !!state.preview
      await savePrefs({ mode: act })
      if (rescan) return start('scan')
      break
    }
    case 'changes':
      return changeList(false)
    case 'refresh':
      return start('refresh')
    case 'install':
      if (!$('#license')?.checked) return
      close()
      go('phone')
      return start('install', { acceptTerms: true })
    case 'pause':
    case 'resume':
      return action(act)
    case 'detect':
      close()
      await action('resume')
      go('phone')
      break
    case 'stop':
      return action('stop')
    case 'freshScan':
      return start('scan', { fresh: true, ...(state.preview?.mobile?{mobile:state.preview.mobile}:{}) })
    case 'scan': {
      const strategy=$('#scanStrategy')?.value||'standard'
      go('home')
      return start('scan',{strategy})
    }
    case 'backup':
      if (state.preview.confirm) return changeList(true)
      results = null
      historyPage = 0
      return manualBackup(state.preview.id)
    case 'approvePower': {
      const {id,confirm}=$('dialog [data-act=approvePower]').dataset
      if (state.preview?.id!==id || state.busy) throw Error('备份预览已过期，请重新扫描。')
      close()
      return start('backup',{preview:id,ackRisk:$('#riskAck')?.checked?id:null,relay:fanRequest(id),safety:confirm,confirm:confirm || undefined,shutdown:true})
    }
    case 'confirmMirror': {
      if(state.preview?.danger&&!$('#mirrorSafety')?.checked) throw Error('请先确认大批量移除。')
      const preview = $('dialog [data-preview]').dataset.preview
      results = null
      historyPage = 0
      return manualBackup(preview,preview)
    }
    case 'test':
      return start('test')
    case 'verify':
    case 'one':
      return start('verify', { pack: act === 'one' ? i : null })
    case 'program':
    case 'open':
    case 'current':
    case 'exported':
    case 'openRestore':
      return call('open', { target: { open: 'backup', openRestore: 'restored' }[act] || act })
    case 'changeDrive':
    case 'destination':
      return openDestination()
    case 'driveRefresh':
      return refreshDrives()
    case 'pcDrive':
      return pcBrowse(pcDrives[i].path)
    case 'pcChild':
      return pcBrowse(pcJoin(pcFolder.path, pcFolder.children[i]))
    case 'pcUp':
      return pcBrowse(pcFolder.parent)
    case 'pcGo':
      return pcBrowse($('#pcPath').value.trim().replace(/^"(.+)"$/, '$1'))
    case 'pcNew':
      $('#pcNewRow').hidden = false
      $('[data-act=pcSave]').disabled = true
      $('#pcName').focus()
      break
    case 'pcCreate': {
      const name = $('#pcName').value.trim()
      if (!name || /[\\/]/.test(name)) return toast('请输入单个文件夹名。')
      return pcBrowse(pcJoin(pcFolder.path, name))
    }
    case 'pcSave':
      return saveDestination()
    case 'original':
      showDialog(
        '原图与拍摄信息',
        `<p>按手机可读文件的原始字节保存，不缩放、不重新编码。保留文件中已有的 EXIF、相机参数、GPS、色彩配置、嵌入的视频等数据。原路径、大小和修改时间记入清单。</p>
 <p class="space">独立的编辑文件或动态照片视频，需要一并选中所在目录。只存在云端、私密空间或应用数据库中的信息（例如收藏和人物分类）不在普通文件备份中。</p>
 <p class="space">可开启逐文件核对，用 SHA-256 检查备份与手机端可读文件是否一致。照片可能包含定位信息，当前备份和回收区均未加密，请妥善保管。</p>
 <div class="actions">${button('close', '关闭')}${button('checks', '设置校验方式', 'primary', 'shield', disabled())}</div>`,
      )
      break
    case 'prev':
    case 'next': {
      const step = act === 'prev' ? -1 : 1
      if (view === 'history') {
        historyPage += step * 15
        paint()
        window.scrollTo(0, 0)
      } else return find(offset + step * 25)
      break
    }
    case 'restore': {
      const h = results.hits[i]
      showDialog(
        '恢复这个版本',
        `<p><b>${esc(h.name)}</b></p><p>${esc(date(h.date))} · ${size(h.size)}</p><p class="space">将校验并另存到「已恢复文件」独立子目录。手机和旧文件保持不变。</p>
 <div class="actions">${button('close', '取消')}${button('confirmRestore', '恢复文件', 'primary', 'down', `data-i="${i}"`)}</div>`,
      )
      break
    }
    case 'confirmRestore': {
      const { pack, file, hash } = results.hits[i]
      close()
      return start('restore', { pack, file, hash })
    }
  }
}
document.addEventListener('input', (e) => {
  if (e.target.id==='toolQuery') filterTools()
  if (e.target.id==='batchTerm'||e.target.id==='batchKind') drawBatches()
  if (e.target.id==='libQuery') filterLibrary()
  if (e.target.id==='detailQuery' || e.target.id==='detailType') displayItems()
  if (e.target.id === 'pcPath') {
    pcRequest++
    pcFolder = null
    $('[data-act=pcSave]').disabled = $('[data-act=pcUp]').disabled = true
    $('#pcContents').innerHTML = '<p class="sub space">按回车或点「查看」检查位置和已有备份。</p>'
  }
})
document.addEventListener('keydown', (e) => {
  if (e.key==='Enter'&&!e.isComposing&&e.target.id==='collectionName'){
    e.preventDefault()
    saveCollection().catch(err=>toast(err.message))
    return
  }
  if (e.key === 'Enter' && !e.isComposing && ['pcPath', 'pcName'].includes(e.target.id)) {
    e.preventDefault()
    handle(e.target.id === 'pcPath' ? 'pcGo' : 'pcCreate').catch((err) => toast(err.message))
  }
})
document.addEventListener('submit', (e) => {
  e.preventDefault()
  query = $('#query').value.trim()
  if (query) find(0).catch((e) => toast(e.message))
})
document.addEventListener('click', (e) => {
  const el = e.target.closest('button')
  if (!el || el.disabled || !state) return
  if (el.dataset.nav) {
    const compact=$('aside').classList.contains('expanded')
    go(el.dataset.nav,true)
    if (compact) $('#page').focus({preventScroll:true})
  }
  if(el.dataset.act==='close'&&dialogTrail.length&&!el.classList.contains('circle'))return backDialog()
  if (el.dataset.act) handle(el.dataset.act, Number(el.dataset.i)).catch((e) => toast(e.message))
})
document.addEventListener('change', (e) => {
  if(e.target.id==='showPlaceholders'){
    showPlaceholders=e.target.checked
    photoStart=0
    revision=''
    return paint()
  }
  if(e.target.id==='scanStrategy'){scanStrategy=e.target.value;return}
  if(e.target.dataset.pick!==undefined){
    pickRange(e.target)
    return selectionBar()
  }
  if (['photoMonth','photoOrder','photoFilter'].includes(e.target.id)) {
    photoFilter=$('#photoFilter').value
    photoMonth=$('#photoMonth').value
    photoOrder=$('#photoOrder').value
    highlightMonth()
    photoStart=0
    drawPhotos()
  }
  if (['chartKey','chartSource'].includes(e.target.id)) {
    if (e.target.id==='chartKey') chartKey=e.target.value
    else chartSource=e.target.value
    revision=''
    paint()
  }
  if (e.target.dataset.version!==undefined) {
    const n=Number(e.target.dataset.version)
    if (e.target.checked && selected.size>=500) { e.target.checked=false; return toast('每批最多 500 项。') }
    if (e.target.checked) selected.add(n)
    else selected.delete(n)
    updateSelection()
  }
  if (e.target.id === 'license') $('[data-act=install]').disabled = !e.target.checked || state.busy
  if (e.target.dataset.root !== undefined)
    toggleRoot((state.connection === 'online' ? subfolders : state.sources)[+e.target.dataset.root])
  if (e.target.id === 'looseFiles') return toggleRoot('.')
  if (e.target.id === 'allFiles') allFiles = e.target.checked
})
$('dialog').addEventListener('close', () => {
  if ($('dialog').open) return // a queued close must not clear a newly opened picker
  dialogTrail=[]
  manualPlan=exportPreview=null
  rtRelease()
  previewRows=[]
  filmCache.clear()
  if (imageUrl) URL.revokeObjectURL(imageUrl)
  pcRequest++
  browsing++
  loading = false
  $('#dialogBody').replaceChildren()
})
setupWorkspace()
observeWindow()
poll()
