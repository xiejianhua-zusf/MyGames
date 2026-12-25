"""MyGames 游戏中心: 启动主窗口, 点选进入各个小游戏。"""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication, QFrame, QLabel, QMainWindow, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

import games
import scores

APP_ICON = Path(__file__).resolve().parent / "app.ico"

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
        if APP_ICON.exists():
            self.setWindowIcon(QIcon(str(APP_ICON)))
        self.setFixedSize(390, 540)
        self._active_window = None
        self._catalog = games.discover_games()
        self._best_labels = []

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("选择一个小游戏")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(QFont("Microsoft YaHei UI", 17, QFont.Bold))
        layout.addWidget(title)

        for module, info in self._catalog:
            card = QFrame()
            card.setObjectName("gameCard")
            card.setStyleSheet(CARD_QSS)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 12, 12, 12)
            card_layout.setSpacing(6)

            btn = QPushButton(info["name"])
            btn.setStyleSheet(_button_qss(info["color"], info["hover"]))
            if info.get("icon"):
                btn.setIcon(QIcon(info["icon"]))
                btn.setIconSize(QSize(28, 28))
            btn.clicked.connect(lambda _=False, f=module.create_window: self.launch(f))

            desc_label = QLabel(info["desc"])
            desc_label.setWordWrap(True)
            desc_label.setAlignment(Qt.AlignCenter)
            desc_label.setStyleSheet(DESC_QSS)

            best_label = QLabel()
            best_label.setWordWrap(True)
            best_label.setAlignment(Qt.AlignCenter)
            best_label.setStyleSheet("color: #2e7d32; font-size: 11px;")
            self._best_labels.append((module.__name__.rsplit(".", 1)[-1], info, best_label))

            card_layout.addWidget(btn)
            card_layout.addWidget(desc_label)
            card_layout.addWidget(best_label)
            layout.addWidget(card)

        self.refresh_scores()

        scores_btn = QPushButton("查看全部最佳成绩")
        scores_btn.setStyleSheet(
            "QPushButton { background-color: #546e7a; color: white; border: none; "
            "border-radius: 8px; padding: 9px; font-size: 13px; }"
            "QPushButton:hover { background-color: #607d8b; }"
        )
        scores_btn.clicked.connect(self.show_scores)
        layout.addWidget(scores_btn)

        layout.addStretch()
        self.setCentralWidget(central)

    def launch(self, factory):
        """隐藏主窗口并打开子游戏; 子窗口关闭后回到主窗口并刷新成绩。"""
        self._active_window = factory(on_close=self._on_game_closed)
        self.hide()
        self._active_window.show()

    def _on_game_closed(self):
        self._active_window = None
        self.refresh_scores()
        self.show()

    def refresh_scores(self):
        """从统一成绩表重新读取并刷新各卡片的最佳成绩标签"""
        all_scores = scores.load_all()
        for key, info, label in self._best_labels:
            fmt = info.get("format_scores", lambda s: str(s) or "暂无")
            label.setText(f"最佳成绩：{fmt(all_scores.get(key, {}))}")

    def show_scores(self):
        """汇总显示所有游戏的最佳成绩"""
        all_scores = scores.load_all()
        lines = []
        for key, info, _ in self._best_labels:
            fmt = info.get("format_scores", lambda s: str(s) or "暂无")
            lines.append(f"【{info['name']}】{fmt(all_scores.get(key, {}))}")
        QMessageBox.information(self, "最佳成绩", "\n\n".join(lines))


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MyGames")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    center = GameCenter()
    center.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
