"""统一最佳成绩管理: 所有小游戏共用一个 best_scores.json。

文件结构按游戏名命名空间隔离, 便于扩充新游戏:
{
    "snake": {"best": 42},
    "tetris": {"best": 19113},
    "minesweeper": {"9x9x10": 11, "16x16x40": 139, "16x30x99": 661}
}

读取带 schema 校验: 损坏或非正整数的成绩会被丢弃, 不会让游戏崩溃。
写入用临时文件 + replace 原子替换, 避免中途打断留下半截 JSON。
"""
import json

from paths import resolve_data_file

BEST_FILE = resolve_data_file("best_scores.json", env_var="MYGAMES_DATA_DIR")


def _is_valid_entry(key, value):
    return (isinstance(key, str) and isinstance(value, int)
            and not isinstance(value, bool) and value > 0)


def load_all(path=None):
    """读取完整成绩表, 返回 {game: {key: int}}; 损坏数据被丢弃。

    同时兼容旧版结构: 顶层直接是扫雷难度键的扁平字典, 或单独的 tetris_data.json,
    读取时归入对应命名空间, 让老玩家纪录不丢。
    """
    path = path or BEST_FILE
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}

    clean = {}
    legacy_scores = {}
    for key, value in raw.items():
        if isinstance(value, dict):
            valid = {k: v for k, v in value.items() if _is_valid_entry(k, v)}
            if valid:
                clean[key] = valid
        elif _is_valid_entry(key, value):
            legacy_scores[key] = value
    if legacy_scores:
        clean.setdefault("minesweeper", {}).update(legacy_scores)

    tetris_legacy = path.with_name("tetris_data.json")
    if tetris_legacy.exists():
        try:
            old = json.loads(tetris_legacy.read_text(encoding="utf-8"))
            high = old.get("high_score") if isinstance(old, dict) else None
            if isinstance(high, int) and not isinstance(high, bool) and high > 0:
                clean.setdefault("tetris", {}).setdefault("best", high)
        except (OSError, json.JSONDecodeError):
            pass
    return clean


def save_all(data, path=None):
    """原子写入完整成绩表, 返回是否成功"""
    path = path or BEST_FILE
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def get_game_scores(game, key_validator=None, path=None):
    """返回某游戏的成绩字典, 可选按 key_validator 过滤"""
    scores = load_all(path).get(game, {})
    if key_validator:
        return {k: v for k, v in scores.items() if key_validator(k)}
    return scores


def load_game_section(game, key_validator=None, path=None):
    """返回 (某游戏成绩字典, 是否丢弃了损坏数据)。

    供需要区分"空纪录"和"存档损坏"的游戏使用; 兼容旧版扁平结构。
    """
    path = path or BEST_FILE
    if not path.exists():
        return {}, False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}, True
    if not isinstance(raw, dict):
        return {}, True

    section = raw.get(game)
    if section is None:
        # 旧版扁平结构: 顶层直接是扫雷难度键
        flat = {k: v for k, v in raw.items() if not isinstance(v, dict)}
        if game == "minesweeper" and flat:
            section = flat
        else:
            return {}, False
    if not isinstance(section, dict):
        return {}, True

    clean, broken = {}, False
    for key, value in section.items():
        if _is_valid_entry(key, value) and (key_validator is None or key_validator(key)):
            clean[key] = value
        else:
            broken = True
    return clean, broken


def get_best(game, key="best", path=None):
    """返回某游戏某项纪录, 没有则 None"""
    return load_all(path).get(game, {}).get(key)


def update_best(game, value, key="best", lower_is_better=False, path=None):
    """更新纪录, 返回是否刷新了纪录"""
    all_data = load_all(path)
    bucket = all_data.setdefault(game, {})
    current = bucket.get(key)
    improved = current is None or (value < current if lower_is_better else value > current)
    if improved:
        bucket[key] = value
        save_all(all_data, path)
    return improved


def set_game_scores(game, game_scores, path=None):
    """整体替换某游戏的成绩字典后原子写入"""
    all_data = load_all(path)
    if game_scores:
        all_data[game] = game_scores
    else:
        all_data.pop(game, None)
    return save_all(all_data, path)


def clear_game(game, path=None):
    """清空某游戏的全部纪录"""
    all_data = load_all(path)
    if game in all_data:
        del all_data[game]
        save_all(all_data, path)
