'use strict'
let virtualMode=null,virtualCount=0
function mountGrid(tile,anchor=0){
  const grid=$('.photo-grid')
  const pane=document.createElement('div')
  pane.id='virtualPane'
  grid.replaceWith(pane)
  pane.append(grid)
  let rowHeight,columns,frame,prev=-1
  const redraw=()=>{
    if(!pane.isConnected)return
    const first=Math.max(0,Math.floor(pane.scrollTop/rowHeight)-1)
    if(first===prev)return
    prev=first
    photoStart=first*columns
    virtualCount=(Math.ceil(pane.clientHeight/rowHeight)+3)*columns
    grid.style.paddingTop=(first*rowHeight)+'px'
    grid.style.height=(Math.ceil(photoRows.length/columns)*rowHeight)+'px'
    // Keep overlapping nodes, decoded images, video canvases and focus in place.
    const end=Math.min(photoRows.length,photoStart+virtualCount)
    for(const child of [...grid.children]){
      const index=+child.querySelector('[data-act=photo]').dataset.i
      if(index<photoStart||index>=end)child.remove()
    }
    let current=grid.firstElementChild
    for(let pos=photoStart;pos<end;pos++){
      if(current&&+current.querySelector('[data-act=photo]').dataset.i===pos){
        current=current.nextElementSibling
        continue
      }
      const html=tile(photoRows[pos],pos-photoStart)
      if(current)current.insertAdjacentHTML('beforebegin',html)
      else grid.insertAdjacentHTML('beforeend',html)
    }
    selectionBar()
    loadTiles()
  }
  pane.topTile=()=>Math.floor(pane.scrollTop/rowHeight)*columns||0
  const resize=pane.resizeTiles=()=>{
    const start=columns?pane.topTile():anchor
    const gap=14
    columns=Math.max(1,Math.floor((pane.clientWidth+gap)/(gridSizes[gridSize]+gap)))
    rowHeight=Math.ceil((pane.clientWidth-gap*(columns-1))/columns)+74
    grid.style.gridTemplateColumns=`repeat(${columns},minmax(0,1fr))`
    grid.style.gridAutoRows=rowHeight+'px'
    grid.style.height=(Math.ceil(photoRows.length/columns)*rowHeight)+'px'
    pane.scrollTop=Math.floor(start/columns)*rowHeight
    prev=-1
    redraw()
  }
  pane.onscroll=()=>{
    tilesAfter=performance.now()+85
    clearTimeout(scrollIdle)
    scrollIdle=setTimeout(flushTiles,110)
    cancelAnimationFrame(frame);frame=requestAnimationFrame(redraw)
  }
  const observer=new ResizeObserver(()=>pane.isConnected?resize():observer.disconnect())
  observer.observe(pane)
  resize()
}
const nearby=new Map()
// Session-only JPEG thumbnails. Keep a bounded working set, separate from the
// optional persistent cache. Full-resolution reads always go through the server.
const thumbMemory=new Map()
let thumbBytes=0
function clearThumbnailMemory(){
  thumbMemory.clear()
  thumbBytes=0
}
function thumbnail(id,index,small){
  const key=id+'-'+index+'-'+Number(!!small)
  let item=thumbMemory.get(key)
  if(item){
    thumbMemory.delete(key)
    thumbMemory.set(key,item)
    return item.request
  }
  item={bytes:0,request:call('photo',{id,index,large:false,small})}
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
    item.bytes=(r.data?.length||0)*2
    thumbBytes+=item.bytes
    trim()
  },()=>{if(thumbMemory.get(key)===item)thumbMemory.delete(key)})
  return item.request
}
function previewData(index,large,small){
  const id=album.id,key=id+'-'+index
  if(!large)return thumbnail(id,index,small)
  if(!nearby.has(key)){
    const request=call('photo',{id,index,large})
    nearby.set(key,request)
    request.catch(()=>nearby.delete(key))
    if(nearby.size>3)nearby.delete(nearby.keys().next().value)
  }
  return nearby.get(key)
}
function preloadNearby(i){
  if(previewRows[photoIndex]!==i)return
  for(const next of [previewRows[photoIndex+1],previewRows[photoIndex-1]]){
    if(album.kinds[next]==='照片')previewData(next,true).catch(()=>{})
  }
}
function jpeg(data){
  const img=new Image()
  img.src=URL.createObjectURL(new Blob([Uint8Array.from(atob(data),v=>v.charCodeAt(0))],{type:'image/jpeg'}))
  img.onload=img.onerror=()=>URL.revokeObjectURL(img.src)
  return img
}
function frameAt(url,t,edge){
  return new Promise((resolve,reject)=>{
    const v=document.createElement('video')
    v.muted=true
    const finish=canvas=>{
      clearTimeout(timer)
      v.onerror=v.onseeked=v.onloadedmetadata=null
      v.removeAttribute('src')
      v.load()
      if(canvas)resolve(canvas)
      else reject(Error('无法提取视频画面'))
    }
    const timer=setTimeout(()=>finish(),7000)
    v.onerror=()=>finish()
    v.onloadedmetadata=()=>{
      if(!Number.isFinite(v.duration))return finish()
      v.currentTime=Math.max(.001,Math.min(t*v.duration,v.duration-.01))
    }
    v.onseeked=()=>{
      const c=document.createElement('canvas')
      const ratio=edge/Math.max(v.videoWidth,v.videoHeight)
      c.width=Math.max(1,Math.floor(v.videoWidth*ratio))
      c.height=Math.max(1,Math.floor(v.videoHeight*ratio))
      c.getContext('2d').drawImage(v,0,0,c.width,c.height)
      finish(c)
    }
    v.src=url
  })
}
async function videoCover(box,index){
  box.textContent='▶ 视频'
  const id=album.id
  try{
    const cached=await collectionRequest('cover',{index})
    if(!box.isConnected)return
    if(cached.data)box.replaceChildren(jpeg(cached.data))
    else{
      const r=await call('video',{id,index})
      const c=await frameAt(r.url,.12,360)
      if(!box.isConnected)return
      box.replaceChildren(c)
      if(cached.enabled)await call('collection',{id,action:'saveCover',index,image:c.toDataURL('image/jpeg',.75).split(',')[1]})
    }
    box.classList.add('has-video')
  }catch{box.textContent='▶ 视频'}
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
  let timer,seq=0
  slider.onpointermove=e=>{
    const t=e.offsetX/slider.clientWidth,cur=++seq
    clearTimeout(timer)
    timer=setTimeout(async()=>{
      try{
        const c=await frameAt(url,t,240)
        if(cur!==seq||!frame.isConnected)return
        frame.style.left=Math.max(15,Math.min(85,t*100))+'%'
        frame.replaceChildren(c,document.createTextNode(Math.floor(t*video.duration)+' 秒'))
      }catch{}
    },140)
  }
  slider.onpointerleave=()=>{clearTimeout(timer);seq++;frame.replaceChildren()}
}
async function previewHandle(act,i){
  const cache=(action,extra)=>call('cache',{action,...extra})
  if(act==='cacheWarm'){
    const edge=+$('#cacheEdge').value
    close()
    return start('warm',{edge})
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
  if(act==='doClear'){clearThumbnailMemory();filmCache.clear();nearby.clear();await cache('clear');dialogTrail=[]}
  if(act==='cacheSave'){
    await cache('save',{autoWarm:$('#autoWarm').checked,folder:$('#cachePath').value.trim(),enabled:$('#cacheOn').checked,encrypted:$('#cachePrivate').checked,limit:+$('#cacheLimit').value})
    clearThumbnailMemory()
    filmCache.clear()
    nearby.clear()
    close()
    return toast('预览设置已保存')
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
      ${button('cacheWarm','生成缺失预览')}${button('cacheCoverage','查看覆盖率')}${button('cacheOptimize','清理损坏缓存并压缩')}</div><p id="coverageReadout" class="sub"></p>`:''}

    <div class="actions">${button('cachedPage','离线浏览','secondary','',r.enabled?'data-i="0"':'disabled')}
      ${button('cacheClear','清空缓存','link') }${button('cacheSave','保存','primary')}</div>`)
}

let tilesAfter=0,scrollIdle,sliceObserver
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
      fillPhoto(el,+el.dataset.index,false).finally(()=>{active--;if(grid.isConnected)flush()})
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
    const [name,bytes]=album.items[i]
    showDialog('原件预览',`<div id="sliceImage" class="slice-image"></div><p class="photo-path">${esc(name)} · ${size(bytes)}</p>
      <div class="actions">${button('close','返回快览')}${button('guardPhoto','副本与保护目标','link','shield','data-i="'+i+'"')}${i?button('pageOpen','上一项','secondary','','data-i="'+(i-1)+'"'):''}
      ${i+1<album.items.length?button('pageOpen','下一项','secondary','','data-i="'+(i+1)+'"'):''}</div>`)
    const box=$('#sliceImage')
    if(album.kinds[i]==='视频')return fillPhoto(box,i,true)
    const r=await previewData(i,true,false)
    if(box.isConnected)box.replaceChildren(jpeg(r.data))
    return
  }
  mobileScope=''
  if(act==='pageFull')return start('album',{videos:true})
  if(act==='pageStart')return start('album',{paged:true})
  const p=album.page
  const offset=act==='pageNext'?p.offset+p.limit:act==='pagePrev'?p.offset-p.limit:
    act==='pageJump'?(Math.trunc(+$('#slicePage').value)-1)*p.limit:0
  const params=act==='pageApply'?{term:$('#sliceTerm').value,filter:$('#sliceKind').value,order:$('#sliceOrder').value,placeholders:!!$('#slicePlaceholders')?.checked}:p
  await start('album',{...params,offset:Math.max(0,offset),paged:true})
}
