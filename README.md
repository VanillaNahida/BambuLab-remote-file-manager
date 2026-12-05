# 拓竹文件管理器

面向 **Bambu Lab 拓竹打印机（A1 / A1 mini 实测）** 的局域网文件管理桌面应用。填上打印机 IP 与 8 位访问码，就能像操作本地文件夹一样浏览打印机存储，批量上传切片文件、下载 timelapse 视频与日志，并实时查看打印状态。

界面用 PyQt6 + [PyQt6-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets) 构建，双层卡片 + 侧边导航，浅色 / 深色主题跟随设置。

## 功能

| 模块 | 说明 |
| --- | --- |
| 文件管理 | 左侧本机、右侧打印机存储双栏浏览，中间「上传 / 下载」一键搬运 |
| 显示模式 | 默认双列；可切换「单列（仅打印机）」，打印机列表铺满整个窗口，适合批量整理 |
| 上传 | 支持单文件与整个文件夹（递归建目录），可把本地文件直接拖到打印机面板 |
| 下载 | 支持递归下载文件夹，默认落到 `~/Downloads`（可在设置里改） |
| 批量管理 | 打印机列表支持多选（Ctrl / Shift / Ctrl+A），工具栏与右键菜单批量下载、批量删除；右键还可上传文件 / 文件夹、全选、打开下载目录 |
| 拖拽确认 | 从资源管理器拖文件到打印机面板时，先弹「是否上传 N 个文件到打印机 /path？」确认 |
| 远程操作 | 新建文件夹、重命名（单选）、递归删除、路径栏直接跳转、F5 刷新、Delete 键删除 |
| 自动搜索 | 点连接栏的「搜索」：SSDP 组播 + 2021 端口广播 + 单播补扫三通道并行，SSDP 静默时自动扫 990 端口，选中即回填 IP 与序列号 |
| 传输队列 | 进度条 + 实时速率 + 取消，失败原因直接显示在条目上 |
| 打印状态 | MQTT 实时读取进度、剩余时间、层数、喷嘴 / 热床温度、WiFi 信号、HMS 告警 |
| 其它 | 记住 IP / 访问码、启动后自动连接、运行日志、深浅色切换 |

## 环境准备

1. 打印机与电脑在同一局域网；
2. 打印机屏幕进入 **设置 → 局域网**，打开 **局域网模式**，记下 **访问码**（8 位）；
3. 若要在状态页看到实时数据，需保持局域网模式开启（读写控制类指令还需要开发者模式，本工具只读取状态，不需要）。

> 访问码就是打印机 FTP、MQTT 共用的密码，账号统一为 `bblp`。

## 安装与运行

项目使用 [uv](https://github.com/astral-sh/uv) 管理依赖，虚拟环境默认创建在项目内的 `.venv`，不会污染全局 Python。

```bash
cd BambuLab-A1-remote-file-manager
uv sync                     # 创建 .venv 并安装依赖
uv run python run.py        # 启动界面（等价于 uv run python -m src.main）
```

首次启动后填写 IP、访问码，点「连接」即可。连接信息（IP、端口、访问码）会在输入框失焦时就写入 `%LOCALAPPDATA%\BambuA1FileManager\config.json`，不点「连接」也不会丢；下次启动自动回填。访问码以明文保存，公用电脑请在设置里关闭「记住访问码」（关闭时会立刻清掉已保存的访问码）。

### 启动后自动连接

设置 → 连接与安全 → **启动后自动连接打印机**。开启后启动即用上次的 IP / 访问码自动连接（约 1 秒连上，随后 MQTT 状态通道自动接上），不需要每次点「连接」。前提是「记住访问码」开着且访问码已保存；不满足条件时会在开关上给出提示，启动时也会用一条提示告诉你缺什么。

### 自动搜索打印机

点连接栏的「搜索」，弹出发现对话框，三条通道同时工作：

1. **SSDP 组播**：向 `239.255.255.250` 的 `1990` / `2021` 端口发 `M-SEARCH`（`ST: urn:bambulab-com:device:3dprinter:1`）；
2. **2021 端口广播**：向 `255.255.255.255` 与本网段广播地址发 Bambu 的 `M99999` 探测包；
3. **单播补扫**：直接向本网段每台主机的 `1990` / `2021` 发探测，绕过组播被交换机或 AP 隔离屏蔽的情况。

如果都没回应（A1 系列实测不响应 SSDP），自动降级为扫描 `990` 端口并用证书 `Issuer=BBL CA`、`CN=序列号` 识别，单人网络下约 9 秒出结果。选中后自动回填 IP，序列号也一并记住（状态页直接用）。

从 SSDP 回应中还能拿到设备名、机型（`DevModel.bambu.com`）、固件版本与连接模式。

### 显示模式与批量管理

- 设置 → 外观 → **显示模式**：`双列（本地 + 打印机）` / `单列（仅打印机）`，切换即时生效并记住选择。
- 单列模式下打印机列表铺满窗口，选中多个文件后可以用工具栏的「下载 / 删除」批量处理，右键菜单会显示「下载所选（N 项）」「删除所选（N 项）」。
- 工具栏的「上传」按钮点开可选择**文件**或**文件夹**，直接传到当前路径；从资源管理器拖文件进来会先弹出确认框。

## 打包 Windows exe

打包脚本与元信息都在 `packaging/`：

| 文件 | 作用 |
| --- | --- |
| `packaging/version_info.txt` | Windows 版本资源：产品名「拓竹文件管理器」、作者 `VanillaNahida`、版本 `1.0.0.0` |
| `packaging/make_icon.py` | 把运行时绘制的图标导出成多尺寸 `app.ico`（16 → 256） |
| `packaging/app.ico` | 打包用图标，缺失时构建脚本会自动重新生成 |
| `packaging/build.py` | 一键打包（默认单文件、无控制台窗口） |

```bash
uv sync                              # pyinstaller 已在 dev 依赖里
uv run python packaging/build.py     # 产物：dist/拓竹文件管理器.exe
uv run python packaging/build.py --onedir    # 目录版，启动更快、体积更小
uv run python packaging/build.py --console   # 保留控制台，排查启动异常
```

打包脚本做了两件必要的防护：

1. **禁用 UPX**（`--noupx`）：PATH 里装了 UPX 时 PyInstaller 会压缩 `libssl` 等 DLL，压过的 OpenSSL 会初始化失败；
2. **把当前 Python 的 `DLLs` 目录放到 PATH 最前面**：否则 PyInstaller 可能从 Git / Anaconda / PHP / MySQL 收进版本不匹配的 `libssl-3-x64.dll`，运行时报 `ImportError: DLL load failed while importing _ssl: 找不到指定的程序`。

产物属性里可以直接核对：`FileDescription / ProductName = 拓竹文件管理器`、`CompanyName = VanillaNahida`、`FileVersion / ProductVersion = 1.0.0.0`。

## 打印机上的目录

| 路径 | 内容 |
| --- | --- |
| `/cache` | 打印机本地文件（Bambu Studio / Handy 上传的 `.3mf`、`.gcode`） |
| `/model` | 内置模型样例 |
| `/timelapse` | 延时摄影视频 |
| `/ipcam`、`/image`、`/logger`、`/recorder` | 摄像头缓存、截图、运行日志 |

上传后若要在打印机上直接打印，请把切片好的文件放到 `/cache`（是否出现在打印机本地文件列表取决于固件版本），更稳妥的方式仍是用 Bambu Studio / Handy 发起打印。

## 协议要点

- **FTP**：`990/tcp`，**隐式 FTPS**（TCP 建连后立即 TLS，不走 `AUTH TLS`），登录 `bblp` + 访问码，随后 `PBSZ 0` / `PROT P` 加密数据通道；目录列表用 `LIST`（该固件不支持 `MLSD` 与 `LIST -a`）。
- **证书**：每台打印机一张自签证书，`CN` 就是设备序列号（`Issuer: BBL CA`），应用在 FTP 握手时顺手读出序列号，省去手填。
- **MQTT**：`8883/tcp`，MQTT 3.1.1 over TLS，订阅 `device/{serial}/report`，发 `{"pushing":{"command":"pushall"}}` 取全量；A1/P1 只推变化字段，客户端做了增量合并。

## 目录结构

```
src/
├─ main.py                 入口：字体、主题、配置、主窗口
├─ app/                    窗口、配置、主题、图标
├─ core/
│  ├─ ftp_client.py        隐式 FTPS 客户端（列表 / 上传 / 下载 / 删除）
│  ├─ ftp_session.py       浏览类操作的后台线程
│  ├─ transfer.py          传输队列（上传 / 下载 / 删除，进度与取消）
│  ├─ printer.py           MQTT 状态监控
│  └─ certs.py             从证书 CN 取序列号
├─ views/                  文件管理 / 打印机状态 / 日志 / 设置 / 关于
└─ widgets/                双栏面板、传输队列、状态胶囊等组件

packaging/
├─ version_info.txt        Windows 版本资源（作者 / 版本 1.0.0.0）
├─ make_icon.py            运行时图标 → app.ico
└─ build.py                一键打包脚本
```

## 常见问题

**连接报「访问码错误，或打印机未开启局域网模式」**
检查访问码是否 8 位、是否与屏幕上「局域网」页一致；确认打印机已开启局域网模式，且电脑与打印机在同一网段（不要跨 VLAN / 访客网络）。

**连接超时 / 990 端口不通**
先在终端 `telnet <IP> 990` 或 `nmap -p 990 <IP>` 确认端口开放；关闭打印机再开启局域网模式后重试。

**状态页显示「状态通道不可用」**
说明 8883 端口未开放或被占用。可先用 `nmap -p 8883 <IP>` 检查；部分固件在关闭局域网模式时不监听 8883。文件管理不受影响。

**上传很快但进度卡在最后**
拓竹 FTP 在传输结束时不回 `close_notify`，Python 原生会一直等到 socket 超时。本项目对数据通道做了短超时优雅关闭，若你自行改造代码导致卡顿，请保留 `_TLSDataConnection`。

**下载的 `.part` 文件残留**
下载先写 `xxx.part` 再改名，中途取消 / 失败会清理临时文件；若进程被强杀可能残留，删除即可。

## 免责声明

本项目为非官方工具，与 Bambu Lab 无关，仅用于访问自己设备的局域网文件。协议细节参考 OpenBambuAPI 等社区逆向成果，升级固件后行为可能变化。
