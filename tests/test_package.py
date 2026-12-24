"""插件包元数据、配置 schema 与 Web 页面资源校验。"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))

from astrbot_plugin_3chess import render  # noqa: E402
from astrbot_plugin_3chess.engines import create_engine  # noqa: E402

KNOWN_PLATFORMS = {
    "aiocqhttp",
    "qq_official",
    "qq_official_webhook",
    "telegram",
    "wecom",
    "wecom_ai_bot",
    "lark",
    "dingtalk",
    "discord",
    "slack",
    "kook",
    "vocechat",
    "weixin_official_account",
    "satori",
    "misskey",
    "line",
    "matrix",
    "weixin_oc",
    "mattermost",
    "webchat",
}


class MetadataTest(unittest.TestCase):
    def setUp(self):
        self.meta = yaml.safe_load((ROOT / "metadata.yaml").read_text(encoding="utf-8"))

    def test_required_fields(self):
        for field in ("name", "display_name", "desc", "version", "author"):
            self.assertTrue(str(self.meta.get(field, "")).strip(), field)
        self.assertEqual(self.meta["name"], ROOT.name)
        self.assertRegex(self.meta["version"], r"^v?\d+\.\d+\.\d+")

    def test_platforms(self):
        platforms = self.meta.get("support_platforms") or []
        self.assertIn("aiocqhttp", platforms)
        self.assertIn("qq_official", platforms)
        self.assertIn("qq_official_webhook", platforms)
        self.assertIn("weixin_oc", platforms)
        for platform in platforms:
            self.assertIn(platform, KNOWN_PLATFORMS)

    def test_astrbot_version(self):
        specifier = str(self.meta.get("astrbot_version", ""))
        self.assertRegex(specifier, r"^>=\d+\.\d+\.\d+(,<\d+)?$")
        # 插件页面 / register_web_api 需要 4.30+
        match = re.search(r">=(\d+)\.(\d+)\.(\d+)", specifier)
        self.assertIsNotNone(match)
        version = tuple(int(part) for part in match.groups())
        self.assertGreaterEqual(version, (4, 30, 0))

    def test_views_declaration(self):
        views = self.meta.get("views") or []
        self.assertIsInstance(views, list)
        self.assertTrue(views)
        names = [view["name"] for view in views]
        self.assertEqual(len(names), len(set(names)))
        view = views[0]
        self.assertEqual(view["name"], "games")
        self.assertEqual(view["target"], "plugin_page")
        self.assertRegex(view["name"], r"^[a-zA-Z0-9_-]+$")
        self.assertTrue(view.get("title"))
        self.assertNotIn("umo_enabled", str(self.meta).lower())
        entry = ROOT / "views" / view["name"] / "index.html"
        self.assertTrue(entry.is_file())
        icon = ROOT / view["icon"]
        self.assertTrue(icon.is_file())
        self.assertIn("<svg", icon.read_text(encoding="utf-8"))


class ConfigSchemaTest(unittest.TestCase):
    def test_schema_json_and_fields(self):
        schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        self.assertIsInstance(schema, dict)
        board = schema["gomoku_board_size"]
        self.assertEqual(board["type"], "int")
        self.assertEqual(board["default"], 15)
        self.assertIn("5", board.get("hint", ""))
        self.assertIn("25", board.get("hint", ""))
        render_cfg = schema["default_render"]
        self.assertEqual(render_cfg["type"], "string")
        self.assertEqual(render_cfg["default"], "text")
        self.assertEqual(render_cfg["options"], ["text", "image"])
        self.assertNotIn("umo_enabled", schema)
        self.assertEqual(set(schema.keys()), {"gomoku_board_size", "default_render"})
        self.assertNotIn("UMO", json.dumps(schema, ensure_ascii=False))
        for key, item in schema.items():
            self.assertTrue(str(item.get("description", "")).strip(), key)


class WebViewTest(unittest.TestCase):
    def setUp(self):
        self.view_dir = ROOT / "views" / "games"
        self.html = (self.view_dir / "index.html").read_text(encoding="utf-8")
        self.js = (self.view_dir / "app.js").read_text(encoding="utf-8")
        self.css = (self.view_dir / "style.css").read_text(encoding="utf-8")

    def test_html_assets_and_controls(self):
        self.assertIn('src="./app.js"', self.html)
        self.assertIn('href="./style.css"', self.html)
        self.assertNotIn("umo_enabled", self.html.lower())
        self.assertNotIn("umo-toggle", self.html.lower())
        self.assertIn("UMO", self.html)
        self.assertIn('id="games-table"', self.html)
        self.assertIn('id="detail-board"', self.html)
        self.assertIn('id="detail-image"', self.html)
        self.assertIn("detail-board-wrap", self.html)
        self.assertIn('id="board-size"', self.html)
        self.assertIn("来源", self.html)
        self.assertIn("module", self.html)

    def test_js_uses_astrbot_bridge(self):
        self.assertIn("AstrBotPluginView", self.js)
        self.assertIn('apiGet("state")', self.js)
        self.assertIn('apiGet("game"', self.js)
        self.assertNotIn("apiPost", self.js)
        self.assertNotIn("umo_enabled", self.js.lower())
        self.assertIn("board_text", self.js)
        self.assertIn("payload.image", self.js)
        self.assertIn("detail-image", self.js)
        self.assertIn("source", self.js)
        # 页面不引用外部 CDN/脚本
        for text in (self.html, self.css, self.js):
            self.assertNotRegex(text, r"https?://")

    def test_css_has_theme_support(self):
        self.assertIn('html[data-theme="dark"]', self.css)
        self.assertIn("prefers-color-scheme", self.css)
        self.assertIn(".board-image", self.css)


class PackagingTest(unittest.TestCase):
    def test_requirements_pillow(self):
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertIn("pillow", req)

    def test_readme_license_changelog(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for keyword in ("中国象棋", "国际象棋", "五子棋", "双人", "人机", "图片", "文字", "MIT", "来源", "群聊"):
            self.assertIn(keyword, readme)
        self.assertIn("UMO", readme)
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("1.0.0", changelog)
        self.assertIn("1.0.2", changelog)


@unittest.skipUnless(render.Image is not None, "未安装 Pillow")
class CheckBadgeRenderTest(unittest.TestCase):
    def test_render_check_position(self):
        engine = create_engine("chess")
        for move in ("e2e4", "e7e5", "d1h5", "b8c6", "h5e5"):
            self.assertTrue(engine.move(move).ok)
        self.assertEqual(engine.status(), "check")
        data = render.render_png(engine)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
