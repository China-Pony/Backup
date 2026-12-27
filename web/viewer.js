'use strict'
// The dialog stays mounted. A slide owns its own stage and all async updates
// must still refer to that stage, even when we revisit the same file.
let slide=null,showDetails=false,showTimer,autoPlay=false,autoDelay=4,filmDelay,advanceDelay
let starSaving=false,starChanged=false,viewerRoot=null
const viewerButton=(act,label,symbol,extra='')=>
  button(act,'','lens-icon',symbol,`aria-label="${label}" title="${label}" ${extra}`)

function startViewer(){
  showDetails=false
  // Free off-screen video decoders before opening a full-size player.
  for(const [box,flight] of tileFlights){
    if(album.kinds[+box.dataset.index]==='视频'){
      flight.abort()
      delete box.dataset.loading
    }
  }
  showDialog('媒体预览',`<div class="viewer lightroom">
    <div class="viewer-main">
      <div class="lens-canvas">
        <div id="largePhoto"></div>
        ${viewerButton('backPhoto','上一张 (←)','back')}
        ${viewerButton('forwardPhoto','下一张 (→)','more')}
      </div>
      <div class="lens-bottom">
        <div class="lens-file"><b class="photo-path"></b><small></small></div>
        <div id="film" aria-label="胶片栏"></div>
        <div class="lens-adjust"></div>
      </div>
    </div>
    <section class="inspector" aria-label="媒体信息" hidden></section></div>`)
  viewerRoot=$('.lightroom')
  const head=$('#dialogBody>.headline')
  head.querySelector('[data-act=close]').insertAdjacentHTML('beforebegin',`
    <span id="lensCounter" aria-live="polite"></span>
    <div class="lens-actions">
      ${viewerButton('lensFocus','专注查看 (H)','fit','aria-pressed="false"')}
      ${previewRows.length>1?viewerButton('lensShow','自动播放 (空格)','play','aria-pressed="false"'):''}
      ${album.studio&&canFilterPicks()&&!album.page?viewerButton('lensStar','收藏 (F)','heart'):''}
      ${viewerButton('lensInfo','详情 (I)','info','aria-pressed="false"')}
      ${canFilterPicks()&&!album.page?button('pickLarge','勾选此项','secondary','check','title="勾选或取消 (P)"'):''}
    </div>`)
}
function discardStage(){
  clearTimeout(showTimer)
  clearTimeout(filmDelay)
  clearTimeout(advanceDelay)
  if(!slide)return
  slide.box.disconnectZoom?.()
  slide.box.cancelScrub?.()
  clearTimeout(slide.primeTimer)
  if(slide.poster)URL.revokeObjectURL(slide.poster)
  const video=slide.box.querySelector('video')
  if(video){
    video.onended=video.onerror=video.onloadeddata=video.onseeked=video.oncanplay=null
    video.pause()
    video.removeAttribute('src')
    video.load()
  }
  slide=null
}
function leaveViewer(){
  if(!viewerRoot)return
  discardStage()
  autoPlay=false
  viewerRoot=null
  if(album&&album.id===state.album){
    if(starChanged&&$('#photos'))drawPhotos()
    if($('#photos')){
      const pos=photoRows.indexOf(previewRows[photoIndex])
      if(pos>=0){
        locatePhoto(pos,false)
        $(`#photos [data-act=photo][data-i="${pos}"]`)?.focus({preventScroll:true})
      }
    }
  }
  starChanged=false
  if($('#photos'))loadTiles()
  else flushTiles()
}
function isCurrent(s){
  return s===slide&&s.box.isConnected&&$('dialog').open&&s.source===album&&album.id===state.album
}
function lightbox(index){
  if(index<0||index>=previewRows.length||!album||state.album!==album.id)return
  const id=previewRows[index]
  if(!album.items[id])return
  const delta=slide?Math.sign(index-photoIndex)||1:1
  const started=performance.now()
  const rapid=slide&&started-slide.started<85&&!slide.box.dataset.ready
  if(!$('.lightroom'))startViewer()
  discardStage()
  photoIndex=index
  const [name,bytes,stamp,taken]=album.items[id],video=album.kinds[id]==='视频'
  const box=document.createElement('div')
  box.id='largePhoto'
  box.dataset.row=id
  box.className=video?'motion-stage':'zoom-stage'
  $('#largePhoto').replaceWith(box)
  $('.seek-line')?.remove()
  const s=slide={box,id,source:album,index,video,delta,started,rapid}
  const headline=$('#dialog-title')
  headline.textContent=stamp?.slice(0,16)||uiLabel('未知时间','No date')
  headline.title=taken?'拍摄时间':'修改时间'
  $('#lensCounter').textContent=(index+1)+' / '+num(previewRows.length)
  $('.lens-file b').textContent=name.split('/').pop()
  $('.lens-file b').title=name
  $('.lens-file small').textContent=(video?'视频':'照片')+'  ·  '+size(bytes)
  $('.lens-adjust').innerHTML=video?`
    <button data-act="lensRewind" title="后退 10 秒">−10 s</button>
    <select id="lensSpeed" aria-label="播放速度">${[.5,1,1.25,1.5,2].map(v=>`<option value="${v}" ${v===1?'selected':''}>${v}×</option>`).join('')}</select>
    <button data-act="lensAhead" title="前进 10 秒">+10 s</button>`:`
    <div class="zoom-tools">
    <button id="zoomOut" aria-label="缩小" disabled>−</button>
    <small id="zoomLevel"></small>
    <button id="zoomIn" aria-label="放大" disabled>＋</button>
    <button id="zoomNative" title="查看原始分辨率 (Z)" disabled>100%</button>
    <button id="zoomFit" disabled>适应</button></div>`
  $('[data-act=backPhoto]').disabled=!index
  $('[data-act=forwardPhoto]').disabled=index===previewRows.length-1
  const pick=$('[data-act=pickLarge]')
  if(pick)pick.dataset.i=id
  syncStar()
  drawInspector(s)
  showFilm(s)
  selectionBar(true)
  if(video)showMovie(s)
  else showStill(s)
}
function drawInspector(s){
  const pane=$('.lightroom .inspector')
  pane.hidden=!showDetails
  $('[data-act=lensInfo]').setAttribute('aria-pressed',String(showDetails))
  if(!showDetails){pane.replaceChildren();return}
  const {id:i,video}=s,[name,n,stamp,taken]=album.items[i],m=markOf(i)
  pane.innerHTML=`<div class="between"><h3>${video?'视频信息':'照片信息'}</h3>${viewerButton('lensInfo','收起详情','close')}</div>
    <p class="photo-path">${esc(name)}</p><p>${taken?'拍摄':'修改'}时间<br>${esc(stamp)} · ${size(n)}</p>
    <div class="lens-tags">${marker(i)} ${esc(m.tags||'')} ${esc(m.note||'')}</div>
    ${album.pairs?.[i]?`<details><summary>关联文件（最多显示 50 项）</summary>${album.pairs[i].map(f=>`<p class="photo-path">${esc(f)}</p>`).join('')}</details>`:''}
    ${video?'':'<details id="exif"><summary>EXIF 与图片信息</summary><div>读取中…</div></details>'}
    ${button('guardPhoto','副本与保护目标','link','shield','data-i="'+i+'"')}
    ${video||album.page?'':`<div id="aiImage">${button('aiDetail','查看本地分析详情','link','',`data-i="${i}"`)}</div>`}
    ${previewRows.length>1?`<label class="lens-interval">幻灯片间隔 <select id="lensDelay" aria-label="幻灯片间隔">${[2,4,6,10].map(t=>`<option value="${t}" ${autoDelay===t?'selected':''}>${t} 秒</option>`).join('')}</select></label>`:''}
    <div class="viewer-keys">${[['← →','切换文件'],['I','详情'],['H','专注查看'],['空格',video?'播放或暂停':'自动播放'],...(album.page?[]:[['P','勾选或取消'],['F','收藏']]),...(video?[]:[['Z','原大 / 适应']]),['Esc','返回']].map(([k,v])=>`<div><kbd>${k}</kbd><span>${v}</span></div>`).join('')}</div>`
  if($('#lensDelay'))$('#lensDelay').onchange=e=>{autoDelay=+e.target.value;scheduleAdvance(s)}
  const exif=$('#exif')
  if(exif)exif.ontoggle=async()=>{
    if(!exif.open||exif.dataset.loaded)return
    exif.dataset.loaded='true'
    const detail=exif.querySelector('div')
    try{
      const r=await call('exif',{id:s.source.id,index:i})
      if(isCurrent(s))detail.innerHTML=r.rows.map(([k,v])=>`<div class="entry"><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('')
    }catch(e){detail.textContent=e.message;delete exif.dataset.loaded}
  }
}

function showFilm(s){
  const strip=$('#film'),total=previewRows.length
  if(total<=1){strip.hidden=true;return}
  const start=Math.max(0,Math.min(s.index-3,total-7))
  for(const el of [...strip.children]){
    if(+el.dataset.i<start||+el.dataset.i>=start+7)el.remove()
  }
  for(let n=start;n<Math.min(total,start+7);n++){
    const id=previewRows[n],title=album.items[id][0].split('/').pop()
    let item=strip.children[n-start]
    if(!item||+item.dataset.i!==n){
      const next=document.createElement('button')
      next.dataset.act='film'
      next.dataset.i=n
      next.dataset.film=id
      next.title=title
      next.setAttribute('aria-label',title)
      next.innerHTML=icon(album.kinds[id]==='视频'?'play':'photo')
      strip.insertBefore(next,item||null)
      item=next
    }
    item.setAttribute('aria-current',String(n===s.index))
  }
  filmDelay=setTimeout(async()=>{
    const tiles=[...strip.children].sort((a,b)=>Math.abs(+a.dataset.i-s.index)-Math.abs(+b.dataset.i-s.index))
    for(const el of tiles){
      if(!isCurrent(s))return
      if(el.querySelector('img'))continue
      const id=+el.dataset.film
      if(album.kinds[id]==='视频'){
        const poster=videoPosters.get(cacheKey(id))
        if(poster)el.replaceChildren(jpeg(poster))
        continue
      }
      try{
        const data=await (cachedThumb(id)||thumbnail(album.id,id,true))
        if(el.isConnected)el.replaceChildren(jpeg(data))
      }catch{}
    }
  },90)
}
function cachedThumb(i){
  const key=album.id+'-'+i+'-'
  return (thumbMemory.get(key+'0')||thumbMemory.get(key+'1'))?.request
}

// Cache decoded previews, never full-size pixels. At most two in-flight large
// reads. Rapid key repeats replace the pending slide before it starts any I/O.
let decoding=0
function cacheKey(id){return album.id+'/'+id}
function decodeSlide(id){
  const key=cacheKey(id)
  const prior=nearby.get(key)
  if(prior){
    nearby.delete(key)
    nearby.set(key,prior)
    return prior
  }
  if(decoding>=2)return null
  decoding++
  const entry={}
  entry.promise=call('photoBlob',{id:album.id,index:id,large:true}).then(async r=>{
    const image=jpeg(r)
    await image.decode()
    entry.image=image
    return image
  }).catch(err=>{
    if(nearby.get(key)===entry)nearby.delete(key)
    throw err
  }).finally(()=>{decoding--})
  nearby.set(key,entry)
  if(nearby.size>5)nearby.delete(nearby.keys().next().value)
  return entry
}
async function warmSlides(s){
  for(const offset of [s.delta,-s.delta,2*s.delta]){
    if(!isCurrent(s))return
    const id=previewRows[s.index+offset]
    if(id===undefined||album.kinds[id]!=='照片')continue
    const request=decodeSlide(id)
    if(request)await request.promise.catch(()=>{})
  }
}
function showStill(s){
  const {id,box}=s
  const display=image=>{
    if(!isCurrent(s))return
    image.alt=album.items[id][0]
    image.removeAttribute('style')
    box.replaceChildren(image)
    enableZoom(box,id,image)
    box.dataset.ready='true'
    scheduleAdvance(s)
    advanceDelay=setTimeout(()=>warmSlides(s),80)
  }
  enableSwipe(s)
  box.addEventListener('dblclick',()=>{if(autoPlay)setAuto(false)})
  box.addEventListener('wheel',()=>{if(autoPlay)setAuto(false)},{passive:true})
  const entry=nearby.get(cacheKey(id))
  if(entry?.image)return display(decodeSlide(id).image)
  const low=cachedThumb(id)
  if(low)low.then(r=>{
    if(isCurrent(s)&&!box.dataset.ready){
      const img=jpeg(r)
      img.className='lens-low'
      box.replaceChildren(img)
    }
  }).catch(()=>{})
  const load=()=>{
    if(!isCurrent(s))return
    const request=decodeSlide(id)
    if(!request){advanceDelay=setTimeout(load,24);return}
    request.promise.then(display).catch(e=>{
      if(!isCurrent(s))return
      box.dataset.ready='error'
      box.textContent=e.message||'无法预览'
      setAuto(false)
    })
  }
  if(entry||!s.rapid)load()
  else advanceDelay=setTimeout(load,36)
}
function enableSwipe(s){
  let orig
  s.box.addEventListener('touchstart',e=>{
    orig=!s.box.classList.contains('enlarged')&&e.touches.length===1?e.touches[0]:null
  },{passive:true})
  s.box.addEventListener('touchend',e=>{
    if(!orig||!isCurrent(s))return
    const dx=e.changedTouches[0].clientX-orig.clientX,dy=e.changedTouches[0].clientY-orig.clientY
    orig=null
    if(Math.abs(dx)>55&&Math.abs(dx)>2*Math.abs(dy))lightbox(s.index+(dx<0?1:-1))
  },{passive:true})
}
let uhdPrimed=false
async function showMovie(s){
  const {box,id}=s
  try{
    const r=await call('video',{id:s.source.id,index:id})
    if(!isCurrent(s))return
    const video=document.createElement('video')
    video.controls=true
    video.playsInline=true
    video.preload='auto'
    const poster=videoPosters.get(cacheKey(id))
    if(poster){
      s.poster=jpegURL(poster)
      video.poster=s.poster
    }
    video.onloadeddata=()=>{
      if(!isCurrent(s)||box.dataset.ready)return
      video.onloadeddata=null
      const ready=()=>{
        clearTimeout(s.primeTimer)
        video.onseeked=null
        video.removeEventListener('play',ready)
        if(!isCurrent(s)||box.dataset.ready)return
        if(video.seeking||video.readyState<2){
          video.onseeked=video.oncanplay=ready
          return
        }
        video.oncanplay=null
        // canplay can complete the return seek after the watchdog has taken
        // over. Count this as a warm-up too, so subsequent clips open directly.
        if(box.dataset.buffering)uhdPrimed=true
        delete box.dataset.buffering
        video.controls=true
        box.dataset.ready='true'
        if(autoPlay)playMovie(s,video)
        if(!poster&&state.previewCache)savePlayerCover(s,video)
      }
      // Warm the first UHD decoder once per window without starting audio or playback.
      // Seek to a neighbouring frame and back. A user-initiated seek/play wins.
      if(!uhdPrimed&&video.videoWidth*video.videoHeight>=8000000&&r.size>=1024**3&&
          video.duration>2&&video.paused&&video.currentTime===0&&video.seekable.length){
        box.dataset.buffering='true'
        let returning=false
        const restore=()=>{
          if(!isCurrent(s)||!video.paused||video.currentTime>.05)return ready()
          if(returning)return ready()
          returning=true
          try{video.currentTime=0}catch{ready()}
        }
        video.onseeked=restore
        video.addEventListener('play',ready,{once:true})
        s.primeTimer=setTimeout(()=>{
          if(!returning&&isCurrent(s)&&video.paused&&video.currentTime>0&&video.currentTime<=.05){
            try{video.currentTime=0}catch{}
          }
          ready()
        },1450)
        try{video.currentTime=.035}catch{ready()}
      }else ready()
    }
    video.onended=()=>{if(isCurrent(s)&&autoPlay)advance(s)}
    video.onerror=()=>{
      if(!isCurrent(s))return
      setAuto(false)
      clearTimeout(s.primeTimer)
      delete box.dataset.buffering
      box.dataset.ready='error'
      box.textContent='当前浏览器无法播放此格式，请从备份目录打开原件。'
      $('.seek-line')?.remove()
    }
    box.replaceChildren(video)
    $('#lensSpeed').onchange=e=>{video.playbackRate=+e.target.value}
    video.src=r.url
    videoScrub(box,video,r.url)
  }catch(e){
    if(isCurrent(s)){
      box.textContent=e.message
      setAuto(false)
    }
  }
}
function savePlayerCover(s,video){
  // A viewed video can seed the persistent cover cache without opening it again.
  try{
    const key=cacheKey(s.id)
    if(!isCurrent(s)||video.readyState<2||videoPosters.has(key))return
    const c=document.createElement('canvas')
    const scale=360/Math.max(video.videoWidth,video.videoHeight)
    c.width=Math.max(1,Math.round(video.videoWidth*scale))
    c.height=Math.max(1,Math.round(video.videoHeight*scale))
    c.getContext('2d').drawImage(video,0,0,c.width,c.height)
    const image=c.toDataURL('image/jpeg',.75).split(',')[1]
    rememberPoster(key,image)
    call('collection',{id:s.source.id,index:s.id,action:'saveCover',image}).catch(()=>{})
  }catch{}
}
function playMovie(s,v){
  v.play().catch(()=>{if(isCurrent(s))setAuto(false)})
}
function scheduleAdvance(s){
  clearTimeout(showTimer)
  if(!isCurrent(s)||!autoPlay||s.video||s.box.dataset.ready!=='true')return
  showTimer=setTimeout(()=>advance(s),autoDelay*1000)
}
function advance(s){
  if(!isCurrent(s)||!autoPlay)return
  if(s.index===previewRows.length-1)return setAuto(false)
  lightbox(s.index+1)
}
function setAuto(value){
  const btn=$('[data-act=lensShow]')
  if(!btn||!slide)return
  autoPlay=value
  btn.innerHTML=icon(value?'pause':'play')
  btn.setAttribute('aria-pressed',String(value))
  btn.title=value?'暂停自动播放':'自动播放'
  btn.setAttribute('aria-label',btn.title)
  const v=slide.box.querySelector('video')
  if(v&&value)playMovie(slide,v)
  if(v&&!value)v.pause()
  scheduleAdvance(slide)
}
function syncStar(){
  const el=$('[data-act=lensStar]')
  if(!el||!slide)return
  const star=!!markOf(slide.id).star
  el.disabled=starSaving
  el.setAttribute('aria-pressed',String(star))
  el.title=star?'取消收藏 (F)':'收藏 (F)'
  el.setAttribute('aria-label',el.title)
}
async function changeStar(s){
  if(starSaving||!album.studio||!canFilterPicks()||!isCurrent(s))return
  const star=!markOf(s.id).star
  starSaving=true
  syncStar()
  try{
    await draftQueue
    if(album!==s.source||album.id!==state.album)return
    const r=await studioAction('mark',{fields:{star},selection:encodedPicks(s.id)})
    if(album!==s.source)return
    Object.assign(album,{collections:r.collections,studio:r.studio,collectionVersion:r.version})
    state.collectionVersion=r.version
    if(viewerRoot)starChanged=true
    else drawPhotos()
    if(isCurrent(s)&&showDetails)drawInspector(s)
  }finally{
    starSaving=false
    syncStar()
  }
}
function viewerAction(act){
  if(!slide||!isCurrent(slide))return
  const v=slide.box.querySelector('video')
  switch(act){
    case 'lensStar':return changeStar(slide)
    case 'lensInfo':showDetails=!showDetails;return drawInspector(slide)
    case 'lensFocus':{
      const on=viewerRoot.classList.toggle('lens-focus')
      $('[data-act=lensFocus]').setAttribute('aria-pressed',String(on))
      if(on&&showDetails){showDetails=false;drawInspector(slide)}
      return
    }
    case 'lensAhead':case 'lensRewind':
      if(v&&Number.isFinite(v.duration))v.currentTime=Math.max(0,Math.min(v.duration,v.currentTime+(act==='lensAhead'?10:-10)))
      return
    case 'lensShow':return setAuto(!autoPlay)
  }
}
document.addEventListener('keydown',e=>{
  if(!slide||!isCurrent(slide)||e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||e.isComposing||
     e.target.closest('input,textarea,select,video,[contenteditable=true]'))return
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault()
    return lightbox(photoIndex+(e.key==='ArrowLeft'?-1:1))
  }
  if(e.repeat)return
  const key=e.key.toLowerCase()
  if(key===' '&&!e.target.closest('button')){
    e.preventDefault()
    const v=slide.box.querySelector('video')
    if(v)return v.paused?playMovie(slide,v):v.pause()
    return setAuto(!autoPlay)
  }
  const selector={p:'[data-act=pickLarge]',f:'[data-act=lensStar]',i:'[data-act=lensInfo]',
    h:'[data-act=lensFocus]',z:$('#largePhoto.enlarged')?'#zoomFit':'#zoomNative'}[key]
  if(selector){e.preventDefault();$(selector)?.click()}
})
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&autoPlay)setAuto(false)
})
