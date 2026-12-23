'use strict'
const sourceName=p=>p==='.'?'内部存储根目录 · 仅散落媒体':p
function connectionFeatures(){
  const p=state.phone,c=p.features
  if(!c||state.connection!=='online')return ''
  const warning=!c.storage||(!c.scan&&!c.stat)||(!c.cat&&!(c.tar&&c.hash&&c.seek))
  const rows=[
    ['目录扫描',c.scan?'高速扫描':c.stat?'兼容扫描':'不可用',c.scan],
    ['原图传输',c.tar?'TAR 分包':c.cat?'逐文件读取':'不可用',c.tar],
    ['原件校验',c.hash?'手机 SHA-256':c.cat?'电脑重读原件':'不可用',c.hash],
    ['断点续传',c.seek?'按偏移读取':c.cat?'重读并跳过':'不可用',c.seek],
    ['系统媒体库',c.media?'读取时验证权限':'仅文件夹',c.media],
    ['无线调试',state.wireless?'已连接':p.sdk>=30?'可尝试配对':'建议 USB',state.wireless||p.sdk>=30]
  ]
  return `<section class="panel"><div class="headline"><h2>设备兼容性</h2>${button('recheckDevice','重新检测','link','refresh',disabled())}</div>
    <div class="cap-list">${rows.map(([label,value,fast])=>`<div><small>${label}</small><b class="${fast?'':'alternate'}">${value}</b></div>`).join('')}</div>
    ${warning?'<p class="alert error">无法安全传输，请检查手机解锁状态、存储权限和系统命令。暂不执行备份。</p>':
    !c.tar||!c.scan||!c.hash||!c.seek?'<p class="alert warning">已启用兼容处理。原件复查或断点恢复可能需要重新读取文件，耗时会增加。</p>':''}
    <p class="sub">检测范围为当前手机的共享存储。系统收藏及无线连接以实际授权结果为准。</p></section>`
}
function deviceCenter(){
  const s=state
  return `<section class="panel"><div class="headline"><h2>设备方案</h2>${button('policyPanel','管理方案','secondary','phone',disabled())}</div>
    <p class="sub">每部手机可单独保存目录、磁盘和自动备份设置。当前保存位置为 ${esc(s.destination)}</p>
    ${s.autoNote?`<p class="sub">${esc(s.autoNote)}</p>`:''}
    ${s.profiles.map((p,i)=>profileLine(p,i)).join('')}
    <div class="actions">${button('destination','选择保存位置','secondary','drive',disabled())}
    ${button('autoSettings','自动备份设置','secondary','clock',disabled())}
    ${button('omissions','检查媒体遗漏','link','search',s.connection==='online'?disabled():'disabled')}
    ${s.omissions?button('omissionReport','查看扫描结果','link','',disabled()):''}</div></section>`
}
function profileLine(p,i,manage=false){
  return `<div class="entry"><div class="grow"><b>${esc(p.name)}</b> · ${p.connected?'已连接':'未连接'}
    <p>${esc(p.path)}</p><small>${p.follow?'重连自动载入':'手动应用'} · ${p.automatic?'自动备份已授权':'不自动备份'}</small></div>
    ${button('usePhone','应用','secondary','',`data-i="${i}" ${p.connected?disabled():'disabled'}`)}
    ${manage&&p.automatic?button('disableProfile','停用自动备份','secondary','',`data-i="${i}"`):''}
    ${manage?button('forgetPhone','移除方案','link','',`data-i="${i}"`):''}</div>`
}
function profileControls(){
  const active=state.profiles.find(p=>p.connected)
  return `<h3>设备方案</h3><p class="sub">先为当前手机选择独立目录，再保存方案。重连载入默认关闭。已开启自动备份的方案在载入后可能立即执行。</p>
   <div class="pc-summary">${esc(state.destination)}<br>${state.roots.length} 个备份范围 · ${state.mode==='mirror'?'镜像':'只增不删'} · ${state.automatic?'自动备份已开启':'自动备份已关闭'}</div>
   <label class="pick"><input type="checkbox" id="followPhone" ${active?.follow?'checked':''}>重连这部手机时自动载入方案和已授权计划</label>
   <div class="searchbar"><input id="phoneName" maxlength="40" placeholder="设备名称" value="${esc((active?.name||state.phone.model||'').slice(0,40))}">
     ${button('savePhone','保存当前手机','secondary','',state.connection==='online'?'':'disabled')}</div>
   ${state.profiles.map((p,i)=>profileLine(p,i,true)).join('')}`
}
function suggestedFolder(){
  if(comparing||!state.phone.suggested||state.connection!=='online')return ''
  return `<p class="sub">建议独立文件夹 ${button('suggestPhone',esc(state.phone.suggested),'link','folder')}</p>`
}
