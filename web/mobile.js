'use strict'
let mobileQuery='', mobileTab='全部', mobileChanges=false, mobileMode='append'
let coverObserver, mobileScope=''
const mobileSelection=new Set()
function resetMobile(){
  mobileSelection.clear()
  mobileTab='全部'
  mobileChanges=false
  mobileQuery=''
  mobileMode='append'
}
const mobileKey=g=>g.path||'@'+g.label
function activeMobile(){
  return mobileScope&&album?.mobile?.groups.find(g=>mobileKey(g)===mobileScope)
}
function mobilePage(){
  const online=state.connection==='online'&&!state.busy
  const data=state.album===album?.id&&album?.mobile
  const heading=`<div class="headline"><h2>手机相册同步中心</h2><div class="actions">
    ${button('mobileLocal','刷新本地','secondary','refresh',disabled())}
    ${button('mobileRead','读取手机相册','primary','phone',online?'':'disabled')}</div></div>`
  if(state.busy||!data)return `<section class="panel">${heading}${empty(state.busy?'正在处理任务':'加载相册索引',state.busy?'请等待当前任务完成。':'刷新本地可浏览已有备份，连接手机后可获取最新相册。')}</section>`
  const all=data.groups[0],personal=data.groups.filter(g=>g.category==='我的相册')
  const fresh=data.date, pc=fresh?data.matched:data.saved
  return `<section class="panel mobile-head">${heading}
    <p class="sub">${online?'手机在线':'离线浏览'} · ${fresh?(data.fromScan?'沿用手机清单 ':'上次完整读取 ')+esc(fresh):'尚未读取此范围的手机相册，当前展示电脑备份'} · ${data.roots.length} 个备份目录</p>
    ${data.indexOnly?'<p class="sub" id="mobileIndexOnly">快速浏览 · 根据本地索引显示。点「刷新本地」检查磁盘文件，点「读取手机相册」更新手机内容。</p>':''}
    <div class="metrics">${[
      ['个人相册',num(personal.length)+' 个'],[fresh?'手机媒体':'本地媒体',num(all.count)],
      [fresh?'已匹配':'可浏览',num(pc)],['待同步',fresh?num(all.pending)+' 项':'—']
    ].map(([k,v])=>`<div><p>${k}</p><b>${v}</b></div>`).join('')}</div>
    ${fresh?`<div class="between"><progress aria-label="媒体匹配进度" max="${all.count||1}" value="${pc}"></progress>
    <small>${all.count?(100*pc/all.count).toFixed(1)+'% · ':''}待同步 ${size(all.pendingBytes)} · 仅电脑 ${num(all.extra)} 项</small></div>`:''}
    ${data.fromScan?'<p class="sub">系统收藏和相册别名沿用上次记录。点「读取手机相册」更新。</p>':fresh&&!data.favoritesOK?'<p class="alert warning">手机未返回完整的系统收藏，若有上次记录则暂时保留。</p>':''}
    ${state.mobileWarning?`<p class="alert warning">${esc(state.mobileWarning)}</p>`:''}
    <details class="space"><summary>统计范围与同步说明</summary>
    <p class="sub">只统计已选择目录中的可见照片和视频，按路径、大小和时间戳匹配。父目录包含子目录，汇总已去重。手机收藏来自 Android 媒体库，与电脑收藏独立。云端占位、应用私密分类和隐藏目录不在此相册视图内。</p>
    <p class="sub">同步会按目录递归备份，包括符合备份规则的隐藏文件和配套文件。最终变更以预览为准。点击「读取手机相册」更新手机清单，之后常规扫描也会更新。离线索引在本机明文存储。</p>
    <p class="sub">${data.roots.map(r=>esc(sourceName(r))).join(' · ')}</p></details>
  </section>
  <section class="panel mobile-library">
    <div class="between"><div class="searchbar"><input type="search" id="mobileQuery" aria-label="按名称或路径搜索" placeholder="按名称或路径搜索" value="${esc(mobileQuery)}">
    ${selectList('mobileTab','相册分类',['全部','我的相册','系统相册','其他应用'].map(t=>[t,t]),mobileTab)}
    <label class="checkline"><input type="checkbox" id="mobileChanges" ${mobileChanges?'checked':''} ${fresh?'':'disabled'}> 仅看变化</label></div>
    <div class="actions">${button('mobileSelect','选中当前列表','link','',online&&fresh?'':'disabled')}${button('mobileClear','清空选择','link')}</div></div>
    <div id="mobileActions"></div><div id="mobileGrid"></div>
  </section>`
}
function mobileVisible(g){
  return (mobileTab==='全部'||g.category===mobileTab)&&
    (!mobileChanges||g.pending||g.extra||g.new||g.offlineOnly)&&
    (g.label+' '+g.path).toLowerCase().includes(mobileQuery.trim().toLowerCase())
}
function mobileBar(){
  const el=$('#mobileActions')
  if(!el)return
  const online=state.connection==='online'
  const count=mobileSelection.size
  const mirror=mobileMode==='mirror'
  const expanded=el.querySelector('.chosen-albums')?.open
  el.classList.toggle('mirroring',mirror&&count>0)
  el.innerHTML=`<div class="between"><b>已选 ${count} 个相册</b><div class="actions">
    ${selectList('mobileMode','本次同步模式',[['append','只增不删'],['mirror','镜像']],mobileMode)}
    ${button('mobilePlan','预览选中相册','primary','archive',online&&count?'':'disabled')}</div></div>
    ${count?`<p class="sub">${mirror?'镜像会将所选目录内手机已删的托管文件移入回收区。':'电脑保留手机已删除的内容。'}本次设置不影响常规备份。</p>
      <details class="chosen-albums" ${expanded?'open':''}><summary>核对已选目录</summary>
        ${[...mobileSelection].map((path,i)=>`<div class="between"><span class="grow">${esc(sourceName(path))}</span>
          ${button('mobileUnpick','移出选择','link','close',`data-i="${i}"`)}</div>`).join('')}
      </details>`:''}`
}
function drawMobile(){
  const grid=$('#mobileGrid')
  if(!grid)return
  mobileBar()
  const data=album.mobile
  const sections=[]
  for(const category of ['汇总','我的相册','系统相册','其他应用']){
    const cards=[]
    data.groups.forEach((g,i)=>{
      if(g.category!==category||!mobileVisible(g))return
      const can=g.selectable&&state.connection==='online'
      const badge=!data.date?'本地':g.possibleSource?'疑似改名':g.offlineOnly?'仅电脑':g.new?'新相册':g.pending?'待同步 '+num(g.pending):g.extra?'仅电脑 '+num(g.extra):g.count?'已匹配':'空相册'
      const cover=g.cover===null?`<span class="mobile-empty">${icon('folder')}</span>`:`<span class="photo-box" data-index="${g.cover}"></span>`
      cards.push(`<article class="mobile-card">
        <button class="mobile-tile" data-act="mobileBrowse" data-i="${i}" title="${esc(sourceName(g.path)||g.label)}">
        ${cover}<span class="mobile-status ${g.pending||g.extra||g.new?'change':''}">${badge}</span>
        <strong>${esc(g.label)}</strong>
        <small>${num(g.count-g.videos)} 张 · ${num(g.videos)} 视频 · ${size(g.size)}${g.extra?' · 仅电脑 '+num(g.extra):''}</small></button>
        <div class="between">${g.path?`<label><input type="checkbox" data-mobile="${i}" aria-label="选择 ${esc(g.label)}" ${mobileSelection.has(g.path)?'checked':''} ${can?'':'disabled'}> 同步</label>`:'<small>汇总视图</small>'}
        ${button('mobileInfo','详情','link','',`data-i="${i}"`)}</div></article>`)
    })
    if(cards.length)sections.push(`<h3>${category} <small>${cards.length}</small></h3><div class="mobile-cards">${cards.join('')}</div>`)
  }
  grid.innerHTML=sections.join('')||empty('没有符合条件的相册','调整搜索内容或筛选条件。')
  coverObserver?.disconnect()
  const queue=[]
  let loading=0
  function next(){
    while(loading<2&&queue.length&&grid.isConnected){
      const box=queue.shift()
      if(!box.isConnected)continue
      loading++
      fillPhoto(box,+box.dataset.index,false).finally(()=>{loading--;next()})
    }
  }
  coverObserver=new IntersectionObserver(entries=>{
    for(const entry of entries)if(entry.isIntersecting){
      coverObserver.unobserve(entry.target)
      queue.push(entry.target)
    }
    next()
  },{rootMargin:'160px'})
  grid.querySelectorAll('.photo-box').forEach(box=>coverObserver.observe(box))
}
function mobileInfo(g,i){
  showDialog(esc(g.label),`<p class="sub">${esc(sourceName(g.path)||'汇总视图 · 请在实体相册卡片中选择同步')}</p>
  <div class="metrics"><div><p>本地可浏览</p><b>${num(g.rows.length)}</b></div>
  <div><p>待同步</p><b>${num(g.pending)}</b></div><div><p>待同步大小</p><b>${size(g.pendingBytes)}</b></div>
  <div><p>仅电脑</p><b>${num(g.extra)}</b></div></div>
  ${g.possibleSource?'<p class="alert warning">可能由 '+esc(g.possibleSource)+' 改名。文件名和大小相符，常规备份预览将按摘要核对可复用的文件。</p>':''}
  ${g.offlineOnly?'<p class="alert">手机清单中已无此目录。可以浏览电脑副本。要处理整个目录的移除，请在备份概览核对完整镜像预览。</p>':''}
  <p class="sub">可浏览已备份的原件。选择相册并生成预览后，点「查看全部变更」核对每个文件。</p>
  <div class="actions">${button('close','关闭')}${g.pending||g.extra?button('mobileDiff','查看差异','secondary','',`data-i="${i}"`):''}${g.rows.length?button('mobileBrowse','查看备份','primary','photo',`data-i="${i}"`):''}</div>`)
}
async function mobileAction(act,i){
  if(state.busy)return
  if(act==='mobileRead'||act==='mobileLocal')return start('mobile',{online:act==='mobileRead'})
  if(act==='mobileAgain'){
    if(!state.preview?.mobile)throw Error('请重新选择相册。')
    return start('scan',{mobile:state.preview.mobile})
  }
  const g=album.mobile.groups[i]
  if(act==='mobileDiff'){
    const source=$('[data-act=mobileDiff]')
    const result=await call('mobileChanges',{id:album.id,index:i})
    if(!source?.isConnected||!$('dialog').open)return
    showDialog('媒体差异 · '+esc(g.label),'<p class="sub">依据当前索引对比。扫描后可核对全部文件及实际操作。</p>'+itemTable(result.items)+
      '<div class="actions">'+button('dialogUp','返回相册详情')+'</div>','[data-act=mobileDiff]')
    displayItems()
    return
  }
  if(act==='mobileInfo')return mobileInfo(g,i)
  if(act==='mobileBrowse'){
    if(!g.rows.length)return mobileInfo(g,i)
    close()
    clearGalleryTrail()
    collectionId=addingId=photoQ=photoMonth=''
    aiResult=null
    mobileScope=mobileKey(g)
    photoFilter=''
    resetPicked()
    photoStart=0
    go('gallery')
    return
  }
  if(act==='mobileUnpick')mobileSelection.delete([...mobileSelection][i])
  if(act==='mobileClear')mobileSelection.clear()
  if(act==='mobileSelect')for(const item of album.mobile.groups)
    if(item.selectable&&mobileVisible(item))mobileSelection.add(item.path)
  if(act==='mobilePlan'){
    if(!mobileSelection.size)throw Error('请先选择相册。')
    const mobile={id:album.id,paths:[...mobileSelection],mode:mobileMode}
    go('home')
    return start('scan',{mobile})
  }
  drawMobile()
}
document.addEventListener('input',e=>{
  if(e.target.id==='mobileQuery'){mobileQuery=e.target.value;drawMobile()}
})
document.addEventListener('change',e=>{
  const el=e.target
  if(el.dataset.mobile!==undefined){
    const path=album.mobile.groups[+el.dataset.mobile].path
    if(el.checked)mobileSelection.add(path)
    else mobileSelection.delete(path)
    mobileBar()
  }
  if(el.id==='mobileTab'){mobileTab=el.value;drawMobile()}
  if(el.id==='mobileChanges'){mobileChanges=el.checked;drawMobile()}
  if(el.id==='mobileMode'){mobileMode=el.value;mobileBar()}
})
