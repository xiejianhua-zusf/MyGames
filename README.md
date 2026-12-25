# MyGames —— PySide6 桌面小游戏合集

基于 PySide6 的桌面小游戏合集，包含游戏中心与三个小游戏：贪吃蛇、俄罗斯方块、扫雷，另附一个扫雷截图分析器。所有游戏共用一份 `best_scores.json` 保存最佳成绩，并可在游戏中心或游戏内查看。

## 快速开始

环境要求：Python 3.10+ 与 PySide6。仓库不含虚拟环境，首次运行前安装依赖：

```bash
pip install PySide6
```

从项目根目录启动游戏中心：

```bash
python main.py
```

在游戏中心点选卡片进入对应小游戏；关闭子窗口后自动回到游戏中心。也可单独运行某个游戏或工具：

```bash
python -m games.snake                          # 贪吃蛇
python -m games.tetris                         # 俄罗斯方块
python -m games.minesweeper                    # 扫雷
python -m games.minesweeper.analyzer <截图路径> # 扫雷截图分析
```

## 目录结构

```
MyGames/
├── main.py              # 游戏中心入口：卡片式菜单、查看最佳成绩
├── app.ico              # 游戏中心图标
├── scores.py            # 公共：统一最佳成绩读写（原子写 + schema 校验）
├── paths.py             # 公共：存档目录解析（源码 / 打包运行）
├── games/               # 小游戏包，自动发现子包
│   ├── snake/           # 贪吃蛇：__init__.py（元信息）、game.py、snake_app.ico
│   ├── tetris/          # 俄罗斯方块：__init__.py、game.py、tetris_app.ico
│   └── minesweeper/     # 扫雷：__init__.py、game.py、models.py、
│                        #       solver.py、theme.py、analyzer.py、minesweeper_app.ico
├── tests/               # 单元测试与界面回归测试
├── pyproject.toml
└── .gitignore
```

`main.py`、`scores.py`、`paths.py` 为公共文件，放在根目录；每个小游戏独占一个子目录，相关源码与资源聚合在一起。

### 统一最佳成绩

所有游戏的最佳成绩保存在同一份 `best_scores.json`，按游戏名分区，便于扩展：

```json
{
  "snake": {"best": 42},
  "tetris": {"best": 19113},
  "minesweeper": {"9x9x10": 11, "16x16x40": 139, "16x30x99": 661}
}
```

* 公共模块 `scores.py` 提供 `load_all` / `get_best` / `update_best` / `set_game_scores` / `clear_game` 等接口，写入采用"临时文件 + 原子替换"，读取带 schema 校验，损坏数据会被丢弃而不崩溃。
* 贪吃蛇、俄罗斯方块记录最高分；扫雷按难度记录最快用时（越短越好）。各游戏窗口内显示自己的最佳成绩，游戏中心也可点击「查看全部最佳成绩」汇总查看。
* 兼容旧版存档：旧 `best_scores.json` 的扁平扫雷纪录与 `tetris_data.json` 会在读取时自动归入对应分区，老玩家纪录不丢。

### 扩展新游戏

`games/__init__.py` 的 `discover_games()` 会自动扫描 `games/` 下的子包。新增游戏只需：

1. 在 `games/` 下新建子包，例如 `games/flashcards/`；
2. 在 `__init__.py` 导出 `GAME_INFO` 与 `create_window`：

```python
import scores

def create_window(on_close=None):
    # 构造游戏主窗口，设置 WA_DeleteOnClose，连接 destroyed -> on_close
    ...

GAME_INFO = {
    "name": "新游戏",
    "desc": "一句话玩法说明",
    "color": "#2e7d32",
    "hover": "#43a047",
    "format_scores": lambda s: f"最高分: {s.get('best', '暂无')}",
}
```

3. 游戏结束时使用 `scores.update_best("flashcards", score)` 保存成绩。
4. 可选在子包内放一个 `flashcards_app.ico`，会自动作为游戏中心卡片图标和游戏窗口图标。

无需改动 `main.py`，新游戏会自动出现在游戏中心并纳入成绩汇总（`GAME_INFO` 的键为 `games` 子包名，与成绩分区名保持一致）。

## 玩法

### 贪吃蛇

方向键或 `W/A/S/D` 控制移动，吃食物变长并加速；撞墙或撞到自身结束，按 `空格` 重新开始。吃食物时刷新最高分并保存。

### 俄罗斯方块

`← →` 移动、`↑` 旋转、`↓` 加速下落、`Space` 直落、`P` 暂停、`Enter` 重开；右侧可选 1–5 级并预览下一个方块。游戏结束刷新最高分并保存。

### 扫雷

按"规则 / 推理 / 配色 / 界面"分层，核心逻辑都能脱离 Qt 单独测试：

* 左键翻开；右键循环 无 → 🚩 → ❓ → 无
* 左键点已插旗的格子 = 先撤旗再翻开（插错旗时不用绕两下右键）
* 在数字格上**双击**或**左右键同按** = 和弦展开（要求周围旗数正好等于该数字）
* `H` 提示：优先给确定安全的格子，其次给"确定是雷"的格子，都没有才给风险最低的猜测
* `Ctrl+R` 重开当前难度，`空格` 暂停（暂停时棋盘与计时一起冻结），`Ctrl+Q` 退出
* 底部按钮显示状态：🙂 进行中 / 😴 暂停 / 😎 胜利 / 😵 失败
* 踩雷后会标出所有雷、踩中的那格，以及**插错的旗**（❌）
* 菜单「查看/清空最快纪录」可查看并管理各难度纪录

关键约定：

* `solver.solve()` **不修改**传入的棋盘，新推断出的雷通过 `known_mines` 内部记账，调用方只需按自己的旗数传 `mines_left`。
* 求解器的 `safe` / `mines` 是**确定结论**；`probs` 只保证对它实际算过的格子精确（约束传播就能定案时会提前返回，此时 `probs` 为空）。
* 界面的格子外观只在 `_paint_cell()` 里决定；提示高亮用"快照 + 还原"，不会留下残影。

### 扫雷截图分析器

```bash
python -m games.minesweeper.analyzer <截图路径>
```

从截图识别棋盘（棋盘字符：`0-8` 已翻开数字、`.` 未翻开、`F` 插旗），支持初级 `9x9/10`、中级 `16x16/40`、高级 `16x30/99` 三种规格，再调用求解器给出安全/雷位建议。配色与 `minesweeper/game.py` 共用 `minesweeper/theme.py`。

## 存档

成绩与游戏数据默认放在脚本同目录的 `best_scores.json`；用 PyInstaller/Nuitka 打包后，`__file__` 会指向临时解压目录，此时 `paths.py` 会自动改写到用户数据目录（Windows 为 `%APPDATA%\MyGames`），避免"记录总是丢失"。若默认位置不可写，也会退到用户数据目录兜底。

可用环境变量覆盖存档目录（便于多开或测试）：

```powershell
set MYGAMES_DATA_DIR=D:\some\dir     # Windows CMD
```

存档文件、虚拟环境、本地截图等均已列入 `.gitignore`，不会提交到仓库。

## 测试

测试零第三方依赖，用标准库 `unittest`，并在无显示器环境下通过 `QT_QPA_PLATFORM=offscreen` 运行：

```bash
python -m unittest discover -s tests -t .
```

* `tests/test_solver.py` —— 用**穷举所有布雷方案**的真值校对求解器概率；另有"结论必须正确"的随机属性测试（判为安全的格子绝不能是雷，反之亦然）
* `tests/test_gui.py` —— 界面回归测试，覆盖提示残留、状态栏冲突、存档损坏、退化参数、错旗标记、暂停、和弦等曾经实测过的缺陷

测试期间会通过 `MYGAMES_DATA_DIR` 把存档隔离到 `.test-data/`，不会污染真实纪录。
