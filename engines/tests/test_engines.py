"""三棋引擎单元测试。

运行方式（在 astrbot_plugin_3chess 目录下）：
    python3 -m unittest discover -s engines/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines import (  # noqa: E402
    STATUS_CHECK,
    STATUS_CHECKMATE,
    STATUS_DRAW,
    STATUS_PLAYING,
    STATUS_STALEMATE,
    STATUS_WON,
    ENGINE_CLASSES,
    create_engine,
    normalize_game,
)
from engines.chess_engine import BLACK as CHESS_BLACK, WHITE as CHESS_WHITE  # noqa: E402
from engines.xiangqi import BLACK as XQ_BLACK, RED as XQ_RED  # noqa: E402


def set_xiangqi(engine, pieces, turn=XQ_RED):
    board = [[None] * 9 for _ in range(10)]
    for square, piece in pieces.items():
        f = ord(square[0]) - ord("a")
        r = int(square[1:]) - 1
        board[r][f] = piece
    engine._board = board
    engine._turn = turn
    engine._history = []
    engine._status = STATUS_PLAYING
    engine._winner = None
    engine._draw_reason = ""
    engine._no_capture_plies = 0
    engine._position_counts = {engine._position_key(): 1}


def set_chess(engine, pieces, turn=CHESS_WHITE, castling=None):
    board = [[None] * 8 for _ in range(8)]
    for square, piece in pieces.items():
        f = ord(square[0]) - ord("a")
        r = int(square[1:]) - 1
        board[r][f] = piece
    engine._board = board
    engine._turn = turn
    castling = castling or {}
    engine._castling = {
        key: bool(castling.get(key, False)) for key in ("wK", "wQ", "bK", "bQ")
    }
    engine._ep = None
    engine._halfmove = 0
    engine._fullmove = 1
    engine._status = STATUS_PLAYING
    engine._winner = None
    engine._draw_reason = ""
    engine._position_counts = {
        engine._state_key(board, turn, engine._castling, engine._ep): 1
    }


def play(engine, moves):
    results = []
    for text in moves:
        result = engine.move(text)
        assert result.ok, f"{text} 失败：{result.message}"
        results.append(result)
    return results


class FactoryTest(unittest.TestCase):
    def test_normalize_aliases(self):
        for name in ("xiangqi", "象棋", "中国象棋", "XQ"):
            self.assertEqual(normalize_game(name), "xiangqi")
        for name in ("chess", "国际象棋", "国象", "International_Chess"):
            self.assertEqual(normalize_game(name), "chess")
        for name in ("gomoku", "五子棋", "连珠", "wuziqi"):
            self.assertEqual(normalize_game(name), "gomoku")
        self.assertIsNone(normalize_game("飞行棋"))

    def test_create_engine_and_errors(self):
        self.assertIsInstance(create_engine("象棋"), ENGINE_CLASSES["xiangqi"])
        self.assertIsInstance(create_engine("chess"), ENGINE_CLASSES["chess"])
        gomoku = create_engine("五子棋", board_size=9)
        self.assertEqual(gomoku.board_size, 9)
        with self.assertRaises(ValueError):
            create_engine("飞行棋")
        with self.assertRaises(ValueError):
            create_engine("gomoku", board_size=4)
        with self.assertRaises(ValueError):
            create_engine("gomoku", board_size=26)
        with self.assertRaises(ValueError):
            create_engine("xiangqi", board_size=10)
        with self.assertRaises(ValueError):
            create_engine("chess", board_size=9)
        with self.assertRaises(ValueError):
            create_engine("gomoku", board_size="abc")


class XiangqiTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("xiangqi")

    def test_initial_position(self):
        self.assertEqual(self.engine.turn, XQ_RED)
        self.assertEqual(len(self.engine.legal_moves()), 44)
        text = self.engine.board_text()
        self.assertIn("帅", text)
        self.assertIn("将", text)
        self.assertIn("a", text)
        self.assertIn("10", text)

    def test_coordinate_input_variants(self):
        for text in ("h3e3", "h3-e3", "h3 e3", "H3E3", "h3→e3"):
            engine = create_engine("xiangqi")
            result = engine.move(text)
            self.assertTrue(result.ok, text)
            self.assertEqual(result.notation, "h3e3")
            self.assertEqual(engine._board[2][4], "rC")
            self.assertIsNone(engine._board[2][7])
            self.assertEqual(engine.turn, XQ_BLACK)

    def test_horse_leg_blocked(self):
        # 马 b1→d2 被 c1 的相蹩马腿
        result = self.engine.move("b1d2")
        self.assertFalse(result.ok)
        result = self.engine.move("b1c3")
        self.assertTrue(result.ok)

    def test_elephant_cannot_cross_river(self):
        play(self.engine, ["c1e3", "a7a6", "e3g5", "a6a5"])
        result = self.engine.move("g5i7")
        self.assertFalse(result.ok)
        self.assertEqual(self.engine.turn, XQ_RED)

    def test_cannon_capture_needs_screen(self):
        # b3 炮想吃 b8 黑炮，中间没有炮架，非法
        self.assertFalse(create_engine("xiangqi").move("b3b8").ok)
        # 构造：红炮 e1，黑车 e10，中间 e5 有红兵作炮架
        engine = create_engine("xiangqi")
        set_xiangqi(
            engine,
            {"e1": "rC", "e5": "rP", "d1": "rK", "f10": "bK", "e10": "bR"},
        )
        result = engine.move("e1e10")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(engine._board[9][4], "rC")
        self.assertIn("吃掉", result.message)

    def test_king_cannot_face_king(self):
        engine = create_engine("xiangqi")
        set_xiangqi(engine, {"e1": "rK", "e10": "bK"})
        moves = set(engine.legal_moves())
        self.assertIn("e1d1", moves)
        self.assertIn("e1f1", moves)
        self.assertNotIn("e1e2", moves)
        result = engine.move("e1e2")
        self.assertFalse(result.ok)

    def test_checkmate_delivered_by_move(self):
        engine = create_engine("xiangqi")
        set_xiangqi(
            engine,
            {
                "d1": "rK",
                "e10": "bK",
                "d9": "rR",
                "f9": "rR",
                "e1": "rR",
            },
        )
        result = engine.move("e1e9")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.status, STATUS_CHECKMATE)
        self.assertEqual(result.winner, XQ_RED)
        self.assertIn("将死", result.message)
        self.assertTrue(engine.is_over())
        self.assertEqual(engine.legal_moves(), [])
        self.assertFalse(engine.move("e10e9").ok)

    def test_stalemate_kuibi_is_loss(self):
        engine = create_engine("xiangqi")
        set_xiangqi(
            engine,
            {
                "e1": "rK",
                "e10": "bK",
                "e5": "rP",
                "d5": "rR",
                "g8": "rN",
            },
            turn=XQ_BLACK,
        )
        status, winner, _reason = engine._evaluate()
        self.assertEqual(status, STATUS_STALEMATE)
        self.assertEqual(winner, XQ_RED)
        self.assertEqual(engine.legal_moves(), [])

    def test_check_status(self):
        engine = create_engine("xiangqi")
        set_xiangqi(
            engine,
            {"e1": "rK", "e10": "bK", "e9": "bR", "d1": "rR", "d9": "rR"},
            turn=XQ_RED,
        )
        # 红车 d1→d9 吃掉... 简化：红车 e5→e9 将军
        engine2 = create_engine("xiangqi")
        set_xiangqi(
            engine2,
            {"d1": "rK", "e10": "bK", "d9": "rR", "e5": "rR"},
            turn=XQ_RED,
        )
        result = engine2.move("e5e9")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.status, STATUS_CHECK)
        self.assertIn("将军", result.message)
        self.assertFalse(engine2.is_over())

    def test_sixty_move_draw(self):
        engine = create_engine("xiangqi")
        engine._no_capture_plies = 119
        result = engine.move("b1c3")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.status, STATUS_DRAW)
        self.assertIn("和棋", result.message)

    def test_threefold_repetition_draw(self):
        engine = create_engine("xiangqi")
        results = play(
            engine,
            ["b1c3", "b10c8", "c3b1", "c8b10", "b1c3", "b10c8", "c3b1", "c8b10"],
        )
        self.assertEqual(results[-1].status, STATUS_DRAW)
        self.assertIn("三次重复", results[-1].message)

    def test_invalid_inputs(self):
        self.assertFalse(self.engine.move("").ok)
        self.assertFalse(self.engine.move("随便说说").ok)
        self.assertFalse(self.engine.move("j1a1").ok)
        self.assertFalse(self.engine.move("a0a1").ok)
        self.assertFalse(self.engine.move("a11a1").ok)
        self.assertFalse(self.engine.move("a3a4").ok)  # 空起点
        self.assertFalse(self.engine.move("b10b9").ok)  # 黑方未走
        result = self.engine.move("a1a5")
        self.assertFalse(result.ok)

    def test_serialization_roundtrip(self):
        play(self.engine, ["h3e3", "b8e8"])
        data = self.engine.to_dict()
        restored = type(self.engine).from_dict(data)
        self.assertEqual(restored.board_text(), self.engine.board_text())
        self.assertEqual(restored.turn, self.engine.turn)
        self.assertEqual(restored.legal_moves(), self.engine.legal_moves())
        self.assertEqual(restored.to_dict(), data)

    def test_help_text_terms(self):
        text = self.engine.help_text()
        for term in ("将军", "将死", "困毙", "和棋"):
            self.assertIn(term, text)


class ChessTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("chess")

    def test_initial_position(self):
        self.assertEqual(self.engine.turn, CHESS_WHITE)
        self.assertEqual(len(self.engine.legal_moves()), 20)
        text = self.engine.board_text()
        self.assertIn("♔", text)
        self.assertIn("♟", text)
        self.assertIn("e", text)

    def test_fools_mate(self):
        results = play(self.engine, ["f2f3", "e7e5", "g2g4", "d8h4"])
        last = results[-1]
        self.assertEqual(last.status, STATUS_CHECKMATE)
        self.assertEqual(last.winner, CHESS_BLACK)
        self.assertEqual(last.notation, "Qh4#")
        self.assertIn("将死", last.message)
        self.assertEqual(self.engine.legal_moves(), [])
        self.assertFalse(self.engine.move("e1e2").ok)

    def test_scholars_mate_san(self):
        results = play(
            self.engine,
            ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"],
        )
        last = results[-1]
        self.assertEqual(last.status, STATUS_CHECKMATE)
        self.assertEqual(last.winner, CHESS_WHITE)
        self.assertEqual(last.notation, "Qxf7#")

    def test_castling_kingside(self):
        results = play(
            self.engine,
            ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "e1g1"],
        )
        last = results[-1]
        self.assertEqual(last.notation, "O-O")
        self.assertEqual(self.engine._board[0][6], "wK")
        self.assertEqual(self.engine._board[0][5], "wR")
        self.assertIsNone(self.engine._board[0][7])
        self.assertFalse(self.engine._castling["wK"])
        self.assertFalse(self.engine._castling["wQ"])
        # SAN 输入也能易位
        engine = create_engine("chess")
        play(engine, ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"])
        result = engine.move("O-O")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.notation, "O-O")

    def test_castling_illegal_through_check(self):
        engine = create_engine("chess")
        set_chess(
            engine,
            {
                "e1": "wK",
                "h1": "wR",
                "e8": "bK",
                "e2": "bR",
            },
            turn=CHESS_WHITE,
            castling={"wK": True},
        )
        # 黑车 e2 控制 e 线：王正被将军，且不能易位
        result = engine.move("O-O")
        self.assertFalse(result.ok)

    def test_en_passant(self):
        results = play(self.engine, ["e2e4", "a7a6", "e4e5", "d7d5", "e5d6"])
        last = results[-1]
        self.assertTrue(last.ok)
        self.assertEqual(last.notation, "exd6")
        self.assertEqual(self.engine._board[5][3], "wP")  # d6
        self.assertIsNone(self.engine._board[4][3])  # d5 黑兵被吃
        self.assertIn("吃掉", last.message)

    def test_promotion(self):
        engine = create_engine("chess")
        set_chess(
            engine,
            {"a1": "wK", "h7": "bK", "e7": "wP"},
            turn=CHESS_WHITE,
        )
        result = engine.move("e7e8q")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(engine._board[7][4], "wQ")
        self.assertEqual(result.notation, "e8=Q")
        # 未写升变棋子默认升后；SAN 写法
        engine = create_engine("chess")
        set_chess(engine, {"a1": "wK", "h7": "bK", "e7": "wP"}, turn=CHESS_WHITE)
        result = engine.move("e7e8")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(engine._board[7][4], "wQ")
        engine = create_engine("chess")
        set_chess(engine, {"a1": "wK", "h7": "bK", "e7": "wP"}, turn=CHESS_WHITE)
        result = engine.move("e8=N")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(engine._board[7][4], "wN")
        self.assertEqual(result.notation, "e8=N")

    def test_stalemate(self):
        engine = create_engine("chess")
        set_chess(
            engine,
            {"a1": "wK", "c2": "bK", "b3": "bQ"},
            turn=CHESS_WHITE,
        )
        self.assertEqual(engine.legal_moves(), [])
        status, winner, _reason = engine._evaluate(
            engine._board,
            engine._turn,
            engine._castling,
            engine._ep,
            engine._halfmove,
        )
        self.assertEqual(status, STATUS_STALEMATE)
        self.assertIsNone(winner)

    def test_check_status(self):
        results = play(self.engine, ["e2e4", "e7e5", "d1h5", "b8c6", "h5e5"])
        last = results[-1]
        self.assertEqual(last.status, STATUS_CHECK)
        self.assertEqual(last.notation, "Qxe5+")
        self.assertIn("将军", last.message)
        self.assertFalse(self.engine.is_over())

    def test_insufficient_material(self):
        engine = create_engine("chess")
        set_chess(engine, {"e1": "wK", "e8": "bK"}, turn=CHESS_WHITE)
        status, winner, reason = engine._evaluate(
            engine._board,
            engine._turn,
            engine._castling,
            engine._ep,
            engine._halfmove,
        )
        self.assertEqual(status, STATUS_DRAW)
        self.assertIsNone(winner)
        self.assertEqual(reason, "子力不足")

    def test_fifty_move_draw(self):
        engine = create_engine("chess")
        engine._halfmove = 99
        result = engine.move("g1f3")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.status, STATUS_DRAW)
        self.assertIn("50 回合", result.message)

    def test_threefold_repetition_draw(self):
        engine = create_engine("chess")
        results = play(
            engine,
            [
                "g1f3",
                "g8f6",
                "f3g1",
                "f6g8",
                "g1f3",
                "g8f6",
                "f3g1",
                "f6g8",
            ],
        )
        self.assertEqual(results[-1].status, STATUS_DRAW)
        self.assertIn("三次重复", results[-1].message)

    def test_san_disambiguation(self):
        engine = create_engine("chess")
        set_chess(
            engine,
            {"e1": "wK", "e8": "bK", "b1": "wN", "f3": "wN"},
            turn=CHESS_WHITE,
        )
        result = engine.move("Nbd2")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(engine._board[1][3], "wN")
        self.assertEqual(result.notation, "Nbd2")

    def test_san_inputs(self):
        engine = create_engine("chess")
        self.assertTrue(engine.move("e4").ok)
        self.assertTrue(engine.move("e5").ok)
        self.assertTrue(engine.move("Nf3").ok)
        self.assertTrue(engine.move("Nc6").ok)
        self.assertTrue(engine.move("Bc4").ok)
        self.assertTrue(engine.move("Nf6").ok)
        result = engine.move("O-O")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.side, CHESS_WHITE)

    def test_invalid_inputs(self):
        self.assertFalse(self.engine.move("").ok)
        self.assertFalse(self.engine.move("e2e5").ok)
        self.assertFalse(self.engine.move("e1e2").ok)  # 己方兵阻挡
        self.assertFalse(self.engine.move("O-O").ok)
        self.assertFalse(self.engine.move("e7e5").ok)  # 黑方未走
        self.assertFalse(self.engine.move("zz99").ok)
        self.assertFalse(self.engine.move("Ke2").ok)

    def test_serialization_roundtrip(self):
        play(self.engine, ["e2e4", "e7e5", "g1f3"])
        data = self.engine.to_dict()
        restored = type(self.engine).from_dict(data)
        self.assertEqual(restored.board_text(), self.engine.board_text())
        self.assertEqual(restored.turn, self.engine.turn)
        self.assertEqual(restored.legal_moves(), self.engine.legal_moves())
        self.assertEqual(restored.to_dict(), data)

    def test_help_text_terms(self):
        text = self.engine.help_text()
        for term in ("王车易位", "吃过路兵", "升变", "将军", "将死", "逼和"):
            self.assertIn(term, text)


class GomokuTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("gomoku")

    def test_defaults_and_board_text(self):
        self.assertEqual(self.engine.board_size, 15)
        self.assertEqual(self.engine.turn, "black")
        text = self.engine.board_text()
        self.assertIn("A", text)
        self.assertIn("O", text)
        self.assertIn("15", text)
        self.assertEqual(len(self.engine.legal_moves()), 225)

    def test_place_stone_and_turn(self):
        result = self.engine.move("h8")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.notation, "H8")
        self.assertEqual(result.side, "black")
        self.assertEqual(self.engine.turn, "white")
        self.assertEqual(self.engine._board[7][7], "black")
        self.assertEqual(len(self.engine.legal_moves()), 224)
        result = self.engine.move("H9")
        self.assertTrue(result.ok)
        self.assertEqual(self.engine.turn, "black")

    def test_horizontal_win(self):
        moves = [
            "H8", "A1",
            "H9", "A2",
            "H10", "A3",
            "H11", "A4",
            "H12",
        ]
        results = play(self.engine, moves)
        last = results[-1]
        self.assertEqual(last.status, STATUS_WON)
        self.assertEqual(last.winner, "black")
        self.assertIn("五子连珠", last.message)
        self.assertTrue(self.engine.is_over())
        self.assertEqual(self.engine.legal_moves(), [])
        self.assertFalse(self.engine.move("B1").ok)

    def test_diagonal_win_for_white(self):
        moves = [
            "A1", "O15",
            "C1", "O14",
            "E1", "O13",
            "G1", "O12",
            "I1", "O11",
        ]
        results = play(self.engine, moves)
        last = results[-1]
        self.assertEqual(last.status, STATUS_WON)
        self.assertEqual(last.winner, "white")
        # 最后一手之后不再切换行棋方
        self.assertEqual(self.engine.turn, "white")

    def test_invalid_inputs(self):
        self.assertFalse(self.engine.move("").ok)
        self.assertFalse(self.engine.move("H8J9").ok)
        self.assertFalse(self.engine.move("P1").ok)
        self.assertFalse(self.engine.move("H16").ok)
        self.assertFalse(self.engine.move("hello").ok)
        self.assertTrue(self.engine.move("H8").ok)
        result = self.engine.move("H8")
        self.assertFalse(result.ok)
        self.assertIn("已有棋子", result.message)
        self.assertEqual(self.engine.turn, "white")

    def test_custom_board_size(self):
        engine = create_engine("gomoku", board_size=9)
        self.assertEqual(engine.board_size, 9)
        self.assertEqual(len(engine.legal_moves()), 81)
        self.assertTrue(engine.move("I9").ok)
        result = create_engine("gomoku", board_size=9).move("J1")
        self.assertFalse(result.ok)
        self.assertIn("超出棋盘范围", result.message)
        self.assertFalse(create_engine("gomoku", board_size=9).move("H10").ok)

    def test_serialization_roundtrip(self):
        play(self.engine, ["H8", "H9", "I8"])
        data = self.engine.to_dict()
        restored = type(self.engine).from_dict(data)
        self.assertEqual(restored.board_size, 15)
        self.assertEqual(restored.board_text(), self.engine.board_text())
        self.assertEqual(restored.turn, self.engine.turn)
        self.assertEqual(restored.legal_moves(), self.engine.legal_moves())
        self.assertEqual(restored.to_dict(), data)

    def test_help_text_terms(self):
        text = self.engine.help_text()
        for term in ("连五", "活四", "冲四", "禁手"):
            self.assertIn(term, text)


if __name__ == "__main__":
    unittest.main()
