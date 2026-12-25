"""扫雷 GUI

职责边界:
  * models.GameState   —— 规则与状态 (纯逻辑, 无 Qt, 可单元测试)
  * minesweeper_solver —— 推理求解器 (纯函数)
  * minesweeper_theme  —— 配色与样式表 (唯一事实来源)
  * 本模块             —— 只负责把状态画出来、把输入翻译成模型调用

窗口需要 QApplication 才能构造, 但所有游戏规则都可脱离 Qt 测试。
"""
import json
import re
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QGridLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QWidget,
)

from minesweeper_solver import neighbors as solver_neighbors, solve as solver_solve
from minesweeper_theme import (
    CELL_QSS, DETONATED_QSS, FLAG_TEXT, HINT_GUESS_QSS, HINT_MINE_QSS,
    HINT_SAFE_QSS, MINE_QSS, MINE_TEXT, QUESTION_TEXT, REVEALED_QSS,
    REVEALED_ZERO_QSS, WRONG_FLAG_QSS, WRONG_FLAG_TEXT,
)
from models import CellState, GameState, GameStatus, InvalidConfig
from paths import resolve_data_file

# 最快纪录存档位置: 源码运行时与脚本同目录, 打包后落到用户数据目录
BEST_FILE = resolve_data_file("best_scores.json", env_var="MYGAMES_DATA_DIR")

DIFFICULTY_NAMES = {(9, 9, 10): "初级", (16, 16, 40): "中级", (16, 30, 99): "高级"}
DIFFICULTY_PRESETS = (
    ("新游戏 - 初级 (9x9, 10雷)", 9, 9, 10),
    ("新游戏 - 中级 (16x16, 40雷)", 16, 16, 40),
    ("新游戏 - 高级 (16x30, 99雷)", 16, 30, 99),
)

# 格子的标记状态 -> 显示文本
MARK_TEXT = {
    CellState.HIDDEN: '',
    CellState.FLAG: FLAG_TEXT,
    CellState.QUESTION: QUESTION_TEXT,
}

SCORE_KEY_RE = re.compile(r'^(\d+)x(\d+)x(\d+)$')

HINT_TIMEOUT_MS = 4000      # 提示文字停留时间
HINT_HIGHLIGHT_MS = 2500    # 高亮圈停留时间
LONG_MESSAGE_MS = 60_000    # 暂停这类常驻提示


class CellButton(QPushButton):
    """带行列坐标的格子按钮。

    左键: 翻开; 右键: 无 -> 旗 -> 问号 -> 无; 左右键同按(或双击): 和弦点击。
    和弦用回调而不是自定义信号 —— 一个手势要通知两个按钮状态, 用信号容易重复触发。
    """

    def __init__(self, row, col, on_left, on_right, on_chord, parent=None):
        super().__init__(parent)
        self.row = row
        self.col = col
        self._on_left = on_left
        self._on_right = on_right
        self._on_chord = on_chord
        self._left_down = False
        self._right_down = False
        self.setFixedSize(32, 32)
        self.setFont(QFont('Segoe UI', 13, QFont.Weight.Bold))
        self.setFocusPolicy(Qt.NoFocus)   # 方向键/空格不会误触格子

    def mousePressEvent(self, event):
        button = event.button()
        if button == Qt.LeftButton:
            self._left_down = True
            if self._right_down:
                self._on_chord(self.row, self.col)
                return
            self._on_left(self.row, self.col)
            super().mousePressEvent(event)   # 保留按下动画
        elif button == Qt.RightButton:
            self._right_down = True
            if self._left_down:
                self._on_chord(self.row, self.col)
                return
            self._on_right(self.row, self.col)
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._left_down = False
            super().mouseReleaseEvent(event)
        elif event.button() == Qt.RightButton:
            self._right_down = False

    def mouseDoubleClickEvent(self, event):
        # 双击只在"没按住右键"时算和弦, 避免与同按重复触发
        if event.button() == Qt.LeftButton and not self._right_down:
            self._on_chord(self.row, self.col)
            return
        super().mouseDoubleClickEvent(event)


class Minesweeper(QMainWindow):
    def __init__(self, rows=9, cols=9, mines=10, seed=None):
        super().__init__()
        self.rows, self.cols, self.mines = rows, cols, mines
        self.game = None
        self.buttons = []
        self.best_scores, self._best_load_broken = self.load_best_scores()
        self.new_record = False
        self.hint_cell = None
        self._hint_qss_before = None
        self._hint_token = 0
        self._message_token = 0

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_timeout)

        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(self._hint_timeout)

        self.setWindowTitle("扫雷游戏")
        self.create_menu()
        self._build_status_bar()
        self.init_game(rows, cols, mines, seed=seed)

    # ---------- 菜单 / 状态栏 ----------

    def create_menu(self):
        game_menu = self.menuBar().addMenu("游戏")

        def add(text, callback, shortcut=None):
            action = game_menu.addAction(text)
            action.triggered.connect(callback)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            return action

        for text, rows, cols, mines in DIFFICULTY_PRESETS:
            add(text, lambda _=False, r=rows, c=cols, m=mines: self.new_game(r, c, m))
        add("重新开始当前难度", self.restart, "Ctrl+R")
        game_menu.addSeparator()
        add("提示 (H)", self.show_hint, "H")
        self.pause_action = add("暂停 (空格)", self.toggle_pause, "Space")
        self.pause_action.setCheckable(True)
        add("查看/清空最快纪录", self.clear_records)
        game_menu.addSeparator()
        add("退出", self.close, "Ctrl+Q")

    def _build_status_bar(self):
        """常驻信息放 QLabel, 临时提示才走 showMessage —— 两者不再互相顶掉"""
        bar = self.statusBar()

        self.face_button = QPushButton("🙂", self)
        self.face_button.setFixedSize(30, 24)
        self.face_button.setFocusPolicy(Qt.NoFocus)
        self.face_button.setToolTip("重开当前难度 (Ctrl+R)")
        self.face_button.clicked.connect(self.restart)
        bar.addWidget(self.face_button)

        self.steady_label = QLabel("", self)
        bar.addPermanentWidget(self.steady_label)

        self.record_label = QLabel("", self)
        bar.addPermanentWidget(self.record_label)

    # ---------- 生命周期 ----------

    def new_game(self, rows, cols, mines):
        self.init_game(rows, cols, mines)

    def restart(self):
        self.init_game(self.rows, self.cols, self.mines)

    def init_game(self, rows, cols, mines, seed=None):
        """重建棋盘。

        顺序约束: 先清提示与计时器, 再丢弃旧按钮, 最后装新棋盘。
        过期的 singleShot 回调会拿着旧坐标去改新棋盘的样式, 靠 _hint_token 拦住。
        """
        self.timer.stop()
        self._hint_token += 1
        self._message_token += 1
        self._hint_timer.stop()
        self._clear_hint()
        self.new_record = False
        if self.pause_action.isChecked():
            self.pause_action.setChecked(False)

        self.game = GameState(rows, cols, mines, seed=seed)
        self.rows, self.cols, self.mines = self.game.rows, self.game.cols, self.game.mines

        old = self.centralWidget()
        if old is not None:
            old.deleteLater()

        grid_widget = QWidget()
        grid_widget.setStyleSheet(CELL_QSS)
        grid = QGridLayout(grid_widget)
        grid.setSpacing(3)
        grid.setContentsMargins(12, 12, 12, 12)

        self.buttons = []
        for i in range(self.rows):
            row = []
            for j in range(self.cols):
                btn = CellButton(i, j, self.on_left_click, self.on_right_click, self.on_chord)
                grid.addWidget(btn, i, j)
                row.append(btn)
            self.buttons.append(row)

        self.grid_widget = grid_widget
        self.setCentralWidget(grid_widget)
        self._update_status()

        # 窗口大小跟随棋盘: 大板切小板时窗口也要收缩。
        # 布局缓存此时尚未刷新 (sizeHint 返回旧值), 所以立即调整一次, 下一轮事件循环再校准
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        self._fit_window()
        QTimer.singleShot(0, self._fit_window)

    def _fit_window(self):
        self.resize(self.sizeHint())
        self._center_window()

    def _center_window(self):
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        frame = self.frameGeometry()
        frame.moveCenter(screen.availableGeometry().center())
        self.move(frame.topLeft())

    # ---------- 计时 ----------

    def _on_timeout(self):
        if self.game.tick():
            self._update_status()

    # ---------- 状态栏 ----------

    def difficulty_key(self):
        return f"{self.rows}x{self.cols}x{self.mines}"

    def difficulty_name(self):
        return DIFFICULTY_NAMES.get((self.rows, self.cols, self.mines),
                                    f"{self.rows}x{self.cols}")

    def _update_status(self):
        game = self.game
        best = self.best_scores.get(self.difficulty_key())
        self.steady_label.setText(
            f"{self.difficulty_name()}  |  ⏱ {game.elapsed} 秒  |  "
            f"💣 剩余 {game.remaining_mines()}/{self.mines}")
        self.record_label.setText(f"最快纪录: {best} 秒" if best is not None else "最快纪录: --")
        self._update_face()

    def _update_face(self):
        faces = {
            GameStatus.READY: "🙂",
            GameStatus.PLAYING: "🙂",
            GameStatus.PAUSED: "😴",
            GameStatus.WON: "😎",
            GameStatus.LOST: "😵",
        }
        self.face_button.setText(faces.get(self.game.status, "🙂"))

    def _message(self, text, timeout=HINT_TIMEOUT_MS):
        """临时提示: showMessage + 自己的定时器, 到点恢复常驻信息

        消息令牌与提示令牌分开: 否则 showMessage 会连带让"到期清除高亮"的
        singleShot 回调失效, 高亮就再也撤不掉了。
        """
        self.statusBar().showMessage(text)
        self._message_token += 1
        self._hint_timer.start(timeout)

    def _hint_timeout(self):
        self.statusBar().clearMessage()
        self._clear_hint()
        self._update_status()

    # ---------- 最快纪录 ----------

    def load_best_scores(self):
        """返回 (纪录字典, 是否丢弃了损坏数据)

        原实现只在 JSON 语法错误时兜底: 顶层是列表会把窗口构造打崩,
        数值被写成字符串会在胜利结算时抛 TypeError, 负数会永远显示成纪录。
        """
        if not BEST_FILE.exists():
            return {}, False
        try:
            raw = json.loads(BEST_FILE.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            return {}, True
        if not isinstance(raw, dict):
            return {}, True
        clean, broken = {}, False
        for key, value in raw.items():
            if (isinstance(key, str) and SCORE_KEY_RE.match(key)
                    and isinstance(value, int) and not isinstance(value, bool)
                    and value > 0):
                clean[key] = value
            else:
                broken = True
        return clean, broken

    def save_best_scores(self):
        """先写临时文件再替换, 避免写入中途被打断留下半截 JSON"""
        tmp = BEST_FILE.with_name(BEST_FILE.name + '.tmp')
        try:
            BEST_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(self.best_scores, ensure_ascii=False, indent=2),
                           encoding='utf-8')
            tmp.replace(BEST_FILE)
            return True
        except OSError:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    def backup_best_scores(self):
        """存档损坏时留一份现场, 而不是直接覆盖掉用户的历史纪录"""
        stamp = QApplication.instance().applicationName() or "backup"
        try:
            target = BEST_FILE.with_name(f"{BEST_FILE.stem}.broken-{stamp}{BEST_FILE.suffix}")
            BEST_FILE.replace(target)
            return target
        except OSError:
            return None

    def update_best_record(self):
        """刷新纪录则返回 True"""
        key = self.difficulty_key()
        best = self.best_scores.get(key)
        if best is None or self.game.elapsed < best:
            self.best_scores[key] = self.game.elapsed
            self.new_record = True
            self.save_best_scores()
        return self.new_record

    def clear_records(self):
        if not self.best_scores:
            self._message("还没有任何纪录", 3000)
            return
        text = "\n".join(
            f"{DIFFICULTY_NAMES.get(tuple(int(n) for n in key.split('x')), key)}: {value} 秒"
            for key, value in sorted(self.best_scores.items()))
        box = QMessageBox(self)
        box.setWindowTitle("最快纪录")
        box.setText(text + "\n\n要清空这些纪录吗？")
        clear_btn = box.addButton("清空", QMessageBox.DestructiveRole)
        box.addButton("关闭", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is clear_btn:
            self.best_scores = {}
            self.save_best_scores()
            self._update_status()
            self._message("纪录已清空", 3000)

    # ---------- 输入 ----------

    def on_left_click(self, row, col):
        self._clear_hint()
        if self.game.status == GameStatus.PAUSED:
            return
        if self.game.cell_state(row, col) == CellState.FLAG:
            # 左键点旗子 = 先撤旗再翻开 (原实现直接忽略点击, 插错旗时只能右键绕两下)
            self.game.clear_flag(row, col)
            self._paint_cell(row, col)
        opened, event = self.game.reveal(row, col)
        self._dispatch(opened, event)

    def on_right_click(self, row, col):
        state = self.game.toggle_mark(row, col)
        self._paint_cell(row, col)
        self._clear_hint()
        self._update_status()
        if state == CellState.FLAG and not self.game.started:
            self._message("点第一格才开始计时, 首击周围 3x3 一定是安全的", 3000)

    def on_chord(self, row, col):
        game = self.game
        if game.status in (GameStatus.WON, GameStatus.LOST, GameStatus.PAUSED):
            return
        if not game.revealed[row][col]:
            return
        opened, event = game.chord(row, col)
        if event == 'blocked':
            value = game.value(row, col)
            if value > 0:
                self._message(f"和弦点击要求周围旗数正好等于 {value}", 2500)
            return
        self._clear_hint()
        self._dispatch(opened, event)

    def toggle_pause(self):
        game = self.game
        if game.is_over:
            self.pause_action.setChecked(False)
            self._message("本局已经结束了", 2500)
            return
        if self.pause_action.isChecked():
            game.status = GameStatus.PAUSED
            self.timer.stop()
            self.grid_widget.setEnabled(False)
            self._message("已暂停 (空格继续)", LONG_MESSAGE_MS)
        else:
            game.status = GameStatus.PLAYING if game.started else GameStatus.READY
            self.grid_widget.setEnabled(True)
            self.statusBar().clearMessage()
            self._hint_timer.stop()
            if game.started:
                self.timer.start()
        self._update_status()

    def _dispatch(self, opened, event):
        """把模型返回的事件翻译成界面变化"""
        if event == 'blocked' or not opened:
            return
        for i, j in opened:
            self._paint_cell(i, j)
        game = self.game

        if event == 'lost':
            self.timer.stop()
            self._paint_lost()
            self._update_status()
            self.show_end_dialog(win=False)
            return
        if event == 'win':
            self.timer.stop()
            self.update_best_record()
            self._update_status()
            self.show_end_dialog(win=True)
            return
        if game.started and not self.timer.isActive():
            self.timer.start()
        self._update_status()

    # ---------- 绘制 ----------

    def _paint_cell(self, r, c):
        """格子外观只在这里决定: 状态 -> 文本 + 样式"""
        game = self.game
        btn = self.buttons[r][c]
        state = game.cell_state(r, c)
        if state == CellState.REVEALED:
            value = game.value(r, c)
            if value > 0:
                btn.setText(str(value))
                btn.setStyleSheet(REVEALED_QSS[value])
            else:
                btn.setText('')
                btn.setStyleSheet(REVEALED_ZERO_QSS)
        else:
            btn.setText(MARK_TEXT.get(state, ''))
            btn.setStyleSheet('')

    def _paint_lost(self):
        """踩雷后: 标出所有雷、踩中的那格, 以及插错的旗"""
        game = self.game
        for r, c in game.mine_cells():
            self.buttons[r][c].setText(MINE_TEXT)
            self.buttons[r][c].setStyleSheet(MINE_QSS)
        for r, c in game.wrong_flags():
            self.buttons[r][c].setText(WRONG_FLAG_TEXT)
            self.buttons[r][c].setStyleSheet(WRONG_FLAG_QSS)
        for r in range(self.rows):
            for c in range(self.cols):
                if game.is_mine(r, c) and game.cell_state(r, c) == CellState.REVEALED:
                    self.buttons[r][c].setStyleSheet(DETONATED_QSS)

    # ---------- 提示 ----------

    def show_hint(self):
        """高亮一个安全格子 (或风险最低的猜测), 返回推理结果供测试"""
        game = self.game
        if game.is_over:
            self._message("本局已经结束, 按 Ctrl+R 重开", 2500)
            return None
        if game.status == GameStatus.PAUSED:
            self._message("暂停中, 按空格继续", 2500)
            return None
        self._clear_hint()
        if not game.started:
            r, c = self.rows // 2, self.cols // 2
            self._highlight(r, c, HINT_SAFE_QSS)
            self._message(f"提示: 首击周围 3x3 一定安全, 建议从第 {r + 1} 行 第 {c + 1} 列开始")
            return ('ready', (r, c), None, None)

        result = self._find_hint()
        if result is None:
            self._message("提示: 当前局面算不出确定结论, 建议凭感觉选一格")
            return None
        kind, cell, prob, note, trace = result
        if kind == 'contradiction':
            # 原实现把矛盾藏在附注里, 玩家插错旗时反而看不到最该看的警告
            self._message("提示: 检测到插旗与局面矛盾, 请先检查旗帜 (右键调整)")
            return result
        r, c = cell
        if kind == 'safe':
            self._highlight(r, c, HINT_SAFE_QSS)
        elif kind == 'mine':
            self._highlight(r, c, HINT_MINE_QSS)
        else:
            self._highlight(r, c, HINT_GUESS_QSS)
        self._show_reasoning(kind, cell, prob, note, trace)
        return result

    def _show_reasoning(self, kind, cell, prob, note, trace):
        """把推理过程用对话框展示出来"""
        r, c = cell
        if kind == 'safe':
            head = f"结论：第 {r + 1} 行 第 {c + 1} 列 确定安全"
        elif kind == 'mine':
            head = f"结论：第 {r + 1} 行 第 {c + 1} 列 确定是雷"
        else:
            head = f"结论：第 {r + 1} 行 第 {c + 1} 列 是雷概率最低（{prob * 100:.0f}%）"

        lines = [head]
        if note:
            lines.append(f"⚠️ {note}")
        if trace:
            lines.append("")
            lines.append("推理步骤：")
            shown = trace[-12:]
            if len(trace) > 12:
                lines.append(f"…（共 {len(trace)} 步，显示最后 12 步）")
            lines.extend(shown)
        else:
            lines.append("")
            lines.append("（由基本规则直接得出）")

        box = QMessageBox(self)
        box.setWindowTitle("推理过程")
        box.setText("\n".join(lines))
        box.setIcon(QMessageBox.Information)
        box.addButton("知道了", QMessageBox.AcceptRole)
        box.exec()

    def _find_hint(self):
        """调用共享求解器, 返回 (kind, (r,c), 概率或 None, 附注或 None, 推理步骤 list)
        kind: 'safe' / 'mine' / 'guess' / 'contradiction'"""
        game = self.game
        rows, cols = self.rows, self.cols
        grid = []
        for i in range(rows):
            line = []
            for j in range(cols):
                if game.revealed[i][j]:
                    line.append(game.value(i, j))
                elif game.marks[i][j] == CellState.FLAG:
                    line.append('F')
                else:
                    line.append('.')   # 问号视作未知
            grid.append(line)
        # 玩家插的旗就是"已确认的雷", 从剩余雷数里扣掉。
        # 求解器现在是纯函数: 它自己推断出的雷会内部记账, 不会再偷偷写回 grid
        # 造成两边对不上账 (老版本正是这样把概率算歪的)。
        trace = []
        result = solver_solve(grid, self.mines - game.flag_count, trace=trace)

        if result['contradiction']:
            return ('contradiction', None, None, "检测到插旗与局面矛盾, 请检查旗帜", trace)

        safe = [cell for cell in result['safe'] if not game.revealed[cell[0]][cell[1]]]
        if safe:
            # 优先选择与数字相邻的安全格 (翻出数字的概率高, 信息量大)
            def adjacent_to_number(cell):
                return any(isinstance(grid[i][j], int)
                           for i, j in solver_neighbors(*cell, rows, cols))
            best = next((cell for cell in safe if adjacent_to_number(cell)), safe[0])
            return ('safe', best, None, None, trace)

        if result['best_guess'] is not None:
            cell, prob = result['best_guess']
            if not game.revealed[cell[0]][cell[1]]:
                return ('guess', cell, prob, None, trace)

        pending = [cell for cell in result['mines']
                   if not game.revealed[cell[0]][cell[1]]
                   and game.marks[cell[0]][cell[1]] != CellState.FLAG]
        if pending:
            return ('mine', pending[0], None, None, trace)
        return None

    def _highlight(self, r, c, qss):
        """高亮前先快照原样式, 到期后原样恢复。

        原实现靠"猜原来的样式应该是什么"来还原, 于是高亮已插旗/已翻开的格子
        会把边框永久留在盘面上。快照 + 还原对任何状态都成立。
        """
        self._clear_hint()
        btn = self.buttons[r][c]
        self.hint_cell = (r, c)
        self._hint_qss_before = btn.styleSheet()
        btn.setStyleSheet(qss)
        self._hint_token += 1
        token = self._hint_token
        QTimer.singleShot(HINT_HIGHLIGHT_MS, lambda: self._clear_hint(token))

    def _clear_hint(self, token=None):
        if token is not None and token != self._hint_token:
            return
        if self.hint_cell is None:
            return
        r, c = self.hint_cell
        self.hint_cell = None
        if 0 <= r < len(self.buttons) and 0 <= c < len(self.buttons[r]):
            self.buttons[r][c].setStyleSheet(self._hint_qss_before or '')
        self._hint_qss_before = None

    # ---------- 结束弹窗 ----------

    def show_end_dialog(self, win):
        if win:
            title = "恭喜"
            text = f"你赢了！用时 {self.game.elapsed} 秒。"
            if self.new_record:
                text += "\n🎉 刷新了该难度最快纪录！"
        else:
            wrong = len(self.game.wrong_flags())
            title = "游戏结束"
            text = "你踩到地雷了！"
            if wrong:
                text += f"\n有 {wrong} 面旗插错了位置 (已用 ❌ 标出)。"
        if self._ask_retry(title, text,
                           QMessageBox.Information if win else QMessageBox.Warning):
            self.restart()

    def _ask_retry(self, title, text, icon):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setIcon(icon)
        restart_btn = box.addButton("重来", QMessageBox.AcceptRole)
        box.addButton("关闭", QMessageBox.RejectRole)
        box.setDefaultButton(restart_btn)   # 回车即重来
        # 自定义按钮的 exec() 返回值是不透明的, 须用 clickedButton() 判断
        box.exec()
        return box.clickedButton() is restart_btn


def create_window(on_close=None):
    win = Minesweeper()
    win.setAttribute(Qt.WA_DeleteOnClose)
    if on_close:
        win.destroyed.connect(on_close)
    return win


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Minesweeper")
    app.setFont(QFont('Microsoft YaHei UI', 10))
    try:
        game = Minesweeper()
    except InvalidConfig as exc:
        # 参数非法时给出人话, 而不是丢一个 traceback (原实现在这种情况下会死循环)
        QMessageBox.critical(None, "无法开局", str(exc))
        return 2
    game.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
