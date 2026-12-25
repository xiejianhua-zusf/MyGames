"""俄罗斯方块小游戏。"""
from .game import create_window

GAME_INFO = {
    "name": "俄罗斯方块",
    "desc": "下落方块拼行消除，支持暂停与键位设置",
    "color": "#1565c0",
    "hover": "#1e88e5",
    "format_scores": lambda scores: f"最高分: {scores.get('best', '暂无')}",
}

__all__ = ["create_window", "GAME_INFO"]
