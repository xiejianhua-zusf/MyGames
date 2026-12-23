import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QVBoxLayout, QWidget)

from paths import resolve_data_file

BASE_DIR = Path(__file__).resolve().parent
# 存档走 paths 解析: 源码运行时仍在脚本旁边, 打包后落到 %APPDATA% 避免记录丢失
DATA_FILE = resolve_data_file("tetris_data.json", env_var="MYGAMES_DATA_DIR")
ICON_FILE = BASE_DIR / "tetris_app.ico"

BOARD_W = 10
BOARD_H = 20
CELL = 28

SHAPES = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)],
    "O": [(1, 0), (2, 0), (1, 1), (2, 1)],
    "T": [(1, 0), (0, 1), (1, 1), (2, 1)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1)],
    "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}

COLORS = {
    "I": QColor("#00BCD4"),
    "O": QColor("#FFEB3B"),
    "T": QColor("#9C27B0"),
    "S": QColor("#4CAF50"),
    "Z": QColor("#F44336"),
    "J": QColor("#3F51B5"),
    "L": QColor("#FF9800"),
}

LEVEL_SPEED = {1: 800, 2: 650, 3: 500, 4: 350, 5: 200}

DEFAULT_KEYMAP = {
    "left": int(Qt.Key.Key_Left),
    "right": int(Qt.Key.Key_Right),
    "rotate": int(Qt.Key.Key_Up),
    "soft_drop": int(Qt.Key.Key_Down),
    "hard_drop": int(Qt.Key.Key_Space),
    "pause": int(Qt.Key.Key_P),
    "restart": int(Qt.Key.Key_Return),
}


@dataclass
class Piece:
    kind: str
    blocks: list[QPoint]
    x: int = 3
    y: int = 0

    @staticmethod
    def create(kind: str) -> "Piece":
        return Piece(kind=kind, blocks=[QPoint(x, y) for x, y in SHAPES[kind]])

    def rotated(self) -> list[QPoint]:
        if self.kind == "O":
            return [QPoint(p.x(), p.y()) for p in self.blocks]
        return [QPoint(3 - p.y(), p.x()) for p in self.blocks]


class TetrisBoard(QFrame):
    def __init__(self, status_changed, next_changed, score_changed, game_over_cb, restart_cb):
        super().__init__()
        self.status_changed = status_changed
        self.next_changed = next_changed
        self.score_changed = score_changed
        self.game_over_cb = game_over_cb
        self.restart_cb = restart_cb

        self.setFixedSize(BOARD_W * CELL, BOARD_H * CELL)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet("background:#10131a;border:2px solid #2f3747;border-radius:10px;")

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

        self.keymap = DEFAULT_KEYMAP.copy()

        self.level = 1
        self.running = False
        self.score = 0
        self.lines = 0
        self.board = [[None for _ in range(BOARD_W)] for _ in range(BOARD_H)]
        self.current = None
        self.next_piece = Piece.create(random.choice(list(SHAPES.keys())))

    def start(self, level: int):
        self.level = level
        self.running = True
        self.score = 0
        self.lines = 0
        self.board = [[None for _ in range(BOARD_W)] for _ in range(BOARD_H)]
        self.current = None
        self.next_piece = Piece.create(random.choice(list(SHAPES.keys())))
        self.spawn_piece()
        self.timer.start(LEVEL_SPEED[self.level])
        self.update_status()
        self.score_changed(self.score, self.lines)
        self.setFocus()

    def pause_or_resume(self):
        if not self.running:
            return
        if self.timer.isActive():
            self.timer.stop()
            self.status_changed("已暂停")
        else:
            self.timer.start(LEVEL_SPEED[self.level])
            self.update_status()

    def spawn_piece(self):
        self.current = self.next_piece
        self.current.x = 3
        self.current.y = 0
        self.next_piece = Piece.create(random.choice(list(SHAPES.keys())))
        self.next_changed(self.next_piece.kind)
        if not self.valid(self.current.blocks, self.current.x, self.current.y):
            self.game_over()

    def game_over(self):
        self.running = False
        self.timer.stop()
        self.status_changed(f"游戏结束 | 分数 {self.score} | 消行 {self.lines}")
        self.game_over_cb(self.score)

    def update_status(self):
        self.status_changed(f"进行中 | 等级 {self.level} | 分数 {self.score} | 消行 {self.lines}")

    def tick(self):
        if not self.running:
            return
        if not self.try_move(0, 1):
            self.lock_piece()
            self.clear_lines()
            self.spawn_piece()
        self.update()

    def keyPressEvent(self, event):
        key = int(event.key())
        if not self.running and key != self.keymap["restart"]:
            return

        if key == self.keymap["left"]:
            self.try_move(-1, 0)
        elif key == self.keymap["right"]:
            self.try_move(1, 0)
        elif key == self.keymap["soft_drop"]:
            if self.try_move(0, 1):
                self.score += 1
        elif key == self.keymap["rotate"]:
            self.try_rotate()
        elif key == self.keymap["hard_drop"]:
            while self.try_move(0, 1):
                self.score += 2
            self.tick()
        elif key == self.keymap["pause"]:
            self.pause_or_resume()
        elif key == self.keymap["restart"]:
            self.restart_cb()

        self.score_changed(self.score, self.lines)
        self.update_status()
        self.update()

    def try_rotate(self):
        if not self.current:
            return False
        rotated = self.current.rotated()
        if self.valid(rotated, self.current.x, self.current.y):
            self.current.blocks = rotated
            return True
        return False

    def try_move(self, dx: int, dy: int):
        if not self.current:
            return False
        nx, ny = self.current.x + dx, self.current.y + dy
        if self.valid(self.current.blocks, nx, ny):
            self.current.x, self.current.y = nx, ny
            return True
        return False

    def valid(self, blocks: list[QPoint], x: int, y: int) -> bool:
        for p in blocks:
            bx = x + p.x()
            by = y + p.y()
            if bx < 0 or bx >= BOARD_W or by < 0 or by >= BOARD_H:
                return False
            if self.board[by][bx] is not None:
                return False
        return True

    def lock_piece(self):
        for p in self.current.blocks:
            bx = self.current.x + p.x()
            by = self.current.y + p.y()
            if 0 <= by < BOARD_H and 0 <= bx < BOARD_W:
                self.board[by][bx] = self.current.kind

    def clear_lines(self):
        new_board = [row for row in self.board if any(c is None for c in row)]
        removed = BOARD_H - len(new_board)
        for _ in range(removed):
            new_board.insert(0, [None for _ in range(BOARD_W)])
        self.board = new_board

        if removed:
            self.lines += removed
            self.score += [0, 100, 250, 450, 700][removed] * self.level
            self.score_changed(self.score, self.lines)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(QColor("#1d2230"))
        pen.setWidth(1)
        painter.setPen(pen)
        for x in range(BOARD_W + 1):
            painter.drawLine(x * CELL, 0, x * CELL, BOARD_H * CELL)
        for y in range(BOARD_H + 1):
            painter.drawLine(0, y * CELL, BOARD_W * CELL, y * CELL)

        for y in range(BOARD_H):
            for x in range(BOARD_W):
                kind = self.board[y][x]
                if kind:
                    self.draw_cell(painter, x, y, COLORS[kind])

        if self.current:
            color = COLORS[self.current.kind]
            for p in self.current.blocks:
                self.draw_cell(painter, self.current.x + p.x(), self.current.y + p.y(), color)

    def draw_cell(self, painter: QPainter, x: int, y: int, color: QColor):
        rect = QRect(x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2)
        painter.fillRect(rect, color)
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawRect(rect)


class NextPieceView(QFrame):
    def __init__(self):
        super().__init__()
        self.kind = "I"
        self.setFixedSize(135, 75)
        self.setStyleSheet("background:#161b25;border:1px solid #2f3747;border-radius:10px;")

    def set_kind(self, kind: str):
        self.kind = kind
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        blocks = SHAPES[self.kind]
        color = COLORS[self.kind]
        size = 24
        ox, oy = 20, 24
        for x, y in blocks:
            rect = QRect(ox + x * size, oy + y * size, size - 2, size - 2)
            painter.fillRect(rect, color)
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.drawRect(rect)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("俄罗斯方块")
        self.setFixedSize(530, 570)

        ensure_icon_file(ICON_FILE)
        if ICON_FILE.exists():
            self.setWindowIcon(QIcon(str(ICON_FILE)))

        self.data = self.load_data()
        self.high_score = int(self.data.get("high_score", 0))

        root = QWidget()
        root.setStyleSheet("background:#0d1117;")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(5, 5, 5, 5)
        outer.setSpacing(8)

        self.board = TetrisBoard(
            self.set_status,
            self.update_next,
            self.update_score,
            self.on_game_over,
            self.restart_game,
        )
        outer.addWidget(self.board, 0, Qt.AlignmentFlag.AlignTop)

        side = QFrame()
        side.setFixedSize(220, BOARD_H * CELL)
        side.setStyleSheet("background:#161b25;border:none;")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(5, 5, 5, 5)
        side_layout.setSpacing(0)

        self.status_label = QLabel("准备开始")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color:#9aa8c7;")

        self.score_label = QLabel("分数: 0")
        self.score_label.setStyleSheet("color:#c9d3e6;")

        self.best_label = QLabel(f"最高分: {self.high_score}")
        self.best_label.setStyleSheet("color:#ffd166;")

        self.level_combo = QComboBox()
        self.level_combo.addItems(["1", "2", "3", "4", "5"])
        self.level_combo.setStyleSheet("padding:5px;background:#1a2030;color:#e8edf7;")
        level_layout = QHBoxLayout()
        self.level_label = QLabel("级别选择:")
        self.level_label.setStyleSheet("color:#e8edf7;")
        level_layout.addWidget(self.level_label)
        level_layout.addWidget(self.level_combo)

        start_btn = QPushButton("开始")
        start_btn.clicked.connect(self.restart_game)
        start_btn.setStyleSheet("padding:8px;background:#2d7ff9;color:white;border-radius:8px;")

        self.next_view = NextPieceView()

        control_hint = QLabel("← → 移动  ↑ 旋转  ↓ 下落\nSpace 直落  P 暂停  Enter 重开")
        control_hint.setWordWrap(True)
        control_hint.setStyleSheet("color:#8d9bb8;line-height:1.45;")

        copyright_lable = QLabel('开发者：xiejianhua 2026/03')
        copyright_lable.setStyleSheet("color:#8d9bb8;line-height:1.45;")

        side_layout.addStretch(1)
        side_layout.addWidget(self.status_label)
        side_layout.addStretch(1)
        side_layout.addWidget(self.score_label)
        side_layout.addStretch(1)
        side_layout.addWidget(self.best_label)
        side_layout.addStretch(1)
        side_layout.addLayout(level_layout)
        side_layout.addStretch(1)
        side_layout.addWidget(start_btn)
        side_layout.addStretch(1)
        side_layout.addWidget(self.next_view, 0, Qt.AlignmentFlag.AlignHCenter)
        side_layout.addStretch(1)
        side_layout.addWidget(control_hint)
        side_layout.addStretch(1)
        side_layout.addWidget(copyright_lable)
        side_layout.addStretch(1)

        outer.addWidget(side, 0, Qt.AlignmentFlag.AlignTop)

        self.restart_game()

    def set_status(self, text: str):
        self.status_label.setText(text)

    def update_score(self, score: int, lines: int):
        self.score_label.setText(f"分数: {score} | 消行: {lines}")

    def update_next(self, kind: str):
        self.next_view.set_kind(kind)

    def on_game_over(self, score: int):
        if score > self.high_score:
            self.high_score = score
            self.best_label.setText(f"最高分: {self.high_score}")
            self.save_data()

    def restart_game(self):
        level = int(self.level_combo.currentText())
        self.board.start(level)

    def load_data(self):
        if not DATA_FILE.exists():
            return {"high_score": 0}
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {"high_score": 0}
        except (json.JSONDecodeError, OSError):
            return {"high_score": 0}

    def save_data(self):
        payload = {
            "high_score": self.high_score,
        }
        DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_icon_file(path: Path):
    if path.exists():
        return

    pix = QPixmap(256, 256)
    pix.fill(QColor("#0d1117"))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2d7ff9"))
    painter.drawRoundedRect(24, 24, 208, 208, 40, 40)

    blocks = [
        (70, 70, "#FFEB3B"),
        (110, 70, "#FF9800"),
        (150, 70, "#4CAF50"),
        (110, 110, "#00BCD4"),
        (150, 110, "#9C27B0"),
        (70, 150, "#F44336"),
        (110, 150, "#3F51B5"),
    ]
    for x, y, c in blocks:
        painter.setBrush(QColor(c))
        painter.drawRoundedRect(x, y, 34, 34, 8, 8)

    painter.end()
    pix.save(str(path), "ICO")


def create_window(on_close=None):
    win = MainWindow()
    win.setAttribute(Qt.WA_DeleteOnClose)
    if on_close:
        win.destroyed.connect(on_close)
    return win


def main():
    app = QApplication(sys.argv)
    win = create_window()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
