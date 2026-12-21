'use strict'
const markOf=i=>album.studio?.marks[i]||{}
const studioAction=(action,extra={})=>collectionRequest(action,{version:album.collectionVersion,...extra})
let draftQueue=Promise.resolve(), draftTimer
function saveDraft(){
  clearTimeout(draftTimer)
  draftTimer=null
  if(!album?.studio) return
  const source=album, selection=encodedPicks()
  draftQueue=draftQueue.then(async()=>{
    if(source!==album) return
    const r=await studioAction('draft',{selection})
    if(album===source) album.studio.draft=r.draft
  }).catch(e=>toast(e.message))
}
function scheduleDraft(){
  clearTimeout(draftTimer)
  draftTimer=setTimeout(saveDraft,300)
}
function studioBar(){
  const d=album.studio
  if(!d) return ''
  return `<div class="actions studio-tools">${button('ruleEditor','新建动态相册') }
    ${button('catalog','索引与迁移','link')}
    ${d.draft.length?button('draftLoad','恢复选片草稿 · '+num(d.draft.length),'link'):''}
    ${photoFilter.startsWith('rule-')?button('dropRule','移除当前规则','link'):''}</div>`
}
const colorOptions=['红色','橙色','绿色','蓝色','紫色']
const statusOptions=['待整理','已整理']
function fieldMenu(key,name,list,val){
  return `<label>${name}${selectList('s_'+key,name,list,String(val??''))}</label>`
}
function editor(rule=false){
  const m=rule||picked.size!==1?{}:markOf(picked.values().next().value)
  const batch=!rule&&picked.size>1
  const first=[[ '',rule?'不限':batch?'保持原值':'未设置']]
  const list=values=>[...first,...values.map(x=>[x,x]),...(batch?[['clear','清除']]:[])]
  const input=(k,t,max=120,v='',type='text')=>`<label>${t}<input id="s_${k}" type="${type}" maxlength="${max}" value="${esc(v)}"></label>`
  showDialog(rule?'动态相册 · 全部条件同时满足':'整理已选的 '+picked.size+' 项',`<section class="studio-form" id="studioEdit">
    ${rule?input('title','相册名称',80)+input('year','年份',4)+input('days','最近天数',5,'','number')+input('mb','至少多少 MB',7,'','number')+
      input('camera','机型或镜头关键词')+fieldMenu('kind','格式',list(['照片','视频','RAW','HEIC','JPEG'])):''}
    ${fieldMenu('rating',rule?'最低评分':'评分',[...first,...[1,2,3,4,5].map(n=>[String(n),'★'.repeat(n)]),['0','无星']],m.rating)}
    ${fieldMenu('star','收藏',[...first,['true','已收藏'],['false','未收藏']],m.star)}
    ${fieldMenu('color','颜色',list(colorOptions),m.color)}
    ${fieldMenu('status','整理进度',list(statusOptions),m.status)}
    ${input('tags',rule?'标签包含':'标签（逗号分隔）',200,m.tags)}
    ${rule?'<label><input id="s_loose" type="checkbox"> 未加入个人相册</label>':input('note','备注',1000,m.note)}
    </section><p class="sub">${rule?'在智能相册菜单查看结果。机型和镜头请先读取拍摄时间，日期缺失时按修改时间。':batch?'只覆盖已填写的字段，包含筛选外的勾选项。':'信息保存在本机，不修改原图。'}</p>
    <div class="actions">${button('close','取消')}${button(rule?'ruleSave':'markSave','保存','primary')}</div>`)
}
function readEditor(rule){
  const fields={}
  for(const el of $('#studioEdit').querySelectorAll('input,select')){
    const k=el.id.slice(2),v=el.value.trim()
    if(el.type==='checkbox'){fields[k]=el.checked;continue}
    if(!v&&(rule||picked.size>1)) continue
    fields[k]=['rating','mb','days'].includes(k)?Number(v):k==='star'?v==='true':v==='clear'&&el.tagName==='SELECT'?'':v
  }
  return fields
}
function studioFilters(){
  const rules=album.studio?.rules||[]
  return [['star','我的收藏'],['loose','未加入个人相册'],['pairs','拍摄组合'],['todo','待整理'],...rules.map((r,i)=>['rule-'+i,'动态 · '+esc(r.title)])]
}
function studioMatch(){
  const rule=album.studio?.rules[Number(photoFilter.split('-')[1])]
  const filed=(photoFilter==='loose'||rule?.loose)?new Set(album.collections.flatMap(c=>c.rows)):null
  const since=Date.now()-(rule?.days||0)*86400000
  return i=>{
    const m=markOf(i),[name,n,date]=album.items[i]
    if(photoFilter==='star') return m.star
    if(photoFilter==='pairs') return album.pairs?.[i]
    if(photoFilter==='loose') return !filed.has(i)
    if(photoFilter==='todo') return m.status!=='已整理'
    if(!rule) return false
    const fmt={RAW:/\.(dng|raw|cr2|arw|nef)$/i,HEIC:/\.hei[cf]$/i,JPEG:/\.jpe?g$/i}
    return (!rule.kind||album.kinds[i]===rule.kind||fmt[rule.kind]?.test?.(name))&&
      (!rule.year||date.startsWith(rule.year))&&(!rule.days||Date.parse(date)>=since)&&
      (!rule.mb||n>=rule.mb*1e6)&&(!rule.camera||album.cameras[i].toLowerCase().includes(rule.camera.toLowerCase()))&&
      (!rule.loose||!filed.has(i))&&(!rule.tags||m.tags?.includes(rule.tags))&&
      (rule.rating===undefined||(rule.rating?(m.rating||0)>=rule.rating:!m.rating))&&
      (rule.star===undefined||!!m.star===rule.star)&&(!rule.color||rule.color===m.color)&&
      (!rule.status||rule.status===(m.status||'待整理'))
  }
}
function marker(i){
  const m=markOf(i)
  return esc((m.star?'♥ ':'')+'★'.repeat(m.rating||0)+(m.color||'')+(album.pairs?.[i]?' 组合 ':''))
}
async function changeStudio(action,extra){
  const source=album
  await draftQueue
  if(album!==source) return
  const r=await studioAction(action,extra)
  if(album!==source) return
  Object.assign(album,{collections:r.collections,studio:r.studio,collectionVersion:r.version})
  state.collectionVersion=r.version
  if(action==='rule') photoFilter='rule-'+(r.studio.rules.length-1)
  if(action==='dropRule'||action==='import') photoFilter=''
  if(action==='import') resetPicked()
  close()
  revision=''
  paint()
}
async function catalogDialog(){
  const r=await studioAction('history')
  showDialog('相册索引与迁移',`<p>包含个人相册、标记、动态规则和草稿，不含原图。请妥善保存路径及备注。</p>
  <div class="studio-form"><label>导出到备份库外的文件夹<input id="catalogDir" placeholder="D:\相册索引"></label>
  ${button('catalogOut','导出索引')}
  <label>选择自动快照或粘贴索引完整路径<input id="catalogFile" list="histories" placeholder=".catalog.gz"></label>
  <datalist id="histories">${r.files.map(f=>`<option value="${esc(f)}"></option>`).join('')}</datalist>
  ${button('catalogIn','导入并合并')}</div>
  <p class="sub">保留最近 20 次变更前的快照。导入会另建同名相册，恢复对应标记和草稿。请仅使用可信索引。</p>
  <div id="savedFile" class="photo-path"></div>`)
}
async function comparePhotos(){
  const rows=[...picked],id=album.id
  if(![2,4].includes(rows.length)||rows.some(i=>album.kinds[i]!=='照片')) throw Error('请勾选两张或四张照片。')
  showDialog('同步对比',`<div class="actions">${button('compareFit','适应窗口')}${button('compareOne','100%')}<small>滚轮缩放，拖动平移。勾选要保留的照片。</small></div>
    <div id="comparePhotos">${rows.map(i=>`<div><div class="compareBox">正在读取…</div><label><input type="checkbox" data-pick="${i}" checked> ${esc(album.items[i][0].split('/').pop())}</label></div>`).join('')}</div>`)
  const board=$('#comparePhotos')
  let scale=1,native=false,x=0,y=0,start
  const draw=()=>board.querySelectorAll('img').forEach(img=>{
    const box=img.parentElement
    const ratio=scale*(native?1:Math.min(1,box.clientWidth/img.naturalWidth,box.clientHeight/img.naturalHeight))
    img.style.width=img.naturalWidth*ratio+'px'
    img.style.transform=`translate(calc(-50% + ${x}px),calc(-50% + ${y}px))`
  })
  $('[data-act=compareFit]').onclick=()=>{native=false;scale=1;x=y=0;draw()}
  $('[data-act=compareOne]').onclick=()=>{native=true;scale=1;x=y=0;draw()}
  board.onwheel=e=>{e.preventDefault();scale=Math.max(.25,Math.min(32,scale*(e.deltaY<0?1.3:1/1.3)));draw()}
  board.onpointerdown=e=>{if(e.target.closest('.compareBox')){board.setPointerCapture(e.pointerId);start=[e.clientX-x,e.clientY-y]}}
  board.onpointermove=e=>{if(start){x=e.clientX-start[0];y=e.clientY-start[1];draw()}}
  board.onlostpointercapture=()=>{start=null}
  for(const [n,box] of [...board.querySelectorAll('.compareBox')].entries()){
    if(!board.isConnected) return
    try{
      const img=new Image()
      img.draggable=false
      img.src=URL.createObjectURL(await call('detailImage',{index:rows[n],id}))
      try{await img.decode()}finally{URL.revokeObjectURL(img.src)}
      box.replaceChildren(img)
      draw()
    }catch(e){box.textContent=e.message}
  }
}
async function studioHandle(act){
  switch(act){
    case 'draftLoad':
      resetPicked()
      album.studio.draft.forEach(i=>setPicked(i,true))
      return selectionBar()
    case 'markEditor': return editor()
    case 'ruleEditor': return editor(true)
    case 'markSave': return changeStudio('mark',{fields:readEditor(false),selection:encodedPicks()})
    case 'ruleSave': return changeStudio('rule',{fields:readEditor(true)})
    case 'dropRule': return changeStudio('dropRule',{index:Number(photoFilter.slice(5))})
    case 'catalog': return catalogDialog()
    case 'catalogOut': {
      const out=$('#savedFile')
      out.textContent=(await studioAction('share',{folder:$('#catalogDir').value.trim()})).file
      return
    }
    case 'catalogIn': return changeStudio('import',{file:$('#catalogFile').value.trim()})
    case 'comparePhotos':return comparePhotos()
  }
}
