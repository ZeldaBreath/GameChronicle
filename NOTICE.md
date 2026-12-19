# Third-Party Notices & Intellectual Property Statement
# 第三方组件、商标与版权声明

GameChronicle is an independent, non-commercial personal game chronicle tool. This project is **not affiliated with, endorsed by, or sponsored by** any of the third-party platforms, game publishers, music rights holders, emulator teams, or character IP owners mentioned below.

---

## 1. 游戏平台、数据、封面与模拟器免责声明

- 本软件代码仓库及 Release 发行包**不包含**任何第三方商业游戏封面、截图、商业音频文件、商业游戏 ROM、主机 BIOS、模拟器可执行文件、商业 3D 角色模型或付费游戏资源。
- 所有游戏封面、实体盒绘、媒体/社区评分、试听片段及公开 MIDI 曲谱均由用户在本地运行时自行通过公开接口或用户本人账号实时拉取，并仅缓存于本地 `.gitignore` 忽略目录 `data/` 下，仅供用户个人非商业学习与记录使用。
- 内置「模拟器中心」仅在用户明确点击下载时，直接从各开源模拟器项目官方 GitHub Releases 或官方发布渠道拉取发行版；本项目不对第三方模拟器二进制文件进行二次分发，亦不提供任何受版权保护的 BIOS 或游戏 ROM。
- 可选的零注入性能监测（FPS / 1% Low）仅在用户本机已安装官方数字签名版 PresentMon（如 NVIDIA FrameView SDK 或 Intel PresentMon）时通过 ETW 只读方式调用，零 DLL 注入。
- Steam、PlayStation (PSN)、Xbox / Microsoft Store、Nintendo Switch、Epic Games、GOG、Ubisoft、EA、Battle.net、Riot / WeGame、Metacritic、OpenCritic、IGN、GameSpot、Famitsu、Edge、IGDB、Bangumi、豆瓣、Backloggd、SteamGridDB、LaunchBox、GameTDB、Libretro、Apple Music、Deezer、VGMusic、FreeMidi 等名称及商标均归其各自权利人所有。

## 2. 音频合成与公开曲谱说明

- 本项目内置的节奏音游（`web/vocaloid_engine.js` / `web/secret_arcade.js`）全部采用 **纯浏览器 Web Audio API 数学共振峰算法实时合成**，**不包含任何商业虚拟歌姬音源采样、商业声库文件或受版权保护的完整音乐音频**。
- 界面中提及的声线与编曲风格名称仅作为音色/调音参数的风格参考与致敬描述，不代表与 Yamaha Corporation、Crypton Future Media、Vsinger 或任何音乐制作人存在授权或隶属关系。
- 免费公开 MIDI 曲谱由用户端直接向公开曲谱站（VGMusic / FreeMidi）或用户本地导入的 `.mid` 文件读取，相关曲谱著作权归原作者及权利人所有。

## 3. 原创主题插画、雪窗伙伴素材与本地自定义模型

- 仓库内置的 4 套原创主题插画（`web/themes/*.webp`）、Live2D 风格雪窗伙伴分层图像与素材（`web/mascots/`）、多层动态角色渲染代码（`web/secret_3d_girl.js`）以及原创合成参考音频（`web/mascots/*.wav`、`*.ogg`）均为面向本项目的 100% 原创内容，**不包含任何第三方 BOOTH / VRChat 商业 3D 模型网格、贴图、骨骼文件或第三方商业声优录音**。
- 用户若通过「本地模型导入槽位（BYO-VRM / GLB）」自行导入个人购买或创作的 `.vrm` / `.glb` 模型，文件仅存储于 `.gitignore` 忽略目录 `data/models/` 中；请务必严格遵守原模型的授权协议（如 VN3 License / BOOTH 禁止再配布条款），切勿将受版权保护的第三方商业模型提交至公开仓库或重新分发。

## 4. 开源软件依赖与归属声明

本项目运行及打包涉及以下开源组件（各自遵循其原始开源协议）：

### 4.1 随仓库附带的前端 3D 渲染库（`web/vendor/`）
- **[Three.js](https://threejs.org/) (r169)**（`three.module.min.js`、`GLTFLoader.js`、`BufferGeometryUtils.js`）
  - Copyright (c) 2010–2024 Three.js Authors — **MIT License**
- **[@pixiv/three-vrm](https://github.com/pixiv/three-vrm)**（`three-vrm.module.min.js`）
  - Copyright (c) 2019–2024 pixiv Inc. — **MIT License**

### 4.2 Python 核心运行时依赖（用户本地 `.venv/` 动态安装，详见 `requirements.txt`）
- **FastAPI**（MIT）、**Uvicorn**（BSD-3-Clause）、**Pydantic**（MIT）、**python-multipart**（Apache-2.0）
- **httpx** & **socksio**（BSD-3-Clause）、**Pillow**（MIT-CMU）、**mss**（MIT）、**psutil**（BSD-3-Clause）、**pywin32**（PSF）
- **pystray**（LGPL-3.0）、**edge-tts**（LGPL-3.0 / MIT）
- **imageio-ffmpeg**（BSD-2-Clause；其上游 Wheel 随附用于本地视频抽帧与音频编码的 FFmpeg 静态二进制，遵循上游 FFmpeg 对应 LGPL/GPL 许可条款）

### 4.3 可选按需安装的本地 GPU 语音引擎与外部接口（不随本仓库或 Release 打包）
- **[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)**（`Qwen/Qwen3-TTS-12Hz-1.7B-Base` / `0.6B-Base`，Alibaba Qwen Team — **Apache-2.0 License**），以及运行于隔离环境 `data/local_tts/venv/` 中的 **PyTorch**（BSD-3-Clause）、**qwen-tts**、**soundfile**（BSD-3-Clause）、**NumPy**（BSD-3-Clause）。仅在用户拥有 ≥ 4 GB NVIDIA 显卡并主动启用时于本地按需下载安装。
- **[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)**（k2-fsa — **Apache-2.0 License**）与 **[SenseVoiceSmall](https://github.com/FunAudioLLM/SenseVoice)**（FunAudioLLM / Alibaba — **Apache-2.0 License**）：可选按需安装的纯 CPU 离线语音听写组件（0 显存占用，仅存于 `data/local_asr/`）。
- 可选用户自配外部服务：Google Gemini API、OpenAI 兼容接口、本地 Ollama、本地 VOICEVOX（均由用户自行配置与承担对应服务条款）。

### 4.4 本软件自身许可
- 详见根目录 [LICENSE](./LICENSE)：源代码采用 **PolyForm Noncommercial License 1.0.0**，原创文档与视觉/音频素材采用 **CC BY-NC-SA 4.0**（**严禁商用**）。
