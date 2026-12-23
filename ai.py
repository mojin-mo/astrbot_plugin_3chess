"""三棋内置人机 AI（纯 Python，不依赖 AstrBot）。

- 五子棋：先找己方一步必胜点、再封堵对方一步必胜点，其余位置按连子/活口评分。
- 国际象棋：两层搜索（己方着法 + 对手最佳应手）+ 子力评估，一步将死优先。
- 中国象棋：分支多、手机端计算慢，使用一层子力评估 + 对手吃子威胁惩罚，并设时限。
"""

from __future__ import annotations

import random
import re
import time
from typing import Any

from .engines import BaseEngine

_PIECE_VALUES = {
    "P": 1.0,
    "N": 3.0,
    "B": 3.1,
    "R": 5.0,
    "Q": 9.0,
    "K": 0.0,
}
_SIDE_PREFIX = {"red": "r", "white": "w", "black": "b"}
_DIRS = ((1, 0), (0, 1), (1, 1), (1, -1))
_WIN_VALUE = 100_000.0
_INF = float("inf")
_TIME_BUDGET = 1.2
_XQ_MOVE_RE = re.compile(r"^([a-i])(10|[1-9])([a-i])(10|[1-9])$")
_CHESS_MOVE_RE = re.compile(r"^([a-h])([1-8])([a-h])([1-8])([qrbn])?$")


def choose_ai_move(engine: BaseEngine) -> str | None:
    """为当前轮到走棋的一方选择一步着法；无合法着法返回 None。"""
    legal = engine.legal_moves()
    if not legal:
        return None
    if engine.game_id == "gomoku":
        return _choose_gomoku(engine, legal)
    return _choose_material(engine, legal)


def _clone(engine: BaseEngine) -> BaseEngine:
    return type(engine).from_dict(engine.to_dict())


# ---------------------------------------------------------------------- 五子棋
def _parse_gomoku_coord(coord: str) -> tuple[int, int]:
    col = ord(coord[0].upper()) - ord("A")
    row = int(coord[1:]) - 1
    return row, col


def _gomoku_would_win(
    board: list[list[str | None]], row: int, col: int, side: str, size: int
) -> bool:
    for dr, dc in _DIRS:
        count = 1
        for step in (1, -1):
            r, c = row + dr * step, col + dc * step
            while 0 <= r < size and 0 <= c < size and board[r][c] == side:
                count += 1
                r += dr * step
                c += dc * step
        if count >= 5:
            return True
    return False


def _gomoku_line_score(
    board: list[list[str | None]], row: int, col: int, side: str, size: int
) -> float:
    total = 0.0
    for dr, dc in _DIRS:
        count = 1
        open_ends = 0
        for step in (1, -1):
            r, c = row + dr * step, col + dc * step
            while 0 <= r < size and 0 <= c < size and board[r][c] == side:
                count += 1
                r += dr * step
                c += dc * step
            if 0 <= r < size and 0 <= c < size and board[r][c] is None:
                open_ends += 1
        if count == 1:
            base = 1.0
        elif count == 2:
            base = 18.0
        elif count == 3:
            base = 180.0
        elif count == 4:
            base = 2400.0
        else:
            base = 50_000.0
        if open_ends == 2:
            base *= 2.6
        elif open_ends == 0:
            base *= 0.15
        total += base
    return total


def _choose_gomoku(engine: BaseEngine, legal: list[str]) -> str | None:
    data = engine.to_dict()
    board: list[list[str | None]] = data.get("board") or []
    size = int(engine.board_size)
    ai_side = engine.turn
    human_side = "white" if ai_side == "black" else "black"

    empties: list[tuple[str, int, int]] = []
    for coord in legal:
        r, c = _parse_gomoku_coord(coord)
        if 0 <= r < size and 0 <= c < size and board[r][c] is None:
            empties.append((coord, r, c))
    if not empties:
        return None

    # 空盘：直接下中心
    if all(cell is None for line in board for cell in line):
        center = size // 2
        return f"{chr(ord('A') + center)}{center + 1}"

    # 1) 己方一步必胜
    for coord, r, c in empties:
        board[r][c] = ai_side
        win = _gomoku_would_win(board, r, c, ai_side, size)
        board[r][c] = None
        if win:
            return coord

    # 2) 封堵对方一步必胜
    for coord, r, c in empties:
        board[r][c] = human_side
        win = _gomoku_would_win(board, r, c, human_side, size)
        board[r][c] = None
        if win:
            return coord

    # 3) 评分：进攻加权 + 防守 + 邻域/中心奖励
    best_score = -_INF
    best_coord = empties[0][0]
    center = (size - 1) / 2.0
    for coord, r, c in empties:
        # 只考虑已有棋子附近（2 格内）的点，减少无效落子
        near = False
        for rr in range(max(0, r - 2), min(size, r + 3)):
            for cc in range(max(0, c - 2), min(size, c + 3)):
                if board[rr][cc] is not None:
                    near = True
                    break
            if near:
                break
        if not near:
            continue
        board[r][c] = ai_side
        attack = _gomoku_line_score(board, r, c, ai_side, size)
        board[r][c] = human_side
        defend = _gomoku_line_score(board, r, c, human_side, size)
        board[r][c] = None
        center_bonus = (size - (abs(r - center) + abs(c - center))) * 0.8
        score = attack * 1.12 + defend * 1.0 + center_bonus + random.uniform(0, 0.5)
        if score > best_score:
            best_score = score
            best_coord = coord
    return best_coord


# ---------------------------------------------------------------------- 象棋 / 国际象棋
def _prefix(side: str) -> str:
    return _SIDE_PREFIX.get(side, side[:1])


def _material_score(engine: BaseEngine, ai_side: str) -> float:
    data: dict[str, Any] = engine.to_dict()
    board = data.get("board") or []
    ai_prefix = _prefix(ai_side)
    other_side = engine.sides[1] if engine.sides[0] == ai_side else engine.sides[0]
    enemy_prefix = _prefix(other_side)
    score = 0.0
    for row in board:
        for cell in row:
            if not isinstance(cell, str) or len(cell) < 2:
                continue
            value = _PIECE_VALUES.get(cell[1], 0.0)
            if value == 0.0:
                continue
            if cell[0] == ai_prefix:
                score += value
            elif cell[0] == enemy_prefix:
                score -= value
    return score


def _negamax(
    engine: BaseEngine,
    ai_side: str,
    depth: int,
    alpha: float,
    beta: float,
) -> float:
    if engine.is_over():
        winner = engine.winner
        if winner == ai_side:
            return _WIN_VALUE + depth
        if winner is None:
            return 0.0
        return -_WIN_VALUE - depth
    if depth <= 0:
        return _material_score(engine, ai_side)
    moves = engine.legal_moves()
    if not moves:
        return _material_score(engine, ai_side)
    maximizing = engine.turn == ai_side
    if maximizing:
        value = -_INF
        for move in moves:
            child = _clone(engine)
            result = child.move(move)
            if not result.ok:
                continue
            value = max(value, _negamax(child, ai_side, depth - 1, alpha, beta))
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        return value
    value = _INF
    for move in moves:
        child = _clone(engine)
        result = child.move(move)
        if not result.ok:
            continue
        value = min(value, _negamax(child, ai_side, depth - 1, alpha, beta))
        beta = min(beta, value)
        if alpha >= beta:
            break
    return value


def _target_value(engine: BaseEngine, move: str, board: list[list[Any]]) -> float:
    pattern = _XQ_MOVE_RE if engine.game_id == "xiangqi" else _CHESS_MOVE_RE
    match = pattern.match(move)
    if not match:
        return 0.0
    tf = ord(match.group(3)) - ord("a")
    tr = int(match.group(4)) - 1
    value = 0.0
    if 0 <= tr < len(board) and 0 <= tf < len(board[tr]):
        target = board[tr][tf]
        if isinstance(target, str) and len(target) >= 2:
            value += _PIECE_VALUES.get(target[1], 0.0)
    if engine.game_id == "chess" and match.group(5):
        value += 4.0
    return value


def _choose_material(engine: BaseEngine, legal: list[str]) -> str | None:
    ai_side = engine.turn
    legal_set = set(legal)
    deadline = time.monotonic() + _TIME_BUDGET
    board0 = engine.to_dict().get("board") or []
    # 吃子/升变着法优先评估，避免时限截止时只看了前面的兵步
    ordered = sorted(legal, key=lambda mv: -_target_value(engine, mv, board0))

    # 一步将死优先
    for move in ordered:
        child = _clone(engine)
        result = child.move(move)
        if result.ok and child.is_over() and child.winner == ai_side:
            return move

    best_value = -_INF
    best_moves: list[str] = []
    for index, move in enumerate(ordered):
        child = _clone(engine)
        result = child.move(move)
        if not result.ok:
            continue
        if engine.game_id == "xiangqi":
            value = _material_score(child, ai_side)
        else:
            value = _negamax(child, ai_side, 1, -_INF, _INF)
        # 将军稍微加分，鼓励进攻
        if child.status() == "check":
            value += 0.25
        value += random.uniform(0.0, 0.02)
        if value > best_value + 1e-9:
            best_value = value
            best_moves = [move]
        elif abs(value - best_value) <= 1e-9:
            best_moves.append(move)
        if index >= 3 and time.monotonic() >= deadline:
            break
    if not best_moves:
        return ordered[0] if ordered else None
    pick = random.choice(best_moves)
    return pick if pick in legal_set else best_moves[0]
