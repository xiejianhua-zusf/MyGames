"""MyGames 游戏中心: 启动主窗口, 点选进入各个小游戏。"""
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QFrame, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget,
)

import minesweeper
import snake
import tetris


# (游戏名称, 说明, 窗口工厂, 按钮主色, 悬停色)
GAMES = (
    ("贪吃蛇", "经典贪吃蛇，吃食物变长，撞墙或撞到自身结束", snake.create_window, "#2e7d32", "#43a047"),
    ("俄罗斯方块", "下落方块拼行消除，支持暂停与键位设置", tetris.create_window, "#1565c0", "#1e88e5"),
    ("扫雷", "推理排雷，内置提示与求解器，支持三种难度", minesweeper.create_window, "#c62828", "#e53935"),
)

CARD_QSS = """
QFrame#gameCard {
    background-color: #fafafa;
    border: 1px solid #e0e0e0;
    border-radius: 10px;
}
"""
DESC_QSS = "color: #666666; font-size: 11px;"


def _button_qss(color, hover):
    return (
        f"QPushButton {{ background-color: {color}; color: white; border: none; "
        f"border-radius: 8px; padding: 12px 16px; font-size: 15px; font-weight: bold; }}"
        f"QPushButton:hover {{ background-color: {hover}; }}"
        f"QPushButton:pressed {{ padding: 13px 15px 11px 17px; }}"
    )


class GameCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MyGames - 小游戏合集")
        self.setFixedSize(390, 460)
        self._active_window = None

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("选择一个小游戏")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(QFont("Microsoft YaHei UI", 17, QFont.Bold))
        layout.addWidget(title)

        for name, desc, factory, color, hover in GAMES:
            card = QFrame()
            card.setObjectName("gameCard")
            card.setStyleSheet(CARD_QSS)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 12, 12, 12)
            card_layout.setSpacing(8)

            btn = QPushButton(name)
            btn.setStyleSheet(_button_qss(color, hover))
            btn.clicked.connect(lambda _=False, f=factory: self.launch(f))

            desc_label = QLabel(desc)
            desc_label.setWordWrap(True)
            desc_label.setAlignment(Qt.AlignCenter)
            desc_label.setStyleSheet(DESC_QSS)

            card_layout.addWidget(btn)
            card_layout.addWidget(desc_label)
            layout.addWidget(card)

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
