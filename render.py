"""三棋棋盘 PNG 渲染（Pillow，v1.0.1 美化版）。

``render_png(engine)`` 返回 PNG 字节；Pillow 不可用时抛出
``RenderUnavailable``，由主插件回退到文字棋盘。

三种棋盘统一采用：圆角卡片 + 柔和阴影 + 渐变底色 + 标题栏（棋种与状态胶囊）
+ 木纹棋盘（象棋/五子棋）+ 精致棋子（投影、内圈、高光、浮雕字）
+ 上一步高亮 + 坐标标注。
"""

from __future__ import annotations

import io
import math
import os
import random
import re
from functools import lru_cache
from typing import Any

from .engines import BaseEngine

try:  # Pillow 为可选依赖，主插件 requirements.txt 中声明
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
except Exception:  # pragma: no cover - 取决于运行环境
    Image = None
    ImageChops = None
    ImageDraw = None
    ImageFilter = None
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
_XQ_FILES = "abcdefghi"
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

PAD = 14
HEADER = 54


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


def _mix(color_a: tuple[int, ...], color_b: tuple[int, ...], t: float) -> tuple[int, ...]:
    return tuple(round(color_a[i] + (color_b[i] - color_a[i]) * t) for i in range(3))


def _gradient(
    width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int]
) -> Any:
    image = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height - 1)
        draw.line((0, y, width, y), fill=_mix(top, bottom, t))
    return image


def _rounded_mask(size: tuple[int, int], box: tuple[float, ...], radius: int) -> Any:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


def _composite_rounded(
    canvas: Any,
    box: tuple[float, ...],
    radius: int,
    top: tuple[int, int, int],
    bottom: tuple[int, int, int],
    *,
    outline: tuple[int, ...] | None = None,
    outline_width: int = 2,
    textured: bool = False,
    seed: int = 1,
    grain: tuple[int, int, int] = (90, 55, 25),
) -> None:
    """把渐变圆角面板（可选木纹）合成到 RGBA 画布上。"""
    size = canvas.size
    gradient = _gradient(size[0], size[1], top, bottom).convert("RGBA")
    mask = _rounded_mask(size, box, radius)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    layer.paste(gradient, (0, 0), mask)
    if textured:
        grain_layer = Image.new("RGBA", size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(grain_layer)
        rnd = random.Random(seed)
        x0, y0, x1, y1 = (int(v) for v in box)
        lines = max(10, (y1 - y0) // 12)
        for _ in range(lines):
            gy = rnd.randint(y0, y1)
            start_x = rnd.randint(x0 - 80, x1)
            length = rnd.randint(90, 300)
            amp = rnd.uniform(1.0, 5.0)
            phase = rnd.uniform(0.0, math.tau)
            points = [
                (start_x + offset, gy + math.sin(offset / 46.0 + phase) * amp)
                for offset in range(0, length, 14)
            ]
            gd.line(points, fill=grain + (18,), width=rnd.choice((1, 1, 2)))
        for _ in range(6):
            kx = rnd.randint(x0 + 30, max(x0 + 31, x1 - 30))
            ky = rnd.randint(y0 + 20, max(y0 + 21, y1 - 20))
            rx = rnd.randint(10, 26)
            gd.ellipse(
                (kx - rx, ky - rx // 2, kx + rx, ky + rx // 2),
                outline=grain + (14,),
                width=2,
            )
        alpha = ImageChops.multiply(grain_layer.getchannel("A"), mask)
        grain_layer.putalpha(alpha)
        layer = Image.alpha_composite(layer, grain_layer)
    canvas.alpha_composite(layer)
    if outline:
        ImageDraw.Draw(canvas).rounded_rectangle(
            box, radius=radius, outline=outline, width=outline_width
        )


def _shadow(
    canvas: Any,
    box: tuple[float, ...],
    radius: int,
    *,
    offset: tuple[int, int] = (2, 7),
    blur: int = 12,
    alpha: int = 125,
) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(
        (box[0] + offset[0], box[1] + offset[1], box[2] + offset[0], box[3] + offset[1]),
        radius=radius,
        fill=(0, 0, 0, alpha),
    )
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    canvas.alpha_composite(layer)


def _draw_text(
    draw: Any,
    xy: tuple[float, float],
    text: str,
    font: Any,
    fill: Any,
    anchor: str = "mm",
    **kwargs: Any,
) -> None:
    if font is None or not text:
        return
    try:
        draw.text(xy, text, font=font, fill=fill, anchor=anchor, **kwargs)
    except Exception:
        try:
            draw.text(xy, text, font=font, fill=fill, **kwargs)
        except Exception:
            pass


def _png_bytes(image: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _status_caption(engine: BaseEngine) -> tuple[str, tuple[int, int, int]]:
    """标题栏状态胶囊：文字与配色。"""
    status = engine.status()
    turn = engine.side_label(engine.turn)
    if status == "playing":
        return f"轮到{turn}", (56, 126, 96)
    if status == "check":
        return f"将军！{turn}应将", (197, 60, 48)
    if status in ("checkmate", "won"):
        winner = engine.side_label(engine.winner) if engine.winner else ""
        return f"{winner}胜", (182, 130, 44)
    if status == "stalemate":
        if engine.winner:
            return f"困毙 · {engine.side_label(engine.winner)}胜", (182, 130, 44)
        return "逼和", (128, 108, 82)
    if status == "draw":
        return "和棋", (128, 108, 82)
    return status, (110, 100, 88)


def _draw_header(canvas: Any, engine: BaseEngine, title_color: tuple[int, int, int]) -> None:
    width = canvas.size[0]
    draw = ImageDraw.Draw(canvas)
    title_font = _font("cjk", 22)
    pill_font = _font("cjk", 14)
    cy = PAD + HEADER / 2
    _draw_text(draw, (PAD + 24, cy), engine.display_name, title_font, title_color, anchor="lm")
    caption, color = _status_caption(engine)
    try:
        bbox = draw.textbbox((0, 0), caption, font=pill_font)
        text_width = bbox[2] - bbox[0]
    except Exception:
        text_width = len(caption) * 14
    pill_width = max(64, text_width + 28)
    pill_height = 28
    x1 = width - PAD - 24
    x0 = x1 - pill_width
    y0 = cy - pill_height / 2
    y1 = cy + pill_height / 2
    draw.rounded_rectangle((x0, y0, x1, y1), radius=pill_height / 2, fill=color + (255,))
    _draw_text(draw, ((x0 + x1) / 2, cy), caption, pill_font, (255, 255, 255))


# ---------------------------------------------------------------------- 中国象棋
_XQ_SQUARE_RE = re.compile(r"([a-i])(10|[1-9])")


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
    board_w = 8 * cell
    board_h = 9 * cell
    wood_pad = 30
    label_offset = wood_pad + 11
    frame = wood_pad + 21
    width = PAD * 2 + frame * 2 + board_w
    height = PAD + HEADER + frame + board_h + frame + PAD
    xb = PAD + frame
    yb = PAD + HEADER + frame

    canvas = _gradient(width, height, (76, 48, 24), (36, 21, 10)).convert("RGBA")
    card_box = (PAD, PAD, width - PAD, height - PAD)
    _shadow(canvas, card_box, 24)
    _composite_rounded(
        canvas,
        card_box,
        24,
        (90, 57, 28),
        (48, 29, 14),
        outline=(255, 236, 200, 36),
        textured=True,
        seed=11,
        grain=(58, 34, 14),
    )

    wood_box = (
        xb - wood_pad,
        yb - wood_pad,
        xb + board_w + wood_pad,
        yb + board_h + wood_pad,
    )
    _shadow(canvas, wood_box, 14, offset=(1, 4), blur=7, alpha=105)
    _composite_rounded(
        canvas,
        wood_box,
        14,
        (246, 224, 178),
        (220, 183, 124),
        outline=(108, 68, 32, 255),
        outline_width=2,
        textured=True,
        seed=23,
        grain=(150, 104, 54),
    )
    draw = ImageDraw.Draw(canvas)
    line_color = (96, 60, 28)
    marker_color = (132, 92, 50)

    def sx(col: int) -> int:
        return xb + col * cell

    def sy(row: int) -> int:
        return yb + (9 - row) * cell

    # 横线（十线）
    for row in range(10):
        y = sy(row)
        draw.line((sx(0), y, sx(8), y), fill=line_color, width=2)
    # 竖线（九路，中间留出楚河汉界）
    for col in range(9):
        x = sx(col)
        if col in (0, 8):
            draw.line((x, sy(0), x, sy(9)), fill=line_color, width=2)
        else:
            draw.line((x, sy(0), x, sy(4)), fill=line_color, width=2)
            draw.line((x, sy(5), x, sy(9)), fill=line_color, width=2)
    # 外框双线
    draw.rectangle(
        (sx(0) - 4, sy(9) - 4, sx(8) + 4, sy(0) + 4), outline=line_color, width=2
    )
    # 九宫斜线（黑方 8–10 线、红方 1–3 线）
    for top_row, bottom_row in ((7, 9), (0, 2)):
        draw.line((sx(3), sy(top_row), sx(5), sy(bottom_row)), fill=line_color, width=2)
        draw.line((sx(5), sy(top_row), sx(3), sy(bottom_row)), fill=line_color, width=2)
    # 炮位与兵卒位的 L 形标记
    def ticks(col: int, rank: int) -> None:
        cx, cy = sx(col), sy(rank - 1)
        for dx in (-1, 1):
            for dy in (-1, 1):
                px = cx + dx * 9
                py = cy + dy * 9
                if not (
                    wood_box[0] + 5 <= px <= wood_box[2] - 5
                    and wood_box[1] + 5 <= py <= wood_box[3] - 5
                ):
                    continue
                draw.line((px, py, px - dx * 6, py), fill=marker_color, width=1)
                draw.line((px, py, px, py - dy * 6), fill=marker_color, width=1)

    for col in (1, 7):
        for rank in (3, 8):
            ticks(col, rank)
    for col in (0, 2, 4, 6, 8):
        for rank in (4, 7):
            ticks(col, rank)

    # 楚河汉界
    river_y = (sy(5) + sy(4)) / 2
    river_font = _font("cjk", int(cell * 0.56))
    _draw_text(draw, (sx(1.7), river_y), "楚 河", river_font, (122, 80, 42))
    _draw_text(draw, (sx(6.3), river_y), "汉 界", river_font, (122, 80, 42))

    # 坐标：上下字母、左右数字
    label_font = _font("symbol", 15)
    label_color = (244, 224, 190)
    for col, letter in enumerate(_XQ_FILES):
        _draw_text(draw, (sx(col), yb - label_offset), letter, label_font, label_color)
        _draw_text(
            draw,
            (sx(col), yb + board_h + label_offset),
            letter,
            label_font,
            label_color,
        )
    for rank in range(1, 11):
        y = sy(rank - 1)
        _draw_text(draw, (xb - label_offset, y), str(rank), label_font, label_color)
        _draw_text(
            draw,
            (xb + board_w + label_offset, y),
            str(rank),
            label_font,
            label_color,
        )

    # 上一步坐标（落子光晕）
    highlights: list[tuple[int, int]] = []
    for mark in (last_from, last_to):
        if mark:
            col = _XQ_FILES.index(mark[0])
            rank = int(mark[1])
            highlights.append((sx(col), sy(rank - 1)))
    radius = cell * 0.44
    for cx, cy in highlights:
        glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        r = cell * 0.50
        ImageDraw.Draw(glow).ellipse(
            (cx - r, cy - r, cx + r, cy + r), fill=(255, 196, 66, 95)
        )
        canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(5)))

    # 棋子列表与统一投影
    pieces: list[tuple[str, int, int]] = []
    for row in range(10):
        for col in range(9):
            piece = board[row][col]
            if piece:
                pieces.append((piece, sx(col), sy(row)))
    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    for _piece, cx, cy in pieces:
        sd.ellipse(
            (cx - radius + 2, cy - radius + 5, cx + radius + 2, cy + radius + 5),
            fill=(20, 10, 4, 130),
        )
    canvas.alpha_composite(shadow_layer.filter(ImageFilter.GaussianBlur(3)))

    draw = ImageDraw.Draw(canvas)
    sheen = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    hd = ImageDraw.Draw(sheen)
    glyph_font = _font("cjk", int(cell * 0.60))
    for piece, cx, cy in pieces:
        glyph_map = _XQ_RED if piece[0] == "r" else _XQ_BLACK
        glyph = glyph_map.get(piece[1], piece[1])
        rim = (150, 38, 34) if piece[0] == "r" else (42, 36, 32)
        ink = (166, 36, 30) if piece[0] == "r" else (34, 28, 24)
        body = (250, 236, 208) if piece[0] == "r" else (248, 236, 212)
        # 棋子底碟：外圈、内圈、细饰线
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            fill=body,
            outline=rim,
            width=3,
        )
        draw.ellipse(
            (cx - radius * 0.80, cy - radius * 0.80, cx + radius * 0.80, cy + radius * 0.80),
            outline=_mix(rim, body, 0.55),
            width=1,
        )
        draw.ellipse(
            (cx - radius * 0.62, cy - radius * 0.62, cx + radius * 0.62, cy + radius * 0.62),
            outline=_mix(rim, body, 0.80),
            width=1,
        )
        # 左上高光
        hd.ellipse(
            (
                cx - radius * 0.62,
                cy - radius * 0.70,
                cx - radius * 0.08,
                cy - radius * 0.25,
            ),
            fill=(255, 255, 255, 85),
        )
        # 浮雕字：先阴影后正文
        _draw_text(draw, (cx + 1, cy + 1.5), glyph, glyph_font, _mix(body, rim, 0.55))
        _draw_text(draw, (cx, cy), glyph, glyph_font, ink)
    canvas.alpha_composite(sheen)

    # 上一步金环（终点更亮）
    if highlights:
        ring_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring_layer)
        for index, (cx, cy) in enumerate(highlights):
            strong = index == len(highlights) - 1
            color = (255, 205, 85, 235) if strong else (255, 220, 130, 160)
            ring_r = radius + 5
            rd.ellipse(
                (cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r),
                outline=color,
                width=3 if strong else 2,
            )
        canvas.alpha_composite(ring_layer)

    _draw_header(canvas, engine, (246, 228, 198))
    return _png_bytes(canvas.convert("RGB"))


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
            last_squares.add((ord(match.group(1)) - 97, int(match.group(2)) - 1))
            last_squares.add((ord(match.group(3)) - 97, int(match.group(4)) - 1))

    cell = 68
    board_px = 8 * cell
    frame = 32
    width = PAD * 2 + frame * 2 + board_px
    height = PAD + HEADER + frame + board_px + frame + PAD
    xb = PAD + frame
    yb = PAD + HEADER + frame

    canvas = _gradient(width, height, (40, 52, 74), (15, 21, 33)).convert("RGBA")
    card_box = (PAD, PAD, width - PAD, height - PAD)
    _shadow(canvas, card_box, 24)
    _composite_rounded(
        canvas,
        card_box,
        24,
        (40, 52, 74),
        (18, 24, 38),
        outline=(220, 196, 146, 46),
    )
    draw = ImageDraw.Draw(canvas)
    board_frame = (xb - 7, yb - 7, xb + board_px + 7, yb + board_px + 7)
    draw.rounded_rectangle(
        board_frame, radius=10, fill=(58, 40, 24, 255), outline=(190, 150, 88, 255), width=2
    )
    draw.rounded_rectangle(
        (board_frame[0] + 3, board_frame[1] + 3, board_frame[2] - 3, board_frame[3] - 3),
        radius=8,
        fill=(34, 24, 15, 255),
    )

    light = (242, 222, 184)
    dark = (178, 132, 94)
    highlight = (248, 208, 82)
    label_font = _font("symbol", 13)
    label_color = (208, 198, 178)
    files = "abcdefgh"

    for screen_row in range(8):
        rank = 7 - screen_row
        for file in range(8):
            x0 = xb + file * cell
            y0 = yb + screen_row * cell
            is_light = (file + rank) % 2 == 1
            color = light if is_light else dark
            if (file, rank) in last_squares:
                color = _mix(color, highlight, 0.55)
            draw.rectangle((x0, y0, x0 + cell, y0 + cell), fill=color)
            if (file, rank) in last_squares:
                draw.rectangle(
                    (x0, y0, x0 + cell, y0 + cell), outline=(205, 150, 40), width=2
                )
    draw.rectangle(
        (xb, yb, xb + board_px, yb + board_px), outline=(18, 14, 10, 255), width=1
    )
    # 坐标标注在棋盘外框上，避免被底线棋子遮挡
    for file, letter in enumerate(files):
        x = xb + file * cell + cell / 2
        _draw_text(draw, (x, yb - 16), letter, label_font, label_color)
        _draw_text(draw, (x, yb + board_px + 16), letter, label_font, label_color)
    for rank in range(1, 9):
        y = yb + (8 - rank) * cell + cell / 2
        _draw_text(draw, (xb - 16, y), str(rank), label_font, label_color)
        _draw_text(draw, (xb + board_px + 16, y), str(rank), label_font, label_color)

    pieces: list[tuple[str, float, float]] = []
    for rank in range(8):
        for file in range(8):
            piece = board[rank][file]
            if not piece:
                continue
            screen_row = 7 - rank
            cx = xb + file * cell + cell / 2
            cy = yb + screen_row * cell + cell / 2
            pieces.append((piece, cx, cy))

    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    for _piece, cx, cy in pieces:
        sd.ellipse((cx - 20, cy + 10, cx + 20, cy + 21), fill=(0, 0, 0, 90))
    canvas.alpha_composite(shadow_layer.filter(ImageFilter.GaussianBlur(4)))

    draw = ImageDraw.Draw(canvas)
    piece_font = _font("symbol", int(cell * 0.80))
    for piece, cx, cy in pieces:
        glyph = _CHESS_GLYPHS.get(piece, "?")
        if piece[0] == "w":
            _draw_text(
                draw,
                (cx, cy + 1),
                glyph,
                piece_font,
                (253, 250, 242),
                stroke_width=2,
                stroke_fill=(38, 34, 30),
            )
        else:
            _draw_text(
                draw,
                (cx, cy + 1),
                glyph,
                piece_font,
                (26, 26, 30),
                stroke_width=1,
                stroke_fill=(242, 232, 212),
            )
    _draw_header(canvas, engine, (240, 228, 204))
    return _png_bytes(canvas.convert("RGB"))


# ---------------------------------------------------------------------- 五子棋
def render_gomoku(engine: BaseEngine) -> bytes:
    data = engine.to_dict()
    board: list[list[str | None]] = data["board"]
    size = int(engine.board_size)
    last_move = data.get("last_move")
    last_point: tuple[int, int] | None = None
    if isinstance(last_move, (list, tuple)) and len(last_move) == 2:
        last_point = (int(last_move[0]), int(last_move[1]))

    cell = max(22, min(44, 600 // max(size - 1, 1)))
    grid = (size - 1) * cell
    wood_pad = 26
    label_offset = wood_pad + 11
    frame = wood_pad + 21
    width = PAD * 2 + frame * 2 + grid
    height = PAD + HEADER + frame + grid + frame + PAD
    xb = PAD + frame
    yb = PAD + HEADER + frame

    canvas = _gradient(width, height, (68, 46, 25), (29, 18, 9)).convert("RGBA")
    card_box = (PAD, PAD, width - PAD, height - PAD)
    _shadow(canvas, card_box, 24)
    _composite_rounded(
        canvas,
        card_box,
        24,
        (80, 53, 29),
        (41, 26, 13),
        outline=(255, 236, 200, 36),
        textured=True,
        seed=31,
        grain=(54, 34, 17),
    )

    wood_box = (
        xb - wood_pad,
        yb - wood_pad,
        xb + grid + wood_pad,
        yb + grid + wood_pad,
    )
    _shadow(canvas, wood_box, 14, offset=(1, 4), blur=7, alpha=105)
    _composite_rounded(
        canvas,
        wood_box,
        14,
        (240, 205, 142),
        (208, 160, 94),
        outline=(108, 70, 34, 255),
        outline_width=2,
        textured=True,
        seed=47,
        grain=(150, 100, 50),
    )
    draw = ImageDraw.Draw(canvas)
    line_color = (96, 66, 34)
    line_width = 1 if size >= 12 else 2

    for i in range(size):
        pos = xb + i * cell
        draw.line((xb, pos, xb + grid, pos), fill=line_color, width=line_width)
        draw.line((pos, yb, pos, yb + grid), fill=line_color, width=line_width)

    # 星位：15 路 5 点，17 路以上 9 点
    if size >= 9:
        if size >= 17:
            values = [3, size // 2, size - 4]
            star_points = [(r, c) for r in values for c in values]
        else:
            mid = size // 2
            star_points = [
                (3, 3),
                (3, size - 4),
                (mid, mid),
                (size - 4, 3),
                (size - 4, size - 4),
            ]
        for r, c in star_points:
            if 0 <= r < size and 0 <= c < size:
                cx = xb + c * cell
                cy = yb + (size - 1 - r) * cell
                draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=line_color)

    draw.rectangle(
        (xb, yb, xb + grid, yb + grid), outline=(80, 54, 28, 255), width=2
    )

    # 坐标：上下字母、左右数字
    label_font = _font("symbol", 14)
    label_color = (244, 226, 194)
    for col in range(size):
        letter = chr(ord("A") + col)
        x = xb + col * cell
        _draw_text(draw, (x, yb - label_offset), letter, label_font, label_color)
        _draw_text(
            draw, (x, yb + grid + label_offset), letter, label_font, label_color
        )
    for rank in range(1, size + 1):
        y = yb + (size - rank) * cell
        _draw_text(draw, (xb - label_offset, y), str(rank), label_font, label_color)
        _draw_text(
            draw, (xb + grid + label_offset, y), str(rank), label_font, label_color
        )

    radius = cell * 0.44
    stones: list[tuple[str, int, int]] = []
    for row in range(size):
        for col in range(size):
            stone = board[row][col]
            if stone:
                stones.append(
                    (stone, xb + col * cell, yb + (size - 1 - row) * cell)
                )

    # 棋子投影
    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    for _stone, cx, cy in stones:
        sd.ellipse(
            (cx - radius + 2, cy - radius + 4, cx + radius + 2, cy + radius + 4),
            fill=(20, 10, 4, 120),
        )
    canvas.alpha_composite(shadow_layer.filter(ImageFilter.GaussianBlur(3)))

    draw = ImageDraw.Draw(canvas)
    sheen = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    hd = ImageDraw.Draw(sheen)
    for stone, cx, cy in stones:
        inner = radius * 0.82
        if stone == "black":
            draw.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                fill=(28, 28, 34, 255),
                outline=(8, 8, 12, 255),
                width=1,
            )
            draw.ellipse(
                (cx - inner, cy - inner, cx + inner, cy + inner),
                outline=(64, 64, 74, 255),
                width=1,
            )
            hd.ellipse(
                (
                    cx - radius * 0.62,
                    cy - radius * 0.66,
                    cx + radius * 0.05,
                    cy - radius * 0.02,
                ),
                fill=(190, 196, 210, 70),
            )
            hd.ellipse(
                (
                    cx - radius * 0.44,
                    cy - radius * 0.50,
                    cx - radius * 0.10,
                    cy - radius * 0.18,
                ),
                fill=(225, 228, 236, 95),
            )
        else:
            draw.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                fill=(240, 238, 230, 255),
                outline=(128, 122, 110, 255),
                width=1,
            )
            draw.ellipse(
                (cx - inner, cy - inner, cx + inner, cy + inner),
                outline=(214, 209, 198, 255),
                width=1,
            )
            hd.ellipse(
                (
                    cx - radius * 0.55,
                    cy + radius * 0.10,
                    cx + radius * 0.45,
                    cy + radius * 0.78,
                ),
                fill=(120, 112, 96, 46),
            )
            hd.ellipse(
                (
                    cx - radius * 0.58,
                    cy - radius * 0.62,
                    cx - radius * 0.06,
                    cy - radius * 0.18,
                ),
                fill=(255, 255, 255, 210),
            )
    canvas.alpha_composite(sheen)

    # 最后一手红点标记
    if last_point and 0 <= last_point[0] < size and 0 <= last_point[1] < size:
        row, col = last_point
        cx = xb + col * cell
        cy = yb + (size - 1 - row) * cell
        dot = max(3, int(radius * 0.30))
        draw = ImageDraw.Draw(canvas)
        draw.ellipse(
            (cx - dot - 1, cy - dot - 1, cx + dot + 1, cy + dot + 1),
            fill=(255, 255, 255, 255),
        )
        draw.ellipse((cx - dot, cy - dot, cx + dot, cy + dot), fill=(214, 54, 46, 255))

    _draw_header(canvas, engine, (244, 226, 194))
    return _png_bytes(canvas.convert("RGB"))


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
