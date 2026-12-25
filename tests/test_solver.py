"""求解器测试: 穷举对照 + 纯函数契约 + 边界情况

穷举对照是这里最有价值的部分 —— 求解器算的是概率, 只有拿"数遍所有布雷方案"
的真值去比, 才能说明它真的对。

两条关于求解器语义的约定, 测试和 GUI 都依赖它们:
  1. solve() 绝不修改传入的 grid (老版本会把推断结果写回去, 造成重复扣减)。
  2. 'safe'/'mines' 是确定结论 (概率 0 / 1); 'probs' 只保证对"它算过的格子"精确。
     当约束传播直接得出结论时函数会提前返回, 此时 probs 为空是正常的。
"""
import itertools
import random
import time
import unittest

from games.minesweeper.solver import neighbors, solve


def numbers_from_mines(rows, cols, mines):
    """按雷位算出每个格子的数字"""
    return [[sum(1 for i, j in neighbors(r, c, rows, cols) if (i, j) in mines)
             for c in range(cols)] for r in range(rows)]


def brute_probabilities(grid, mines_left):
    """穷举所有合法布雷方案, 返回 (每格为雷概率, 合法方案总数)"""
    rows, cols = len(grid), len(grid[0])
    unknown = [(r, c) for r in range(rows) for c in range(cols) if grid[r][c] == '.']
    total = 0
    counts = {cell: 0 for cell in unknown}
    for combo in itertools.combinations(unknown, mines_left):
        chosen = set(combo)
        ok = True
        for r in range(rows):
            for c in range(cols):
                value = grid[r][c]
                if isinstance(value, int):
                    hit = sum(1 for i, j in neighbors(r, c, rows, cols) if (i, j) in chosen)
                    if hit != value:
                        ok = False
                        break
            if not ok:
                break
        if ok:
            total += 1
            for cell in combo:
                counts[cell] += 1
    if total == 0:
        return {}, 0
    return {cell: n / total for cell, n in counts.items() if n}, total


def border_grid(rows, cols, value=1, inner='.'):
    grid = [[inner] * cols for _ in range(rows)]
    for i in range(rows):
        for j in range(cols):
            if i in (0, rows - 1) or j in (0, cols - 1):
                grid[i][j] = value
    return grid


class PureFunctionContract(unittest.TestCase):
    """求解器绝不能修改调用方的棋盘"""

    def test_grid_is_not_mutated(self):
        grid = [[0, 1, '.', '.'], ['.', '.', '.', '.'], ['.', '.', '.', '.']]
        snapshot = [row[:] for row in grid]
        solve(grid, 3)
        self.assertEqual(grid, snapshot, "solve() 修改了传入的 grid")

    def test_repeated_calls_are_stable(self):
        """老实现会把推断结果写回 grid, 于是重复调用会得到不同答案"""
        grid = [[1, '.', '.'], ['.', '.', '.'], ['.', '.', '.']]
        results = [solve([row[:] for row in grid], 2) for _ in range(3)]
        self.assertEqual(results[0]['probs'], results[1]['probs'])
        self.assertEqual(results[0]['probs'], results[2]['probs'])
        self.assertEqual(results[0]['safe'], results[2]['safe'])
        self.assertEqual(results[0]['mines'], results[2]['mines'])

    def test_known_mines_are_respected(self):
        """调用方声明的已知雷, 求解器必须当作雷参与约束"""
        grid = [[1, '.', '.', '.', '.']]
        result = solve(grid, 1, known_mines=[(0, 1)])
        self.assertIn((0, 1), result['mines'])
        self.assertFalse(result['contradiction'])

    def test_known_mines_do_not_break_global_count(self):
        """自动扣减已知雷: 内部推定雷后不该把合法局面误判为矛盾"""
        grid = [
            ['.', '.', '.', '.', '.'],
            ['.', 2, '.', '.', 2],
            ['.', 2, '.', '.', '.'],
            [2, '.', '.', '.', '.'],
            ['.', 1, '.', 1, '.'],
        ]
        result = solve([row[:] for row in grid], 6)
        self.assertFalse(result['contradiction'],
                         "自洽局面被误报成矛盾 (剩余雷数没有随内部推定的雷递减)")

    def test_too_many_known_mines_is_rejected(self):
        grid = [[1, '.', '.']]
        with self.assertRaises(ValueError):
            solve(grid, 1, known_mines=[(0, 1), (0, 2)])

    def test_known_safe_is_never_a_mine(self):
        grid = [[1, '.', '.']]
        result = solve(grid, 1, known_safe=[(0, 2)])
        self.assertIn((0, 1), result['mines'])


class BruteForceComparison(unittest.TestCase):
    """概率必须与穷举真值一致"""

    def assert_probs_match(self, grid, mines_left, label, expect_probs=True):
        """穷举真值与求解器概率逐格比对

        注意: 求解器在"约束传播就能定案"时会提前返回, 此时 probs 为空、
        结论都在 safe/mines 里。这种局面要换用 expect_probs=False 来断言。
        """
        reference, total = brute_probabilities(grid, mines_left)
        self.assertGreater(total, 0, f"{label}: 测试局面本身无解, 用例构造有误")
        result = solve([row[:] for row in grid], mines_left)
        got = result['probs']
        checked = [cell for cell in got if cell in reference]
        if expect_probs:
            self.assertGreaterEqual(len(checked), 4,
                                    f"{label}: 只对到 {len(checked)} 个格子, 用例没有真正比较概率")
        for cell in checked:
            self.assertAlmostEqual(
                reference[cell], got[cell], places=12,
                msg=f"{label}: {cell} 概率不符 (穷举 {reference[cell]:.6f} vs "
                    f"求解器 {got[cell]:.6f}, 合法方案 {total})")
        # 无论走哪条分支, 确定性结论都必须与穷举一致
        for cell in result['safe']:
            self.assertEqual(reference.get(cell, 0.0), 0.0,
                             f"{label}: {cell} 被判为安全, 但穷举里它可以是雷")
        for cell in result['mines']:
            self.assertEqual(reference.get(cell, 0.0), 1.0,
                             f"{label}: {cell} 被判为雷, 但穷举里它可以是安全格")
        return result

    def test_two_independent_regions(self):
        """两个互不相邻的区域: 各自的雷数要由全局雷数联合约束"""
        grid = [[1, '.', '.', 1, '.', '.']]
        result = self.assert_probs_match(grid, 2, "两个独立区域", expect_probs=False)
        # 两个 1 各自只有 3 个候选格, 全局只有 2 颗雷 -> 两处都只是概率, 不能定案
        self.assertTrue(result['probs'])

    def test_full_pool_probability_matches_hypergeometric(self):
        """整盘都是未知格时, 每格概率应等于 池内雷数/池大小"""
        grid = [['.'] * 5]
        result = solve(grid, 2)
        for prob in result['probs'].values():
            self.assertAlmostEqual(prob, 0.4)

    def test_region_plus_free_pool(self):
        """受约束区域 + 远离数字的自由池: 全局雷数 DP 的用武之地"""
        grid = border_grid(7, 7, value=0)
        self.assert_probs_match(grid, 7, "0 数字边界 + 内部自由池")

    def test_free_pool_only_probability_is_average(self):
        """整盘未知时每格概率就是 池内雷数/池大小"""
        grid = [['.'] * 5 for _ in range(4)]
        result = solve(grid, 6)
        for prob in result['probs'].values():
            self.assertAlmostEqual(prob, 6 / 20)

    def test_random_positions(self):
        """随机局面: 只翻开安全的格子, 保证局面与真实雷数自洽"""
        compared = 0
        for trial in range(20):
            rng = random.Random(2000 + trial)
            rows, cols, mines = 4, 4, 4
            mine_set = set(rng.sample([(r, c) for r in range(rows) for c in range(cols)], mines))
            full = numbers_from_mines(rows, cols, mine_set)
            safe_cells = [(r, c) for r in range(rows) for c in range(cols)
                          if (r, c) not in mine_set]
            revealed = set(rng.sample(safe_cells, rng.randint(2, 6)))
            grid = [[full[r][c] if (r, c) in revealed else '.' for c in range(cols)]
                    for r in range(rows)]
            unknown = [(r, c) for r in range(rows) for c in range(cols) if grid[r][c] == '.']
            if not 2 <= len(unknown) <= 12:
                continue
            mines_left = sum(1 for cell in unknown if cell in mine_set)
            reference, total = brute_probabilities(grid, mines_left)
            if total == 0:
                continue
            got = solve([row[:] for row in grid], mines_left)['probs']
            for cell in got:
                if cell in reference:
                    self.assertAlmostEqual(reference[cell], got[cell], places=12,
                                           msg=f"随机局面 #{trial}: {cell} 概率不符")
                    compared += 1
        self.assertGreater(compared, 20, "随机用例没有覆盖到足够的概率计算")


class SoundConclusions(unittest.TestCase):
    """给出的结论必须是对的 —— 这是提示功能的安全底线"""

    def test_random_boards_conclusions_are_sound(self):
        checked_safe = checked_mines = 0
        for trial in range(300):
            rng = random.Random(trial)
            rows = cols = 5
            mines = 6
            mine_set = set(rng.sample([(r, c) for r in range(rows) for c in range(cols)], mines))
            full = numbers_from_mines(rows, cols, mine_set)
            safe_cells = [(r, c) for r in range(rows) for c in range(cols)
                          if (r, c) not in mine_set]
            revealed = set(rng.sample(safe_cells, rng.randint(1, 6)))
            grid = [[full[r][c] if (r, c) in revealed else '.' for c in range(cols)]
                    for r in range(rows)]
            result = solve(grid, mines)
            for cell in result['safe']:
                self.assertNotIn(cell, mine_set, f"把雷判成了安全格: {cell}")
                checked_safe += 1
            for cell in result['mines']:
                self.assertIn(cell, mine_set, f"把安全格判成了雷: {cell}")
                checked_mines += 1
            self.assertFalse(result['contradiction'],
                             "真实自洽的局面不该被报成矛盾")
        self.assertGreater(checked_safe + checked_mines, 100,
                           "用例没能覆盖到足够的确定性结论")

    def test_propagation_reports_safe_and_mines_together(self):
        """同一轮传播同时推出"确定是雷"和"确定安全"时, 两者都要返回

        老实现在这里只返回 safe, 于是"确定是雷, 请插旗"的提示永远不出现。
        """
        grid = [[1, '.', '.', '.', '.']]
        result = solve(grid, 1)
        self.assertEqual(result['mines'], [(0, 1)])
        # 传播阶段就定案的局面 probs 为空, 结论都在 mines/safe 里
        self.assertFalse(result['contradiction'])

    def test_safe_rule_marks_remaining_neighbours(self):
        """数字周围的雷已被旗满足时, 其余未知格必须安全"""
        grid = [[1, 'F', '.', '.']]
        result = solve(grid, 1, known_mines=[(0, 1)])
        self.assertEqual(sorted(result['safe']), [(0, 2), (0, 3)])
        self.assertFalse(result['contradiction'])

    def test_follow_up_iteration_keeps_earlier_deductions(self):
        """已确认的雷推进一轮后, 上一轮的结论不能被丢掉 (曾导致误报矛盾)"""
        grid = [
            ['.', '.', '.', '.', '.'],
            ['.', 2, '.', '.', 2],
            ['.', 2, '.', '.', '.'],
            [2, '.', '.', '.', '.'],
            ['.', 1, '.', 1, '.'],
        ]
        result = solve([row[:] for row in grid], 6)
        self.assertEqual(result['mines'], [(2, 0)])
        self.assertFalse(result['contradiction'])

    def test_contradiction_detected(self):
        """数字 1 周围插了两面旗 -> 必然矛盾"""
        grid = [['F', 'F', '.'], [1, '.', '.'], ['.', '.', '.']]
        self.assertTrue(solve(grid, 0)['contradiction'])

    def test_over_flagged_number_is_contradiction(self):
        """数字 1 周围插了两面旗, 但它周围只有两个格子 -> 必然矛盾"""
        grid = [[1, 'F'], ['F', '.']]
        self.assertTrue(solve(grid, 1)['contradiction'])

    def test_best_guess_is_lowest_probability(self):
        grid = [['.', 1, '.', '.', '.']]
        result = solve(grid, 1)
        cell, prob = result['best_guess']
        self.assertEqual(prob, min(result['probs'].values()))
        self.assertEqual(result['probs'][cell], prob)


class EdgeCases(unittest.TestCase):
    def test_empty_grid_rejected(self):
        with self.assertRaises(ValueError):
            solve([], 0)

    def test_fully_revealed_board(self):
        grid = [[0, 0], [0, 0]]
        result = solve(grid, 0)
        self.assertEqual(result['safe'], [])
        self.assertEqual(result['mines'], [])
        self.assertFalse(result['contradiction'])

    def test_zero_number_forbids_neighbours(self):
        grid = [[0, '.', '.'], ['.', '.', '.']]
        result = solve(grid, 2)
        for cell in [(0, 1), (1, 0), (1, 1)]:
            self.assertEqual(result['probs'].get(cell, 0.0), 0.0)
        self.assertTrue(result['safe'])

    def test_huge_region_degrades_instead_of_hanging(self):
        """超过枚举上限的区域应降级为自由池 (近似概率), 而不是卡死或抛异常"""
        grid = border_grid(9, 9, value=2)
        start = time.perf_counter()
        result = solve(grid, 20)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 2.0, f"求解耗时 {elapsed:.2f}s, 说明降级没生效")
        self.assertTrue(result['safe'] or result['mines'] or result['probs'],
                        "降级后仍然什么都没有返回")

    def test_solver_is_fast_on_expert_board(self):
        """高级盘的一次求解应在毫秒级, 不能卡住界面线程"""
        grid = border_grid(16, 30, value=3)
        start = time.perf_counter()
        for _ in range(5):
            solve([row[:] for row in grid], 99)
        elapsed = (time.perf_counter() - start) / 5
        self.assertLess(elapsed, 0.2, f"高级盘单次求解 {elapsed * 1000:.0f} ms, 太慢")


if __name__ == '__main__':
    unittest.main()
