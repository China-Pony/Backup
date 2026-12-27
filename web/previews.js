'use strict'
let virtualMode=null,virtualCount=0
const nearby=new Map()
// Session-only JPEG thumbnails. Keep a bounded working set, separate from the
// optional persistent cache. Full-resolution reads always go through the server.
const thumbMemory=new Map(),videoPosters=new Map()
let thumbBytes=0
function clearThumbnailMemory(){
  thumbMemory.clear()
  videoPosters.clear()
  thumbBytes=0
}
function rememberPoster(key,data){
  videoPosters.delete(key)
  videoPosters.set(key,data)
  if(videoPosters.size>96)videoPosters.delete(videoPosters.keys().next().value)
}
function thumbnail(id,index,small,signal,seed){
  const key=id+'-'+index+'-'+Number(!!small)
  let item=thumbMemory.get(key)
  if(item){
    thumbMemory.delete(key)
    thumbMemory.set(key,item)
    return item.request
  }
  item={bytes:0,request:seed?Promise.resolve(seed):call('photoBlob',{id,index,large:false,small},signal)}
  thumbMemory.set(key,item)
  const trim=()=>{
    while(thumbBytes>16*1024*1024||thumbMemory.size>160){
      const oldest=thumbMemory.keys().next().value
      thumbBytes-=thumbMemory.get(oldest).bytes
      thumbMemory.delete(oldest)
    }
  }
  trim()
  item.request.then(r=>{
    if(thumbMemory.get(key)!==item)return
    item.bytes=r.size
    thumbBytes+=item.bytes
    trim()
  },()=>{if(thumbMemory.get(key)===item)thumbMemory.delete(key)})
  return item.request
}
function jpegURL(data){
  return URL.createObjectURL(data instanceof Blob?data:new Blob([Uint8Array.fromBase64?Uint8Array.fromBase64(data):Uint8Array.from(atob(data),v=>v.charCodeAt(0))],{type:'image/jpeg'}))
}

function jpeg(data){
  const img=new Image()
  img.src=jpegURL(data)
  img.onload=img.onerror=()=>URL.revokeObjectURL(img.src)
  return img
}
function frameAt(url,t,edge,signal){
  return new Promise((resolve,reject)=>{
    const v=document.createElement('video')
    v.muted=true
    let finished=false
    const cancel=()=>finish()
    const finish=canvas=>{
      if(finished)return
      finished=true
      signal?.removeEventListener('abort',cancel)
      clearTimeout(timer)
      v.onerror=v.onseeked=v.onloadeddata=v.onloadedmetadata=null
      v.removeAttribute('src')
      v.load()
      if(canvas)resolve(canvas)
      else reject(Error('无法提取视频画面'))
    }
    const timer=setTimeout(()=>finish(),7000)
    signal?.addEventListener('abort',cancel,{once:true})
    if(signal?.aborted)return finish()
    v.onerror=()=>finish()
    v.onloadedmetadata=()=>{
      if(t===0)return
      if(!Number.isFinite(v.duration))return finish()
      v.currentTime=Math.max(.001,Math.min(t*v.duration,v.duration-.01))
    }
    const capture=()=>{
      if(!v.videoWidth||!v.videoHeight)return finish()
      const c=document.createElement('canvas')
      const ratio=edge/Math.max(v.videoWidth,v.videoHeight)
      c.width=Math.max(1,Math.floor(v.videoWidth*ratio))
      c.height=Math.max(1,Math.floor(v.videoHeight*ratio))
      c.getContext('2d').drawImage(v,0,0,c.width,c.height)
      if(t===0&&v.duration>1){
        // Don't seek a big video for a cover unless the leading frame is black.
        const ctx=c.getContext('2d')
        const pixels=ctx.getImageData(0,0,c.width,c.height).data
        let black=true
        for(let n=0;n<pixels.length;n+=256)if(pixels[n]+pixels[n+1]+pixels[n+2]>50){black=false;break}
        if(black){v.onloadeddata=null;v.onseeked=capture;t=.12;v.currentTime=v.duration*t;return}
      }
      finish(c)
    }
    if(t===0)v.onloadeddata=capture
    else v.onseeked=capture
    v.src=url
  })
}
async function videoCover(box,index,signal){
  box.textContent='▶ 视频'
  const id=album.id
  try{
    const key=id+'/'+index
    const poster=videoPosters.get(key)
    const cached=poster?{data:poster}:await call('videoPoster',{id,index},signal)
    cached.enabled=state.previewCache
    if(!box.isConnected||signal?.aborted||id!==album?.id)return
    if(cached.data)box.replaceChildren(jpeg(cached.data))
    else{
      const r=await call('video',{id,index},signal)
      if(!box.isConnected||signal?.aborted)return
      const c=await frameAt(r.url,0,360,signal)
      if(!box.isConnected||signal?.aborted||id!==album?.id)return
      box.replaceChildren(c)
      cached.data=c.toDataURL('image/jpeg',.75).split(',')[1]
      if(cached.enabled)call('collection',{id,action:'saveCover',index,image:cached.data}).catch(()=>{})
    }
    rememberPoster(key,cached.data)
    box.classList.add('has-video')
  }catch{if(box.isConnected&&!signal?.aborted)box.textContent='▶ 视频'}
}
function videoScrub(box,video,url){
  const slider=document.createElement('input')
  slider.type='range';slider.min=0;slider.max=1000;slider.value=0
  slider.setAttribute('aria-label','悬停预览视频画面，点击跳转')
  const frame=document.createElement('div')
  frame.className='seek-frame'
  const line=document.createElement('div')
  line.className='seek-line'
  line.append(slider,frame)
  box.after(line)
  video.ontimeupdate=()=>{if(video.duration)slider.value=video.currentTime/video.duration*1000}
  slider.oninput=()=>{if(video.duration)video.currentTime=slider.value*video.duration/1000}
  let timer,seq=0,pending
  box.cancelScrub=()=>{clearTimeout(timer);seq++;pending?.abort();frame.replaceChildren()}
  slider.onpointermove=e=>{
    const t=e.offsetX/slider.clientWidth,cur=++seq
    clearTimeout(timer)
    timer=setTimeout(async()=>{
      try{
        pending?.abort()
        pending=new AbortController()
        const c=await frameAt(url,t,240,pending.signal)
        if(cur!==seq||!frame.isConnected)return
        frame.style.left=Math.max(15,Math.min(85,t*100))+'%'
        frame.replaceChildren(c,document.createTextNode(Math.floor(t*video.duration)+' 秒'))
      }catch{}
    },140)
  }
  slider.onpointerleave=box.cancelScrub
}
async function previewHandle(act,i){
  const cache=(action,extra)=>call('cache',{action,...extra})
  if(act==='cacheWarm'||act==='cacheVideos'){
    const edge=act==='cacheVideos'?360:+$('#cacheEdge').value
    return mediaJobOpen({action:'begin',mode:'warm',edge,videos:act==='cacheVideos'})
  }
  if(act==='cacheOptimize'){
    clearThumbnailMemory()
    await cache('optimize')
    toast('已核对缓存并压缩数据库')
  }
  if(act==='cacheCoverage'){
    const r=await cache('coverage')
    const box=$('#coverageReadout')
    if(box)box.textContent='当前库共 '+num(r.photos)+' 张照片 · 小图 '+num(r[180])+' · 标准 '+num(r[360])+' · 高清 '+num(r[1920])+' · 视频封面 '+num(r.video)+' / '+num(r.videos)
    return
  }
  if(act==='cachedPage'){
    const source=$('#dialog-title')
    const r=await cache('browse',{page:i})
    if(!source?.isConnected||!$('dialog').open)return
    showDialog('离线缩略图',`<p>显示所有备份库中缓存的画面，同一内容可能有多个尺寸。离线预览不能用于恢复原件。</p>
      <div class="photo-grid" id="offline"></div><div class="actions">
      ${button('cachedPage','上一页','secondary','',i?'data-i="'+(i-1)+'"':'disabled')}
      ${button('cachedPage','下一页','secondary','',r.more?'data-i="'+(i+1)+'"':'disabled')}
      ${button('dialogUp','返回设置')}</div>`,'#cachePath')
    for(const data of r.items)$('#offline').append(jpeg(data))
    if(!r.items.length)$('#offline').textContent='暂无缓存'
    return
  }
  if(act==='cacheClear')return showDialog('清空预览缓存',`<p>清除所有已缓存的照片预览和视频封面，离线浏览将暂不可用。原件及标记保留。</p>${button('doClear','清空缓存','danger')}`,'#cachePath')
  if(act==='doClear'){clearThumbnailMemory();nearby.clear();await cache('clear');dialogTrail=[]}
  if(act==='cacheSave'){
    const saved=await cache('save',{autoWarm:$('#autoWarm').checked,folder:$('#cachePath').value.trim(),enabled:$('#cacheOn').checked,encrypted:$('#cachePrivate').checked,limit:+$('#cacheLimit').value})
    state.previewCache=saved.enabled
    clearThumbnailMemory()
    nearby.clear()
    close()
    return toast(saved.warning||'预览设置已保存')
  }
  const r=await cache('info')
  showDialog('预览与缓存',`<p>本地已存 ${num(r.count)} 项 · ${size(r.used)}。按最近使用时间淘汰旧画面。停用后保留已有缓存。</p>
    <label class="label"><input type="checkbox" id="cacheOn" ${r.enabled?'checked':''}>在本机保存浏览过的画面</label>
    <label class="label"><input type="checkbox" id="autoWarm" ${r.autoWarm?'checked':''}>备份后空闲时生成本次新增和更新的预览</label>
    <label class="label"><input type="checkbox" id="cachePrivate" ${r.encrypted?'checked':''}>使用当前 Windows 账户加密</label>
    <div class="studio-form"><label>缓存目录（建议使用 SSD）<input id="cachePath" value="${esc(r.folder)}"></label>
    <label>画面容量上限 MiB<input type="number" min="16" max="32768" id="cacheLimit" value="${r.limit}"></label></div>
    <small>更换目录会保留旧目录缓存。切换加密方式前请先清空。数据库结构另占少量空间。</small>
    <p class="photo-path">${esc(r.warning)}</p>
    ${r.enabled?`<div class="actions"><select id="cacheEdge" aria-label="预生成尺寸"><option value="180">小图 180</option><option selected value="360">标准 360</option><option value="1920">高清 1920</option></select>
      ${button('cacheWarm','继续补齐预览')}${button('cacheVideos','只补视频封面')}${button('cacheCoverage','查看覆盖率')}${button('cacheOptimize','清理损坏缓存并压缩')}</div><p id="coverageReadout" class="sub"></p>`:''}

    ${r.enabled?'<p class="sub">任务在后台分批处理，浏览时自动让出磁盘。中断后重新选择相同尺寸继续补齐，已保存的画面会直接跳过。</p>'+button('mediaJobOpen','查看后台任务','link'):''}
    <div class="actions">${button('cachedPage','离线浏览','secondary','',r.enabled?'data-i="0"':'disabled')}
      ${button('cacheClear','清空缓存','link') }${button('cacheSave','保存','primary')}</div>`)
}


// The task outlives its dialog. Status polling stops on navigation or close.
const mediaIssueLabels={
  zeros:'内容全零',changed:'缺失或已变化',decode:'预览解码失败',format:'格式待核对',
  limit:'超出安全范围',metadata:'元数据警告',empty:'空文件',large:'可分块查看'
}
let mediaJobPage=0,mediaJobGroup='',mediaJobResult=null,mediaJobSequence=0
async function mediaJobOpen(options={action:'status'}){
  const parent=$('#cachePath')?'#cachePath':''
  const request=++mediaJobSequence,location=state.locationId
  const result=await call('mediaTask',options)
  if(request!==mediaJobSequence||location!==state.locationId||view!=='gallery')return
  mediaJobGroup=''
  mediaJobPage=0
  showDialog('媒体健康与后台任务','<section id="mediaTasks"></section>',parent)
  renderMediaJob(result)
}
async function mediaJobRefresh(action='status'){
  const body=$('#mediaTasks'),request=++mediaJobSequence,location=state.locationId
  if(!body?.isConnected||!$('dialog').open)return
  const r=await call('mediaTask',{action,token:mediaJobResult?.token,filter:mediaJobGroup,page:mediaJobPage})
  if(request===mediaJobSequence&&body.isConnected&&location===state.locationId&&$('dialog').open)renderMediaJob(r)
}
function renderMediaJob(r){
  const body=$('#mediaTasks')
  if(!body)return
  mediaJobResult=r
  const active=['running','paused','stopping'].includes(r.status),warm=r.mode==='warm'
  const status=({paused:'已暂停',running:r.background?'等待前台操作结束':'进行中',complete:'已完成',full:'容量不足',error:'已中断',stopped:'已停止',stopping:'正在停止'})[r.status]
  const title=warm?(r.videos?'视频封面':'预览缓存 · '+r.edge+' px'):(r.deep?'深度检查':'快速检查')
  const progress=r.total?Math.floor(r.done*100/r.total):0
  const controls=active&&r.status!=='stopping'?
    (r.status==='paused'?button('mediaJobResume','继续','primary'):button('mediaJobPause','暂停'))+button('mediaJobStop','停止','link'):''
  const intro='<div class="job-intro"><h3>检查备份中的照片与视频</h3><p>快速检查会读取文件头，识别空文件、内容全零、格式与尺寸问题。深度检查还会生成照片预览并尝试读取视频画面，耗时较长。</p><p class="sub">仅检查本机备份，不改动原件或相册。不能代替完整校验。开始新任务会替换上一次结果。</p></div>'
  const buttons='<div class="actions">'+button('mediaJobQuick','快速检查','primary','shield')+button('mediaJobDeep','深度检查')+button('previewOptions','预览与缓存','link')+'</div>'
  const previous=body.querySelector('.job-list')?.scrollTop||0
  const focus=document.activeElement?.closest('#mediaTasks button')
  if(!r.mode){body.innerHTML=intro+buttons;return}
  const filters=['',...Object.keys(mediaIssueLabels).filter(k=>r.counts[k])].map(k=>
    button('mediaJobFilter', (mediaIssueLabels[k]||'全部')+' '+num(k?r.counts[k]:r.totalIssues),
      'secondary','', 'data-i="'+Object.keys(mediaIssueLabels).indexOf(k)+'" aria-pressed="'+(k===mediaJobGroup)+'"')).join('')
  const pages=Math.max(1,Math.ceil(r.matches/40))
  const items=r.rows.map(([reason,name,bytes],n)=>
    '<div class="job-item"><div><strong>'+esc(mediaIssueLabels[reason])+'</strong> · '+size(bytes)+'<p class="photo-path">'+esc(name)+'</p></div>'+
    (['zeros','empty','changed'].includes(reason)?'':button('mediaJobView','查看','link','','data-i="'+n+'"'))+'</div>').join('')
  const detail=r.totalIssues?'<h3>检查结果 · '+num(r.totalIssues)+' 项</h3><div class="job-filters">'+filters+'</div>'+
    (r.counts.zeros?'<p class="job-warning">全零文件没有可解码的图片或视频内容。请核对手机、云相册和其他副本。</p>':'')+
    '<p class="sub">空文件和无法识别的格式可能是应用占位文件。超大图可按需分块查看。这里不会删除或覆盖文件。</p>'+
    '<div class="job-list">'+items+'</div>'+
    (pages>1?'<div class="actions">'+button('mediaJobPrev','上一页','link','',mediaJobPage?'':'disabled')+(mediaJobPage+1)+' / '+pages+
     button('mediaJobNext','下一页','link','',mediaJobPage+1<pages?'':'disabled')+'</div>':''):''
  body.innerHTML='<div class="job-overview"><div class="between"><strong>'+title+'</strong><span>'+status+'</span></div>'+
    '<progress aria-label="任务完成比例" value="'+r.done+'" max="'+(r.total||1)+'"></progress>'+
    '<div class="between"><span>'+num(r.done)+' / '+num(r.total)+'</span><strong>'+progress+'%</strong></div>'+
    (warm?'<p>本次写入 '+num(r.created)+' 项 · 已有 '+num(r.skipped)+' 项 · 未生成 '+num(r.failed)+' 项</p>':'')+
    '<p class="sub">'+(active?'关闭面板后仍在后台运行。切换备份库后停止。':esc(r.notice))+'</p>'+
    (controls?'<div class="actions">'+controls+'</div>':'')+'</div>'+detail+
    (!active?intro+buttons:'')
  if(body.querySelector('.job-list'))body.querySelector('.job-list').scrollTop=previous
  if(focus)body.querySelector('[data-act="'+focus.dataset.act+'"]'+(focus.dataset.i?'[data-i="'+focus.dataset.i+'"]':''))?.focus({preventScroll:true})
  if(active){
    const current=mediaJobSequence
    setTimeout(()=>{
      if(current===mediaJobSequence&&body.isConnected&&$('dialog').open)
        mediaJobRefresh().catch(e=>toast(e.message))
    },850)
  }
}
async function mediaJobAction(act,i){
  if(act==='mediaJobOpen')return mediaJobOpen()
  if(act==='mediaJobQuick'||act==='mediaJobDeep')
    return mediaJobOpen({action:'begin',mode:'health',deep:act==='mediaJobDeep'})
  if(act==='mediaJobFilter'){mediaJobGroup=Object.keys(mediaIssueLabels)[i]||'';mediaJobPage=0}
  if(act==='mediaJobPrev')mediaJobPage=Math.max(0,mediaJobPage-1)
  if(act==='mediaJobNext')mediaJobPage++
  if(act==='mediaJobView'){
    const row=mediaJobResult.rows[i]
    const id=album?.items.findIndex(item=>item[0]===row[1]&&item[1]===row[2])
    if(id==null||id<0||album.id!==state.album)return toast('请先刷新完整图库。')
    dialogTrail.push(captureDialog())
    previewRows=[id]
    return lightbox(0)
  }
  return mediaJobRefresh(({mediaJobPause:'pause',mediaJobResume:'resume',mediaJobStop:'stop'})[act])
}

let sliceObserver
function placeholderOption(id,count,checked){
  return count?`<label class="pick" title="空文件或隐藏路径下不足 32 字节的媒体文件。原件和相册记录均保留。"><input type="checkbox" id="${id}" ${checked?'checked':''}>显示疑似占位文件（${num(count)}）</label>`:''
}
function pageGrid(){
  const p=album.page
  const pages=Math.max(1,Math.ceil(p.total/p.limit))
  const current=Math.floor(p.offset/p.limit)+1
  return `<section class="panel library"><div class="headline"><h2>分页快览</h2><div class="actions">
    ${button('previewOptions','预览与缓存')}${button('pageFull','完整图库与整理','primary','layers')}</div></div>
    <p class="sub">按文件修改时间浏览。每页最多 ${p.limit} 项。选片、标签、拍摄时间和智能检索请进入完整图库。</p>
    ${placeholderOption('slicePlaceholders',p.placeholderCount,p.placeholders)}
    <form class="actions" id="sliceForm"><input aria-label="搜索备份路径" placeholder="搜索文件名或目录" maxlength="256" id="sliceTerm" value="${esc(p.term)}">
    ${selectList('sliceKind','类型',[['','全部'],['照片','照片'],['视频','视频']],p.filter)}
    ${selectList('sliceOrder','排序',[['new','最新'],['old','最早'],['big','最大']],p.order)}
    ${button('pageApply','筛选','secondary','search','type="button"')}</form>
    <div class="actions space"><small>共 ${num(p.total)} 项</small>
    ${button('pagePrev','上一页','secondary','',current<=1?'disabled':'')}
    <input aria-label="前往页码" type="number" id="slicePage" min="1" max="${pages}" value="${current}"><small>/ ${pages}</small>
    ${button('pageJump','前往','link')}${button('pageNext','下一页','secondary','',current>=pages?'disabled':'')}</div>
    <div id="pageSlice" class="photo-grid space">${album.items.map(([name,bytes,date],i)=>`<div class="photo-tile"><button data-act="pageOpen" data-i="${i}" title="${esc(name)}"><span class="photo-box" data-index="${i}">加载中</span><b>${esc(name.split('/').pop())}</b><small>${esc(date.slice(0,10))} · ${size(bytes)}</small></button></div>`).join('')||'无匹配文件'}</div></section>`
}
function drawSlice(){
  if($('#slicePlaceholders'))$('#slicePlaceholders').onchange=()=>$('[data-act=pageApply]').click()
  $('#sliceForm').onsubmit=e=>{e.preventDefault();sliceAction('pageApply').catch(e=>toast(e.message))}
  sliceObserver?.disconnect()
  const grid=$('#pageSlice'),queue=new Set()
  let active=0,timer
  function flush(){
    if(!grid.isConnected)return
    const mid=innerHeight/2
    const near=el=>Math.abs(el.getBoundingClientRect().top-mid)
    for(const el of [...queue].sort((a,b)=>near(a)-near(b))){
      if(active>=2)break
      queue.delete(el)
      sliceObserver.unobserve(el)
      active++
      fillPhoto(el,+el.dataset.index).finally(()=>{active--;if(grid.isConnected)flush()})
    }
  }
  sliceObserver=new IntersectionObserver(events=>{
    if(!grid.isConnected)return
    for(const e of events)e.isIntersecting?queue.add(e.target):queue.delete(e.target)
    clearTimeout(timer)
    timer=setTimeout(flush,85)
  },{rootMargin:'140px'})
  grid.querySelectorAll('.photo-box').forEach(el=>sliceObserver.observe(el))
}
async function sliceAction(act,i){
  if(act==='pageOpen'){
    previewRows=album.items.map((_,n)=>n)
    return lightbox(i)
  }
  mobileScope=''
  if(act==='pageFull'||act==='pageStart')uiPreference('libraryMode','full',act==='pageStart'?'pages':'full')
  if(act==='pageFull')return start('album',{videos:true})
  if(act==='pageStart')return start('album',{paged:true})
  const p=album.page
  const offset=act==='pageNext'?p.offset+p.limit:act==='pagePrev'?p.offset-p.limit:
    act==='pageJump'?(Math.trunc(+$('#slicePage').value)-1)*p.limit:0
  const params=act==='pageApply'?{term:$('#sliceTerm').value,filter:$('#sliceKind').value,order:$('#sliceOrder').value,placeholders:!!$('#slicePlaceholders')?.checked}:p
  await start('album',{...params,offset:Math.max(0,offset),paged:true})
}
