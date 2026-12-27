# Backup · 开发指南

[返回项目首页](README.md) · [使用说明](使用说明.md)

## 开发环境

- Python 3.12 或 3.13。核心备份使用标准库。预览使用 Pillow、pi-heif 和 rawpy，DNG 由 LibRaw 解码。分块预览使用 pyvips 和 pyvips-binary。前者通过源码包安装 Python 绑定，后者提供预编译的 Windows 动态库。启动脚本优先使用项目下的 `.venv`，缺少解码器时仍可按原字节备份。
- 真机操作需要 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。放在项目下的 `platform-tools` 目录，或把 `adb.exe` 加入 PATH。
- 前端使用 HTML、CSS、JavaScript 和本地 SVG，无构建步骤，无外部 CDN。默认浏览器需支持原生 dialog。
- Windows x64 源码版可先运行 `python -B build_window.py` 生成 `build/window`。脚本下载固定版本的 WebView2 SDK，校验 SHA-256 后使用系统 .NET Framework 4.x 的 csc.exe 编译。发布构建自动执行此步骤。未编译或缺少 WebView2 运行时会使用浏览器。
- 源码版可双击 **启动备份助手.cmd**。默认目录为用户主目录下的 Pictures/AndroidBackup，源码版检测到旧目录已有索引或计划时保留原路径，首次运行请先选择本机可用的备份目录。不要将备份写到源码树内。

```powershell
python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --no-binary=pyvips -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 -B -m unittest -v
.\.venv\Scripts\python.exe -X utf8 -B app.py
```

Windows x64 打包使用 Python 3.13、Pillow 13.0.0 和 PyInstaller 6.22.3。在干净的虚拟环境内安装依赖后，从项目根目录运行以下命令。分发时请附带项目及运行依赖的许可证和使用说明。

```powershell
python -m pip install --only-binary=:all: --no-binary=pyvips -r requirements.txt PyInstaller==6.22.3
python -X utf8 -B build_release.py --portable-only
```

打包脚本会检查 ZIP 并解压运行自检，覆盖本地网页资源、加密和相册索引。安装 Inno Setup 6 后，去掉 `--portable-only` 可同时构建安装程序。

## 图标与界面

浏览器使用 `web/logo.svg`。修改图标后，在下文的 Edge 测试环境运行 `node build_icon.cjs` 生成多尺寸的 `web/logo.ico`，把两个文件一起提交。Windows 主程序、WebView2 窗口、托盘、通知和安装程序共用这份图标。一般打包无需运行 Node。页面布局、设计参考与测试范围见[界面设计审查](界面设计审查.md)。

## 窗口恢复测试

本机先编译原生窗口，运行 `python -B qa_window.py`。它会强制结束隔离测试实例的窗口和后台，校验重启次数、计划暂停和正常退出。配置下文的 Edge 测试环境后，运行 `python -B qa_lifecycle.py --long`，暂停页面脚本 246 秒，检查后台实测请求间隔、恢复、选片草稿与故障提示。省略 --long 可快速检查。

## 界面设计和回归测试

各页的布局选择和复测重点见 [界面设计审查](界面设计审查.md)。可选的前端测试需要 Pillow、本机 Edge、Node.js 和 playwright-core。运行 `python -B -X utf8 qa_ui.py` 前，请保证 Node.js 能从项目或 NODE_PATH 找到 playwright-core。运行程序本身无需 Node.js。测试使用临时目录、模拟手机和被拦截的系统通知及关机调用。截图写入 `build/ui-review/`。运行 `python -B -X utf8 qa_gallery.py` 可复测本地图库的快速切图、视频资源释放、相册持久化和 5 万条时间线。参阅[图库设计与测量边界](docs/gallery-design.md)。

## 恢复到手机测试

运行 `python -B -X utf8 -m unittest test_phone_restore`，再运行 `python -B -X utf8 qa_return.py`。使用上面的 Edge 测试环境。前者覆盖模拟设备、ADB 分帧和临时目录内的 shell 写入脚本，后者使用模拟目标和真实媒体完成六种窗口宽度的交互测试。两者均无需连接手机。Android 厂商的媒体刷新与文件系统行为需单独在获准的测试机上验证。

## 大图库与重复扫描

- `python -B -X utf8 -m unittest test_performance` 检查目录扫描次数、设备和卷边界、清单内容变更、统计快照、硬链接、相册成员延迟核对，以及跨目录移动的恢复识别。
- `python -B -X utf8 qa_performance.py` 创建 50,000 条模拟索引和另一组含 5,000 个实际小文件的临时图库。模拟手机的无关目录另含同样数量的文件。只测后端任务和清单序列化，递归计数不含根目录浅层读取。不要把毫秒绝对值作为 CI 门槛。对照测试方法和结果见 [v3.6.0](docs/v3.6.0.md)。
- `library_view.py` 为当前库保留一份按根路径、卷和索引原始字节摘要标识的只读数据。展示对象不得就地修改清单。恢复候选检查前后核对索引，写入预检与实际写入独立读取。持久统计快照只供显示。

## 模块

| 位置 | 职责 |
|---|---|
| `phone_restore.py`、`web/return.js` | [恢复到手机](docs/v3.3.0.md)的只读检查、选片预检、单次授权与手机端回读 |
| `virtual_albums.py`、`web/collections.js` | [我的相册](docs/virtual-albums.md)的 SQLite 引用、跨页选择、大图放大、导出计划与副本回读 |
| `android_compat.py`、`web/devices.js` | 只读设备探测、品牌与系统识别、兼容扫描和逐文件读取、设备方案管理。按连接检测能力，不能仅凭品牌选择传输路径。 |
| `mobile_index.py`、`web/mobile.js` | 手机相册、系统收藏、离线快照和单次目录范围。按设备、磁盘、根路径和策略隔离。快照仅供展示，生成预览时重新扫描选中目录。 |
| `gallery.py` | 从目录索引生成离线相册，按需读取 EXIF 和相似特征，按页解码缩略图和大图 |
| `disaster.py` | 索引快照校验、按时间点另存、索引重建与跨盘修复 |
| `policies.py` | 排除规则过滤、镜像保护与可移植策略校验 |
| `windowing.py` | 浏览器回退和托盘子进程 |
| `lifecycle.py`、`BackupWindow.cs` | 后台进程、WebView2 窗口、恢复策略与事件日志 |
| `task_tools.py` | Windows 通知、本机任务日志和仅单次有效的关机倒计时 |
| `backup.py` | USB 设备识别、目录扫描、差异计算、流式传输、校验与历史归档读取 |
| `folder_store.py` | 原图增量计划、镜像核对、回收区、文件索引、分批提交和中断恢复 |
| `reuse.py` | 按大小筛选并按 SHA-256 分组，匹配本地副本、同批重复文件和一对一移动 |
| `migration.py` | 比较两处备份，按文件复制与回读校验，合并目标独有记录，管理迁移中断标记 |
| `versions.py` | 离线版本和回收区列表、预览、批量另存、受限清理 |
| `resume.py` | 跨进程写锁、临时防休眠、分包断点、前缀摘要验证及 TAR 续传边界 |
| `adb_stream.py` | 通过本机已获授权的 ADB 服务传输 Shell v2 原始二进制流，隔离标准错误，检查远程退出码 |
| `desktop.py` | 单任务控制器、手机信息、进度与取消、查找和安全恢复 |
| `destinations.py` | Windows 磁盘枚举、备份位置路径校验、卷身份检查和文件夹浏览 |
| `maintenance.py` | 备份检查、对照历史摘要修复、遗漏目录与逐文件变更报告 |
| `insights.py` | 相册统计、空间检查与双盘原件核对 |
| `health.py` | Windows 目标物理盘映射、只读 SMART 采集、温度和磁盘事件 |
| `timing.py` | 按增量文件数、字节数和实际分包数估算时长，分阶段学习本机速度 |
| `app.py` | 单实例启动和本地 HTTP 服务，绑定 127.0.0.1 随机端口，检查来源和会话凭据 |
| `platform_tools.py` | 根据 Google 稳定版清单准备 Windows ADB，仅在用户接受许可并点击下载时运行 |
| `web/` | 浏览器界面、样式和插图 |
| `test_*.py` | 临时目录、模拟设备、两种同步策略、进程中断及计时测试，不访问真实手机或个人归档 |

## 维护约定

- 索引的可选字段 `events` 和 `versions` 与文件批次一起提交。旧索引默认没有历史元数据。回收区只扫描助手命名的操作目录，清理仅使用服务端列表中的文件标识，执行前重新检查版本和文件指纹。
- 迁移保持源目录不变。目标使用同卷暂存、逐文件校验、最后提交索引，存在 `.migration.json` 时须回到原位置继续比较。不要将目标的未托管文件作为可覆盖副本。

- USB 分包、独立本地复制和直接移动分别估算时间和占用。优先保留匹配断点中的文件列表。复用来源必须是稳定的已索引文件或本次先提交的 USB 原件。镜像直接移动前需明确确认，移动和文件时间变化要能通过事务日志回滚。修复流程禁止复用。

- SMART 采集优先使用本机已校验的 `.local/smart/smartctl.exe`，其他环境可将 smartmontools 的 smartctl.exe 加入 PATH。工具未纳入 Git。缺少工具时仍尝试显示 Windows 状态和可靠性计数器。
- 自动备份默认关闭，通过本地设置保存获准手机的标识摘要与目标卷绑定关系。由页面轮询或托盘运行期间的后台检查触发，只允许只增不删。支持重连触发、间隔、电量及充电条件。提醒独立开关，按卷与路径记录成功时间。完整性报告在内存中保存，修复前后需匹配历史原图 SHA-256。
- `insights.py` 负责目录式备份统计及只读空间报告。覆盖率基于元数据估算。双盘候选须核实设备、物理盘、卷、磁盘健康、索引和手机及两份副本的 SHA-256。空间释放报告留在内存中，可手动导出。专项测试见 `test_insights.py`。

- 图形界面使用临时 TAR 传输增量，每批校验后按相对路径发布普通文件。操作前写入 `.folder-transaction.json`，以原子替换 `.folder-index.json` 为提交点。启动刷新或扫描时持锁恢复未完成的文件移动。已提交的批次在下次扫描时跳过。
- 镜像仅处理所选范围内由助手管理的内容。预览令牌绑定本次清单，移除文件或空目录需要确认。断线导致清单改变、曾使用的根目录不可用、出现未托管文件或 Windows 路径冲突时停止操作。禁止递归删除当前备份，禁止自动清空回收区。
- 已有的 pack 目录存放 TAR、清单和清单 SHA-256。删除或重排这些目录会破坏清单链。保留对早期 plan.json 格式的读取。
- 未完成的分包在同卷 `.resume-*` 目录中保存。数据刷盘后才原子替换 `progress.json`，记录 `batch.json` 摘要、可用前缀长度、SHA-256 和接收完成标识。按设备、上一个清单摘要、包序号、路径、大小及时间匹配。只能使用新扫描清单中完全匹配的行构造手机命令。
- 写入流程通过操作系统文件锁串行化。续传先验证前缀，再用 Toybox dd 续读中断文件的剩余数据，随后接回正常的 TAR 流。续传包强制回读并对照手机摘要。普通磁盘异常和校验错误不自动重试。图形界面仅在 ADB 传输断开时尝试恢复。
- 相册只接受当前会话的报告 ID 和行号。预览通过已有的本机认证接口传输，最多并发解码两张。视频流链接按相册 ID 和文件编号签名，支持单区间 Range 请求。相似度缓存位于 `.local/similar-v1.json`。拍摄日期缓存在 `.local/photo-dates.json`，日志保存在 `.local/tasks.json`。限速由断点写入器通知控制器执行，不将受限写入速度用于校准默认速度。
- 关机倒计时由页面轮询推进。测试必须拦截 `task_tools.shutdown`，避免产生真实关机请求。专项测试见 `test_experience.py`。
- 图形界面的目录偏好与会话文件位于 `.local/`。平台工具、本机偏好和归档都排除在 Git 之外。
- `.local/settings.json` 的 `destination` 是备份根目录，`destinationVolume` 以字符串保存目标卷的 `st_dev`。浏览仅查看备份清单，禁止在任务期间切换。确认后更新全局传输路径并清除旧预览、计时、恢复路径和搜索结果。不同卷复用原盘符时须重新选择。
- `.local/timing.json` 只存最近一组手机与目标卷的组合摘要和各阶段耗时倍率。删除后恢复参考速度。预览范围取模型时长的 80% 至 135%，用于安排时间。实时估算用单调时钟和整次任务各阶段的累计进度，避免切换分包后清零。
- `.local/volume-warning.json` 是可选的本机检查记录。仅当其中的 volume 与当前备份卷的 st_dev 一致时，界面才显示 message 中的历史提示。它不会自动诊断硬盘健康。
- 服务只向持会话凭据的本机页面开放操作。目录来自手机共享存储，必须检查路径和引用参数。恢复只输出精确匹配的普通文件，禁止整包直接解压到用户目录。
- 真机回归应覆盖 USB 授权、中文和空格目录、真实 HEIC / 动态照片、超大视频、拔线重试、相同清单零增量以及逐文件核对和恢复。模拟测试无法代替真机验证。

## v2 构建与测试

Windows 上使用 Python 3.13、Pillow 13.0.0、cryptography 51.0.1、PyInstaller 6.22.3 及 Inno Setup 6。运行 `python -B -X utf8 build_release.py` 构建 ZIP、当前用户安装程序和校验清单。GitHub Actions 默认在 main 和 PR 上测试，手动运行时可勾选 publish 发布正式版本。
无线通道使用 [Android 无线调试配对](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)，不保存配对码。NAS 通过 Windows 映射及共享标识校验。
加密副本用 Scrypt 派生主密钥，为每次写入用随机盐及文件标签派生独立 AES-256-GCM 子密钥。按块使用递增计数器和经过认证的结束帧。参见 [cryptography 的 AEAD 说明](https://cryptography.io/en/latest/hazmat/primitives/aead/)。新快照在回读校验后才发布。
