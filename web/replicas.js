'use strict'
let replicaData
const checkedDrives=()=>Array.from(document.querySelectorAll('[name=replica]:checked'),e=>e.value)
function replicaSummary(r){
  if(!r)return ''
  return `<section class="panel"><h3>${esc(r.title)}</h3>
   <p>待处理 ${num(r.items.length)} 项 · ${size(r.size)}　跳过 ${num(r.skip)} 项 · 复用校验 ${num(r.reuse)} 项</p>
   ${r.warning?'<p class="alert warning">'+esc(r.warning)+'</p>':''}
   <details><summary>查看差异</summary>${r.items.map(([a,p,n])=>'<p>'+esc(a)+' · '+esc(p)+' · '+size(n)+'</p>').join('')}</details>
   ${!r.warning?button('replicaApply','确认增量同步','primary'):''}</section>`
}
async function replicaAction(act,i){
  let data={}
  if(act==='replicaRegister')data={action:'register',path:$('#replicaPath').value.trim()}
  if(act==='replicaForget')data={action:'forget',key:replicaData.rows[i].id}
  if(act==='replicaPreview'||act==='replicaApply'){
    const r=replicaData.report,apply=act==='replicaApply'
    const keys=apply?r.keys:checkedDrives()
    if(!keys.length)throw Error('请先选择目标盘。')
    const deep=$('#replicaDeep').checked
    close()
    return start('replica',{mode:apply?'apply':'preview',keys,token:apply?r.id:'',deep})
  }
  const d=replicaData=await call('replica',data)
  showDialog('多盘同步中心',`<p class="sub">同一手机的副本组成一组。当前来源 · ${esc(d.source)}</p>
    ${replicaSummary(d.report)}
    ${d.rows.map((m,j)=>`<div class="entry"><label class="grow pick"><input type="checkbox" name="replica" value="${esc(m.id)}" ${m.source||!m.online?'disabled':''}><span>${esc(m.path)}<br><small>${m.source?'当前来源 · ':''}${m.online?num(m.count)+' 项 · '+esc(m.version||'空副本')+(m.pending?' · 待续传':''):'离线或身份不符'}</small></span></label>${m.source?'':button('replicaForget','取消登记','link','',`data-i="${j}"`)}</div>`).join('')}
    <div class="searchbar"><input id="replicaPath" placeholder="目标备份根目录的完整路径"><button class="secondary" data-act="replicaRegister">登记副本</button></div>
    <p class="sub">增量同步只处理当前原图和目录。回收区及旧版归档请使用完整迁移。首次核对已有内容，以后复用记录。完成后重新打开本页查看预览。</p>
    <label class="pick"><input type="checkbox" id="replicaDeep">本次重新校验来源和目标原图</label>
    <div class="actions">${button('replicaPreview','预览增量','primary')}</div>
    <details><summary>来源最近 30 次变更</summary>${d.history.map(e=>`<p>${esc(e.date)} · ${esc(e.kind)} · 新增 ${e.added} · 修改 ${e.changed}</p>`).join('')}</details>`)
}
