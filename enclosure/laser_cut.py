#!/usr/bin/env python3
"""Laser-cutting files for the calendar frame (docs/enclosure.md).

Writes two things from one set of shapes:
  .build/enclosure/laser/calendar-frame.dxf  all eight parts nested on one sheet
  enclosure/laser-cut.pdf                    A4 pages to check the drawing by eye

The DXF is what the cutting shop needs: millimetres, R12, layer CUT (red) for
everything that is cut through and layer ENGRAVE (blue) for the optional
assembly guides and part names. Shops that only cut can ignore ENGRAVE.

Units: mm. Every part is drawn as seen from the BACK of the finished frame
(the side the boards are on), x right, y up, origin at the part's centre, so
left and right match the assembled calendar seen from behind.

Stack, front to back: front board | ring (panel + foam sit in it) | plate
(boards on its back) | 25 mm of standoffs | back cover. Four walls glue around
the whole stack; the ring and the plate fit the inside of the walls exactly and
square them up. Values marked "placeholder" are not measured yet; they come
from enclosure/calendar_frame.scad and are listed in docs/enclosure.md.
"""

import argparse
import math
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

T = 3.0                           # sheet thickness for every part

# Box. The walls stand on the front board's back face; the ring and the plate
# fill the first 6 mm, the standoffs the remaining 25 mm.
OUTER_W, OUTER_H = 200.0, 140.0
# The face is one or more plain layers with the window, then one "inner" layer
# whose opening is the panel pocket (panel 0.91 + about 2 mm of foam tape). A
# single 3 mm face reads as a flat panel; stacking it is what makes it look
# like a frame, and nothing else in the design changes.
FACE_LAYERS = 2                   # visible layers in front of the pocket layer
PLATE_T = T
POST = 25.0                       # M3 standoff: plate + post = wall height
WALL_H = PLATE_T + POST
CAV_W, CAV_H = OUTER_W - 2 * T, OUTER_H - 2 * T   # ring and plate size

# Panel (measured) and its active area (datasheet; the offset is a placeholder).
PANEL_W, PANEL_H = 170.2, 111.2
ACTIVE_W, ACTIVE_H = 160.0, 96.0
ACTIVE_DX, ACTIVE_DY = 0.0, 0.0   # active centre minus panel centre: placeholder
WINDOW_MARGIN = 0.8               # window past the active area, per side
PANEL_CLEAR = 0.5                 # ring opening past the panel, per side
WINDOW_W, WINDOW_H = ACTIVE_W + 2 * WINDOW_MARGIN, ACTIVE_H + 2 * WINDOW_MARGIN
POCKET_W, POCKET_H = PANEL_W + 2 * PANEL_CLEAR, PANEL_H + 2 * PANEL_CLEAR

# Flex cable: leaves the panel's bottom edge in the middle (user, 2026-12-03).
FPC_W = 30.0
FPC_GAP = FPC_W + 4              # opening in the ring and the plate
FPC_DEPTH = 17.0                 # how far the plate notch reaches from its edge

# Corner standoffs: M3, in the corners the panel does not reach.
POST_XY = (91.0, 61.0)
POST_HOLE = 3.2                  # M3 clearance in the plate and the back cover
POST_HEAD = 6.5                  # the pan head of the plate's screw hides in here

# Boards on the plate (placeholders from the .scad): w, h, x, y.
ESP32 = (68, 53, -59, 15)       # measured 2026-12-09
DESPI = (32, 42, 0, -24)
DS3231 = (38, 22, 50, 22)
BOARD_STANDOFF = 5.0
ESP32_USB_Z = PLATE_T + BOARD_STANDOFF + 1.6 + 3.2 / 2  # from the wall's front edge
PROG_SLOT = (30.0, 9.0)          # closed slot in the left wall

# Power boards taped inside the back cover (placeholders).
CHARGE_SLOT_W = 24.0             # notch in the right wall, open to the back edge
CHARGE_SLOT_D = 8.2
CHARGE_SLOT_X = 20.0             # from the wall's centre, toward the top edge

# Button module HS-KEY7P on the top wall (placeholders; mark from the module).
# HS-KEY7P, measured 2026-12-09: a 147 x 12 mm strip of 6x6x5 tact switches,
# first to seventh key centre 132 mm, so the pitch is exactly 22. The 3.5 mm
# switch body stops on the 3 mm wall and the stem reaches only 1.5 mm, so the
# hole has to pass the body: Ø8.6 clears its 6 x 6 corners.
KEYPAD_W, KEYPAD_D = 147.0, 12.0
SWITCH_BODY, KEY_SPAN, KEY_COUNT = 6.0, 132.0, 7
KEY_PITCH = KEY_SPAN / (KEY_COUNT - 1)
KEY_HOLE_D = 8.6
KEY_Z = 18.0                     # key centre from the wall's front edge
KEYPAD_HOLE_DX, KEYPAD_HOLE_D = 29.0, 3.2

PAGE_W, PAGE_H = 297.0, 210.0
FONT = "PingFang SC, Hiragino Sans GB, sans-serif"


def fmt(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


class Shape:
    """A part: primitives in part coordinates, y up, origin at its centre."""

    def __init__(self, name, w, h, note=""):
        self.name, self.w, self.h, self.note = name, w, h, note
        self.cut, self.engrave = [], []

    def line(self, x1, y1, x2, y2, layer="cut"):
        getattr(self, layer).append(("line", x1, y1, x2, y2))

    def circle(self, x, y, d, layer="cut"):
        getattr(self, layer).append(("circle", x, y, d / 2))

    def arc(self, x, y, r, a1, a2, layer="cut"):
        getattr(self, layer).append(("arc", x, y, r, a1, a2))

    def text(self, x, y, s, size=4.0):
        self.engrave.append(("text", x, y, size, s))

    def rect(self, w, h, x=0.0, y=0.0, layer="cut"):
        for x1, y1, x2, y2 in [(-w / 2, -h / 2, w / 2, -h / 2), (w / 2, -h / 2, w / 2, h / 2),
                               (w / 2, h / 2, -w / 2, h / 2), (-w / 2, h / 2, -w / 2, -h / 2)]:
            self.line(x + x1, y + y1, x + x2, y + y2, layer)

    def stadium(self, x, y, length, height, layer="cut"):
        """Horizontal slot with round ends."""
        r, dx = height / 2, (length - height) / 2
        self.arc(x - dx, y, r, 90, 270, layer)
        self.arc(x + dx, y, r, 270, 90, layer)
        self.line(x - dx, y + r, x + dx, y + r, layer)
        self.line(x - dx, y - r, x + dx, y - r, layer)

    def rect_with_notch(self, w, h, notch_w, notch_d, notch_x=0.0, top=False):
        """Outline with one edge interrupted by an opening, so it cuts through."""
        hw, hh, nh = w / 2, h / 2, notch_w / 2
        s = -1 if not top else 1          # which edge the opening breaks
        a, b = notch_x - nh, notch_x + nh
        pts = [(-hw, s * hh), (a, s * hh), (a, s * (hh - notch_d)), (b, s * (hh - notch_d)),
               (b, s * hh), (hw, s * hh), (hw, -s * hh), (-hw, -s * hh), (-hw, s * hh)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            self.line(x1, y1, x2, y2)


def front_board():
    s = Shape("FRONT", OUTER_W, OUTER_H, "正面板")
    s.rect(OUTER_W, OUTER_H)
    s.rect(WINDOW_W, WINDOW_H, ACTIVE_DX, ACTIVE_DY)
    # Guides: where the walls and the ring go, and the panel outline.
    s.rect(CAV_W, CAV_H, layer="engrave")
    s.rect(POCKET_W, POCKET_H, layer="engrave")
    s.text(0, -OUTER_H / 2 + 8, "FRONT")
    return s


def inner_layer():
    """Last layer of the face: its opening is the pocket the panel sits in."""
    s = Shape("FRONT-INNER", OUTER_W, OUTER_H, "正面板内层（嵌屏幕）")
    s.rect(OUTER_W, OUTER_H)
    # Panel pocket, open at the bottom middle so the flex cable passes through.
    hw, hh, nh = POCKET_W / 2, POCKET_H / 2, FPC_GAP / 2
    s.line(-hw, -hh, -nh, -hh)
    s.line(-nh, -hh, -nh, -OUTER_H / 2)
    s.line(nh, -OUTER_H / 2, nh, -hh)
    s.line(nh, -hh, hw, -hh)
    s.line(hw, -hh, hw, hh)
    s.line(hw, hh, -hw, hh)
    s.line(-hw, hh, -hw, -hh)
    for sx in (-1, 1):
        for sy in (-1, 1):
            s.circle(sx * POST_XY[0], sy * POST_XY[1], POST_HEAD)
    s.rect(CAV_W, CAV_H, layer="engrave")   # where the walls go
    s.text(0, OUTER_H / 2 - 8, "FRONT-INNER")
    return s


def plate():
    s = Shape("PLATE", CAV_W, CAV_H, "托板")
    s.rect_with_notch(CAV_W, CAV_H, FPC_GAP, FPC_DEPTH)
    for sx in (-1, 1):
        for sy in (-1, 1):
            s.circle(sx * POST_XY[0], sy * POST_XY[1], POST_HOLE)
    for name, (w, h, x, y) in [("ESP32", ESP32), ("DESPI", DESPI), ("DS3231", DS3231)]:
        s.rect(w, h, x, y, layer="engrave")
        s.text(x, y, name, 3.5)
    s.text(0, CAV_H / 2 - 6, "PLATE")
    return s


def back_cover():
    s = Shape("BACK", OUTER_W, OUTER_H, "后盖")
    s.rect(OUTER_W, OUTER_H)
    for sx in (-1, 1):
        for sy in (-1, 1):
            s.circle(sx * POST_XY[0], sy * POST_XY[1], POST_HOLE)
    s.text(0, -OUTER_H / 2 + 8, "BACK")
    return s


def top_wall():
    """Front edge at -y (glues to the front board), back edge at +y."""
    s = Shape("WALL-TOP", OUTER_W, WALL_H, "上墙")
    s.rect(OUTER_W, WALL_H)
    y = -WALL_H / 2 + KEY_Z
    for i in range(KEY_COUNT):
        s.circle((i - (KEY_COUNT - 1) / 2) * KEY_PITCH, y, KEY_HOLE_D)
    for sx in (-1, 1):
        s.circle(sx * KEYPAD_HOLE_DX, y, KEYPAD_HOLE_D)
    s.text(-OUTER_W / 2 + 18, WALL_H / 2 - 5, "TOP", 3.5)
    return s


def bottom_wall():
    s = Shape("WALL-BOTTOM", OUTER_W, WALL_H, "下墙")
    s.rect(OUTER_W, WALL_H)
    s.text(-OUTER_W / 2 + 22, 0, "BOTTOM", 3.5)
    return s


def left_wall():
    """Fits between the top and bottom walls. +x is the frame's top edge."""
    s = Shape("WALL-LEFT", CAV_H, WALL_H, "左墙（烧录口）")
    s.rect(CAV_H, WALL_H)
    # The slot follows the ESP32-L, which sits at frame y = ESP32[3].
    s.stadium(ESP32[3], -WALL_H / 2 + ESP32_USB_Z, *PROG_SLOT)
    s.text(0, WALL_H / 2 - 5, "LEFT", 3.5)
    s.text(CAV_H / 2 - 14, 0, "UP", 3.5)   # which end meets the top wall
    return s


def right_wall():
    s = Shape("WALL-RIGHT", CAV_H, WALL_H, "右墙（充电口）")
    s.rect_with_notch(CAV_H, WALL_H, CHARGE_SLOT_W, CHARGE_SLOT_D, CHARGE_SLOT_X, top=True)
    s.text(0, -WALL_H / 2 + 5, "RIGHT", 3.5)
    s.text(CAV_H / 2 - 14, 0, "UP", 3.5)
    return s


# Each part can be left out: the user may already have made one (--parts).
PARTS = {"front": front_board, "inner": inner_layer, "plate": plate, "back": back_cover,
         "top": top_wall, "bottom": bottom_wall, "left": left_wall, "right": right_wall}
PART_ORDER = ["front", "inner", "back", "plate", "top", "bottom", "left", "right"]
WALL_KEYS = ["top", "bottom", "left", "right"]


def configure(plate_t, face_layers):
    """The wall height follows the plate; the face only changes the depth."""
    global PLATE_T, WALL_H, ESP32_USB_Z, FACE_LAYERS
    PLATE_T, FACE_LAYERS = plate_t, face_layers
    WALL_H = PLATE_T + POST
    ESP32_USB_Z = PLATE_T + BOARD_STANDOFF + 1.6 + 3.2 / 2


def nest(shapes, gap=10.0, margin=5.0):
    """Lay the parts out two to a row; returns [(shape, cx, cy)] and the sheet size."""
    rows = [shapes[i:i + 2] for i in range(0, len(shapes), 2)]
    placed, y = [], margin
    width = 0.0
    for row in rows:
        h = max(s.h for s in row)
        x = margin
        for s in row:
            placed.append((s, x + s.w / 2, y + h / 2))
            x += s.w + gap
        width = max(width, x - gap + margin)
        y += h + gap
    return placed, (width, y - gap + margin)


# --- DXF (R12) ---------------------------------------------------------------

def dxf_pairs(code, value):
    return f"{code}\n{value}\n"


def to_dxf(placed, sheet):
    out = [dxf_pairs(0, "SECTION"), dxf_pairs(2, "HEADER"),
           dxf_pairs(9, "$INSUNITS"), dxf_pairs(70, 4),  # millimetres
           dxf_pairs(9, "$EXTMIN"), dxf_pairs(10, "0.0"), dxf_pairs(20, "0.0"),
           dxf_pairs(9, "$EXTMAX"), dxf_pairs(10, f"{sheet[0]:.3f}"), dxf_pairs(20, f"{sheet[1]:.3f}"),
           dxf_pairs(0, "ENDSEC")]
    out += [dxf_pairs(0, "SECTION"), dxf_pairs(2, "TABLES"),
            dxf_pairs(0, "TABLE"), dxf_pairs(2, "LAYER"), dxf_pairs(70, 2)]
    for name, color in [("CUT", 1), ("ENGRAVE", 5)]:
        out += [dxf_pairs(0, "LAYER"), dxf_pairs(2, name), dxf_pairs(70, 0),
                dxf_pairs(62, color), dxf_pairs(6, "CONTINUOUS")]
    out += [dxf_pairs(0, "ENDTAB"), dxf_pairs(0, "ENDSEC")]
    out += [dxf_pairs(0, "SECTION"), dxf_pairs(2, "ENTITIES")]

    for shape, cx, cy in placed:
        for layer, items in (("CUT", shape.cut), ("ENGRAVE", shape.engrave)):
            for item in items:
                kind = item[0]
                if kind == "line":
                    _, x1, y1, x2, y2 = item
                    out += [dxf_pairs(0, "LINE"), dxf_pairs(8, layer),
                            dxf_pairs(10, f"{cx + x1:.3f}"), dxf_pairs(20, f"{cy + y1:.3f}"), dxf_pairs(30, "0.0"),
                            dxf_pairs(11, f"{cx + x2:.3f}"), dxf_pairs(21, f"{cy + y2:.3f}"), dxf_pairs(31, "0.0")]
                elif kind == "circle":
                    _, x, y, r = item
                    out += [dxf_pairs(0, "CIRCLE"), dxf_pairs(8, layer),
                            dxf_pairs(10, f"{cx + x:.3f}"), dxf_pairs(20, f"{cy + y:.3f}"), dxf_pairs(30, "0.0"),
                            dxf_pairs(40, f"{r:.3f}")]
                elif kind == "arc":
                    _, x, y, r, a1, a2 = item
                    out += [dxf_pairs(0, "ARC"), dxf_pairs(8, layer),
                            dxf_pairs(10, f"{cx + x:.3f}"), dxf_pairs(20, f"{cy + y:.3f}"), dxf_pairs(30, "0.0"),
                            dxf_pairs(40, f"{r:.3f}"), dxf_pairs(50, f"{a1:.3f}"), dxf_pairs(51, f"{a2:.3f}")]
                elif kind == "text":
                    _, x, y, size, s = item
                    out += [dxf_pairs(0, "TEXT"), dxf_pairs(8, layer),
                            dxf_pairs(10, f"{cx + x - len(s) * size * 0.3:.3f}"),
                            dxf_pairs(20, f"{cy + y - size / 2:.3f}"), dxf_pairs(30, "0.0"),
                            dxf_pairs(40, f"{size:.3f}"), dxf_pairs(1, s)]
    out += [dxf_pairs(0, "ENDSEC"), dxf_pairs(0, "EOF")]
    return "".join(out)


def sheet_svg(placed, sheet):
    """The nested sheet at 1:1, cut and engrave only: opens in CorelDRAW,
    Illustrator and any laser software, and converts to PDF for .ai/.cdr."""
    w, h = sheet
    body = []
    for shape, cx, cy in placed:
        for layer, items, color in (("CUT", shape.cut, "#ff0000"), ("ENGRAVE", shape.engrave, "#0000ff")):
            parts = []
            texts = []
            for item in items:
                kind = item[0]
                if kind == "line":
                    _, x1, y1, x2, y2 = item
                    parts.append(f"M{cx + x1:.3f} {h - (cy + y1):.3f}L{cx + x2:.3f} {h - (cy + y2):.3f}")
                elif kind == "circle":
                    _, x, y, r = item
                    X, Y = cx + x, h - (cy + y)
                    parts.append(f"M{X - r:.3f} {Y:.3f}a{r:.3f} {r:.3f} 0 1 0 {2 * r:.3f} 0"
                                 f"a{r:.3f} {r:.3f} 0 1 0 {-2 * r:.3f} 0")
                elif kind == "arc":
                    _, x, y, r, a1, a2 = item
                    p1 = (cx + x + r * math.cos(math.radians(a1)), h - (cy + y + r * math.sin(math.radians(a1))))
                    p2 = (cx + x + r * math.cos(math.radians(a2)), h - (cy + y + r * math.sin(math.radians(a2))))
                    big = 1 if (a2 - a1) % 360 > 180 else 0
                    parts.append(f"M{p1[0]:.3f} {p1[1]:.3f}A{r:.3f} {r:.3f} 0 {big} 0 {p2[0]:.3f} {p2[1]:.3f}")
                elif kind == "text":
                    _, x, y, size, t = item
                    texts.append(f'<text x="{cx + x:.3f}" y="{h - (cy + y) + size * 0.35:.3f}" '
                                 f'font-size="{size}" fill="{color}" text-anchor="middle" '
                                 f'font-family="monospace">{t}</text>')
            if parts:
                body.append(f'<path d="{"".join(parts)}" fill="none" stroke="{color}" stroke-width="0.1"/>')
            body += texts
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
            f'viewBox="0 0 {w} {h}">\n<g id="laser">\n' + "\n".join(body) + "\n</g>\n</svg>\n")


# --- PDF preview -------------------------------------------------------------

CSS = """
.cut { fill: none; stroke: #c00; stroke-width: 0.3; }
.engrave { fill: none; stroke: #2a5db0; stroke-width: 0.2; stroke-dasharray: 2 1.2; }
.dim { stroke: #555; stroke-width: 0.2; fill: none; }
.dimt { fill: #555; font-size: 2.8px; }
.t { font-size: 3.2px; fill: #000; }
.ts { font-size: 2.6px; fill: #444; }
.tr { font-size: 2.6px; fill: #888; }
.h1 { font-size: 6px; font-weight: bold; }
.h2 { font-size: 4.2px; font-weight: bold; }
"""


class Page:
    def __init__(self, title, note=""):
        self.items = []
        self.text(12, 14, title, "h1")
        if note:
            self.text(12, 20.5, note, "ts")

    def add(self, s):
        self.items.append(s)

    def text(self, x, y, s, cls="t", anchor="start", rotate=0):
        rot = f' transform="rotate({rotate} {x:.2f} {y:.2f})"' if rotate else ""
        s = s.replace("&", "&amp;").replace("<", "&lt;")
        self.add(f'<text x="{x:.2f}" y="{y:.2f}" class="{cls}" text-anchor="{anchor}"{rot}>{s}</text>')

    def draw(self, shape, cx, cy, scale=1.0):
        """Render a Shape centred at page position (cx, cy); y flips."""
        def P(x, y):
            return cx + x * scale, cy - y * scale
        for layer, items in (("cut", shape.cut), ("engrave", shape.engrave)):
            for item in items:
                kind = item[0]
                if kind == "line":
                    _, x1, y1, x2, y2 = item
                    (X1, Y1), (X2, Y2) = P(x1, y1), P(x2, y2)
                    self.add(f'<path class="{layer}" d="M{X1:.2f} {Y1:.2f}L{X2:.2f} {Y2:.2f}"/>')
                elif kind == "circle":
                    _, x, y, r = item
                    X, Y = P(x, y)
                    self.add(f'<circle class="{layer}" cx="{X:.2f}" cy="{Y:.2f}" r="{r * scale:.2f}"/>')
                elif kind == "arc":
                    _, x, y, r, a1, a2 = item
                    X1, Y1 = P(x + r * math.cos(math.radians(a1)), y + r * math.sin(math.radians(a1)))
                    X2, Y2 = P(x + r * math.cos(math.radians(a2)), y + r * math.sin(math.radians(a2)))
                    sweep = 0  # y is flipped, so a counter-clockwise arc draws clockwise
                    self.add(f'<path class="{layer}" d="M{X1:.2f} {Y1:.2f}'
                             f'A{r * scale:.2f} {r * scale:.2f} 0 0 {sweep} {X2:.2f} {Y2:.2f}"/>')
                elif kind == "text" and scale >= 0.9:
                    _, x, y, size, s = item
                    X, Y = P(x, y)
                    self.add(f'<text x="{X:.2f}" y="{Y + size * 0.35:.2f}" class="tr" '
                             f'font-size="{size * scale:.2f}px" text-anchor="middle">{s}</text>')

    def hdim(self, cx, cy, x1, x2, y, label=None, scale=1.0):
        X1, X2, Y = cx + x1 * scale, cx + x2 * scale, cy - y * scale
        self.add(f'<path class="dim" d="M{X1:.2f} {Y - 1.5:.2f}v3M{X2:.2f} {Y - 1.5:.2f}v3'
                 f'M{X1:.2f} {Y:.2f}H{X2:.2f}"/>')
        self.text((X1 + X2) / 2, Y - 0.8, label or fmt(abs(x2 - x1)), "dimt", "middle")

    def vdim(self, cx, cy, y1, y2, x, label=None, scale=1.0):
        X, Y1, Y2 = cx + x * scale, cy - y1 * scale, cy - y2 * scale
        self.add(f'<path class="dim" d="M{X - 1.5:.2f} {Y1:.2f}h3M{X - 1.5:.2f} {Y2:.2f}h3'
                 f'M{X:.2f} {Y1:.2f}V{Y2:.2f}"/>')
        self.text(X - 0.8, (Y1 + Y2) / 2, label or fmt(abs(y2 - y1)), "dimt", "middle", -90)

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{PAGE_W}mm" height="{PAGE_H}mm" '
                f'viewBox="0 0 {PAGE_W} {PAGE_H}" font-family="{FONT}">\n<style>{CSS}</style>\n'
                f'<rect width="{PAGE_W}" height="{PAGE_H}" fill="#fff"/>\n' + "\n".join(self.items) + "\n</svg>\n")


def page_overview(sheet, keys, counts):
    p = Page("激光切割图纸（占位尺寸）",
             "切割文件是 calendar-frame.dxf。这份 PDF 只用来核对，不要拿去打印当模板。")
    y = 32
    for line in [
        f"材料：{fmt(T)} mm 板材，{sum(counts.values())} 片排在 {fmt(sheet[0])} × {fmt(sheet[1])} mm 以内。",
        "图层：CUT（红）切穿；ENGRAVE（蓝）是装配参考线和零件名，刻不刻都行，店家只切也可以。",
        "割缝：图纸按名义尺寸画，没有做割缝补偿。零件都是平接后上胶，激光烧掉的 0.1–0.2 mm 由胶填上。",
        f"外形：{fmt(OUTER_W)} × {fmt(OUTER_H)} × {fmt(T * (FACE_LAYERS + 2) + WALL_H)} mm"
        f"（宽 × 高 × 厚）。正面板 {FACE_LAYERS} 片叠起来共 {fmt(T * FACE_LAYERS)} mm 厚。",
    ]:
        p.text(12, y, line)
        y += 5.5

    y += 4
    p.text(12, y, f"零件（都是 {fmt(T)} mm 板）", "h2")
    table = {
        "front": ("正面板（× " + str(FACE_LAYERS) + "）", "FRONT", f"{fmt(OUTER_W)} × {fmt(OUTER_H)}",
                  f"显示窗 {fmt(WINDOW_W)} × {fmt(WINDOW_H)}，叠起来粘"),
        "inner": ("正面板内层", "FRONT-INNER", f"{fmt(OUTER_W)} × {fmt(OUTER_H)}",
                  f"中间 {fmt(POCKET_W)} × {fmt(POCKET_H)} 嵌屏幕，四角让开螺丝头"),
        "plate": ("托板", "PLATE", f"{fmt(CAV_W)} × {fmt(CAV_H)}", "四角 Ø3.2，下边排线口"),
        "back": ("后盖", "BACK", f"{fmt(OUTER_W)} × {fmt(OUTER_H)}", "四角 Ø3.2"),
        "top": ("上墙", "WALL-TOP", f"{fmt(OUTER_W)} × {fmt(WALL_H)}", "7 个按键孔"),
        "bottom": ("下墙", "WALL-BOTTOM", f"{fmt(OUTER_W)} × {fmt(WALL_H)}", "无开孔"),
        "left": ("左墙", "WALL-LEFT", f"{fmt(CAV_H)} × {fmt(WALL_H)}", "烧录口长圆孔"),
        "right": ("右墙", "WALL-RIGHT", f"{fmt(CAV_H)} × {fmt(WALL_H)}", "充电口，朝后盖开口"),
    }
    rows = [("零件", "DXF 名", "尺寸 mm", "要点")] + [table[k] for k in PART_ORDER if k in keys]
    del counts
    cols = [12, 42, 76, 112]
    for i, row in enumerate(rows):
        for c, s in zip(cols, row):
            p.text(c, y + 6 + i * 5.2, s, "t" if i else "h2")
    y += 6 + len(rows) * 5.2 + 4

    p.text(12, y, "另外要买", "h2")
    for line in [
        f"M3 双通铜柱 {fmt(POST)} mm × 4，M3 盘头螺丝 6 mm × 8：四角把托板、铜柱、后盖串起来。",
        f"托板那 4 颗螺丝的头正好藏进正面板内层四角的 Ø{fmt(POST_HEAD)} 孔里，不用倒角沉头。",
        "M2.5 铜柱和螺丝若干：固定三块电路板，装配时对着板子的安装孔在托板上钻。",
        "1 mm 泡棉双面胶：贴在屏幕背面四周，屏幕嵌在内层的洞里，再被托板压住。",
        "胶：木板用白乳胶，亚克力用三氯甲烷或亚克力专用胶。",
    ]:
        p.text(12, y + 6, line, "ts")
        y += 5

    sx, sy = 196, 36
    p.text(sx, sy - 4, "叠放顺序（从前到后）", "h2")
    layers = [(f"正面板 × {FACE_LAYERS}", f"共 {fmt(T * FACE_LAYERS)} mm，叠起来粘，开显示窗"),
              ("正面板内层", f"{fmt(T)}，屏幕 0.9 + 泡棉胶 2 嵌在它的洞里"),
              ("托板", f"{fmt(PLATE_T)}，电路板在背面"), ("铜柱", f"{fmt(POST)}，电路板和线的空间"),
              ("后盖", f"{fmt(T)}，电源板贴在内侧")]
    for i, (a, b) in enumerate(layers):
        p.add(f'<rect x="{sx}" y="{sy + i * 11:.1f}" width="10" height="8" fill="#eee" stroke="#999" stroke-width="0.25"/>')
        p.text(sx + 13, sy + i * 11 + 3.6, a, "t")
        p.text(sx + 13, sy + i * 11 + 7.4, b, "ts")
    p.text(sx, sy + 5 * 11 + 4, f"四面墙高 {fmt(WALL_H)} = 托板 {fmt(PLATE_T)} + 铜柱 {fmt(POST)}", "ts")
    p.text(sx, sy + 5 * 11 + 9, "墙粘在内层背后，四边和正面板平齐", "ts")
    return p


def page_sheet(placed, sheet):
    p = Page("排版图（示意）", "店家一般会自己重新排版，这里只是说明一张 400 × 400 的板放得下。")
    scale = min(250 / sheet[0], 150 / sheet[1])
    ox, oy = 20, 190
    p.add(f'<rect x="{ox}" y="{oy - sheet[1] * scale:.2f}" width="{sheet[0] * scale:.2f}" '
          f'height="{sheet[1] * scale:.2f}" fill="none" stroke="#bbb" stroke-width="0.3"/>')
    for shape, cx, cy in placed:
        p.draw(shape, ox + cx * scale, oy - cy * scale, scale)
    p.text(20, oy + 6, f"{fmt(sheet[0])} × {fmt(sheet[1])} mm", "ts")
    return p


def page_part(shape, dims, notes=()):
    p = Page(f"{shape.note}（{shape.name}）", "1:1；红线切穿，蓝线是刻线（可选）。")
    cx, cy = 150, 115
    p.draw(shape, cx, cy)
    dims(p, cx, cy)
    for i, line in enumerate(notes):
        p.text(12, 194 + i * 5, line, "ts")
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dxf", type=Path, default=ROOT / ".build/enclosure/laser/calendar-frame.dxf")
    parser.add_argument("--pdf", type=Path, default=ROOT / "enclosure/laser-cut.pdf")
    parser.add_argument("--svg-dir", type=Path, default=ROOT / ".build/enclosure/laser")
    parser.add_argument("--parts", default=",".join(PART_ORDER),
                        help="which parts to cut, comma separated: " + ", ".join(PART_ORDER))
    parser.add_argument("--plate-t", type=float, default=PLATE_T,
                        help="thickness of the plate, whoever made it; sets the wall height")
    parser.add_argument("--face-layers", type=int, default=FACE_LAYERS,
                        help="visible layers glued in front of the pocket layer (1 looks flat)")
    args = parser.parse_args()
    args.svg_dir.mkdir(parents=True, exist_ok=True)
    args.dxf.parent.mkdir(parents=True, exist_ok=True)

    keys = [k.strip() for k in args.parts.split(",") if k.strip()]
    unknown = [k for k in keys if k not in PARTS]
    if unknown:
        parser.error(f"unknown part(s): {', '.join(unknown)}")
    keys = [k for k in PART_ORDER if k in keys]
    configure(args.plate_t, max(1, args.face_layers))
    shapes = {k: PARTS[k]() for k in keys}
    counts = {k: (FACE_LAYERS if k == "front" else 1) for k in keys}
    placed, sheet = nest([shapes[k] for k in keys for _ in range(counts[k])])
    args.dxf.write_text(to_dxf(placed, sheet), encoding="ascii")
    sheet_file = args.dxf.with_suffix(".svg")
    sheet_file.write_text(sheet_svg(placed, sheet), encoding="utf-8")

    def d_front(p, cx, cy):
        p.hdim(cx, cy, -OUTER_W / 2, OUTER_W / 2, -OUTER_H / 2 - 6)
        p.vdim(cx, cy, -OUTER_H / 2, OUTER_H / 2, -OUTER_W / 2 - 6)
        p.hdim(cx, cy, -WINDOW_W / 2, WINDOW_W / 2, WINDOW_H / 2 + 4)
        p.vdim(cx, cy, -WINDOW_H / 2, WINDOW_H / 2, WINDOW_W / 2 + 4)
        p.hdim(cx, cy, -OUTER_W / 2, -WINDOW_W / 2, -OUTER_H / 2 + 5)
        p.vdim(cx, cy, -OUTER_H / 2, -WINDOW_H / 2, -OUTER_W / 2 + 5)

    def d_ring(p, cx, cy):
        p.hdim(cx, cy, -OUTER_W / 2, OUTER_W / 2, -OUTER_H / 2 - 6)
        p.vdim(cx, cy, -OUTER_H / 2, OUTER_H / 2, -OUTER_W / 2 - 6)
        p.hdim(cx, cy, -POCKET_W / 2, POCKET_W / 2, POCKET_H / 2 - 5)
        p.vdim(cx, cy, -POCKET_H / 2, POCKET_H / 2, POCKET_W / 2 - 5)
        p.hdim(cx, cy, -FPC_GAP / 2, FPC_GAP / 2, -OUTER_H / 2 + 5)
        p.hdim(cx, cy, -POST_XY[0], POST_XY[0], OUTER_H / 2 + 6)

    def d_plate(p, cx, cy):
        p.hdim(cx, cy, -CAV_W / 2, CAV_W / 2, -CAV_H / 2 - 6)
        p.vdim(cx, cy, -CAV_H / 2, CAV_H / 2, -CAV_W / 2 - 6)
        p.hdim(cx, cy, -FPC_GAP / 2, FPC_GAP / 2, -CAV_H / 2 + FPC_DEPTH + 4)
        p.vdim(cx, cy, -CAV_H / 2, -CAV_H / 2 + FPC_DEPTH, FPC_GAP / 2 + 6)
        p.hdim(cx, cy, -POST_XY[0], POST_XY[0], CAV_H / 2 + 6)
        p.vdim(cx, cy, -POST_XY[1], POST_XY[1], CAV_W / 2 + 6)

    def d_back(p, cx, cy):
        p.hdim(cx, cy, -OUTER_W / 2, OUTER_W / 2, -OUTER_H / 2 - 6)
        p.vdim(cx, cy, -OUTER_H / 2, OUTER_H / 2, -OUTER_W / 2 - 6)
        p.hdim(cx, cy, -POST_XY[0], POST_XY[0], POST_XY[1] - 7)
        p.vdim(cx, cy, -POST_XY[1], POST_XY[1], POST_XY[0] - 7)
        p.text(cx, cy, "电池、TP4056 和稳压板贴在这一面的内侧", "tr", "middle")

    detail = {
        "front": (d_front, [
            "蓝线是四面墙和屏幕的位置，粘的时候对着它，不用切。",
            f"显示窗 {fmt(WINDOW_W)} × {fmt(WINDOW_H)}，比显示区每边大 {fmt(WINDOW_MARGIN)}。位置按显示区在屏幕上居中估算，是占位值：",
            "先给屏幕刷一张图，量显示区离屏幕各边多远，改掉脚本里的 ACTIVE_DX / ACTIVE_DY 再出图。"]),
        "inner": (d_ring, [
            f"正面板最后一层，粘在前面 {FACE_LAYERS} 片的背后。中间的洞 {fmt(POCKET_W)} × {fmt(POCKET_H)}：",
            f"屏幕嵌进去，比屏幕每边大 {fmt(PANEL_CLEAR)}；下边中间断到边，屏幕的排线从这里出去。",
            f"四角 Ø{fmt(POST_HEAD)} 是给托板那 4 颗螺丝的头让位，不是螺丝孔。"]),
        "plate": (d_plate, [
            "蓝框是建议的电路板位置，只刻线不切。装配时把板子摆好，对着它的安装孔现场钻 M2.5 的孔。",
            f"四角 Ø{fmt(POST_HOLE)} 过 M3 螺丝。螺丝从这一面拧进背面的铜柱，头藏在正面板内层的 Ø{fmt(POST_HEAD)} 孔里，不用倒角。",
            f"下边缺口 {fmt(FPC_GAP)} × {fmt(FPC_DEPTH)}：排线从这里折到托板背面，插进 DESPI-C73。"]),
        "back": (d_back, [
            "四角 Ø3.2，拧进托板背面的 4 根 M3 铜柱。想让背面齐平的话，可以把孔口倒一下角用沉头螺丝。",
            "要挂墙的话可以自己在上方加两个葫芦孔。"]),
    }

    pages = [page_overview(sheet, keys, counts), page_sheet(placed, sheet)]
    for key in ("front", "inner", "plate", "back"):
        if key in shapes:
            pages.append(page_part(shapes[key], *detail[key]))

    walls = [(k, shapes[k], label) for k, label in
             zip(WALL_KEYS, ["上墙 TOP", "下墙 BOTTOM", "左墙 LEFT", "右墙 RIGHT"]) if k in shapes]
    if walls:
        wp = Page("侧墙（WALL-*）",
                  "1:1。每条都这样画：下边 = 前边，粘在正面板背后；上边 = 后边，接后盖。左右两条刻了 UP 的那头接上墙。")
        for i, (key, shape, label) in enumerate(walls):
            cy = 46 + i * 40
            wp.draw(shape, 150, cy)
            wp.text(28, cy, label, "h2")
            wp.hdim(150, cy, -shape.w / 2, shape.w / 2, -WALL_H / 2 - 6)
            if key == "top":
                wp.vdim(150, cy, -WALL_H / 2, -WALL_H / 2 + KEY_Z, shape.w / 2 + 6)
                wp.hdim(150, cy, -3 * KEY_PITCH, -2 * KEY_PITCH, WALL_H / 2 + 3)
        wp.text(12, 191, f"墙高 {fmt(WALL_H)} = 托板 {fmt(PLATE_T)} + 铜柱 {fmt(POST)}。托板换了厚度就要重算。", "ts")
        wp.text(12, 196, f"按键孔 Ø{fmt(KEY_HOLE_D)}、间距 {fmt(KEY_PITCH)}（模块 147 × 12，第 1→7 键中心 132 mm，实测）；离前边 {fmt(KEY_Z)} 和两个 Ø3.2 安装孔还是占位值。", "ts")
        wp.text(12, 201, "两个 USB 口的高度也是占位值。保险的做法是先不切这两个口，装好板子量准了再补切或手工开。", "ts")
        pages.append(wp)

    paths = []
    for i, page in enumerate(pages, 1):
        path = args.svg_dir / f"page{i}.svg"
        path.write_text(page.svg(), encoding="utf-8")
        paths.append(path)
    tool = shutil.which("rsvg-convert")
    if not tool:
        raise SystemExit(f"wrote {args.dxf} and {len(paths)} SVG pages; install librsvg for the PDF")
    subprocess.run([tool, "-f", "pdf", "-o", str(args.pdf), *map(str, paths)], check=True)
    sheet_pdf = args.dxf.with_suffix(".pdf")
    subprocess.run([tool, "-f", "pdf", "-o", str(sheet_pdf), str(sheet_file)], check=True)
    print(f"wrote {args.dxf}\nwrote {sheet_file}\nwrote {sheet_pdf}\n"
          f"wrote {args.pdf} ({len(paths)} pages)\nsheet {sheet[0]:.1f} x {sheet[1]:.1f} mm")


if __name__ == "__main__":
    main()
