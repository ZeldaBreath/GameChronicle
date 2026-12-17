# Third-Party Notices & Intellectual Property Statement
# 第三方组件、商标与版权声明

GameChronicle is an independent, non-commercial personal game chronicle tool. This project is **not affiliated with, endorsed by, or sponsored by** any of the third-party platforms, game publishers, music rights holders, or character IP owners mentioned below.

---

## 1. 游戏平台、数据与封面来源免责声明

- 本软件代码仓库**不包含**任何第三方商业游戏封面、截图、音频文件、游戏 ROM、商业 3D 角色模型或付费游戏资源。
- 所有游戏封面、实体盒绘、媒体/社区评分、试听片段及公开 MIDI 曲谱均由用户在本地运行时自行通过公开接口或用户本人账号实时拉取，并仅缓存于本地 `.gitignore` 忽略目录 `data/` 下，仅供用户个人非商业学习与记录使用。
- Steam、PlayStation (PSN)、Xbox / Microsoft Store、Nintendo Switch、Epic Games、GOG、Ubisoft、EA、Riot / WeGame、Metacritic、OpenCritic、Bangumi、SteamGridDB、Libretro、Apple Music、Deezer、VGMusic、FreeMidi 等名称及商标均归其各自权利人所有。

## 2. 隐藏街机厅音游与语音合成说明

- 本项目内置的节奏音游（`web/vocaloid_engine.js` / `web/secret_arcade.js`）全部采用 **纯浏览器 Web Audio API 数学共振峰算法实时合成**，**不包含任何商业虚拟歌姬音源采样、商业声库文件或受版权保护的完整音乐音频**。
- 界面中提及的声线与编曲风格名称仅作为音色/调音参数的风格参考与致敬描述，不代表与 Yamaha Corporation、Crypton Future Media、Vsinger 或任何音乐制作人存在授权或隶属关系。
- 免费公开 MIDI 曲谱由用户端直接向公开曲谱站（VGMusic / FreeMidi）或用户本地导入的 `.mid` 文件读取，相关曲谱著作权归原作者及权利人所有。

## 3. 看板娘立绘、原创 3D 渲染与本地自定义素材

- 仓库内置的 2D/3D 风格看板娘静态头像（`web/mascots/`）及隐藏 3D 三渲二角色（`web/secret_3d_girl.js` 程序化几何与画布纹理）均为面向本项目的 100% 原创内容，**不包含任何第三方 BOOTH / VRChat 商业 3D 模型网格、贴图或骨骼文件**。
- 用户若通过「本地模型导入槽位（BYO-VRM / GLB）」自行导入个人购买或创作的 `.vrm` / `.glb` 模型，文件仅存储于 `.gitignore` 忽略目录 `data/models/` 中；请务必严格遵守原模型的授权协议（如 VN3 License / BOOTH 禁止再配布条款），切勿将受版权保护的第三方商业模型提交至公开仓库或重新分发。

## 4. 开源软件依赖

本项目运行依赖以下开源生态组件（各自遵循其原始 MIT / BSD / Apache-2.0 / PSF 等开源协议）：
- **Python 生态**：FastAPI、Uvicorn、Pydantic、httpx、Pillow、mss、pystray、imageio-ffmpeg、psutil 等（详见 `requirements.txt`）。
- **前端 3D 渲染引擎**：[Three.js](https://threejs.org/)（MIT License）与 [@pixiv/three-vrm](https://github.com/pixiv/three-vrm)（MIT License），均打包自官方 MIT 发行版并置于 `web/vendor/`。
- **本软件自身**：详见根目录 [LICENSE](./LICENSE)（**严禁商用**）。
