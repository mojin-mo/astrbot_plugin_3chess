"""GameStore / 编号 / UID / 来源群聊 / PVE / PVP 单元测试。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))

from astrbot_plugin_3chess.ai import choose_ai_move  # noqa: E402
from astrbot_plugin_3chess.store import (  # noqa: E402
    AI_UID,
    MODE_PVE,
    MODE_PVP,
    GameStore,
    clamp_board_size,
    make_game_id,
    normalize_game_id,
    normalize_render,
)


class GameIdTest(unittest.TestCase):
    def test_make_game_id_format_and_mix(self):
        seen = set()
        for _ in range(300):
            gid = make_game_id()
            self.assertRegex(gid, r"^#[0-9A-Za-z]{6}$")
            body = gid[1:]
            self.assertTrue(any(ch.isdigit() for ch in body))
            self.assertTrue(any(ch.islower() for ch in body))
            self.assertTrue(any(ch.isupper() for ch in body))
            seen.add(gid)
        self.assertGreater(len(seen), 250)

    def test_normalize_game_id(self):
        self.assertEqual(normalize_game_id("#Ab3xK9"), "#Ab3xK9")
        self.assertEqual(normalize_game_id("Ab3xK9"), "#Ab3xK9")
        self.assertIsNone(normalize_game_id("#abc"))
        self.assertIsNone(normalize_game_id("#Ab3xK9!"))
        self.assertIsNone(normalize_game_id(""))
        self.assertIsNone(normalize_game_id("#中文编号"))

    def test_clamp_board_and_render(self):
        self.assertEqual(clamp_board_size(15), 15)
        self.assertEqual(clamp_board_size(1), 5)
        self.assertEqual(clamp_board_size(99), 25)
        self.assertEqual(clamp_board_size("abc"), 15)
        self.assertEqual(normalize_render("图片"), "image")
        self.assertEqual(normalize_render("image"), "image")
        self.assertEqual(normalize_render("文字"), "text")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = GameStore(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_pve_game_and_persist(self):
        meta = self.store.create_game(
            "chess", MODE_PVE, "text", "u1",
            group_id="100", group_name="棋友群", platform="aiocqhttp",
            umo="aiocqhttp:GroupMessage:100",
        )
        self.assertRegex(meta["id"], r"^#[0-9A-Za-z]{6}$")
        self.assertEqual(meta["players"], {"white": "u1", "black": AI_UID})
        self.assertEqual(meta["status"], "playing")
        self.assertEqual(meta["group_id"], "100")
        self.assertEqual(meta["group_name"], "棋友群")
        self.assertEqual(meta["platform"], "aiocqhttp")
        self.assertEqual(meta["umo"], "aiocqhttp:GroupMessage:100")
        outcome = self.store.apply_move(meta["id"], "u1", "e2e4")
        self.assertTrue(outcome.ok, outcome.message)
        self.assertTrue(outcome.ai_message)
        self.assertEqual(self.store.engines[meta["id"]].turn, "white")
        # 重新加载后状态、编号、来源保留
        reloaded = GameStore(self.tmp.name)
        self.assertIn(meta["id"], reloaded.games)
        self.assertEqual(
            reloaded.engines[meta["id"]].board_text(),
            self.store.engines[meta["id"]].board_text(),
        )
        self.assertEqual(reloaded.games[meta["id"]]["players"], meta["players"])
        self.assertEqual(reloaded.games[meta["id"]]["group_id"], "100")
        self.assertEqual(reloaded.games[meta["id"]]["group_name"], "棋友群")
        self.assertEqual(reloaded.games[meta["id"]]["umo"], "aiocqhttp:GroupMessage:100")

    def test_source_label_and_public_game(self):
        group_game = self.store.create_game(
            "gomoku", MODE_PVE, "text", "u1",
            group_id="987654", group_name="三棋同好群", platform="aiocqhttp",
            umo="aiocqhttp:GroupMessage:987654",
        )
        private_game = self.store.create_game(
            "chess", MODE_PVE, "text", "u2", platform="weixin_oc",
            umo="weixin_oc:FriendMessage:u2",
        )
        self.assertEqual(
            self.store.source_label(group_game),
            "群聊[aiocqhttp] 987654（三棋同好群）｜UMO: 「aiocqhttp:GroupMessage:987654」",
        )
        self.assertEqual(
            self.store.source_label(private_game),
            "私聊[weixin_oc]｜UMO: 「weixin_oc:FriendMessage:u2」",
        )
        public = self.store.public_game(group_game)
        self.assertEqual(
            public["source"],
            "群聊[aiocqhttp] 987654（三棋同好群）｜UMO: 「aiocqhttp:GroupMessage:987654」",
        )
        self.assertEqual(public["group_id"], "987654")
        self.assertEqual(public["umo"], "aiocqhttp:GroupMessage:987654")
        self.assertNotIn("state", public)

    def test_pvp_wait_join_turn_and_uid(self):
        meta = self.store.create_game("gomoku", MODE_PVP, "text", "u1", group_id="100", platform="aiocqhttp")
        gid = meta["id"]
        # 缺第二位玩家时不能走棋
        outcome = self.store.apply_move(gid, "u1", "H8")
        self.assertFalse(outcome.ok)
        self.assertIn("等待另一位玩家", outcome.message)
        ok, _payload = self.store.join_game(gid, "u1")
        self.assertFalse(ok)
        ok, payload = self.store.join_game(gid, "u2")
        self.assertTrue(ok, payload)
        self.assertEqual(payload, "white")
        self.assertEqual(self.store.games[gid]["players"], {"black": "u1", "white": "u2"})
        ok, payload = self.store.join_game(gid, "u3")
        self.assertFalse(ok)
        self.assertIn("满员", payload)
        outcome = self.store.apply_move(gid, "u2", "H8")
        self.assertFalse(outcome.ok)
        self.assertIn("轮到黑方", outcome.message)
        outcome = self.store.apply_move(gid, "u3", "H8")
        self.assertFalse(outcome.ok)
        outcome = self.store.apply_move(gid, "u1", "H8")
        self.assertTrue(outcome.ok, outcome.message)
        self.assertEqual(self.store.engines[gid].turn, "white")
        self.assertEqual(outcome.ai_message, "")
        ok, _msg = self.store.resign(gid, "u3")
        self.assertFalse(ok)
        ok, msg = self.store.resign(gid, "u2")
        self.assertTrue(ok, msg)
        self.assertIn("黑方获胜", msg)
        self.assertEqual(self.store.games[gid]["status"], "resigned")
        self.assertEqual(self.store.games[gid]["winner"], "black")
        outcome = self.store.apply_move(gid, "u1", "H9")
        self.assertFalse(outcome.ok)
        self.assertTrue(outcome.finished)

    def test_pvp_cannot_join_pve(self):
        meta = self.store.create_game("xiangqi", MODE_PVE, "text", "u1")
        ok, msg = self.store.join_game(meta["id"], "u2")
        self.assertFalse(ok)
        self.assertIn("人机", msg)

    def test_abandon_and_replace(self):
        meta = self.store.create_game("xiangqi", MODE_PVE, "text", "u1")
        abandoned = self.store.abandon_active_for_uid("u1")
        self.assertEqual(abandoned, [meta["id"]])
        self.assertEqual(self.store.games[meta["id"]]["status"], "abandoned")
        meta2 = self.store.create_game("xiangqi", MODE_PVE, "text", "u1")
        ok, _msg = self.store.abandon_game(meta2["id"], "u2")
        self.assertFalse(ok)

    def test_uid_scoping(self):
        m1 = self.store.create_game("gomoku", MODE_PVE, "text", "u1")
        m2 = self.store.create_game("gomoku", MODE_PVE, "text", "u2")
        self.assertEqual(self.store.find_active_for_uid("u1")["id"], m1["id"])
        self.assertEqual(self.store.find_active_for_uid("u2")["id"], m2["id"])
        self.assertIsNone(self.store.find_active_for_uid("u3"))
        self.assertEqual(
            [g["id"] for g in self.store.find_games_for_uid("u1")], [m1["id"]]
        )

    def test_gomoku_board_size(self):
        meta = self.store.create_game(
            "gomoku", MODE_PVE, "text", "u1", board_size=9
        )
        engine = self.store.engines[meta["id"]]
        self.assertEqual(engine.board_size, 9)
        self.assertEqual(len(engine.legal_moves()), 81)
        meta2 = self.store.create_game(
            "xiangqi", MODE_PVE, "text", "u1", board_size=13
        )
        self.assertEqual(self.store.engines[meta2["id"]].board_size, 9)

    def test_pve_ai_end_to_end_gomoku(self):
        meta = self.store.create_game("gomoku", MODE_PVE, "text", "u1")
        gid = meta["id"]
        for coord in ("H8", "A1"):
            outcome = self.store.apply_move(gid, "u1", coord)
            self.assertTrue(outcome.ok, outcome.message)
        engine = self.store.engines[gid]
        self.assertEqual(engine.turn, "black")
        last = self.store.games[gid]["last_move"]
        self.assertRegex(last, r"^[A-O][0-9]{1,2}$")
        self.assertEqual(self.move_count(gid), 4)

    def move_count(self, gid):
        return len(self.store.engines[gid].to_dict()["history"])

    def test_public_game_and_list(self):
        m1 = self.store.create_game("gomoku", MODE_PVP, "image", "u1")
        self.store.join_game(m1["id"], "u2")
        m2 = self.store.create_game("chess", MODE_PVE, "text", "u3")
        games = self.store.list_public_games()
        self.assertEqual(len(games), 2)
        by_id = {item["id"]: item for item in games}
        self.assertEqual(by_id[m1["id"]]["mode_name"], "双人")
        self.assertEqual(by_id[m1["id"]]["render_name"], "图片")
        self.assertTrue(by_id[m1["id"]]["active"])
        self.assertEqual(by_id[m2["id"]]["players"], {"white": "u3", "black": "ai"})
        self.assertEqual(by_id[m2["id"]]["source"], "私聊")

    def test_invalid_move_does_not_change_state(self):
        meta = self.store.create_game("xiangqi", MODE_PVE, "text", "u1")
        gid = meta["id"]
        before = self.store.engines[gid].board_text()
        outcome = self.store.apply_move(gid, "u1", "a1a10")
        self.assertFalse(outcome.ok)
        self.assertEqual(self.store.engines[gid].board_text(), before)
        self.assertEqual(self.store.games[gid]["status"], "playing")

    def test_legacy_umo_field_kept_as_source(self):
        # 旧存档中 settings 丢弃；umo 字段保留并作为来源标识
        import json

        meta = self.store.create_game(
            "gomoku", MODE_PVE, "text", "u1",
            umo="aiocqhttp:GroupMessage:100",
        )
        raw = json.loads(self.store.path.read_text(encoding="utf-8"))
        self.assertNotIn("settings", raw)
        self.assertEqual(raw["games"][meta["id"]]["umo"], "aiocqhttp:GroupMessage:100")
        # 模拟旧版档案（带 version/settings/UMO）
        raw["version"] = 2
        raw["settings"] = {"umo_enabled": True}
        raw["games"][meta["id"]]["umo"] = "娱乐:FriendMessage:3C3C62D4C184E72C63FB93B6CAF6D598"
        self.store.path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        reloaded = GameStore(self.tmp.name)
        self.assertEqual(
            reloaded.games[meta["id"]]["umo"],
            "娱乐:FriendMessage:3C3C62D4C184E72C63FB93B6CAF6D598",
        )
        self.assertIn(
            "UMO: 「娱乐:FriendMessage:3C3C62D4C184E72C63FB93B6CAF6D598」",
            reloaded.source_label(reloaded.games[meta["id"]]),
        )

    def test_ai_helper_works_for_all_games(self):
        from astrbot_plugin_3chess.engines import create_engine

        for game in ("xiangqi", "chess", "gomoku"):
            engine = create_engine(game)
            move = choose_ai_move(engine)
            self.assertIn(move, engine.legal_moves())


if __name__ == "__main__":
    unittest.main()
