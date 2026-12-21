#!/usr/bin/env python3
"""Render one 800 x 480 calendar page per day, a month view per month, and the special pages.

Output feeds pack_calendar.py. Pages use only the panel's six pure colors and
text is drawn without anti-aliasing, so quantization keeps every pixel exact.
Lunar dates, solar terms and festivals come from calendar_info.py.
The special pages are fallback.png, battery.png and the Wi-Fi setup pages; the
setup hotspot's name and password are made once and kept in wifi-hotspot.txt.
The setup page carries a QR code for joining the hotspot when the optional
qrcode package is installed.
"""

import argparse
import math
import random
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.exit("Pillow is required: python3 -m pip install --user -r scripts/requirements.txt")

try:
    import qrcode
except ImportError:
    qrcode = None

import calendar_info as info

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / ".build/pages"

WIDTH, HEIGHT = 800, 480
BLACK, WHITE, YELLOW = (0, 0, 0), (255, 255, 255), (255, 255, 0)
RED, BLUE, GREEN = (255, 0, 0), (0, 0, 255), (0, 255, 0)

_SYS = "/System/Library/Fonts/"
_SUP = _SYS + "Supplemental/"
FACES = {
    "song_black": (_SUP + "Songti.ttc", 0),
    "song_bold": (_SUP + "Songti.ttc", 1),
    "hei": (_SYS + "Hiragino Sans GB.ttc", 0),
    "hei_bold": (_SYS + "Hiragino Sans GB.ttc", 2),
    "din": (_SUP + "DIN Condensed Bold.ttf", 0),
    "bodoni": (_SUP + "Bodoni 72.ttc", 2),
    "futura_xb": (_SUP + "Futura.ttc", 4),
    "avenir_demi": (_SYS + "Avenir Next Condensed.ttc", 2),
}
MONTHS_EN = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY",
             "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]
WEEKDAYS_EN = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
MONTHS_CN = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"]
# Month-view grid area. The firmware frames today's cell from the same numbers
# (kMonthGrid* in epaper_calendar.ino; test_pack_calendar.py checks they match).
MONTH_GRID_LEFT, MONTH_GRID_RIGHT, MONTH_GRID_TOP, MONTH_GRID_BOTTOM = 40, 760, 116, 436

_font_cache = {}


def font(face, size):
    key = (face, size)
    if key not in _font_cache:
        path, index = FACES[face]
        _font_cache[key] = ImageFont.truetype(path, size, index=index)
    return _font_cache[key]


def canvas(color=WHITE):
    image = Image.new("RGB", (WIDTH, HEIGHT), color)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # No anti-aliasing: every pixel stays one of the six colors.
    return image, draw


def vertical(draw, x, y, text, face, size, fill, spacing=1.08):
    """Top-to-bottom CJK text centered on column x, starting at y."""
    for i, ch in enumerate(text):
        draw.text((x, y + i * size * spacing + size / 2), ch, font=font(face, size), fill=fill,
                  anchor="mm")


def pill(draw, center, text, face, size, fill, background, pad=(14, 6)):
    left, top, right, bottom = draw.textbbox(center, text, font=font(face, size), anchor="mm")
    draw.rounded_rectangle((left - pad[0], top - pad[1], right + pad[0], bottom + pad[1]),
                           radius=(bottom - top) // 2 + pad[1], fill=background)
    draw.text(center, text, font=font(face, size), fill=fill, anchor="mm")


def next_major(today, lookahead):
    for later in lookahead:
        if later.day > today.day and later.major:
            return later
    return None


# --- Style: almanac (黄历) -------------------------------------------------

def almanac(today, lookahead, month):
    image, draw = canvas()
    accent = RED if today.weekend or today.major else BLACK
    d = today.day

    # Header.
    draw.text((40, 44), str(d.year), font=font("bodoni", 34), fill=BLACK, anchor="ls")
    draw.text((400, 44), f"{MONTHS_CN[d.month - 1]}月  {MONTHS_EN[d.month - 1]}",
              font=font("song_bold", 26), fill=BLACK, anchor="ms")
    draw.text((760, 44), f"{today.lunar.year_name}{today.lunar.zodiac}年",
              font=font("song_bold", 26), fill=BLACK, anchor="rs")
    draw.rectangle((40, 60, 760, 63), fill=BLACK)
    draw.rectangle((40, 67, 760, 67), fill=BLACK)

    # Giant day number and weekday.
    draw.text((300, 268), str(d.day), font=font("bodoni", 300), fill=accent, anchor="mm")
    draw.text((300, 420), f"{today.weekday_name}", font=font("song_black", 34), fill=accent,
              anchor="rs")
    draw.text((312, 420), WEEKDAYS_EN[d.weekday()], font=font("bodoni", 26), fill=accent,
              anchor="ls")

    # Lunar seal: red block with vertical white text.
    seal_text = today.lunar.month_name + today.lunar.day_name
    seal_h = 34 + len(seal_text) * 50
    draw.rectangle((590, 96, 680, 96 + seal_h), fill=RED)
    vertical(draw, 635, 113, seal_text, "song_black", 46, WHITE)
    draw.text((635, 96 + seal_h + 30), "农历", font=font("song_bold", 22), fill=BLACK,
              anchor="mm")
    if today.highlight:
        pill(draw, (635, 96 + seal_h + 74), today.highlight, "song_black", 28, BLACK, YELLOW)

    # Footer: day of year and countdown to the next major day.
    draw.rectangle((40, 444, 760, 445), fill=BLACK)
    draw.text((40, 468), f"{d.year} 年第 {d.timetuple().tm_yday} 天", font=font("hei", 18),
              fill=BLACK, anchor="ls")
    upcoming = next_major(today, lookahead)
    if upcoming:
        days = (upcoming.day - d).days
        draw.text((760, 468), f"距{upcoming.highlight}还有 {days} 天", font=font("hei_bold", 18),
                  fill=RED, anchor="rs")
    return image


# --- Style: month grid (月历) ---------------------------------------------

def grid(today, lookahead, month):
    image, draw = canvas()
    d = today.day

    # Left panel: yellow block with the day.
    draw.rectangle((0, 0, 270, HEIGHT), fill=YELLOW)
    draw.text((32, 56), f"{d.month:02d}", font=font("din", 44), fill=BLACK, anchor="ls")
    draw.text((84, 56), f"/ {MONTHS_EN[d.month - 1][:3]}", font=font("din", 30), fill=BLACK,
              anchor="ls")
    draw.text((135, 236), f"{d.day:02d}", font=font("din", 250), fill=BLACK, anchor="mm")
    draw.rectangle((32, 330, 238, 333), fill=BLACK)
    draw.text((32, 378), today.weekday_name, font=font("song_black", 36), fill=BLACK, anchor="ls")
    draw.text((32, 418), f"农历{today.lunar.month_name}{today.lunar.day_name}",
              font=font("hei_bold", 22), fill=BLACK, anchor="ls")
    if today.highlight:
        draw.rectangle((32, 432, 32 + 30 * len(today.highlight) + 20, 466), fill=RED)
        draw.text((42, 459), today.highlight, font=font("hei_bold", 24), fill=WHITE, anchor="ls")

    # Right: month header and grid with lunar labels.
    left, cell_w = 300, 68
    draw.text((left, 56), f"{d.year}", font=font("din", 44), fill=BLACK, anchor="ls")
    draw.text((left + 90, 56), f"{MONTHS_CN[d.month - 1]}月", font=font("song_black", 30),
              fill=BLACK, anchor="ls")
    draw.text((left + 7 * cell_w - 12, 56), f"{today.lunar.year_name}{today.lunar.zodiac}年",
              font=font("hei", 20), fill=BLACK, anchor="rs")
    for col, name in enumerate(info.WEEKDAYS):
        draw.text((left + col * cell_w + cell_w / 2, 96), name, font=font("hei_bold", 20),
                  fill=RED if col >= 5 else BLACK, anchor="ms")
    draw.rectangle((left + 6, 106, left + 7 * cell_w - 6, 107), fill=BLACK)

    first_col = month[0].day.weekday()
    rows = (first_col + len(month) + 6) // 7
    row_h = min(62, (HEIGHT - 120 - 10) // rows)
    for item in month:
        index = first_col + item.day.day - 1
        col, row = index % 7, index // 7
        cx = left + col * cell_w + cell_w / 2
        top = 116 + row * row_h
        is_today = item.day == d
        number_color = RED if col >= 5 or item.major else BLACK
        label_color = RED if item.highlight else BLACK
        if is_today:
            draw.rectangle((cx - cell_w / 2 + 3, top, cx + cell_w / 2 - 3, top + row_h - 6),
                           fill=BLACK)
            number_color = label_color = YELLOW
        draw.text((cx, top + 32), str(item.day.day), font=font("din", 32), fill=number_color,
                  anchor="ms")
        label = item.short_label
        draw.text((cx, top + 51), label if len(label) <= 3 else label[:3],
                  font=font("hei", 14), fill=label_color, anchor="ms")
    return image


# --- Style: poster (海报) -------------------------------------------------

def poster(today, lookahead, month):
    d = today.day
    background = RED if today.weekend or today.major else BLUE
    image, draw = canvas(background)

    draw.text((40, 62), f"{d.year}.{d.month:02d}", font=font("din", 46), fill=WHITE, anchor="ls")
    draw.text((760, 58), f"{today.lunar.year_name}{today.lunar.zodiac}年",
              font=font("song_black", 30), fill=WHITE, anchor="rs")

    # Giant number on the left, text block on the right.
    draw.text((210, 236), str(d.day), font=font("futura_xb", 290), fill=WHITE, anchor="mm")
    draw.text((430, 190), today.weekday_name, font=font("song_black", 64), fill=WHITE,
              anchor="ls")
    draw.text((432, 244), f"农历{today.lunar.month_name}{today.lunar.day_name}",
              font=font("song_bold", 34), fill=YELLOW, anchor="ls")
    if today.highlight:
        left, top, right, bottom = draw.textbbox((432, 304), today.highlight,
                                                 font=font("song_black", 40), anchor="ls")
        draw.rectangle((left - 12, top - 10, right + 12, bottom + 10), fill=YELLOW)
        draw.text((432, 304), today.highlight, font=font("song_black", 40), fill=BLACK,
                  anchor="ls")

    # Week strip.
    monday = d - timedelta(days=d.weekday())
    by_day = {m.day: m for m in month + lookahead}
    cell_w, top, bottom = 96, 372, 452
    left = (WIDTH - 7 * cell_w) // 2 + 4
    for i in range(7):
        day = monday + timedelta(days=i)
        x0 = left + i * cell_w
        box = (x0 + 4, top, x0 + cell_w - 4, bottom)
        if day == d:
            draw.rectangle(box, fill=YELLOW)
            fg = BLACK
        else:
            draw.rectangle(box, outline=WHITE, width=2)
            fg = WHITE
        cx = (box[0] + box[2]) / 2
        draw.text((cx, top + 26), info.WEEKDAYS[i], font=font("hei_bold", 18), fill=fg,
                  anchor="ms")
        draw.text((cx, top + 66), str(day.day), font=font("din", 38), fill=fg, anchor="ms")
        item = by_day.get(day)
        if item and item.highlight and day != d:
            draw.rectangle((box[2] - 12, top + 6, box[2] - 6, top + 12), fill=YELLOW)
    return image


STYLES = {"almanac": almanac, "grid": grid, "poster": poster}


# --- Festival pages ----------------------------------------------------------
# Major festivals get their own page in place of the day's style: a series of
# posters sharing one grid. Each uses at most three colors, one large geometric
# motif (often cropped by the edge), Song-style titles with poems set vertically,
# and the date block in the same place. Shapes are drawn without anti-aliasing
# like the text, so pages stay in the six colors and compress well.

MARGIN = 48


def star_points(cx, cy, r, inner=0.4, turn=-90):
    points = []
    for i in range(10):
        radius = r if i % 2 == 0 else r * inner
        angle = math.radians(turn + i * 36)
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


def dot(draw, x, y, r, fill):
    draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def tracked(draw, xy, text, face, size, fill, tracking):
    """Letter-spaced text with its baseline at xy[1], starting at xy[0]."""
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font(face, size), fill=fill, anchor="ls")
        x += draw.textlength(ch, font=font(face, size)) + tracking


def column(draw, x, y, text, face, size, fill, spacing=1.18):
    vertical(draw, x, y, text, face, size, fill, spacing)


def date_block(draw, x, y, today, fg, accent):
    """The shared date block: 2027.02.06 in DIN, then weekday, lunar date and year."""
    d = today.day
    draw.text((x, y), f"{d.year}.{d.month:02d}.{d.day:02d}", font=font("din", 30), fill=accent,
              anchor="ls")
    lunar = today.lunar
    draw.text((x + 138, y - 2), f"{today.weekday_name}　农历{lunar.month_name}{lunar.day_name}　"
              f"{lunar.year_name}{lunar.zodiac}年", font=font("hei", 16), fill=fg, anchor="ls")


def date_stack(draw, x, y, today, fg, accent):
    """The date block right-aligned at x on two lines, for pages whose bottom is taken."""
    d, lunar = today.day, today.lunar
    draw.text((x, y), f"{d.year}.{d.month:02d}.{d.day:02d}", font=font("din", 30), fill=accent,
              anchor="rs")
    draw.text((x, y + 26), f"{today.weekday_name}　农历{lunar.month_name}{lunar.day_name}　"
              f"{lunar.year_name}{lunar.zodiac}年", font=font("hei", 16), fill=fg, anchor="rs")


def burst(draw, cx, cy, r, color, rays=36, step=14, turn=0):
    """Firework made of dots along its rays, smaller toward the tips."""
    for i in range(rays):
        angle = math.radians(turn + i * 360 / rays)
        reach = r * (1 if i % 2 == 0 else 0.78)
        k = 0
        dist = r * 0.18
        while dist < reach:
            size = 3.2 - 2.0 * dist / r
            dot(draw, cx + dist * math.cos(angle), cy + dist * math.sin(angle), max(size, 1.2), color)
            dist += step
            k += 1


def rings(draw, cx, cy, radii, color, gap=16, size=2.6):
    """Concentric rings of evenly spaced dots."""
    for r in radii:
        count = max(8, int(2 * math.pi * r / gap))
        for i in range(count):
            angle = 2 * math.pi * i / count
            dot(draw, cx + r * math.cos(angle), cy + r * math.sin(angle), size, color)


def seigaiha(draw, top, r, color, background):
    """青海波: rows of concentric half circles, each row overlapping the one above."""
    row = 0
    y = top
    while y - r < HEIGHT:
        shift = r if row % 2 else 0
        for x in range(-2 * r + shift, WIDTH + 2 * r, 2 * r):
            draw.pieslice((x - r, y - r, x + r, y + r), 180, 360, fill=background)
            for k in (1.0, 0.72, 0.44, 0.16):
                rr = r * k
                draw.arc((x - rr, y - rr, x + rr, y + rr), 180, 360, fill=color, width=3)
        y += r // 2
        row += 1


def rotated_text(image, center, text, face, size, fill, angle):
    """Draw text rotated by `angle` degrees (counter-clockwise) centered on `center`."""
    f = font(face, size)
    left, top, right, bottom = f.getbbox(text)
    mask = Image.new("L", (right - left + 8, bottom - top + 8), 0)
    md = ImageDraw.Draw(mask)
    md.fontmode = "1"
    md.text((4 - left, 4 - top), text, font=f, fill=255)
    mask = mask.rotate(angle, resample=Image.NEAREST, expand=True)
    image.paste(fill, (int(center[0] - mask.width / 2), int(center[1] - mask.height / 2)), mask)


def new_year_page(today):
    """元旦: the new year in large Bodoni numerals across the lower half, and a red sun."""
    image, draw = canvas()
    year = str(today.day.year)
    # As large as fits between the margins; the whole year stays on the page.
    size = 380
    while draw.textlength(year, font=font("bodoni", size)) > WIDTH - 2 * MARGIN:
        size -= 4
    numerals = font("bodoni", size)
    baseline = HEIGHT - 28
    draw.text((MARGIN, baseline), year[:3], font=numerals, fill=BLACK, anchor="ls")
    x = MARGIN + draw.textlength(year[:3], font=numerals)
    draw.text((x, baseline), year[3:], font=numerals, fill=RED, anchor="ls")
    dot(draw, 676, 120, 64, RED)
    draw.text((MARGIN, 108), "元旦", font=font("song_black", 64), fill=BLACK, anchor="ls")
    tracked(draw, (MARGIN + 2, 140), "NEW YEAR'S DAY", "avenir_demi", 16, BLACK, 4)
    date_block(draw, MARGIN, 192, today, BLACK, RED)
    return image


def new_year_eve_page(today):
    """除夕: a firework of dots on a black night."""
    image, draw = canvas(BLACK)
    burst(draw, 590, 190, 250, YELLOW, rays=40)
    burst(draw, 300, 96, 96, RED, rays=24, step=11, turn=4)
    draw.text((MARGIN, 356), "除夕", font=font("song_black", 120), fill=WHITE, anchor="ls")
    tracked(draw, (MARGIN + 4, 396), "守岁　辞旧迎新", "song_bold", 22, WHITE, 6)
    date_block(draw, MARGIN, 448, today, WHITE, YELLOW)
    return image


def spring_festival_page(today):
    """春节: one enormous 春, cropped by the edges, and a poem in a column."""
    image, draw = canvas(RED)
    draw.text((590, 236), "春", font=font("song_black", 560), fill=YELLOW, anchor="mm")
    tracked(draw, (MARGIN, 66), "SPRING FESTIVAL", "avenir_demi", 15, YELLOW, 4)
    draw.text((MARGIN, 132), f"{today.lunar.zodiac}年大吉", font=font("song_black", 44), fill=YELLOW,
              anchor="ls")
    column(draw, MARGIN + 18, 168, "爆竹声中一岁除", "song_bold", 24, YELLOW)
    column(draw, MARGIN + 58, 168, "春风送暖入屠苏", "song_bold", 24, YELLOW)
    column(draw, MARGIN + 92, 302, "王安石", "hei", 13, YELLOW)
    date_block(draw, MARGIN, 452, today, YELLOW, YELLOW)
    return image


def lantern_shape(draw, cx, top, w, h, string, body, trim):
    draw.line((cx, 0, cx, top), fill=string, width=2)
    draw.rectangle((cx - w * 0.28, top, cx + w * 0.28, top + 6), fill=trim)
    draw.rounded_rectangle((cx - w / 2, top + 6, cx + w / 2, top + 6 + h), radius=int(w * 0.45),
                           fill=body)
    draw.rectangle((cx - w * 0.28, top + 6 + h, cx + w * 0.28, top + 12 + h), fill=trim)
    draw.line((cx, top + 12 + h, cx, top + 40 + h), fill=trim, width=3)


def lantern_festival_page(today):
    """元宵节: red lanterns in front of the first full moon."""
    image, draw = canvas(BLUE)
    dot(draw, 610, 300, 210, WHITE)
    for cx, top in ((470, 112), (560, 196), (650, 150), (740, 236)):
        lantern_shape(draw, cx, top, 56, 70, YELLOW, RED, YELLOW)
    draw.text((MARGIN, 210), "元宵", font=font("song_black", 110), fill=WHITE, anchor="ls")
    tracked(draw, (MARGIN + 4, 256), "东风夜放花千树", "song_bold", 24, WHITE, 4)
    draw.text((MARGIN + 4, 286), "辛弃疾《青玉案·元夕》", font=font("hei", 14), fill=YELLOW, anchor="ls")
    date_block(draw, MARGIN, 448, today, WHITE, YELLOW)
    return image


def qingming_page(today):
    """清明: a curtain of willow strands, the poem in columns."""
    image, draw = canvas()
    for i, x in enumerate(range(330, 800, 20)):
        length = 150 + 120 * (0.5 + 0.5 * math.sin(i * 0.55)) + 40 * math.sin(i * 1.7)
        draw.line((x, 0, x + 6, length), fill=GREEN, width=2)
        for j in range(30, int(length) - 10, 30):
            side = 1 if (i + j // 30) % 2 else -1
            ly = j
            lx = x + 6 * ly / length
            draw.line((lx, ly, lx + side * 7, ly + 9), fill=GREEN, width=2)
    column(draw, MARGIN + 50, 54, "清明", "song_black", 100, BLACK, spacing=1.0)
    column(draw, MARGIN + 170, 60, "清明时节雨纷纷", "song_bold", 26, BLACK)
    column(draw, MARGIN + 130, 60, "路上行人欲断魂", "song_bold", 26, BLACK)
    column(draw, MARGIN + 210, 60, "杜牧", "hei", 14, GREEN)
    date_block(draw, MARGIN, 452, today, BLACK, GREEN)
    return image


def labour_day_page(today):
    """劳动节: a constructivist poster, red band on the diagonal."""
    image, draw = canvas()
    draw.polygon([(0, 352), (800, 132), (800, 256), (0, 476)], fill=RED)
    angle = math.degrees(math.atan2(220, 800))
    rotated_text(image, (430, 302), "劳动最光荣", "song_black", 68, WHITE, angle)
    draw.text((MARGIN - 4, 210), "5.1", font=font("futura_xb", 190), fill=BLACK, anchor="ls")
    tracked(draw, (MARGIN, 252), "劳动节　LABOUR DAY", "hei_bold", 18, BLACK, 3)
    date_stack(draw, 752, 420, today, BLACK, BLACK)
    return image


def dragon_boat_page(today):
    """端午节: 青海波 waves and a slim dragon boat."""
    image, draw = canvas()
    seigaiha(draw, 336, 44, BLUE, WHITE)
    draw.polygon([(380, 300), (730, 300), (704, 322), (404, 322)], fill=RED)
    draw.polygon([(730, 300), (760, 254), (776, 258), (748, 306)], fill=RED)
    draw.polygon([(380, 300), (354, 272), (366, 304)], fill=RED)
    for x in range(430, 700, 30):
        dot(draw, x, 290, 7, BLACK)
    draw.text((MARGIN, 150), "端午", font=font("song_black", 110), fill=BLACK, anchor="ls")
    tracked(draw, (MARGIN + 4, 194), "五月五日午，赠我一枝艾", "song_bold", 22, BLACK, 2)
    draw.text((MARGIN + 4, 222), "文天祥《端午即事》", font=font("hei", 14), fill=BLUE, anchor="ls")
    date_stack(draw, 752, 66, today, BLACK, RED)
    return image


def qixi_page(today):
    """七夕: a bridge of white dots between two stars."""
    image, draw = canvas(BLUE)
    for x, y in scatter(77, 26, (300, 20, 790, 420)):
        dot(draw, x, y, 1.5, WHITE)
    cx, cy, rx, ry = 530, 360, 220, 190
    for i in range(37):
        angle = math.radians(180 + i * 5)
        dot(draw, cx + rx * math.cos(angle), cy + ry * math.sin(angle), 3, WHITE)
    for sx in (cx - rx, cx + rx):
        draw.polygon(star_points(sx, cy, 16), fill=YELLOW)
    draw.text((MARGIN, 200), "七夕", font=font("song_black", 110), fill=WHITE, anchor="ls")
    tracked(draw, (MARGIN + 4, 252), "金风玉露一相逢", "song_bold", 24, WHITE, 4)
    tracked(draw, (MARGIN + 4, 288), "便胜却人间无数", "song_bold", 24, WHITE, 4)
    draw.text((MARGIN + 4, 318), "秦观《鹊桥仙》", font=font("hei", 14), fill=YELLOW, anchor="ls")
    date_block(draw, MARGIN, 448, today, WHITE, YELLOW)
    return image


def mid_autumn_page(today):
    """中秋节: a huge moon cropped by the edge, thin clouds across it."""
    image, draw = canvas(BLUE)
    dot(draw, 650, 260, 220, YELLOW)
    for x0, x1, y in ((470, 730, 214), (530, 800, 236), (440, 660, 258)):
        draw.rounded_rectangle((x0, y, x1, y + 8), radius=4, fill=WHITE)
    column(draw, MARGIN + 50, 50, "中秋", "song_black", 100, WHITE, spacing=1.0)
    column(draw, MARGIN + 170, 56, "但愿人长久", "song_bold", 26, WHITE)
    column(draw, MARGIN + 130, 56, "千里共婵娟", "song_bold", 26, WHITE)
    column(draw, MARGIN + 210, 56, "苏轼", "hei", 14, YELLOW)
    date_block(draw, MARGIN, 448, today, WHITE, YELLOW)
    return image


def national_day_page(today):
    """国庆节: concentric rings of dots, like a firework seen from afar."""
    image, draw = canvas(RED)
    rings(draw, 660, 230, range(34, 262, 24), YELLOW)
    dot(draw, 660, 230, 12, YELLOW)
    draw.text((MARGIN, 200), "国庆", font=font("song_black", 120), fill=YELLOW, anchor="ls")
    years = today.day.year - 1949
    tracked(draw, (MARGIN + 4, 246), f"庆祝中华人民共和国成立 {years} 周年", "song_bold", 20, YELLOW, 2)
    draw.text((MARGIN + 2, 300), f"1949 — {today.day.year}", font=font("din", 34), fill=WHITE,
              anchor="ls")
    date_block(draw, MARGIN, 448, today, YELLOW, WHITE)
    return image


def christmas_page(today):
    """圣诞节: a tree of green stripes with a few red ornaments."""
    image, draw = canvas()
    cx, top, bottom = 600, 92, 392
    for i, y in enumerate(range(top, bottom, 14)):
        half = 14 + (y - top) * 0.5
        draw.rectangle((cx - half, y, cx + half, y + 7), fill=GREEN)
    draw.rectangle((cx - 4, bottom, cx + 4, bottom + 26), fill=BLACK)
    draw.polygon(star_points(cx, top - 22, 18), fill=YELLOW)
    for ox, oy in ((574, 176), (640, 246), (548, 318), (668, 360), (612, 302)):
        dot(draw, ox, oy, 7, RED)
    draw.text((MARGIN - 4, 170), "Merry", font=font("bodoni", 92), fill=BLACK, anchor="ls")
    draw.text((MARGIN - 4, 260), "Christmas", font=font("bodoni", 80), fill=BLACK, anchor="ls")
    tracked(draw, (MARGIN, 306), "圣诞快乐", "song_bold", 26, RED, 8)
    date_block(draw, MARGIN, 448, today, BLACK, RED)
    return image


def scatter(seed, count, box):
    """Deterministic pseudo-random points inside box (left, top, right, bottom)."""
    rng = random.Random(seed)
    return [(rng.uniform(box[0], box[2]), rng.uniform(box[1], box[3])) for _ in range(count)]


FESTIVAL_PAGES = {
    "元旦": new_year_page, "除夕": new_year_eve_page, "春节": spring_festival_page,
    "元宵节": lantern_festival_page, "清明": qingming_page, "劳动节": labour_day_page,
    "端午节": dragon_boat_page, "七夕": qixi_page, "中秋节": mid_autumn_page,
    "国庆节": national_day_page, "圣诞节": christmas_page,
}


def festival_name(today):
    """The day's festival with its own page, or None. 清明 is a solar term, not in `festivals`."""
    for name in today.festivals + [today.term]:
        if name in FESTIVAL_PAGES:
            return name
    return None


def festival_page(today):
    """The festival design for this day, or None."""
    name = festival_name(today)
    return FESTIVAL_PAGES[name](today) if name else None


def render_month(year, month):
    """Whole-month view (YYYY-MM.png), in the almanac style; the firmware's month key shows it
    and draws a frame around today's cell."""
    days = info.month_days(year, month)
    first, last = days[0], days[-1]
    image, draw = canvas()

    draw.text((40, 44), str(year), font=font("bodoni", 34), fill=BLACK, anchor="ls")
    draw.text((400, 44), f"{MONTHS_CN[month - 1]}月  {MONTHS_EN[month - 1]}",
              font=font("song_bold", 26), fill=BLACK, anchor="ms")
    draw.text((760, 44), f"{first.lunar.year_name}{first.lunar.zodiac}年",
              font=font("song_bold", 26), fill=BLACK, anchor="rs")
    draw.rectangle((40, 60, 760, 63), fill=BLACK)
    draw.rectangle((40, 67, 760, 67), fill=BLACK)

    left, cell_w = MONTH_GRID_LEFT, (MONTH_GRID_RIGHT - MONTH_GRID_LEFT) / 7
    for col, name in enumerate(info.WEEKDAYS):
        draw.text((left + (col + 0.5) * cell_w, 100), name, font=font("song_bold", 22),
                  fill=RED if col >= 5 else BLACK, anchor="ms")
    draw.rectangle((40, 110, 760, 110), fill=BLACK)

    first_col = first.day.weekday()
    rows = (first_col + len(days) + 6) // 7
    top0, row_h = MONTH_GRID_TOP, (MONTH_GRID_BOTTOM - MONTH_GRID_TOP) / rows
    for item in days:
        index = first_col + item.day.day - 1
        col, row = index % 7, index // 7
        cx, top = left + (col + 0.5) * cell_w, top0 + row * row_h
        if item.major:
            draw.rectangle((cx - cell_w / 2 + 4, top + 3, cx + cell_w / 2 - 4, top + row_h - 3),
                           fill=YELLOW)
        number_color = RED if col >= 5 or item.major else BLACK
        draw.text((cx, top + row_h * 0.56), str(item.day.day),
                  font=font("bodoni", 34 if rows == 5 else 30), fill=number_color, anchor="ms")
        label = item.short_label
        draw.text((cx, top + row_h * 0.88), label if len(label) <= 4 else label[:4],
                  font=font("hei", 15), fill=RED if item.highlight else BLACK, anchor="ms")

    draw.rectangle((40, 444, 760, 445), fill=BLACK)
    draw.text((40, 468), f"农历 {first.lunar.month_name}{first.lunar.day_name} 至 "
              f"{last.lunar.month_name}{last.lunar.day_name}", font=font("hei", 18), fill=BLACK,
              anchor="ls")
    terms = " · ".join(f"{d.term} {d.day.day} 日" for d in days if d.term)
    draw.text((760, 468), terms, font=font("hei_bold", 18), fill=RED, anchor="rs")
    return image


def render_fallback():
    """Shown when the clock is unset (a day without a page gets the firmware's basic page
    instead, scripts/basic_page.py); matches the almanac style."""
    image, draw = canvas()
    draw.text((40, 44), "电子日历", font=font("song_black", 30), fill=BLACK, anchor="ls")
    draw.rectangle((40, 60, 760, 63), fill=BLACK)
    draw.rectangle((40, 67, 760, 67), fill=BLACK)

    draw.rectangle((70, 120, 160, 120 + 34 + 4 * 50), fill=RED)
    vertical(draw, 115, 137, "等待校时", "song_black", 46, WHITE)

    draw.text((210, 190), "还不知道今天是几号", font=font("song_black", 44), fill=BLACK,
              anchor="ls")
    draw.text((210, 240), "时钟没有设置，或时钟模块断过电", font=font("hei_bold", 26), fill=RED,
              anchor="ls")
    draw.text((210, 312), "长按最右键 3 秒配网会自动校时，或连接电脑后运行：", font=font("hei", 22),
              fill=BLACK, anchor="ls")
    pill(draw, (420, 360), "python3 scripts/set_rtc.py", "din", 32, BLACK, YELLOW, pad=(18, 8))

    draw.rectangle((40, 444, 760, 445), fill=BLACK)
    draw.text((760, 468), "其余命令见 README", font=font("hei", 18), fill=BLACK, anchor="rs")
    return image


def render_battery():
    """Shown once when the battery runs low; the device then sleeps until a restart after charging."""
    image, draw = canvas()
    draw.text((40, 44), "电子日历", font=font("song_black", 30), fill=BLACK, anchor="ls")
    draw.rectangle((40, 60, 760, 63), fill=BLACK)
    draw.rectangle((40, 67, 760, 67), fill=BLACK)

    draw.rectangle((70, 120, 160, 120 + 34 + 4 * 50), fill=RED)
    vertical(draw, 115, 137, "电量不足", "song_black", 46, WHITE)

    # A nearly empty battery.
    draw.rounded_rectangle((210, 110, 330, 166), radius=8, outline=BLACK, width=5)
    draw.rectangle((330, 126, 340, 150), fill=BLACK)
    draw.rectangle((219, 119, 237, 157), fill=RED)

    draw.text((210, 236), "请给电池充电", font=font("song_black", 52), fill=BLACK, anchor="ls")
    draw.text((210, 282), "日历已停止更新，屏幕上的日期不再变化", font=font("hei_bold", 26),
              fill=RED, anchor="ls")
    draw.text((210, 340), "用侧面的 USB-C 口给电池充电，充好后按一下开发板的 RST，", font=font("hei", 22),
              fill=BLACK, anchor="ls")
    draw.text((210, 374), "日历会重新显示今天的页面。", font=font("hei", 22), fill=BLACK,
              anchor="ls")

    draw.rectangle((40, 444, 760, 445), fill=BLACK)
    draw.text((760, 468), "没有时钟模块时，断电后需要重新校时", font=font("hei", 18), fill=BLACK,
              anchor="rs")
    return image


HOTSPOT_FILE = "wifi-hotspot.txt"  # HOTSPOT_FILE in pack_calendar.py
# No 0/O, 1/l/i: the password may have to be typed from the panel.
PASSWORD_CHARS = "abcdefghjkmnpqrstuvwxyz23456789"


def hotspot(directory):
    """(name, password) of the setup hotspot, made on first use and then kept, so pages and
    data generated later still match a device that was flashed earlier."""
    path = directory / HOTSPOT_FILE
    if not path.exists():
        name = f"Calendar-{secrets.token_hex(2).upper()}"
        password = "".join(secrets.choice(PASSWORD_CHARS) for _ in range(8))
        path.write_text(f"{name}\n{password}\n", encoding="utf-8")
    name, password = path.read_text(encoding="utf-8").split()
    return name, password


def wifi_qr(draw, box, name, password):
    """QR code a phone camera reads as "join this Wi-Fi", fitted into box; False without qrcode."""
    if qrcode is None:
        return False
    escape = lambda text: "".join("\\" + c if c in '\\;,:"' else c for c in text)
    code = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(f"WIFI:S:{escape(name)};T:WPA;P:{escape(password)};;")
    matrix = code.get_matrix()
    left, top, right, bottom = box
    cell = min(right - left, bottom - top) // len(matrix)
    x0 = left + (right - left - cell * len(matrix)) // 2
    y0 = top + (bottom - top - cell * len(matrix)) // 2
    for row, line in enumerate(matrix):
        for col, dark in enumerate(line):
            if dark:
                draw.rectangle((x0 + col * cell, y0 + row * cell,
                                x0 + (col + 1) * cell - 1, y0 + (row + 1) * cell - 1), fill=BLACK)
    return True


def special_frame(title):
    """Header, footer rule and the red vertical title block shared by the special pages."""
    image, draw = canvas()
    draw.text((40, 44), "电子日历", font=font("song_black", 30), fill=BLACK, anchor="ls")
    draw.rectangle((40, 60, 760, 63), fill=BLACK)
    draw.rectangle((40, 67, 760, 67), fill=BLACK)
    draw.rectangle((70, 120, 160, 120 + 34 + 4 * 50), fill=RED)
    vertical(draw, 115, 137, title, "song_black", 46, WHITE)
    draw.rectangle((40, 444, 760, 445), fill=BLACK)
    return image, draw


def render_wifi_setup(name, password):
    """Shown while the setup hotspot is up (hold the rightmost key 3 s)."""
    image, draw = special_frame("连接网络")
    # The QR code sits right of the title and the hotspot details, above the steps.
    has_qr = wifi_qr(draw, (584, 92, 760, 268), name, password)
    if has_qr:
        draw.text((672, 298), "相机扫码连接热点", font=font("hei", 18), fill=BLACK, anchor="ms")

    draw.text((200, 152), "用手机连接日历的热点", font=font("song_black", 34), fill=BLACK, anchor="ls")
    for y, label, value in ((216, "热点", name), (272, "密码", password)):
        draw.text((200, y), label, font=font("hei_bold", 24), fill=BLACK, anchor="ls")
        left, top, right, bottom = draw.textbbox((262, y), value, font=font("din", 38), anchor="ls")
        draw.rounded_rectangle((left - 12, top - 8, right + 12, bottom + 6), radius=8, fill=YELLOW)
        draw.text((262, y), value, font=font("din", 38), fill=BLACK, anchor="ls")
    steps = ("1. 扫右边的二维码，或在 Wi-Fi 设置里手动连接" if has_qr
             else "1. 在手机的 Wi-Fi 设置里连接上面的热点",
             "2. 配网网页会自动弹出；没弹出就打开 192.168.4.1",
             "3. 选择家里的 Wi-Fi（2.4 GHz），填写密码")
    for i, line in enumerate(steps):
        draw.text((200, 336 + i * 34), line, font=font("hei", 21), fill=BLACK, anchor="ls")

    draw.text((760, 468), "5 分钟内有效 · 按“今天”键取消", font=font("hei", 18), fill=RED, anchor="rs")
    return image


def render_wifi_ok():
    """Shown for two minutes after a network was saved."""
    image, draw = special_frame("配网成功")
    # A Wi-Fi fan.
    for i, r in enumerate((66, 46, 26)):
        draw.arc((270 - r, 168 - r, 270 + r, 168 + r), 225, 315, fill=BLACK if i else BLUE, width=10)
    draw.ellipse((262, 160, 278, 176), fill=BLACK)
    draw.text((210, 246), "Wi-Fi 已保存", font=font("song_black", 52), fill=BLACK, anchor="ls")
    draw.text((210, 292), "测试连接成功，以后会用它联网", font=font("hei_bold", 26), fill=RED, anchor="ls")
    draw.text((210, 350), "两分钟后回到今天的页面，也可以按“今天”键。", font=font("hei", 22),
              fill=BLACK, anchor="ls")
    draw.text((210, 384), "以后要换 Wi-Fi：长按最右边的键 3 秒。", font=font("hei", 22),
              fill=BLACK, anchor="ls")
    draw.text((760, 468), "Wi-Fi 信息存在日历里，不会上传", font=font("hei", 18), fill=BLACK,
              anchor="rs")
    return image


def render_range(start, days, style, festivals=True):
    """Yield (date, image, festival name or None) for each day, sharing calendar lookups.
    Major festivals get their own page unless `festivals` is false."""
    lookahead = info.build(start, days + 400)
    months = {}
    for offset in range(days):
        today = lookahead[offset]
        key = (today.day.year, today.day.month)
        if key not in months:
            months[key] = info.month_days(*key)
        name = festival_name(today)
        page = FESTIVAL_PAGES[name](today) if festivals and name else None
        if page is None:
            page = STYLES[style](today, lookahead[offset + 1:offset + 400], months[key])
        yield today.day, page, name


def write_festivals(path, start, days, found):
    """Merge this run's festival days into festivals.txt (read by pack_calendar.py), replacing
    whatever the file said about the days just generated. festivals.js carries the same list
    for preview/calendar.html, which cannot fetch() files when opened from disk."""
    end = start + timedelta(days=days)
    entries = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                day, _, name = line.partition(" ")
                if not start <= date.fromisoformat(day) < end:
                    entries[day] = name
    entries.update({day.isoformat(): name for day, name in found})
    path.write_text("# Days the festival keys jump between (generate_pages.py).\n" +
                    "".join(f"{day} {entries[day]}\n" for day in sorted(entries)), encoding="utf-8")
    keys = ", ".join(day.replace("-", "") for day in sorted(entries))
    path.with_suffix(".js").write_text(f"window.FESTIVALS = [{keys}];\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start", type=date.fromisoformat, default=date.today(),
                        help="first day, YYYY-MM-DD (default: today)")
    parser.add_argument("--days", type=int, default=365, help="number of days (default: 365)")
    parser.add_argument("--style", choices=sorted(STYLES), default="almanac")
    parser.add_argument("--no-festivals", dest="festivals", action="store_false",
                        help="use the day's style on festivals too")
    args = parser.parse_args(argv)

    try:
        for face in FACES:
            font(face, 12)
    except OSError as error:
        parser.exit(1, f"error: missing macOS font: {error}\n")

    args.output.mkdir(parents=True, exist_ok=True)
    render_fallback().save(args.output / "fallback.png")
    render_battery().save(args.output / "battery.png")
    render_wifi_setup(*hotspot(args.output)).save(args.output / "wifi-setup.png")
    render_wifi_ok().save(args.output / "wifi-ok.png")
    if qrcode is None:
        print("note: no QR code on wifi-setup.png; install it with "
              "python3 -m pip install --user qrcode", file=sys.stderr)
    months, found = set(), []
    for day, image, festival in render_range(args.start, args.days, args.style, args.festivals):
        image.save(args.output / f"{day.isoformat()}.png")
        months.add((day.year, day.month))
        if festival:
            found.append((day, festival))
    write_festivals(args.output / "festivals.txt", args.start, args.days, found)
    for year, month in sorted(months):
        render_month(year, month).save(args.output / f"{year}-{month:02d}.png")
    last = args.start + timedelta(days=args.days - 1)
    print(f"wrote {args.days} {args.style} pages ({args.start} .. {last}), {len(months)} month "
          f"views, the special pages and {len(found)} festival days to {args.output}")


if __name__ == "__main__":
    main()
