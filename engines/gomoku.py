"""五子棋规则引擎（纯 Python）。

自由规则（无禁手）：黑先白后，任意一方在横、竖、斜任一方向先连成五子
（含五子以上）即获胜；棋盘下满且无人连五为和棋。坐标用「字母+数字」：
列字母 A–O（随棋盘大小扩展，最大 A–Y）、行数字 1–15，如 H8。

棋盘大小可在后台设置（5~25，默认 15×15）。
"""

from __future__ import annotations

import re
from typing import Any

from .base import (
    STATUS_DRAW,
    STATUS_PLAYING,
    STATUS_WON,
    TERMINAL_STATUSES,
    BaseEngine,
    MoveResult,
)

BLACK = "black"
WHITE = "white"
_STONES = {BLACK: "●", WHITE: "○"}
_DIRS = ((1, 0), (0, 1), (1, 1), (1, -1))


class GomokuEngine(BaseEngine):
    game_id = "gomoku"
    display_name = "五子棋"
    sides = (BLACK, WHITE)
    side_names = {BLACK: "黑方", WHITE: "白方"}
    supports_board_size = True
    default_board_size = 15
    min_board_size = 5
    max_board_size = 25

    # ------------------------------------------------------------------ 基础
    def __init__(self, board_size: int | None = None) -> None:
        super().__init__(board_size)
        self._size = self.board_size

    def reset(self) -> None:
        size = getattr(self, "board_size", self.default_board_size)
        self._size = size
        self._board: list[list[str | None]] = [
            [None] * size for _ in range(size)
        ]
        self._turn = BLACK
        self._status = STATUS_PLAYING
        self._winner: str | None = None
        self._history: list[str] = []
        self._last_move = None
        self._last_move_side = ""
        self._history: list[str] = []

    @staticmethod
    def _other(side: str) -> str:
        return WHITE if side == BLACK else BLACK

    @property
    def turn(self) -> str:
        return self._turn

    def status(self) -> str:
        return self._status

    @property
    def winner(self) -> str | None:
        return self._winner

    def _coord(self, row: int, col: int) -> str:
        return f"{chr(ord('A') + col)}{row + 1}"

    # ------------------------------------------------------------------ 落子
    def _parse(self, text: str) -> tuple[tuple[int, int] | None, str]:
        raw = str(text or "").strip()
        match = re.fullmatch(r"([A-Za-z])\s*(\d{1,2})", raw)
        if not match:
            return (
                None,
                "请按「字母+数字」输入落子坐标（单个坐标），例如 H8。",
            )
        col = ord(match.group(1).upper()) - ord("A")
        row = int(match.group(2)) - 1
        if not (0 <= col < self._size and 0 <= row < self._size):
            return (
                None,
                f"坐标超出棋盘范围：列 A–{chr(ord('A') + self._size - 1)}，"
                f"行 1–{self._size}。",
            )
        if self._board[row][col] is not None:
            return None, f"{self._coord(row, col)} 已有棋子，请换一个空位。"
        return (row, col), ""

    def _winning_line(self, row: int, col: int, side: str) -> bool:
        for dr, dc in _DIRS:
            count = 1
            for step in (1, -1):
                r, c = row + dr * step, col + dc * step
                while (
                    0 <= r < self._size
                    and 0 <= c < self._size
                    and self._board[r][c] == side
                ):
                    count += 1
                    r += dr * step
                    c += dc * step
            if count >= 5:
                return True
        return False

    def move(self, text: str) -> MoveResult:
        if self._status in TERMINAL_STATUSES:
            return MoveResult(False, "对局已结束，请重新开始一局。")
        position, error = self._parse(text)
        if position is None:
            return MoveResult(False, error)
        row, col = position
        side = self._turn
        coord = self._coord(row, col)
        self._board[row][col] = side
        self._last_move = (row, col)
        self._history.append(coord)

        if self._winning_line(row, col, side):
            self._status = STATUS_WON
            self._winner = side
            message = (
                f"{self.side_label(side)} 落子 {coord}，五子连珠（连五）！"
                f"{self.side_label(side)}获胜。"
            )
        elif all(cell is not None for line in self._board for cell in line):
            self._status = STATUS_DRAW
            self._winner = None
            message = f"{self.side_label(side)} 落子 {coord}，棋盘已满，和棋。"
        else:
            self._turn = self._other(side)
            self._last_move_side = side
            message = (
                f"{self.side_label(side)} 落子 {coord}，"
                f"轮到{self.side_label(self._turn)}。"
            )

        return MoveResult(
            True,
            message,
            notation=coord,
            side=side,
            from_square=coord,
            to_square=coord,
            status=self._status,
            winner=self._winner,
        )

    def legal_moves(self) -> list[str]:
        if self._status in TERMINAL_STATUSES:
            return []
        return [
            self._coord(row, col)
            for row in range(self._size)
            for col in range(self._size)
            if self._board[row][col] is None
        ]

    # ------------------------------------------------------------------ 展示
    def board_text(self) -> str:
        header = "    " + " ".join(
            f"{chr(ord('A') + col)} " for col in range(self._size)
        )
        lines = [header]
        for row in range(self._size - 1, -1, -1):
            cells = []
            for col in range(self._size):
                stone = self._board[row][col]
                cells.append((_STONES.get(stone, "·")) + " ")
            lines.append(f"{row + 1:>2}  " + " ".join(cells) + f" {row + 1}")
        lines.append(header)
        return "\n".join(lines)

    def help_text(self) -> str:
        return (
            "【五子棋】\n"
            f"• 棋盘 {self._size}×{self._size}，黑先白后，黑棋 ●、白棋 ○。\n"
            "• 坐标：列字母+行数字，如 H8；落子只需发一个坐标。\n"
            "• 规则：横、竖、斜任意方向先连成五个或以上同色棋子者胜；"
            "棋盘下满无人连五为和棋。\n"
            "• 本引擎采用无禁手自由规则（不判三三、四四、长连禁手）。\n"
            "• 术语：连五、活四、冲四、双活三（禁手相关）；"
            "棋盘大小可在后台设置（5~25，默认 15×15）。"
        )

    # ------------------------------------------------------------------ 存取
    def to_dict(self) -> dict[str, Any]:
        return {
            "game": self.game_id,
            "board_size": self._size,
            "board": [row[:] for row in self._board],
            "turn": self._turn,
            "status": self._status,
            "winner": self._winner,
            "history": list(self._history),
            "last_move": list(self._last_move) if self._last_move else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GomokuEngine":
        size = int(data.get("board_size", cls.default_board_size))
        engine = cls(board_size=size)
        board = data.get("board")
        if (
            not isinstance(board, list)
            or len(board) != size
            or any(not isinstance(row, list) or len(row) != size for row in board)
        ):
            raise ValueError("五子棋存档棋盘格式不正确。")
        engine._board = [list(row) for row in board]
        engine._turn = data.get("turn", BLACK)
        if engine._turn not in (BLACK, WHITE):
            raise ValueError("五子棋存档行棋方不正确。")
        engine._status = data.get("status", STATUS_PLAYING)
        engine._winner = data.get("winner")
        engine._history = list(data.get("history") or [])
        last = data.get("last_move")
        engine._last_move = (int(last[0]), int(last[1])) if last else None
        return engine
