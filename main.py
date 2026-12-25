"""MyGames 游戏中心: 启动主窗口, 点选进入各个小游戏。"""
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget,
)

import snake
import tetris
from minesweeper import Minesweeper


def _create_minesweeper(on_close=None):
    """扫雷没有 create_window, 这里补齐与其他模块一致的窗口约定。"""
    win = Minesweeper()
    win.setAttribute(Qt.WA_DeleteOnClose)
    if on_close:
        win.destroyed.connect(on_close)
    return win


GAMES = (
    ("贪吃蛇", "经典贪吃蛇，吃食物变长，撞墙或撞到自身结束", snake.create_window),
    ("俄罗斯方块", "下落方块拼行消除，支持暂停与键位设置", tetris.create_window),
    ("扫雷", "推理排雷，内置提示与求解器，支持三种难度", _create_minesweeper),
)


class GameCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MyGames - 小游戏合集")
        self.setFixedSize(360, 320)
        self._active_window = None

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        title = QLabel("选择一个小游戏")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(QFont("Microsoft YaHei UI", 16, QFont.Bold))
        layout.addWidget(title)

        for name, desc, factory in GAMES:
            btn = QPushButton(f"{name}\n{desc}")
            btn.setMinimumHeight(64)
            btn.clicked.connect(lambda _=False, f=factory: self.launch(f))
            layout.addWidget(btn)

        layout.addStretch()
        self.setCentralWidget(central)

    def launch(self, factory):
        """隐藏主窗口并打开子游戏; 子窗口关闭后回到主窗口。"""
        self._active_window = factory(on_close=self._on_game_closed)
        self.hide()
        self._active_window.show()

    def _on_game_closed(self):
        self._active_window = None
        self.show()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MyGames")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    center = GameCenter()
    center.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
