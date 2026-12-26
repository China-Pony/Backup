'use strict'
// Read-only report and selection live in this window. A write always needs a fresh server preview.
const rtStatus={missing:'原路径缺失',elsewhere:'其他位置已有',trash:'疑似最近删除',conflict:'同名占用',blocked:'未能核实'}
const rtModes=['missing','elsewhere','trash','conflict','blocked','selected']
const rtCanPick=x=>['missing','elsewhere','trash'].includes(x.status)
const rtFolder=x=>x.name.includes('/')?x.name.slice(0,x.name.lastIndexOf('/')):'内部存储根目录'
const rtDate=x=>x.time?new Date(x.time).toLocaleDateString('sv-SE'):'时间未知'
const rtPerPage=48
let rtReport,rtReceipt,rtChoice=new Set(),rtShown=[],rtFilter={},rtObserver,rtURL='',rtSeq=0
let rtPrevious='missing',rtHidden=null
function rtShowReceipt(show){
  rtHidden=show?null:state.returnResult
  revision=''
  paint()
  window.scrollTo(0,0)
}
function rtChangeMode(mode){
  if(mode==='selected'&&rtFilter.mode!=='selected')rtPrevious=rtFilter.mode
  rtFilter.mode=mode
  rtFilter.page=0
  revision=''
  paint()
}
function rtReset(){
  rtPrevious='missing'
  rtChoice.clear()
  rtFilter={mode:'missing',query:'',folder:'',kind:'',source:'',from:'',to:'',page:0}
}
function rtReady(){
  return !state.busy&&state.connection==='online'&&state.storage&&!state.problem&&!state.recoveryHold&&state.indexed
}
async function rtLoad(stamp){
  const id=state.returnScan
  if((rtReport?.id||null)!==id){
    rtReport=null
    rtReset()
    if(id){
      const data=await call('returnData',{id})
      if(stamp!==serial)return
      rtReport={...data,id}
      if(!data.items.some(x=>x.status==='missing')){
        rtFilter.mode=rtModes.find(mode=>data.items.some(x=>x.status===mode))||'missing'
      }
    }
    revision=''
  }
  const receipt=state.returnResult
  if((rtReceipt?.id||null)!==receipt){
    rtReceipt=receipt?await call('returnData',{id:receipt,part:'receipt'}):null
    revision=''
  }
}
function rtOptions(label,list,value){
  return `<option value="">${label}</option>`+list.map(x=>`<option value="${esc(x)}" ${x===value?'selected':''}>${esc(x)}</option>`).join('')
}
function rtReceiptCard(r){
  const notes=r.completed.filter(([,flags])=>flags.length)
  return `<section class="panel rt-receipt">
    <div class="headline"><h2>本次恢复 · 已核验 ${num(r.completed.length)} / ${num(r.count)} 项</h2>
    <span class="pill ${r.completed.length===r.count?'ok':'caution'}">${notes.length?'有 '+notes.length+' 项需核对时间或图库显示':'按原始内容核验'}</span></div>
    ${r.failed?`<p class="alert warning">未确认写入 · ${esc(r.failed)}。请核对手机上的文件，重新检查后再继续。</p>`:''}
    ${r.completed.length?`<details><summary>查看已完成路径和提示</summary><div class="rt-log">${r.completed.map(([n,flags])=>`<p>${esc(n)} · ${esc(flags.join('，')||'校验通过')}</p>`).join('')}</div></details>`:''}
    <p class="sub">系统相册可能需要时间刷新。请先核对原路径、拍摄时间和视频播放，再决定是否继续。</p></section>`
}
function returnPage(){
  const s=state,r=rtReport?.id===s.returnScan?rtReport:null
  const online=s.connection==='online',model=online?s.phone.model||'已连接手机':'原手机未连接'
  const receipt=rtReceipt?.id===s.returnResult?rtReceipt:null
  const writing=s.busy&&s.job?.kind==='returnWrite'
  const head=`<section class="panel rt-summary">
  <div class="rt-phase">
    <h2>${writing?'正在恢复到手机':receipt&&receipt.id!==rtHidden?'恢复结果':r?'选择要恢复的文件':'核对原手机'}</h2>
    <span class="pill ${receipt&&receipt.id!==rtHidden?'ok':''}">${icon('shield')}${writing?'正在写入已确认的文件':receipt&&receipt.id!==rtHidden?'已生成恢复记录':'确认清单前只读'}</span>
  </div><div class="rt-route">
    <div class="rt-end">${illustration('disk')}<div><small>来源 · 电脑备份</small><strong title="${esc(s.destination)}">${esc(s.destination)}</strong></div></div>
    ${icon('arrow')}
    <div class="rt-end">${illustration('phone')}<div><small>目标 · 手机原目录</small><strong>${esc(model)}</strong></div></div>
    ${button('rtScan',r||receipt?'重新检查':'检查手机','secondary','refresh',rtReady()?'':'disabled')}</div>
    <label class="pick"><input id="autoRestoreCheck" type="checkbox" ${s.autoRestoreCheck!==false?'checked':''} ${s.busy?'disabled':''}>进入本页时自动检查原手机</label></section>`
  if(s.busy)return head
  if(receipt&&receipt.id===rtHidden)return head+`<section class="panel between">
    <div><h2>上次恢复</h2><p>已核验 ${num(receipt.completed.length)} / ${num(receipt.count)} 项。重新检查可更新手机清单。</p></div>
    ${button('rtReceipt','查看恢复结果','secondary')}</section>`
  if(!r)return head+(receipt?rtReceiptCard(receipt):`<section class="panel">${empty(!online?'连接原手机后检查':!s.indexed?'请选择包含原图的文件夹备份':'对比手机与电脑备份',
    '检查只读取共享存储。先看缩略图和原图，再勾选要恢复的内容。只有最后确认才会写入手机。')}
    <div class="actions rt-center">${online?button('destination','选择电脑备份','secondary','drive'):button('phone','手机管理','primary','phone')}</div></section>`)
  const counts=Object.fromEntries(rtModes.map(k=>[k,0]))
  for(const x of r.items)counts[x.status]++
  counts.selected=rtChoice.size
  const f=rtFilter
  return head+`<section class="panel rt-library">
    <div class="headline"><h2>检查结果</h2><small>${esc(r.checked)} · 对比 ${num(r.total)} 项 · 同路径同大小 ${num(r.existing)} 项已跳过</small></div>
    <p class="sub">返回时保留上次结果。手机内容变动后请点「重新检查」。原路径缺失可能来自删除、移动或权限变化。仅对大小匹配的移动候选核对内容。建议先看手机相册的「最近删除」。</p>
    ${r.failed.length?`<p class="alert warning">未能完整读取 ${esc(r.failed.map(sourceName).join('、'))}。这些位置不参与恢复，其他位置的重复检测也可能不完整。</p>`:''}
    ${r.rechecked?`<p class="alert">另有 ${num(r.rechecked)} 项在上次中断后已核对手机 SHA-256，内容一致，无需重复恢复。</p>`:''}
    ${r.unfinished.length?`<div class="alert warning"><span class="grow">上次选中的 ${r.unfinished.length} 个文件仍在原路径缺失。</span>${button('rtResume','勾选未完成项','secondary')}</div>`:''}
    <div class="rt-tabs">${rtModes.map((k,i)=>button('rtMode',`${rtStatus[k]||'已选'} <b ${k==='selected'?'id="rtBadge"':''}>${num(counts[k])}</b>`,'','',`data-i="${i}" aria-pressed="${k===f.mode}"`)).join('')}</div>
    <div class="rt-filters">
      <input type="search" aria-label="按文件名或路径搜索" id="rtQuery" data-rt="query" placeholder="按文件名或路径搜索" value="${esc(f.query)}">
      <select data-rt="folder" aria-label="原始目录">${rtOptions('全部目录',[...new Set(r.items.map(rtFolder))].sort(),f.folder)}</select>
      <select data-rt="kind" aria-label="媒体类型">${rtOptions('全部类型',['照片','视频','配套文件'],f.kind)}</select>
      <select data-rt="source" aria-label="备份来源">${rtOptions('全部来源',['当前备份','镜像回收区'],f.source)}</select>
    </div>
    <details ${f.from||f.to?'open':''}><summary>按原修改日期筛选</summary><div class="actions">
      <label>从 <input type="date" data-rt="from" value="${esc(f.from)}"></label><label>至 <input type="date" data-rt="to" value="${esc(f.to)}"></label>
      ${button('rtClearFilters','清除筛选','link')}</div></details>
    <div id="rtToolbar" class="headline"></div>
    <div class="photo-grid rt-grid" id="rtGrid"></div><div class="between" id="rtPager"></div>
    <div class="rt-dock between" id="rtDock"></div>
  </section>`
}
function rtPageRows(){
  return rtShown.slice(rtFilter.page*rtPerPage,(rtFilter.page+1)*rtPerPage)
}
function rtSelectedSize(){
  return [...rtChoice].reduce((n,i)=>n+rtReport.items[i].size,0)
}
function rtRelated(){
  const related=new Set()
  for(const i of rtChoice)for(const j of rtReport.items[i].related){
    if(!rtChoice.has(j)&&rtReport.items[j].status==='missing')related.add(j)
  }
  return related
}
function rtUpdateDock(){
  if(!$('#rtDock'))return
  $('#rtBadge').textContent=num(rtChoice.size)
  const related=rtRelated()
  $('#rtDock').innerHTML=`<strong aria-live="polite">已选 ${num(rtChoice.size)} 项 · ${size(rtSelectedSize())}</strong>
    <div class="actions">${rtChoice.size?button('rtNone','清空选择','link'):''}
    ${related.size?button('rtRelated','查看关联文件 '+related.size,'secondary'):''}
    ${button('rtReview','核对恢复清单','primary','shield',rtChoice.size&&!state.busy?'':'disabled')}</div>`
}
function rtTile(x,i){
  const base=x.name.split('/').pop(),locked=!rtCanPick(x)
  return `<article class="rt-tile">
    <button class="photo-box ${x.kind==='视频'?'has-video':''}" data-act="rtView" data-i="${i}" aria-label="查看 ${esc(base)}" title="${esc(x.name)}">${icon(x.kind==='配套文件'?'archive':'photo')}</button>
    <div class="rt-meta"><label>
      <input type="checkbox" data-rt-id="${i}" ${locked?'disabled':''} ${rtChoice.has(i)?'checked':''}>
      <b title="${esc(base)}">${esc(base)}</b></label>
      <small title="${esc(rtFolder(x))}">${esc(rtFolder(x))}</small>
      <small>${esc(rtDate(x))} · ${size(x.size)}</small>
      ${x.historical?'<span class="pill caution">镜像回收区</span>':''}
      ${x.reason?`<p class="sub">${esc(x.reason)}</p>`:''}
    </div></article>`
}
function drawReturn(){
  rtObserver?.disconnect()
  if(!$('#rtGrid')||!rtReport)return
  const f=rtFilter,q=f.query.trim().toLowerCase()
  rtShown=[]
  rtReport.items.forEach((x,i)=>{
    if((f.mode==='selected'?!rtChoice.has(i):x.status!==f.mode)||f.kind&&x.kind!==f.kind||
      f.folder&&rtFolder(x)!==f.folder||f.source&&x.historical!==(f.source==='镜像回收区')||
      q&&!x.name.toLowerCase().includes(q)||f.from&&(!x.time||rtDate(x)<f.from)||f.to&&(!x.time||rtDate(x)>f.to))return
    rtShown.push(i)
  })
  const pages=Math.ceil(rtShown.length/rtPerPage)
  f.page=Math.max(0,Math.min(f.page,pages-1))
  const indices=rtPageRows()
  $('#rtToolbar').innerHTML=`<small>显示 ${num(rtShown.length)} 项 · 点图预览，勾选后核对</small>`+
    (f.mode==='missing'&&rtShown.length?`<div class="actions">${button('rtPage','选择本页','link')}${button('rtAll','选择筛选结果','link')}</div>`:'')
  $('#rtGrid').innerHTML=indices.length?indices.map(i=>rtTile(rtReport.items[i],i)).join(''):
    empty(rtReport.items.length?'当前筛选没有项目':'未发现需要恢复的原件','只列出电脑备份中有记录的本地媒体。')
  $('#rtPager').innerHTML=pages>1?`${button('rtPrev','上一页','secondary','',f.page?'':'disabled')}<small>${f.page+1} / ${pages}</small>${button('rtNext','下一页','secondary','',f.page+1<pages?'':'disabled')}`:''
  rtUpdateDock()
  const id=rtReport.id,queue=[]
  let loading=0
  async function thumb(){
    if(loading>=3||!queue.length)return
    const el=queue.shift(),index=+el.dataset.i,x=rtReport?.items[index]
    if(!el.isConnected||id!==rtReport?.id||!x)return
    loading++
    try{
      if(x.kind==='照片'){
        const r=await call('returnImage',{id,index})
        if(el.isConnected)el.replaceChildren(jpeg(r.data))
      }else if(x.kind==='视频'){
        const r=await call('video',{id,index})
        if(el.isConnected)el.replaceChildren(await frameAt(r.url,.12,360))
      }else el.innerHTML=`<span class="pill">${icon('archive')}${esc(x.name.split('.').pop().toUpperCase())}</span>`
    }catch(e){if(el.isConnected)el.textContent=x.kind+' · 无预览'}
    finally{loading--;thumb()}
  }
  rtObserver=new IntersectionObserver(entries=>{
    for(const e of entries)if(e.isIntersecting){
      rtObserver.unobserve(e.target)
      queue.push(e.target)
      thumb()
    }
  },{rootMargin:'240px'})
  document.querySelectorAll('#rtGrid .photo-box').forEach(el=>rtObserver.observe(el))
}
function rtChoose(indices,add=true){
  const next=new Set(rtChoice)
  for(const i of indices)if(rtCanPick(rtReport.items[i])){
    if(add)next.add(i)
    else next.delete(i)
  }
  if(next.size>2000)toast('每批最多 2000 项，请缩小筛选范围或分批恢复。')
  else rtChoice=next
  if(rtFilter.mode==='selected')drawReturn()
  else{
    document.querySelectorAll('[data-rt-id]').forEach(x=>x.checked=rtChoice.has(+x.dataset.rtId))
    rtUpdateDock()
  }
}
function rtRelease(){
  if(rtURL)URL.revokeObjectURL(rtURL)
  rtURL=''
  rtSeq++
}
async function rtView(i){
  rtRelease()
  const id=rtReport.id,x=rtReport.items[i],seq=rtSeq,pos=rtShown.indexOf(i)
  showDialog(esc(x.name.split('/').pop()),`<div id="rtMedia">正在读取电脑原件…</div>
    <p class="photo-path">/sdcard/${esc(x.name)}</p>
    <p class="sub">${x.historical?'镜像回收区':'当前备份'} · ${x.kind} · ${size(x.size)} · ${esc(rtDate(x))}</p>
    ${x.reason?`<p class="alert warning">${esc(x.reason)}</p>`:''}
    <div class="between"><div class="actions">
      ${button('rtView','上一项','secondary','back',`data-i="${rtShown[pos-1]}" ${pos<=0?'disabled':''}`)}
      ${button('rtView','下一项','secondary','more',`data-i="${rtShown[pos+1]}" ${pos+1>=rtShown.length?'disabled':''}`)}
      ${x.kind==='照片'?button('rtZoom','原始尺寸','secondary','search',`data-i="${i}"`):''}</div>
      ${rtCanPick(x)?button('rtToggle',rtChoice.has(i)?'取消勾选':'勾选此项','primary','check',`data-i="${i}"`):''}</div>`)
  const box=$('#rtMedia')
  try{
    if(x.kind==='视频'){
      const r=await call('video',{id,index:i})
      const v=document.createElement('video')
      v.controls=true
      v.preload='metadata'
      if(seq===rtSeq){v.src=r.url;box.replaceChildren(v)}
    }else if(x.kind==='照片'){
      const r=await call('returnImage',{id,index:i,large:true})
      if(seq===rtSeq&&!rtURL)box.replaceChildren(jpeg(r.data))
    }else box.textContent='配套文件 · '+x.name.split('.').pop().toUpperCase()
  }catch(e){if(seq===rtSeq)box.textContent=e.message}
}
function rtList(indices){
  return `<div class="rt-log">${indices.map(i=>{
    const x=rtReport.items[i]
    return `<div><b class="photo-path">/sdcard/${esc(x.name)}</b><small>${x.historical?'镜像回收区':'当前备份'} · ${x.kind} · ${size(x.size)}${x.reason?' · '+esc(x.reason):''}</small></div>`
  }).join('')}</div>`
}
async function rtConfirm(){
  if(view!=='returnPhone'||!rtReport||!state.returnPlan)return
  const p=await call('returnData',{id:rtReport.id,part:'preview',plan:state.returnPlan})
  if(p.report!==rtReport?.id||state.returnPlan!==p.id||view!=='returnPhone')return
  if(p.ids.length!==rtChoice.size||!p.ids.every(i=>rtChoice.has(i)))throw Error('选择已改变，请重新核对。')
  const duplicates=p.ids.filter(i=>rtReport.items[i].status!=='missing').length
  showDialog('核对恢复清单',`<section id="rtConfirm" data-plan="${p.id}" data-report="${p.report}">
    <div class="rt-destination">${illustration('phone')}<div><h3>${esc(state.phone.model||'原手机')} · ${num(p.ids.length)} 项 · ${size(p.size)}</h3>
    <p class="sub">手机可用 ${size(p.free)} · 含临时文件及余量需 ${size(p.required)}</p></div></div>
    <p class="alert success">${icon('shield')}电脑原件 SHA-256 校验通过。已有文件不覆盖。</p>
    <h3>将写入以下手机路径</h3>
    ${duplicates?`<p class="alert warning">${duplicates} 项可能在别处已有副本。继续将额外占用空间。</p>`:''}
    ${rtRelated().size?`<p class="alert warning">另有 ${rtRelated().size} 个同组文件未选中。动态照片、RAW 或编辑信息可能不完整。</p>`:''}
    ${rtList(p.ids)}
    <p class="sub">保留原文件内容，尝试还原修改时间并刷新系统图库。收藏、排序和人物分类可能无法恢复。恢复后请重新扫描再备份。</p>
    <label class="pick"><input id="rtConsent" type="checkbox">已核对手机与原路径，同意写入以上文件</label>
    <div class="actions">${button('close','返回选片')}${button('rtWrite','确认恢复到原手机','primary','phone','disabled')}</div></section>`)
}

async function rtHandle(act,i){
  if(act==='rtReceipt')return rtShowReceipt(true)
  if(act==='rtScan')return start('returnScan')
  if(!rtReport||rtReport.id!==state.returnScan||state.busy)throw Error('请等待任务完成，或重新检查手机。')
  const id=rtReport.id
  if(act==='rtMode')return rtChangeMode(rtModes[i])
  if(act==='rtClearFilters'){
    Object.assign(rtFilter,{kind:'',source:'',from:'',to:'',query:'',folder:'',page:0})
    revision='';paint();return
  }
  if(act==='rtPrev'||act==='rtNext'){
    rtFilter.page+=act==='rtNext'?1:-1;drawReturn();$('#rtToolbar').scrollIntoView();return
  }
  if(act==='rtResume'){
    rtReset()
    rtChoose(rtReport.unfinished)
    rtFilter.mode='selected'
    revision=''
    return paint()
  }
  if(act==='rtPage')return rtChoose(rtPageRows())
  if(act==='rtAll')return rtChoose(rtShown)
  if(act==='rtNone')return rtChoose([...rtChoice],false)
  if(act==='rtView')return rtView(i)
  if(act==='rtToggle'){
    rtChoose([i],!rtChoice.has(i))
    const el=$('[data-act=rtToggle]')
    el.textContent=rtChoice.has(i)?'取消勾选':'勾选此项'
    return
  }
  if(act==='rtZoom'){
    const box=$('#rtMedia'),seq=rtSeq
    if(!rtURL){
      const blob=await call('returnPixels',{id,index:i})
      if(seq!==rtSeq||rtURL)return
      const img=new Image()
      rtURL=URL.createObjectURL(blob)
      img.src=rtURL
      box.replaceChildren(img)
    }
    const enlarged=box.classList.toggle('native')
    $('[data-act=rtZoom]').textContent=enlarged?'适合窗口':'原始尺寸'
    return
  }
  if(act==='rtRelated'){
    showDialog('核对关联文件',`<p>根据同目录文件名推测配套文件、视频、RAW 或连拍组。请核实关联，或返回单独勾选。</p>
      ${rtList([...rtRelated()])}<div class="actions">${button('close','返回')}${button('rtAdd','加入选择','primary')}</div>`)
    return
  }
  if(act==='rtAdd'){rtChoose([...rtRelated()]);close();return}
  if(act==='rtReview')return runReport('returnPlan',rtConfirm,{id,ids:[...rtChoice]})
  if(act==='rtWrite'){
    const plan=$('#rtConfirm').dataset.plan
    if($('#rtConfirm').dataset.report!==id||state.returnPlan!==plan||!$('#rtConsent').checked)throw Error('请重新核对清单。')
    close()
    return start('returnWrite',{id,plan,confirm:true})
  }
}
document.addEventListener('change',e=>{
  const el=e.target
  if(el.id==='rtConsent')$('[data-act=rtWrite]').disabled=!el.checked
  if(el.dataset.rtId!=null)rtChoose([+el.dataset.rtId],el.checked)
  if(el.dataset.rt&&el.id!=='rtQuery'){
    rtFilter[el.dataset.rt]=el.value;rtFilter.page=0;drawReturn()
  }
})
document.addEventListener('input',e=>{
  if(e.target.id==='rtQuery'){
    rtFilter.query=e.target.value;rtFilter.page=0;drawReturn()
  }
})
