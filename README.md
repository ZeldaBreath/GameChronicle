# GameChronicle · Windows 游戏历程记录与 AI 评测

> **⚖ 开源协议与严禁商用声明**：本项目源代码采用 [PolyForm Noncommercial 1.0.0](./LICENSE) 协议，原创文档与视觉素材采用 **CC BY-NC-SA 4.0** 协议开放。欢迎个人学习、自用与非商业二创，**严禁任何形式的商业用途**（含付费打包倒卖、商业 SaaS、去署名转卖或集成至商业软件）。第三方商标与数据免责请见 [NOTICE.md](./NOTICE.md)。

一款纯本地运行的 Windows 游戏编年史工具：**自动监听游戏进程 → 按游戏独立调频截屏（默认 20 秒）→ 智能去重 → 支持已存视频抽帧与历史截图目录 → 多模态 AI 总结历程 & 写评测小作文 → Steam Replay Strip 风格多时间段回顾海报一键导出**。

---

## 核心特性

1. **反作弊绝对安全**：纯 Win32 窗口坐标 + `mss` 桌面抓帧，**零 DLL 注入、零内存读取**（安全兼容 EAC / BattlEye / VAC / Vanguard）。
2. **默认 20s 截屏 + 每款游戏独立调频**：全局默认每 20 秒自动截屏 + 64 位 dHash 画面去重，每款游戏均可单独定制频率（10s/20s/45s/60s/120s 或关闭）；游戏中随时按全局热键 `Ctrl+Alt+S` 无视去重抓拍高清高光瞬间。
3. **全平台 PC 游戏库一键扫描**：内置全平台扫描器，一键发现本机 **Steam、Epic Games、GOG、Xbox / XGP、Ubisoft Connect、EA App、Battle.net、WeGame** 等游戏及进程与本地封面；同时支持「从运行中窗口一键选取」接入任意单机、模拟器（进程 + 窗口标题双匹配）。
4. **OBS 采集卡主机游戏专属模式**：支持绑定 OBS 主窗口或「窗口投影 / 全屏投影」，提供 **后台非焦点窗口持续截屏**（手柄玩 Switch / NS2 / PS5 时切回聊天或看攻略不漏帧）与 **OBS 边缘裁剪可视化预览**。
5. **可选历史目录 + 已存游戏录像解析**：
   - 可随时增删与勾选多个本地历史目录（默认自带内置目录，零拷贝索引绝不改动原图/原视频），支持 Switch 相册、NVIDIA 录屏、Steam 截图、OBS 录像等自动聚类成游玩历程。
   - 内置 `ffmpeg`（`imageio-ffmpeg`），直读硬盘解析 `.mp4 / .mkv / .mov / .webm / .avi / .flv / .ts`，自动读取真实时长、并发关键帧抽帧去重，并支持在面板内直接播放原视频。
6. **双层多模态 AI（支持 Gemini 4 思考深度 & 2×2 拼图）**：
   - 支持 **Google Gemini 原生 API**（默认视觉 `gemini-4-hydrogen` / 旗舰写作 `gemini-4-neon`，均支持独立调节思考深度 `MINIMAL / LOW / MEDIUM / HIGH / XHIGH`）与 **OpenAI 兼容 API**，支持 HTTP 代理与一键测试连接。
   - **2×2 拼图低成本看全帧**：将每 4 张过程图拼为 1 张带时间戳大图（默认单次最多 40 组 = 160 帧 + 全部原图高光），Token 成本直降 4 倍。
   - **独立「评测文集」工作台**：无需重新导入游戏，既可基于已有游戏，也可直接指定任意本地截图/录像文件夹，一键生成 **深度长评 / 群聊安利短评 / 老玩家毒舌锐评 / 私人温情回忆录**，支持复制与导出 `.md`。
7. **Steam Replay Strip 风格多时间段回顾 + 持久化缓存**：
   - 支持 **近 7 天 / 本月 / 本季度 / 今年 / 全部历程 / 自定义日期区间** 自由切换，各时间段独立缓存 AI 金句与阶段总结。
   - 服务端纯 Pillow 渲染高清 PNG 长图一键导出（含封面拼贴顶部、AI 金句、双大指标卡、TOP 3 三连卡 + TOP 4–10、平台占比、六维「玩出真我」雷达图、三色发行年代环图、活跃柱状图与时段最爱）。
8. **自定义本地存储目录**：支持在「设置与 AI」中自由修改自动截屏保存目录与回顾海报导出目录，且完全兼容旧目录历史数据。

---

## 环境安装与启动

### 1. 克隆并初始化虚拟环境（Windows, Python 3.11+）
```powershell
git clone git@github.com:ZeldaBreath/GameChronicle.git
cd GameChronicle
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. 启动方式
- **无黑框后台托盘启动（推荐）**：双击 `start_silent.vbs` 或 `start_gamechronicle.bat`
- **带控制台日志调试启动**：双击 `start_debug.bat`
- 启动后会自动在浏览器打开 `http://127.0.0.1:18765`，并在系统托盘常驻图标。

---

## 本地数据说明
所有个人数据均默认存储在本地 `data/` 目录（已在 `.gitignore` 中排除，不会上传至 Git）：
- `data/chronicle.db`：SQLite 本地数据库（游玩记录、评测、设置与缓存）
- `data/screenshots/`：默认自动截屏与高光目录（可在设置页自定义）
- `data/exports/`：默认高清回顾长图导出目录（可在设置页自定义）
- `data/covers/`：游戏封面与用户头像
- `data/gamechronicle.log`：静默启动日志
- `data/backups/`：更新或版本切换前自动留存的 SQLite 数据库安全快照

---

## 版权与开源协议（严禁商用）

- 本项目遵循 [LICENSE](./LICENSE)（**PolyForm Noncommercial 1.0.0** + **CC BY-NC-SA 4.0**），**仅供个人学习、自用与非商业交流，严禁任何形式的商业使用与盈利性分发**。
- 第三方平台商标、封面/评分数据源、音游纯数学合成器及素材合规声明请参阅 [NOTICE.md](./NOTICE.md)。
