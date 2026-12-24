"""棋盘图片渲染测试（Pillow 可用时运行，否则跳过）。"""

from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))

from astrbot_plugin_3chess import render  # noqa: E402
from astrbot_plugin_3chess.engines import create_engine  # noqa: E402

_HAS_PIL = render.Image is not None


@unittest.skipUnless(_HAS_PIL, "未安装 Pillow，跳过图片渲染测试")
class RenderTest(unittest.TestCase):
    def _check_png(self, engine, expected_moves=None):
        if expected_moves:
            for move in expected_moves:
                result = engine.move(move)
                self.assertTrue(result.ok, result.message)
        data = render.render_png(engine)
        self.assertIsInstance(data, bytes)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(data), 2000)
        from PIL import Image

        image = Image.open(io.BytesIO(data))
        self.assertEqual(image.format, "PNG")
        self.assertGreater(image.width, 200)
        self.assertGreater(image.height, 200)
        return image.size

    def test_xiangqi_png_with_last_move_highlight(self):
        engine = create_engine("xiangqi")
        size = self._check_png(engine, ["h3e3", "b8e8", "b1c3"])
        self.assertGreater(size[1], size[0])
        # v1.0.2 放大画布
        self.assertGreaterEqual(size[0], 720)
        self.assertGreaterEqual(size[1], 850)

    def test_chess_png(self):
        engine = create_engine("chess")
        size = self._check_png(engine, ["e2e4", "e7e5", "g1f3"])
        self.assertGreaterEqual(size[0], 800)
        self.assertGreaterEqual(size[1], 860)

    def test_gomoku_png_and_sizes(self):
        engine = create_engine("gomoku")
        size_default = self._check_png(engine, ["H8", "H9", "I9"])
        self.assertGreaterEqual(size_default[0], 900)
        small = create_engine("gomoku", board_size=9)
        small_size = self._check_png(small, ["E5"])
        self.assertLess(small_size[0], size_default[0])
        large = create_engine("gomoku", board_size=25)
        large_size = self._check_png(large, ["M13", "A1"])
        self.assertGreater(large_size[0], 500)

    def test_unknown_game_raises(self):
        engine = create_engine("gomoku")

        class FakeEngine:
            game_id = "unknown"

        with self.assertRaises(render.RenderUnavailable):
            render.render_png(FakeEngine())  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
