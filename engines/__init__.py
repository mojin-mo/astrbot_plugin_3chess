"""三棋统一引擎包：中国象棋 / 国际象棋 / 五子棋。

纯 Python 实现，不依赖 AstrBot，可被主插件、Web 后台与单元测试直接复用。

用法::

    from .engines import create_engine, normalize_game

    engine = create_engine("gomoku", board_size=15)
    result = engine.move("H8")
    if result.ok:
        print(result.message)
        print(engine.board_text())
"""

from __future__ import annotations

from .base import (
    STATUS_CHECK,
    STATUS_CHECKMATE,
    STATUS_DRAW,
    STATUS_PLAYING,
    STATUS_STALEMATE,
    STATUS_WON,
    TERMINAL_STATUSES,
    BaseEngine,
    MoveResult,
    find_coords,
)
from .chess_engine import ChessEngine
from .gomoku import GomokuEngine
from .xiangqi import XiangqiEngine

ENGINE_CLASSES: dict[str, type[BaseEngine]] = {
    "xiangqi": XiangqiEngine,
    "chess": ChessEngine,
    "gomoku": GomokuEngine,
}

GAME_ORDER = ("xiangqi", "chess", "gomoku")

_ALIASES: dict[str, str] = {
    # 中国象棋
    "xiangqi": "xiangqi",
    "xq": "xiangqi",
    "cn": "xiangqi",
    "chinese": "xiangqi",
    "chinese_chess": "xiangqi",
    "象棋": "xiangqi",
    "中国象棋": "xiangqi",
    # 国际象棋
    "chess": "chess",
    "international_chess": "chess",
    "intl_chess": "chess",
    "国际象棋": "chess",
    "国象": "chess",
    "西洋棋": "chess",
    # 五子棋
    "gomoku": "gomoku",
    "wuziqi": "gomoku",
    "five": "gomoku",
    "five_in_a_row": "gomoku",
    "renju": "gomoku",
    "五子棋": "gomoku",
    "连珠": "gomoku",
}


def normalize_game(name: str) -> str | None:
    """把中英文别名统一成引擎 id；无法识别返回 None。"""
    text = str(name or "").strip().lower()
    if not text:
        return None
    return _ALIASES.get(text)


def create_engine(game: str, board_size: int | None = None) -> BaseEngine:
    """按游戏名创建引擎实例；未知游戏或非法棋盘大小抛出 ValueError。"""
    game_id = normalize_game(game) or (
        game if game in ENGINE_CLASSES else None
    )
    engine_cls = ENGINE_CLASSES.get(game_id or "")
    if engine_cls is None:
        raise ValueError(
            "不支持的游戏类型，可选：xiangqi（中国象棋）、chess（国际象棋）、"
            "gomoku（五子棋）。"
        )
    return engine_cls(board_size=board_size)


__all__ = [
    "BaseEngine",
    "MoveResult",
    "XiangqiEngine",
    "ChessEngine",
    "GomokuEngine",
    "ENGINE_CLASSES",
    "GAME_ORDER",
    "STATUS_PLAYING",
    "STATUS_CHECK",
    "STATUS_CHECKMATE",
    "STATUS_STALEMATE",
    "STATUS_WON",
    "STATUS_DRAW",
    "TERMINAL_STATUSES",
    "find_coords",
    "normalize_game",
    "create_engine",
]
