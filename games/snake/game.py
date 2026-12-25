import sys
import random
from pathlib import Path
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QColor, QFont, QKeyEvent, QIcon

import scores

ICON_FILE = Path(__file__).resolve().parent / "snake_app.ico"


CELL = 20          # pixels per grid cell
COLS = 30          # grid columns
ROWS = 25          # grid rows
SPEED = 120         # timer interval in ms
SPEEDUP = 3         # ms faster per food eaten (min interval 40)


class SnakeGame(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(COLS * CELL, ROWS * CELL)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.reset()

    def reset(self):
        cx, cy = COLS // 2, ROWS // 2
        self.snake = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self.direction = (1, 0)          # moving right
        self.next_direction = (1, 0)
        self.food = self._spawn_food()
        self.score = 0
        self.best = scores.get_best("snake") or 0
        self.new_record = False
        self.game_over = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(SPEED)

    def _spawn_food(self):
        while True:
            pos = (random.randrange(COLS), random.randrange(ROWS))
            if pos not in self.snake:
                return pos

    def _save_record(self):
        """分数创新高时写入统一成绩表"""
        if self.score > self.best:
            self.best = self.score
            self.new_record = True
            scores.update_best("snake", self.score)

    def _end_game(self):
        self.game_over = True
        self.timer.stop()
        self._save_record()
        self.update()

    def tick(self):
        if self.game_over:
            return

        self.direction = self.next_direction
        head = self.snake[0]
        new_head = (head[0] + self.direction[0], head[1] + self.direction[1])

        # wall collision
        if not (0 <= new_head[0] < COLS and 0 <= new_head[1] < ROWS):
            self._end_game()
            return

        # self collision (skip tail, it moves away unless food is eaten)
        if new_head in self.snake[:-1]:
            self._end_game()
            return

        self.snake.insert(0, new_head)

        if new_head == self.food:
            self.score += 1
            self._save_record()
            self.food = self._spawn_food()
            interval = max(40, SPEED - self.score * SPEEDUP)
            self.timer.setInterval(interval)
        else:
            self.snake.pop()

        self.update()

    def keyPressEvent(self, event: QKeyEvent):
        if self.game_over:
            if event.key() == Qt.Key_Space:
                self.reset()
                self.update()
            return

        key = event.key()
        dx, dy = self.direction

        if key in (Qt.Key_W, Qt.Key_Up) and dy != 1:
            self.next_direction = (0, -1)
        elif key in (Qt.Key_S, Qt.Key_Down) and dy != -1:
            self.next_direction = (0, 1)
        elif key in (Qt.Key_A, Qt.Key_Left) and dx != 1:
            self.next_direction = (-1, 0)
        elif key in (Qt.Key_D, Qt.Key_Right) and dx != -1:
            self.next_direction = (1, 0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        # background
        p.fillRect(self.rect(), QColor(30, 30, 30))

        # grid lines
        p.setPen(QColor(45, 45, 45))
        for x in range(0, COLS * CELL, CELL):
            p.drawLine(x, 0, x, ROWS * CELL)
        for y in range(0, ROWS * CELL, CELL):
            p.drawLine(0, y, COLS * CELL, y)

        # food
        fx, fy = self.food
        p.fillRect(fx * CELL + 2, fy * CELL + 2, CELL - 4, CELL - 4, QColor(220, 50, 50))

        # snake
        for i, (sx, sy) in enumerate(self.snake):
            if i == 0:
                p.fillRect(sx * CELL + 1, sy * CELL + 1, CELL - 2, CELL - 2,
                           QColor(100, 200, 100))
            else:
                p.fillRect(sx * CELL + 2, sy * CELL + 2, CELL - 4, CELL - 4,
                           QColor(60, 160, 60))

        # score & best
        p.setPen(QColor(200, 200, 200))
        p.setFont(QFont("Consolas", 12))
        p.drawText(8, 18, f"分数: {self.score}    最高分: {self.best}")

        # game over overlay
        if self.game_over:
            overlay = QColor(0, 0, 0, 160)
            p.fillRect(self.rect(), overlay)
            p.setPen(QColor(255, 255, 255))
            p.setFont(QFont("Consolas", 26, QFont.Bold))
            text = f"游戏结束\n分数: {self.score}"
            if self.new_record:
                text += "\n🎉 新纪录！"
            p.drawText(self.rect(), Qt.AlignCenter, text)
            p.setFont(QFont("Consolas", 14))
            p.drawText(self.rect().adjusted(0, 80, 0, 0), Qt.AlignHCenter,
                       "按空格键重新开始")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("贪吃蛇")
        if ICON_FILE.exists():
            self.setWindowIcon(QIcon(str(ICON_FILE)))
        self.setFixedSize(COLS * CELL + 2, ROWS * CELL + 2)
        self.game = SnakeGame()
        self.setCentralWidget(self.game)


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
