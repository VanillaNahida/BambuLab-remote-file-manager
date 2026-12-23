# 拓竹文件管理器

[![Windows 构建](https://github.com/VanillaNahida/BambuLab-remote-file-manager/actions/workflows/windows.yml/badge.svg)](https://github.com/VanillaNahida/BambuLab-remote-file-manager/actions/workflows/windows.yml)
[![下载 Windows 版](https://img.shields.io/badge/Windows_x64-下载最新版-00AE42)](https://github.com/VanillaNahida/BambuLab-remote-file-manager/releases/latest)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)

在 Windows 上通过局域网管理拓竹打印机的存储卡。你可以把切片文件拖到打印机，批量取回延时摄影视频，也可以在传输时查看打印进度、温度和告警。已在 **A1 和 A1 mini** 上测试。

[快速连接](#快速连接) · [界面预览](#界面预览) · [常见问题](#常见问题) · [开发与构建](#开发与构建) · [自动发版](#自动发版)

![文件管理页面，展示打印机的 cache 目录和已完成的上传任务](docs/screenshots/files.png)

## 快速连接

1. 从 [GitHub Releases](https://github.com/VanillaNahida/BambuLab-remote-file-manager/releases) 下载以 `windows-x64.exe` 结尾的单文件程序，双击运行。无需安装 Python。
2. 让电脑和打印机接入同一局域网。在打印机屏幕进入 **设置 → 局域网**，开启局域网模式，查看 IP 和 8 位访问码。
3. 在 **文件管理** 页点击 **搜索**，双击找到的打印机，或直接填写 IP。保留默认端口 `990`，输入访问码并点击 **连接**。

> [!IMPORTANT]
> **记住访问码** 默认开启，访问码会以明文写入 `%LOCALAPPDATA%\BambuA1FileManager\config.json`。在公用电脑上，请先到 **设置 → 连接与安全** 关闭此选项。启动后自动连接需要已保存的访问码。

## 界面预览

以下截图由应用界面生成，地址、文件和打印数据均为示例。

### 打印机状态

查看当前任务、剩余时间、层数、喷嘴和热床温度、HMS 告警及 Wi-Fi 信号。序列号默认隐藏，点击旁边的眼睛图标即可查看。

![深色主题下的打印机状态，展示打印进度、温度、Wi-Fi 强度和设备信息](docs/screenshots/status.png)

### 外观与连接偏好

默认跟随系统深浅色，也可以从标题栏切换。需要在电脑与打印机之间来回传文件时，选择 **双列**。只整理打印机存储时，选择 **单列**，列表会占满可用宽度。

![设置页面，包含主题、显示模式、自动连接、状态监控和下载目录](docs/screenshots/settings.png)

## 文件操作

| 想做什么 | 操作方式 |
| --- | --- |
| 上传文件或文件夹 | 打开打印机目标目录，从资源管理器拖入并确认，或使用工具栏的上传按钮 |
| 批量下载视频 | 打开 `/timelapse`，用 `Ctrl` 或 `Shift` 多选后下载。默认保存在系统下载目录 |
| 整理存储卡 | 右键新建文件夹、重命名或删除。`Ctrl+A` 全选，`F5` 刷新，`Delete` 删除 |
| 查看传输情况 | 展开底部队列查看进度、速率和失败原因，可取消任务或清空已完成记录 |
| 分享排障日志 | 在 **日志** 页选择 **导出日志**。默认将序列号替换为 `***`，复制文本则跟随页面显示状态 |

常用目录包括切片缓存 `/cache`、内置模型 `/model` 和运行日志 `/logger`。文件和目录的可见性取决于固件。上传文件不会自动启动打印。

磁盘上的原始日志保留序列号，位于 `%LOCALAPPDATA%\BambuA1FileManager\logs`。当前文件为 `app.log`，按日期和大小归档，每个文件最多 10 MB，含当前文件共保留最多 100 个。对外分享前请检查 IP、路径和文件名。

## 常见问题

**搜索不到打印机怎么办？**

搜索会优先检查地址栏中属于本机私有 IPv4 `/24` 网段的 IP，通过 TCP `990` 读取 FTPS 证书识别设备。发现后即可双击使用。跨网段或使用自定义端口时请手动填写地址，并确认访客网络没有隔离设备。

**能管理文件，但看不到打印状态？**

文件传输使用隐式 FTPS，状态监控通过 MQTT over TLS 连接 TCP `8883`。检查 **设置 → 打印机状态监控**、打印机局域网模式和网络访问权限。状态通道断开时仍可独立使用文件管理。

**传输中断后需要重新操作吗？**

应用每 30 秒检查浏览连接。遇到临时网络错误时，依次等待 2、5、10 秒重试，三次仍失败后提示。上传或下载会从当前文件开头重传。删除和改名遇到断线时请先刷新目录，确认实际结果。

## 开发与构建

界面使用 PyQt6 和 [PyQt6-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)。安装 [uv](https://github.com/astral-sh/uv) 后，在 Windows PowerShell 中运行以下命令。CI 使用 Python 3.11。

```powershell
git clone https://github.com/VanillaNahida/BambuLab-remote-file-manager.git
cd BambuLab-remote-file-manager
uv sync --locked --python 3.11
uv run --locked python run.py
```

### 测试与打包

```powershell
uv run --locked ruff check src tests
uv run --locked python -m unittest discover -s tests -v
uv run --locked python packaging/build.py
```

默认生成 `dist/拓竹文件管理器.exe`。需要目录版时添加 `--onedir`，排查启动错误时添加 `--console`。打包脚本禁用 UPX，并优先使用 Python 自带的 DLL，以避免 OpenSSL 版本冲突。

## 自动发版

[Windows 工作流](https://github.com/VanillaNahida/BambuLab-remote-file-manager/actions/workflows/windows.yml) 仅在推送新版本标签或手动发版时运行。普通分支提交、合并 PR、提交信息中提及版本号都不会触发构建。

### 在 GitHub 网页发版

1. 进入 **Actions → Windows → Run workflow**，选择准备发布的分支，通常为 `main`。
2. 在 **发布标签** 中输入新版本号，例如 `v1.0.2`，点击 **Run workflow**。
3. 测试和打包通过后，工作流会为本次构建的提交创建标签，并在 [Releases](https://github.com/VanillaNahida/BambuLab-remote-file-manager/releases) 发布 Windows x64 EXE、`SHA256SUMS.txt` 和自动生成的发行说明。

### 从 Git 推送版本标签

在准备发布的提交上执行以下命令。此方式与网页发版任选一种即可。

```powershell
git tag -a v1.0.2 -m "拓竹文件管理器 v1.0.2"
git push origin v1.0.2
```

版本格式为 `v主版本.次版本.补丁版本`，每段取值为 0 到 65535，不带多余前导零。构建时会把标签版本写入临时工作区的关于页和 Windows 版本资源，不会修改仓库中的源码或依赖锁文件。

同名标签指向其他提交时会停止发布。已有的正式 Release 不会被覆盖。若构建失败，可在 Actions 中重新运行失败的工作流。

---

本项目为非官方工具，与 Bambu Lab 无隶属关系。请仅在可信局域网中管理你有权访问的打印机。不同固件的协议支持可能有所差异。
