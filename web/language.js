'use strict'
// Translate UI strings only. File rows, paths, user inputs and report bodies stay verbatim.
const enLabels={
 '媒体健康检查':'Media health','媒体健康与后台任务':'Media health and background jobs',
 '快速检查':'Quick check','深度检查':'Deep check','查看后台任务':'View background job',
 '继续补齐预览':'Fill missing previews','只补视频封面':'Video covers only',
 '本地图库':'Local library','图库工具':'Library tools','新建动态相册':'New smart album','索引与迁移':'Catalog & transfer',
 '分页快览':'Quick pages','预览与缓存':'Preview cache','查找相似照片':'Find similar photos','读取拍摄时间':'Read capture dates',
 '本地智能相册':'Local AI','照片墙':'Grid','时间线':'Timeline','详细':'Details','查看已选':'Review picks',
 '跳至日期':'Jump to date','选择当天':'Select day','取消当天':'Deselect day','切换分页':'Use pages','连续滚动':'Use timeline',
 '媒体预览':'Media viewer','自动播放':'Slideshow','播放或暂停':'Play / pause','专注查看':'Focus mode','详情':'Info',
 '原大 / 适应':'Actual size / fit','适应':'Fit','勾选此项':'Select','已勾选':'Selected','选择日期':'Pick date',
 '全部媒体':'All media','仅照片':'Only photos','仅视频':'Only videos','我的收藏':'Favorites','收藏':'Favorites',
 '全部月份':'All months','最新在前':'Newest first','最早在前':'Oldest first','最大在前':'Largest first',
 '照片信息':'Photo info','视频信息':'Video info','查看本地分析详情':'Local analysis','副本与保护目标':'Copies & protection',
 '切换文件':'Change item','幻灯片间隔':'Slide interval','勾选或取消':'Toggle selection','空格':'Space',
 '扫描方式':'Scan method','标准扫描':'Standard scan','快速增量 · 近期新增':'Quick import · recent additions',
 '深度核验':'Deep verification','智能选择':'Adaptive scan','当前模式需要扫描完整目录。':'This mode requires a full scan.',
 '智能选择按上次扫描耗时和文件数选择标准或快速。快速增量只查近期媒体新路径，请定期标准扫描。':'Adaptive mode uses the last scan time and file count. Quick import only checks recent media at new paths. Run a standard scan periodically.',
 '仅导入近期媒体库中的新增原件，可能遗漏隐藏、未收录及配套文件。请定期标准扫描。':'Only recent additions are imported. Run a standard scan periodically for hidden, unindexed and companion files.',
 '选中预览中的目标':'Select previewed drives','确认增量同步':'Confirm incremental sync','查看差异':'View changes',
 '上一次的原图预览 · 确认后将处理预览中的所有页。':'Last preview. Confirming applies all pages.',
 '下次预览时重新校验来源和目标原图':'Verify source and destination files again on the next preview',
 '确认后才会移入回收区。逐个核对文件可能较久，手机和未选目录不受影响。':'Review before moving extra copies. File checks may take time. Your phone and unselected folders are unaffected.',
 '全部批次':'All batches','查找批次':'Search batches','仅记录摘要':'Recorded only','当前原图':'Current files','旧版归档':'Legacy archives','已回读或核对原件':'Verified batches',
 '清空筛选':'Clear filters','没有匹配的批次':'No matching batches','换个日期或批次名试试。':'Try a different date or batch name.',
 '批次按写入时间排列。被替换或移出的文件可在回收区查找。':'Batches in write order. Replaced and removed versions can be found in the recycle bin.',
 '备份与设备':'Backups & devices','照片与视频':'Photos & videos','资料库管理':'Library','快速前往':'Quick jump','页面':'Page',
 '上次成功备份':'Last successful backup','更改位置':'Change location','当前来源':'Current source','选择目标盘':'Choose destinations',
 '原图同步':'Files','安全巡检':'Inspection','全部工具':'All tools','核对原手机':'Check phone','选择要恢复的文件':'Review files','确认清单前只读':'Read-only until confirmed',
 '核对已选目录':'Review folders','移出选择':'Deselect','查看已选':'Review picks','切换文件':'Switch files','勾选或取消':'Toggle selection','原大 / 适应':'Native / Fit',
 '本阶段平均速度':'Stage average speed','照片信息':'Photo info','视频信息':'Video info',
 '图库工具':'Gallery tools','当前备份库':'Current library','已收录文件':'Indexed files','文件大小':'File size','统计不含旧版 TAR 归档。':'Excludes legacy TAR archives.',
 '按目录名查找':'Search by folder name','没有匹配的文件':'No matching files','试试部分文件名，或从回收区查找移出的版本。':'Try a shorter name or check the recycle bin.',
 '原图增量同步':'Incremental file sync','仅手动执行':'Manual only','检查与修复':'Check & repair','多盘同步与副本':'Multi-drive sync & copies',
 '没有匹配的工具':'No matching tools','请尝试其他关键词。':'Try another search.','查看全部工具':'Show all tools',
 '按路径、大小和修改时间估算，未重新校验内容。':'Estimate based on path, size and modified time. Contents have not been rechecked.',
 '当前为本地统计':'Local statistics','当前备份含历史保留项，重复量来自本地索引。':'Includes retained files. Duplicate sizes are based on the local index.',
 '所选目录暂无文件':'The selected folders are empty','连接手机并刷新统计后可查看所选目录的备份覆盖率。':'Connect the phone and refresh for a coverage estimate.',
 '本地智能相册':'Smart albums','多盘同步中心':'Multi-drive sync','冗余报告':'Redundancy report','相册整理':'Album organization',
 '查找首页':'Search','相册':'Album','检查结果':'Check results','查看恢复结果':'View restore results','上次恢复':'Last restore',
 '返回相册详情':'Back to album details','查看备份预览':'View backup preview',
 '已保留本次预览，重新扫描将更新清单。':'Preview saved. Scanning again will update the list.',
 '设备兼容性':'Device compatibility','设备方案':'Device profiles','管理方案':'Manage profiles','检查媒体遗漏':'Check coverage','选择保存位置':'Choose destination','重新检测':'Check again',
 '恢复到手机':'Restore to phone','检查手机':'Check phone','重新检查':'Check again','核对恢复清单':'Review restore','确认恢复到原手机':'Restore to the original phone',
 '手机相册':'Phone albums','手机相册同步中心':'Phone album sync','读取手机相册':'Scan phone albums',
 '刷新本地':'Refresh local index','预览选中相册':'Preview selected albums','手机收藏':'Phone favorites',
 '系统相册':'System albums','其他应用':'Other apps','全部媒体':'All media','查看备份':'Browse backup',
 '返回手机相册':'Back to phone albums','按名称或路径搜索':'Search by name or path',
 '添加照片和视频':'Add photos and videos','确认加入':'Confirm additions','返回相册':'Back to album',
 '勾选后点「确认加入」。已在相册中的项目会自动隐藏。':'Select items and confirm. Existing album items are hidden.',
 '我的相册':'My albums','全部原件':'All originals','新建相册':'New album','创建相册':'Create album',
 '重命名':'Rename','重命名相册':'Rename album','删除相册':'Delete album','确认删除':'Confirm deletion',
 '选本页':'Select page','清空选择':'Clear selection','用已选项新建':'Create from selection','加入相册':'Add to album',
 '从相册移出':'Remove from album','确认移出':'Confirm removal','检查引用':'Review references','移除引用':'Remove reference',
 '勾选此项':'Select item','已勾选':'Selected','适应窗口':'Fit','滚轮或双击缩放，拖动查看细节':'Scroll or double-click to zoom. Drag to pan.',
 '导出整个相册':'Export entire album','选择相册导出位置':'Choose export location','预览导出':'Preview export',
 '保留手机目录结构':'Keep phone folders','确认导出整个相册':'Confirm album export','导出相册':'Export album',
 '点击放大，按住 Shift 勾选连续多项。加入相册只记录引用。':'Click to zoom. Shift-click checkboxes for a range. Albums use references.',
 '仅修改本机相册索引，备份原件和已导出的文件不受影响。':'Only the local album index changes. Originals and earlier exports stay intact.',
 '永久清理回收区':'Permanently delete selected files','确认永久删除':'Delete permanently',
 '大批量移除，请核实手机目录均可访问。我已核对清单。':'Large removal. I checked that the phone folders are accessible and reviewed the list.',
 '以下原图直接移动或改名，旧路径不再保留，无需移入回收区。':'These files will be moved or renamed directly. Their old paths will no longer exist.',
 '手机上已没有下列文件，电脑副本将继续保留。':'These files are missing on your phone. Their local copies will be retained.',
 '两端都找不到的文件，确认后仅移除备份记录':'Missing on both devices. Confirmation removes only the index entries.',
 '源和目标在同一物理硬盘，无法防范整盘故障。':'Both copies are on the same physical disk. Neither is protected against drive failure.',
 '无法确认物理硬盘，请核对目标盘。':'Unable to identify physical disks. Check the destination.',
 '校验完成后切换到目标位置并关闭自动备份':'Switch to the destination after verification and disable automatic backup',
 '复制并校验':'Copy and verify','核对迁移与副本':'Review migration','逐项变更预览':'Review all changes',
 '忘记密码无法恢复。仅使用独立长密码，建议在另一块盘上保存副本。':'A lost passphrase cannot be reset. Use a unique passphrase and a separate drive.',
 '所有模式按原字节备份。仅逐文件核对会在扫描时重新计算未变更文件的摘要。':'Every mode preserves original bytes. Only full comparison also checks the contents of unchanged files.',
 '扫描时也逐个核验已有文件，能发现大小和时间相同的内容变化。大型相册会明显更慢。':'Compare the phone and local files even when size and time match. This takes longer.',
 '回读新写入的原图并比对 SHA-256，平衡速度与可靠性。':'Read back newly written files and compare SHA-256 checksums.',
 '保存原图时计算 SHA-256，之后可在备份工具中手动回读。':'Calculate checksums while writing. Verify later in Tools.',
 '写入时计算摘要':'Hash while writing','使用此位置':'Use this location','刷新磁盘':'Refresh drives','选择电脑备份位置':'Choose destination',
 '备份盘存在风险记录，建议先检查硬盘健康。':'Storage risk detected. Check the drive before continuing.',
 '校验成功后将关闭助手并启动安装程序。':'The app will close and launch the installer after verification.',
 '校验后打开下载目录。解压到新文件夹，保留原有配置。':'The download folder opens after verification. Extract to a new folder and keep your settings.',
 '无线设备':'Wireless device','无线连接':'Wireless debugging','配对':'Pair','连接 Wi-Fi':'Connect via Wi-Fi','切回 USB':'Switch to USB',
 '加密副本':'Encrypted copy','管理加密副本':'Encrypted copies','读取目录':'Open folder','创建加密快照':'Save snapshot',
 '核验快照':'Verify snapshot','解密另存':'Decrypt to new folder','本地、移动硬盘和已映射 NAS':'Local, removable and mapped drives',
 '相册备份':'Backup','菜单':'Menu','设备与备份':'Device & backup','本地资料库':'Library','管理':'Manage',
 '备份概览':'Overview','手机管理':'Devices','照片浏览':'Gallery','统计中心':'Statistics','备份记录':'History',
 '查找与恢复':'Find & restore','备份工具':'Tools','设置中心':'Settings','使用帮助':'Help','手机已连接':'Connected',
 '未连接手机':'Disconnected','正在检测':'Checking','等待手机授权':'Waiting for approval','ADB 待配置':'Set up ADB',
 '等待连接手机':'Waiting for phone','配置手机连接':'Set up your phone','连接手机开始备份':'Connect a phone',
 '准备增量备份':'Ready for incremental backup','准备首次备份':'Ready for your first backup','准备镜像备份':'Ready to mirror',
 '先扫描手机，确认文件变化、传输量和预计耗时。':'Scan your phone to review changes, transfer size and estimated time.',
 '请连接 USB 数据线，解锁手机并允许 USB 调试。':'Connect via USB, unlock the phone and allow USB debugging.',
 '先配置 ADB 并连接手机，即可将原图和视频备份到电脑。':'Set up ADB and connect your phone to back up original photos and videos.',
 '扫描手机':'Scan phone','选择目录':'Choose folders','备份设置':'Backup settings','原图备份':'Original files',
 '完整性校验':'Verification','写入后回读校验':'Read back after writing','逐文件核对手机原件':'Compare with phone',
 '自动备份与提醒':'Automatic backup & reminders','可单独开启备份提醒':'Reminders are optional',
 '已关闭':'Off','已开启':'On','备份模式':'Backup mode','当前备份':'Current files','回收区':'Recycle bin',
 '只增不删':'Keep deleted files','镜像模式':'Mirror','传输新增和修改项，保留手机已删的原图。':'Copy new and changed files. Keep local copies after deletion on the phone.',
 '同步所选目录，多余副本移入回收区。':'Sync selected folders. Review before moving extra copies to the recycle bin.',
 '原图按手机目录保存，可直接打开。同名文件更新前，旧版本移入回收区。':'Originals keep their folder structure. Previous versions move to the recycle bin.',
 '最近备份':'Recent backups','全部记录':'All backups','暂无备份记录':'No backups yet',
 '完成首次备份后，这里会显示已保存原图的批次。':'Your backups will appear here.',
 '管理外观、窗口和备份偏好。':'Manage appearance, windows and backup preferences.',
 '外观与窗口':'Appearance & windows','界面主题':'Theme','所选主题会保存在本机。':'Saved on this computer.',
 '跟随系统':'System','浅色':'Light','深色':'Dark','优先使用 WebView2 原生窗口':'Prefer the native WebView2 window',
 '下次启动时生效。原生窗口不可用时改用默认浏览器。':'Applies next launch. Falls back to the default browser.',
 '退出助手':'Exit Backup','重新连接':'Reconnect','确认退出':'Confirm exit','核对计划':'Review schedules',
 '关闭窗口后继续在系统托盘运行':'Keep running in the system tray','常用设置':'Preferences',
 '备份策略':'Backup policy','管理手机、排除规则和巡检。':'Devices, exclusions and scheduled checks.',
 '自动备份':'Automatic backup','计划与提醒':'Schedule','传输与通知':'Speed & notifications','设置':'Settings',
 '首次备份':'First backup','重新查看三步引导。':'Review setup in three steps.','查看引导':'Setup guide',
 '启动时通过 GitHub 检查更新':'Check GitHub for updates at startup','检查更新':'Check for updates','导出诊断报告':'Export diagnostics',
 '仅在本地导出系统版本、连接状态和任务计数，不含路径、序列号或日志正文。':'Local export only. Includes OS, connection state and task counts. No paths, serials or log messages.',
 '备份策略与手机方案':'Device profiles','管理策略':'Policies','排除规则':'Exclusions','导入策略':'Import policy','导出策略':'Export policy',
 '设备方案':'Device profiles','定期巡检':'Scheduled audit','保存周期':'Save schedule','保存规则':'Save rules','预览排除项':'Preview exclusions',
 '保存当前手机':'Save phone','保存设置':'Save','USB 设备':'USB device','重新检测':'Refresh','恢复连接':'Resume',
 '连接指南':'Connection guide','配置连接':'Set up','开始引导':'Get started','跳过':'Skip','下一步':'Next','上一步':'Back',
 '第一次备份？从连接手机到核对清单，只需三步。':'First backup? Get started in three steps.',
 '首次备份预览':'First backup preview','增量备份预览':'Incremental preview','镜像备份预览':'Mirror preview',
 '断点续传预览':'Resume preview','等待确认':'Review required','已是最新':'Up to date','开始首次备份':'Start backup',
 '开始增量备份':'Start backup','开始镜像备份':'Start mirror','核对镜像变更':'Review mirror changes','确认变更并执行镜像':'Confirm and mirror',
 '继续备份':'Resume backup','重新扫描':'Rescan','暂停备份':'Pause','停止任务':'Stop','USB 待传数据':'Transfer size',
 '新增文件':'New','修改文件':'Changed','已跳过':'Skipped','预计耗时':'Estimated time','更改位置':'Change location',
 '文件与目录变更':'Changes','查看全部变更':'Review all','查看明细':'Details','查看目录明细':'Folder details',
 '仅本次备份成功后倒计时 120 秒关机':'Shut down 120 seconds after this backup succeeds',
 '取消关机':'Cancel shutdown','本地相册':'Gallery','刷新':'Refresh','照片':'Photos','视频':'Videos',
 '查找相似照片':'Find similar photos','读取拍摄时间':'Read capture dates','打开目录':'Open folder',
 '全部媒体':'All media','仅照片':'Photos','仅视频':'Videos','全部月份':'All months','最新在前':'Newest',
 '最早在前':'Oldest','最大在前':'Largest','查看分组':'View groups','上一张':'Previous','下一张':'Next',
 '照片预览':'Photo preview','视频预览':'Video preview','EXIF 与图片信息':'EXIF & details',
 '副本与历史版本':'Copies & history','灾难恢复中心':'Recovery center','多硬盘备份与迁移':'Copy or migrate',
 '历史版本与回收区':'Versions and recycle bin','选择目标':'Choose target','历史版本':'Versions',
 '备份维护':'Maintenance','硬盘健康':'Drive health','校验所有备份':'Verify all backups','全部校验':'Verify all',
 '媒体遗漏检查':'Missing folders','扫描遗漏':'Scan folders','整理相册':'Organize','空间释放助手':'Free space',
 '检查空间':'Check space','重复文件检查':'Duplicates','检查重复文件':'Find duplicates','恢复照片与视频':'Restore media',
 '进入查找':'Search','原图与元数据':'Originals and metadata','传输与计划':'Transfer & schedule',
 '照片传输测速':'Transfer speed','开始测速':'Test speed','任务日志':'Task log','查看日志':'Show log',
 '取消':'Cancel','关闭':'Close','打开':'Open','更改':'Change','查看':'View','应用':'Apply','完成':'Done','返回':'Back',
 '连接帮助':'Connection help','选择手机目录':'Choose phone folders','选择保存位置':'Select destination',
 '确认执行':'Confirm','开始核验':'Check files','检查更新…':'Checking…','发现新版本':'Update available',
 '已是最新版本':'Up to date','下载并安装':'Download and install','下载便携包':'Download verified ZIP',
 '重试':'Retry','确认':'Confirm','保存':'Save','搜索':'Search','上一级':'Up','下一页':'Next','上一页':'Previous',
 '删除':'Delete','校验':'Verify','还原':'Restore','选择':'Select','更多':'More','暂停连接':'Pause connection'
}
let englishObserver
function setLanguage(language) {
  if(language!=='en'||englishObserver) return
  document.documentElement.lang='en'
  document.title='Backup for Android'
  function translate(node){
    if(node.nodeType===3){
      const t=node.data.trim()
      if(!t||!node.parentElement||node.parentElement.closest('pre,textarea,.photo-path,.end-path,.end-info strong,.chosen-albums .grow,.quick-roots button,.album-name,.photo-grid,.folderRow,.path-pair,#detailRows,#libRows,#exif,.entry .grow,option:not([value])')) return
      const match=enLabels[t]||t
        .replace(/^显示疑似占位文件（([\d,]+)）$/,'Show possible placeholders ($1)')
        .replace(/^智能选择 · 本次使用快速增量$/,'Adaptive · Quick import used')
        .replace(/^智能选择 · 本次使用标准扫描$/,'Adaptive · Standard scan used')
        .replace(/^本次使用快速增量$/,'Quick import used')
        .replace(/^本次使用标准扫描$/,'Standard scan used')
        .replace(/^本次使用深度核验 · 按内容比对手机与电脑原件$/,'Deep verification · Compared original contents')
        .replace(/^即将永久删除 (\d+) 个回收区文件，不经过 Windows 回收站。请先核对路径和版本。$/,'Permanently delete $1 selected files? Windows Recycle Bin will be bypassed. Review each path and version.')
        .replace(/^([\d,]+) 个文件将按原目录移入回收区。仅清理已空的目录，手机上的文件不会被删除。$/,'Move $1 files to the backup recycle bin. Only empty folders are removed. Phone files stay intact.')
        .replace(/^回收区位于 (.*)，不会自动清空。$/,'Recycle bin (no automatic cleanup) · $1')
        .replace(/^预计已覆盖 ([\d,]+) \/ ([\d,]+) 个文件$/,'Estimated coverage · $1 / $2 files')
        .replace(/^全库 · ([\d,]+) 张照片 · ([\d,]+) 个视频$/,'Library · $1 photos · $2 videos')
        .replace(/^手机目录 · (\d+) 个$/,'Phone folders · $1').replace(/^保存位置 · /,'Destination · ')
      if(typeof match==='string'&&match!==t) node.data=node.data.replace(t,match)
    }else if(node.nodeType===1){
      for(const child of node.childNodes) translate(child)
    }
  }
  translate(document.body)
  englishObserver=new MutationObserver(records=>{
    for(const r of records){
      if(r.type==='characterData') translate(r.target)
      else for(const node of r.addedNodes) translate(node)
    }
  })
  englishObserver.observe(document.body,{characterData:true,childList:true,subtree:true})
}
