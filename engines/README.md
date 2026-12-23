# 三棋规则引擎（engines）

纯 Python 实现，不依赖 AstrBot，可被主插件、Web 后台与单元测试直接复用。

## 模块

- `base.py`：公共接口 `BaseEngine`、`MoveResult`、状态常量、坐标提取 `find_coords`。
- `xiangqi.py`：中国象棋（9×10，ICCS 坐标 `h3e3`，将死/困毙/重复/60 回合无吃子）。
- `chess_engine.py`：国际象棋（8×8，坐标 `e2e4` 与 SAN `Nf3/O-O/e8=Q`，易位/吃过路兵/升变/将死/逼和/50 回合/重复/子力不足）。
- `gomoku.py`：五子棋（默认 15×15，可配 5~25，坐标 `H8`，无禁手自由规则）。
- `tests/test_engines.py`：41 项单元测试。

## 接口

```python
from .engines import create_engine, normalize_game

engine = create_engine("gomoku", board_size=15)   # 或 "xiangqi" / "chess" / 中文别名
result = engine.move("H8")                        # MoveResult
# result.ok / result.message / result.notation / result.side / result.captured
# result.from_square / result.to_square / result.status / result.winner
engine.turn              # 当前行棋方
engine.status()          # playing / check / checkmate / stalemate / won / draw
engine.winner            # 胜者或 None
engine.is_over()
engine.legal_moves()     # 全部合法着法（坐标字符串）
engine.board_text()      # 聊天窗口可直接发送的文字棋盘
engine.help_text()       # 该棋种规则/术语说明
data = engine.to_dict()  # JSON 可序列化存档
restored = type(engine).from_dict(data)
```

非法输入不会抛异常，返回 `MoveResult(ok=False, message=原因)`。
只有创建引擎时传入非法游戏名或非法棋盘大小才会抛 `ValueError`。

## 坐标约定

| 棋种 | 列 | 行 | 输入示例 |
| --- | --- | --- | --- |
| 中国象棋 | a–i（九路，红方底线为 1 线） | 1–10 | `h3e3`、`h3-e3` |
| 国际象棋 | a–h | 1–8 | `e2e4`、`Nf3`、`O-O`、`e8=Q` |
| 五子棋 | A–O（随棋盘扩大，最大 A–Y） | 1–15（最大 25） | `H8` |

## 运行测试

在 `astrbot_plugin_3chess` 目录下：

```bash
python3 -m unittest discover -s engines/tests -v
```
