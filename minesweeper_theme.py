"""配色与样式表: 唯一事实来源

minesweeper.py 与 board_analyzer.py 原先各自抄了一份数字颜色
(一份是 CSS 十六进制, 一份是 RGB 三元组), 两边靠注释"保持一致"。
这里以 RGB 为准, 其他形式全部派生, 改一处即全局生效。
"""

# 数字 1-8 的低饱和高对比色, 比原版纯饱和色更耐看
NUMBER_COLORS_RGB = {
    1: (25, 118, 210),    # #1976D2
    2: (56, 142, 60),     # #388E3C
    3: (211, 47, 47),     # #D32F2F
    4: (123, 31, 162),    # #7B1FA2
    5: (93, 64, 55),      # #5D4037
    6: (0, 131, 143),     # #00838F
    7: (55, 71, 79),      # #37474F
    8: (120, 144, 156),   # #78909C
}

# 各处于什么状态/是否大于 8 时的兜底颜色
UNKNOWN_NUMBER_RGB = (97, 97, 97)      # #616161
MINE_RGB = (211, 47, 47)
WRONG_FLAG_RGB = (198, 40, 40)
DETONATED_RGB = (243, 166, 184)        # 踩中的那格底色

REVEALED_BG = '#EDEDED'
REVEALED_BORDER = '#D5D5D5'
HIDDEN_BG = '#A9C7E8'
HIDDEN_BORDER = '#8CAED6'
HIDDEN_HOVER_BG = '#BDD6EE'
HIDDEN_PRESSED_BG = '#8FB6DE'

HINT_SAFE_BG = '#A5D6A7'
HINT_SAFE_BORDER = '#2E7D32'
HINT_MINE_BG = '#EF9A9A'
HINT_MINE_BORDER = '#C62828'
HINT_GUESS_BG = '#FFE082'
HINT_GUESS_BORDER = '#F9A825'

MINE_TEXT = '💣'
FLAG_TEXT = '🚩'
QUESTION_TEXT = '❓'
WRONG_FLAG_TEXT = '❌'


def rgb_to_hex(rgb):
    return '#%02X%02X%02X' % rgb


def number_color(value):
    """数字对应的 CSS 颜色; 非 1-8 走兜底色, 不再 KeyError"""
    return rgb_to_hex(NUMBER_COLORS_RGB.get(value, UNKNOWN_NUMBER_RGB))


def qcolor(value):
    """board_analyzer 按 RGB 三元组做像素匹配时用"""
    from PySide6.QtGui import QColor
    r, g, b = NUMBER_COLORS_RGB.get(value, UNKNOWN_NUMBER_RGB)
    return QColor(r, g, b)


# 未翻开格子的底色 + 悬停/按下反馈
CELL_QSS = f"""
QPushButton {{
    background-color: {HIDDEN_BG};
    border: 1px solid {HIDDEN_BORDER};
    border-radius: 4px;
}}
QPushButton:hover {{
    background-color: {HIDDEN_HOVER_BG};
}}
QPushButton:pressed {{
    background-color: {HIDDEN_PRESSED_BG};
}}
"""


def revealed_qss(color):
    return (f'background-color: {REVEALED_BG};'
            f'border: 1px solid {REVEALED_BORDER};'
            f'border-radius: 4px;'
            f'color: {color};')


# 已翻开格子的样式缓存: 底色/边框一致, 只有字色不同
REVEALED_QSS = {value: revealed_qss(number_color(value)) for value in range(1, 9)}
REVEALED_ZERO_QSS = revealed_qss(number_color(0))

MINE_QSS = (f'background-color: {REVEALED_BG};'
            f'border: 1px solid {REVEALED_BORDER};'
            f'border-radius: 4px;'
            f'color: {rgb_to_hex(MINE_RGB)};')

WRONG_FLAG_QSS = (f'background-color: {REVEALED_BG};'
                  f'border: 1px solid {REVEALED_BORDER};'
                  f'border-radius: 4px;'
                  f'color: {rgb_to_hex(WRONG_FLAG_RGB)};')

DETONATED_QSS = (f'background-color: {rgb_to_hex(DETONATED_RGB)};'
                 f'border: 1px solid {rgb_to_hex(WRONG_FLAG_RGB)};'
                 f'border-radius: 4px;')


def hint_qss(bg, border):
    return (f'background-color: {bg};'
            f'border: 2px solid {border};'
            f'border-radius: 4px;')


HINT_SAFE_QSS = hint_qss(HINT_SAFE_BG, HINT_SAFE_BORDER)
HINT_MINE_QSS = hint_qss(HINT_MINE_BG, HINT_MINE_BORDER)
HINT_GUESS_QSS = hint_qss(HINT_GUESS_BG, HINT_GUESS_BORDER)
