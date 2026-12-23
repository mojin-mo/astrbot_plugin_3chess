"""中国象棋规则引擎（纯 Python）。

棋盘 9 路 × 10 线，红方在下（1 线）、黑方在上（10 线），红先。
坐标用「字母+数字」：a–i 为九路（屏幕/棋盘从左到右），1–10 为十线。
着法输入采用 ICCS 记法：起点 + 终点，如 ``h3e3``（炮二平五），
也接受 ``h3-e3``、``h3 e3`` 等写法。

规则覆盖：马蹩腿、象塞眼不过河、士/将不出九宫、炮隔子吃、兵卒过河横走、
将帅不能照面（飞将）、将军、将死、困毙（无子可走判负）与和棋判定
（三次重复局面 / 60 回合无吃子）。
"""

from __future__ import annotations

from typing import Any

from .base import (
    STATUS_CHECK,
    STATUS_CHECKMATE,
    STATUS_DRAW,
    STATUS_PLAYING,
    STATUS_STALEMATE,
    TERMINAL_STATUSES,
    BaseEngine,
    MoveResult,
    find_coords,
)

RED = "red"
BLACK = "black"
FILES = "abcdefghi"

_RED_GLYPHS = {
    "K": "帅",
    "A": "仕",
    "B": "相",
    "N": "马",
    "R": "车",
    "C": "炮",
    "P": "兵",
}
_BLACK_GLYPHS = {
    "K": "将",
    "A": "士",
    "B": "象",
    "N": "馬",
    "R": "車",
    "C": "砲",
    "P": "卒",
}
_GLYPHS = {"r": _RED_GLYPHS, "b": _BLACK_GLYPHS}

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_HORSE_OFFSETS = (
    (2, 1),
    (2, -1),
    (-2, 1),
    (-2, -1),
    (1, 2),
    (1, -2),
    (-1, 2),
    (-1, -2),
)


def _glyph(piece: str) -> str:
    return _GLYPHS[piece[0]][piece[1]]


class XiangqiEngine(BaseEngine):
    game_id = "xiangqi"
    display_name = "中国象棋"
    sides = (RED, BLACK)
    side_names = {RED: "红方", BLACK: "黑方"}
    supports_board_size = False
    default_board_size = 9
    min_board_size = 9
    max_board_size = 9

    # ------------------------------------------------------------------ 基础
    def reset(self) -> None:
        self._board: list[list[str | None]] = self._initial_board()
        self._turn = RED
        self._status = STATUS_PLAYING
        self._winner: str | None = None
        self._draw_reason = ""
        self._history: list[dict[str, Any]] = []
        self._no_capture_plies = 0
        self._position_counts: dict[str, int] = {}
        key = self._position_key()
        self._position_counts[key] = 1

    @staticmethod
    def _initial_board() -> list[list[str | None]]:
        board: list[list[str | None]] = [[None] * 9 for _ in range(10)]
        back = "RNBAKABNR"
        for f, kind in enumerate(back):
            board[0][f] = "r" + kind
            board[9][f] = "b" + kind
        for f in (1, 7):
            board[2][f] = "rC"
            board[7][f] = "bC"
        for f in (0, 2, 4, 6, 8):
            board[3][f] = "rP"
            board[6][f] = "bP"
        return board

    @staticmethod
    def _other(color: str) -> str:
        return BLACK if color == RED else RED

    @property
    def turn(self) -> str:
        return self._turn

    def status(self) -> str:
        return self._status

    @property
    def winner(self) -> str | None:
        return self._winner

    def _position_key(self) -> str:
        rows = "/".join(
            "".join(cell or ".." for cell in row) for row in self._board
        )
        return f"{rows}|{self._turn}"

    # ------------------------------------------------------------------ 规则
    @staticmethod
    def _in_palace(color: str, f: int, r: int) -> bool:
        if not (3 <= f <= 5):
            return False
        if color == RED:
            return 0 <= r <= 2
        return 7 <= r <= 9

    def _pseudo_moves_for(
        self, board: list[list[str | None]], color: str
    ) -> list[tuple[int, int, int, int]]:
        """生成伪合法着法 (起点行, 起点列, 终点行, 终点列)，不检查送将。"""
        moves: list[tuple[int, int, int, int]] = []
        own = "r" if color == RED else "b"
        enemy = "b" if color == RED else "r"

        def add(fr: int, ff: int, tr: int, tf: int) -> None:
            if 0 <= tr < 10 and 0 <= tf < 9:
                target = board[tr][tf]
                if target is None or target[0] == enemy:
                    moves.append((fr, ff, tr, tf))

        for r in range(10):
            for f in range(9):
                piece = board[r][f]
                if piece is None or piece[0] != own:
                    continue
                kind = piece[1]
                if kind == "K":
                    for dr, df in _DIRECTIONS:
                        tr, tf = r + dr, f + df
                        if self._in_palace(color, tf, tr):
                            add(r, f, tr, tf)
                    # 飞将：同列无子相隔时可将可直接吃对方将
                    for dr in (1, -1):
                        tr = r + dr
                        while 0 <= tr < 10:
                            target = board[tr][f]
                            if target is not None:
                                if target == enemy + "K":
                                    moves.append((r, f, tr, f))
                                break
                            tr += dr
                elif kind == "A":
                    for dr, df in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                        tr, tf = r + dr, f + df
                        if self._in_palace(color, tf, tr):
                            add(r, f, tr, tf)
                elif kind == "B":
                    for dr, df in ((2, 2), (2, -2), (-2, 2), (-2, -2)):
                        tr, tf = r + dr, f + df
                        if not (0 <= tr < 10 and 0 <= tf < 9):
                            continue
                        if color == RED and tr > 4:
                            continue
                        if color == BLACK and tr < 5:
                            continue
                        if board[r + dr // 2][f + df // 2] is not None:
                            continue
                        add(r, f, tr, tf)
                elif kind == "N":
                    for dr, df in _HORSE_OFFSETS:
                        tr, tf = r + dr, f + df
                        if not (0 <= tr < 10 and 0 <= tf < 9):
                            continue
                        lr = r + (dr // 2 if abs(dr) == 2 else 0)
                        lf = f + (df // 2 if abs(df) == 2 else 0)
                        if board[lr][lf] is not None:
                            continue
                        add(r, f, tr, tf)
                elif kind == "R":
                    for dr, df in _DIRECTIONS:
                        tr, tf = r + dr, f + df
                        while 0 <= tr < 10 and 0 <= tf < 9:
                            target = board[tr][tf]
                            if target is None:
                                moves.append((r, f, tr, tf))
                            else:
                                if target[0] == enemy:
                                    moves.append((r, f, tr, tf))
                                break
                            tr += dr
                            tf += df
                elif kind == "C":
                    for dr, df in _DIRECTIONS:
                        tr, tf = r + dr, f + df
                        jumped = False
                        while 0 <= tr < 10 and 0 <= tf < 9:
                            target = board[tr][tf]
                            if not jumped:
                                if target is None:
                                    moves.append((r, f, tr, tf))
                                else:
                                    jumped = True
                            else:
                                if target is not None:
                                    if target[0] == enemy:
                                        moves.append((r, f, tr, tf))
                                    break
                            tr += dr
                            tf += df
                elif kind == "P":
                    forward = 1 if color == RED else -1
                    add(r, f, r + forward, f)
                    crossed = r >= 5 if color == RED else r <= 4
                    if crossed:
                        add(r, f, r, f - 1)
                        add(r, f, r, f + 1)
        return moves

    @staticmethod
    def _find_king(
        board: list[list[str | None]], color: str
    ) -> tuple[int, int] | None:
        target = ("r" if color == RED else "b") + "K"
        for r in range(10):
            for f in range(9):
                if board[r][f] == target:
                    return r, f
        return None

    def _kings_facing(self, board: list[list[str | None]]) -> bool:
        rk = self._find_king(board, RED)
        bk = self._find_king(board, BLACK)
        if rk is None or bk is None or rk[1] != bk[1]:
            return False
        f = rk[1]
        lo, hi = sorted((rk[0], bk[0]))
        return all(board[r][f] is None for r in range(lo + 1, hi))

    def _in_check(self, board: list[list[str | None]], color: str) -> bool:
        if self._kings_facing(board):
            return True
        king = self._find_king(board, color)
        if king is None:
            return False
        kr, kf = king
        enemy = self._other(color)
        for _fr, _ff, tr, tf in self._pseudo_moves_for(board, enemy):
            if tr == kr and tf == kf:
                return True
        return False

    @staticmethod
    def _apply_to_board(
        board: list[list[str | None]], move: tuple[int, int, int, int]
    ) -> str | None:
        fr, ff, tr, tf = move
        piece = board[fr][ff]
        captured = board[tr][tf]
        board[fr][ff] = None
        board[tr][tf] = piece
        return captured

    def _legal_moves_for(
        self, board: list[list[str | None]], color: str
    ) -> list[tuple[int, int, int, int]]:
        result: list[tuple[int, int, int, int]] = []
        for move in self._pseudo_moves_for(board, color):
            fr, ff, tr, tf = move
            copy = [row[:] for row in board]
            captured = self._apply_to_board(copy, move)
            if captured is not None and captured[1] == "K" and captured[0] != (
                "r" if color == RED else "b"
            ):
                result.append(move)
                continue
            if self._in_check(copy, color):
                continue
            result.append(move)
        return result

    @staticmethod
    def _move_to_text(move: tuple[int, int, int, int]) -> str:
        fr, ff, tr, tf = move
        return f"{FILES[ff]}{fr + 1}{FILES[tf]}{tr + 1}"

    # ------------------------------------------------------------------ 走棋
    def move(self, text: str) -> MoveResult:
        if self._status in TERMINAL_STATUSES:
            return MoveResult(
                False,
                f"对局已结束（{self._status_text()}），请重新开始一局。",
            )
        coords = find_coords(text)
        if len(coords) != 2:
            return MoveResult(
                False,
                "请输入起点和终点坐标（字母+数字），例如 h3e3 或 h3-e3。",
            )
        (ff_letter, fr_no), (tf_letter, tr_no) = coords
        if not (
            "a" <= ff_letter <= "i"
            and "a" <= tf_letter <= "i"
            and 1 <= fr_no <= 10
            and 1 <= tr_no <= 10
        ):
            return MoveResult(
                False,
                "坐标超出棋盘范围：纵线 a–i（九路），横线 1–10（十线）。",
            )
        ff = ord(ff_letter) - ord("a")
        tf = ord(tf_letter) - ord("a")
        fr = fr_no - 1
        tr = tr_no - 1
        from_square = f"{FILES[ff]}{fr_no}"
        to_square = f"{FILES[tf]}{tr_no}"
        notation = from_square + to_square

        piece = self._board[fr][ff]
        if piece is None:
            return MoveResult(False, f"起点 {from_square} 没有棋子。")
        if piece[0] != ("r" if self._turn == RED else "b"):
            return MoveResult(
                False,
                f"现在轮到{self.side_label(self._turn)}走棋，"
                f"{from_square} 上的棋子不是{self.side_label(self._turn)}的。",
            )
        target = (fr, ff, tr, tf)
        legal = self._legal_moves_for(self._board, self._turn)
        if target not in legal:
            return MoveResult(
                False,
                f"无效着法：{notation}。请检查是否违反规则"
                "（如蹩马腿、塞象眼、炮需隔子吃、士象将不出界、将帅照面或送将）。",
                notation=notation,
                from_square=from_square,
                to_square=to_square,
            )

        side = self._turn
        captured_piece = self._board[tr][tf]
        self._board[fr][ff] = None
        self._board[tr][tf] = piece
        self._history.append({"move": notation, "piece": piece, "captured": captured_piece})
        if captured_piece is not None:
            self._no_capture_plies = 0
        else:
            self._no_capture_plies += 1
        self._turn = self._other(side)
        key = self._position_key()
        self._position_counts[key] = self._position_counts.get(key, 0) + 1
        self._status, self._winner, self._draw_reason = self._evaluate()

        message = f"{self.side_label(side)} {_glyph(piece)} {from_square}→{to_square}"
        if captured_piece is not None:
            message += f"，吃掉{self.side_label(self._other(side))}{_glyph(captured_piece)}"
        if self._status == STATUS_CHECKMATE:
            message += f"，将死！{self.side_label(side)}获胜。"
        elif self._status == STATUS_STALEMATE:
            message += (
                f"，困毙！{self.side_label(self._turn)}无子可走，"
                f"{self.side_label(side)}获胜。"
            )
        elif self._status == STATUS_CHECK:
            message += f"，将军！{self.side_label(self._turn)}需应将。"
        elif self._status == STATUS_DRAW:
            message += f"，和棋（{self._draw_reason}）。"
        else:
            message += f"，轮到{self.side_label(self._turn)}。"

        return MoveResult(
            True,
            message,
            notation=notation,
            side=side,
            captured=_glyph(captured_piece) if captured_piece else "",
            from_square=from_square,
            to_square=to_square,
            status=self._status,
            winner=self._winner,
        )

    def _evaluate(self) -> tuple[str, str | None, str]:
        color = self._turn
        in_check = self._in_check(self._board, color)
        moves = self._legal_moves_for(self._board, color)
        if not moves:
            if in_check:
                return STATUS_CHECKMATE, self._other(color), ""
            # 象棋规则：困毙（无子可走）判负
            return STATUS_STALEMATE, self._other(color), ""
        if self._no_capture_plies >= 120:
            return STATUS_DRAW, None, "60 回合内未吃子"
        key = self._position_key()
        if self._position_counts.get(key, 0) >= 3:
            return STATUS_DRAW, None, "三次重复局面"
        if in_check:
            return STATUS_CHECK, None, ""
        return STATUS_PLAYING, None, ""

    def _status_text(self) -> str:
        mapping = {
            STATUS_CHECKMATE: "将死",
            STATUS_STALEMATE: "困毙",
            STATUS_DRAW: f"和棋·{self._draw_reason}",
        }
        return mapping.get(self._status, self._status)

    def legal_moves(self) -> list[str]:
        if self._status in TERMINAL_STATUSES:
            return []
        return [
            self._move_to_text(move)
            for move in self._legal_moves_for(self._board, self._turn)
        ]

    # ------------------------------------------------------------------ 展示
    def board_text(self) -> str:
        lines = ["    " + "  ".join(FILES)]
        for r in range(9, -1, -1):
            cells = []
            for f in range(9):
                piece = self._board[r][f]
                cells.append((_glyph(piece) if piece else "·") + " ")
            lines.append(f"{r + 1:>2}  " + " ".join(cells) + f"  {r + 1}")
        lines.append("    " + "  ".join(FILES))
        return "\n".join(lines)

    def help_text(self) -> str:
        return (
            "【中国象棋】\n"
            "• 棋盘 9 路 × 10 线，红方在下、黑方在上，红先。\n"
            "• 坐标：字母+数字，如 e1；着法写起点+终点，如 h3e3（炮二平五）。\n"
            "• 棋子：帅/将、仕/士、相/象、马、车、炮、兵/卒。\n"
            "• 规则：马走日蹩马腿，象走田塞象眼且不过河，士将不出九宫，"
            "炮隔一子吃，兵卒过河可横走，将帅不能照面。\n"
            "• 术语：将军、将死、困毙（无子可走判负）、和棋"
            "（三次重复局面或 60 回合无吃子）。"
        )

    # ------------------------------------------------------------------ 存取
    def to_dict(self) -> dict[str, Any]:
        return {
            "game": self.game_id,
            "board": [row[:] for row in self._board],
            "turn": self._turn,
            "status": self._status,
            "winner": self._winner,
            "draw_reason": self._draw_reason,
            "no_capture_plies": self._no_capture_plies,
            "position_counts": dict(self._position_counts),
            "history": [dict(item) for item in self._history],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "XiangqiEngine":
        board = data.get("board")
        if (
            not isinstance(board, list)
            or len(board) != 10
            or any(not isinstance(row, list) or len(row) != 9 for row in board)
        ):
            raise ValueError("中国象棋存档棋盘格式不正确。")
        engine = cls()
        engine._board = [list(row) for row in board]
        engine._turn = data.get("turn", RED)
        if engine._turn not in (RED, BLACK):
            raise ValueError("中国象棋存档行棋方不正确。")
        engine._status = data.get("status", STATUS_PLAYING)
        engine._winner = data.get("winner")
        engine._draw_reason = str(data.get("draw_reason", ""))
        engine._no_capture_plies = int(data.get("no_capture_plies", 0))
        engine._position_counts = {
            str(k): int(v) for k, v in (data.get("position_counts") or {}).items()
        }
        engine._history = list(data.get("history") or [])
        return engine
