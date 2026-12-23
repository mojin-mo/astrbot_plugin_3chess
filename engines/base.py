"""三棋（中国象棋 / 国际象棋 / 五子棋）公共接口与数据模型。

纯 Python 实现，不依赖 AstrBot，可被主插件、Web 后台与单元测试直接复用。
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

STATUS_PLAYING = "playing"
STATUS_CHECK = "check"
STATUS_CHECKMATE = "checkmate"
STATUS_STALEMATE = "stalemate"
STATUS_WON = "won"
STATUS_DRAW = "draw"

TERMINAL_STATUSES = frozenset(
    {STATUS_CHECKMATE, STATUS_STALEMATE, STATUS_WON, STATUS_DRAW}
)

_COORD_RE = re.compile(r"([A-Za-z])\s*(\d{1,2})")


@dataclass
class MoveResult:
    """一次走棋 / 落子的结果。非法操作时 ok=False 且 message 说明原因。"""

    ok: bool
    message: str = ""
    notation: str = ""
    side: str = ""
    captured: str = ""
    from_square: str = ""
    to_square: str = ""
    status: str = STATUS_PLAYING
    winner: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def find_coords(text: str) -> list[tuple[str, int]]:
    """按出现顺序提取文本中的「字母+数字」坐标（不校验棋盘范围）。"""
    return [
        (m.group(1).lower(), int(m.group(2)))
        for m in _COORD_RE.finditer(str(text or ""))
    ]


class BaseEngine(ABC):
    """三棋统一引擎接口。

    一个实例代表一局棋。调用方通过 ``create_engine(game, board_size)`` 创建，
    ``move(text)`` 走棋/落子，``board_text()`` 取文字棋盘，``legal_moves()``
    取合法着法，``status()`` / ``winner`` 取对局状态，``to_dict()`` /
    ``from_dict()`` 做持久化。规则类错误不会抛异常，而是返回
    ``MoveResult(ok=False, message=...)``。
    """

    game_id: ClassVar[str] = ""
    display_name: ClassVar[str] = ""
    sides: ClassVar[tuple[str, str]] = ("", "")
    side_names: ClassVar[dict[str, str]] = {}
    supports_board_size: ClassVar[bool] = False
    default_board_size: ClassVar[int] = 0
    min_board_size: ClassVar[int] = 0
    max_board_size: ClassVar[int] = 0

    def __init__(self, board_size: int | None = None) -> None:
        self.board_size = self._validate_board_size(board_size)
        self.reset()

    def _validate_board_size(self, board_size: int | None) -> int:
        if board_size is None:
            return self.default_board_size
        try:
            size = int(board_size)
        except (TypeError, ValueError) as exc:
            raise ValueError("棋盘大小必须是整数。") from exc
        if not self.supports_board_size and size != self.default_board_size:
            raise ValueError(f"{self.display_name}棋盘大小固定，不能调整。")
        if self.supports_board_size and not (
            self.min_board_size <= size <= self.max_board_size
        ):
            raise ValueError(
                f"棋盘大小必须在 {self.min_board_size}~{self.max_board_size} 之间。"
            )
        return size

    @abstractmethod
    def reset(self) -> None:
        """重新开始一局。"""

    @property
    @abstractmethod
    def turn(self) -> str:
        """当前轮到走棋的一方（见 ``sides``）。"""

    @abstractmethod
    def move(self, text: str) -> MoveResult:
        """走棋 / 落子；text 为玩家输入的坐标记法。"""

    @abstractmethod
    def legal_moves(self) -> list[str]:
        """当前局面全部合法着法（规范化坐标字符串）。"""

    @abstractmethod
    def board_text(self) -> str:
        """返回适合聊天窗口展示的文字棋盘。"""

    @abstractmethod
    def status(self) -> str:
        """返回对局状态：playing / check / checkmate / stalemate / won / draw。"""

    @property
    @abstractmethod
    def winner(self) -> str | None:
        """胜者（side 字符串）；未分胜负时为 None。"""

    def is_over(self) -> bool:
        return self.status() in TERMINAL_STATUSES

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """序列化为可 JSON 化的 dict。"""

    @classmethod
    @abstractmethod
    def from_dict(cls, data: dict[str, Any]) -> "BaseEngine":
        """从 ``to_dict()`` 的结果恢复引擎实例。"""

    def side_label(self, side: str | None) -> str:
        return self.side_names.get(side or "", side or "")

    def help_text(self) -> str:
        return f"【{self.display_name}】使用说明未提供。"
