"""应用数据文件位置解析

为什么需要这一层:
  * 源码运行时, 存档跟脚本放一起最方便 (绿色免安装)。
  * 用 PyInstaller/Nuitka 打包后, __file__ 指向临时解压目录 (_MEIPASS),
    写在那里的存档会在进程退出后被清掉, 用户会以为"记录总是丢失"。
    因此 frozen 状态必须落到 Windows 的 %APPDATA% 下面。

优先级:
  1. 显式传入的 env_var 环境变量 (便于测试与多开隔离)
  2. 打包运行 -> 用户数据目录
  3. 源码运行 -> 脚本所在目录
  4. 上面的位置不可写 -> 用户数据目录兜底, 写不进去才抛 OSError
"""
import os
import sys
from pathlib import Path

APP_NAME = "MyGames"


def is_frozen():
    """判断当前是否运行在打包产物里"""
    return bool(getattr(sys, "frozen", False))


def user_data_dir(app_name=APP_NAME):
    """用户级数据目录 (Windows: %APPDATA%\\<app_name>, 其他: ~/.local/share/<app_name>)"""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / app_name


def default_data_dir(app_name=APP_NAME, env_var=None):
    """不带副作用地算出应该用哪个数据目录"""
    if env_var:
        override = os.environ.get(env_var)
        if override:
            return Path(override).expanduser()
    if is_frozen():
        return user_data_dir(app_name)
    return Path(__file__).resolve().parent


def resolve_data_file(filename, app_name=APP_NAME, env_var=None, ensure_writable=False):
    """返回存档文件的完整路径。

    ensure_writable=True 时会尝试建目录并做一次真实写入探测,
    不可写则退到用户数据目录; 两处都不可写才抛 OSError。
    """
    candidates = []
    if env_var and os.environ.get(env_var):
        candidates.append(Path(os.environ[env_var]).expanduser())
    candidates.append(user_data_dir(app_name) if is_frozen() else Path(__file__).resolve().parent)
    if not is_frozen():
        candidates.append(user_data_dir(app_name))

    errors = []
    for directory in candidates:
        path = directory / filename
        if not ensure_writable:
            return path
        try:
            directory.mkdir(parents=True, exist_ok=True)
            probe = directory / f".{filename}.write-test"
            probe.write_text("", encoding="utf-8")
            probe.unlink()
            return path
        except OSError as exc:
            errors.append(f"{directory}: {exc}")
    raise OSError("没有可写的数据目录: " + "; ".join(errors))
