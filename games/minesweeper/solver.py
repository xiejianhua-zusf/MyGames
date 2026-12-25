"""扫雷推理求解器: 约束传播 + 分区枚举 + 全局雷数动态规划

棋盘格子格式:
  int 0-8  已翻开, 显示的数字
  'F'      已插旗 (玩家声明是雷)
  '.'      未知

算法:
  1. 约束传播: 旗数已满 -> 其余安全; 未知格数+旗数=数字 -> 未知全为雷
  2. 分区: 与同一个数字相邻的未知格属于同一区域, 区域之间约束独立
  3. 逐区域精确枚举所有合法雷分布 (记录各雷数下的方案数与各格为雷次数)
  4. 动态规划: 用全局剩余雷数约束把各区域组合起来, 得到每格是雷的精确概率
     - 概率为 0 -> 确定安全; 概率为 1 -> 确定是雷; 否则取最低概率作为猜测

本模块是纯函数: 只读传入的 grid, 绝不修改调用方的棋盘。
求解过程中新推断出的雷放在 known_mines 集合里传递, 不写回 grid ——
否则调用方按自己数到的旗子数传 mines_left 时, 会和内部状态对不上账。
"""
from collections import defaultdict, namedtuple
from math import comb

# 明确对外的三个名字: solve 是唯一入口, _NumberConstraint 是内部约束结构
__all__ = ['solve', 'neighbors', 'REGION_SIZE_CAP', 'NODE_CAP']

REGION_SIZE_CAP = 32     # 单个区域枚举的格子数上限
NODE_CAP = 5_000_000     # 单个区域枚举的节点数上限
MAX_PROPAGATE_ROUNDS = 10

# 区域枚举里的一个数字约束:
#   key           数字所在坐标
#   value         数字本身
#   flags         它周围已确认的雷与旗的数量
#   attached      它周围待定的格子 (含已确认的雷)
#   preset_count  其中已确认的雷的个数 (相当于已经分配好的雷)
#   preset_cells  这些已确认的雷的坐标
#   must_be_safe  当 flags == value 时, 其余 attached 必须安全
_NumberConstraint = namedtuple(
    '_NumberConstraint',
    'key value flags attached preset_count preset_cells must_be_safe')


def neighbors(r, c, rows, cols):
    """返回 (r, c) 的八邻域坐标, 已按边界裁剪"""
    for i in range(max(0, r - 1), min(rows, r + 2)):
        for j in range(max(0, c - 1), min(cols, c + 2)):
            if (i, j) != (r, c):
                yield i, j


def _fmt(cells, limit=8):
    """把格子坐标列表格式化成中文, 过长时截断"""
    parts = [f"第{r + 1}行第{c + 1}列" for r, c in cells]
    if len(parts) > limit:
        return "、".join(parts[:limit]) + f" 等 {len(parts)} 格"
    return "、".join(parts)


def solve(grid, mines_left, known_mines=(), known_safe=(), trace=None):
    """返回 {'safe': [...], 'mines': [...], 'best_guess': ((r,c), prob) 或 None,
             'probs': {...}, 'contradiction': bool}

    mines_left: 尚未确定位置的雷数 (总雷数 - 已确认雷数 - 已插旗数)
    known_mines: 调用方已经确认是雷的格子, 这些格子在 grid 里仍是 '.'
    known_safe:  调用方已经确认安全的格子, 这些格子在 grid 里仍是 '.'

    known_mines 会被自动从 mines_left 里扣除, 调用方不必自己扣。
    已知雷数超过 mines_left 时会抛 ValueError, 而不是悄悄给出错误概率。
    不会修改 grid。

    若传入 trace (list), 会在其中追加中文推理步骤, 供界面展示推理过程。
    """
    grid = [list(row) for row in grid]   # 内部工作副本, 保证调用方棋盘不被改动
    if not grid or not grid[0]:
        raise ValueError("grid 不能为空")
    rows, cols = len(grid), len(grid[0])

    mines = set(known_mines)
    safe = set(known_safe)
    if len(mines) > mines_left:
        raise ValueError(f"已知雷 {len(mines)} 个多于剩余雷数 {mines_left} 个")
    contradiction = False

    for _ in range(MAX_PROPAGATE_ROUNDS):
        # 1) 约束传播 (基于整盘, 不依赖分区, 因此不会漏掉跨区域的推论)
        new_safe, new_mines, contra = _propagate(grid, mines, safe, trace)
        contradiction = contradiction or contra
        safe.update(new_safe)
        mines.update(new_mines)

        # 求解过程中新确认的雷同样占用了雷数, 必须从剩余雷数里扣掉,
        # 否则下一轮会把合法局面算成"无解"并误报矛盾。
        remaining = mines_left - len(mines)
        if remaining < 0:
            return _result(sorted(safe), sorted(mines), None, {}, True)

        if not _has_unknown(grid, mines, safe):
            return _result(sorted(safe), sorted(mines), None, {}, contradiction)

        # 2) 区域枚举 + 全局雷数 DP: 求每格概率, 找出"确定安全/确定是雷"
        regions, pool = _partition(grid, mines, safe)
        region_data = []
        for cells in regions:
            data = _enumerate_region(grid, cells, mines, safe)
            if data is None:  # 超出枚举上限或区域无解, 降级为自由池 (近似概率)
                pool.extend(cells)
            else:
                region_data.append((cells, data))

        probs, total = _combine(region_data, pool, remaining)
        if probs is None:  # 无合法雷分布 -> 插旗与局面矛盾
            return _result(sorted(safe), sorted(mines), None, {}, True)

        forced = {cell for cell, p in probs.items() if p == 1}
        if not forced:
            safe0 = {cell for cell, p in probs.items() if p == 0}
            best_cell = min(probs, key=probs.get)
            if trace is not None:
                if safe0:
                    trace.append(
                        f"枚举各区域所有合法雷分布 (共 {total} 种) 并满足剩余雷数 {remaining} 后, "
                        f"{_fmt(sorted(safe0))} 在每种分布里都不是雷")
                else:
                    trace.append(
                        f"枚举各区域所有合法雷分布 (共 {total} 种), "
                        f"{_fmt([best_cell])} 是雷概率最低 ({probs[best_cell]:.0%})")
            return _result(sorted(safe | safe0), sorted(mines),
                           (best_cell, probs[best_cell]), probs, contradiction)
        if trace is not None:
            trace.append(f"枚举各区域所有合法雷分布, {_fmt(sorted(forced))} 在每种分布里都是雷")
        # 确定的雷并入 known_mines 后再推导一轮, 常能解锁新的结论
        mines.update(forced)

    return _result(sorted(safe), sorted(mines), None, {}, contradiction)


def _result(safe, mines, best_guess, probs, contradiction):
    return {'safe': safe, 'mines': mines, 'best_guess': best_guess,
            'probs': probs, 'contradiction': contradiction}


def _has_unknown(grid, mines, safe):
    for r in range(len(grid)):
        for c in range(len(grid[0])):
            if grid[r][c] == '.' and (r, c) not in mines and (r, c) not in safe:
                return True
    return False


def _propagate(grid, known_mines, known_safe, trace=None):
    """约束传播; 返回 (新确定安全的格子, 新确定的雷, 是否发现插旗矛盾)

    只返回"新增"的结论, 不修改 grid 和传入的集合。
    """
    rows, cols = len(grid), len(grid[0])
    safe, mines = [], []
    contradiction = False
    reported_contra = set()

    def is_mine(r, c):
        return grid[r][c] == 'F' or (r, c) in known_mines

    while True:
        new_safe, new_mines = [], []
        for r in range(rows):
            for c in range(cols):
                v = grid[r][c]
                if not isinstance(v, int):
                    continue
                unk = [(i, j) for i, j in neighbors(r, c, rows, cols)
                       if grid[i][j] == '.' and (i, j) not in known_mines
                       and (i, j) not in known_safe]
                flg = sum(1 for i, j in neighbors(r, c, rows, cols) if is_mine(i, j))
                if flg > v or (not unk and flg < v):
                    contradiction = True
                    if trace is not None and (r, c) not in reported_contra:
                        reported_contra.add((r, c))
                        if flg > v:
                            trace.append(f"第{r+1}行第{c+1}列的数字{v}周围有{flg}面旗(超过{v}) → 插旗有误")
                        else:
                            trace.append(f"第{r+1}行第{c+1}列的数字{v}周围只有{flg}面旗(不足{v}且无未知格) → 矛盾")
                if unk and flg == v:
                    new_safe.extend(unk)
                    if trace is not None:
                        if v == 0:
                            trace.append(f"第{r+1}行第{c+1}列的数字0周围没有雷 → {_fmt(unk)} 安全")
                        else:
                            trace.append(f"第{r+1}行第{c+1}列的数字{v}周围已确认{v}颗雷 → {_fmt(unk)} 安全")
                if unk and len(unk) + flg == v:
                    new_mines.extend(unk)
                    if trace is not None:
                        trace.append(f"第{r+1}行第{c+1}列的数字{v}周围只剩{len(unk)}个未知格 → {_fmt(unk)} 是雷")
        # 同一格可能被多个数字同时锁定, 去重
        new_safe = [cell for cell in dict.fromkeys(new_safe) if cell not in known_mines]
        new_mines = [cell for cell in dict.fromkeys(new_mines) if cell not in known_safe]
        if not new_safe and not new_mines:
            break
        known_safe.update(new_safe)
        known_mines.update(new_mines)
        safe.extend(new_safe)
        mines.extend(new_mines)
    return safe, mines, contradiction


def _partition(grid, known_mines, known_safe):
    """按'共享数字约束'把未知格划分为独立区域; 返回 (regions, pool)"""
    rows, cols = len(grid), len(grid[0])
    parent = {}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    def is_unknown(r, c):
        return (grid[r][c] == '.' and (r, c) not in known_mines
                and (r, c) not in known_safe)

    for r in range(rows):
        for c in range(cols):
            if is_unknown(r, c):
                parent[(r, c)] = (r, c)

    for r in range(rows):
        for c in range(cols):
            if not isinstance(grid[r][c], int):
                continue
            unk = [(i, j) for i, j in neighbors(r, c, rows, cols) if is_unknown(i, j)]
            for a, b in zip(unk, unk[1:]):
                union(a, b)

    groups = defaultdict(list)
    for cell in parent:
        groups[find(cell)].append(cell)

    regions, pool = [], []
    for cells in groups.values():
        # 与数字相邻的才受约束; 其余是自由池
        if any(isinstance(grid[i][j], int)
               for cell in cells
               for i, j in neighbors(*cell, rows, cols)):
            regions.append(cells)
        else:
            pool.extend(cells)
    return regions, pool


def _enumerate_region(grid, cells, known_mines, known_safe):
    """枚举区域内所有合法雷分布; 返回 (hist_ways, hist_cell) 或 None
    hist_ways[k] = 区域内恰好 k 颗雷的方案数
    hist_cell[k][cell] = 恰好 k 颗雷的方案中 cell 为雷的次数
    返回 None 表示超限或无合法分布 (调用方降级为自由池)

    约束的来源不止"区域内格子周围的数字": 一个数字的邻居可能跨区域, 也可能有一部分
    已经是确认的雷。前者已用 preset (把已确认的雷算作已分配) 覆盖; 后者在真实盘面
    上不会出现 —— 候选项只要还在盘上, 就一定邻接某个已翻开的数字, 因而一定会被
    该数字的约束覆盖。极端人造局面 (整个候选集只有一个数字约束, 而该数字的需求
    已被区域外的雷满足) 下可能少一条"其余格必须安全"的推论, 属于分区启发式的
    已知边界。
    """
    if len(cells) > REGION_SIZE_CAP:
        return None
    rows, cols = len(grid), len(grid[0])
    cell_set = set(cells)

    # 收集与本区域相关的数字 (0 也算: 0 周围的格子不能是雷)
    numbers = {}
    for cell in cells:
        for r, c in neighbors(*cell, rows, cols):
            if isinstance(grid[r][c], int):
                numbers.setdefault((r, c), set()).add(cell)

    constraints = []
    for key, attached in numbers.items():
        value = grid[key[0]][key[1]]
        attached = sorted(attached)
        preset = [cell for cell in attached if cell in known_mines]
        flg = sum(1 for i, j in neighbors(*key, rows, cols)
                  if grid[i][j] == 'F' or (i, j) in known_mines)
        # 该数字要求的雷已经被"确认的雷"和"旗"满足完了 -> 它周围其余格必须安全。
        # 这条必须单独表达: 它属于本区域的格子不会被别的约束覆盖到 (那些格子在
        # 区域划分上可能算作自由池)。
        must_be_safe = []
        if flg > value:      # 插旗与局面矛盾
            return None
        if flg == value:
            must_be_safe = [cell for cell in attached if cell not in known_mines]
        constraints.append(_NumberConstraint(key, value, flg, attached,
                                             len(preset), preset, must_be_safe))

    links = defaultdict(list)
    for idx, con in enumerate(constraints):
        for cell in con.attached:
            links[cell].append(idx)

    # 约束最紧的格子先枚举, 剪枝更有效
    cells = sorted(cells, key=lambda cell: -len(links[cell]))
    mc = [con.preset_count for con in constraints]  # 各数字已分配的雷数 (含确认的雷)
    ac = [con.preset_count for con in constraints]  # 各数字已分配的格数 (含确认的雷)
    assigned = {}
    assigned_mines = 0
    nodes = 0
    hist_ways = defaultdict(int)
    hist_cell = defaultdict(lambda: defaultdict(int))

    def rec(idx):
        nonlocal assigned_mines, nodes
        nodes += 1
        if nodes > NODE_CAP:
            raise _NodeCapReached
        if idx == len(cells):
            hist_ways[assigned_mines] += 1
            for cell, v in assigned.items():
                if v:
                    hist_cell[assigned_mines][cell] += 1
            return
        cell = cells[idx]
        for v in (0, 1):
            if v and cell in known_safe:
                continue
            if not v and cell in known_mines:
                continue
            applied = []
            ok = True
            for j in links[cell]:
                con = constraints[j]
                if v and cell in con.must_be_safe:
                    ok = False
                    break
                mc[j] += v
                ac[j] += 1
                applied.append(j)
                if (mc[j] + con.flags > con.value
                        or mc[j] + con.flags + (len(con.attached) - ac[j]) < con.value):
                    ok = False
            if ok:
                assigned[cell] = v
                assigned_mines += v
                rec(idx + 1)
                assigned_mines -= v
                del assigned[cell]
            for j in applied:      # 只回滚真正累加过的约束
                mc[j] -= v
                ac[j] -= 1

    try:
        rec(0)
    except _NodeCapReached:
        return None
    if not hist_ways:  # 无合法雷分布 (插旗矛盾区域)
        return None
    return hist_ways, hist_cell


class _NodeCapReached(RuntimeError):
    """枚举节点数超限, 用于把递归快速退回上层降级处理"""


def _combine(region_data, pool, mines_left):
    """全局雷数动态规划: 计算每个未知格是雷的精确概率; 无解返回 None"""
    pool_n = len(pool)

    def pool_ways(m):
        return comb(pool_n, m) if 0 <= m <= pool_n else 0

    # 所有区域雷数的联合分布
    dist = {0: 1}
    for _, (hw, _) in region_data:
        nd = defaultdict(int)
        for m, w in dist.items():
            for k, w2 in hw.items():
                nd[m + k] += w * w2
        dist = nd

    total = sum(w * pool_ways(mines_left - m) for m, w in dist.items())
    if total == 0:
        return None, 0

    probs = {}
    for idx, (_cells, (hw, hc)) in enumerate(region_data):
        # 其余区域的联合分布 (排除本区域)
        others = {0: 1}
        for j, (_, (hw2, _)) in enumerate(region_data):
            if j == idx:
                continue
            nd = defaultdict(int)
            for m, w in others.items():
                for k, w2 in hw2.items():
                    nd[m + k] += w * w2
            others = nd
        for k, counts in hc.items():
            for cell, cnt in counts.items():
                if cnt == 0:
                    continue
                w_rest = sum(w * pool_ways(mines_left - k - m)
                             for m, w in others.items())
                probs[cell] = probs.get(cell, 0) + cnt * w_rest

    if pool_n:
        # 池中每格为雷的期望次数 = 池内期望雷数 / 池大小 (最后统一除以 total 归一化)
        expected = sum((mines_left - m) * w * pool_ways(mines_left - m)
                       for m, w in dist.items())
        for cell in pool:
            probs[cell] = expected / pool_n

    for cell in probs:
        probs[cell] /= total
    return probs, total
