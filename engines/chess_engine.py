"""国际象棋规则引擎（纯 Python）。

标准 8×8 棋盘，白方在下（1 线）、黑方在上（8 线），白先。
坐标用「字母+数字」：a–h 为列，1–8 为行，如 e2、e4。

着法输入支持两种专业记法：
• 坐标记法（UCI）：``e2e4``、``e2-e4``、``e7e8q``（升变）；
• 标准代数记法（SAN）：``e4``、``Nf3``、``exd5``、``O-O``、``O-O-O``、
  ``e8=Q``、``Qh4#`` 等。

规则覆盖：王车易位、吃过路兵、兵升变、将军、将死、逼和、子力不足和棋、
50 回合规则、三次重复局面和棋。规则类错误一律通过
``MoveResult(ok=False, message=...)`` 返回，不抛异常。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
)

WHITE = "white"
BLACK = "black"
FILES = "abcdefgh"

_GLYPHS = {
    "wK": "♔",
    "wQ": "♕",
    "wR": "♖",
    "wB": "♗",
    "wN": "♘",
    "wP": "♙",
    "bK": "♚",
    "bQ": "♛",
    "bR": "♜",
    "bB": "♝",
    "bN": "♞",
    "bP": "♟",
}
_PROMO_NAMES = {"q": "后", "r": "车", "b": "象", "n": "马"}

_KNIGHT_OFFSETS = (
    (1, 2),
    (2, 1),
    (-1, 2),
    (-2, 1),
    (1, -2),
    (2, -1),
    (-1, -2),
    (-2, -1),
)
_BISHOP_DIRS = ((1, 1), (1, -1), (-1, 1), (-1, -1))
_ROOK_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_KING_DIRS = tuple(
    (df, dr) for df in (-1, 0, 1) for dr in (-1, 0, 1) if not (df == 0 and dr == 0)
)


@dataclass(frozen=True)
class _Move:
    ff: int
    fr: int
    tf: int
    tr: int
    promotion: str = ""  # q / r / b / n
    castle: str = ""  # K（短易位）/ Q（长易位）
    en_passant: bool = False

    def uci(self) -> str:
        text = f"{FILES[self.ff]}{self.fr + 1}{FILES[self.tf]}{self.tr + 1}"
        if self.promotion:
            text += self.promotion
        return text


class ChessEngine(BaseEngine):
    game_id = "chess"
    display_name = "国际象棋"
    sides = (WHITE, BLACK)
    side_names = {WHITE: "白方", BLACK: "黑方"}
    supports_board_size = False
    default_board_size = 8
    min_board_size = 8
    max_board_size = 8

    # ------------------------------------------------------------------ 基础
    def reset(self) -> None:
        self._board: list[list[str | None]] = self._initial_board()
        self._turn = WHITE
        self._castling = {"wK": True, "wQ": True, "bK": True, "bQ": True}
        self._ep: tuple[int, int] | None = None
        self._halfmove = 0
        self._fullmove = 1
        self._status = STATUS_PLAYING
        self._winner: str | None = None
        self._draw_reason = ""
        self._history: list[dict[str, Any]] = []
        self._position_counts: dict[str, int] = {}
        key = self._state_key(self._board, self._turn, self._castling, self._ep)
        self._position_counts[key] = 1

    @staticmethod
    def _initial_board() -> list[list[str | None]]:
        board: list[list[str | None]] = [[None] * 8 for _ in range(8)]
        for f, kind in enumerate("RNBQKBNR"):
            board[0][f] = "w" + kind
            board[7][f] = "b" + kind
        for f in range(8):
            board[1][f] = "wP"
            board[6][f] = "bP"
        return board

    @staticmethod
    def _other(side: str) -> str:
        return BLACK if side == WHITE else WHITE

    @property
    def turn(self) -> str:
        return self._turn

    def status(self) -> str:
        return self._status

    @property
    def winner(self) -> str | None:
        return self._winner

    @staticmethod
    def _state_key(
        board: list[list[str | None]],
        turn: str,
        castling: dict[str, bool],
        ep: tuple[int, int] | None,
    ) -> str:
        rows = "/".join(
            "".join(cell or ".." for cell in row) for row in board
        )
        rights = "".join(
            k for k in ("wK", "wQ", "bK", "bQ") if castling.get(k)
        )
        ep_key = "-" if ep is None else f"{FILES[ep[0]]}{ep[1] + 1}"
        return f"{rows}|{turn}|{rights}|{ep_key}"

    # ------------------------------------------------------------------ 攻击与将军
    def _is_attacked(
        self, board: list[list[str | None]], f: int, r: int, by_color: str
    ) -> bool:
        """by_color 方是否攻击 (f, r) 格。"""
        enemy = by_color[0]
        # 兵
        if by_color == WHITE:
            pr = r - 1
            if pr >= 0:
                for pf in (f - 1, f + 1):
                    if 0 <= pf < 8 and board[pr][pf] == "wP":
                        return True
        else:
            pr = r + 1
            if pr < 8:
                for pf in (f - 1, f + 1):
                    if 0 <= pf < 8 and board[pr][pf] == "bP":
                        return True
        # 马
        for df, dr in _KNIGHT_OFFSETS:
            tf, tr = f + df, r + dr
            if 0 <= tf < 8 and 0 <= tr < 8 and board[tr][tf] == enemy + "N":
                return True
        # 王
        for df, dr in _KING_DIRS:
            tf, tr = f + df, r + dr
            if 0 <= tf < 8 and 0 <= tr < 8 and board[tr][tf] == enemy + "K":
                return True
        # 车 / 后
        for df, dr in _ROOK_DIRS:
            tf, tr = f + df, r + dr
            while 0 <= tf < 8 and 0 <= tr < 8:
                piece = board[tr][tf]
                if piece is not None:
                    if piece[0] == enemy and piece[1] in "RQ":
                        return True
                    break
                tf += df
                tr += dr
        # 象 / 后
        for df, dr in _BISHOP_DIRS:
            tf, tr = f + df, r + dr
            while 0 <= tf < 8 and 0 <= tr < 8:
                piece = board[tr][tf]
                if piece is not None:
                    if piece[0] == enemy and piece[1] in "BQ":
                        return True
                    break
                tf += df
                tr += dr
        return False

    @staticmethod
    def _find_king(
        board: list[list[str | None]], side: str
    ) -> tuple[int, int] | None:
        target = side[0] + "K"
        for r in range(8):
            for f in range(8):
                if board[r][f] == target:
                    return f, r
        return None

    def _in_check(self, board: list[list[str | None]], side: str) -> bool:
        king = self._find_king(board, side)
        if king is None:
            return False
        return self._is_attacked(board, king[0], king[1], self._other(side))

    # ------------------------------------------------------------------ 着法生成
    def _pseudo_moves_for(
        self,
        board: list[list[str | None]],
        side: str,
        castling: dict[str, bool],
        ep: tuple[int, int] | None,
    ) -> list[_Move]:
        moves: list[_Move] = []
        own = side[0]
        enemy = self._other(side)[0]
        forward = 1 if side == WHITE else -1
        start_rank = 1 if side == WHITE else 6
        promo_rank = 7 if side == WHITE else 0

        for r in range(8):
            for f in range(8):
                piece = board[r][f]
                if piece is None or piece[0] != own:
                    continue
                kind = piece[1]
                if kind == "P":
                    tr = r + forward
                    if 0 <= tr < 8:
                        if board[tr][f] is None:
                            if tr == promo_rank:
                                for promo in ("q", "r", "b", "n"):
                                    moves.append(_Move(f, r, f, tr, promotion=promo))
                            else:
                                moves.append(_Move(f, r, f, tr))
                                if r == start_rank:
                                    tr2 = r + 2 * forward
                                    if board[tr2][f] is None:
                                        moves.append(_Move(f, r, f, tr2))
                        for df in (-1, 1):
                            tf = f + df
                            if not (0 <= tf < 8):
                                continue
                            target = board[tr][tf]
                            if target is not None and target[0] == enemy:
                                if tr == promo_rank:
                                    for promo in ("q", "r", "b", "n"):
                                        moves.append(
                                            _Move(f, r, tf, tr, promotion=promo)
                                        )
                                else:
                                    moves.append(_Move(f, r, tf, tr))
                            elif target is None and ep is not None and (tf, tr) == ep:
                                moves.append(
                                    _Move(f, r, tf, tr, en_passant=True)
                                )
                elif kind == "N":
                    for df, dr in _KNIGHT_OFFSETS:
                        tf, tr = f + df, r + dr
                        if 0 <= tf < 8 and 0 <= tr < 8:
                            target = board[tr][tf]
                            if target is None or target[0] == enemy:
                                moves.append(_Move(f, r, tf, tr))
                elif kind in "BRQ":
                    dirs: tuple[tuple[int, int], ...] = ()
                    if kind in "RQ":
                        dirs += _ROOK_DIRS
                    if kind in "BQ":
                        dirs += _BISHOP_DIRS
                    for df, dr in dirs:
                        tf, tr = f + df, r + dr
                        while 0 <= tf < 8 and 0 <= tr < 8:
                            target = board[tr][tf]
                            if target is None:
                                moves.append(_Move(f, r, tf, tr))
                            else:
                                if target[0] == enemy:
                                    moves.append(_Move(f, r, tf, tr))
                                break
                            tf += df
                            tr += dr
                elif kind == "K":
                    for df, dr in _KING_DIRS:
                        tf, tr = f + df, r + dr
                        if 0 <= tf < 8 and 0 <= tr < 8:
                            target = board[tr][tf]
                            if target is None or target[0] == enemy:
                                moves.append(_Move(f, r, tf, tr))
                    # 王车易位
                    home = 0 if side == WHITE else 7
                    if f == 4 and r == home:
                        enemy_side = self._other(side)
                        if not self._is_attacked(board, 4, home, enemy_side):
                            key_prefix = "w" if side == WHITE else "b"
                            rook = own + "R"
                            if (
                                castling.get(key_prefix + "K")
                                and board[home][7] == rook
                                and board[home][5] is None
                                and board[home][6] is None
                                and not self._is_attacked(
                                    board, 5, home, enemy_side
                                )
                                and not self._is_attacked(
                                    board, 6, home, enemy_side
                                )
                            ):
                                moves.append(
                                    _Move(4, home, 6, home, castle="K")
                                )
                            if (
                                castling.get(key_prefix + "Q")
                                and board[home][0] == rook
                                and board[home][1] is None
                                and board[home][2] is None
                                and board[home][3] is None
                                and not self._is_attacked(
                                    board, 3, home, enemy_side
                                )
                                and not self._is_attacked(
                                    board, 2, home, enemy_side
                                )
                            ):
                                moves.append(
                                    _Move(4, home, 2, home, castle="Q")
                                )
        return moves

    @staticmethod
    def _apply_to_board(
        board: list[list[str | None]], move: _Move
    ) -> None:
        piece = board[move.fr][move.ff]
        if piece is None:
            return
        board[move.fr][move.ff] = None
        if move.en_passant:
            board[move.fr][move.tf] = None
        if move.castle == "K":
            board[move.fr][7] = None
            board[move.fr][5] = piece[0] + "R"
        elif move.castle == "Q":
            board[move.fr][0] = None
            board[move.fr][3] = piece[0] + "R"
        if move.promotion:
            piece = piece[0] + move.promotion.upper()
        board[move.tr][move.tf] = piece

    def _legal_moves_for(
        self,
        board: list[list[str | None]],
        side: str,
        castling: dict[str, bool],
        ep: tuple[int, int] | None,
    ) -> list[_Move]:
        legal: list[_Move] = []
        for move in self._pseudo_moves_for(board, side, castling, ep):
            copy = [row[:] for row in board]
            self._apply_to_board(copy, move)
            if not self._in_check(copy, side):
                legal.append(move)
        return legal

    def _update_castling(
        self,
        castling: dict[str, bool],
        move: _Move,
        piece: str,
        captured: str | None,
    ) -> dict[str, bool]:
        updated = dict(castling)
        if piece[1] == "K":
            if piece[0] == "w":
                updated["wK"] = updated["wQ"] = False
            else:
                updated["bK"] = updated["bQ"] = False
        if piece[1] == "R":
            corner_map = {
                (0, 0): "wQ",
                (7, 0): "wK",
                (0, 7): "bQ",
                (7, 7): "bK",
            }
            key = corner_map.get((move.ff, move.fr))
            if key:
                updated[key] = False
        if captured is not None and captured[1] == "R":
            corner_map = {
                (0, 0): "wQ",
                (7, 0): "wK",
                (0, 7): "bQ",
                (7, 7): "bK",
            }
            key = corner_map.get((move.tf, move.tr))
            if key:
                updated[key] = False
        return updated

    # ------------------------------------------------------------------ SAN
    def _san_base(
        self,
        board: list[list[str | None]],
        side: str,
        move: _Move,
        legal: list[_Move],
    ) -> str:
        piece = board[move.fr][move.ff]
        if piece is None:
            return move.uci()
        kind = piece[1]
        if move.castle == "K":
            return "O-O"
        if move.castle == "Q":
            return "O-O-O"
        capture = board[move.tr][move.tf] is not None or move.en_passant
        if kind == "P":
            text = (FILES[move.ff] + "x") if capture else ""
            text += f"{FILES[move.tf]}{move.tr + 1}"
            if move.promotion:
                text += "=" + move.promotion.upper()
            return text
        text = kind
        competitors = []
        for other in legal:
            if other is move or other == move:
                continue
            if other.tf == move.tf and other.tr == move.tr:
                other_piece = board[other.fr][other.ff]
                if other_piece is not None and other_piece[1] == kind:
                    competitors.append(other)
        if competitors:
            same_file = any(o.ff == move.ff for o in competitors)
            same_rank = any(o.fr == move.fr for o in competitors)
            if not same_file:
                text += FILES[move.ff]
            elif not same_rank:
                text += str(move.fr + 1)
            else:
                text += FILES[move.ff] + str(move.fr + 1)
        if capture:
            text += "x"
        text += f"{FILES[move.tf]}{move.tr + 1}"
        return text

    # ------------------------------------------------------------------ 状态判定
    def _insufficient_material(self, board: list[list[str | None]]) -> bool:
        minors: list[str] = []
        for row in board:
            for piece in row:
                if piece is None or piece[1] == "K":
                    continue
                if piece[1] in "PQR":
                    return False
                minors.append(piece)
        if len(minors) <= 1:
            return True
        if all(p[1] == "B" for p in minors):
            colors = set()
            for r in range(8):
                for f in range(8):
                    piece = board[r][f]
                    if piece is not None and piece[1] == "B":
                        colors.add((f + r) % 2)
            return len(colors) <= 1
        return False

    def _evaluate(
        self,
        board: list[list[str | None]],
        side: str,
        castling: dict[str, bool],
        ep: tuple[int, int] | None,
        halfmove: int,
    ) -> tuple[str, str | None, str]:
        in_check = self._in_check(board, side)
        moves = self._legal_moves_for(board, side, castling, ep)
        if not moves:
            if in_check:
                return STATUS_CHECKMATE, self._other(side), ""
            return STATUS_STALEMATE, None, "逼和（无子可走且未被将军）"
        if halfmove >= 100:
            return STATUS_DRAW, None, "50 回合规则"
        if self._insufficient_material(board):
            return STATUS_DRAW, None, "子力不足"
        key = self._state_key(board, side, castling, ep)
        if self._position_counts.get(key, 0) >= 3:
            return STATUS_DRAW, None, "三次重复局面"
        if in_check:
            return STATUS_CHECK, None, ""
        return STATUS_PLAYING, None, ""

    def _status_text(self) -> str:
        mapping = {
            STATUS_CHECKMATE: "将死",
            STATUS_STALEMATE: f"逼和·{self._draw_reason}",
            STATUS_DRAW: f"和棋·{self._draw_reason}",
        }
        return mapping.get(self._status, self._status)

    # ------------------------------------------------------------------ 输入解析
    def _parse_input(
        self, text: str, legal: list[_Move]
    ) -> tuple[_Move | None, str]:
        raw = str(text or "").strip()
        if not raw:
            return None, "请输入着法，例如 e2e4 或 e4。"
        compact = raw.replace(" ", "")

        # 王车易位：O-O / O-O-O（兼 0-0、中文「短易位 / 长易位」）
        upper = compact.upper().replace("0", "O")
        castle_side = ""
        if upper in ("O-O", "OO", "短易位", "王翼易位"):
            castle_side = "K"
        elif upper in ("O-O-O", "OOO", "长易位", "后翼易位"):
            castle_side = "Q"
        if castle_side:
            for move in legal:
                if move.castle == castle_side:
                    return move, ""
            return (
                None,
                "现在不能进行王车易位（王或车已移动、路径被挡、或王正被将军/经过受攻击格）。",
            )

        # 坐标记法：e2e4 / e2-e4 / e7e8q / e7e8=Q
        coord = re.fullmatch(
            r"([a-hA-H])([1-8])-?([a-hA-H])([1-8])(?:=?([qrbnQRBN]))?",
            compact,
        )
        if coord:
            ff = ord(coord.group(1).lower()) - ord("a")
            fr = int(coord.group(2)) - 1
            tf = ord(coord.group(3).lower()) - ord("a")
            tr = int(coord.group(4)) - 1
            promo = (coord.group(5) or "").lower()
            candidates = [
                mv
                for mv in legal
                if mv.ff == ff and mv.fr == fr and mv.tf == tf and mv.tr == tr
            ]
            if not candidates:
                return (
                    None,
                    f"着法 {compact} 不合法：目标被阻挡、棋子走法不对，"
                    "或走后己方王会被将军。",
                )
            promo_moves = [mv for mv in candidates if mv.promotion]
            if promo_moves:
                if promo:
                    matched = [mv for mv in promo_moves if mv.promotion == promo]
                    if not matched:
                        return None, "升变棋子只能是 后(Q)、车(R)、象(B)、马(N)。"
                    return matched[0], ""
                matched = [mv for mv in promo_moves if mv.promotion == "q"]
                return matched[0], ""
            if promo:
                return None, "只有兵到达底线时才能升变。"
            return candidates[0], ""

        # 标准代数记法（SAN）
        san_in = raw
        for token in ("e.p.", "e.p"):
            san_in = san_in.replace(token, "")
        san_in = san_in.replace("0", "O").replace(" ", "")
        san_in = san_in.rstrip("+#!?！？")
        san_in = re.sub(r"^([a-h][1-8])([QRBNqrbn])$", r"\1=\2", san_in)
        if san_in in ("OO",):
            san_in = "O-O"
        elif san_in in ("OOO",):
            san_in = "O-O-O"

        exact = [
            mv
            for mv in legal
            if self._san_base(self._board, self._turn, mv, legal) == san_in
        ]
        if len(exact) == 1:
            return exact[0], ""
        if not exact:
            lowered = san_in.lower()
            fuzzy = [
                mv
                for mv in legal
                if self._san_base(self._board, self._turn, mv, legal).lower()
                == lowered
            ]
            if len(fuzzy) == 1:
                return fuzzy[0], ""
            if len(fuzzy) > 1:
                exact = fuzzy
        if len(exact) > 1:
            return (
                None,
                f"着法 {san_in} 不明确，请使用坐标记法（如 e2e4）或补全消歧字母/数字。",
            )
        return (
            None,
            f"无法识别的着法：{raw}。请使用坐标（如 e2e4）或标准代数记法"
            "（如 Nf3、O-O、e8=Q）。",
        )

    # ------------------------------------------------------------------ 走棋
    def move(self, text: str) -> MoveResult:
        if self._status in TERMINAL_STATUSES:
            return MoveResult(
                False,
                f"对局已结束（{self._status_text()}），请重新开始一局。",
            )
        legal = self._legal_moves_for(
            self._board, self._turn, self._castling, self._ep
        )
        parsed, error = self._parse_input(text, legal)
        if parsed is None:
            return MoveResult(False, error)
        move = parsed
        side = self._turn
        piece = self._board[move.fr][move.ff]
        assert piece is not None
        captured_piece = self._board[move.tr][move.tf]
        if move.en_passant:
            captured_piece = self._board[move.fr][move.tf]

        san_base = self._san_base(self._board, side, move, legal)

        self._apply_to_board(self._board, move)
        self._castling = self._update_castling(
            self._castling, move, piece, captured_piece
        )
        new_ep: tuple[int, int] | None = None
        if piece[1] == "P" and abs(move.tr - move.fr) == 2:
            new_ep = (move.ff, (move.fr + move.tr) // 2)
        self._ep = new_ep
        if piece[1] == "P" or captured_piece is not None:
            self._halfmove = 0
        else:
            self._halfmove += 1
        if side == BLACK:
            self._fullmove += 1
        self._turn = self._other(side)

        key = self._state_key(self._board, self._turn, self._castling, self._ep)
        self._position_counts[key] = self._position_counts.get(key, 0) + 1
        self._status, self._winner, self._draw_reason = self._evaluate(
            self._board, self._turn, self._castling, self._ep, self._halfmove
        )

        suffix = ""
        if self._status == STATUS_CHECKMATE:
            suffix = "#"
        elif self._status == STATUS_CHECK:
            suffix = "+"
        san = san_base + suffix
        self._history.append({"san": san, "uci": move.uci()})

        from_square = f"{FILES[move.ff]}{move.fr + 1}"
        to_square = f"{FILES[move.tf]}{move.tr + 1}"
        message = (
            f"{self.side_label(side)} {_GLYPHS.get(piece, piece)} "
            f"{from_square}→{to_square}"
        )
        if move.castle:
            message += "（王车易位·" + ("短易位" if move.castle == "K" else "长易位") + "）"
        if move.promotion:
            message += f"（兵升变为{_PROMO_NAMES.get(move.promotion, move.promotion)}）"
        if captured_piece is not None:
            message += (
                f"，吃掉{self.side_label(self._other(side))}"
                f"{_GLYPHS.get(captured_piece, captured_piece)}"
            )
        if self._status == STATUS_CHECKMATE:
            message += f"，将死！{self.side_label(side)}获胜。"
        elif self._status == STATUS_STALEMATE:
            message += f"，{self._draw_reason}，和棋。"
        elif self._status == STATUS_CHECK:
            message += f"，将军！{self.side_label(self._turn)}需应将。"
        elif self._status == STATUS_DRAW:
            message += f"，和棋（{self._draw_reason}）。"
        else:
            message += f"，轮到{self.side_label(self._turn)}。"

        return MoveResult(
            True,
            message,
            notation=san,
            side=side,
            captured=_GLYPHS.get(captured_piece, "") if captured_piece else "",
            from_square=from_square,
            to_square=to_square,
            status=self._status,
            winner=self._winner,
        )

    def legal_moves(self) -> list[str]:
        if self._status in TERMINAL_STATUSES:
            return []
        return [
            move.uci()
            for move in self._legal_moves_for(
                self._board, self._turn, self._castling, self._ep
            )
        ]

    # ------------------------------------------------------------------ 展示
    def board_text(self) -> str:
        lines = ["    " + "  ".join(FILES) + "  "]
        for r in range(7, -1, -1):
            cells = []
            for f in range(8):
                piece = self._board[r][f]
                cells.append((_GLYPHS.get(piece, "?") if piece else "·") + " ")
            lines.append(f"{r + 1:>2}  " + " ".join(cells) + f"  {r + 1}")
        lines.append("    " + "  ".join(FILES) + "  ")
        return "\n".join(lines)

    def help_text(self) -> str:
        return (
            "【国际象棋】\n"
            "• 棋盘 8×8，白方在下、黑方在上，白先。\n"
            "• 坐标：字母+数字（a–h 列、1–8 行），如 e2、e4。\n"
            "• 着法：坐标写法 e2e4，或标准代数记法 Nf3、exd5、O-O、O-O-O、"
            "e8=Q（兵升变）、Qh4#。\n"
            "• 棋子：王(K)、后(Q)、车(R)、象(B)、马(N)、兵(P)。\n"
            "• 规则：王车易位（短/长易位）、吃过路兵、兵升变。\n"
            "• 术语：将军(+)、将死(#)、逼和（无子可走且未被将军，和棋）、"
            "子力不足和棋、50 回合规则、三次重复局面和棋。"
        )

    # ------------------------------------------------------------------ 存取
    def to_dict(self) -> dict[str, Any]:
        return {
            "game": self.game_id,
            "board": [row[:] for row in self._board],
            "turn": self._turn,
            "castling": dict(self._castling),
            "ep": list(self._ep) if self._ep is not None else None,
            "halfmove": self._halfmove,
            "fullmove": self._fullmove,
            "status": self._status,
            "winner": self._winner,
            "draw_reason": self._draw_reason,
            "position_counts": dict(self._position_counts),
            "history": [dict(item) for item in self._history],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChessEngine":
        board = data.get("board")
        if (
            not isinstance(board, list)
            or len(board) != 8
            or any(not isinstance(row, list) or len(row) != 8 for row in board)
        ):
            raise ValueError("国际象棋存档棋盘格式不正确。")
        engine = cls()
        engine._board = [list(row) for row in board]
        engine._turn = data.get("turn", WHITE)
        if engine._turn not in (WHITE, BLACK):
            raise ValueError("国际象棋存档行棋方不正确。")
        castling = data.get("castling") or {}
        engine._castling = {
            key: bool(castling.get(key, False))
            for key in ("wK", "wQ", "bK", "bQ")
        }
        ep = data.get("ep")
        engine._ep = (int(ep[0]), int(ep[1])) if ep else None
        engine._halfmove = int(data.get("halfmove", 0))
        engine._fullmove = int(data.get("fullmove", 1))
        engine._status = data.get("status", STATUS_PLAYING)
        engine._winner = data.get("winner")
        engine._draw_reason = str(data.get("draw_reason", ""))
        engine._position_counts = {
            str(k): int(v) for k, v in (data.get("position_counts") or {}).items()
        }
        engine._history = list(data.get("history") or [])
        return engine
