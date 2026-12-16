<div align="center">

<img src="web/logo.svg" width="80" height="80" alt="Backup">

# Backup

[English](README.en.md)

**把 Android 相册备份到 Windows**

USB 或无线连接，按原目录保存照片和视频。<br>下次连接，只传有变化的文件。

[![最新版本](https://img.shields.io/github/v/release/China-Pony/Backup?label=Release&color=2858db)](https://github.com/China-Pony/Backup/releases/latest) [![Windows x64](https://img.shields.io/badge/Windows-x64-2858db)](https://github.com/China-Pony/Backup/releases/latest) [![MIT License](https://img.shields.io/badge/License-MIT-087456)](LICENSE)

**[下载安装版或便携版](https://github.com/China-Pony/Backup/releases/latest)** · [使用手册](使用说明.md) · [开发指南](DEVELOPMENT.md) · [反馈问题](https://github.com/China-Pony/Backup/issues)

</div>

![Backup 备份概览，可选择手机目录、电脑保存位置、校验方式和备份模式](docs/images/overview.png)

[查看 v2.0.1 数据安全审查、修复记录与升级建议](docs/data-integrity-review.md)

## 第一次备份

1. **解压并启动。** 从 [Releases](https://github.com/China-Pony/Backup/releases/latest) 下载文件名以 `windows-x64.zip` 结尾的便携包，完整解压到可写目录，双击 `Backup.exe`。默认使用本机 Edge 独立窗口，也支持默认浏览器，无需安装 Python 或注册账号。
2. **连接手机。** 若缺少 ADB，点击「配置连接」，阅读并接受 Google 许可后安装。用 USB 数据线连接手机，开启 USB 调试，解锁并授权这台电脑。[查看连接步骤](使用说明.md#第一次连接)
3. **选好两端的目录。** 在「备份概览」勾选相机、截图等手机目录，再选择电脑上的备份文件夹。建议每部手机使用独立目录。已有备份时，选回原备份根目录。
4. **先扫描，再确认。** 点击「扫描手机」，核对目标路径、文件变更和预计耗时，再开始备份。完成后，打开「当前备份」即可在资源管理器里查看原图。

例如，选择 `E:\家庭相册` 作为备份位置后，手机上的照片会保留熟悉的路径。

```text
E:\家庭相册\
├── 当前备份\
│   ├── DCIM\Camera\IMG_001.jpg
│   ├── Pictures\Screenshots\Screenshot_002.png
│   └── Movies\VID_003.mp4
└── 回收区\
```

## 手机删了照片，电脑上还在吗？

**想给手机腾空间，建议选「只增不删」。** 两种模式都只读取手机，区别在于如何处理电脑上的副本。

| 手机上发生的变化 | 只增不删 | 镜像模式 |
| :--- | :--- | :--- |
| 新拍照片或视频 | 增量备份到对应目录 | 增量备份到对应目录 |
| 编辑并覆盖原图 | 保存新版，旧版移入回收区 | 保存新版，旧版移入回收区 |
| 删除文件 | **电脑副本原地保留** | 确认后将对应副本移入回收区 |
| 移动或重命名 | 保留旧路径，内容匹配时复用本地副本 | 一对一匹配时，经确认后调整本地路径 |

> [!IMPORTANT]
> 切换到镜像模式时，以前保留的已删照片也可能出现在移除清单里。确认前请逐项核对。助手的「回收区」是备份目录下的独立文件夹，不会自动清空。[了解同步范围与恢复方式](使用说明.md#选择备份模式)

## 一次增量备份，要传多少？

下面的示例中，手机里有 **18,760** 个文件，其中 **18,640** 个可以跳过。这次只需传输 **114** 个新增文件和 **6** 个修改文件，共 **3.2 GB**。

| [增量备份预览](docs/images/preview.png) | [统计中心](docs/images/coverage.png) |
| :---: | :---: |
| ![增量预览，列出待传容量、预计耗时和目标路径](docs/images/preview.png) | ![统计中心，显示已覆盖的文件比例、待备份总量与回收区占用](docs/images/coverage.png) |
| 开始前查看文件变更和预计耗时 | 对照手机和电脑，查看还有多少文件待备份 |

*截图均使用模拟数据。覆盖率按文件路径、大小和修改时间等信息估算。要验证文件内容，请使用 [SHA-256 校验](使用说明.md#原图与校验)。*

## 长期管理相册

- **传输中断了** — 重新连接原手机并扫描，助手会核验断点。已提交的批次会跳过，符合条件的大视频可以从文件中途继续。[断点续传](使用说明.md#暂停和断点续传)
- **担心硬盘上的原图损坏** — 运行完整性检查，查找丢失或内容异常的文件。手机上仍有匹配原件时，可从手机修复。[检查与修复](使用说明.md#备份维护)
- **想再存一份** — 比较两块硬盘的差异，复制并校验副本。空间释放助手可核对两份备份，只生成建议。[多盘迁移](使用说明.md#多硬盘备份与迁移) · [空间释放助手](使用说明.md#空间释放助手)
- **想找回一张旧照片** — 手机离线时也能按拍摄月份浏览，或按文件名查找历史版本并另存。[照片浏览](使用说明.md#浏览已备份照片) · [历史版本](使用说明.md#历史版本与回收区)
- **希望连接后自动备份** — 在「计划与提醒」中设置间隔、电量和充电条件。自动备份默认关闭，仅在界面打开或托盘运行时按「只增不删」运行。[自动备份](使用说明.md#连接后自动备份)

### v1.1.0 · 数据安全与灾难恢复

在「副本与历史版本 → 灾难恢复中心」可以重建索引、跨盘修复，或选择一个时间点，将当时的原图按目录批量另存。

### v1.2.0 · 备份策略与多手机管理

「备份工具 → 管理策略」支持排除预览、按手机保存方案、导入导出 JSON 策略和定期完整性巡检。

### v1.3.0 · 桌面窗口与设置中心

新增独立窗口、可选系统托盘、深色模式和首次备份引导。设置中心可以调整外观、窗口行为、设备策略和计划。

### v1.4.0 · 智能相册与视频预览

「照片浏览」新增智能相册、按月时间线、视频播放、EXIF 面板与相似照片分组。所有分析在电脑本地完成。

### v1.5.0 · 安装版、更新检查与双语界面

新增 Windows 当前用户安装版、启动时检查更新、英文主界面、本地脱敏诊断报告和 GitHub Actions 自动测试、打包与发布流程。

### v2.0.0 · 无线连接、NAS 和加密副本

新增 Android 无线调试配对与连接、Windows 已映射 NAS 盘，以及可选的加密增量副本、核验和解密另存。

### v2.0.1 · 数据完整性与中断恢复修复

建议所有旧版用户升级后先做全面校验。修复断点文件被替换、历史清理漏检、批次回滚、迁移漏检、单文件恢复和加密目录混用等风险。

## 常见问题

<details>
<summary><strong>支持哪些手机？能备份微信图片和云相册吗？</strong></summary>

已在 Windows 11 和小米 14 Pro 上测试。其他 Android 设备的兼容性取决于 ADB、系统工具和存储权限。可以选择共享存储中可读的微信图片目录。仅存在云端的原图、应用私有数据、收藏状态和系统相册分组不在备份范围内。

</details>

<details>
<summary><strong>备份完成后，能直接整理电脑上的照片吗？</strong></summary>

可以直接浏览，也可以复制到其他文件夹后编辑。请保留「当前备份」内的原路径和备份根目录下的隐藏索引，避免影响增量识别。要换硬盘，请使用[多硬盘备份与迁移](使用说明.md#多硬盘备份与迁移)。

</details>

<details>
<summary><strong>照片会被压缩吗？HEIC、RAW 和视频怎么办？</strong></summary>

助手按原始字节复制文件，保留文件内的 EXIF 等元数据。相册缩略图只用于预览。部分 HEIC、RAW 文件可能需要其他软件才能打开，仍可备份原件。[原图与校验](使用说明.md#原图与校验)

</details>

<details>
<summary><strong>需要联网吗？照片和日志存在哪里？</strong></summary>

备份通过 USB 和 ADB 在本机完成，照片不会上传到云端。首次在线下载 ADB 需要网络，也可以自行准备 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。备份保存在所选磁盘，设置和日志位于程序目录的 `.local`。这些文件未加密，分享日志前请隐去个人路径和设备信息。

</details>

<details>
<summary><strong>便携版还需要安装什么？</strong></summary>

便携版包含 Python 和 Pillow，请保留 `Backup.exe` 旁的 `_internal` 文件夹。ADB 和 smartctl 需另行准备。ADB 用于连接手机，smartctl 可选，用于读取更完整的硬盘健康信息，部分数据需要额外权限。发布包未做代码签名，可用发布页的 `SHA256SUMS.txt` 核对下载文件。

</details>

## 参与开发

欢迎通过 [Issues](https://github.com/China-Pony/Backup/issues) 报告兼容性问题。请附上 Windows 版本、手机型号、Android 版本、复现步骤和脱敏后的错误提示。

[从源码运行、测试与打包](DEVELOPMENT.md) · [界面设计审查](界面设计审查.md) · [MIT License](LICENSE)
