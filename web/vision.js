'use strict'
// Only user-initiated actions reach the local index. Reports are scoped to one scan.
const visionLabels={quality:'质量评估',semantic:'中文图文检索',ocr:'图片文字识别',people:'人物分组与眼部检测'}
let aiResult=null
const visionCall=(action,params={})=>call('vision',{action,id:album.id,...params})
const aiFlag=i=>aiResult?.flags[i]?.length?' · '+esc(aiResult.flags[i].join(' / ')):''
const aiSummary=()=>aiResult?`<div class="alert"><span class="grow">${esc(aiResult.title)} · ${num(aiResult.rows.length)} 项，按分析结果排序</span>${button('aiReset','退出结果','link')}</div>`:''
const aiNameList=names=>Object.entries(names).map(([k,v])=>[k,esc(v)])
function aiOptions(){
  return {enabled:$('#aiEnabled').checked,threads:+$('#aiThreads').value,gpu:$('#aiGpu').checked,slow:$('#aiSlow').checked}
}
async function visionPanel(search){
  const src=album
  const {settings:s,models,names,counts}=await visionCall('status')
  if(src!==album||view!=='gallery')return
  const checkbox=(id,text,on)=>`<label class="label"><input type="checkbox" id="${id}" ${on?'checked':''}>${text}</label>`
  showDialog('本地智能相册',`<section id="visionPanel">
    <p class="sub">只在你启动任务后分析备份照片。识别结果可能有误，供人工筛选。不会删除或修改文件。</p>
    <div class="actions">${checkbox('aiEnabled','启用本地分析',s.enabled)}
     ${selectList('aiThreads','线程数',[1,2,4,8].map(n=>[String(n),n+' 线程']),String(s.threads))}
     ${checkbox('aiGpu','DirectML 加速',s.gpu)}${checkbox('aiSlow','降低占用',s.slow)}${button('aiSave','保存设置','primary')}</div>
    <p class="sub">DirectML 用于图文检索和 OCR。低占用模式每张间隔 200 毫秒。索引包括人脸特征、名称和文字，明文保存在 .local/vision。停用后保留索引。</p>
    ${s.enabled?`<h3>分析项目</h3>
    ${Object.entries(visionLabels).map(([key,v],i)=>{
      const m=models[key],ok=!m||m.ready
      return `<div class="entry"><label class="grow"><input type="checkbox" data-ai="${key}" ${ok?'':'disabled'} ${!i?'checked':''}> ${v}<br><small>已索引 ${num(counts[i])} 个内容 · ${m?size(m.size):'内置'}</small></label>
        ${m?button(ok?'aiRemove':'aiInstall',ok?'移除模型':'下载模型',ok?'link':'secondary','','data-i="'+i+'"'):''}</div>`
    }).join('')}
    <small>下载时会访问 Hugging Face、GitHub 或 PyPI，仅请求模型文件。模型独立于本机索引。请仅分析有权处理的照片。</small>
    <div class="actions space">${button('aiRun',picked.size?'分析勾选项（'+num(picked.size)+'）':'分析图库照片','primary')}<small>可暂停，重新运行会跳过已完成项。</small></div>
    <h3>查找与选片</h3>
    <div class="studio-form">${selectList('aiMode','查找方式',[['semantic','自然语言 · 前 100 项'],['ocr','图片中的文字'],['people','包含人物'],['quality','按质量评分'],['issues','疑似模糊、曝光或闭眼问题'],['ranked','相似组内排名'],['best','相似组优选']],models.semantic.ready?'semantic':'quality')}
    <input id="aiText" maxlength="180" placeholder="例如，傍晚的海边或截图文字"></div>
    ${Object.keys(names).length?`<details><summary>同时包含的人物 · ${num(Object.keys(names).length)} 组</summary><div class="people">${aiNameList(names).map(([k,v])=>checkbox('person'+k,v,false)).join('')}</div></details>`:''}
    <p class="sub">相似组优选需先运行「查找相似照片」。人物按从左到右排列，可在大图的分析详情中命名和纠错。疑似闭眼表示未检测到睁眼特征，也可能受姿势、眼镜影响。</p>
    <div class="actions">${button('aiFind','查看匹配照片','primary')}</div>`:'<p>开启后可分别下载模型，单独选择分析项目。</p>'}
    ${button('aiForget','清空当前图库的分析索引','link')}</section>`)
  if(search&&$('#aiMode')){
    $('#aiMode').value=search.mode
    $('#aiText').value=search.text
    for(const id of search.persons){
      const person=document.getElementById('person'+id)
      if(person){person.checked=true;person.closest('details').open=true}
    }
    $('#aiText').focus()
  }
}
async function aiDetail(index){
  const section=$('#aiImage')
  const {quality:q,words,faces,names}=await visionCall('details',{index})
  if(!section?.isConnected)return
  section.innerHTML=`<p>${q?'质量评分 '+q.score+' / 100　'+esc(q.flags.join(' · ')):'暂无质量评分'}</p>
    ${words?`<p class="photo-path">${esc(words)}</p>`:''}
    ${faces.map(([id,pid,box,suspect],j)=>`<div class="aiPerson" data-index="${index}" data-face="${id}">
     <b>从左第 ${j+1} 人 · ${esc(names[pid])} ${suspect?' · 疑似闭眼':''}</b>
     <div class="actions"><input maxlength="50" placeholder="输入整组人物名称" id="name${id}">
     ${button('aiRename','整组命名','secondary','','data-i="'+id+'"')}
     ${selectList('move'+id,'更正人物',[['0','单独建组'],...aiNameList(names)],String(pid))}
     ${button('aiMove','更正此人','secondary','','data-i="'+id+'"')}</div></div>`).join('')}`
}
async function aiHandle(act,i){
  const model=Object.keys(visionLabels)[i]
  if(act==='aiPanel')return visionPanel()
  if(act==='aiReset')return leaveAnalysis()
  if(act==='aiDetail')return aiDetail(i)
  if(act==='aiRename'||act==='aiMove'){
    const index=+$('#name'+i).closest('.aiPerson').dataset.index
    await visionCall(act==='aiRename'?'rename':'move',{face:i,index,name:$('#name'+i).value,target:+$('#move'+i).value})
    if($('#name'+i)?.closest('.aiPerson')?.dataset.index===String(index))return aiDetail(index)
    return
  }
  if(act==='aiSave'){
    const options=aiOptions()
    await visionCall('save',options)
    if(!options.enabled){aiResult=null;revision='';paint()}
    return visionPanel()
  }
  if(act==='aiForget'||act==='aiRemove'){
    const clear=act==='aiForget'
    return showDialog(clear?'清空分析索引':'移除'+visionLabels[model],`<p>${clear?'当前图库的识别文字、人物、手动命名和特征都会清空。其他图库与原件保留。':'所有图库共用此模型，移除后需重新下载。已生成的索引会保留。'}</p>
    ${button('dialogUp','取消')}${button(clear?'aiClear':'aiDelete','确认','danger','','data-i="'+i+'"')}`,'#visionPanel')
  }
  if(act==='aiClear'||act==='aiDelete'){
    await visionCall(act==='aiClear'?'clear':'remove',{model})
    dialogTrail=[]
    aiResult=null;revision='';paint()
    return visionPanel()
  }
  if(act==='aiInstall'||act==='aiRun'){
    const id=album.id
    if(!$('#aiEnabled').checked)throw Error('请先启用本地分析。')
    await visionCall('save',aiOptions())
    const features=[...document.querySelectorAll('[data-ai]:checked')].map(el=>el.dataset.ai)
    if(act==='aiRun'&&!features.length)throw Error('请至少选择一个分析项目。')
    const selection=picked.size?encodedPicks():undefined
    close()
    aiResult=null
    return start(act==='aiRun'?'aiRun':'aiDownload',{id,model,features,selection})
  }
  if(act==='aiFind'){
    const src=album,btn=$('[data-act=aiFind]'),mode=$('#aiMode').value
    if(['best','ranked'].includes(mode)&&!album.analyzed)throw Error('请先在图库运行「查找相似照片」。')
    const title=$('#aiMode').selectedOptions[0].textContent
    const persons=[...document.querySelectorAll('.people input:checked')].map(el=>+el.id.slice(6))
    btn.disabled=true
    btn.textContent='查找中…'
    try{
      const search={text:$('#aiText').value,mode,persons}
      const r=await visionCall('search',search)
      if(!btn.isConnected||!$('dialog').open||src!==album)return
      if(!r.rows.length)return toast('没有匹配结果。请检查是否分析过对应项目，或调整搜索条件。')
      if(!aiResult)resultOrigin=galleryOrigin()
      mobileScope=''
      aiResult={...r,title,search,rank:new Map(r.rows.map((i,k)=>[i,k]))}
      collectionId=addingId=photoQ=photoFilter=photoMonth=''
      photoStart=0
      revision=''
      close()
      paint()
    }finally{btn.disabled=false;btn.textContent='查看匹配照片'}
  }
}
