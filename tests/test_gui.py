"""GUI 回归测试 (offscreen 平台, 无需显示器)

这些用例逐条对应代码审查里实测确认过的缺陷, 每个都曾经是可复现的:
  1. 提示高亮在已插旗/已翻开格上永久残留
  2. 状态栏常驻信息与临时提示互相顶掉
  3. 存档损坏导致窗口构造崩溃 / 胜利结算 TypeError / 负数纪录
  4. 退化参数导致 place_mines 死循环
  5. 左键点插旗格无反应 (插错旗只能右键绕两下)
  6. 结束时不标出插错的旗
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from games.minesweeper import game as ms
from games.minesweeper.theme import HINT_MINE_QSS
from games.minesweeper.models import CellState, GameState, GameStatus, InvalidConfig

APP = QApplication.instance() or QApplication([])

# 不用系统临时目录: 受限环境下对它的清理可能被拒绝, 统一放在仓库内的 tests/.tmp
TMP_ROOT = Path(__file__).resolve().parent / ".tmp"


class GuiTestCase(unittest.TestCase):
    """每个用例自带独立存档目录, 且不弹模态对话框"""

    @classmethod
    def setUpClass(cls):
        cls._orig_best_file = ms.BEST_FILE

    def setUp(self):
        self._workdir = TMP_ROOT / uuid.uuid4().hex[:8]
        self._workdir.mkdir(parents=True, exist_ok=True)
        ms.BEST_FILE = self._workdir / "best_scores.json"
        self._dialogs = []

    def tearDown(self):
        ms.BEST_FILE = self._orig_best_file
        shutil.rmtree(self._workdir, ignore_errors=True)

    def make_game(self, rows=9, cols=9, mines=10, seed=1):
        """构造窗口; 拦截结束弹窗, 避免测试卡在模态对话框上"""
        game = ms.Minesweeper(rows, cols, mines, seed=seed)
        game._ask_retry = lambda title, text, icon: self._dialogs.append((title, text)) or False
        return game


class ScoreFileRobustness(GuiTestCase):
    """存档健壮性: 任何坏内容都不该让窗口崩掉或算出荒唐纪录"""

    def write_scores(self, payload):
        ms.BEST_FILE.write_text(payload, encoding="utf-8")

    def test_broken_json_falls_back_to_empty(self):
        self.write_scores("{ this is not json")
        game = self.make_game()
        self.assertEqual(game.best_scores, {})

    def test_top_level_list_does_not_crash(self):
        """老实现的 AttributeError: 'list' object has no attribute 'get'"""
        self.write_scores('["9x9x10"]')
        game = self.make_game()
        self.assertEqual(game.best_scores, {})

    def test_string_score_is_discarded(self):
        """老实现在胜利结算时抛 TypeError: '<' not supported between int and str"""
        self.write_scores('{"9x9x10": "十八"}')
        game = self.make_game()
        self.assertEqual(game.best_scores, {})
        game.game.elapsed = 30
        game.update_best_record()          # 不再抛异常
        self.assertEqual(game.best_scores, {"9x9x10": 30})

    def test_negative_and_zero_scores_discarded(self):
        self.write_scores('{"9x9x10": -5, "16x16x40": 0, "16x30x99": 120}')
        game = self.make_game()
        self.assertEqual(game.best_scores, {"16x30x99": 120})

    def test_malformed_keys_discarded(self):
        self.write_scores('{"9x9": 5, "abc": 7, "9x9x10": 18}')
        game = self.make_game()
        self.assertEqual(game.best_scores, {"9x9x10": 18})

    def test_valid_scores_survive_round_trip(self):
        self.write_scores('{"minesweeper": {"9x9x10": 18, "16x16x40": 145}, "snake": {"best": 30}}')
        game = self.make_game()
        self.assertEqual(game.best_scores, {"9x9x10": 18, "16x16x40": 145})
        game.best_scores["16x30x99"] = 1224
        self.assertTrue(game.save_best_scores())
        self.assertEqual(json.loads(ms.BEST_FILE.read_text(encoding="utf-8")),
                         {"minesweeper": {"9x9x10": 18, "16x16x40": 145, "16x30x99": 1224},
                          "snake": {"best": 30}})

    def test_save_creates_no_leftover_tmp_file(self):
        game = self.make_game()
        game.best_scores["9x9x10"] = 12
        game.save_best_scores()
        self.assertEqual(list(self._workdir.glob("*.tmp")), [])


class HintHighlight(GuiTestCase):
    """提示高亮: 快照 + 还原, 不留残影"""

    def test_highlight_on_flagged_cell_is_restored(self):
        """老实现在已插旗格上高亮后, 边框永久留在了盘面上"""
        game = self.make_game(9, 9, 10)
        game.game.first_click = False
        game.game.marks[1][1] = CellState.FLAG
        game._paint_cell(1, 1)
        before = game.buttons[1][1].styleSheet()

        game._highlight(1, 1, HINT_MINE_QSS)
        self.assertEqual(game.buttons[1][1].styleSheet(), HINT_MINE_QSS)
        game._clear_hint()
        self.assertEqual(game.buttons[1][1].styleSheet(), before)
        self.assertIsNone(game.hint_cell)

    def test_highlight_on_revealed_cell_is_restored(self):
        game = self.make_game(9, 9, 10)
        game.game.board[0][0] = 0
        game.game.revealed[0][0] = True
        game._paint_cell(0, 0)
        before = game.buttons[0][0].styleSheet()
        self.assertNotEqual(before, "")

        game._highlight(0, 0, HINT_MINE_QSS)
        game._clear_hint()
        self.assertEqual(game.buttons[0][0].styleSheet(), before)

    def test_expired_highlight_does_not_touch_new_board(self):
        """换棋盘后, 过期的 singleShot 回调不能去改新棋盘的样式"""
        game = self.make_game(9, 9, 10)
        game._highlight(3, 3, HINT_MINE_QSS)
        stale_token = game._hint_token
        game.init_game(16, 16, 40)          # 令牌自增, 旧回调应失效
        game.buttons[3][3].setStyleSheet("background-color: #123456;")
        game._clear_hint(stale_token)       # 模拟过期回调
        self.assertEqual(game.buttons[3][3].styleSheet(), "background-color: #123456;")

    def test_hint_never_targets_flagged_or_revealed_cells(self):
        game = self.make_game(1, 5, 2, seed=3)
        game.game.place_mines(0, 0)
        game.game.board[0][0] = 1
        game.game.revealed[0][0] = True
        game.game.marks[0][1] = CellState.FLAG
        game.game._flag_count = 1
        game.game.status = GameStatus.PLAYING
        game._paint_cell(0, 0)
        game._paint_cell(0, 1)

        result = game._find_hint()
        if result is not None and result[1] is not None:
            self.assertNotEqual(result[1], (0, 0), "提示指向了已翻开的格子")
            self.assertNotEqual(result[1], (0, 1), "提示指向了已插旗的格子")


class StatusBar(GuiTestCase):
    """常驻信息与临时提示互不干扰"""

    def test_timer_tick_does_not_swallow_message(self):
        """老实现里秒表每秒刷新会顶掉提示, 提示基本看不到"""
        game = self.make_game()
        game.game.status = GameStatus.PLAYING
        game.game._started = True
        game._message("提示: 测试消息", 5000)
        self.assertIn("测试消息", game.statusBar().currentMessage())

        game._on_timeout()
        self.assertIn("测试消息", game.statusBar().currentMessage())
        self.assertIn("⏱ 1 秒", game.steady_label.text())

    def test_message_expires_and_steady_info_returns(self):
        game = self.make_game()
        game._message("短提示", 50)
        QTest.qWait(400)
        self.assertEqual(game.statusBar().currentMessage(), "")
        self.assertIn("初级", game.steady_label.text())

    def test_remaining_mines_never_negative(self):
        game = self.make_game()
        game.game._started = True
        game.game.status = GameStatus.PLAYING
        # 插满 10 面旗 (每格右键 1 次 => 旗; 第 3 次才回到无标记)
        for row in range(2):
            for col in range(5):
                game.on_right_click(row, col)
        self.assertEqual(game.game.flag_count, game.mines)
        self.assertEqual(game.game.remaining_mines(), 0)
        self.assertIn(f"剩余 0/{game.mines}", game.steady_label.text())

        # 再多插一面旗也不该出现负数
        game.on_right_click(2, 0)
        self.assertEqual(game.game.flag_count, game.mines + 1)
        self.assertEqual(game.game.remaining_mines(), 0)
        self.assertIn(f"剩余 0/{game.mines}", game.steady_label.text())


class Interaction(GuiTestCase):
    """交互行为"""

    def test_left_click_on_flag_clears_flag_and_reveals(self):
        """老实现直接忽略左键, 插错旗时只能右键绕两下"""
        game = self.make_game()
        game.game.place_mines(4, 4)
        game.game._started = True
        game.game.status = GameStatus.PLAYING
        target = next((r, c) for r in range(9) for c in range(9)
                      if not game.game.is_mine(r, c))
        game.game.marks[target[0]][target[1]] = CellState.FLAG
        game.game._flag_count = 1
        game.game.marks[4][4] = CellState.FLAG     # 首击格标成旗, 避免影响
        game.game._flag_count = 1

        game.on_left_click(target[0], target[1])
        self.assertEqual(game.game.marks[target[0]][target[1]], CellState.HIDDEN)
        self.assertTrue(game.game.revealed[target[0]][target[1]])

    def test_right_click_cycles_three_states(self):
        game = self.make_game()
        game.game._started = True
        game.game.status = GameStatus.PLAYING
        states = []
        for _ in range(4):
            game.on_right_click(0, 0)
            states.append(game.game.marks[0][0])
        self.assertEqual(states, [CellState.FLAG, CellState.QUESTION,
                                  CellState.HIDDEN, CellState.FLAG])

    def test_chord_requires_matching_flag_count(self):
        game = self.make_game(5, 5, 3, seed=5)
        game.game.place_mines(2, 2)
        game.game._started = True
        game.game.status = GameStatus.PLAYING
        # 找一个已翻开的数字格
        number_cell = None
        for r in range(5):
            for c in range(5):
                cells, _ = game.game.reveal(r, c)
                if game.game.revealed[r][c] and game.game.value(r, c) > 0:
                    number_cell = (r, c)
                    break
            if number_cell:
                break
        self.assertIsNotNone(number_cell, "没能构造出数字格")
        r, c = number_cell
        value = game.game.value(r, c)
        self.assertEqual(game.game.chord_targets(r, c), [], "旗数不匹配时不该有和弦目标")
        flagged = 0
        for i in range(5):
            for j in range(5):
                if (i, j) != (r, c) and game.game.is_mine(i, j) and flagged < value:
                    game.game.marks[i][j] = CellState.FLAG
                    flagged += 1
        game.game._flag_count = flagged
        if flagged == value:
            self.assertTrue(game.game.chord_targets(r, c), "旗数匹配时应该有和弦目标")

    def test_pause_freezes_board_and_timer(self):
        game = self.make_game()
        game.game.status = GameStatus.PLAYING
        game.game._started = True
        game.timer.start()

        game.pause_action.setChecked(True)
        game.toggle_pause()
        self.assertEqual(game.game.status, GameStatus.PAUSED)
        self.assertFalse(game.timer.isActive())
        self.assertFalse(game.grid_widget.isEnabled())
        self.assertEqual(game.face_button.text(), "😴")
        # 暂停期间的点击无效
        game.on_left_click(4, 4)
        self.assertFalse(game.game.revealed[4][4])

        game.pause_action.setChecked(False)
        game.toggle_pause()
        self.assertEqual(game.game.status, GameStatus.PLAYING)
        self.assertTrue(game.grid_widget.isEnabled())
        self.assertTrue(game.timer.isActive())
        game.timer.stop()

    def test_game_over_ignores_input(self):
        game = self.make_game()
        game.game.place_mines(4, 4)
        game.game._started = True
        game.game.status = GameStatus.LOST
        game.on_left_click(0, 0)
        self.assertFalse(game.game.revealed[0][0])
        game.on_right_click(0, 0)
        self.assertEqual(game.game.marks[0][0], CellState.HIDDEN)


class EndGame(GuiTestCase):
    """结束状态: 错旗标记、计时停止、纪录"""

    def test_loss_marks_mines_detonated_cell_and_wrong_flags(self):
        """老实现只画真雷, 玩家看不到自己哪面旗插错了"""
        game = self.make_game(9, 9, 10, seed=7)
        game.game.place_mines(4, 4)
        game.game._started = True
        game.game.status = GameStatus.PLAYING
        mine = game.game.mine_cells()[0]
        safe = next((r, c) for r in range(9) for c in range(9)
                    if not game.game.is_mine(r, c))
        game.game.marks[safe[0]][safe[1]] = CellState.FLAG
        game.game._flag_count = 1

        game.game.status = GameStatus.PLAYING
        opened, event = game.game.reveal(*mine)
        self.assertEqual(event, "lost")
        game._dispatch(opened, event)

        self.assertIn("❌", game.buttons[safe[0]][safe[1]].text())
        self.assertIn("💣", game.buttons[mine[0]][mine[1]].text())
        self.assertEqual(game.face_button.text(), "😵")
        self.assertFalse(game.timer.isActive())
        self.assertEqual(len(self._dialogs), 1)
        self.assertIn("插错", self._dialogs[0][1])

    def test_win_records_best_time_and_stops_timer(self):
        game = self.make_game(9, 9, 10, seed=11)
        game.game.place_mines(4, 4)
        game.game._started = True
        game.game.status = GameStatus.PLAYING
        game.timer.start()
        game.game.elapsed = 42
        for r in range(9):
            for c in range(9):
                if not game.game.is_mine(r, c):
                    game.game.revealed[r][c] = True
        self.assertTrue(game.game.solved())
        game.game.status = GameStatus.WON
        game.update_best_record()
        game.timer.stop()
        game._update_status()

        self.assertEqual(game.best_scores["9x9x10"], 42)
        self.assertIn("42 秒", game.record_label.text())
        self.assertEqual(game.face_button.text(), "😎")
        self.assertFalse(game.timer.isActive())


class Lifecycle(GuiTestCase):
    def test_init_game_resets_everything(self):
        game = self.make_game()
        game.game.status = GameStatus.PLAYING
        game.game._started = True
        game.timer.start()
        game.game.marks[0][0] = CellState.FLAG
        game.game._flag_count = 1
        game._highlight(1, 1, HINT_MINE_QSS)

        game.init_game(16, 16, 40)
        self.assertFalse(game.timer.isActive())
        self.assertIsNone(game.hint_cell)
        self.assertEqual(game.game.status, GameStatus.READY)
        self.assertEqual(game.game.flag_count, 0)
        self.assertEqual((game.rows, game.cols, game.mines), (16, 16, 40))
        self.assertEqual(len(game.buttons), 16)
        self.assertEqual(len(game.buttons[0]), 16)
        self.assertEqual(game.buttons[1][1].styleSheet(), "")

    def test_restart_keeps_difficulty(self):
        game = self.make_game(16, 30, 99)
        game.restart()
        self.assertEqual((game.rows, game.cols, game.mines), (16, 30, 99))

    def test_window_shrinks_when_switching_to_smaller_board(self):
        game = self.make_game(16, 30, 99)
        game.show()
        APP.processEvents()
        wide = game.size().width()
        game.new_game(9, 9, 10)
        APP.processEvents()
        QTest.qWait(30)
        APP.processEvents()
        self.assertLess(game.size().width(), wide)


class DegenerateConfig(unittest.TestCase):
    """退化参数: 老实现会在 place_mines 里 100% CPU 死循环"""

    def test_impossible_mine_count_is_rejected_at_construction(self):
        with self.assertRaises(InvalidConfig):
            GameState(1, 1, 2)

    def test_mine_count_at_capacity_is_rejected_before_hanging(self):
        """9x9 首击 3x3 安全区外只剩 72 格, 73 颗雷放不下"""
        game = GameState(9, 9, 73)
        with self.assertRaises(InvalidConfig):
            game.reveal(4, 4)

    def test_full_board_minus_safe_zone_is_allowed(self):
        game = GameState(9, 9, 72)
        game.reveal(4, 4)              # 正好放得下, 不该抛异常
        self.assertTrue(game.started)
        self.assertEqual(len(game.mine_cells()), 72)
        self.assertEqual(game.value(4, 4), 0)


if __name__ == "__main__":
    unittest.main()
