"""贪吃蛇小游戏。"""
from .game import create_window

GAME_INFO = {
    "name": "贪吃蛇",
    "desc": "经典贪吃蛇，吃食物变长，撞墙或撞到自身结束",
    "color": "#2e7d32",
    "hover": "#43a047",
    "format_scores": lambda scores: f"最高分: {scores.get('best', '暂无')}",
}

__all__ = ["create_window", "GAME_INFO"]
