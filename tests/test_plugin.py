"""主插件逻辑单元测试（用轻量假 AstrBot 模块注入，无需安装 AstrBot）。"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))


# ---------------------------------------------------------------------- 假 AstrBot
class _FakeLogger:
    def __init__(self):
        self.records: list[tuple[str, str]] = []

    def info(self, msg, *args):
        self.records.append(("info", msg % args if args else str(msg)))

    def warning(self, msg, *args):
        self.records.append(("warning", msg % args if args else str(msg)))

    def error(self, msg, *args):
        self.records.append(("error", msg % args if args else str(msg)))

    def text(self):
        return "\n".join(message for _, message in self.records)


class _FakeFilter:
    class CustomFilter:
        pass

    @staticmethod
    def command(*args, **kwargs):
        def decorator(fn):
            return fn

        return decorator

    @staticmethod
    def regex(*args, **kwargs):
        def decorator(fn):
            return fn

        return decorator

    @staticmethod
    def custom_filter(*args, **kwargs):
        def decorator(fn):
            return fn

        return decorator


class _FakeJSON:
    def __init__(self, data=None, status_code=200):
        self.data = data or {}
        self.status_code = status_code


def _fake_json_response(data=None, status_code=200, **kwargs):
    return _FakeJSON(data if data is not None else {}, status_code)


def _fake_error_response(message, status_code=400, data=None, **kwargs):
    return _FakeJSON({"status": "error", "message": message, "data": data}, status_code)


if "astrbot" not in sys.modules:
    astrbot_mod = types.ModuleType("astrbot")
    api_mod = types.ModuleType("astrbot.api")
    api_mod.logger = _FakeLogger()
    event_mod = types.ModuleType("astrbot.api.event")

    class _AstrMessageEvent:
        pass

    event_mod.AstrMessageEvent = _AstrMessageEvent
    event_mod.filter = _FakeFilter()
    star_mod = types.ModuleType("astrbot.api.star")

    class _Context:
        pass

    class _Star:
        def __init__(self, context):
            self.context = context

    star_mod.Context = _Context
    star_mod.Star = _Star
    web_mod = types.ModuleType("astrbot.api.web")
    web_mod.json_response = _fake_json_response
    web_mod.error_response = _fake_error_response
    web_mod.request = None
    astrbot_mod.api = api_mod
    api_mod.event = event_mod
    api_mod.star = star_mod
    api_mod.web = web_mod
    sys.modules["astrbot"] = astrbot_mod
    sys.modules["astrbot.api"] = api_mod
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.star"] = star_mod
    sys.modules["astrbot.api.web"] = web_mod

import astrbot_plugin_3chess.main as main  # noqa: E402
from astrbot_plugin_3chess.store import MODE_PVP, GameStore  # noqa: E402


# ---------------------------------------------------------------------- 测试替身
class At:
    def __init__(self, qq):
        self.qq = qq


class FakeEvent:
    def __init__(
        self,
        uid="u1",
        text="",
        group_id="88888",
        group_name="测试群",
        platform="aiocqhttp",
        self_id="bot1",
        private=False,
        messages=None,
        is_wake=True,
    ):
        self.uid = uid
        self.text = text
        if private:
            group_id = ""
        self.group_id = group_id
        self.group_name = group_name
        self.platform = platform
        self.self_id = self_id
        self.private = private
        self._messages = list(messages or [])
        self.is_at_or_wake_command = is_wake
        self.message_str = text
        self.tracked_files = []
        group = SimpleNamespace(group_name=group_name) if group_id else None
        self.message_obj = SimpleNamespace(group=group)
        self.unified_msg_origin = f"{platform}:{'Friend' if private else 'Group'}Message:{group_id or uid}"

    def get_sender_id(self):
        return self.uid

    def get_sender_name(self):
        return "测试用户"

    def get_self_id(self):
        return self.self_id

    def get_group_id(self):
        return self.group_id

    def get_platform_name(self):
        return self.platform

    def get_message_str(self):
        return self.text

    def get_messages(self):
        return list(self._messages)

    def is_private_chat(self):
        return self.private

    def plain_result(self, text):
        return ("text", text)

    def image_result(self, path):
        return ("image", path)

    def track_temporary_local_file(self, path):
        self.tracked_files.append(path)


class FakeContext:
    def __init__(self):
        self.web_apis = []

    def register_web_api(self, route, handler, methods, desc):
        self.web_apis.append((route, handler, methods, desc))


class FakeRequest:
    def __init__(self, query=None, payload=None):
        self.query = query or {}
        self._payload = payload or {}

    async def json(self, default=None):
        return self._payload


def collect(async_gen):
    async def _run():
        return [item async for item in async_gen]

    return asyncio.run(_run())


def text_of(replies):
    return "\n".join(item[1] for item in replies if item[0] == "text")


GAME_ID_RE = re.compile(r"#[0-9A-Za-z]{6}")


class PluginTestBase(unittest.TestCase):
    config: dict = {"gomoku_board_size": 15, "default_render": "text"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_root = main._plugin_data_root
        self._orig_request = main.request
        self._orig_logger = main.logger
        main._plugin_data_root = lambda: Path(self.tmp.name)
        main.logger = _FakeLogger()
        self.logger = main.logger
        self.ctx = FakeContext()
        self.plugin = main.ThreeChessPlugin(self.ctx, dict(self.config))
        self.data_dir = Path(self.tmp.name) / main.PLUGIN_NAME

    def tearDown(self):
        main._plugin_data_root = self._orig_root
        main.request = self._orig_request
        main.logger = self._orig_logger
        self.tmp.cleanup()

    def start(
        self,
        params,
        uid="u1",
        private=False,
        group_id="88888",
        group_name="测试群",
        platform="aiocqhttp",
    ):
        ev = FakeEvent(
            uid=uid,
            private=private,
            group_id=group_id,
            group_name=group_name,
            platform=platform,
        )
        replies = self.plugin._handle_command(ev, params)
        return replies, text_of(replies)

    def extract_id(self, text):
        match = GAME_ID_RE.search(text)
        self.assertIsNotNone(match, f"回复中没有对局编号：{text}")
        return match.group(0)

    def log_text(self):
        return self.logger.text()


class HelpAndStartTest(PluginTestBase):
    def test_help_text(self):
        replies, text = self.start("帮助")
        self.assertEqual(len(replies), 1)
        for keyword in ("三棋合一", "双人", "人机", "图片", "/棋 加入", "编号", "WebUI", "后台日志", "UMO"):
            self.assertIn(keyword, text)

    def test_start_pve_xiangqi_text_and_move(self):
        replies, text = self.start("象棋 人机 文字")
        gid = self.extract_id(text)
        self.assertIn("开局成功", text)
        self.assertIn("中国象棋", text)
        self.assertIn("帅", text)
        self.assertIn("轮到红方", text)
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["mode"], "pve")
        self.assertEqual(meta["render"], "text")
        self.assertEqual(meta["players"], {"red": "u1", "black": "ai"})
        self.assertEqual(meta["group_id"], "88888")
        self.assertEqual(meta["group_name"], "测试群")
        self.assertEqual(meta["platform"], "aiocqhttp")
        self.assertEqual(meta["umo"], "aiocqhttp:GroupMessage:88888")
        # 开局日志包含来源群聊与完整 UMO
        self.assertIn("对局" + gid, self.log_text())
        self.assertIn("来源：群聊[aiocqhttp] 88888（测试群）", self.log_text())
        self.assertIn("UMO: 「aiocqhttp:GroupMessage:88888」", self.log_text())

        # @机器人 + 坐标 走棋，电脑自动应手；日志仍带来源群聊
        ev = FakeEvent(uid="u1", text="h3e3", messages=[At("bot1")])
        replies = collect(self.plugin.on_coordinate(ev))
        reply_text = text_of(replies)
        self.assertIn("h3→e3", reply_text)
        self.assertIn("电脑应手", reply_text)
        engine = self.plugin.store.engines[gid]
        self.assertEqual(engine.turn, "red")
        self.assertEqual(meta["status"], "playing")
        move_logs = [
            rec
            for _, rec in self.logger.records
            if "走棋" in rec and "对局" + gid in rec
        ]
        self.assertTrue(move_logs, self.log_text())
        self.assertIn("来源：群聊[aiocqhttp] 88888（测试群）", move_logs[-1])
        self.assertIn("电脑：", move_logs[-1])

    def test_start_variants_and_defaults(self):
        _, text = self.start("五子棋")
        self.assertIn("五子棋", text)
        gid = self.extract_id(text)
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["mode"], "pve")
        self.assertEqual(meta["render"], "text")
        _, text = self.start("国际象棋 图片 双人")
        self.assertIn("国际象棋", text)
        gid = self.extract_id(text)
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["game"], "chess")
        self.assertEqual(meta["mode"], MODE_PVP)
        self.assertEqual(meta["render"], "image")
        self.assertIn("已自动结束", text)
        _, text = self.start("国象 pvp 文字")
        self.assertIn("国际象棋", text)
        gid = self.extract_id(text)
        self.assertEqual(self.plugin.store.games[gid]["mode"], MODE_PVP)

    def test_private_chat_game_logs_private_source(self):
        _, text = self.start("五子棋 人机 文字", uid="u9", private=True)
        gid = self.extract_id(text)
        self.assertIn("来源：私聊[aiocqhttp]", self.log_text())
        self.assertIn("对局" + gid, self.log_text())

    def test_invalid_start(self):
        _, text = self.start("飞行棋")
        self.assertIn("请指定棋种", text)
        _, text = self.start("加入 123")
        self.assertIn("# 开头", text)

    def test_rules_command(self):
        _, text = self.start("规则 象棋")
        for term in ("将军", "将死", "困毙", "h3e3"):
            self.assertIn(term, text)
        _, text = self.start("规则")
        for term in ("中国象棋", "国际象棋", "五子棋"):
            self.assertIn(term, text)

    def test_board_size_config(self):
        for value, expected in ((9, 9), (99, 25), (1, 5), ("abc", 15)):
            with tempfile.TemporaryDirectory() as tmp:
                orig = main._plugin_data_root
                main._plugin_data_root = lambda tmp=tmp: Path(tmp)
                try:
                    plugin = main.ThreeChessPlugin(
                        FakeContext(),
                        {"gomoku_board_size": value, "default_render": "text"},
                    )
                    replies = plugin._handle_command(
                        FakeEvent(uid="u9"), "五子棋 人机 文字"
                    )
                    gid = self.extract_id(text_of(replies))
                    engine = plugin.store.engines[gid]
                    self.assertEqual(engine.board_size, expected)
                    self.assertIn("五子棋", text_of(replies))
                finally:
                    main._plugin_data_root = orig


class ImageRenderTest(PluginTestBase):
    def test_image_mode_sends_png(self):
        replies, text = self.start("五子棋 人机 图片")
        gid = self.extract_id(text)
        self.assertEqual(self.plugin.store.games[gid]["render"], "image")
        self.assertEqual([item[0] for item in replies], ["text", "image"])
        image_path = replies[1][1]
        self.assertTrue(os.path.exists(image_path))
        data = Path(image_path).read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertIn("对局编号", text_of(replies))
        try:
            os.remove(image_path)
        except OSError:
            pass

    def test_image_render_failure_falls_back_to_text(self):
        orig = main.render_png

        def boom(engine):
            raise main.RenderUnavailable("测试：未安装 Pillow")

        main.render_png = boom
        try:
            replies, text = self.start("国际象棋 人机 图片")
        finally:
            main.render_png = orig
        self.assertEqual([item[0] for item in replies], ["text"])
        self.assertIn("已改用文字棋盘", text)
        self.assertIn("♔", text)
        self.assertIn("对局编号", text)


class PvpFlowTest(PluginTestBase):
    def test_pvp_requires_at_and_uid(self):
        _, text = self.start("五子棋 双人 文字", uid="u1")
        gid = self.extract_id(text)
        self.assertIn("双人对局", text)
        self.assertIn("等待", text)
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["players"], {"black": "u1", "white": None})

        ev_no_at = FakeEvent(uid="u1", messages=[])
        replies = self.plugin._cmd_move(ev_no_at, "H8")
        self.assertIn("必须 @机器人", text_of(replies))
        ev_at = FakeEvent(uid="u1", messages=[At("bot1")])
        self.assertIn("等待另一位玩家", text_of(self.plugin._cmd_move(ev_at, "H8")))
        replies = self.plugin._handle_command(
            FakeEvent(uid="u2"), f"加入 {gid}"
        )
        self.assertIn("已加入", text_of(replies))
        self.assertEqual(meta["players"], {"black": "u1", "white": "u2"})
        self.assertIn(
            "必须 @机器人",
            text_of(self.plugin._cmd_move(FakeEvent(uid="u2", messages=[]), "I8")),
        )
        self.assertIn(
            "没有进行中的对局",
            text_of(self.plugin._cmd_move(FakeEvent(uid="u3", messages=[At("bot1")]), "H8")),
        )
        self.assertIn(
            "轮到黑方",
            text_of(self.plugin._cmd_move(FakeEvent(uid="u2", messages=[At("bot1")]), "H9")),
        )
        replies = self.plugin._cmd_move(FakeEvent(uid="u1", messages=[At("bot1")]), "H8")
        self.assertIn("落子 H8", text_of(replies))
        self.assertEqual(self.plugin.store.engines[gid].turn, "white")

        ev_u2 = FakeEvent(uid="u2", text="H9", messages=[At("bot1")])
        reply_text = text_of(collect(self.plugin.on_coordinate(ev_u2)))
        self.assertIn("落子 H9", reply_text)
        self.assertIn("轮到黑方", reply_text)
        ev_u1_no_at = FakeEvent(uid="u1", text="H10", messages=[])
        reply_text = text_of(collect(self.plugin.on_coordinate(ev_u1_no_at)))
        self.assertIn("必须 @机器人", reply_text)
        ev_u1_at = FakeEvent(uid="u1", text="H10", messages=[At("bot1")])
        reply_text = text_of(collect(self.plugin.on_coordinate(ev_u1_at)))
        self.assertIn("落子 H10", reply_text)

        replies = self.plugin._cmd_resign(FakeEvent(uid="u2"))
        self.assertIn("认输", text_of(replies))
        self.assertIn("黑方获胜", text_of(replies))
        self.assertEqual(meta["status"], "resigned")
        self.assertEqual(meta["winner"], "black")
        self.assertIn(
            "没有进行中的对局", text_of(self.plugin._cmd_show(FakeEvent(uid="u1")))
        )
        # 日志包含来源群聊（加入、走棋、认输）
        logs = self.log_text()
        for action in ("加入对局", "走棋", "认输"):
            matching = [
                rec
                for _, rec in self.logger.records
                if action in rec and f"对局{gid}" in rec
            ]
            self.assertTrue(matching, f"缺少{action}日志：{logs}")
            self.assertIn("来源：群聊[aiocqhttp] 88888（测试群）", matching[-1])

    def test_private_chat_counts_as_at(self):
        _, text = self.start("五子棋 双人 文字", uid="u1", private=True)
        gid = self.extract_id(text)
        self.plugin._handle_command(FakeEvent(uid="u2", private=True), f"加入 {gid}")
        replies = self.plugin._cmd_move(FakeEvent(uid="u1", private=True, messages=[]), "H8")
        self.assertIn("落子 H8", text_of(replies))

    def test_resign_owner_only(self):
        _, text = self.start("象棋 双人 文字", uid="u1")
        gid = self.extract_id(text)
        self.plugin._handle_command(FakeEvent(uid="u2"), f"加入 {gid}")
        self.assertIn(
            "没有进行中的对局", text_of(self.plugin._cmd_resign(FakeEvent(uid="u3")))
        )
        replies = self.plugin._cmd_resign(FakeEvent(uid="u2"))
        self.assertIn("认输", text_of(replies))
        self.assertEqual(self.plugin.store.games[gid]["winner"], "red")


class UidWebLogTest(PluginTestBase):
    def test_uid_separation_and_list(self):
        _, text1 = self.start("五子棋 人机 文字", uid="u1")
        gid1 = self.extract_id(text1)
        _, text2 = self.start("国际象棋 人机 文字", uid="u2")
        gid2 = self.extract_id(text2)
        self.assertNotEqual(gid1, gid2)
        self.assertEqual(self.plugin._current_game(FakeEvent(uid="u1"))["id"], gid1)
        self.assertEqual(self.plugin._current_game(FakeEvent(uid="u2"))["id"], gid2)
        l1 = text_of(self.plugin._cmd_list(FakeEvent(uid="u1")))
        self.assertIn(gid1, l1)
        self.assertNotIn(gid2, l1)
        self.assertIsNone(self.plugin._current_game(FakeEvent(uid="u3")))

    def test_web_routes_no_umo(self):
        routes = {item[0]: item for item in self.ctx.web_apis}
        self.assertIn(f"/{main.PLUGIN_NAME}/state", routes)
        self.assertIn(f"/{main.PLUGIN_NAME}/game", routes)
        self.assertNotIn(f"/{main.PLUGIN_NAME}/settings", routes)
        self.assertFalse(hasattr(self.plugin, "web_settings"))

    def test_web_state_and_game(self):
        _, text = self.start("五子棋 人机 文字", uid="u1")
        gid = self.extract_id(text)
        res = asyncio.run(self.plugin.web_state())
        self.assertIsInstance(res, _FakeJSON)
        data = res.data
        self.assertNotIn("umo_enabled", data)
        self.assertEqual(data["board_size"], 15)
        self.assertEqual(data["default_render"], "text")
        self.assertEqual(len(data["games"]), 1)
        game_info = data["games"][0]
        self.assertEqual(game_info["id"], gid)
        self.assertRegex(game_info["id"], r"^#[0-9A-Za-z]{6}$")
        self.assertEqual(
            game_info["source"],
            "群聊[aiocqhttp] 88888（测试群）｜UMO: 「aiocqhttp:GroupMessage:88888」",
        )
        self.assertEqual(game_info["umo"], "aiocqhttp:GroupMessage:88888")
        self.assertNotIn("state", game_info)
        # 查看单个对局棋盘
        main.request = FakeRequest(query={"id": gid})
        res = asyncio.run(self.plugin.web_game())
        self.assertEqual(res.data["id"], gid)
        self.assertIn("A  B", res.data["board_text"])
        self.assertTrue(res.data["legal_moves"])
        # WebUI 对局详情一律以图片形式返回（即使对局显示方式为文字）
        image = res.data["image"]
        self.assertTrue(image.startswith("data:image/png;base64,"))
        import base64 as _b64

        png = _b64.b64decode(image.split(",", 1)[1])
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(res.data["image_error"], "")
        # 图片渲染失败时回退为文字棋盘
        orig = main.render_png

        def boom(engine):
            raise main.RenderUnavailable("测试：未安装 Pillow")

        main.render_png = boom
        try:
            res = asyncio.run(self.plugin.web_game())
        finally:
            main.render_png = orig
        self.assertEqual(res.data["image"], "")
        self.assertIn("未安装 Pillow", res.data["image_error"])
        self.assertIn("A  B", res.data["board_text"])
        # 不存在对局
        main.request = FakeRequest(query={"id": "#zzzzzz"})
        res = asyncio.run(self.plugin.web_game())
        self.assertEqual(res.data["status"], "error")
        self.assertEqual(res.status_code, 404)

    def test_source_includes_full_umo(self):
        _, text = self.start(
            "国际象棋 人机 文字",
            uid="3C3C62D4C184E72C63FB93B6CAF6D598",
            private=True,
            platform="娱乐",
        )
        gid = self.extract_id(text)
        umo = "娱乐:FriendMessage:3C3C62D4C184E72C63FB93B6CAF6D598"
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["umo"], umo)
        expected = f"私聊[娱乐]｜UMO: 「{umo}」"
        self.assertEqual(self.plugin.store.source_label(meta), expected)
        self.assertIn(f"来源：{expected}", self.log_text())
        res = asyncio.run(self.plugin.web_state())
        game_info = res.data["games"][0]
        self.assertEqual(game_info["source"], expected)
        self.assertEqual(game_info["umo"], umo)
        # 群聊 UMO 同样保留
        _, text2 = self.start(
            "五子棋 人机 文字",
            uid="u1",
            private=False,
            group_id="123456",
            group_name="棋友群",
            platform="aiocqhttp",
        )
        gid2 = self.extract_id(text2)
        meta2 = self.plugin.store.games[gid2]
        self.assertEqual(meta2["umo"], "aiocqhttp:GroupMessage:123456")
        self.assertEqual(
            self.plugin.store.source_label(meta2),
            "群聊[aiocqhttp] 123456（棋友群）｜UMO: 「aiocqhttp:GroupMessage:123456」",
        )

    def test_backend_logs_group_source_for_every_action(self):
        _, text = self.start(
            "象棋 双人 文字",
            uid="u1",
            group_id="123456",
            group_name="棋友群",
            platform="aiocqhttp",
        )
        gid = self.extract_id(text)
        expected = "来源：群聊[aiocqhttp] 123456（棋友群）"
        self.assertIn(expected, self.log_text())
        # 走棋日志
        replies = self.plugin._cmd_move(
            FakeEvent(uid="u1", group_id="123456", group_name="棋友群", messages=[At("bot1")]),
            "h3e3",
        )
        self.assertIn("走棋", text_of(replies))
        move_logs = [rec for _, rec in self.logger.records if "走棋" in rec and f"对局{gid}" in rec]
        self.assertTrue(move_logs)
        self.assertIn(expected, move_logs[-1])
        # 加入、结束日志
        self.plugin._handle_command(FakeEvent(uid="u2", group_id="123456", group_name="棋友群"), f"加入 {gid}")
        self.plugin._cmd_abandon(FakeEvent(uid="u1", group_id="123456", group_name="棋友群"))
        join_logs = [rec for _, rec in self.logger.records if "加入对局" in rec and f"对局{gid}" in rec]
        end_logs = [rec for _, rec in self.logger.records if "结束对局" in rec and f"对局{gid}" in rec]
        self.assertTrue(join_logs)
        self.assertIn(expected, join_logs[-1])
        self.assertTrue(end_logs)
        self.assertIn(expected, end_logs[-1])
        # 持久化后来源仍保留
        reloaded = GameStore(self.data_dir)
        self.assertEqual(reloaded.games[gid]["group_id"], "123456")
        self.assertEqual(reloaded.games[gid]["group_name"], "棋友群")

    def test_game_command_and_list(self):
        _, text = self.start("象棋 人机 文字", uid="u1")
        gid = self.extract_id(text)
        replies, reply_text = self.start("查看", uid="u1")
        self.assertIn(gid, reply_text)
        self.assertIn("帅", reply_text)
        replies, reply_text = self.start("走 h3e3", uid="u1")
        self.assertIn("走棋", reply_text)
        self.assertIn("电脑应手", reply_text)
        replies, reply_text = self.start("结束", uid="u1")
        self.assertIn("已结束", reply_text)
        self.assertIsNone(self.plugin._current_game(FakeEvent(uid="u1")))
        replies, reply_text = self.start("列表", uid="u1")
        self.assertIn(gid, reply_text)
        self.assertIn("已放弃", reply_text)

    def test_bare_coordinate_without_game_is_silent(self):
        ev = FakeEvent(uid="u9", text="H8", messages=[At("bot1")])
        replies = collect(self.plugin.on_coordinate(ev))
        self.assertEqual(replies, [])

    def test_command_direct_coordinate(self):
        _, text = self.start("国际象棋 人机 文字", uid="u1")
        gid = self.extract_id(text)
        replies, reply_text = self.start("e2e4", uid="u1")
        self.assertIn("走棋", reply_text)
        self.assertIn("e2→e4", reply_text)
        engine = self.plugin.store.engines[gid]
        self.assertEqual(engine.turn, "white")


if __name__ == "__main__":
    unittest.main()
