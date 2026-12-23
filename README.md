# 三棋合一 · AstrBot 插件（astrbot_plugin_3chess）

一个 AstrBot 插件，聚合 **中国象棋、国际象棋、五子棋** 三种棋类玩法：

- 三种棋均可选择；**双人（PVP）/ 人机（PVE）**；**文字 / 图片** 棋盘显示可选。
- 棋子移动与落子采用 **字母 + 数字** 坐标定位，并遵循各棋专业术语与规则。
- 每局对局有唯一的 6 位编号：`#` 开头，由数字、大小写英文字母组成（例如 `#Ab3xK9`）。
- 严格按用户 **UID** 区分玩家与操作权限；双人对局走棋必须 **@机器人** 并发送坐标才会执行。
- 适配 **OneBot v11（aiocqhttp）**、**QQ 官方机器人（qq_official / qq_official_webhook）**、**个人微信（weixin_oc）**。
- 提供插件 **Web 页面（WebUI → 扩展 → 三棋对局）**：查看所有对局编号与状态、查看棋盘，并控制 **UMO 开关**（默认关闭）。
- 插件后台设置可调节 **五子棋棋盘大小（5~25，默认 15×15）** 与默认棋盘显示方式。
- 对局状态持久化保存，重启不丢失；开源协议为 MIT。

## 环境要求

| 项目 | 要求 |
| --- | --- |
| AstrBot | `>=4.30.0,<5`（用于插件独立页面 `views/` 与 `context.register_web_api`） |
| Python | 3.10+（AstrBot 自带） |
| 可选依赖 | `Pillow>=9.0.0`（图片棋盘；缺失时自动回退文字棋盘） |

## 安装

1. 将整个 `astrbot_plugin_3chess` 目录放入 AstrBot 的 `data/plugins/` 目录；
   或把发行 zip 在 AstrBot WebUI「插件 → 安装插件」中上传安装。
2. 安装依赖（AstrBot 会读取 `requirements.txt` 自动安装 `Pillow`；也可以手动
   `pip install -r requirements.txt`）。
3. 在 AstrBot WebUI「插件」中重载插件 / 启用插件。
4. 可选：在插件配置中调整五子棋棋盘大小与默认显示方式；打开 WebUI
   「扩展 → 三棋对局」查看对局编号并控制 UMO 开关。

## 快速开始

在聊天中发送（私聊直接发送；群聊发送 `/棋 ...` 或先 @机器人）：

```text
/棋 帮助                         查看完整帮助
/棋 象棋 双人 图片                中国象棋 · 双人 · 图片棋盘
/棋 国际象棋 人机 文字            国际象棋 · 人机 · 文字棋盘
/棋 五子棋 人机                   五子棋 · 人机（模式默认人机，显示取配置默认值）
/棋 加入 #Ab3xK9                 另一位玩家加入双人对局
@机器人 h3e3                     直接 @机器人 + 坐标 走棋（推荐）
/棋 走 h3e3                      命令式走棋（双人群聊仍需同时 @机器人）
/棋 查看                         查看当前对局与棋盘
/棋 认输                         认输
/棋 结束                         结束 / 放弃当前对局
/棋 列表                         查看我的最近对局
/棋 规则 象棋                    查看某棋种规则与术语（不带棋种则显示全部）
```

> 群聊中机器人默认需要唤醒：`/棋 ...` 使用 AstrBot 唤醒前缀；裸坐标消息
> 需要 `@机器人 坐标`（例如 `@机器人 e2e4`）。私聊无法 @ 时直接发送坐标即可。

### 双人对局流程

1. 玩家 A 发送 `/棋 象棋 双人 图片`（或国际象棋 / 五子棋），获得唯一编号 `#xxxxxx`；
   A 执先手方（象棋红方 / 国际象棋白方 / 五子棋黑方）。
2. 玩家 B 发送 `/棋 加入 #xxxxxx` 加入对局，执后手方。
3. 轮到的玩家必须 **@机器人并发送坐标**（例如 `@机器人 h3e3`）才会执行；
   命令式 `/棋 走 h3e3` 在群聊中也必须同时 @机器人。
4. 每一步都会返回文字或图片棋盘（按开局时选择的方式）、对局编号、当前轮次与状态。
   支持认输、结束对局；对局按 UID 记录玩家，非玩家、非当前回合玩家无法操作。

### 人机（PVE）模式

- 玩家执先手方，电脑执后手方；玩家走一步后电脑立即自动应手。
- 内置 AI 不依赖外部模型服务：
  - 中国象棋：一层子力评估（吃子优先 + 时限保护）；
  - 国际象棋：两层搜索（己方着法 + 对手最佳应手）+ 子力评估，一步将死优先；
  - 五子棋：一步必胜 / 封堵对方一步必胜 + 连子活口评分，空盘下中心。

## 坐标与记法

棋子的移动与放置统一使用 **字母 + 数字**：

| 棋种 | 列 | 行 | 走法输入示例 | 说明 |
| --- | --- | --- | --- | --- |
| 中国象棋 | `a`–`i`（九路，屏幕从左到右） | `1`–`10`（红方底线为 1，黑方底线为 10） | `h3e3`、`h3-e3`、`h3 e3`（炮二平五） | ICCS 坐标：起点 + 终点 |
| 国际象棋 | `a`–`h` | `1`–`8`（白方底线为 1） | `e2e4`、`Nf3`、`exd5`、`O-O`、`O-O-O`、`e8=Q`、`Qh4#` | 支持坐标记法（UCI）与标准代数记法（SAN） |
| 五子棋 | `A`–`O`（棋盘放大时最多 `A`–`Y`） | `1`–`15`（最大 25） | `H8` | 单个落子坐标，大小写均可 |

规则与专业术语覆盖：

- **中国象棋**：马蹩腿、象塞眼不过河、士/将不出九宫、炮隔子吃、兵卒过河横走、将帅不照面；
  将军、将死、困毙（无子可走判负）、和棋（三次重复局面 / 60 回合无吃子）。
- **国际象棋**：王车易位（短易位/长易位，不可穿过被攻击格）、吃过路兵、兵升变（后/车/象/马）；
  将军(`+`)、将死(`#`)、逼和、子力不足和棋、50 回合规则、三次重复局面和棋。
- **五子棋**：横、竖、斜任意方向先连成五子（含五子以上）者胜；棋盘下满且无人连五为和棋；
  采用无禁手自由规则（说明中提及活四、冲四、禁手等术语）。

## 插件配置（AstrBot 后台 → 插件 → 三棋合一 → 配置）

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `gomoku_board_size` | int | `15` | 五子棋棋盘大小，范围 5~25；中国象棋固定 9×10、国际象棋固定 8×8 |
| `default_render` | string | `text` | 默认显示方式：`text`（文字棋盘）/ `image`（PNG 图片棋盘） |
| `umo_enabled` | bool | `false` | UMO 隔离的首次运行默认值（默认关闭）；运行中可在 Web 页面切换并持久化，优先于此项 |

## Web 页面与 UMO 开关

- 入口：AstrBot WebUI → **扩展 → 三棋对局**（独立插件页面
  `views/games/index.html`，通过官方 Bridge `window.AstrBotPluginView` 调用插件 Web API）。
- 页面功能：
  - 查看所有对局的 **6 位唯一编号（`#` 开头）**、棋种、模式（双人/人机）、显示方式、
    状态、当前轮次、玩家 UID、更新时间；支持“只看进行中”筛选；点击任意对局查看文字棋盘。
  - 控制 **UMO 开关**：默认关闭。关闭时对局按玩家 UID 关联（同一 UID 在不同会话可见自己的对局）；
    开启后对局按 UMO（`unified_msg_origin`，平台 + 会话）隔离，不同群聊/私聊互不可见。
    开关状态立即生效并保存到插件数据文件。
  - 显示当前生效的五子棋棋盘大小与默认显示方式（修改请到插件配置）。
- 后端 API（由插件通过 `context.register_web_api` 注册，路径带插件名前缀）：
  - `GET /astrbot_plugin_3chess/state`：对局列表 + 设置；
  - `POST /astrbot_plugin_3chess/settings`：`{"umo_enabled": bool}` 切换 UMO 开关；
  - `GET /astrbot_plugin_3chess/game?id=#Ab3xK9`：单个对局详情与棋盘。
- 页面使用官方 `astrbot.api.web` 的 `json_response` / `error_response` / `request`，
  不依赖外部 CDN 资源，自动跟随 AstrBot 主题（light / dark）。

## 平台适配

插件只使用 AstrBot 的跨平台事件与消息链 API，不直接依赖任何平台 SDK：

- **OneBot v11（aiocqhttp）**：@ 通过消息链中的 `At` 组件识别（`qq == 机器人自身 ID`）。
- **QQ 官方机器人（qq_official / qq_official_webhook）**：同样是 AstrBot 标准事件与 At 组件。
- **个人微信（weixin_oc）**：weixin_oc 适配器将 @ 转为 At 组件；私聊无法 @ 时按 AstrBot 唤醒标志放行。
- 其他 AstrBot 平台也可用基础功能（文字棋盘、私聊坐标）；`metadata.yaml` 的
  `support_platforms` 声明了上述四个适配器。

双人对局的 @ 校验规则：群聊中必须真的 @到机器人（消息链含指向机器人自身的 At 组件），
否则提示“双人对局必须 @机器人 并发送坐标才会执行”；私聊无法 @，视为满足。
裸坐标处理器注册了唤醒过滤（仅 `@机器人 / 唤醒前缀 / 私聊` 时激活），不会监听或刷屏整个群聊。

## 对局编号与数据存储

- 编号格式：`#` + 6 位字符，字符集为 `0-9`、`a-z`、`A-Z`，且保证同时包含数字、
  小写字母、大写字母；使用密码学安全随机数生成并查重，全局唯一。
- 存储位置：`<AstrBot 数据目录>/plugin_data/astrbot_plugin_3chess/games.json`
  （通过 `get_astrbot_plugin_data_path()` 获取）。采用临时文件 + `os.replace` 原子写入。
- 记录内容：编号、棋种、模式、显示方式、棋盘大小、玩家 UID 映射（含 `ai`）、创建者 UID、
  UMO、创建/更新时间、状态与胜方、最后着法、完整棋局状态（引擎序列化）。
- 过旧的已结束对局会自动清理（默认保留最近约 400 局）。

## 目录结构

```text
astrbot_plugin_3chess/
├─ main.py                  AstrBot 插件主类：命令、@ 消息处理、Web API
├─ metadata.yaml            插件元数据（平台、版本、views 声明）
├─ _conf_schema.json        插件后台配置 schema
├─ requirements.txt         Pillow
├─ store.py                 对局存储、编号生成、UID/UMO 会话、PVE/PVP 编排
├─ ai.py                    三棋内置人机 AI
├─ render.py                Pillow 棋盘 PNG 渲染（文字无法显示时由 main 回退）
├─ engines/                 纯 Python 三棋规则引擎与单元测试（不依赖 AstrBot）
│  ├─ base.py, xiangqi.py, chess_engine.py, gomoku.py, __init__.py
│  └─ tests/test_engines.py
├─ views/games/             独立 Web 页面（index.html / app.js / style.css / icon.svg）
├─ tests/                   store / plugin / render / package 测试
├─ README.md, CHANGELOG.md, LICENSE, .gitignore
```

## 开发与测试

在插件目录（`astrbot_plugin_3chess/`）下运行：

```bash
# 引擎测试（无需 AstrBot / Pillow）
python3 -m unittest discover -s engines/tests -v
# 插件全部测试（插件层用轻量假 AstrBot 模块注入，无需安装 AstrBot）
python3 -m unittest discover -s tests -v
```

测试覆盖：三棋规则与坐标（41 项）、编号格式与唯一性、UID 与 UMO 隔离、双人等待/加入/
@ 校验/回合权限/认输/放弃、人机自动应手、图片棋盘与回退、元数据/配置/Web 页面资源校验等。

## 开源协议

本项目采用 [MIT License](./LICENSE) 开源，遵循 GitHub 开源项目规范（包含 README、
LICENSE、CHANGELOG、.gitignore，不提交运行数据、缓存或密钥），并遵守 AstrBot 插件开发规范：
- 仅使用 `astrbot.api.*` 公共接口；Web 接口使用官方 `context.register_web_api` 与
  `astrbot.api.web`；插件页面使用官方 `views/` 目录与 Bridge SDK。
- 插件元数据声明 `name` / `display_name` / `desc` / `version` / `author` /
  `support_platforms` / `astrbot_version` 与 `views`。
- 不捆绑第三方棋类引擎代码，规则引擎与 AI 均为本项目独立实现。
