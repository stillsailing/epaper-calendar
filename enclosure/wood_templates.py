#!/usr/bin/env python3
"""1:1 cutting templates for the wooden frame (docs/wood-frame.md).

Writes A4 landscape pages as SVG to .build/enclosure/wood/ and joins them into
enclosure/wood-templates.pdf with rsvg-convert (brew install librsvg). Print at
100 % / actual size and check the 100 mm bar on each page.

Units: mm. Parts are drawn as seen from the back (the side the boards are on);
+x is right, +y is up, the origin is the box centre. The layout follows the
placeholders of enclosure/calendar_frame.scad; values marked "placeholder" are
not measured.
"""

import argparse
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Sheet stock: 3 mm basswood plywood for every flat part; 10 x 10 mm sticks.
T = 3.0
STICK = 10.0

# Box: front board, four walls glued on its back, corner blocks, screwed-on back.
OUTER_W, OUTER_H = 200.0, 140.0
DEPTH = 30.0                      # wall width = inside depth, front board to back cover
CAV_W, CAV_H = OUTER_W - 2 * T, OUTER_H - 2 * T

# Panel (measured) and its active area (datasheet; centred is a placeholder).
PANEL_W, PANEL_H = 170.2, 111.2
ACTIVE_W, ACTIVE_H = 160.0, 96.0
ACTIVE_DX, ACTIVE_DY = 0.0, 0.0   # active-area centre minus panel centre: placeholder
WINDOW_MARGIN = 0.8
PANEL_CLEAR = 0.5                 # stops sit this far outside the panel

# Stack behind the front board: panel 0.91 + 2 mm foam fill the stops' 3 mm.
FOAM = 2.0
STOP_W = 5.0
Z_PLATE = T                       # plate front face, from the front board's back
Z_PLATE_BACK = Z_PLATE + T
POST_LEN = DEPTH - Z_PLATE_BACK   # posts glued on the plate, pressed by the back cover

# Flex cable: bottom edge, middle, 30 mm wide (user, 2026-12-03).
FPC_W = 30.0
FPC_REACH = 15.0                  # plate notch reaches this far behind the panel

# Boards on the plate and parts on the back cover (placeholders, from the .scad).
ESP32 = (66, 52, -60, 15)         # w, h, x, y; USB-C on its left edge (seen from the back)
DESPI = (32, 42, 0, -24)
DS3231 = (38, 22, 50, 22)
STANDOFF = 5.0
ESP32_USB_Z = Z_PLATE_BACK + STANDOFF + 1.6 + 3.2 / 2
PROG_SLOT = (30.0, 9.0)           # programming slot in the left wall: length, height
BATTERY = (50, 34, -50, -43)      # on the back cover
POWER = (45, 30, 72, -20)         # on the back cover; USB-C on its right edge
POWER_USB_Z = DEPTH - 1 - 1.6 - 3.2 / 2  # tape, PCB, half the receptacle
USB_PLUG_H = 7.0
CHARGE_SLOT_W = 24.0
CHARGE_SLOT_D = DEPTH - (POWER_USB_Z - USB_PLUG_H / 2 - 0.5)

# Button module HS-KEY7P on the top wall (placeholders; mark from the module).
KEY_PITCH = 20.0
KEY_COUNT = 7
KEY_HOLE_D = 7.0                  # lets the switch body in so the stem reaches out
KEY_Z = 18.0                      # key centre from the wall's front edge
KEYPAD_HOLES_DX = 29.0            # the module's two mounting holes, from its centre

POSTS = [(sx * 85, sy * 50) for sx in (-1, 1) for sy in (1, -1)]
CORNER = (CAV_W / 2 - STICK / 2, CAV_H / 2 - STICK / 2)  # corner block centres

POCKET_W, POCKET_H = PANEL_W + 2 * PANEL_CLEAR, PANEL_H + 2 * PANEL_CLEAR
PLATE_W, PLATE_H = round(POCKET_W + 2 * STOP_W), round(POCKET_H + 2 * STOP_W)
PLATE_NOTCH = 5.0                 # plate corners cut back to clear the corner blocks
FPC_NOTCH = (FPC_W + 4, PLATE_H / 2 - PANEL_H / 2 + FPC_REACH)
WINDOW = (ACTIVE_W + 2 * WINDOW_MARGIN, ACTIVE_H + 2 * WINDOW_MARGIN)

# Stops: (length, x, y, vertical) around the panel, clear of the FPC and corners.
STOPS = [
    (150, 0, POCKET_H / 2 + STOP_W / 2, False),
    (55, -47.5, -(POCKET_H / 2 + STOP_W / 2), False),
    (55, 47.5, -(POCKET_H / 2 + STOP_W / 2), False),
    (90, -(POCKET_W / 2 + STOP_W / 2), 0, True),
    (90, POCKET_W / 2 + STOP_W / 2, 0, True),
]

PAGE_W, PAGE_H = 297.0, 210.0
FONT = "PingFang SC, Hiragino Sans GB, sans-serif"

CSS = """
.cut { fill: none; stroke: #000; stroke-width: 0.3; }
.hole { fill: none; stroke: #c00; stroke-width: 0.3; }
.ref { fill: none; stroke: #777; stroke-width: 0.25; stroke-dasharray: 2 1.2; }
.glue { fill: #e9e2d0; stroke: #a08a55; stroke-width: 0.25; }
.dim { stroke: #2a5db0; stroke-width: 0.2; fill: none; }
.dimt { fill: #2a5db0; font-size: 2.8px; }
.t { font-size: 3.2px; fill: #000; }
.ts { font-size: 2.6px; fill: #444; }
.tr { font-size: 2.6px; fill: #777; }
.h1 { font-size: 6px; font-weight: bold; }
.h2 { font-size: 4.2px; font-weight: bold; }
"""


def fmt(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


class Page:
    def __init__(self, title, note=""):
        self.items = []
        self.text(12, 14, title, "h1")
        if note:
            self.text(12, 20.5, note, "ts")
        self.scale_bar(12, PAGE_H - 9)

    def add(self, s):
        self.items.append(s)

    def text(self, x, y, s, cls="t", anchor="start", rotate=0):
        rot = f' transform="rotate({rotate} {x:.2f} {y:.2f})"' if rotate else ""
        s = s.replace("&", "&amp;").replace("<", "&lt;")
        self.add(f'<text x="{x:.2f}" y="{y:.2f}" class="{cls}" text-anchor="{anchor}"{rot}>{s}</text>')

    def scale_bar(self, x, y):
        self.add(f'<path class="cut" d="M{x} {y}h100M{x} {y - 2}v4M{x + 100} {y - 2}v4M{x + 50} {y - 1.2}v2.4"/>')
        self.text(x + 102, y + 1, "100 mm：打印后量这条线，不是 100 mm 就别用", "ts")

    def svg(self):
        body = "\n".join(self.items)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{PAGE_W}mm" height="{PAGE_H}mm" '
                f'viewBox="0 0 {PAGE_W} {PAGE_H}" font-family="{FONT}">\n<style>{CSS}</style>\n'
                f'<rect width="{PAGE_W}" height="{PAGE_H}" fill="#fff"/>\n{body}\n</svg>\n')


class Part:
    """Draws in part coordinates (origin at the centre, y up) onto a page."""

    def __init__(self, page, cx, cy):
        self.p, self.cx, self.cy = page, cx, cy

    def X(self, x):
        return self.cx + x

    def Y(self, y):
        return self.cy - y

    def rect(self, w, h, x=0, y=0, cls="cut"):
        self.p.add(f'<rect class="{cls}" x="{self.X(x - w / 2):.2f}" y="{self.Y(y + h / 2):.2f}" '
                   f'width="{w:.2f}" height="{h:.2f}"/>')

    def poly(self, pts, cls="cut"):
        d = " ".join(f"{self.X(x):.2f},{self.Y(y):.2f}" for x, y in pts)
        self.p.add(f'<polygon class="{cls}" points="{d}"/>')

    def hole(self, x, y, d):
        X, Y, r = self.X(x), self.Y(y), d / 2
        self.p.add(f'<circle class="hole" cx="{X:.2f}" cy="{Y:.2f}" r="{r:.2f}"/>'
                   f'<path class="hole" d="M{X - r - 1.5:.2f} {Y:.2f}h{d + 3:.2f}M{X:.2f} {Y - r - 1.5:.2f}v{d + 3:.2f}"/>')

    def slot(self, x, y, length, height, vertical=True):
        w, h = (height, length) if vertical else (length, height)
        self.p.add(f'<rect class="hole" x="{self.X(x - w / 2):.2f}" y="{self.Y(y + h / 2):.2f}" '
                   f'width="{w:.2f}" height="{h:.2f}" rx="{height / 2:.2f}"/>')

    def label(self, x, y, s, cls="ts", anchor="middle", rotate=0):
        self.p.text(self.X(x), self.Y(y), s, cls, anchor, rotate)

    def hdim(self, x1, x2, y, label=None):
        """Horizontal dimension at part height y."""
        X1, X2, Y = self.X(x1), self.X(x2), self.Y(y)
        self.p.add(f'<path class="dim" d="M{X1:.2f} {Y - 1.5:.2f}v3M{X2:.2f} {Y - 1.5:.2f}v3M{X1:.2f} {Y:.2f}H{X2:.2f}"/>')
        self.p.text((X1 + X2) / 2, Y - 0.8, label or fmt(abs(x2 - x1)), "dimt", "middle")

    def vdim(self, y1, y2, x, label=None):
        X, Y1, Y2 = self.X(x), self.Y(y1), self.Y(y2)
        self.p.add(f'<path class="dim" d="M{X - 1.5:.2f} {Y1:.2f}h3M{X - 1.5:.2f} {Y2:.2f}h3M{X:.2f} {Y1:.2f}V{Y2:.2f}"/>')
        self.p.text(X - 0.8, (Y1 + Y2) / 2, label or fmt(abs(y2 - y1)), "dimt", "middle", -90)


def box(w, h, x, y):
    return [(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y + h / 2), (x - w / 2, y + h / 2)]


def page_overview():
    p = Page("木框图纸（占位尺寸）",
             "按占位尺寸画的第一版。显示区位置、按键、USB 高度、电池和电源模块都没量过，装配时以实物为准。")
    y = 32
    for line in [
        "打印：A4 横向，选“实际大小”或缩放 100%，不要“适合页面”。打印后量右下角的 100 mm 线。",
        "用法：剪下图形，用美纹纸胶带贴在木板上，沿黑线切，红色的是孔和槽。灰色虚线只是位置参考，不用切。",
        "方向：所有零件都按“从背面看”画（装电路板的那一面朝上），左右和装好后从背面看一致。",
        f"外形 {fmt(OUTER_W)} × {fmt(OUTER_H)} × {fmt(DEPTH + 2 * T)} mm（宽 × 高 × 厚）。",
    ]:
        p.text(12, y, line)
        y += 5.5

    y += 3
    p.text(12, y, "下料表（3 mm 椴木层板）", "h2")
    rows = [
        ("零件", "尺寸 mm", "数量", "说明"),
        ("正面板", f"{fmt(OUTER_W)} × {fmt(OUTER_H)}", "1", f"开 {fmt(WINDOW[0])} × {fmt(WINDOW[1])} 显示窗（第 2 页）"),
        ("后盖", f"{fmt(OUTER_W)} × {fmt(OUTER_H)}", "1", "4 个螺丝孔（第 4 页）"),
        ("托板", f"{fmt(PLATE_W)} × {fmt(PLATE_H)}", "1", "四角各切 5 × 5，下边中间开排线口（第 3 页）"),
        ("上墙 / 下墙", f"{fmt(OUTER_W)} × {fmt(DEPTH)}", "各 1", "上墙打 7 个按键孔（第 5 页）"),
        ("左墙 / 右墙", f"{fmt(CAV_H)} × {fmt(DEPTH)}", "各 1", "左墙烧录口，右墙充电口（第 5 页）"),
        ("定位条", f"150 / 55 / 90 × {fmt(STOP_W)}", "1 / 2 / 2", "粘在正面板背后，围住屏幕（第 6 页）"),
    ]
    rows2 = [
        ("零件", "尺寸 mm", "数量", "说明"),
        ("四角方木块", f"{fmt(STICK)} × {fmt(STICK)} × {fmt(DEPTH)}", "4", "粘在四个内角，后盖拧在上面"),
        ("托板立柱", f"{fmt(STICK)} × {fmt(STICK)} × {fmt(POST_LEN)}", "4", "粘在托板背面，盖上后盖时压住托板"),
    ]
    cols = [12, 52, 102, 128]

    def table(y, rows):
        for i, row in enumerate(rows):
            for c, s in zip(cols, row):
                p.text(c, y, s, "t" if i else "h2")
            y += 5.2
        return y

    y = table(y + 6, rows)
    y += 3
    p.text(12, y, "方木条（10 × 10 mm）", "h2")
    y = table(y + 6, rows2)

    # Stack, schematic.
    sx, sy = 205, 40
    p.text(sx, sy - 4, "叠放顺序（从前到后，示意）", "h2")
    layers = [
        ("正面板", f"{fmt(T)}"), ("屏幕 + 泡棉胶", f"0.9 + {fmt(FOAM)}，四周是 {fmt(T)} 厚的定位条"),
        ("托板", f"{fmt(T)}，电路板在背面"), ("电路板和线", f"{fmt(POST_LEN)}（托板立柱的长度）"), ("后盖", f"{fmt(T)}，电池和电源模块贴在内侧"),
    ]
    for i, (a, b) in enumerate(layers):
        p.add(f'<rect class="glue" x="{sx}" y="{sy + i * 11:.1f}" width="10" height="8"/>')
        p.text(sx + 13, sy + i * 11 + 3.6, a, "t")
        p.text(sx + 13, sy + i * 11 + 7.4, b, "ts")
    return p


def page_front():
    p = Page("② 正面板（背面朝上）  1 块",
             "黑线外框和显示窗都要切。灰色虚线：屏幕、侧墙、方木块、定位条的位置，装配时照着粘。")
    a = Part(p, 140, 112)
    a.rect(OUTER_W, OUTER_H)
    a.rect(WINDOW[0], WINDOW[1], ACTIVE_DX, ACTIVE_DY)
    a.rect(PANEL_W, PANEL_H, cls="ref")
    for sx in (-1, 1):
        a.rect(T, CAV_H, sx * (OUTER_W / 2 - T / 2), 0, "ref")
        for sy in (-1, 1):
            a.rect(STICK, STICK, sx * CORNER[0], sy * CORNER[1], "ref")
    for sy in (-1, 1):
        a.rect(OUTER_W, T, 0, sy * (OUTER_H / 2 - T / 2), "ref")
    for length, x, y, vertical in STOPS:
        a.rect(STOP_W if vertical else length, length if vertical else STOP_W, x, y, "glue")
    a.label(0, 0, "显示窗（切掉）", "t")
    a.label(0, -6, f"{fmt(WINDOW[0])} × {fmt(WINDOW[1])}：显示区 160 × 96 每边多 {fmt(WINDOW_MARGIN)}", "ts")
    a.label(0, -11, "显示区位置按“在屏幕上居中”估的（占位），量过以后可能要挪", "tr")
    a.label(0, -PANEL_H / 2 + 2, f"排线从这里出（下边中间，留 {fmt(FPC_W)} mm 不放定位条）", "tr")
    a.label(0, PANEL_H / 2 + 1.5 + STOP_W, "定位条", "tr")
    a.hdim(-OUTER_W / 2, OUTER_W / 2, -OUTER_H / 2 - 6)
    a.vdim(-OUTER_H / 2, OUTER_H / 2, -OUTER_W / 2 - 6)
    a.hdim(-OUTER_W / 2, -WINDOW[0] / 2 + ACTIVE_DX, 50)
    a.vdim(-OUTER_H / 2, -WINDOW[1] / 2 + ACTIVE_DY, -80)
    a.hdim(-WINDOW[0] / 2, WINDOW[0] / 2, WINDOW[1] / 2 - 4)
    a.vdim(-WINDOW[1] / 2, WINDOW[1] / 2, WINDOW[0] / 2 - 4)
    return p


def page_plate():
    p = Page("③ 托板（装电路板的一面朝上）  1 块",
             "切黑线：外框、四角 5 × 5 缺口、下边排线口。灰色虚线是建议的摆法，铜柱孔装配时对着板子的安装孔钻。")
    a = Part(p, 140, 108)
    hw, hh, n = PLATE_W / 2, PLATE_H / 2, PLATE_NOTCH
    fw, fd = FPC_NOTCH[0] / 2, FPC_NOTCH[1]
    a.poly([(-hw + n, -hh), (-fw, -hh), (-fw, -hh + fd), (fw, -hh + fd), (fw, -hh), (hw - n, -hh),
            (hw - n, -hh + n), (hw, -hh + n), (hw, hh - n), (hw - n, hh - n), (hw - n, hh),
            (-hw + n, hh), (-hw + n, hh - n), (-hw, hh - n), (-hw, -hh + n), (-hw + n, -hh + n)])
    a.rect(PANEL_W, PANEL_H, cls="ref")
    for name, (w, h, x, y) in [("ESP32-L", ESP32), ("DESPI-C73", DESPI), ("DS3231", DS3231)]:
        a.rect(w, h, x, y, "ref")
        a.label(x, y + 1, name, "ts")
    a.label(ESP32[2], ESP32[3] - 4, "USB-C 朝左墙的烧录口", "tr")
    a.label(DESPI[2], DESPI[3] - 4, "排线插座朝下", "tr")
    for x, y in POSTS:
        a.rect(STICK, STICK, x, y, "glue")
    a.label(POSTS[0][0] + 7, POSTS[0][1] + 1, "立柱", "tr", "start")
    a.label(0, -hh + fd + 2, "排线口", "ts")
    a.hdim(-hw, hw, -hh - 6)
    a.vdim(-hh, hh, -hw - 6)
    a.hdim(-fw, fw, -hh + fd + 6)
    a.vdim(-hh, -hh + fd, fw + 4)
    a.hdim(hw - n, hw, hh + 4)
    a.label(0, hh + 9, "屏幕用泡棉胶贴在托板正面；托板压在正面板背后的定位条上", "tr")
    return p


def page_back():
    p = Page("④ 后盖（外侧朝上）  1 块",
             "切外框，钻 4 个螺丝孔（孔口倒角，用沉头木螺丝）。虚线是贴在里面的电池和电源模块，按实物摆。")
    a = Part(p, 140, 110)
    a.rect(OUTER_W, OUTER_H)
    for sx in (-1, 1):
        for sy in (-1, 1):
            a.hole(sx * CORNER[0], sy * CORNER[1], 2.2)
            a.rect(STICK, STICK, sx * CORNER[0], sy * CORNER[1], "ref")
    for name, (w, h, x, y) in [("锂电池（占位）", BATTERY), ("电源模块（占位）", POWER)]:
        a.rect(w, h, x, y, "ref")
        a.label(x, y, name, "ts")
    a.label(POWER[2], POWER[3] - 5, "USB-C 朝右墙的充电口", "tr")
    for x, y in POSTS:
        a.rect(STICK, STICK, x, y, "ref")
    a.label(POSTS[0][0] + 7, POSTS[0][1] - 1, "托板的立柱顶在这里", "tr", "start")
    a.hdim(-OUTER_W / 2, OUTER_W / 2, -OUTER_H / 2 - 6)
    a.vdim(-OUTER_H / 2, OUTER_H / 2, -OUTER_W / 2 - 6)
    a.label(0, 8, f"螺丝孔 Ø2.2，离边 {fmt(T + STICK / 2)} mm，对准四角方木块的中心", "ts")
    a.label(0, 2, "挂墙的话可以在上面加锯齿挂钩；桌面立放用相框支架", "tr")
    return p


def page_walls():
    p = Page("⑤ 侧墙  4 条（各 30 mm 宽）",
             "每条的下边粘在正面板背后（“前边”），上边接后盖（“后边”）。红色的孔和槽在粘之前开好。")
    # Top wall: key holes, seen from the outside; symmetric, so either face works.
    a = Part(p, 140, 50)
    a.rect(OUTER_W, DEPTH)
    xs = [(i - (KEY_COUNT - 1) / 2) * KEY_PITCH for i in range(KEY_COUNT)]
    for x in xs:
        a.hole(x, -DEPTH / 2 + KEY_Z, KEY_HOLE_D)
    for x in (-KEYPAD_HOLES_DX, KEYPAD_HOLES_DX):
        a.hole(x, -DEPTH / 2 + KEY_Z, 3.2)
    a.label(-OUTER_W / 2 - 3, 0, "上墙", "h2", "end")
    a.label(0, DEPTH / 2 + 2, "后边（接后盖）", "tr")
    a.label(0, -DEPTH / 2 - 4, f"前边（粘正面板）   7 个按键孔 Ø{fmt(KEY_HOLE_D)}，间距 {fmt(KEY_PITCH)}；两个 Ø3.2 是按键模块的安装孔（都是占位，最好拿模块对着画）", "tr")
    a.hdim(-OUTER_W / 2, xs[0], DEPTH / 2 + 5)
    a.hdim(xs[0], xs[1], DEPTH / 2 + 5)
    a.vdim(-DEPTH / 2, -DEPTH / 2 + KEY_Z, xs[-1] + 12)

    b = Part(p, 140, 90)
    b.rect(OUTER_W, DEPTH)
    b.label(-OUTER_W / 2 - 3, 0, "下墙", "h2", "end")
    b.label(0, 0, "不用开孔", "tr")

    # Side walls run between the top and bottom walls; "上端" marks the top.
    c = Part(p, 85, 132)
    c.rect(CAV_H, DEPTH)
    sy = CAV_H / 2 - ESP32[3]
    c.slot(-CAV_H / 2 + sy, -DEPTH / 2 + ESP32_USB_Z, PROG_SLOT[0], PROG_SLOT[1], vertical=False)
    c.label(-CAV_H / 2 + 3, 0, "上端", "ts", rotate=-90)
    c.label(0, DEPTH / 2 + 2, "左墙（从背面看）：烧录口，后边", "ts")
    c.label(0, -DEPTH / 2 - 4, "前边（粘正面板）", "tr")
    c.hdim(-CAV_H / 2, -CAV_H / 2 + sy, DEPTH / 2 - 3)
    c.vdim(-DEPTH / 2, -DEPTH / 2 + ESP32_USB_Z, -CAV_H / 2 + sy + PROG_SLOT[0] / 2 + 5)
    c.label(-CAV_H / 2 + sy, -DEPTH / 2 + ESP32_USB_Z - PROG_SLOT[1] / 2 - 3,
            f"{fmt(PROG_SLOT[0])} × {fmt(PROG_SLOT[1])} 长圆孔", "tr")

    d = Part(p, 85, 177)
    d.rect(CAV_H, DEPTH)
    cy = CAV_H / 2 - POWER[3]
    x0 = -CAV_H / 2 + cy
    d.poly([(x0 - CHARGE_SLOT_W / 2, DEPTH / 2), (x0 - CHARGE_SLOT_W / 2, DEPTH / 2 - CHARGE_SLOT_D),
            (x0 + CHARGE_SLOT_W / 2, DEPTH / 2 - CHARGE_SLOT_D), (x0 + CHARGE_SLOT_W / 2, DEPTH / 2)], "hole")
    d.label(-CAV_H / 2 + 3, 0, "上端", "ts", rotate=-90)
    d.label(-CAV_H / 4, DEPTH / 2 + 2, "右墙（从背面看）：充电口，后边", "ts")
    d.label(0, -DEPTH / 2 - 4, "前边（粘正面板）", "tr")
    d.hdim(-CAV_H / 2, x0, -DEPTH / 2 + 4)
    d.hdim(x0 - CHARGE_SLOT_W / 2, x0 + CHARGE_SLOT_W / 2, DEPTH / 2 - CHARGE_SLOT_D - 4)
    d.vdim(DEPTH / 2 - CHARGE_SLOT_D, DEPTH / 2, x0 + CHARGE_SLOT_W / 2 + 4)

    p.text(170, 120, "USB 口的位置都是按占位高度算的。", "ts")
    p.text(170, 125, "更稳妥的做法：两条侧墙先不开口，", "ts")
    p.text(170, 130, "等板子和电源模块装好，", "ts")
    p.text(170, 135, "对着 USB 口在墙上画线再开。", "ts")
    p.text(170, 143, "长圆孔：两端各钻一个孔，", "ts")
    p.text(170, 148, "中间用美工刀切掉，再用锉刀修。", "ts")
    return p


def page_small():
    p = Page("⑥ 定位条和小件",
             f"定位条用 3 mm 椴木板切成 {fmt(STOP_W)} mm 宽的细条，按第 2 页的位置粘在正面板背后，屏幕放在中间。")
    y = 40
    for length, count in [(150, 1), (55, 2), (90, 2)]:
        for i in range(count):
            p.add(f'<rect class="cut" x="20" y="{y:.1f}" width="{length}" height="{STOP_W}"/>')
            y += STOP_W + 4
        p.text(20 + length + 4, y - 4 - STOP_W / 2 + 1, f"{length} × {fmt(STOP_W)}  × {count}", "t")
        y += 3
    y += 8
    p.text(20, y, "方木条（10 × 10 mm）", "h2")
    y += 6
    for length, count, use in [(DEPTH, 4, "四角方木块：粘在正面板和两面侧墙的内角"),
                               (POST_LEN, 4, "托板立柱：粘在托板背面，第 3 页的位置")]:
        p.add(f'<rect class="glue" x="20" y="{y:.1f}" width="{length}" height="{STICK}"/>')
        p.text(20 + length + 4, y + 6.5, f"{fmt(length)} mm × {count}：{use}", "t")
        y += STICK + 5
    y += 6
    for line in [
        f"立柱长度 = 内深 {fmt(DEPTH)} − 定位条 {fmt(T)} − 托板 {fmt(T)} = {fmt(POST_LEN)} mm。盖上后盖时应该刚好顶住；",
        "顶不到就在立柱头上贴一块泡棉胶，太长就砂掉一点。",
        f"屏幕背面的泡棉胶约 {fmt(FOAM)} mm 厚（或两层 1 mm），加上屏幕 0.9 mm 正好接近定位条的 {fmt(T)} mm。",
    ]:
        p.text(20, y, line, "ts")
        y += 5
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "enclosure/wood-templates.pdf")
    parser.add_argument("--svg-dir", type=Path, default=ROOT / ".build/enclosure/wood")
    args = parser.parse_args()
    args.svg_dir.mkdir(parents=True, exist_ok=True)
    pages = [page_overview(), page_front(), page_plate(), page_back(), page_walls(), page_small()]
    paths = []
    for i, page in enumerate(pages, 1):
        path = args.svg_dir / f"page{i}.svg"
        path.write_text(page.svg(), encoding="utf-8")
        paths.append(path)
    tool = shutil.which("rsvg-convert")
    if not tool:
        raise SystemExit(f"wrote {len(paths)} SVG pages to {args.svg_dir}; install librsvg for the PDF")
    subprocess.run([tool, "-f", "pdf", "-o", str(args.out), *map(str, paths)], check=True)
    print(f"wrote {args.out} ({len(paths)} pages) and the SVG pages in {args.svg_dir}")


if __name__ == "__main__":
    main()
