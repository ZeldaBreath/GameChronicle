# GameChronicle · Windows 游戏历程记录与 AI 评测 (`v1.0.1`)

> **⚖ 开源协议与严禁商用声明**：本项目源代码采用 [PolyForm Noncommercial 1.0.0](./LICENSE) 协议，原创文档、主题插画与视觉/音频素材采用 **CC BY-NC-SA 4.0** 协议开放。欢迎个人学习、自用与非商业二创，**严禁任何形式的商业用途**（含付费打包倒卖、商业 SaaS、去署名转卖或集成至商业软件）。第三方组件归属与免责声明请见 [NOTICE.md](./NOTICE.md)。

一款纯本地运行的 Windows 游戏编年史工具：**自动监听游戏进程 → 按游戏独立调频截屏（默认 20 秒）→ 智能去重 → 支持历史截图目录与已存录像抽帧 → 多模态 AI 总结历程 & 写评测小作文 → Steam Replay Strip 风格多时间段回顾海报一键导出**。

---

## 核心特性

1. **反作弊绝对安全 & 零注入性能遥测**：
   - 纯 Win32 窗口坐标 + `mss` 桌面抓帧，**零 DLL 注入、零内存读取**（安全兼容 EAC / BattlEye / VAC / Vanguard / ACE）。
   - 支持低开销硬件遥测（NVML 显卡温度/显存/占用 + CPU，可选调用系统已安装的官方签名 PresentMon ETW 获取帧率与 1% Low）。
2. **默认 20s 截屏 + 每款游戏独立调频**：
   - 全局默认每 20 秒自动截屏 + 64 位 dHash 画面去重，每款游戏均可单独定制频率（10s/20s/45s/60s/120s 或关闭，竞技电竞类自动推荐 10s）；游戏中随时按全局热键 `Ctrl+Alt+S` 无视去重抓拍高清高光瞬间。
3. **全平台游戏库聚合与细分机种识别**：
   - 支持 **Steam、PlayStation（自动识别 PS5 / PS4 / PSV）、Nintendo Switch（自动识别 Switch / NS2）、Xbox / XGP（自动区分 XSX / Xbox One / PC XGP）、Epic Games、GOG、Ubisoft Connect、EA App、Battle.net、WeGame** 以及 20+ 复古模拟器机种（FC/SFC/MD/GB/GBA/PS1/PS2/SS/DC/NGC/Wii/3DS/街机等）的游玩时长、成就奖杯与实体盒绘封面聚合；
   - 内置 **「模拟器中心」**（支持本地 ROM/天马目录扫描与主流开源模拟器一键下载安装），支持跨平台多版本智能合并与「从运行中窗口一键选取」接入任意单机/模拟器。
4. **7 档游戏口碑评分（UR ~ D）与统一「智能整理」**：
   - 聚合 **17 个国际权威媒体、商店与社区评分源**（Metacritic 媒体与玩家、OpenCritic、SteamDB 算法、IGN、GameSpot、Fami通、Edge、IGDB、Backloggd、Bangumi、LaunchBox 及各主机商店等），媒体与玩家社区双校验定级 **UR / SSR / SR / R / N / C / D** 七档口碑稀有度。
   - **「智能整理」一站式并发工作台**：一键并发补全多源评分、社区/AI 分类标签、多语言搜索别名、游戏简介，并自动配置本机 PC / PC XGP / 模拟器直启路径（智能跳过纯主机实机游戏）。
5. **OBS 采集卡主机游戏专属模式**：
   - 支持绑定 OBS 主窗口或「窗口投影 / 全屏投影」，提供 **后台非焦点窗口持续截屏**（手柄玩 Switch / NS2 / PS5 时切回聊天或看攻略不漏帧）与 **OBS 边缘裁剪可视化预览**。
6. **可选历史目录 + 已存游戏录像解析**：
   - 零拷贝索引多个本地历史目录（绝不改动原图/原视频），支持 Switch 相册、NVIDIA 录屏、Steam 截图、OBS 录像自动聚类成游玩历程。
   - 内置 `ffmpeg`（`imageio-ffmpeg`），直读硬盘解析 `.mp4 / .mkv / .mov / .webm / .avi / .flv / .ts`，自动读取真实时长、并发关键帧抽帧去重，并支持在面板内直接播放原视频。
7. **双层多模态 AI（支持 2×2 拼图低成本看全帧）**：
   - 支持 **Google Gemini 原生 API**、**OpenAI 兼容 API**（DeepSeek / OpenRouter / SiliconFlow / OneAPI 等）及 **本地 Ollama**，支持 HTTP / SOCKS5 代理与一键测试连接。
   - **2×2 拼图看全帧**：将每 4 张过程图拼为 1 张带时间戳大图（默认单次最多 40 组 = 160 帧 + 全部原图高光），Token 成本直降 4 倍。
   - **独立「评测文集」工作台**：既可基于已有游戏，也可直接指定任意本地截图/录像文件夹，一键生成 **深度长评 / 群聊安利短评 / 老玩家毒舌锐评 / 私人温情回忆录**，支持复制与导出 `.md`。
8. **Steam Replay Strip 风格多时间段回顾 + 冒险者公会 + 4 套原创插画主题**：
   - 支持 **近 7 天 / 本月 / 本季度 / 今年 / 全部历程 / 自定义日期区间** 自由切换与高清 PNG 长图一键导出。
   - 内置 **冒险者公会**（200 项数据驱动称号、72 项软件成就、AI 专属称号、人生必玩 3×3 九宫格与今日命运扭蛋机），并提供 4 套原创手绘插画主题（默认「蓝染浮世绘」）、自定义壁纸与自由卡片布局。
9. **内置安全更新、版本回退与双通道下载**：
   - 支持自定义自动截屏与回顾海报导出目录，内置 GitHub Releases 自动检测更新与**安全回退到历史稳定版本**（同时兼容 Release ZIP 与 Git 安装方式），更新/回退前自动创建 WAL-safe SQLite 数据库快照；
   - 引擎与资源下载均支持**直连 ↔ 代理双通道自动探测切换**，国内与海外网络环境均可顺畅使用。

---

## 快速开始（`v1.0.1`）

### 环境要求
- **操作系统**：Windows 10 / 11（64 位）
- **浏览器**：Chrome / Microsoft Edge / Firefox / Brave 等主流现代桌面浏览器均可原生支持
- **Python**：Python 3.10+（推荐 **Python 3.11+**），请前往 [python.org/downloads](https://www.python.org/downloads/) 安装，并在安装向导底部勾选 **`Add python.exe to PATH`**。

### 方式一：下载 Release 压缩包，双击即用（推荐）
1. 前往 [GitHub Releases](https://github.com/ZeldaBreath/GameChronicle/releases) 下载最新主程序包（`GameChronicle-v1.0.1.zip` 或 `Source code (zip)`），解压至任意本地目录（**完整支持中文路径与空格**，例如 `D:\工具\GameChronicle`）。
   - **可选离线语音资源包免手动解压**：若同时下载了离线语音包（`*-rinne-voice-pack.zip`，位于 `v1.0.0` Release 附件，全版本通用），**无需手动解压**——直接留在主程序同级目录或放入根目录，启动脚本会自动识别并静默解压到正确位置（也可启动后在软件内一键在线下载并自动解压）。
2. 双击目录中的 **`start_gamechronicle.bat`**（或 **`start_silent.vbs`**）：
   - **首次运行会自动创建本地隔离虚拟环境 `.venv`、安装全部运行依赖，并自动解压同级/根目录下的离线语音资源包**（约 1~3 分钟；若官方 PyPI 访问缓慢或超时，脚本会自动切换国内镜像源重试）。
   - 初始化完成后会自动在系统托盘常驻图标，并自动打开浏览器访问 `http://127.0.0.1:18765`。
   - 之后每次双击都会秒开静默启动，无黑框弹窗。
3. 如需查看控制台日志或排查问题，双击 **`start_debug.bat`** 即可。

### 方式二：Git 克隆安装（适合开发者 / 跟随主分支更新）
```powershell
git clone https://github.com/ZeldaBreath/GameChronicle.git
cd GameChronicle
```
克隆完成后直接双击 **`start_gamechronicle.bat`** 自动初始化并启动，或手动创建虚拟环境：
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

---

## 可选配置说明

### 1. AI API 配置（可选，不配置也可完整使用核心功能）
- **零 Key 可用**：进程监听、自动截屏去重、全平台时长/成就同步、17 源口碑评分、模拟器中心、冒险者公会与回顾海报导出均**无需任何 AI API Key** 即可 100% 本地使用。
- **启用 AI 功能**：打开网页端右上角 **「设置与 AI」**，填入你自己的 Google Gemini API Key、OpenAI 兼容接口（或本地 Ollama `http://127.0.0.1:11434/v1`），按需填写本地代理（如 `http://127.0.0.1:7890` 或 `socks5://127.0.0.1:7890`），点击「测试连接」即可开启 AI 历程总结、深度评测写作与智能整理增强。

### 2. 本地 GPU 离线语音引擎（可选扩展）
- 为保持核心发行包极致轻量，主程序 `.venv` **不捆绑 PyTorch 等大型深度学习依赖**，无独显或核显电脑亦可开箱流畅运行。
- 若本机配备 **NVIDIA 独立显卡（≥ 4 GB 显存，推荐 ≥ 8 GB）**，软件额外支持基于开源 **Qwen3-TTS（提供 0.6B 轻量 / 1.7B 旗舰两档模型自适应选择）** 的可选隔离式本地 GPU 语音合成环境（独立存放于 `data/local_tts/`，并在检测到游戏运行时自动暂停与释放全部显存，确保游戏零掉帧）。

---

## 本地数据与隐私说明

- **100% 本地优先、零遥测上报**：所有个人游玩记录、截图、账号凭证与 AI API Key 均仅保存在本地 `data/` 目录（已在 `.gitignore` 中严格排除，绝不会上传至任何第三方服务器）：
  - `data/chronicle.db`：SQLite 本地数据库（游玩记录、评测、设置与缓存）
  - `data/screenshots/`：默认自动截屏与高光目录（可在设置页自定义）
  - `data/exports/`：默认高清回顾长图导出目录（可在设置页自定义）
  - `data/covers/`：游戏封面、自定义壁纸与用户头像
  - `data/backups/`：更新或版本切换前自动留存的 SQLite 安全快照
  - `data/gamechronicle.log`：静默启动日志
  - `data/local_tts/`：（可选）本地 GPU 语音引擎隔离环境与模型权重缓存

---

## 版权与开源协议（严禁商用）

- 本项目遵循 [LICENSE](./LICENSE)（源代码 **PolyForm Noncommercial 1.0.0** + 原创文档/视觉/音频素材 **CC BY-NC-SA 4.0**），**仅供个人学习、自用与非商业交流，严禁任何形式的商业使用与盈利性分发**。
- 第三方平台商标、数据源、前端 3D 库（Three.js / `@pixiv/three-vrm`）、Python 生态依赖及可选本地模型归属与合规声明请参阅 [NOTICE.md](./NOTICE.md)。
