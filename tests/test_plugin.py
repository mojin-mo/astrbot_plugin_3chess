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

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))


# ---------------------------------------------------------------------- 假 AstrBot
class _FakeLogger:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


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
        umo="aiocqhttp:GroupMessage:100",
        self_id="bot1",
        private=False,
        messages=None,
        is_wake=True,
    ):
        self.uid = uid
        self.text = text
        self.umo = umo
        self.self_id = self_id
        self.private = private
        self._messages = list(messages or [])
        self.is_at_or_wake_command = is_wake
        self.unified_msg_origin = umo
        self.message_str = text
        self.tracked_files = []

    def get_sender_id(self):
        return self.uid

    def get_sender_name(self):
        return "测试用户"

    def get_self_id(self):
        return self.self_id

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
    return "\n".join(
        item[1] for item in replies if item[0] == "text"
    )


GAME_ID_RE = re.compile(r"#[0-9A-Za-z]{6}")


class PluginTestBase(unittest.TestCase):
    config: dict = {"gomoku_board_size": 15, "default_render": "text"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_root = main._plugin_data_root
        self._orig_request = main.request
        main._plugin_data_root = lambda: Path(self.tmp.name)
        self.ctx = FakeContext()
        self.plugin = main.ThreeChessPlugin(self.ctx, dict(self.config))
        self.data_dir = Path(self.tmp.name) / main.PLUGIN_NAME

    def tearDown(self):
        main._plugin_data_root = self._orig_root
        main.request = self._orig_request
        self.tmp.cleanup()

    def start(self, params, uid="u1", umo="aiocqhttp:GroupMessage:100", private=False):
        ev = FakeEvent(uid=uid, umo=umo, private=private)
        replies = self.plugin._handle_command(ev, params)
        return replies, text_of(replies)

    def extract_id(self, text):
        match = GAME_ID_RE.search(text)
        self.assertIsNotNone(match, f"回复中没有对局编号：{text}")
        return match.group(0)


class HelpAndStartTest(PluginTestBase):
    def test_help(self):
        replies, text = self.start("帮助")
        self.assertEqual(len(replies), 1)
        for keyword in ("三棋合一", "双人", "人机", "图片", "/棋 加入", "UMO", "编号"):
            self.assertIn(keyword, text)
        # 空参数也返回帮助
        self.assertIn("三棋合一", text_of(self.plugin._handle_command(FakeEvent(), "")))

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
        self.assertEqual(meta["umo"], "aiocqhttp:GroupMessage:100")

        # @机器人 + 坐标 走棋，电脑自动应手
        ev = FakeEvent(uid="u1", text="h3e3", messages=[At("bot1")])
        replies = collect(self.plugin.on_coordinate(ev))
        reply_text = text_of(replies)
        self.assertIn("h3→e3", reply_text)
        self.assertIn("电脑应手", reply_text)
        engine = self.plugin.store.engines[gid]
        self.assertEqual(engine.turn, "red")
        self.assertEqual(meta["status"], "playing")

    def test_start_variants_and_defaults(self):
        # 未写模式/显示 → 默认人机 + 配置默认文字
        _, text = self.start("五子棋")
        self.assertIn("五子棋", text)
        gid = self.extract_id(text)
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["mode"], "pve")
        self.assertEqual(meta["render"], "text")
        # 顺序可乱、别名可用
        _, text = self.start("国际象棋 图片 双人")
        self.assertIn("国际象棋", text)
        gid = self.extract_id(text)
        meta = self.plugin.store.games[gid]
        self.assertEqual(meta["game"], "chess")
        self.assertEqual(meta["mode"], MODE_PVP)
        self.assertEqual(meta["render"], "image")
        # 开局自动结束此前进行中的对局
        self.assertIn("已自动结束", text)
        # 中文别名 /pvp 等
        _, text = self.start("国象 pvp 文字")
        self.assertIn("国际象棋", text)
        gid = self.extract_id(text)
        self.assertEqual(self.plugin.store.games[gid]["mode"], MODE_PVP)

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
        # 清理临时文件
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

        # u1 未 @机器人：拒绝
        ev_no_at = FakeEvent(uid="u1", messages=[])
        replies = self.plugin._cmd_move(ev_no_at, "H8")
        self.assertIn("必须 @机器人", text_of(replies))
        # u1 已 @机器人：还在等待另一位玩家
        ev_at = FakeEvent(uid="u1", messages=[At("bot1")])
        self.assertIn("等待另一位玩家", text_of(self.plugin._cmd_move(ev_at, "H8")))
        # 其他玩家加入
        replies = self.plugin._handle_command(
            FakeEvent(uid="u2"), f"加入 {gid}"
        )
        self.assertIn("已加入", text_of(replies))
        self.assertEqual(meta["players"], {"black": "u1", "white": "u2"})
        # u2 未 @ 不能走
        self.assertIn(
            "必须 @机器人",
            text_of(self.plugin._cmd_move(FakeEvent(uid="u2", messages=[]), "I8")),
        )
        # 非玩家不能走
        self.assertIn(
            "没有进行中的对局",
            text_of(self.plugin._cmd_move(FakeEvent(uid="u3", messages=[At("bot1")]), "H8")),
        )
        # u1 回合，u2 抢走被拒（即使 @ 了）
        self.assertIn(
            "轮到黑方",
            text_of(self.plugin._cmd_move(FakeEvent(uid="u2", messages=[At("bot1")]), "H9")),
        )
        # u1 成功落子
        replies = self.plugin._cmd_move(FakeEvent(uid="u1", messages=[At("bot1")]), "H8")
        self.assertIn("落子 H8", text_of(replies))
        self.assertEqual(self.plugin.store.engines[gid].turn, "white")

        # 裸坐标 @ 机器人：u2 成功走棋
        ev_u2 = FakeEvent(uid="u2", text="H9", messages=[At("bot1")])
        reply_text = text_of(collect(self.plugin.on_coordinate(ev_u2)))
        self.assertIn("落子 H9", reply_text)
        self.assertIn("轮到黑方", reply_text)
        # u1 裸坐标但没 @ 机器人 → 拒绝
        ev_u1_no_at = FakeEvent(uid="u1", text="H10", messages=[])
        reply_text = text_of(collect(self.plugin.on_coordinate(ev_u1_no_at)))
        self.assertIn("必须 @机器人", reply_text)
        # u1 @ 机器人坐标走棋成功
        ev_u1_at = FakeEvent(uid="u1", text="H10", messages=[At("bot1")])
        reply_text = text_of(collect(self.plugin.on_coordinate(ev_u1_at)))
        self.assertIn("落子 H10", reply_text)

        # u2 认输，u1 胜
        replies = self.plugin._cmd_resign(FakeEvent(uid="u2"))
        self.assertIn("认输", text_of(replies))
        self.assertIn("黑方获胜", text_of(replies))
        self.assertEqual(meta["status"], "resigned")
        self.assertEqual(meta["winner"], "black")
        # 结束后查看无进行中对局
        self.assertIn(
            "没有进行中的对局", text_of(self.plugin._cmd_show(FakeEvent(uid="u1")))
        )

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
        # u2 还没有走棋，但可以认输吗？当前没有进行中以外的限制 → 可以
        # 先验证非玩家 u3 没有对局
        self.assertIn(
            "没有进行中的对局", text_of(self.plugin._cmd_resign(FakeEvent(uid="u3")))
        )
        replies = self.plugin._cmd_resign(FakeEvent(uid="u2"))
        self.assertIn("认输", text_of(replies))
        self.assertEqual(self.plugin.store.games[gid]["winner"], "red")


class UidUmoWebTest(PluginTestBase):
    def test_uid_separation_and_list(self):
        _, text1 = self.start("五子棋 人机 文字", uid="u1")
        gid1 = self.extract_id(text1)
        _, text2 = self.start("国际象棋 人机 文字", uid="u2")
        gid2 = self.extract_id(text2)
        self.assertNotEqual(gid1, gid2)
        self.assertEqual(self.plugin._current_game(FakeEvent(uid="u1"))["id"], gid1)
        self.assertEqual(self.plugin._current_game(FakeEvent(uid="u2"))["id"], gid2)
        # 列表只列出自己的对局
        l1 = text_of(self.plugin._cmd_list(FakeEvent(uid="u1")))
        self.assertIn(gid1, l1)
        self.assertNotIn(gid2, l1)
        # u2 不能操作 u1 的对局
        self.assertEqual(
            self.plugin._current_game(FakeEvent(uid="u3")), None
        )

    def test_umo_switch_and_isolation(self):
        ev_a = FakeEvent(uid="u1", umo="aiocqhttp:GroupMessage:A")
        _, text_a = self.start("五子棋 人机 文字", uid="u1", umo="aiocqhttp:GroupMessage:A")
        gid_a = self.extract_id(text_a)
        # Web API 已注册
        routes = [item[0] for item in self.ctx.web_apis]
        self.assertIn(f"/{main.PLUGIN_NAME}/state", routes)
        self.assertIn(f"/{main.PLUGIN_NAME}/settings", routes)
        self.assertIn(f"/{main.PLUGIN_NAME}/game", routes)
        # 默认关闭
        res = asyncio.run(self.plugin.web_state())
        self.assertIsInstance(res, _FakeJSON)
        data = res.data
        self.assertFalse(data["umo_enabled"])
        self.assertEqual(data["board_size"], 15)
        self.assertEqual(data["default_render"], "text")
        self.assertEqual(len(data["games"]), 1)
        game_info = data["games"][0]
        self.assertEqual(game_info["id"], gid_a)
        self.assertRegex(game_info["id"], r"^#[0-9A-Za-z]{6}$")
        self.assertNotIn("state", game_info)
        # 查看单个对局棋盘
        main.request = FakeRequest(query={"id": gid_a})
        res = asyncio.run(self.plugin.web_game())
        self.assertEqual(res.data["id"], gid_a)
        self.assertIn("A  B", res.data["board_text"])
        self.assertTrue(res.data["legal_moves"])
        # 不存在对局
        main.request = FakeRequest(query={"id": "#zzzzzz"})
        res = asyncio.run(self.plugin.web_game())
        self.assertEqual(res.data["status"], "error")
        self.assertEqual(res.status_code, 404)
        # 缺少参数
        main.request = FakeRequest(payload={})
        res = asyncio.run(self.plugin.web_settings())
        self.assertEqual(res.data["status"], "error")
        self.assertEqual(res.status_code, 400)
        # 开启 UMO
        main.request = FakeRequest(payload={"umo_enabled": True})
        res = asyncio.run(self.plugin.web_settings())
        self.assertTrue(res.data["umo_enabled"])
        self.assertTrue(self.plugin.store.umo_enabled)
        self.assertTrue(GameStore(self.data_dir).umo_enabled)
        # 开启 UMO 后：不同 UMO 查不到对局
        self.assertIsNone(
            self.plugin._current_game(
                FakeEvent(uid="u1", umo="aiocqhttp:GroupMessage:OTHER")
            )
        )
        self.assertEqual(
            self.plugin._current_game(
                FakeEvent(uid="u1", umo="aiocqhttp:GroupMessage:A")
            )["id"],
            gid_a,
        )
        # 关闭 UMO（字符串形式）
        main.request = FakeRequest(payload={"umo_enabled": "false"})
        res = asyncio.run(self.plugin.web_settings())
        self.assertFalse(res.data["umo_enabled"])
        self.assertFalse(self.plugin.store.umo_enabled)
        self.assertEqual(
            self.plugin._current_game(
                FakeEvent(uid="u1", umo="aiocqhttp:GroupMessage:OTHER")
            )["id"],
            gid_a,
        )

    def test_game_command_and_list(self):
        _, text = self.start("象棋 人机 文字", uid="u1")
        gid = self.extract_id(text)
        replies, reply_text = self.start("查看", uid="u1")
        self.assertIn(gid, reply_text)
        self.assertIn("帅", reply_text)
        replies, reply_text = self.start(f"走 h3e3", uid="u1")
        self.assertIn("走棋", reply_text)
        self.assertIn("电脑应手", reply_text)
        # “结束”放弃对局
        replies, reply_text = self.start("结束", uid="u1")
        self.assertIn("已结束", reply_text)
        self.assertIsNone(self.plugin._current_game(FakeEvent(uid="u1")))
        # 列表仍可看到历史对局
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
