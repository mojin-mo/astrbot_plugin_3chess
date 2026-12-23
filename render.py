"""三棋棋盘 PNG 渲染（Pillow）。

``render_png(engine)`` 返回 PNG 字节；Pillow 不可用时抛出
``RenderUnavailable``，由主插件回退到文字棋盘。
"""

from __future__ import annotations

import io
import os
import re
from functools import lru_cache
from typing import Any

from .engines import BaseEngine

try:  # Pillow 为可选依赖，主插件 requirements.txt 中声明
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover - 取决于运行环境
    Image = None
    ImageDraw = None
    ImageFont = None


class RenderUnavailable(RuntimeError):
    """Pillow 或字体不可用，无法生成图片。"""


_CJK_FONTS = (
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/system/fonts/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
)
_SYMBOL_FONTS = (
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/system/fonts/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/seguisym.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Apple Symbols.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)

_XQ_RED = {"K": "帅", "A": "仕", "B": "相", "N": "马", "R": "车", "C": "炮", "P": "兵"}
_XQ_BLACK = {"K": "将", "A": "士", "B": "象", "N": "馬", "R": "車", "C": "砲", "P": "卒"}
_CHESS_GLYPHS = {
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
_XQ_SQUARE_RE = re.compile(r"([a-i])(10|[1-9])")
_XQ_FILES = "abcdefghi"


@lru_cache(maxsize=64)
def _font(kind: str, size: int):
    if ImageFont is None:
        raise RenderUnavailable("未安装 Pillow，无法生成棋盘图片。")
    candidates = _CJK_FONTS if kind == "cjk" else _SYMBOL_FONTS
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return None


def _draw_center(
    draw: Any,
    xy: tuple[float, float],
    text: str,
    font: Any,
    fill: Any,
    **kwargs: Any,
) -> None:
    if font is None or not text:
        return
    try:
        draw.text(xy, text, font=font, fill=fill, anchor="mm", **kwargs)
    except Exception:
        try:
            draw.text(xy, text, font=font, fill=fill, **kwargs)
        except Exception:
            pass


def _png_bytes(image: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _draw_check_badge(draw: Any, cx: float, cy: float, radius: float = 15) -> None:
    """在被将军一方的侧角绘制“将”提示徽标。"""
    draw.ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        fill=(200, 40, 40),
        outline=(255, 235, 235),
        width=2,
    )
    _draw_center(draw, (cx, cy), "将", _font("cjk", 16), (255, 255, 255))


# ---------------------------------------------------------------------- 中国象棋
def render_xiangqi(engine: BaseEngine) -> bytes:
    data = engine.to_dict()
    board: list[list[str | None]] = data["board"]
    history = data.get("history") or []
    last_from = last_to = None
    if history:
        coords = _XQ_SQUARE_RE.findall(str(history[-1].get("move", "")))
        if len(coords) == 2:
            last_from, last_to = coords[0], coords[1]

    cell = 58
    margin = 44
    width = margin * 2 + 8 * cell
    height = margin * 2 + 9 * cell
    image = Image.new("RGB", (width, height), (232, 200, 140))
    draw = ImageDraw.Draw(image)
    line_color = (96, 66, 36)
    label_font = _font("symbol", 14)
    river_font = _font("cjk", int(cell * 0.5))
    piece_font = _font("cjk", int(cell * 0.56))

    def sx(col: int) -> int:
        return margin + col * cell

    def sy(row: int) -> int:
        return margin + (9 - row) * cell

    # 棋盘横线
    for k in range(10):
        y = margin + k * cell
        draw.line((margin, y, margin + 8 * cell, y), fill=line_color, width=2)
    # 竖线：中间留出楚河汉界
    for col in range(9):
        x = sx(col)
        if col in (0, 8):
            draw.line((x, margin, x, margin + 9 * cell), fill=line_color, width=2)
        else:
            draw.line((x, margin, x, margin + 4 * cell), fill=line_color, width=2)
            draw.line(
                (x, margin + 5 * cell, x, margin + 9 * cell),
                fill=line_color,
                width=2,
            )
    # 九宫斜线
    for k0 in (0, 7):
        draw.line(
            (sx(3), margin + k0 * cell, sx(5), margin + (k0 + 2) * cell),
            fill=line_color,
            width=2,
        )
        draw.line(
            (sx(5), margin + k0 * cell, sx(3), margin + (k0 + 2) * cell),
            fill=line_color,
            width=2,
        )
    # 楚河汉界
    river_y = margin + 4.5 * cell
    _draw_center(draw, (sx(1.6), river_y), "楚 河", river_font, line_color)
    _draw_center(draw, (sx(6.4), river_y), "汉 界", river_font, line_color)

    # 坐标标注：顶部/底部字母，左右数字
    for col, letter in enumerate(_XQ_FILES):
        _draw_center(draw, (sx(col), margin - 22), letter, label_font, line_color)
        _draw_center(
            draw, (sx(col), height - margin + 22), letter, label_font, line_color
        )
    for rank in range(1, 11):
        y = margin + (10 - rank) * cell
        _draw_center(draw, (margin - 24, y), str(rank), label_font, line_color)
        _draw_center(
            draw, (width - margin + 24, y), str(rank), label_font, line_color
        )

    # 上一步高亮
    for mark in (last_from, last_to):
        if not mark:
            continue
        col = _XQ_FILES.index(mark[0])
        rank = int(mark[1])
        cx, cy = sx(col), margin + (10 - rank) * cell
        draw.ellipse(
            (cx - cell * 0.46, cy - cell * 0.46, cx + cell * 0.46, cy + cell * 0.46),
            outline=(218, 165, 32),
            width=4,
        )

    # 棋子
    for row in range(10):
        for col in range(9):
            piece = board[row][col]
            if not piece:
                continue
            glyph_map = _XQ_RED if piece[0] == "r" else _XQ_BLACK
            glyph = glyph_map.get(piece[1], piece[1])
            fill = (178, 34, 34) if piece[0] == "r" else (30, 30, 30)
            cx, cy = sx(col), sy(row)
            radius = cell * 0.42
            draw.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                fill=(248, 235, 208),
                outline=fill,
                width=3,
            )
            draw.ellipse(
                (cx - radius * 0.78, cy - radius * 0.78, cx + radius * 0.78, cy + radius * 0.78),
                outline=fill,
                width=1,
            )
            _draw_center(draw, (cx, cy), glyph, piece_font, fill)
    if engine.status() == "check":
        _draw_check_badge(draw, margin * 0.5, margin * 0.5)
    return _png_bytes(image)


# ---------------------------------------------------------------------- 国际象棋
def render_chess(engine: BaseEngine) -> bytes:
    data = engine.to_dict()
    board: list[list[str | None]] = data["board"]
    history = data.get("history") or []
    last_squares: set[tuple[int, int]] = set()
    if history:
        uci = str(history[-1].get("uci", ""))
        match = re.match(r"^([a-h])([1-8])([a-h])([1-8])", uci)
        if match:
            for file_ch, rank_ch in ((match.group(1), match.group(2)), (match.group(3), match.group(4))):
                last_squares.add((ord(file_ch) - 97, int(rank_ch) - 1))

    cell = 64
    margin = 38
    width = margin * 2 + 8 * cell
    height = margin * 2 + 8 * cell
    image = Image.new("RGB", (width, height), (238, 238, 230))
    draw = ImageDraw.Draw(image)
    light = (240, 217, 181)
    dark = (181, 136, 99)
    highlight = (205, 185, 90)
    label_font = _font("symbol", 15)
    piece_font = _font("symbol", int(cell * 0.72))

    for screen_row in range(8):
        rank = 7 - screen_row
        for file in range(8):
            x0 = margin + file * cell
            y0 = margin + screen_row * cell
            if (file, rank) in last_squares:
                color = highlight
            else:
                color = light if (file + rank) % 2 == 0 else dark
            draw.rectangle((x0, y0, x0 + cell, y0 + cell), fill=color)
            piece = board[rank][file]
            if piece:
                glyph = _CHESS_GLYPHS.get(piece, "?")
                cx, cy = x0 + cell / 2, y0 + cell / 2
                if piece[0] == "w":
                    _draw_center(
                        draw,
                        (cx, cy + 2),
                        glyph,
                        piece_font,
                        (250, 250, 250),
                        stroke_width=2,
                        stroke_fill=(30, 30, 30),
                    )
                else:
                    _draw_center(
                        draw,
                        (cx, cy + 2),
                        glyph,
                        piece_font,
                        (24, 24, 24),
                        stroke_width=1,
                        stroke_fill=(230, 230, 230),
                    )
    # 坐标
    for file, letter in enumerate("abcdefgh"):
        x = margin + file * cell + cell / 2
        _draw_center(draw, (x, margin - 18), letter, label_font, (60, 50, 40))
        _draw_center(draw, (x, height - margin + 18), letter, label_font, (60, 50, 40))
    for rank in range(1, 9):
        y = margin + (8 - rank) * cell + cell / 2
        _draw_center(draw, (margin - 18, y), str(rank), label_font, (60, 50, 40))
        _draw_center(draw, (width - margin + 18, y), str(rank), label_font, (60, 50, 40))
    draw.rectangle((margin, margin, margin + 8 * cell, margin + 8 * cell), outline=(60, 45, 30), width=2)
    if engine.status() == "check":
        _draw_check_badge(draw, margin * 0.5, margin * 0.5, 14)
    return _png_bytes(image)


# ---------------------------------------------------------------------- 五子棋
def render_gomoku(engine: BaseEngine) -> bytes:
    data = engine.to_dict()
    board: list[list[str | None]] = data["board"]
    size = int(engine.board_size)
    last_move = data.get("last_move")
    cell = max(24, min(42, 640 // max(size, 1)))
    margin = 40
    grid = (size - 1) * cell
    width = margin * 2 + grid
    height = margin * 2 + grid
    image = Image.new("RGB", (width, height), (222, 178, 110))
    draw = ImageDraw.Draw(image)
    line_color = (100, 72, 40)
    label_font = _font("symbol", 13)
    last_point: tuple[int, int] | None = None
    if isinstance(last_move, (list, tuple)) and len(last_move) == 2:
        last_point = (int(last_move[0]), int(last_move[1]))

    # 网格与星位
    for i in range(size):
        pos = margin + i * cell
        draw.line((margin, pos, margin + grid, pos), fill=line_color, width=1)
        draw.line((pos, margin, pos, margin + grid), fill=line_color, width=1)
    star_values = [3, size // 2, size - 4] if size >= 9 else []
    for r in dict.fromkeys(star_values):
        for c in dict.fromkeys(star_values):
            if 0 <= r < size and 0 <= c < size:
                cx = margin + c * cell
                cy = margin + (size - 1 - r) * cell
                draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=line_color)

    # 坐标
    for col in range(size):
        letter = chr(ord("A") + col)
        x = margin + col * cell
        _draw_center(draw, (x, margin - 18), letter, label_font, (70, 50, 30))
        _draw_center(draw, (x, height - margin + 18), letter, label_font, (70, 50, 30))
    for rank in range(1, size + 1):
        y = margin + (size - rank) * cell
        _draw_center(draw, (margin - 18, y), str(rank), label_font, (70, 50, 30))
        _draw_center(draw, (width - margin + 18, y), str(rank), label_font, (70, 50, 30))

    # 棋子
    radius = cell * 0.44
    for row in range(size):
        for col in range(size):
            stone = board[row][col]
            if not stone:
                continue
            cx = margin + col * cell
            cy = margin + (size - 1 - row) * cell
            if stone == "black":
                draw.ellipse(
                    (cx - radius, cy - radius, cx + radius, cy + radius),
                    fill=(28, 28, 28),
                    outline=(10, 10, 10),
                )
                draw.ellipse(
                    (cx - radius * 0.5, cy - radius * 0.55, cx - radius * 0.1, cy - radius * 0.15),
                    fill=(90, 90, 90),
                )
            else:
                draw.ellipse(
                    (cx - radius, cy - radius, cx + radius, cy + radius),
                    fill=(248, 248, 244),
                    outline=(80, 80, 80),
                )
                draw.ellipse(
                    (cx - radius * 0.6, cy - radius * 0.6, cx + radius * 0.6, cy + radius * 0.6),
                    outline=(205, 205, 200),
                )
            if last_point and (row, col) == last_point:
                dot = max(3, int(radius * 0.28))
                draw.ellipse(
                    (cx - dot, cy - dot, cx + dot, cy + dot),
                    fill=(220, 50, 50) if stone == "black" else (200, 40, 40),
                )
    draw.rectangle(
        (margin, margin, margin + grid, margin + grid),
        outline=line_color,
        width=2,
    )
    return _png_bytes(image)


def render_png(engine: BaseEngine) -> bytes:
    """按棋种渲染棋盘 PNG，返回字节。"""
    if Image is None:
        raise RenderUnavailable("未安装 Pillow，无法生成棋盘图片。")
    game = engine.game_id
    if game == "xiangqi":
        return render_xiangqi(engine)
    if game == "chess":
        return render_chess(engine)
    if game == "gomoku":
        return render_gomoku(engine)
    raise RenderUnavailable(f"未知棋种：{game}")
