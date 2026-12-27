'use strict'
// Keep original album row IDs as the sole identity in every view and selection.
const savedLayout=Number(uiPreference('libraryLayout',0))
let libraryLayout=[0,1,2].includes(savedLayout)?savedLayout:0
let shelfObserver

function albumCover(item){
  const index=item.rows.find(i=>album.kinds[i]==='照片')
  return `<span class="album-cover" ${index===undefined?'':`data-cover="${index}"`}>${icon(item.rows.length?'photo':'folder')}</span>`
}
function watchCovers(){
  shelfObserver?.disconnect()
  const queue=new Set()
  let busy=false
  const observer=shelfObserver=new IntersectionObserver(items=>{
    for(const entry of items)entry.isIntersecting?queue.add(entry.target):queue.delete(entry.target)
    pump()
  })
  async function pump(){
    if(busy)return
    busy=true
    while(queue.size&&observer===shelfObserver){
      const el=queue.values().next().value
      queue.delete(el)
      observer.unobserve(el)
      if(!el.isConnected)continue
      try{
        const data=await thumbnail(album.id,+el.dataset.cover,true)
        if(el.isConnected)el.replaceChildren(jpeg(data))
      }catch{}
    }
    busy=false
  }
  document.querySelectorAll('[data-cover]:not(:has(img))').forEach(el=>observer.observe(el))
}

function prepareLibrary(){
  const layout=photoFilter==='similar'||aiResult?2:
    libraryLayout===0&&(photoOrder==='big'||virtualMode===false)?1:libraryLayout
  $('#photos').dataset.layout=layout
  $('[data-act=lensLayout][aria-pressed=true]')?.setAttribute('aria-pressed','false')
  $(`[data-act=lensLayout][data-i="${layout}"]`).setAttribute('aria-pressed','true')
  for(const el of document.querySelectorAll('[data-act=lensType]')){
    el.setAttribute('aria-pressed',String(photoFilter===el.dataset.type))
  }
  const date=$('#lensDate')
  for(const el of document.querySelectorAll('[data-act=lensLayout]')){
    el.disabled=layout===2&&(photoFilter==='similar'||!!aiResult)
  }
  date.disabled=!photoRows.length
  date.onclick=()=>{try{date.showPicker()}catch{}}
  date.onchange=()=>jumpDate(date.value)
  date.value=''
  watchCovers()
}
function jumpDate(day){
  if(!day||!album)return
  const wanted=Date.parse(day)
  let distance=Infinity,start=-1,last=''
  for(const [k,id] of photoRows.entries()){
    const stamp=album.items[id][2].slice(0,10)
    if(stamp===last)continue
    last=stamp
    const d=Math.abs(Date.parse(stamp)-wanted)
    if(d<distance){start=k;distance=d}
    if(!d)break
  }
  if(start<0)return toast('没有可定位的日期')
  locatePhoto(start,true)
  const stamp=album.items[photoRows[start]][2].slice(0,10)
  $('#lensDate').value=stamp
  if(distance)toast('已定位到最近的日期 '+stamp)
}
function locatePhoto(pos,focus){
  if(!$('#photos')||pos<0||pos>=photoRows.length)return
  const pane=$('#virtualPane')
  if(pane)pane.reveal(pos,focus)
  else if(Math.floor(pos/30)!==Math.floor(photoStart/30)){
    photoStart=Math.floor(pos/30)*30
    drawPhotos()
  }
  const el=$(`#photos [data-act=photo][data-i="${pos}"]`)
  if(!el)return
  if(focus){
    el.focus({preventScroll:true})
    el.scrollIntoView({block:'nearest'})
  }
  el.classList.add('lens-located')
  setTimeout(()=>el.classList.remove('lens-located'),1500)
}
function lensAction(act,i){
  switch(act){
    case 'lensType':{
      const menu=$('#photoFilter')
      menu.value=['','photos','videos','star'][i]
      menu.dispatchEvent(new Event('change',{bubbles:true}))
      return
    }
    case 'lensLayout':{
      const first=$('#virtualPane')?.topTile()??photoStart
      libraryLayout=i
      if(i===0&&photoOrder==='big'){
        photoOrder='new'
        $('#photoOrder').value=photoOrder
      }
      uiPreference('libraryLayout',0,i)
      virtualMode=true
      photoStart=first
      return drawPhotos()
    }
    case 'lensDay':{
      const day=album.items[photoRows[i]][2].slice(0,10)
      let end=i,add=false
      while(end<photoRows.length&&album.items[photoRows[end]][2].startsWith(day)){
        if(!picked.has(photoRows[end]))add=true
        end++
      }
      for(;i<end;i++)setPicked(photoRows[i],add)
      selectionBar()
      return
    }
    default:return viewerAction(act,i)
  }
}
function dayTitle(day){
  if(!/^\d{4}-\d\d-\d\d$/.test(day))return esc(day)||'日期未知'
  const d=new Date(day+'T12:00:00')
  if(!Number.isFinite(+d))return esc(day)
  return d.toLocaleDateString(uiLabel('zh-CN','en-US'),{year:'numeric',month:'long',day:'numeric',weekday:'short'})
}

// Index only the row boundaries and day headings. Scroll work is logarithmic
// in the number of rows, plus DOM changes for the entering/leaving strip.
function mountGrid(tile,anchor=0){
  const grid=$('#photos .photo-grid'),pane=document.createElement('div')
  pane.id='virtualPane'
  pane.tabIndex=0
  pane.setAttribute('aria-label',uiLabel('照片和视频','Photos and videos'))
  grid.replaceWith(pane)
  const cursor=document.createElement('output')
  cursor.className='lens-cursor'
  cursor.setAttribute('aria-hidden','true')
  cursor.hidden=true
  pane.append(cursor,grid)
  const group=libraryLayout===0&&!aiResult&&photoOrder!=='big'&&photoFilter!=='similar'
  const detailed=$('#photos').dataset.layout==='2'
  const ids=photoRows
  const sections=[]
  for(let i=0;i<ids.length;){
    const day=album.items[ids[i]][2].slice(0,10)
    let end=group?i+1:ids.length
    while(end<ids.length&&album.items[ids[end]][2].slice(0,10)===day)end++
    sections.push({day,start:i,end})
    i=end
  }
  let rows=[],frame=0,prev=-1,last=-1,height=0,columns=0,step=0,width=0
  const gap=5
  function find(value,key){
    let a=0,b=rows.length
    while(a+1<b){
      const mid=(a+b)>>1
      if(rows[mid][key]<=value)a=mid
      else b=mid
    }
    return a
  }
  function redraw(){
    frame=0
    if(!pane.isConnected)return
    const y=pane.scrollTop
    const first=find(y-step,'top'),end=find(y+pane.clientHeight+step,'top')
    if(first===prev&&last===end)return
    prev=first
    last=end
    photoStart=rows[first].start
    virtualCount=rows[end].stop-photoStart
    for(const child of [...grid.children]){
      const j=+child.dataset.row
      if(j<first||j>end)child.remove()
    }
    let current=grid.firstElementChild
    for(let j=first;j<=end;j++){
      if(current&&+current.dataset.row===j){current=current.nextElementSibling;continue}
      const {top,start,stop,header}=rows[j]
      const row=document.createElement('div')
      row.dataset.row=j
      row.className=header?'lens-day':'lens-row'
      row.style.top=top+'px'
      if(header){
        row.innerHTML=`<strong>${dayTitle(header.day)}</strong><small>${num(header.end-start)} 项</small>`+
          (canFilterPicks()?button('lensDay','选择当天','link','check',`data-i="${start}"`):'')
      }else{
        let body=''
        for(let k=start;k<stop;k++)body+=tile(ids[k],k-photoStart)
        row.innerHTML=body
      }
      grid.insertBefore(row,current)
    }
    updateDayButtons()
    loadTiles()
  }
  pane.topTile=()=>rows[find(pane.scrollTop,'top')]?.start||0
  pane.reveal=(pos,align)=>{
    const k=find(pos,'start'),row=rows[k]
    if(align||row.top<pane.scrollTop||row.top+step>pane.scrollTop+pane.clientHeight){
      pane.scrollTop=rows[k-1]?.header?rows[k-1].top:row.top
      redraw()
    }
  }
  const resize=pane.resizeTiles=()=>{
    const available=innerHeight-(pane.getBoundingClientRect().top+window.scrollY)-46
    const target=Math.max(360,Math.min(innerHeight*.84,Math.round(available)))
    if(innerWidth>850&&pane.style.height!==target+'px')pane.style.height=target+'px'
    if(innerWidth<=850)pane.style.removeProperty('height')
    const w=pane.clientWidth,h=pane.clientHeight
    if(!w)return
    const cols=Math.max(1,Math.floor((w+gap)/(gridSizes[gridSize]+gap)))
    if(columns===cols&&w===width&&h===height)return
    const start=columns?pane.topTile():anchor
    columns=cols
    width=w
    height=h
    step=Math.ceil((width+gap)/columns)+(detailed?54:0)
    let top=0
    rows=[]
    for(const s of sections){
      if(group){
        rows.push({start:s.start,stop:s.start,top,header:s})
        top+=45
      }
      for(let i=s.start;i<s.end;i+=columns){
        rows.push({start:i,stop:Math.min(s.end,i+columns),top})
        top+=step
      }
    }
    grid.replaceChildren()
    grid.style.setProperty('--cols',columns)
    grid.style.height=top+'px'
    prev=-1
    pane.reveal(Math.min(ids.length-1,start||0),true)
  }
  let hideCursor,previousY=0
  pane.onscroll=()=>{
    if(!frame)frame=requestAnimationFrame(redraw)
    if(!pane.isConnected)return
    const delta=Math.abs(previousY-pane.scrollTop)
    const now=performance.now()
    if(delta>=36&&now-(pane.lastScroll||0)<46)pane.rapidUntil=now+42
    pane.lastScroll=now
    previousY=pane.scrollTop
    if(!group||!rows.length||delta<30)return
    const date=album.items[ids[pane.topTile()]][2].slice(0,10)
    if(!date)return
    cursor.textContent=date
    cursor.hidden=false
    clearTimeout(hideCursor)
    hideCursor=setTimeout(()=>{cursor.hidden=true},620)
  }
  pane.onkeydown=e=>{
    const item=e.target.closest('[data-act=photo]')
    if(!item||e.ctrlKey||e.metaKey||e.altKey||!e.key.startsWith('Arrow'))return
    e.preventDefault()
    const n=+item.dataset.i
    let to=n+(e.key==='ArrowLeft'?-1:1)
    if(e.key==='ArrowUp'||e.key==='ArrowDown'){
      const k=find(n,'start'),dir=e.key==='ArrowUp'?-1:1
      let j=k+dir
      if(rows[j]?.header)j+=dir
      if(!rows[j])return
      to=Math.min(rows[j].stop-1,rows[j].start+n-rows[k].start)
    }
    if(to<0||to>=ids.length)return
    pane.reveal(to,false)
    const button=grid.querySelector(`[data-act=photo][data-i="${to}"]`)
    button?.focus({preventScroll:true})
    button?.scrollIntoView({block:'nearest'})
  }
  const observer=new ResizeObserver(()=>{
    if(!pane.isConnected)return observer.disconnect()
    requestAnimationFrame(()=>{if(pane.isConnected)resize()})
  })
  observer.observe(pane)
  observer.observe(pane.closest('.local-library'))
  selectionBar()
  resize()
}
function updateDayButtons(){
  for(const el of document.querySelectorAll('[data-act=lensDay]')){
    const i=+el.dataset.i,day=album.items[photoRows[i]][2].slice(0,10)
    let all=true
    for(let n=i;n<photoRows.length&&album.items[photoRows[n]][2].startsWith(day);n++){
      if(!picked.has(photoRows[n])){all=false;break}
    }
    if(el.getAttribute('aria-pressed')!==String(all)){
      el.setAttribute('aria-pressed',String(all))
      el.innerHTML=icon('check')+(all?'取消当天':'选择当天')
    }
  }
}
