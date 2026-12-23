# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格。

## [1.0.0] - 2026-12-23

### 新增

- 三棋合一：中国象棋、国际象棋、五子棋，纯 Python 规则引擎（`engines/`）。
  - 中国象棋：ICCS 字母+数字坐标，完整棋子走法、将死、困毙、三次重复与 60 回合和棋。
  - 国际象棋：坐标（UCI）与标准代数记法（SAN），支持王车易位、吃过路兵、升变、
    将死、逼和、子力不足、50 回合与三次重复和棋。
  - 五子棋：`A–O / 1–15` 坐标，无禁手自由规则，棋盘大小 5~25 可配置。
- 双人（PVP）与人机（PVE）模式；人机内置三棋 AI（不依赖外部模型服务）。
- 文字棋盘与 Pillow PNG 图片棋盘（含坐标标注、上一步高亮、被将军“将”徽标）；
  Pillow 不可用时自动回退文字棋盘。
- 每局唯一 6 位编号：`#` 开头，由数字与大小写字母组成并保证混合。
- 按用户 UID 区分玩家身份与操作权限；双人对局走棋必须 @机器人 并发送坐标。
- 插件 Web 页面（`views/games/`）：查看对局编号、状态、玩家与棋盘，
  控制 UMO 开关（默认关闭，持久化保存）。
- Web API：`GET /state`、`POST /settings`、`GET /game?id=...`（通过
  `context.register_web_api` 注册）。
- 插件后台配置：`gomoku_board_size`、`default_render`、`umo_enabled`。
- 适配 OneBot v11（aiocqhttp）、QQ 官方机器人（qq_official / qq_official_webhook）、
  个人微信（weixin_oc）。
- 对局 JSON 持久化（原子写入），重启保留；单元测试覆盖引擎、存储、插件、渲染与打包校验。

### 说明

- 中国象棋 / 国际象棋 AI 为轻量搜索，适合休闲对弈。
- 五子棋采用无禁手自由规则。
