"""三棋对局存储、编号生成与会话编排（纯 Python，不依赖 AstrBot）。

- 每个对局有唯一的 6 位编号（``#`` 开头，由数字、大小写英文字母组成）。
- 对局按玩家 UID 记录身份与权限；记录开局来源会话（群聊/私聊）供后台日志追溯。
- 支持双人（PVP）与人机（PVE）两种模式，文字/图片渲染由主插件决定。
"""

from __future__ import annotations

import json
import os
import secrets
import string
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .ai import choose_ai_move
from .engines import (
    ENGINE_CLASSES,
    STATUS_DRAW,
    STATUS_PLAYING,
    BaseEngine,
    create_engine,
    normalize_game,
)

MODE_PVP = "pvp"
MODE_PVE = "pve"
RENDER_TEXT = "text"
RENDER_IMAGE = "image"

AI_UID = "ai"
GAME_ID_PREFIX = "#"
GAME_ID_LENGTH = 6
GAME_ID_ALPHABET = string.digits + string.ascii_letters

MIN_BOARD_SIZE = 5
MAX_BOARD_SIZE = 25

_TERMINAL_STATUSES = {
    "checkmate",
    "stalemate",
    "won",
    "draw",
    "resigned",
    "abandoned",
}

_MODE_NAMES = {MODE_PVP: "双人", MODE_PVE: "人机"}
_RENDER_NAMES = {RENDER_TEXT: "文字", RENDER_IMAGE: "图片"}


def clamp_board_size(value: Any, default: int = 15) -> int:
    """把棋盘大小限制在 5~25 之间。"""
    try:
        size = int(value)
    except (TypeError, ValueError):
        size = default
    return max(MIN_BOARD_SIZE, min(MAX_BOARD_SIZE, size))


def normalize_render(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in ("image", "img", "png", "pic", "图片", "图", "图像"):
        return RENDER_IMAGE
    return RENDER_TEXT


def mode_name(mode: str) -> str:
    return _MODE_NAMES.get(mode, mode)


def render_name(render: str) -> str:
    return _RENDER_NAMES.get(render, render)


def make_game_id() -> str:
    """生成 # 开头、6 位、同时包含数字与大小写字母的编号。"""
    chars = [
        secrets.choice(string.digits),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.ascii_uppercase),
    ]
    chars.extend(secrets.choice(GAME_ID_ALPHABET) for _ in range(GAME_ID_LENGTH - len(chars)))
    # 使用 SystemRandom 洗牌，避免固定位置泄露
    rng = secrets.SystemRandom()
    rng.shuffle(chars)
    return GAME_ID_PREFIX + "".join(chars)


def normalize_game_id(text: Any) -> str | None:
    """校验并规范化对局编号；非法返回 None。"""
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.startswith("＃"):
        raw = "#" + raw[1:]
    if not raw.startswith("#"):
        raw = "#" + raw
    body = raw[1:]
    if len(body) != GAME_ID_LENGTH:
        return None
    if any(ch not in GAME_ID_ALPHABET for ch in body):
        return None
    return raw


@dataclass
class MoveOutcome:
    """一次走棋请求的结果（可能包含人机模式中 AI 的应手）。"""

    ok: bool
    message: str = ""
    ai_message: str = ""
    notation: str = ""
    ai_notation: str = ""
    status: str = ""
    winner: str | None = None
    game_id: str = ""
    finished: bool = False
    game_over: str = ""


class GameStore:
    """对局的内存 + JSON 文件存储（按玩家 UID 关联，并记录来源会话 UMO 标识）。"""

    def __init__(self, data_dir: str | os.PathLike[str]) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "games.json"
        self._lock = threading.RLock()
        self.games: dict[str, dict[str, Any]] = {}
        self.engines: dict[str, BaseEngine] = {}
        self._load()

    # ------------------------------------------------------------------ 存取
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        games = raw.get("games")
        if not isinstance(games, dict):
            return
        for gid, meta in games.items():
            if not isinstance(meta, dict):
                continue
            game_key = normalize_game(meta.get("game", ""))
            if not game_key or game_key not in ENGINE_CLASSES:
                continue
            try:
                engine = ENGINE_CLASSES[game_key].from_dict(meta.get("state") or {})
            except (ValueError, KeyError, TypeError):
                continue
            meta["game"] = game_key
            meta["mode"] = MODE_PVE if meta.get("mode") == MODE_PVE else MODE_PVP
            meta["render"] = normalize_render(meta.get("render"))
            players = meta.get("players")
            if not isinstance(players, dict):
                players = {}
            meta["players"] = {
                side: (str(uid) if uid not in (None, "") else None)
                for side, uid in players.items()
            }
            if not meta.get("id"):
                meta["id"] = gid
            meta["platform"] = str(meta.get("platform", "") or "")
            meta["group_id"] = str(meta.get("group_id", "") or "")
            meta["group_name"] = str(meta.get("group_name", "") or "")
            # UMO（unified_msg_origin）作为来源会话标识保存，仅用于展示与日志追溯
            meta["umo"] = str(meta.get("umo", "") or "")
            if not meta["platform"] and meta["umo"]:
                meta["platform"] = meta["umo"].split(":", 1)[0]
            if not meta["group_id"] and meta["umo"]:
                parts = meta["umo"].split(":")
                if len(parts) >= 3 and parts[1] == "GroupMessage":
                    meta["group_id"] = parts[2]
            self.games[gid] = meta
            self.engines[gid] = engine

    def save(self) -> None:
        with self._lock:
            payload = {
                "version": 3,
                "games": {},
            }
            for gid, meta in self.games.items():
                engine = self.engines.get(gid)
                item = dict(meta)
                if engine is not None:
                    item["state"] = engine.to_dict()
                payload["games"][gid] = item
            self.data_dir.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = None, None
            try:
                fd, tmp_path = _mkstemp(self.data_dir)
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    json.dump(payload, file, ensure_ascii=False, separators=(",", ":"))
                os.replace(tmp_path, self.path)
                tmp_path = None
            except OSError:
                raise
            finally:
                if tmp_path is not None:
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass

    # ------------------------------------------------------------------ 编号与创建
    def new_game_id(self) -> str:
        for _ in range(1000):
            gid = make_game_id()
            if gid not in self.games:
                return gid
        raise RuntimeError("无法生成唯一对局编号。")

    def create_game(
        self,
        game: str,
        mode: str = MODE_PVE,
        render: str = RENDER_TEXT,
        owner_uid: str = "",
        board_size: int = 15,
        *,
        group_id: str = "",
        group_name: str = "",
        platform: str = "",
        umo: str = "",
        now: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            game_key = normalize_game(game)
            if not game_key:
                raise ValueError("不支持的棋种。")
            mode = MODE_PVE if mode == MODE_PVE else MODE_PVP
            render = normalize_render(render)
            size = clamp_board_size(board_size)
            engine = create_engine(
                game_key, size if game_key == "gomoku" else None
            )
            gid = self.new_game_id()
            timestamp = int(time.time() if now is None else now)
            first_side, second_side = engine.sides
            players: dict[str, str | None] = {
                first_side: str(owner_uid),
                second_side: AI_UID if mode == MODE_PVE else None,
            }
            meta: dict[str, Any] = {
                "id": gid,
                "game": game_key,
                "mode": mode,
                "render": render,
                "board_size": engine.board_size,
                "players": players,
                "owner": str(owner_uid),
                "group_id": str(group_id or ""),
                "group_name": str(group_name or ""),
                "platform": str(platform or ""),
                "umo": str(umo or ""),
                "created_at": timestamp,
                "updated_at": timestamp,
                "status": STATUS_PLAYING,
                "winner": None,
                "last_move": "",
                "state": engine.to_dict(),
            }
            self.games[gid] = meta
            self.engines[gid] = engine
            self._prune()
            self.save()
            return meta

    def _prune(self, limit: int = 400) -> None:
        if len(self.games) <= limit:
            return
        finished = [
            (meta.get("updated_at", 0), gid)
            for gid, meta in self.games.items()
            if meta.get("status") != STATUS_PLAYING
        ]
        finished.sort()
        for _, gid in finished[: max(0, len(self.games) - limit)]:
            self.games.pop(gid, None)
            self.engines.pop(gid, None)

    # ------------------------------------------------------------------ 查询
    def get(self, game_id: str) -> tuple[dict[str, Any], BaseEngine] | None:
        gid = normalize_game_id(game_id)
        if not gid:
            return None
        meta = self.games.get(gid)
        engine = self.engines.get(gid)
        if meta is None or engine is None:
            return None
        return meta, engine

    def get_engine(self, game_id: str) -> BaseEngine | None:
        pair = self.get(game_id)
        return pair[1] if pair else None

    def is_active(self, meta: dict[str, Any]) -> bool:
        return meta.get("status") == STATUS_PLAYING

    def find_games_for_uid(
        self,
        uid: str,
        *,
        active_only: bool = True,
    ) -> list[dict[str, Any]]:
        uid = str(uid or "")
        if not uid:
            return []
        result: list[dict[str, Any]] = []
        for meta in self.games.values():
            if active_only and meta.get("status") != STATUS_PLAYING:
                continue
            players = meta.get("players") or {}
            if any(
                value is not None and value != AI_UID and str(value) == uid
                for value in players.values()
            ):
                result.append(meta)
        result.sort(key=lambda m: int(m.get("updated_at", 0)), reverse=True)
        return result

    def find_active_for_uid(self, uid: str) -> dict[str, Any] | None:
        games = self.find_games_for_uid(uid, active_only=True)
        return games[0] if games else None

    def source_label(self, meta: dict[str, Any]) -> str:
        """对局来源（群聊/私聊 + UMO 标识）的展示与日志文本。"""
        group_id = str(meta.get("group_id", "") or "")
        group_name = str(meta.get("group_name", "") or "")
        platform = str(meta.get("platform", "") or "")
        umo = str(meta.get("umo", "") or "")
        if umo:
            if not platform:
                platform = umo.split(":", 1)[0]
            if not group_id:
                parts = umo.split(":")
                if len(parts) >= 3 and parts[1] == "GroupMessage":
                    group_id = parts[2]
        if group_id:
            label = f"群聊[{platform or '未知平台'}] {group_id}"
            if group_name:
                label += f"（{group_name}）"
        else:
            label = f"私聊[{platform}]" if platform else "私聊"
        if umo:
            label += f"｜UMO: 「{umo}」"
        return label

    def player_side(self, meta: dict[str, Any], uid: str) -> str | None:
        uid = str(uid or "")
        for side, value in (meta.get("players") or {}).items():
            if value is not None and value != AI_UID and str(value) == uid:
                return side
        return None

    def status_text(self, meta: dict[str, Any]) -> str:
        status = str(meta.get("status", STATUS_PLAYING))
        engine = self.engines.get(meta.get("id", ""))
        winner = meta.get("winner")
        winner_label = engine.side_label(winner) if engine and winner else ""
        if status == STATUS_PLAYING:
            return "进行中"
        if status == "checkmate":
            return f"将死（{winner_label}胜）"
        if status == "stalemate":
            if winner_label:
                return f"困毙（{winner_label}胜）"
            return "逼和"
        if status == "won":
            return f"五子连珠（{winner_label}胜）"
        if status == STATUS_DRAW:
            return "和棋"
        if status == "resigned":
            return f"认输（{winner_label}胜）"
        if status == "abandoned":
            return "已放弃"
        return status

    # ------------------------------------------------------------------ 玩家操作
    def join_game(self, game_id: str, uid: str, *, now: int | None = None) -> tuple[bool, str]:
        with self._lock:
            gid = normalize_game_id(game_id)
            if not gid or gid not in self.games:
                return False, "未找到该对局编号，请检查 # 后的 6 位字母数字。"
            meta = self.games[gid]
            engine = self.engines[gid]
            uid = str(uid or "")
            if not uid:
                return False, "无法获取你的用户 ID（UID）。"
            if meta["mode"] != MODE_PVP:
                return False, f"对局 {gid} 是人机模式，无需加入。"
            players = meta["players"]
            if self.player_side(meta, uid):
                return False, f"你已在对局 {gid} 中。"
            if meta["status"] != STATUS_PLAYING:
                return False, f"对局 {gid} 已结束。"
            waiting_side = next(
                (side for side in engine.sides if players.get(side) is None), None
            )
            if waiting_side is None:
                return False, f"对局 {gid} 已满员。"
            players[waiting_side] = uid
            meta["updated_at"] = int(time.time() if now is None else now)
            self.save()
            return True, waiting_side

    def apply_move(
        self, game_id: str, uid: str, text: str, *, now: int | None = None
    ) -> MoveOutcome:
        with self._lock:
            pair = self.get(game_id)
            if pair is None:
                return MoveOutcome(False, "未找到该对局。", game_id=str(game_id or ""))
            meta, engine = pair
            gid = meta["id"]
            uid = str(uid or "")
            if meta["status"] != STATUS_PLAYING:
                return MoveOutcome(
                    False,
                    f"对局 {gid} 已结束（{self.status_text(meta)}）。",
                    status=meta["status"],
                    winner=meta.get("winner"),
                    game_id=gid,
                    finished=True,
                    game_over=self.status_text(meta),
                )
            if not engine.sides or engine.is_over():
                self._sync_status(meta, engine)
                self.save()
                return MoveOutcome(
                    False,
                    f"对局 {gid} 已结束（{self.status_text(meta)}）。",
                    status=meta["status"],
                    winner=meta.get("winner"),
                    game_id=gid,
                    finished=True,
                    game_over=self.status_text(meta),
                )
            if meta["mode"] == MODE_PVP and any(
                meta["players"].get(item) is None for item in engine.sides
            ):
                return MoveOutcome(
                    False,
                    f"对局 {gid} 正在等待另一位玩家加入，"
                    f"请先发送 /棋 加入 {gid} 后再走棋。",
                    game_id=gid,
                )
            side = engine.turn
            owner = meta["players"].get(side)
            if meta["mode"] == MODE_PVP:
                if owner is None:
                    return MoveOutcome(
                        False,
                        f"对局 {gid} 正在等待另一位玩家，请先发送 /棋 加入 {gid}。",
                        game_id=gid,
                    )
                if owner != uid:
                    return MoveOutcome(
                        False,
                        f"现在轮到{engine.side_label(side)}（UID {owner}）走棋。",
                        game_id=gid,
                    )
            elif owner != uid:
                return MoveOutcome(False, "现在不是你的回合。", game_id=gid)

            result = engine.move(text)
            if not result.ok:
                return MoveOutcome(
                    False,
                    result.message,
                    game_id=gid,
                    status=meta["status"],
                    winner=meta.get("winner"),
                )
            stamp = int(time.time() if now is None else now)
            meta["updated_at"] = stamp
            meta["last_move"] = result.notation
            self._sync_status(meta, engine)
            player_message = result.message
            ai_message = ""
            ai_notation = ""
            if meta["mode"] == MODE_PVE and meta["status"] == STATUS_PLAYING:
                ai_text = choose_ai_move(engine)
                if ai_text:
                    ai_result = engine.move(ai_text)
                    if ai_result.ok:
                        ai_message = ai_result.message
                        ai_notation = ai_result.notation
                        meta["updated_at"] = stamp
                        meta["last_move"] = ai_notation
                        self._sync_status(meta, engine)
            self.save()
            return MoveOutcome(
                True,
                player_message,
                ai_message,
                notation=result.notation,
                ai_notation=ai_notation,
                status=meta["status"],
                winner=meta.get("winner"),
                game_id=gid,
                finished=meta["status"] != STATUS_PLAYING,
                game_over=self.status_text(meta) if meta["status"] != STATUS_PLAYING else "",
            )

    def _sync_status(self, meta: dict[str, Any], engine: BaseEngine) -> None:
        if engine.is_over():
            meta["status"] = engine.status()
            meta["winner"] = engine.winner
        else:
            meta["status"] = STATUS_PLAYING
            meta["winner"] = None

    def resign(
        self, game_id: str, uid: str, *, now: int | None = None
    ) -> tuple[bool, str]:
        with self._lock:
            pair = self.get(game_id)
            if pair is None:
                return False, "未找到该对局。"
            meta, engine = pair
            gid = meta["id"]
            uid = str(uid or "")
            if meta["status"] != STATUS_PLAYING:
                return False, f"对局 {gid} 已结束（{self.status_text(meta)}）。"
            side = self.player_side(meta, uid)
            if side is None:
                return False, f"你不是对局 {gid} 的玩家，无法认输。"
            other = next((s for s in engine.sides if s != side), None)
            if other is None:
                return False, "无法确定对手。"
            meta["status"] = "resigned"
            meta["winner"] = other
            meta["updated_at"] = int(time.time() if now is None else now)
            self.save()
            return (
                True,
                f"对局 {gid}：{engine.side_label(side)}（UID {uid}）认输，"
                f"{engine.side_label(other)}获胜。",
            )

    def abandon_game(
        self, game_id: str, uid: str, *, now: int | None = None
    ) -> tuple[bool, str]:
        with self._lock:
            pair = self.get(game_id)
            if pair is None:
                return False, "未找到该对局。"
            meta, _engine = pair
            gid = meta["id"]
            uid = str(uid or "")
            if meta["status"] != STATUS_PLAYING:
                return False, f"对局 {gid} 已经是结束状态（{self.status_text(meta)}）。"
            is_player = self.player_side(meta, uid) is not None
            if not is_player and str(meta.get("owner", "")) != uid:
                return False, f"只有对局 {gid} 的玩家可以结束该对局。"
            meta["status"] = "abandoned"
            meta["winner"] = None
            meta["updated_at"] = int(time.time() if now is None else now)
            self.save()
            return True, f"对局 {gid} 已结束（放弃）。"

    def abandon_active_for_uid(
        self,
        uid: str,
        *,
        now: int | None = None,
    ) -> list[str]:
        """放弃该用户进行中的对局，返回被放弃的对局编号列表。"""
        with self._lock:
            games = self.find_games_for_uid(uid, active_only=True)
            abandoned: list[str] = []
            stamp = int(time.time() if now is None else now)
            for meta in games:
                meta["status"] = "abandoned"
                meta["winner"] = None
                meta["updated_at"] = stamp
                abandoned.append(meta["id"])
            if abandoned:
                self.save()
            return abandoned

    # ------------------------------------------------------------------ Web 展示
    def public_game(self, meta: dict[str, Any]) -> dict[str, Any]:
        engine = self.engines.get(meta.get("id", ""))
        game_key = meta.get("game", "")
        game_name = engine.display_name if engine else game_key
        winner = meta.get("winner")
        current_side = engine.turn if engine else None
        return {
            "id": meta.get("id", ""),
            "game": game_key,
            "game_name": game_name,
            "mode": meta.get("mode", MODE_PVE),
            "mode_name": mode_name(meta.get("mode", MODE_PVE)),
            "render": meta.get("render", RENDER_TEXT),
            "render_name": render_name(meta.get("render", RENDER_TEXT)),
            "board_size": meta.get("board_size", 0),
            "status": meta.get("status", STATUS_PLAYING),
            "status_name": self.status_text(meta),
            "active": meta.get("status") == STATUS_PLAYING,
            "winner": winner,
            "winner_name": engine.side_label(winner) if engine and winner else "",
            "current_turn": current_side,
            "current_turn_name": engine.side_label(current_side) if engine and current_side else "",
            "players": dict(meta.get("players") or {}),
            "owner": meta.get("owner", ""),
            "group_id": meta.get("group_id", ""),
            "group_name": meta.get("group_name", ""),
            "platform": meta.get("platform", ""),
            "umo": meta.get("umo", ""),
            "source": self.source_label(meta),
            "created_at": int(meta.get("created_at", 0)),
            "updated_at": int(meta.get("updated_at", 0)),
            "last_move": meta.get("last_move", ""),
        }

    def list_public_games(self, limit: int = 200) -> list[dict[str, Any]]:
        items = [self.public_game(meta) for meta in self.games.values()]
        items.sort(key=lambda m: (not m["active"], -int(m["updated_at"])))
        return items[:limit]


def _mkstemp(directory: Path) -> tuple[int, str]:
    import tempfile

    fd, name = tempfile.mkstemp(prefix="games_", suffix=".json.tmp", dir=str(directory))
    return fd, name
