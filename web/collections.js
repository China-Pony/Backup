'use strict'
// Selections are gallery row indices, never positions in a filtered page.
let collectionId='', addingId='', exportPreview=null, pickedBytes=0
const picked=new Set()
const currentCollection=()=>album?.collections?.find(item=>item.id===collectionId)

const addingTo=()=>album?.collections?.find(item=>item.id===addingId)
function collectionRows(){
  if(mobileScope)return activeMobile()?.rows||[]
  const active=currentCollection()
  if(active) return active.rows
  const target=addingTo()
  const skip=target&&new Set(target.rows)
  const rows=[]
  for(let i=0;i<album.items.length;i++) if(!skip?.has(i)) rows.push(i)
  return rows
}
let rangeStart=null,photoRangeKey='',photoRangeAnalysis=null,filteredSelection=null,hiddenPicks=0
function canFilterPicks(){
  return album.canCollect&&!album.collectionError
}
// Resolve the range against this result order, never against the database row order.
document.addEventListener('click',event=>{
  const el=event.target
  if(el.matches('input[data-pick]')) el.dataset.range=event.shiftKey?'1':'0'
},true)
function pickRange(el){
  const id=+el.dataset.pick
  if(el.dataset.range==='1'&&rangeStart!=null){
    const first=photoRows.indexOf(rangeStart),last=photoRows.indexOf(id)
    if(first>=0&&last>=0){
      for(let n=Math.min(first,last);n<=Math.max(first,last);n++)
        setPicked(photoRows[n],el.checked)
      return
    }
  }
  rangeStart=id
  setPicked(id,el.checked)
}
function resetPicked(){
  rangeStart=null
  hiddenPicks=0
  picked.clear()
  pickedBytes=0
}
function setPicked(i,on){
  if(picked.has(i)===on) return
  if(filteredSelection&&!filteredSelection.has(i))hiddenPicks+=on?1:-1
  if(on) picked.add(i)
  else picked.delete(i)
  scheduleDraft()
  pickedBytes+=(on?1:-1)*album.items[i][1]
}
function switchCollection(id,adding=''){
  if(draftTimer)saveDraft()
  if(!adding)addOrigin=null
  if(!id&&!adding)clearGalleryTrail()
  mobileScope=''
  aiResult=null
  addingId=adding
  resetPicked()
  collectionId=id
  photoQ=photoMonth=photoFilter=''
  photoStart=0
  revision=''
  paint()
  $('.shelf [aria-pressed=true],.shelf .add-target')?.scrollIntoView({block:'nearest',inline:'center'})
}
function collectionShelf(){
  if(album.collectionError) return `<p class="alert error">${esc(album.collectionError)}</p>`
  if(!album.canCollect) return ''
  const active=currentCollection()
  const target=addingTo()
  if(target) return `<section class="shelf">
    <div class="between add-target"><h3>添加到「<span class="album-name">${esc(target.title)}</span>」</h3>${button('cancelAdd','返回相册')}</div>
    <p class="sub">勾选后点「确认加入」。已在相册中的项目会自动隐藏。</p>
  </section>`
  return `<section class="shelf">
    <div class="headline"><h3>我的相册</h3>
    <div class="actions">${studioBar()}${button('newCollection','新建相册','primary','folder')}</div></div>
    <div class="album-tabs">
    ${button('collectionTab',`全部原件 <small>${num(album.items.length)}</small>`,'secondary','photo',`data-i="-1" aria-pressed="${!active}"`)}
    ${album.collections.map((item,i)=>button('collectionTab',`${albumCover(item)}<span class="album-name">${esc(item.title)}</span> <small>${num(item.rows.length+item.missing.length)}</small>`,'secondary','',`data-i="${i}" aria-pressed="${item===active}" title="${esc(item.title)}"`)).join('')}
    </div>
    ${active?`<div class="between"><b class="album-name">${esc(active.title)}</b><small class="grow">${num(active.rows.length)} 项可用 · ${size(active.size)}</small>
      <div class="actions">${button('collectMore','添加照片和视频','secondary')}${button('renameCollection','重命名','link')}${button('deleteCollection','删除相册','link')}
      ${button('exportCollection','导出整个相册','primary','down',active.rows.length&&!active.missing.length?'':'disabled')}</div></div>
      ${active.missing.length?`<div class="alert error"><span class="grow">${num(active.missing.length)} 个原件缺失、已变化或无法唯一定位，暂不能整册导出。</span>${button('missingMembers','检查引用')}</div>`:''}
      ${!active.rows.length?'<p class="sub">点击「添加照片和视频」，从当前备份中挑选。</p>':''}`
      :''}
  </section>`
}
function selectionBar(viewerOnly=false){
  const pick=$('[data-act=pickLarge]')
  if(pick){
    const on=picked.has(+pick.dataset.i)
    pick.setAttribute('aria-pressed',String(on))
    pick.className=on?'primary':'secondary'
    pick.innerHTML=icon('check')+(on?'已勾选':'勾选此项')
  }
  for(const tile of document.querySelectorAll('#film button'))
    tile.classList.toggle('selected',picked.has(+tile.dataset.film))
  if(viewerOnly||!$('#selectionBar')) return
  updateDayButtons()
  $('#toSelection').textContent=uiLabel('返回已选','Selected')+' · '+num(picked.size)+' ↑'
  $('#toSelection').hidden=!picked.size||!selectionAbove
  const hidden=hiddenPicks
  const active=currentCollection()
  const disabled=photoRows.length?'':'disabled'
  $('#selectionBar').innerHTML=`<div class="actions">
    <b aria-live="polite">${picked.size?`已选 ${num(picked.size)} 项 · ${size(pickedBytes)}`:`匹配 ${num(photoRows.length)} 项`}</b>
    ${hidden?`<span class="pill caution">含 ${num(hidden)} 项筛选外内容</span>`:''}
    ${picked.size?button('reviewPicks','查看已选','link','photo'):''}
    ${button('pickPage',$('#virtualPane')?'选当前加载区':'选本页','link','',disabled)}
    ${photoRows.length>30?button('pickAll',`选全部匹配 (${num(photoRows.length)})`,'link'):''}
    ${picked.size?button('pickNone','清空选择','link'):''}
    </div><div class="actions">
    ${picked.size?button("markEditor","评分与标签"):""}${[2,4].includes(picked.size)?button("comparePhotos","同步对比"):""}
    ${addingTo()?button('acceptAdd','确认加入','primary','check',picked.size?'':'disabled'):`
    ${picked.size&&active?button('removeMembers','从相册移出','secondary'):''}
    ${picked.size?button('newCollection','用已选项新建',album.collections.length?'secondary':'primary'):''}
    ${picked.size&&album.collections.some(a=>a!==active)?button('addCollection','加入相册','primary'):''}`}</div>`
  for(const el of document.querySelectorAll('[data-pick]')) el.checked=picked.has(+el.dataset.pick)
}
function encodedPicks(single){
  const bytes=new Uint8Array(Math.ceil(album.items.length/8))
  for(const i of single===undefined?picked:[single]) bytes[i>>3]|=1<<(i%8)
  let raw=''
  for(let i=0;i<bytes.length;i+=8192) raw+=String.fromCharCode(...bytes.subarray(i,i+8192))
  return btoa(raw)
}
function chooseCollection(action){
  const active=currentCollection()
  const name=`<b class="album-name">${esc(active?.title||'')}</b>`
  const count=`${num(picked.size)} 项 · ${size(pickedBytes)}`
  const choices=album.collections.filter(item=>item!==active)
  const [label,body,ok]={
    create:['新建相册',`<p>${picked.size?'用已选的 '+count+' 新建相册。':'创建后可从「全部原件」添加照片和视频。'}</p>`,'创建相册'],
    rename:['重命名相册','','保存'],
    delete:['删除相册',`<p>确定删除 ${name} 和其中的 ${num((active?.rows.length||0)+(active?.missing.length||0))} 条引用吗？</p>`,'确认删除'],
    remove:['从相册移出',`<p>从 ${name} 移出全部已选的 ${count}，包括筛选后隐藏的选项。</p>`,'确认移出'],
    add:['加入相册',`<p>已选 ${count}。已加入的项目会自动跳过。</p>
      <select id="collectionChoice" class="space album-name" aria-label="选择相册">${choices.map(a=>`<option value="${a.id}">${esc(a.title)}</option>`).join('')}</select>`,'加入相册']
  }[action]
  showDialog(label,`<div id="collectionEdit" data-action="${action}">${body}
     ${['create','rename'].includes(action)?`<input id="collectionName" class="space" maxlength="80" placeholder="相册名称" autocomplete="off" value="${action==='rename'?esc(active.title):''}">`:''}
     <p class="sub space">仅修改本机相册索引，备份原件和已导出的文件不受影响。</p></div>
     <div class="actions">${button('close','取消')}${button('saveCollection',ok,action==='delete'?'danger':'primary')}</div>`)
  $('#collectionName')?.select()
}
function missingMembers(){
  showDialog('检查引用',`<div id="collectionEdit"><p>可先恢复原件并刷新相册，也可以逐项移除失效引用。不会删除文件。</p>
    ${currentCollection().missing.map(([id,name,n])=>`<div class="entry"><div class="grow">${esc(name)}<br><small>${size(n)}</small></div>${button('forgetMember','移除引用','secondary','',`data-i="${id}"`)}</div>`).join('')}</div>`)
}
function collectionRequest(action,extra={},item=currentCollection()){
  return call('collection',{action,id:album.id,collection:item?.id,token:item?.token,...extra})
}
let savingCollection=false
async function saveCollection(member,direct=false){
  if(savingCollection) return
  const action=direct?'add':member?'forget':$('#collectionEdit').dataset.action
  const target=direct?addingTo():action==='add'?album.collections.find(a=>a.id===$('#collectionChoice').value):currentCollection()
  const source=album
  savingCollection=true
  try {
    const result=await collectionRequest(action,{member,title:$('#collectionName')?.value,
      selection:['create','add','remove'].includes(action)?encodedPicks():''},target)
    if(album!==source) return
    album.collections=result.collections
    state.collectionVersion=album.collectionVersion=result.version
    if(action==='forget'&&currentCollection()?.missing.length&&$('#collectionEdit')) missingMembers()
    else if($('#collectionEdit')) close()
    if(direct) switchCollection(target.id)
    else if(action==='create'||action==='delete') switchCollection(action==='create'?result.id:'')
    else{
      if(['remove','add'].includes(action)) resetPicked()
      revision=''
      paint()
    }
    if(action==='add') toast(`新增 ${num(result.changed)} 项到「${target.title}」`)
  } finally { savingCollection=false }
}
async function previewCollection(){
  const picker=$('#pcPicker'), folder=pcFolder
  const r=await collectionRequest('preview',{path:folder.path,volume:folder.volume,tree:$('#collectionTree').checked,companions:$('#withCompanions').checked})
  if(!picker.isConnected||folder!==pcFolder) return
  exportPreview=r
  showDialog('确认导出整个相册',`<section id="collectionExport"><b class="album-name">${esc(r.title)}</b>
    <p>${num(r.count-r.videos-r.attachments)} 张照片 · ${num(r.videos)} 个视频 · ${size(r.size)}，包含筛选外的所有项目。</p>
    ${r.attachments?`<details><summary>另含 ${r.attachments} 个关联文件，展开核对</summary>${r.attached.map(name=>`<p class="photo-path">${esc(name)}</p>`).join('')}</details>`:''}
    <div class="pc-summary"><small>新建文件夹</small><p class="photo-path">${esc(r.path)}</p>
    <p>${r.tree?'保留手机目录结构':'集中放在同一文件夹'} · ${gib(r.free)} 可用</p></div>
    <p>${r.renamed?`${num(r.renamed)} 个重名文件将自动添加序号。`:''}逐个复制原件并回读校验，不覆盖已有文件。中途取消后需重新导出。</p></section>
    <div class="actions">${button('dialogUp','更改位置')}${button('confirmExport','复制并校验','primary','down')}</div>`,'#pcPicker')
}


// Fit a bounded preview first. Decode native pixels only after a zoom gesture.
function enableZoom(box,index,img){
  let scale=1,x=0,y=0,drag=null,full=false,loading=false
  const caption=$('#zoomLevel')
  const source=album.id
  let native=null,patch=null,regionTimer,generation=0,inflight=false,pending=null
  const dims=()=>native||{width:img.naturalWidth,height:img.naturalHeight}
  const limit=()=>Math.max(32,dims().width/box.clientWidth,dims().height/box.clientHeight)
  // Never queue every pointer movement. While one crop is being decoded only
  // retain the latest viewport, and immediately invalidate superseded pixels.
  const requestPatch=async()=>{
    if(!pending||inflight||!box.isConnected)return
    const {id,rect,fit}=pending
    pending=null
    inflight=true
    try{
      const data=await call('detailImage',{id:source,index,region:rect})
      if(!box.isConnected||id!==generation)return
      const tile=jpeg(data)
      tile.alt=''
      tile.className='native-patch'
      await tile.decode()
      if(!box.isConnected||id!==generation)return
      const [left,top,width,height]=rect
      tile.style.width=width*fit+'px'
      tile.style.height=height*fit+'px'
      tile.style.transform='translate('+(x+(left-native.width/2)*fit)+'px,'+(y+(top-native.height/2)*fit)+'px)'
      patch=tile
      box.append(tile)
      box.dataset.region='ready'
    }catch(e){
      if(id===generation&&box.isConnected){box.dataset.region='error';toast(e.message)}
    }finally{inflight=false;requestPatch()}
  }
  const schedulePatch=fit=>{
    generation++
    clearTimeout(regionTimer)
    pending=null
    patch?.remove()
    delete box.dataset.region
    if(scale<=1)return
    const w=box.clientWidth/2,h=box.clientHeight/2
    const left=Math.max(0,Math.floor(native.width/2-(w+x)/fit))
    const top=Math.max(0,Math.floor(native.height/2-(h+y)/fit))
    const right=Math.min(native.width,Math.ceil(native.width/2+(w-x)/fit))
    const bottom=Math.min(native.height,Math.ceil(native.height/2+(h-y)/fit))
    if(right<=left||bottom<=top)return
    box.dataset.region='loading'
    regionTimer=setTimeout(()=>{
      pending={id:generation,rect:[left,top,right-left,bottom-top],fit}
      requestPatch()
    },110)
  }
  const clamp=(v,limit)=>Math.max(-limit,Math.min(limit,v))
  const draw=()=>{
    const {width,height}=dims()
    const fit=Math.min(box.clientWidth/width,box.clientHeight/height,1)
    const w=width*fit*scale,h=height*fit*scale
    x=clamp(x,Math.max(0,(w-box.clientWidth)/2))
    y=clamp(y,Math.max(0,(h-box.clientHeight)/2))
    img.style.width=w+'px'
    img.style.height=h+'px'
    img.style.transform=`translate(calc(-50% + ${x}px),calc(-50% + ${y}px))`
    caption.textContent=loading?'加载高清…':full?Math.round(fit*scale*100)+'%':scale.toFixed(1)+'×'
    box.classList.toggle('enlarged',scale>1)
    if(native)schedulePatch(fit*scale)
  }
  const resize=new ResizeObserver(()=>{
    if(!box.isConnected) return resize.disconnect()
    draw()
  })
  box.disconnectZoom=()=>{resize.disconnect();clearTimeout(regionTimer);generation++;pending=null}
  resize.observe(box)
  const detail=async()=>{
    if(full||loading) return
    loading=true
    $('#zoomNative').disabled=true
    draw()
    try {
      const blob=await call('detailImage',{id:source,index,tiles:true})
      if(!box.isConnected) return
      if(blob.type.startsWith('application/json')){
        native=JSON.parse(await blob.text())
        full=true
        return
      }
      const next=new Image()
      next.alt=img.alt
      next.draggable=false
      const url=URL.createObjectURL(blob)
      try{next.src=url;await next.decode()}finally{URL.revokeObjectURL(url)}
      if(!box.isConnected) return
      const was=Math.min(img.naturalWidth,box.clientWidth,box.clientHeight*img.naturalWidth/img.naturalHeight)
      img=next
      full=true
      box.replaceChildren(img)
      const now=Math.min(img.naturalWidth,box.clientWidth,box.clientHeight*img.naturalWidth/img.naturalHeight)
      scale=Math.max(1,scale*was/now)
    } catch(e){ if(box.isConnected) toast(e.message||'无法读取高清预览。') }
    finally{
      loading=false
      if(box.isConnected){
        $('#zoomNative').disabled=false
        draw()
      }
    }
  }
  const zoom=(value,point)=>{
    const next=Math.max(1,Math.min(limit(),value)), ratio=next/scale
    const area=box.getBoundingClientRect()
    const dx=point?point.clientX-area.left-area.width/2:0
    const dy=point?point.clientY-area.top-area.height/2:0
    x=dx+(x-dx)*ratio
    y=dy+(y-dy)*ratio
    scale=next
    if(scale>1) detail()
    draw()
  }
  box.onwheel=e=>{e.preventDefault();zoom(scale*(e.deltaY<0?1.3:1/1.3),e)}
  box.ondblclick=e=>zoom(scale>1?1:3,e)
  box.onpointerdown=e=>{
    if(scale===1||e.button!==0) return
    box.setPointerCapture(e.pointerId)
    drag=[e.clientX-x,e.clientY-y]
  }
  box.onpointermove=e=>{
    if(!drag) return
    x=e.clientX-drag[0]
    y=e.clientY-drag[1]
    draw()
  }
  box.onlostpointercapture=()=>{drag=null}
  $('#zoomIn').onclick=()=>zoom(scale*1.6)
  $('#zoomOut').onclick=()=>zoom(scale/1.6)
  $('#zoomFit').onclick=()=>zoom(1)
  $('#zoomNative').onclick=async()=>{
    await detail()
    if(full&&box.isConnected) zoom(Math.max(dims().width/box.clientWidth,dims().height/box.clientHeight))
  }
  for(const control of document.querySelectorAll('.zoom-tools button')) control.disabled=false
  img.draggable=false
  draw()
}
