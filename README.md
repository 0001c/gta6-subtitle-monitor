# GTA6 PS5 实时音频字幕与监听终端

**简体中文** | [English](README.en.md)

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

一个面向 Windows 的本地工具：PS5 画面继续直连主显示器，只把 PS5 音频接入电脑。使用双公头3.5mm音频线，一头接显示器一头节mic-in或line-in，实测line-in的声音很小。程序通过 WASAPI 低延迟采集音频，一边原样直通到 Windows 系统默认输出设备，一边交给 `GameSub` 语音指纹引擎实时匹配，在竖屏副屏上显示电台 / 播客字幕、歌曲同步双语歌词、路人 NPC 对白，以及警用频道字幕与警方实时战术情报卡。

> 本仓库只包含终端程序本体（约 5,000 行 Python 与原生前端代码）。`GameSub/` 语音库与内嵌运行时（约 7.4 GB，第三方分发）**不在仓库内**，需自行准备，详见[运行前置条件](#运行前置条件)。

## 界面预览

| 竖屏实时字幕与警频情报主界面 | 自由拖拽布局编辑模式（字幕优先预设） |
| :---: | :---: |
| ![竖屏副屏实时字幕主界面](docs/images/desktop-portrait-hud.png) | ![自由拖拽布局编辑模式](docs/images/desktop-layout-edit.png) |

| 局域网手机扫码连接弹窗 | 手机端横屏影院模式（`/mobile`） |
| :---: | :---: |
| ![手机局域网扫码弹窗](docs/images/desktop-phone-qr.png) | ![手机端横屏实时字幕页](docs/images/mobile-landscape.png) |

<details>
<summary>点击展开：PS5 音频路由直通与语音库设置面板</summary>

![音频直通与语音库设置面板](docs/images/desktop-settings.png)

</details>

## 工作原理

```mermaid
flowchart LR
    PS5["PS5<br/>画面直连主屏"] -->|"音频输出"| CAP["PC 采集端<br/>USB 声卡 / 采集卡 / 回环"]
    CAP -->|"WASAPI 低延迟采集"| ROUTER["AudioRouter<br/>电平表 · 直通路由 · 漂移补偿环形缓冲"]
    ROUTER -->|"系统默认输出"| SPK["音箱 / 耳机"]
    ROUTER -->|"float32 PCM"| BRIDGE["GameSubBridge<br/>VASR Protocol v2 · 信用流控"]
    BRIDGE -->|"子进程 stdin/stdout"| ENGINE["GameSub veyra-worker<br/>电台 · 歌词 · NPC · 警频"]
    BRIDGE -->|"线程安全快照"| SERVER["本地 HTTP + SSE 服务<br/>0.0.0.0:18765"]
    SERVER -->|"SSE 推送"| UI["竖屏副屏界面<br/>Chrome / Edge 独立应用窗口"]
    SERVER -->|"局域网 SSE 推送"| PHONE["手机字幕页 /mobile<br/>局域网扫码访问 · 横竖屏适配"]
```

- **零视频串流**：画面不经过电脑，没有编码延迟、没有画质损失，也不占用显卡编码器。
- **音频只输出到指定位置**：直通固定路由到系统默认输出设备；若输入选了扬声器回环，程序会自动关闭直通，避免回声啸叫。
- **识别与显示解耦**：语音识别在独立子进程中运行，前端通过 SSE 约每 90 ms 接收一次状态快照。

## 核心功能

### 音频采集与低延迟直通
- 基于 `sounddevice` / `pyaudiowpatch` 的 WASAPI 低延迟采集（`latency="low"`），支持普通输入设备与扬声器回环（Loopback）。
- 输入支持自动选择系统默认设备，或手动指定 `input:<设备名>` / `loopback:<设备名>`。
- 直通输出默认使用 Windows 系统默认输出设备，也可手动指定 `output:<设备名>`。
- 内置跨硬件时钟漂移补偿环形缓冲：平滑比例校正上限 ±0.25%，欠载时快速淡出并重新预热，避免长时间运行后的爆音或延迟漂移。
- 直通缓冲 20 / 30 / 50 / 80 ms 四档可选；音量 0–150% 与静音可实时调整，无需重启音频流。
- 所有 PortAudio / WASAPI 调用集中在单一 COM 线程，规避跨线程 `-9999` 宿主错误。
- 顶部实时输入电平条（dB 读数 + 峰值保持），用于确认 PS5 音频是否已接入。

### 四路实时识别（依赖 GameSub）
- **电台 / 播客**：整句口播字幕，中英双语对照。
- **电台歌曲**：逐句同步滚动歌词（上一句 / 当前句 / 下一句），并显示歌名与歌手。
- **路人 NPC 对话**：`precision` 精准低误报模式，或 `completion` 会话补全模式。
- **警用频道与警方情报**：最多 3 条无线电字幕堆叠；情报卡展示目视状态、通缉阶段、威胁等级、嫌犯载具与颜色、最后位置 / 部署点及刷新计时、已掌握衣着、支援与路障状态。

### 竖屏副屏界面
- 深色夜航配色，针对 1440×2560 竖屏优化，放在主屏旁边不刺眼。
- 四个可自由拖拽、缩放、调整层级的分区：实时字幕舞台、警用频道与情报、歌曲歌词、最近字幕记录。
- 布局编辑模式下提供三套一键预设：`portrait` 竖屏单列、`focus` 字幕优先、`grid` 双列分栏；也支持 URL 参数 `?preset=portrait|focus|grid`。
- 最近字幕记录保留最近 200 条，支持 **最新记录在底部（聊天流式）/ 在顶部** 自定义切换与智能跟随滚动，可按「全部 / 电台 / 路人 / 警频 / 歌词」筛选或清空。
- 字幕显示模式：`bilingual` 中英双语、`zh` 仅中文、`source` 仅原文；字号 `sm / md / lg / xl` 四档。
- 字幕时间微调：界面滑块 ±1500 ms（配置允许 ±3000 ms），用于对齐音频与显示的延迟差。
- 简体 / 繁体字幕库切换（`zh-Hans` / `zh-Hant`）。
- 各频道独立开关，可单独关闭电台、歌词、路人或警频。
- 演示预览模式：没有 PS5 或没有 GameSub 也能预览完整界面与交互。
- 独立无边框应用窗口（Chrome / Edge 的 `--app=` 模式），关闭窗口即结束后台服务与音频流（由启动脚本传入 `--exit-with-window`）。

### 局域网手机看字幕
- 服务默认监听局域网 `0.0.0.0:18765`，自动识别主局域网 IPv4 并过滤常见虚拟网卡。
- 点击桌面端顶部 **「手机字幕」** 弹出离线生成的二维码与访问链接，支持切换网卡 IP、切换「手机专属简洁页 / 完整桌面端页面」以及一键复制链接。
- 专属 OLED 深色手机页面 `/mobile`：支持竖屏单列与横屏双栏影院模式、手机端独立字号缩放（`A- / A+`）、双语/仅中/仅英切换、最新置底/置顶排序、屏幕常亮（Wake Lock）与全屏模式，且只读展示避免误触电脑音频设置。
- 附带 [放行局域网防火墙(管理员).bat](放行局域网防火墙(管理员).bat) 一键放行 Windows 防火墙 TCP 18765 入站端口。

## 运行前置条件

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11 x64（依赖 WASAPI 与 `ctypes.windll`） |
| 浏览器 | Google Chrome 或 Microsoft Edge；未找到时回退到系统默认浏览器 |
| Python | 3.10+；开发与验证环境为 GameSub 内置的 Python 3.12 |
| Python 依赖 | `numpy`、`sounddevice`、`pyaudiowpatch`（已包含在 GameSub 的 `libs/` 中，无需另装） |
| 语音库 | 项目根目录下的 `GameSub/`，需包含 `runtime/python.exe` 与 `resources.json`，**不随本仓库分发** |
| 音频硬件 | 将 PS5 音频输入电脑的采集设备（USB 声卡、HDMI 音频分离器、采集卡音频输入等） |

### 关于 GameSub 语音库

`GameSub/` 是第三方语音指纹与字幕库分发包（约 7.4 GB，内含 Python 3.12 运行时、音频指纹索引与四路字幕库）。本仓库不包含、也不重新分发其中的任何文件。

#### 官方获取渠道

`GameSub/` 由上游项目 **Veyra-LocalizationPlus** 发布。本项目不是其官方分发渠道，也不提供镜像，请从以下官方页面获取并核对发布页公布的 SHA-256 校验值：

- **语音指纹库（GameSub 资源包）**：https://github.com/liusihang/Veyra-LocalizationPlus/releases
- **配套字幕包（简中 / 繁中及多语言）**：https://github.com/liusihang/GTAVI-LocalizationPlus-Translations/releases
- **上游宿主播放器 Veyra（NRVideo）**：https://github.com/Likely7/Veyra-NRVideo （本项目不依赖该播放器，仅作背景参考）
- **上游项目说明与文档**：https://github.com/liusihang/Veyra-LocalizationPlus

说明：

- 发布页同时提供整合的语音指纹库包与 `LocalizationPlus-Database-*` 分库包（电台、音乐、路人、警频），请按发布说明下载对应版本；遇到 `.zip.001`、`.zip.002` 等分卷时需全部下载后再解压。
- `GameSub/app/gamesub/update_manager.py` 中的更新源指向 `liusihang/Veyra-LocalizationPlus` 的 `gamesub-updates` 分支，仅用于插件清单与显示包更新；完整语音库仍应从上述 Releases 页面获取。
- 上游代码以 GPL-3.0 许可发布（源码 SPDX 标注为 `GPL-3.0-only`），语音库数据与字幕内容的权利归上游作者及贡献者所有；使用前请阅读上游仓库的许可与发布说明。

#### 放置位置

请通过官方发布页获取后，将完整分发包放置到项目根目录，参考结构如下：

```
GTA6电台字幕/
├── main.py
├── app/
├── web/
├── GameSub/                 ← 自行放置
│   ├── runtime/python.exe
│   ├── resources.json
│   ├── libs/
│   ├── app/gamesub/
│   ├── radio/  music/  npc/  police/
│   └── ui/fonts/
├── settings.json            ← 运行时自动生成（已忽略）
├── settings.example.json
├── 启动GTA6电台字幕.bat
└── 静默启动GTA6电台字幕.vbs
```

`settings.json` 中的 `gamesub_dir` 默认指向 `<项目目录>/GameSub`，放在根目录时无需额外配置；放在其他位置时，在界面「设置 → GameSub 语音库路径」中填写即可。

## 快速开始

1. 克隆仓库并进入目录：

   ```powershell
   git clone https://github.com/0001c/gta6-subtitle-monitor.git
   cd gta6-subtitle-monitor
   ```

2. 将自行准备的 `GameSub/` 放入项目根目录。
3. 双击 `启动GTA6电台字幕.bat`（保留终端日志）或 `静默启动GTA6电台字幕.vbs`（无黑框）。启动脚本优先使用 `GameSub\runtime\python.exe`，不存在时回退到系统的 `python`。
4. 程序在 `http://127.0.0.1:18765` 启动本地服务，并以独立应用窗口打开界面，默认自动开始监听。
5. 查看顶部输入电平条：PS5 有声音时电平条应随声音跳动；若不动，进入「设置」切换输入设备。
6. 没有 PS5 时，可运行 `python main.py --demo --no-autostart`，或在界面「设置 → 演示预览」中查看完整效果。

> 不使用 GameSub 内置运行时时，请先为系统 Python 安装依赖：`pip install numpy sounddevice pyaudiowpatch`。

## 命令行参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--host` | `0.0.0.0`（当 `lan_access` 为 `true`）或 `127.0.0.1` | HTTP 监听地址；仅本机使用时可显式指定 `--host 127.0.0.1` |
| `--port` | `settings.json` 中的 `port`（默认 `18765`） | HTTP 端口；被占用时自动退回随机空闲端口 |
| `--no-browser` | 关闭 | 只启动后台服务，不打开应用窗口 |
| `--no-autostart` | 关闭 | 启动时不自动开始监听（忽略 `auto_start`） |
| `--demo` | 关闭 | 启动后直接进入演示预览模式 |
| `--exit-with-window` | 关闭 | 关闭独立应用窗口时自动结束后台服务（两个启动脚本均传入） |

## 使用说明

### 音频接入与防双声
- 将 PS5 音频输出接到电脑采集设备（如 `麦克风 (Realtek USB2.0 Audio)` 或采集卡音频输入），在「设置 → PS5 音频输入源」中选择；`自动` 使用系统默认录音设备。
- 输出侧默认使用 Windows 系统默认输出设备。修改系统默认输出设备后，重启监听或重新切换输出设备即可生效。
- **防双声**：如果在 Windows 声音控制面板中勾选过该录音设备的「侦听此设备」，请取消勾选，改用本工具内置的「启用低延迟音频监听直通」；两者同时开启会导致声音重复或回声。
- 如果输入源选择的是扬声器回环（Loopback），程序会自动关闭直通并给出提示，因为回环本身已包含正在播放的声音。

### 字幕与识别
- 「字幕时间微调」为负数表示字幕提前出现，为正数表示延后；`settings.example.json` 中给出的是 `-450 ms`，可按实际听感调整。
- 歌曲被识别并显示时，路人字幕会自动隐藏，避免多路字幕互相覆盖。
- 警频字幕与情报卡受 `channels.police` 与 `police_detail` 共同控制。
- 最近字幕记录默认采用「最新在底部」的聊天流式排序，可在记录分区右上角点击 `最新置底 ↓ / 最新置顶 ↑` 或在「设置 → 字幕记录排序」中随时切换；手动上滑翻看历史记录时不会强制拉回底部。

### 手机局域网访问
- 确保手机与运行本程序的电脑连接在同一路由器 / 局域网 Wi-Fi 下。
- 点击桌面端顶部 **「手机字幕」**，使用手机相机或浏览器扫码即可打开 `/mobile` 手机专属字幕页；将手机横置在主屏下方时会自动切换为左字幕、右记录的影院分栏布局。
- 若扫码后无法加载，右键以管理员身份运行项目根目录的 `放行局域网防火墙(管理员).bat`，或在「手机字幕」弹窗中切换其他局域网网卡 IP。
- 如果不需要局域网访问，可将 `settings.json` 中的 `lan_access` 设为 `false`，或启动时传入 `--host 127.0.0.1`。

### 布局编辑
- 点击顶部「布局编辑」进入自由布局：拖动分区标题栏移动，拖动右 / 下边缘或右下角缩放；按住 `Alt` 可临时取消磁吸对齐。
- 布局变更会写入 `settings.json`，下次启动自动恢复；「恢复默认自动排版」切回流式布局。
- 独立窗口默认尺寸为 `1180×2100`，适配 1440×2560 竖屏；如需调整可修改 `main.py` 中 `_open_app_window` 的 `--window-size`。

## 配置文件

`settings.json` 位于项目根目录，首次运行时自动创建，界面上的修改会立即写回；仓库中提供了 `settings.example.json` 作为参考。

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `gamesub_dir` | string | `<项目目录>/GameSub` | GameSub 根目录，需包含 `runtime/python.exe` 与 `resources.json` |
| `input_device` | string | `auto` | `auto`、`input:<设备名>` 或 `loopback:<设备名>` |
| `output_device` | string | `system_default` | `system_default` 或 `output:<设备名>` |
| `passthrough_enabled` | bool | `true` | 是否启用低延迟监听直通 |
| `passthrough_volume` | number | `1.0` | 直通音量，范围 `0.0–1.5` |
| `passthrough_muted` | bool | `false` | 直通静音 |
| `passthrough_latency_ms` | int | `30` | 直通缓冲，范围 `15–150` ms |
| `language` | string | `zh-Hans` | 字幕库语种：`zh-Hans` / `zh-Hant` |
| `display_mode` | string | `bilingual` | 显示模式：`bilingual` / `zh` / `source` |
| `font_scale` | string | `lg` | 字号：`sm` / `md` / `lg` / `xl` |
| `offset_ms` | int | `0` | 字幕时间偏移，范围 `-3000–3000` ms |
| `npc_mode` | string | `precision` | 路人识别策略：`precision` / `completion` |
| `channels.radio` / `.music` / `.npc` / `.police` | bool | `true` | 各频道开关 |
| `police_detail` | bool | `true` | 是否显示警方情报卡 |
| `show_history` | bool | `true` | 保留字段，当前前端恒显示历史面板 |
| `history_order` | string | `bottom` | 字幕记录排序：`bottom`（最新在底部）或 `top`（最新在顶部） |
| `lan_access` | bool | `true` | 是否默认绑定 `0.0.0.0` 允许局域网手机访问 |
| `auto_start` | bool | `true` | 启动时是否自动开始监听 |
| `port` | int | `18765` | 本地 HTTP 端口，范围 `1024–65535` |
| `layout.mode` | string | `flow` | `flow` 自动排版或 `free` 自由布局 |
| `layout.panels` | object | `{}` | 四个分区的 `{x, y, w, h, z}` 矩形 |

### HTTP API

服务默认绑定局域网地址（`0.0.0.0`）且无鉴权，请仅在受信任的家庭 / 局域网中使用，切勿映射到公网；如无需手机访问，可将 `lan_access` 设为 `false` 或传入 `--host 127.0.0.1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/mobile` | 手机专属 OLED 实时字幕页（别名：`/m`、`/phone`） |
| GET | `/api/state` | 返回完整状态：配置、音频状态、识别快照、设备列表、局域网信息 |
| GET | `/api/devices` | 重新枚举 WASAPI 输入 / 回环 / 输出设备 |
| GET | `/api/network` | 刷新并返回局域网 IP 列表及手机 / 桌面访问地址 |
| GET | `/api/qr.svg` | 离线生成访问链接的 SVG 二维码（可选查询参数 `?url=`） |
| GET | `/api/events` | SSE 状态流；无事件时约每 5 秒发送一次保活注释 |
| POST | `/api/start` | 启动音频采集与识别 |
| POST | `/api/stop` | 停止音频采集与识别 |
| POST | `/api/config` | 增量更新配置（`layout` 为整体替换），返回最新状态 |
| POST | `/api/reset` | 清除当前锁定与警情状态，重新识别 |
| POST | `/api/history/clear` | 清空最近字幕记录 |
| POST | `/api/demo` | `{"enabled": true \| false}` 开启或关闭演示预览 |

## 项目结构

```
.
├── main.py                      # 入口：路径引导、参数解析、HTTP 服务、应用窗口
├── app/
│   ├── audio_router.py          # WASAPI 采集、直通输出、漂移补偿环形缓冲
│   ├── gamesub_bridge.py        # GameSub veyra-worker 子进程桥接（VASR v2）
│   ├── config_store.py          # 配置加载、校验、原子写入
│   ├── lan_qr.py                # 局域网 IP 发现与零依赖离线 QR 二维码生成
│   └── server.py                # 本地 HTTP + SSE 服务与 AppController
├── web/
│   ├── index.html               # 桌面端单页界面结构（含布局编辑与扫码弹窗）
│   ├── mobile.html              # 手机端专属 OLED 实时字幕页（横竖屏自适应）
│   ├── styles.css               # 深色竖屏主题、自由布局与弹窗样式
│   └── app.js                   # SSE 订阅、渲染、布局编辑、扫码与设置交互
├── docs/
│   └── images/                  # README 演示截图
├── settings.example.json        # 配置示例
├── 启动GTA6电台字幕.bat          # 带终端日志的一键启动
├── 静默启动GTA6电台字幕.vbs      # 无窗口静默启动
├── 放行局域网防火墙(管理员).bat  # 一键添加 Windows 防火墙 TCP 18765 放行规则
├── .gitignore / .gitattributes
├── LICENSE                      # Apache License 2.0
├── NOTICE                       # 版权与出处归属声明
├── README.md                    # 中文说明（默认）
└── README.en.md                 # English README
```

## 常见问题

**Q：电平条不动，也没有字幕？**
A：先确认输入设备选择正确。常见原因包括：接的是显示器音频而非采集卡、USB 声卡被系统静音、PS5 输出格式超出采集设备支持范围（部分设备仅接受 48 kHz 立体声）。

**Q：提示「未找到 GameSub 内置 Python 运行时」或「GameSub 目录不存在」？**
A：`GameSub/` 未放置完整，或 `settings.json` 中的 `gamesub_dir` 指向了旧路径。将完整分发包放到项目根目录，或在「设置 → GameSub 语音库路径」重新指定。

**Q：声音有回声或重复播放？**
A：通常是 Windows「侦听此设备」与本工具直通同时开启。关闭 Windows 侦听，保留内置直通即可。

**Q：端口 18765 被占用？**
A：程序会自动尝试随机空闲端口，终端日志会打印实际地址；也可以在 `settings.json` 中修改 `port`。

**Q：关闭窗口后后台还在跑？**
A：只有带 `--exit-with-window` 启动时才会随窗口退出（两个启动脚本默认带上）。直接运行 `python main.py` 时请用 `Ctrl+C` 结束，否则后台服务会继续驻留。

**Q：手机扫码后打不开页面？**
A：先确认手机与电脑连在同一局域网（非手机蜂窝网络或访客隔离 Wi-Fi）；其次双击运行 `放行局域网防火墙(管理员).bat` 放行 TCP `18765` 端口；若电脑有多张网卡，可在「手机字幕」弹窗中切换其他局域网 IP 再试。

**Q：为什么仓库里没有 `GameSub/` 和 `settings.json`？**
A：前者是 7 GB+ 的第三方分发包，不适合也不应进入 Git 仓库；后者包含本机绝对路径和个人布局，属于运行时产物。仓库提供 `settings.example.json` 作为参考。

## 隐私与声明

- 所有处理均在本机完成：音频不上传、字幕库在本地、二维码离线生成，代码中不包含遥测或外部联网请求。为支持手机看字幕，HTTP 服务默认监听局域网 `0.0.0.0`（可通过 `lan_access: false` 或 `--host 127.0.0.1` 限制为仅本机回环）。
- 本项目与 Rockstar Games、Take-Two Interactive、Sony Interactive Entertainment 无任何关联；GTA6、PlayStation 等为其各自权利人的商标。
- `GameSub/` 语音库及其内嵌运行时的权利归上游作者及贡献者所有。本仓库不包含、不重新分发，也不对其获取渠道负责；官方获取渠道见[关于 GameSub 语音库](#官方获取渠道)，使用者需自行确保所持语音库的获取与使用符合当地法律及上游许可。
- 本项目按「现状」提供，不附带任何明示或暗示的担保，使用风险由使用者自行承担。

## 许可协议

本项目以 [Apache License 2.0](LICENSE) 开源：允许他人使用、修改、再分发（含商业用途），但必须履行署名义务：

- 保留 `LICENSE`、`NOTICE` 文件以及源码中的版权声明；
- 修改过的文件需注明已作修改；
- 在衍生作品中保留出处说明：https://github.com/0001c/gta6-subtitle-monitor ，版权归 `0001c` 所有。

完整条款以 [LICENSE](LICENSE) 为准。`GameSub/` 等第三方组件不在本许可范围内，其权利仍归各自权利人所有。

## 第三方组件

- 运行依赖：`numpy`、`sounddevice`、`pyaudiowpatch`（随 GameSub `libs/` 分发，或自行 `pip install`）。
- 语音库与字幕数据：由 [Veyra-LocalizationPlus](https://github.com/liusihang/Veyra-LocalizationPlus) 上游项目发布（GPL-3.0），配套字幕包见 [GTAVI-LocalizationPlus-Translations](https://github.com/liusihang/GTAVI-LocalizationPlus-Translations)。
- 语音指纹算法基于 Dan Ellis / Columbia University / Google 的 `audfprint`（MIT 许可，许可文本见 GameSub `licenses/LICENSE-audfprint.txt`）。
