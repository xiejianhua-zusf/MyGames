"""扫雷截图分析器: 从截图中识别棋盘, 并输出推理建议

用法: python board_analyzer.py <截图路径>
棋盘字符: 0-8 已翻开数字, . 未翻开, F 插旗
"""
import sys
from collections import defaultdict
from pathlib import Path

from PySide6.QtGui import QImage

from minesweeper_solver import solve as solver_solve
from minesweeper_theme import NUMBER_COLORS_RGB

# 与 minesweeper.py 共用同一份配色 (minesweeper_theme), 不再各抄一份
NUMBER_COLORS = NUMBER_COLORS_RGB

DIFFICULTIES = {(9, 9): 10, (16, 16): 40, (16, 30): 99}


def load_image(img_path):
    """读图并转成 RGB888, 直接拿像素缓冲; 返回 (字节, 宽, 高, 每行字节数)

    原实现先 QImage.save() 成临时 BMP, 再手工解析 BMP 头 —— 多一次磁盘往返,
    还得自己处理位深和行填充。这里直接用 QImage 自己的缓冲, 少一层格式假设。
    缓冲行序是自上而下, 与 BMP 的自下而上相反, 所以取像素时用 y 直接索引。
    """
    img = QImage(str(img_path))
    if img.isNull():
        raise SystemExit(f"无法读取图片: {img_path}")
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    stride = img.bytesPerLine()
    size = stride * img.height()
    data = bytes(img.constBits())[:size]
    return data, img.width(), img.height(), stride


def pixel_at(data, stride, x, y):
    """取 (r, g, b); 坐标原点在左上角"""
    i = y * stride + 3 * x
    return data[i + 2], data[i + 1], data[i]


def is_blue(b, g, r):
    """未翻开格子的蓝色系 (填充/悬停/按下/边框, 含抗锯齿过渡)"""
    return 190 <= b <= 255 and 28 <= b - r <= 95 and b - g >= 15


def find_blue_components(data, w, h, stride):
    """全图扫描蓝色像素, 按行合并连通域"""
    runs_by_row = {}
    print(f"扫描 {w}x{h} 像素...")
    for y in range(h):
        row_runs = []
        x = 0
        while x < w:
            r, g, b = pixel_at(data, stride, x, y)
            if not (95 <= r <= 227) or not is_blue(b, g, r):
                x += 1
                continue
            x0 = x
            while x < w - 1:
                rr, gg, bb = pixel_at(data, stride, x + 1, y)
                if not (95 <= rr <= 227) or not is_blue(bb, gg, rr):
                    break
                x += 1
            row_runs.append((x0, x))
            x += 1
        if row_runs:
            runs_by_row[y] = row_runs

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

    for y in sorted(runs_by_row):
        for run in runs_by_row[y]:
            key = (y, run[0], run[1])
            parent[key] = key
            for prev in runs_by_row.get(y - 1, []):
                if run[0] <= prev[1] + 1 and prev[0] <= run[1] + 1:
                    union(key, (y - 1, prev[0], prev[1]))

    comps = defaultdict(list)
    for key in parent:
        comps[find(key)].append(key)

    result = []
    for runs in comps.values():
        area = sum(x1 - x0 + 1 for _, x0, x1 in runs)
        if area < 250:  # 过滤噪点
            continue
        x_min = min(x0 for _, x0, _ in runs)
        x_max = max(x1 for _, _, x1 in runs)
        y_min = min(y for y, _, _ in runs)
        y_max = max(y for y, _, _ in runs)
        result.append(((x_min + x_max) / 2, (y_min + y_max) / 2,
                       x_min, y_min, x_max, y_max))
    return result


def estimate_pitch(centers):
    """从相邻单元格中心间距估计网格间距 pitch (对噪声鲁棒)"""
    xs = sorted({round(x) for x, _ in centers})
    dx = [b - a for a, b in zip(xs, xs[1:]) if 18 <= b - a <= 130]
    ys = sorted({round(y) for _, y in centers})
    dy = [b - a for a, b in zip(ys, ys[1:]) if 18 <= b - a <= 130]

    def pick(diffs):
        if not diffs:
            return None
        best_p, best_score = None, 0
        for p in sorted(set(diffs)):
            score = sum(1 for d in diffs if min(d % p, p - d % p) < 0.15 * p)
            if score > best_score:
                best_p, best_score = p, score
        return best_p if best_score >= max(2, len(diffs) * 0.6) else None

    return pick(dx), pick(dy)


def extract_board(data, w, h, stride, img_path):
    comps = find_blue_components(data, w, h, stride)
    if not comps:
        raise SystemExit("未检测到未翻开格子 (蓝色区域), 图片可能不是游戏截图")
    print(f"检测到 {len(comps)} 个未翻开格子连通域")

    centers = [(x, y) for x, y, *_ in comps]
    px, py = estimate_pitch(centers)
    if not px or not py:
        raise SystemExit(f"无法估计网格间距: px={px}, py={py} (格子太少?)")
    p = (px + py) / 2
    print(f"网格间距: px={px} py={py}")

    # 网格相位对齐: 真格子中心相对网格原点的相位一致, 用中位数过滤屏幕上其他蓝色干扰
    bx0 = min(c[2] for c in comps)
    by0 = min(c[3] for c in comps)
    fx = sorted(((x - bx0) / px) % 1 for x, _ in centers)
    fy = sorted(((y - by0) / py) % 1 for _, y in centers)
    mx = fx[len(fx) // 2]
    my = fy[len(fy) // 2]
    kept = [c for c in comps
            if abs(((c[0] - bx0) / px) % 1 - mx) < 0.12
            and abs(((c[1] - by0) / py) % 1 - my) < 0.12]
    print(f"相位过滤后保留 {len(kept)}/{len(comps)} 个格子")

    bx0 = min(c[2] for c in kept)
    by0 = min(c[3] for c in kept)
    bx1 = max(c[4] for c in kept)
    by1 = max(c[5] for c in kept)
    cols = round((max(c[0] for c in kept) - min(c[0] for c in kept)) / px) + 1
    rows = round((max(c[1] for c in kept) - min(c[1] for c in kept)) / py) + 1
    print(f"蓝色区域范围 {bx0},{by0}-{bx1},{by1} -> 推算棋盘 {rows}x{cols}")

    if (rows, cols) not in DIFFICULTIES:
        # 把诊断所需的关键数字一次给全, 免得用户来回试
        print(f"  诊断: 连通域 {len(comps)} 个, 相位过滤后保留 {len(kept)} 个, "
              f"pitch=({px}, {py})")
        raise SystemExit(
            f"推算尺寸 {rows}x{cols} 与已知难度 {sorted(DIFFICULTIES)} 都不符: "
            f"常见原因是棋盘边缘整行/列已翻开, 或截图缩放/主题与识别阈值不匹配")

    # 蓝色区域边界即棋盘边界 (该区域每个格子都是独立的蓝色连通域)
    bbox = [bx0, by0, bx1, by1]
    board = classify_cells(data, w, h, stride, bbox, rows, cols, p)
    return board, rows, cols, DIFFICULTIES[(rows, cols)]


def classify_cells(data, w, h, stride, bbox, rows, cols, p):
    """逐格采样分类: 蓝色为主=未翻开(含旗), 否则=翻开(识别数字)"""
    board = []
    for i in range(rows):
        row = []
        for j in range(cols):
            x0 = max(0, int(bbox[0] + j * p + max(2, p * 0.06)))
            x1 = min(w - 1, int(bbox[0] + j * p + p - max(2, p * 0.06)))
            y0 = max(0, int(bbox[1] + i * p + max(2, p * 0.06)))
            y1 = min(h - 1, int(bbox[1] + i * p + p - max(2, p * 0.06)))
            blue = red = total = 0
            nums = defaultdict(int)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    r, g, b = pixel_at(data, stride, x, y)
                    total += 1
                    if is_blue(b, g, r):
                        blue += 1
                        continue
                    if r >= 140 and r - g >= 60 and r - b >= 60:
                        red += 1
                        continue
                    for num, (nr, ng, nb) in NUMBER_COLORS.items():
                        if abs(r - nr) <= 28 and abs(g - ng) <= 28 and abs(b - nb) <= 28:
                            nums[num] += 1
                            break
            if blue / max(total, 1) >= 0.15:
                row.append('F' if red >= 3 else '.')
            else:
                digit = max(nums.items(), key=lambda kv: kv[1])[0] if nums else 0
                row.append(digit)
        board.append(row)
    return board


def solve(board, rows, cols, mines_total):
    """共享求解器: 约束传播 + 分区枚举 + 全局雷数动态规划"""
    grid = [['F' if v == 'F' else '.' if v == '.' else v for v in row] for row in board]
    flags = sum(row.count('F') for row in grid)
    return solver_solve(grid, mines_total - flags)


def print_board(board, rows, cols):
    print('\n识别出的棋盘 (行,列 从 1 开始):')
    print('    ' + ' '.join(f'{j + 1:>2}' for j in range(cols)))
    for i, row in enumerate(board):
        cells = []
        for v in row:
            cells.append('F' if v == 'F' else '.' if v == '.' else str(v))
        print(f'{i + 1:>3}  ' + ' '.join(f'{s:>2}' for s in cells))


def main():
    if len(sys.argv) < 2:
        raise SystemExit("用法: python board_analyzer.py <截图路径>")
    img_path = Path(sys.argv[1])
    data, w, h, stride = load_image(img_path)
    board, rows, cols, mines_total = extract_board(data, w, h, stride, img_path)
    print_board(board, rows, cols)

    flags = sum(row.count('F') for row in board)
    print(f'\n棋盘: {rows}x{cols}, 总雷数 {mines_total}, 已插旗 {flags}')

    result = solve(board, rows, cols, mines_total)
    if result['contradiction']:
        print('\n⚠️ 检测到插旗与局面矛盾, 请先检查旗帜标记!')
    if result['safe']:
        print('\n✅ 确定安全, 可以点击:')
        for i, j in result['safe']:
            print(f'   第 {i + 1} 行 第 {j + 1} 列')
    if result['mines']:
        print('\n💣 确定是雷, 请插旗:')
        for i, j in result['mines']:
            print(f'   第 {i + 1} 行 第 {j + 1} 列')
    if result['best_guess'] is not None:
        (i, j), prob = result['best_guess']
        print(f'\n🤔 无法用纯逻辑确定, 风险最低的一格: '
              f'第 {i + 1} 行 第 {j + 1} 列 (是雷概率约 {prob*100:.1f}%)')
    if not result['safe'] and not result['mines'] and result['best_guess'] is None \
            and not result['contradiction']:
        print('\n⚠ 无法进一步分析')


if __name__ == '__main__':
    main()
