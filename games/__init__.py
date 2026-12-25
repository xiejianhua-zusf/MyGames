"""小游戏包: 自动发现所有游戏子包。

每个游戏子包只需导出:
    GAME_INFO        -- 含 name / desc / color / hover / format_scores 的字典
    create_window()  -- 接受可选 on_close 回调, 返回游戏主窗口

新增游戏时在 games/ 下建一个子包提供这两项即可, 无需改动 main.py。
"""
import importlib
import pkgutil
from pathlib import Path


def discover_games():
    """发现所有游戏子包, 返回 [(module, GAME_INFO), ...] (按包名排序)

    每个子包可选放一个 <包名>_app.ico 作为图标; 存在时自动写入 GAME_INFO["icon"]。
    """
    found = []
    for item in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if not item.ispkg:
            continue
        module = importlib.import_module(f"{__name__}.{item.name}")
        info = getattr(module, "GAME_INFO", None)
        factory = getattr(module, "create_window", None)
        if isinstance(info, dict) and callable(factory):
            icon = Path(module.__file__).resolve().parent / f"{item.name}_app.ico"
            if icon.exists():
                info.setdefault("icon", str(icon))
            found.append((module, info))
    return found


__all__ = ["discover_games"]
