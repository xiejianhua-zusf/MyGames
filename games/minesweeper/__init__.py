"""扫雷小游戏。"""
from .game import create_window

GAME_INFO = {
    "name": "扫雷",
    "desc": "推理排雷，内置提示与求解器，支持三种难度",
    "color": "#c62828",
    "hover": "#e53935",
    "format_scores": lambda scores: (
        "  ".join(f"{k}: {v} 秒" for k, v in sorted(
            scores.items(), key=lambda kv: tuple(int(n) for n in kv[0].split("x"))
            if len(kv[0].split("x")) == 3 else (999, 999, 999)))
        or "暂无"
    ),
}

__all__ = ["create_window", "GAME_INFO"]
