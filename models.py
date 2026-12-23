"""扫雷游戏状态 (纯逻辑, 不依赖 Qt)

抽出这一层的原因: 状态原本是 board / revealed / marks / buttons 四个平行二维表,
靠 new_game 手工重建保持一致, 于是"提示高亮残留""棋数对不上账"这类问题
只能在跑起来之后才发现。这里让规则可以被单元测试直接验证。

格子表示:
  board[r][c]: -1 = 雷, 0..8 = 周围雷数; 未翻开时也存真值 (UI 不显示而已)
  revealed:    已翻开的格子
  marks[r][c]: CellState.NONE / FLAG / QUESTION
"""
import random
from enum import IntEnum

from minesweeper_solver import neighbors

DIFFICULTIES = {
    'beginner': (9, 9, 10),
    'intermediate': (16, 16, 40),
    'expert': (16, 30, 99),
}


class InvalidConfig(ValueError):
    """棋盘尺寸/雷数不合法 (例如 1x1 要放 2 颗雷), 而不是静默地死循环"""


class GameStatus(IntEnum):
    READY = 0     # 还没落子, 计时未开始
    PLAYING = 1
    WON = 2
    LOST = 3
    PAUSED = 4


class CellState(IntEnum):
    HIDDEN = 0
    REVEALED = 1
    FLAG = 2      # 玩家确定是雷
    QUESTION = 3  # 玩家存疑


# 右键循环: 无 -> 旗 -> 问号 -> 无
# 必须显式列出: 不能拿枚举值加一取模 —— REVEALED(1) 夹在中间, 加一会撞上它,
# 结果是"点右键毫无反应"。
MARK_CYCLE = {
    CellState.HIDDEN: CellState.FLAG,
    CellState.FLAG: CellState.QUESTION,
    CellState.QUESTION: CellState.HIDDEN,
}


class GameState:
    """一局扫雷的全部状态与规则"""

    def __init__(self, rows=9, cols=9, mines=10, seed=None):
        if rows < 1 or cols < 1:
            raise InvalidConfig(f"棋盘尺寸非法: {rows}x{cols}")
        if mines < 0:
            raise InvalidConfig(f"雷数不能为负: {mines}")
        if mines > rows * cols:
            raise InvalidConfig(f"{rows}x{cols} 棋盘放不下 {mines} 颗雷")
        self.rows = rows
        self.cols = cols
        self.mines = mines
        self.status = GameStatus.READY
        self.elapsed = 0
        self._rng = random.Random(seed)
        self._started = False          # 是否已经落子 (决定计时是否开始)
        self.board = [[0] * cols for _ in range(rows)]
        self.revealed = [[False] * cols for _ in range(rows)]
        self.marks = [[CellState.HIDDEN] * cols for _ in range(rows)]
        self._mine_count = 0
        self._flag_count = 0

    # ---------- 查询 ----------

    @property
    def size(self):
        return self.rows, self.cols

    @property
    def is_over(self):
        return self.status in (GameStatus.WON, GameStatus.LOST)

    @property
    def started(self):
        return self._started

    @property
    def flag_count(self):
        """增量维护, 避免每次刷新都全盘扫描 (状态栏每秒刷新一次)"""
        return self._flag_count

    def remaining_mines(self):
        """剩余待标记雷数, 负数按 0 显示 (多插旗时不显示荒谬的负值)"""
        return max(0, self.mines - self._flag_count)

    def cell_state(self, r, c):
        if self.revealed[r][c]:
            return CellState.REVEALED
        return self.marks[r][c]

    def is_mine(self, r, c):
        return self.board[r][c] == -1

    def value(self, r, c):
        return self.board[r][c]

    def mine_cells(self):
        return [(r, c) for r in range(self.rows) for c in range(self.cols)
                if self.board[r][c] == -1]

    def wrong_flags(self):
        """插错的旗: 结束时要给玩家标出来"""
        return [(r, c) for r in range(self.rows) for c in range(self.cols)
                if self.marks[r][c] == CellState.FLAG and self.board[r][c] != -1]

    def solved(self):
        """除雷以外的格子是否都已翻开"""
        for r in range(self.rows):
            for c in range(self.cols):
                if self.board[r][c] != -1 and not self.revealed[r][c]:
                    return False
        return True

    def hidden_cells(self):
        return [(r, c) for r in range(self.rows) for c in range(self.cols)
                if not self.revealed[r][c]]

    # ---------- 落子与布雷 ----------

    def place_mines(self, first_row, first_col, safe_radius=1):
        """首击保护: 以首击格为中心保留 (2*safe_radius+1)^2 的安全区。

        原实现用 while + randint 重摇, 当可用格不足时永不返回 (死循环);
        这里改为无放回抽样, 并把"不可能"显式变成 InvalidConfig。
        """
        forbidden = {(i, j)
                     for i in range(max(0, first_row - safe_radius),
                                    min(self.rows, first_row + safe_radius + 1))
                     for j in range(max(0, first_col - safe_radius),
                                    min(self.cols, first_col + safe_radius + 1))}
        candidates = [(i, j) for i in range(self.rows) for j in range(self.cols)
                      if (i, j) not in forbidden]
        if self.mines > len(candidates):
            raise InvalidConfig(
                f"{self.rows}x{self.cols} 棋盘在首击 {(first_row + 1, first_col + 1)} 的"
                f" {safe_radius * 2 + 1}x{safe_radius * 2 + 1} 安全区外只剩 "
                f"{len(candidates)} 格, 放不下 {self.mines} 颗雷")
        for i, j in self._rng.sample(candidates, self.mines):
            self.board[i][j] = -1
        self._mine_count = self.mines
        for r in range(self.rows):
            for c in range(self.cols):
                if self.board[r][c] != -1:
                    self.board[r][c] = self._count_adjacent(r, c)
        # 首击格必落在安全区中心, 因此其雷数必为 0 -> 翻开后会自动展开一片
        if self.board[first_row][first_col] != 0:
            raise AssertionError("首击安全区不变量被破坏: 首击格应为 0")
        return self.mine_cells()

    def _count_adjacent(self, r, c):
        return sum(1 for i, j in neighbors(r, c, self.rows, self.cols)
                   if self.board[i][j] == -1)

    # ---------- 玩家操作 ----------

    def reveal(self, r, c):
        """翻开一格。

        返回 (本次新翻开的格子列表, 事件名); 事件名:
          'blocked'  游戏已结束 / 暂停 / 坐标越界 / 已翻开
          'flagged'  该格插着旗, 调用方可以决定是否先取消旗
          'lost'     踩雷
          'ok'       正常翻开 (可能连带展开一片)
          'win'      这一手直接通关
        """
        if self.status in (GameStatus.WON, GameStatus.LOST, GameStatus.PAUSED):
            return [], 'blocked'
        if not (0 <= r < self.rows and 0 <= c < self.cols):
            return [], 'blocked'
        if self.revealed[r][c]:
            return [], 'blocked'
        if self.marks[r][c] == CellState.FLAG:
            return [], 'flagged'

        if not self._started:
            self.place_mines(r, c)
            self._started = True
            self.status = GameStatus.PLAYING

        if self.board[r][c] == -1:
            self.revealed[r][c] = True
            self.status = GameStatus.LOST
            return [(r, c)], 'lost'

        opened = self._flood(r, c)
        if self.solved():
            self.status = GameStatus.WON
            return opened, 'win'
        return opened, 'ok'

    def toggle_mark(self, r, c):
        """右键三态循环: 无 -> 旗 -> 问号 -> 无; 返回新的 CellState"""
        if self.status in (GameStatus.WON, GameStatus.LOST, GameStatus.PAUSED):
            return self.marks[r][c]
        if not (0 <= r < self.rows and 0 <= c < self.cols) or self.revealed[r][c]:
            return self.marks[r][c]
        was_flag = self.marks[r][c] == CellState.FLAG
        self.marks[r][c] = MARK_CYCLE[self.marks[r][c]]
        now_flag = self.marks[r][c] == CellState.FLAG
        if now_flag != was_flag:
            self._flag_count += 1 if now_flag else -1
        return self.marks[r][c]

    def clear_flag(self, r, c):
        """取消旗子 (供"左键点旗子=先撤旗再翻开"的交互使用)"""
        if self.marks[r][c] == CellState.FLAG:
            self.marks[r][c] = CellState.HIDDEN
            self._flag_count -= 1
            return True
        return False

    def chord_targets(self, r, c):
        """和弦点击(双击/左右键同按)该翻开的邻格。

        条件: 该格已翻开且是数字, 周围旗数正好等于该数字。
        返回待翻开的坐标列表; 不满足条件时返回空列表 (调用方什么都不做)。
        """
        if self.status in (GameStatus.WON, GameStatus.LOST, GameStatus.PAUSED):
            return []
        if not (0 <= r < self.rows and 0 <= c < self.cols) or not self.revealed[r][c]:
            return []
        value = self.board[r][c]
        if value <= 0:
            return []
        nb = list(neighbors(r, c, self.rows, self.cols))
        flags = sum(1 for i, j in nb if self.marks[i][j] == CellState.FLAG)
        if flags != value:
            return []
        return [(i, j) for i, j in nb
                if not self.revealed[i][j] and self.marks[i][j] != CellState.FLAG]

    def chord(self, r, c):
        """执行和弦点击; 返回 (翻开的格子, 事件名), 事件名同 reveal"""
        targets = self.chord_targets(r, c)
        if not targets:
            return [], 'blocked'
        opened, event = [], 'ok'
        for i, j in targets:
            cells, ev = self.reveal(i, j)
            opened.extend(cells)
            if ev == 'lost':
                return opened, 'lost'
            if ev == 'win':
                event = 'win'
        return opened, event

    # ---------- 计时 ----------

    def tick(self):
        """秒表走一格; 只有真正在下棋时才计时"""
        if self.status == GameStatus.PLAYING and self._started:
            self.elapsed += 1
            return True
        return False

    # ---------- 内部 ----------

    def _flood(self, r, c):
        """迭代式淹水填充, 不用递归 —— 递归深度是 O(棋盘面积), 大棋盘会爆栈"""
        opened = []
        stack = [(r, c)]
        while stack:
            i, j = stack.pop()
            if not (0 <= i < self.rows and 0 <= j < self.cols):
                continue
            if self.revealed[i][j] or self.marks[i][j] == CellState.FLAG:
                continue
            if self.board[i][j] == -1:   # 展开绝不越过雷
                continue
            self.revealed[i][j] = True
            opened.append((i, j))
            if self.board[i][j] == 0:
                stack.extend(neighbors(i, j, self.rows, self.cols))
        return opened


def new_game(difficulty='beginner', seed=None):
    """按难度名 (或 (rows, cols, mines) 三元组) 建一局"""
    if isinstance(difficulty, str):
        try:
            rows, cols, mines = DIFFICULTIES[difficulty]
        except KeyError:
            raise InvalidConfig(f"未知难度: {difficulty!r}, 可选 {sorted(DIFFICULTIES)}") from None
    else:
        rows, cols, mines = difficulty
    return GameState(rows, cols, mines, seed=seed)
