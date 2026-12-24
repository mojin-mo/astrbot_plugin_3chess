"""AstrBot 三棋合一插件：中国象棋 / 国际象棋 / 五子棋。

功能：
- 三种棋均可选择；双人（PVP）与人机（PVE）模式；文字或图片棋盘。
- 坐标定位：字母+数字（中国象棋 a–i / 1–10，国际象棋 a–h / 1–8，
  五子棋 A–O / 1–15，可调棋盘大小）；每个对局有唯一的 ``#`` 开头 6 位编号。
- 按用户 UID 区分玩家与权限；双人对局走棋必须 @机器人 并发送坐标。
- 支持 OneBot v11（aiocqhttp）、QQ 官方机器人（qq_official /
  qq_official_webhook）与个人微信（weixin_oc）；AstrBot 自身保证平台无关。
- 插件 Web 页面（WebUI → 扩展 → 三棋对局）查看每局编号、来源会话、
  状态，对局详情一律以图片棋盘展示。
- 后台日志记录每局对局来自哪个群聊（或私聊），便于追溯。
- 棋局状态持久化到插件数据目录，重启后保留。
"""

from __future__ import annotations

import base64
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

try:
    from astrbot.api.web import error_response, json_response, request
except Exception:  # pragma: no cover - 兼容未提供插件 Web API 的旧版本
    error_response = None  # type: ignore[assignment]
    json_response = None  # type: ignore[assignment]
    request = None  # type: ignore[assignment]

try:
    from astrbot.core.star.filter.command import GreedyStr
except Exception:  # pragma: no cover - 测试环境或旧版本
    GreedyStr = str  # type: ignore[misc,assignment]

from .engines import normalize_game
from .render import RenderUnavailable, render_png
from .store import (
    AI_UID,
    MODE_PVE,
    MODE_PVP,
    RENDER_IMAGE,
    RENDER_TEXT,
    GameStore,
    clamp_board_size,
    mode_name,
    normalize_game_id,
    normalize_render,
    render_name,
)

PLUGIN_NAME = "astrbot_plugin_3chess"

# 裸坐标消息（配合 @机器人/唤醒 使用）：
# 五子棋单坐标（H8）、象棋/国象双坐标（h3e3、e2e4、b10c8）、
# 国象 SAN（Nf3、exd5、e8=Q、Qh4#）与王车易位（O-O、O-O-O）。
COORD_MESSAGE_PATTERN = (
    r"(?i)^(?:"
    r"[a-i]\d{1,2}(?:[-\s]?[a-i]\d{1,2})?"
    r"|[a-y]\d{1,2}"
    r"|(?:[kqrbn][a-h]?[1-8]?x?[a-h][1-8]|[a-h](?:x[a-h])?[1-8](?:=[qrbn])?|[a-h][1-8][qrbn])[+#]?"
    r"|o-o(?:-o)?[+#]?"
    r")$"
)

_GAME_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("国际象棋", "chess"),
    ("国象", "chess"),
    ("西洋棋", "chess"),
    ("international_chess", "chess"),
    ("chess", "chess"),
    ("中国象棋", "xiangqi"),
    ("象棋", "xiangqi"),
    ("xiangqi", "xiangqi"),
    ("xq", "xiangqi"),
    ("五子棋", "gomoku"),
    ("五子", "gomoku"),
    ("gomoku", "gomoku"),
    ("wuziqi", "gomoku"),
    ("five", "gomoku"),
)

_PVP_KEYWORDS = ("双人", "pvp", "人人", "人对人", "对战", "玩家对战")
_PVE_KEYWORDS = ("人机", "pve", "ai", "电脑", "人工智能")
_IMAGE_KEYWORDS = ("图片", "图像", "image", "png", "pic")

_MOVE_HINTS = {
    "xiangqi": "坐标：字母+数字（a–i 路 / 1–10 线），走法写起点+终点，如 h3e3",
    "chess": "坐标：a–h / 1–8，走法如 e2e4，或 SAN：Nf3、O-O、exd5、e8=Q",
    "gomoku": "坐标：列字母+行数字（如 H8），只需一个坐标",
}


def _plugin_data_root() -> Path:
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

        return Path(get_astrbot_plugin_data_path())
    except Exception:  # pragma: no cover - 测试环境
        return Path(__file__).resolve().parent / "data"


class _AwakeFilter:
    """只放行 @机器人 / 唤醒前缀 / 私聊 的消息，避免监听整个群聊。"""

    def __init__(self, raise_error: bool = True) -> None:
        self.raise_error = raise_error

    def filter(self, event: AstrMessageEvent, cfg: Any = None) -> bool:
        return bool(getattr(event, "is_at_or_wake_command", False))


class ThreeChessPlugin(Star):
    """三棋合一插件主类。"""

    def __init__(self, context: Context, config: dict[str, Any] | None = None) -> None:
        super().__init__(context)
        self.config = config or {}
        data_dir = _plugin_data_root() / PLUGIN_NAME
        self.store = GameStore(data_dir)
        self._register_web_api()

    # ------------------------------------------------------------------ 配置
    def _config_board_size(self) -> int:
        return clamp_board_size(self.config.get("gomoku_board_size", 15))

    def _config_default_render(self) -> str:
        return normalize_render(self.config.get("default_render", RENDER_TEXT))

    # ------------------------------------------------------------------ Web API
    def _register_web_api(self) -> None:
        register = getattr(self.context, "register_web_api", None)
        if not callable(register):
            logger.warning("当前 AstrBot 版本不支持插件 Web API，三棋 Web 页面不可用。")
            return
        try:
            register(
                f"/{PLUGIN_NAME}/state",
                self.web_state,
                ["GET"],
                "三棋插件状态：对局列表（含来源会话）与棋盘配置",
            )
            register(
                f"/{PLUGIN_NAME}/game",
                self.web_game,
                ["GET"],
                "查看单个对局详情与棋盘",
            )
        except Exception as exc:  # pragma: no cover - 防御性处理
            logger.error("注册三棋插件 Web API 失败：%s", exc)

    async def web_state(self):
        payload = {
            "board_size": self._config_board_size(),
            "default_render": self._config_default_render(),
            "games": self.store.list_public_games(),
        }
        return json_response(payload)

    async def web_game(self):
        game_id = str(request.query.get("id", "") or "")
        pair = self.store.get(game_id)
        if pair is None:
            return error_response("未找到该对局，请检查编号。", status_code=404)
        meta, engine = pair
        data = self.store.public_game(meta)
        data["board_text"] = engine.board_text()
        data["legal_moves"] = engine.legal_moves()
        # 对局详情在 WebUI 中一律以图片棋盘展示（与对局自身的文字/图片显示方式无关）
        try:
            png = render_png(engine)
            data["image"] = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            data["image_error"] = ""
        except Exception as exc:  # noqa: BLE001 - 图片失败时回退文字棋盘
            data["image"] = ""
            data["image_error"] = str(exc)
            logger.warning("三棋 WebUI 对局 %s 图片渲染失败：%s", game_id, exc)
        return json_response(data)

    # ------------------------------------------------------------------ 事件基础
    @staticmethod
    def _sender_uid(event: AstrMessageEvent) -> str:
        try:
            return str(event.get_sender_id() or "")
        except Exception:
            return ""

    @staticmethod
    def _event_source(event: AstrMessageEvent) -> tuple[str, str, str, str]:
        """读取事件来源：返回 (群号, 群名, 平台名, UMO)。UMO 形如 娱乐:FriendMessage:xxxx。"""
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        group_id = ""
        try:
            group_id = str(event.get_group_id() or "")
        except Exception:
            group_id = ""
        group_name = ""
        try:
            group = getattr(getattr(event, "message_obj", None), "group", None)
            if group is not None:
                group_name = str(
                    getattr(group, "group_name", "") or getattr(group, "name", "") or ""
                )
        except Exception:
            group_name = ""
        platform = ""
        try:
            getter = getattr(event, "get_platform_name", None)
            if callable(getter):
                platform = str(getter() or "")
        except Exception:
            platform = ""
        if umo:
            parts = umo.split(":")
            if not platform and parts:
                platform = parts[0]
            if not group_id and len(parts) >= 3 and parts[1] == "GroupMessage":
                group_id = parts[2]
        else:
            sender = ""
            try:
                sender = str(event.get_sender_id() or "")
            except Exception:
                sender = ""
            umo = (
                f"{platform or 'unknown'}:"
                f"{'GroupMessage' if group_id else 'FriendMessage'}:"
                f"{group_id or sender}"
            )
        return group_id, group_name, platform, umo

    @classmethod
    def _format_event_source(cls, event: AstrMessageEvent) -> str:
        group_id, group_name, platform, umo = cls._event_source(event)
        if group_id:
            label = f"群聊[{platform or '未知平台'}] {group_id}"
            if group_name:
                label += f"（{group_name}）"
        else:
            label = f"私聊[{platform}]" if platform else "私聊"
        if umo:
            label += f"｜UMO: 「{umo}」"
        return label

    def _log_event(
        self,
        action: str,
        meta: dict[str, Any] | None = None,
        event: AstrMessageEvent | None = None,
        uid: str = "",
        detail: str = "",
    ) -> None:
        """后台日志：每条记录都带对局来源群聊/私聊，便于追溯。"""
        parts = ["三棋日志", action]
        if meta is not None:
            gid = meta.get("id", "")
            engine = self.store.engines.get(gid)
            name = engine.display_name if engine else meta.get("game", "")
            parts.append(
                f"对局{gid}（{name}｜{mode_name(meta.get('mode', MODE_PVE))}）"
            )
            parts.append(f"来源：{self.store.source_label(meta)}")
        if event is not None:
            parts.append(f"当前会话：{self._format_event_source(event)}")
        if uid:
            parts.append(f"UID：{uid}")
        if detail:
            parts.append(detail)
        logger.info("｜".join(parts))

    @staticmethod
    def _text(event: AstrMessageEvent) -> str:
        try:
            text = event.get_message_str()
        except Exception:
            text = getattr(event, "message_str", "")
        return str(text or "").strip()

    def _is_at_bot(self, event: AstrMessageEvent) -> bool:
        """消息是否真的 @ 了机器人（私聊视为满足，因私聊无法 @）。"""
        try:
            self_id = str(event.get_self_id() or "")
        except Exception:
            self_id = ""
        components: list[Any] = []
        try:
            components = list(event.get_messages() or [])
        except Exception:
            components = []
        for comp in components:
            name = type(comp).__name__
            if name != "At":
                continue
            qq = str(getattr(comp, "qq", "") or "")
            if qq and qq != "all" and (not self_id or qq == self_id):
                return True
        try:
            if event.is_private_chat():
                return True
        except Exception:
            pass
        return False

    def _pvp_mention_error(self, event: AstrMessageEvent, meta: dict[str, Any]) -> str:
        if meta.get("mode") == MODE_PVP and not self._is_at_bot(event):
            return (
                "双人对局必须 @机器人 并发送坐标才会执行，"
                "例如：@机器人 h3e3。"
            )
        return ""

    def _current_game(self, event: AstrMessageEvent) -> dict[str, Any] | None:
        uid = self._sender_uid(event)
        if not uid:
            return None
        return self.store.find_active_for_uid(uid)

    # ------------------------------------------------------------------ 文本构建
    def _board_header(self, meta: dict[str, Any], engine: Any) -> str:
        players = meta.get("players") or {}
        labels: list[str] = []
        for side in engine.sides:
            uid = players.get(side)
            if uid == AI_UID:
                labels.append(f"{engine.side_label(side)}：电脑")
            elif uid:
                labels.append(f"{engine.side_label(side)}：UID {uid}")
            else:
                labels.append(f"{engine.side_label(side)}：待加入")
        return (
            f"对局编号：{meta['id']}｜{engine.display_name}｜"
            f"{mode_name(meta.get('mode', MODE_PVE))}｜"
            f"{render_name(meta.get('render', RENDER_TEXT))}\n"
            + "｜".join(labels)
        )

    def _footer(self, meta: dict[str, Any], engine: Any) -> str:
        status = self.store.status_text(meta)
        parts = [f"状态：{status}"]
        if meta.get("status") == "playing":
            turn_side = engine.turn
            players = meta.get("players") or {}
            if meta.get("mode") == MODE_PVP:
                owner = players.get(turn_side)
                if owner is None:
                    parts.append(f"轮到{engine.side_label(turn_side)}（等待玩家加入）")
                else:
                    parts.append(
                        f"轮到{engine.side_label(turn_side)}（UID {owner}）"
                    )
                if any(players.get(side) is None for side in engine.sides):
                    parts.append("等待另一位玩家加入")
                    parts.append(f"请发送 /棋 加入 {meta['id']}")
                parts.append("双人对局走棋需 @机器人 并发送坐标")
            else:
                parts.append(f"轮到{engine.side_label(turn_side)}")
                if len(engine.sides) > 1:
                    parts.append(
                        f"玩家执{engine.side_label(engine.sides[0])}，"
                        f"电脑执{engine.side_label(engine.sides[1])}"
                    )
        else:
            winner = meta.get("winner")
            if winner:
                parts.append(f"胜方：{engine.side_label(winner)}")
        hint = _MOVE_HINTS.get(engine.game_id, "")
        if hint:
            parts.append(hint)
        parts.append("/棋 认输｜/棋 查看｜/棋 结束")
        return "｜".join(parts)

    def _build_replies(
        self,
        event: AstrMessageEvent,
        meta: dict[str, Any],
        engine: Any,
        headline: str = "",
    ) -> list[Any]:
        header = self._board_header(meta, engine)
        footer = self._footer(meta, engine)
        head = str(headline or "").strip()
        prefix_lines = [line for line in (head, header) if line]
        if meta.get("render") == RENDER_IMAGE:
            note = ""
            image_data: bytes | None = None
            try:
                image_data = render_png(engine)
            except RenderUnavailable as exc:
                note = f"（{exc}，已改用文字棋盘）"
            except Exception as exc:  # noqa: BLE001 - 渲染失败不应影响走棋
                logger.error("三棋棋盘图片渲染失败：%s", exc)
                note = "（棋盘图片生成失败，已改用文字棋盘）"
            if image_data is not None:
                path: str | None = None
                try:
                    fd, path = tempfile.mkstemp(
                        prefix="astrbot_3chess_", suffix=".png"
                    )
                    with os.fdopen(fd, "wb") as file:
                        file.write(image_data)
                    tracker = getattr(event, "track_temporary_local_file", None)
                    if callable(tracker):
                        tracker(path)
                    replies: list[Any] = [
                        event.plain_result("\n".join(prefix_lines + [footer]))
                    ]
                    replies.append(event.image_result(path))
                    path = None
                    return replies
                except OSError as exc:
                    logger.warning("三棋棋盘图片写入临时文件失败：%s", exc)
                    note = "（棋盘图片写入失败，已改用文字棋盘）"
                finally:
                    if path is not None:
                        try:
                            os.remove(path)
                        except OSError:
                            pass
            body_lines = prefix_lines + ([note] if note else []) + [
                engine.board_text(),
                footer,
            ]
            return [event.plain_result("\n".join(body_lines))]
        body_lines = prefix_lines + [engine.board_text(), footer]
        return [event.plain_result("\n".join(body_lines))]

    # ------------------------------------------------------------------ 命令入口
    @filter.command("棋", alias={"chess", "下棋", "三棋"})
    async def chess(self, event: AstrMessageEvent, args: GreedyStr):
        """三棋命令：/棋 帮助、/棋 象棋 双人 图片、/棋 走 h3e3 等。"""
        for reply in self._handle_command(event, str(args or "").strip()):
            yield reply

    def _handle_command(self, event: AstrMessageEvent, text: str) -> list[Any]:
        tokens = [token for token in str(text or "").replace("　", " ").split() if token]
        if not tokens:
            return [event.plain_result(self._help_text())]
        first = tokens[0]
        low = first.lower()
        rest_tokens = tokens[1:]
        rest = " ".join(rest_tokens)

        if low in ("帮助", "菜单", "help", "?", "？", "玩法", "说明"):
            return [event.plain_result(self._help_text())]
        if low in ("规则", "rule", "rules"):
            return self._cmd_rules(event, rest)
        if low in ("加入", "join", "参加"):
            if not rest_tokens:
                return [
                    event.plain_result(
                        "用法：/棋 加入 #编号，例如 /棋 加入 #Ab3xK9"
                    )
                ]
            return self._cmd_join(event, rest_tokens[0])
        if low in ("走", "移动", "下", "落子", "move", "play", "m"):
            return self._cmd_move(event, rest)
        if low in ("查看", "棋盘", "局面", "board", "show", "status", "info"):
            return self._cmd_show(event)
        if low in ("认输", "投降", "resign", "res"):
            return self._cmd_resign(event)
        if low in ("结束", "退出", "放弃", "abort", "end", "quit"):
            return self._cmd_abandon(event)
        if low in ("列表", "对局", "list", "games"):
            return self._cmd_list(event)
        # “/棋 h3e3” 这种直接带坐标的命令
        if re.match(COORD_MESSAGE_PATTERN, " ".join(tokens)):
            if self._current_game(event) is not None:
                return self._cmd_move(event, " ".join(tokens))
        return self._cmd_start(event, text)

    # ------------------------------------------------------------------ 各子命令
    def _cmd_start(self, event: AstrMessageEvent, params: str) -> list[Any]:
        uid = self._sender_uid(event)
        if not uid:
            return [event.plain_result("无法获取你的用户 ID（UID），暂时无法开始对局。")]
        normalized = re.sub(r"\s+", "", str(params or "")).lower()
        for token in ("开始", "开局", "start", "new"):
            normalized = normalized.replace(token, "")
        game_key = None
        for keyword, key in _GAME_KEYWORDS:
            if keyword in normalized:
                game_key = key
                break
        if not game_key:
            return [
                event.plain_result(
                    "请指定棋种：象棋（中国象棋）/ 国际象棋（国象）/ 五子棋。\n"
                    "用法：/棋 象棋 双人 图片｜/棋 国际象棋 人机 文字｜/棋 五子棋\n"
                    "发送 /棋 帮助 查看完整说明。"
                )
            ]
        mode = MODE_PVE
        if any(keyword in normalized for keyword in _PVP_KEYWORDS):
            mode = MODE_PVP
        elif any(keyword in normalized for keyword in _PVE_KEYWORDS):
            mode = MODE_PVE
        render_mode = self._config_default_render()
        if any(keyword in normalized for keyword in _IMAGE_KEYWORDS):
            render_mode = RENDER_IMAGE
        elif any(keyword in normalized for keyword in ("文字", "文本", "text")):
            render_mode = RENDER_TEXT
        group_id, group_name, platform, umo = self._event_source(event)
        try:
            abandoned = self.store.abandon_active_for_uid(uid)
            for old_gid in abandoned:
                old_meta = self.store.games.get(old_gid)
                if old_meta is not None:
                    self._log_event("自动结束（重新开局）", old_meta, event, uid)
            meta = self.store.create_game(
                game_key,
                mode,
                render_mode,
                owner_uid=uid,
                board_size=self._config_board_size(),
                group_id=group_id,
                group_name=group_name,
                platform=platform,
                umo=umo,
            )
        except Exception as exc:  # noqa: BLE001 - 不让异常拖垮机器人
            logger.error("三棋开局失败：%s", exc)
            return [event.plain_result("开局失败，请稍后重试。")]
        engine = self.store.engines[meta["id"]]
        start_detail = f"棋种={engine.display_name}｜显示={render_name(render_mode)}"
        if abandoned:
            start_detail += "｜自动结束=" + "、".join(abandoned)
        self._log_event("开局", meta, event, uid, start_detail)
        headline = f"开局成功！对局编号：{meta['id']}"
        if abandoned:
            headline += "\n（已自动结束你之前进行中的对局：" + "、".join(abandoned) + "）"
        if mode == MODE_PVP:
            headline += (
                f"\n双人对局：你执{engine.side_label(engine.sides[0])}，"
                f"另一位玩家请发送 /棋 加入 {meta['id']}。"
            )
        return self._build_replies(event, meta, engine, headline)

    def _cmd_join(self, event: AstrMessageEvent, target: str) -> list[Any]:
        uid = self._sender_uid(event)
        if not uid:
            return [event.plain_result("无法获取你的用户 ID（UID），无法加入对局。")]
        gid = normalize_game_id(target)
        if gid is None:
            return [
                event.plain_result(
                    "对局编号格式应为 # 开头 + 6 位数字/大小写字母，例如：/棋 加入 #Ab3xK9"
                )
            ]
        ok, payload = self.store.join_game(gid, uid)
        if not ok:
            return [event.plain_result(str(payload))]
        meta = self.store.games[gid]
        engine = self.store.engines[gid]
        side = str(payload)
        self._log_event(
            "加入对局", meta, event, uid, f"执{engine.side_label(side)}"
        )
        headline = (
            f"玩家 UID {uid} 已加入对局 {gid}（{engine.side_label(side)}）！"
        )
        return self._build_replies(event, meta, engine, headline)

    def _cmd_move(self, event: AstrMessageEvent, coord_text: str) -> list[Any]:
        coord_text = str(coord_text or "").strip()
        if not coord_text:
            return [
                event.plain_result(
                    "用法：/棋 走 <坐标>，例如 /棋 走 h3e3；"
                    "双人对局需 @机器人 并发送坐标。"
                )
            ]
        meta = self._current_game(event)
        if meta is None:
            return [
                event.plain_result(
                    "你当前没有进行中的对局。发送 /棋 象棋 或 /棋 五子棋 开始一局。"
                )
            ]
        mention_error = self._pvp_mention_error(event, meta)
        if mention_error:
            return [event.plain_result(f"对局 {meta['id']}：{mention_error}")]
        uid = self._sender_uid(event)
        outcome = self.store.apply_move(meta["id"], uid, coord_text)
        if not outcome.ok:
            self._log_event(
                "走棋失败",
                self.store.games.get(meta["id"], meta),
                event,
                uid,
                outcome.message,
            )
            return [event.plain_result(f"对局 {meta['id']}：{outcome.message}")]
        meta = self.store.games[meta["id"]]
        engine = self.store.engines[meta["id"]]
        lines = [outcome.message]
        if outcome.ai_message:
            lines.append("电脑应手：" + outcome.ai_message)
        move_detail = f"玩家：{outcome.message}"
        if outcome.ai_message:
            move_detail += f"；电脑：{outcome.ai_message}"
        self._log_event("走棋", meta, event, uid, move_detail)
        headline = f"对局 {meta['id']} 走棋：\n" + "\n".join(lines)
        return self._build_replies(event, meta, engine, headline)

    def _cmd_show(self, event: AstrMessageEvent) -> list[Any]:
        meta = self._current_game(event)
        if meta is None:
            return [
                event.plain_result(
                    "你当前没有进行中的对局。发送 /棋 帮助 查看开局方式。"
                )
            ]
        engine = self.store.engines[meta["id"]]
        return self._build_replies(event, meta, engine, "当前进行中的对局：")

    def _cmd_resign(self, event: AstrMessageEvent) -> list[Any]:
        meta = self._current_game(event)
        if meta is None:
            return [event.plain_result("你当前没有进行中的对局。")]
        uid = self._sender_uid(event)
        ok, message = self.store.resign(meta["id"], uid)
        if not ok:
            return [event.plain_result(message)]
        meta = self.store.games[meta["id"]]
        engine = self.store.engines[meta["id"]]
        self._log_event("认输", meta, event, uid, message)
        return self._build_replies(event, meta, engine, message)

    def _cmd_abandon(self, event: AstrMessageEvent) -> list[Any]:
        meta = self._current_game(event)
        if meta is None:
            return [event.plain_result("你当前没有进行中的对局。")]
        uid = self._sender_uid(event)
        ok, message = self.store.abandon_game(meta["id"], uid)
        if not ok:
            return [event.plain_result(message)]
        meta = self.store.games[meta["id"]]
        engine = self.store.engines[meta["id"]]
        self._log_event("结束对局", meta, event, uid, message)
        return self._build_replies(event, meta, engine, message)

    def _cmd_list(self, event: AstrMessageEvent) -> list[Any]:
        uid = self._sender_uid(event)
        games = self.store.find_games_for_uid(uid, active_only=False)[:10]
        if not games:
            return [
                event.plain_result(
                    "你还没有对局记录。发送 /棋 象棋 人机 或 /棋 五子棋 开始一局吧。"
                )
            ]
        lines = ["你最近的对局："]
        for meta in games:
            engine = self.store.engines.get(meta["id"])
            name = engine.display_name if engine else meta.get("game", "")
            turn_text = ""
            if meta.get("status") == "playing" and engine is not None:
                turn_text = f"｜轮到{engine.side_label(engine.turn)}"
            lines.append(
                f"{meta['id']}｜{name}｜{mode_name(meta.get('mode', MODE_PVE))}｜"
                f"{self.store.status_text(meta)}{turn_text}"
            )
        return [event.plain_result("\n".join(lines))]

    def _cmd_rules(self, event: AstrMessageEvent, text: str) -> list[Any]:
        game_key = normalize_game(text) if text else None
        try:
            if game_key:
                return [event.plain_result(self.store_engine_help(game_key))]
            return [
                event.plain_result(
                    "\n\n".join(
                        self.store_engine_help(item)
                        for item in ("xiangqi", "chess", "gomoku")
                    )
                )
            ]
        except Exception as exc:  # noqa: BLE001
            logger.error("三棋规则说明生成失败：%s", exc)
            return [event.plain_result("规则说明生成失败，请稍后重试。")]

    def store_engine_help(self, game_key: str) -> str:
        from .engines import create_engine

        return create_engine(game_key).help_text()

    def _help_text(self) -> str:
        return (
            "【三棋合一 · 使用帮助】\n"
            "■ 开局：/棋 <棋种> [双人|人机] [文字|图片]\n"
            "  棋种：象棋（中国象棋）/ 国际象棋（国象）/ 五子棋\n"
            "  模式：人机（默认，你执先手，电脑执后手）/ 双人（需另一位玩家加入）\n"
            "  显示：文字（默认）或图片；默认值可在插件后台设置\n"
            "  示例：/棋 象棋 双人 图片\n"
            "        /棋 国际象棋 人机 文字\n"
            "        /棋 五子棋 双人\n"
            "■ 双人对局：创建者执先手，另一位玩家发送 /棋 加入 #编号 加入。\n"
            "  走棋必须 @机器人 并发送坐标才会执行，例如：@机器人 h3e3\n"
            "  （私聊无法 @ 时可直接发送坐标；命令 /棋 走 坐标 在群聊同样需要 @机器人）\n"
            "■ 走棋坐标（字母+数字）：\n"
            "  中国象棋：起点+终点，如 h3e3（a–i 路，1–10 线，红方底线为 1）\n"
            "  国际象棋：e2e4，或标准代数记法 Nf3、exd5、O-O、O-O-O、e8=Q\n"
            "  五子棋：一个坐标，如 H8（列 A–O，行 1–15，可在后台调整棋盘大小）\n"
            "  也可以直接 @机器人 发送坐标（如 @机器人 e2e4 / @机器人 H8）。\n"
            "■ 其他命令：\n"
            "  /棋 查看  查看当前对局与棋盘    /棋 认输  认输\n"
            "  /棋 结束  结束当前对局          /棋 列表  我的最近对局\n"
            "  /棋 规则 [棋种]  各棋规则与术语  /棋 帮助  本说明\n"
            "■ 对局编号：# 开头的 6 位数字/大小写字母（如 #Ab3xK9），每局唯一。\n"
            "  WebUI → 扩展 → 三棋对局 可查看所有对局编号、来源（含 UMO 标识）、\n"
            "  状态与棋盘图片；后台日志会记录每局来自哪个群聊或私聊及 UMO 标识。"
        )

    # ------------------------------------------------------------------ 裸坐标 @机器人
    @filter.custom_filter(_AwakeFilter)
    @filter.regex(COORD_MESSAGE_PATTERN)
    async def on_coordinate(self, event: AstrMessageEvent):
        """处理“@机器人 + 坐标”的走棋消息。"""
        text = self._text(event)
        if not text:
            return
        meta = self._current_game(event)
        if meta is None:
            return
        uid = self._sender_uid(event)
        if not uid:
            return
        mention_error = self._pvp_mention_error(event, meta)
        if mention_error:
            yield event.plain_result(f"对局 {meta['id']}：{mention_error}")
            return
        outcome = self.store.apply_move(meta["id"], uid, text)
        if not outcome.ok:
            self._log_event(
                "走棋失败",
                self.store.games.get(meta["id"], meta),
                event,
                uid,
                outcome.message,
            )
            yield event.plain_result(f"对局 {meta['id']}：{outcome.message}")
            return
        meta = self.store.games[meta["id"]]
        engine = self.store.engines[meta["id"]]
        lines = [outcome.message]
        if outcome.ai_message:
            lines.append("电脑应手：" + outcome.ai_message)
        move_detail = f"玩家：{outcome.message}"
        if outcome.ai_message:
            move_detail += f"；电脑：{outcome.ai_message}"
        self._log_event("走棋", meta, event, uid, move_detail)
        headline = f"对局 {meta['id']} 走棋：\n" + "\n".join(lines)
        for reply in self._build_replies(event, meta, engine, headline):
            yield reply
