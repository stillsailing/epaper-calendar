#!/usr/bin/env python3
"""1:1 layout drawing for the back of the plate (docs/enclosure.md).

Everything electrical is taped or screwed to the back of the 3 mm plate: the
three boards, the Li-ion cell, the TP4056 charge board and the buck-boost
regulator. This writes A4 landscape pages as SVG to .build/enclosure/plate/ and
joins them into enclosure/plate-layout.pdf with rsvg-convert (brew install
librsvg). Print at 100 % / actual size and check the 100 mm bar on each page.

No dimension is repeated here: the constants come from the `layout` echo of
enclosure/calendar_frame.scad, so the drawing cannot drift from the model.
Needs OpenSCAD on PATH (brew install --cask openscad@snapshot).

Units: mm. The plate is drawn as seen from the back -- the side the parts are
on, the side you look at while building -- so left and right match what you see
with the frame face down. +x is right, +y is up, the origin is the frame centre.
"""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAD = ROOT / "enclosure" / "calendar_frame.scad"

PAGE_W, PAGE_H = 297.0, 210.0
FONT = "PingFang SC, Hiragino Sans GB, sans-serif"

CSS = """
.cut { fill: none; stroke: #000; stroke-width: 0.4; }
.hole { fill: none; stroke: #c00; stroke-width: 0.35; }
.ref { fill: none; stroke: #999; stroke-width: 0.25; stroke-dasharray: 2 1.2; }
.part { fill: #f1ece0; stroke: #8a7a52; stroke-width: 0.3; }
.cell { fill: #f6dcd8; stroke: #a8564c; stroke-width: 0.3; }
.pwr  { fill: #dfe8f5; stroke: #43618f; stroke-width: 0.3; }
.wire { fill: none; stroke: #2a8a4a; stroke-width: 0.5; stroke-dasharray: 3 1.5; }
.wire3 { fill: none; stroke: #c0392b; stroke-width: 0.7; }
.conn { fill: #c0392b; stroke: none; }
.dim { stroke: #2a5db0; stroke-width: 0.2; fill: none; }
.dimt { fill: #2a5db0; font-size: 2.8px; }
.t { font-size: 3.2px; fill: #000; }
.ts { font-size: 2.6px; fill: #444; }
.tn { font-size: 2.3px; fill: #2a8a4a; }
.tr { font-size: 2.6px; fill: #777; }
.h1 { font-size: 6px; font-weight: bold; }
.h2 { font-size: 4.2px; font-weight: bold; }
.lbl { font-size: 3px; fill: #000; font-weight: bold; }
"""


def fmt(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def text_w(s, size=3.0):
    """Rough width of a label in mm: CJK is square, everything else about half."""
    return sum(size if ord(c) > 0x2000 else size * 0.55 for c in s)


def read_layout(binary):
    """Run the model once and return its `layout` echo as a dict."""
    with tempfile.TemporaryDirectory() as tmp:
        echo = Path(tmp) / "layout.echo"
        result = subprocess.run([binary, "-D", 'part="foot"', "-o", str(echo), str(SCAD)],
                                capture_output=True, text=True)
        # An echo-only export does not stop on a failed assert, so check the log.
        if result.returncode or "ERROR" in result.stderr or "WARNING" in result.stderr:
            raise SystemExit(f"openscad failed:\n{result.stderr}")
        match = re.search(r"^ECHO: layout = (\[.*\])$", echo.read_text(), re.M)
    if not match:
        raise SystemExit(f"{SCAD} did not echo the layout parameters")
    return dict(json.loads(match.group(1)))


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
        self.text(x + 102, y + 1, "100 mm：打印后量这条线，不是 100 mm 就别照着画", "ts")

    def svg(self):
        body = "\n".join(self.items)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{PAGE_W}mm" height="{PAGE_H}mm" '
                f'viewBox="0 0 {PAGE_W} {PAGE_H}" font-family="{FONT}">\n<style>{CSS}</style>\n'
                f'<rect width="{PAGE_W}" height="{PAGE_H}" fill="#fff"/>\n{body}\n</svg>\n')


class View:
    """Draws in model coordinates (origin at the frame centre, y up)."""

    def __init__(self, page, cx, cy):
        self.p, self.cx, self.cy = page, cx, cy

    def X(self, x):
        return self.cx + x

    def Y(self, y):
        return self.cy - y

    def rect(self, x, y, w, h, cls="cut", rx=0):
        r = f' rx="{rx}"' if rx else ""
        self.p.add(f'<rect class="{cls}" x="{self.X(x - w / 2):.2f}" y="{self.Y(y + h / 2):.2f}" '
                   f'width="{w:.2f}" height="{h:.2f}"{r}/>')

    def path(self, d, cls="wire"):
        self.p.add(f'<path class="{cls}" d="{d}"/>')

    def lane(self, pts, cls="wire"):
        d = "M" + " L".join(f"{self.X(x):.2f} {self.Y(y):.2f}" for x, y in pts)
        self.path(d, cls)

    def dot(self, x, y, r=0.8):
        self.p.add(f'<circle class="conn" cx="{self.X(x):.2f}" cy="{self.Y(y):.2f}" r="{r}"/>')

    def circle(self, x, y, d, cls="hole"):
        self.p.add(f'<circle class="{cls}" cx="{self.X(x):.2f}" cy="{self.Y(y):.2f}" r="{d / 2:.2f}"/>')

    def cross(self, x, y, arm=2.2):
        X, Y = self.X(x), self.Y(y)
        self.path(f"M{X - arm:.2f} {Y:.2f}h{2 * arm:.2f}M{X:.2f} {Y - arm:.2f}v{2 * arm:.2f}", "hole")

    def label(self, x, y, s, cls="lbl", anchor="middle", rotate=0):
        self.p.text(self.X(x), self.Y(y), s, cls, anchor, rotate)

    def hdim(self, x1, x2, y, label=None):
        X1, X2, Y = self.X(x1), self.X(x2), self.Y(y)
        self.path(f"M{X1:.2f} {Y - 1.5:.2f}v3M{X2:.2f} {Y - 1.5:.2f}v3M{X1:.2f} {Y:.2f}H{X2:.2f}", "dim")
        self.p.text((X1 + X2) / 2, Y - 0.8, label or fmt(abs(x2 - x1)), "dimt", "middle")

    def vdim(self, y1, y2, x, label=None):
        X, Y1, Y2 = self.X(x), self.Y(y1), self.Y(y2)
        self.path(f"M{X - 1.5:.2f} {Y1:.2f}h3M{X - 1.5:.2f} {Y2:.2f}h3M{X:.2f} {Y1:.2f}V{Y2:.2f}", "dim")
        self.p.text(X - 0.8, (Y1 + Y2) / 2, label or fmt(abs(y2 - y1)), "dimt", "middle", -90)


def parts(L):
    """[(key, name, class, x, y, w, h, note)] in the order they are assembled."""
    e, a, d = L["esp32"], L["adapter"], L["ds3231"]
    bx, by, bw, bh, _ = L["battery"]
    cx, cy, cw, ch, _ = L["charger"]
    rx, ry, rw, rh, _ = L["regulator"]
    return [
        ("adapter", "DESPI-C73", "part", a[4], a[5], a[0], a[1], "排线插座朝下，压在托板的排线槽上"),
        ("esp32", "ESP32-L", "part", e[4], e[5], e[0], e[1], "USB-C 朝左贴墙；按键那一排朝上"),
        ("ds3231", "DS3231", "part", d[4], d[5], d[0], d[1], "紧贴开发板下排的 SDA/SCL 端"),
        ("battery", "锂电池", "cell", bx, by, bw, bh, "引线朝右，接 ⑧ 的 B+/B−"),
        ("charger", "⑧ TP4056 充电板", "pwr", cx, cy, cw, ch, "USB-C 朝右贴墙，充电口"),
        ("regulator", "⑨ 升降压稳压板", "pwr", rx, ry, rw, rh, "比照片转 180°：OUT 朝左，正对橙色排针"),
    ]


def page_overview(L):
    pw, ph, py, pt = L["plate"]
    left, bottom = -pw / 2, py - ph / 2
    elec, dupont, plate_back, z_lid = L["depth"]
    p = Page("托板背面排布（2026-12-10）",
             "所有板子、电池、充电板、稳压板都装在托板背面。后盖上不再挂任何东西，拆后盖不会拽到线。")
    y = 32
    for line in [
        f"托板：{fmt(pw)} × {fmt(ph)} mm，3 mm 板，背面可用深度 {fmt(elec)} mm（托板背面到后盖内面）。",
        "下面的坐标都是“从托板左下角量”，看的方向是背面朝自己、边框正面朝下，和第 2 页的图一致。",
        f"最高的一摞定了 {fmt(elec)} mm：排针上插一个母杜邦头，从板面起约 {fmt(dupont)} mm，"
        f"加 3 mm 铜柱和 1.6 mm 板厚 = {fmt(3 + 1.6 + dupont)} mm。所以铜柱用 3 mm，不要用 5 mm。",
    ]:
        p.text(12, y, line)
        y += 5.5

    y += 3
    p.text(12, y, "装在托板背面的六样东西", "h2")
    y += 7.5
    cols = [12, 46, 74, 112, 166]
    for i, head in enumerate(["零件", "尺寸 mm", "中心 x / y", "x 范围 / y 范围", "朝向和说明"]):
        p.text(cols[i], y, head, "h2")
    y += 1.5
    p.add(f'<path class="ref" d="M12 {y}H285"/>')
    y += 4.5
    for _, name, _, px, pyy, w, h, note in parts(L):
        mx, my = px - left, pyy - bottom
        p.text(cols[0], y, name)
        p.text(cols[1], y, f"{fmt(w)} × {fmt(h)}")
        p.text(cols[2], y, f"{fmt(mx)} / {fmt(my)}")
        p.text(cols[3], y, f"{fmt(mx - w / 2)}–{fmt(mx + w / 2)} / {fmt(my - h / 2)}–{fmt(my + h / 2)}", "ts")
        p.text(cols[4], y, note, "ts")
        y += 5.2

    y += 4
    p.text(12, y, "接线顺序（从右往左，线互不交叉）", "h2")
    y += 5.5
    for line in [
        "① 电池引线 → ⑧ 的 B+、B−（已焊好，别拆）。电池放在 ⑧ 左边，引线朝右，约 20 mm 就够。",
        "② ⑧ 的 OUT+、OUT− → ⑨ 的 VIN、GND。这一段最长（约 170 mm），走托板中间那条空走廊，"
        "从右下角往左上角斜着拉。长在输入侧是故意的：输出侧要短。",
        "③ ⑨ 的 OUT、GND → 开发板橙色排针 3.3V、GND。只有约 15 mm —— ⑨ 就贴在橙色排针正上方，"
        "OUT 那头朝左。470 µF 电容并在 ⑨ 的 OUT/GND 上，立着放，它比两块板都高。",
        "④ 按键模块 9 芯排线从上边框垂下来，走开发板上方那条带子接上排；黄、橙、红三根绕过开发板"
        "右端接下排 T0、T2、T3（和现在的接法一样，不用改）。",
        "⑤ DS3231 四根线往上 5 mm 接下排 GND、3V3、SDA、SCL。",
        "⑥ DESPI-C73 的 8 针往左 12 mm 接开发板左侧 8 针；屏幕排线从托板的槽里穿上来插它。",
    ]:
        for i, chunk in enumerate(wrap(line, 96)):
            p.text(12 if i == 0 else 15, y, chunk)
            y += 4.6
        y += 0.8

    y += 2
    p.text(12, y, "装配时要注意的", "h2")
    y += 5.5
    for line in [
        "固定方式：三块电路板用 M2.5 铜柱（3 mm），对着板子自己的安装孔在托板上钻孔；"
        "电池、⑧、⑨ 用双面胶贴。板上的孔位这里没画 —— 把板子按位置压上去，用笔从孔里点一下再钻。",
        "电池是软包，别把线勒在它上面，也别让螺丝顶住它。",
        "两个 USB 开孔见第 3 页，装好之后再钻（这样按实际位置钻，不会偏）。",
        "⑧ 和 ⑨ 的长宽没量过，图上按常见尺寸多留了 1 mm。量完如果差得多，改"
        " calendar_frame.scad 里的 charger / regulator 两行，重新生成这张图。",
    ]:
        for i, chunk in enumerate(wrap(line, 96)):
            p.text(12 if i == 0 else 15, y, chunk)
            y += 4.6
        y += 0.8
    return p


def wrap(text, width):
    """Wrap on character count: the text is mostly Chinese, so words do not help."""
    out, line = [], ""
    for ch in text:
        line += ch
        if len(line) >= width:
            out.append(line)
            line = ""
    if line:
        out.append(line)
    return out


def page_plate(L):
    pw, ph, py, pt = L["plate"]
    nw, nh = L["notch"]
    fx, fw, fy0, fy1 = L["fpc"]
    iw, ih = L["inner"]
    bxx, byy, bd = L["boss"]
    kx, kw, kguide, kspan, kcount = L["keypad"]
    left, bottom = -pw / 2, py - ph / 2

    p = Page("托板背面 1:1（装配时朝自己的那一面）",
             "黑线是托板外形和要锯的槽，红十字是各块的中心，绿色虚线是走线通道。"
             "贴在托板背面描位置用；其余中心尺寸见第 1 页表格，都从托板左下角量。")
    v = View(p, PAGE_W / 2, 112)

    # Frame walls and corner bosses, for reference only.
    v.rect(0, 0, iw, ih, "ref")
    for sx in (-1, 1):
        for sy in (-1, 1):
            v.circle(sx * bxx, sy * byy, bd, "ref")

    # Plate outline with the two bottom notches and the flex-cable slot.
    top = py + ph / 2
    pts = [(left, bottom + nh), (left + nw, bottom + nh), (left + nw, bottom),
           (fx - fw / 2, bottom), (fx - fw / 2, fy1), (fx + fw / 2, fy1), (fx + fw / 2, bottom),
           (-left - nw, bottom), (-left - nw, bottom + nh), (-left, bottom + nh),
           (-left, top), (left, top)]
    v.path("M" + " L".join(f"{v.X(x):.2f} {v.Y(y):.2f}" for x, y in pts) + " Z", "cut")

    # Key module above the plate, so the ribbon's drop is visible.
    v.rect(kx, (kguide + ih / 2) / 2, kw, ih / 2 - kguide, "ref")
    v.label(kx, kguide + 2.5, "7 键按键模块（在托板上方，装在边框上）", "ts")
    for i in range(kcount):
        v.circle(kx - kspan / 2 + i * kspan / (kcount - 1), (kguide + ih / 2) / 2, 4, "ref")

    # Wire lanes first, so the parts draw over them.
    e, a, d = L["esp32"], L["adapter"], L["ds3231"]
    bx, by, bw, bh, _ = L["battery"]
    cx, cy, cw, ch, _ = L["charger"]
    rx, ry, rw, rh, _ = L["regulator"]
    etop, ebot, eright = e[5] + e[1] / 2, e[5] - e[1] / 2, e[4] + e[0] / 2
    #  cell -> charger, charger -> regulator (the long one, hugging the board tops),
    #  regulator -> the orange header, then the three signal runs.
    v.lane([(bx + bw / 2, by + 6), (cx - cw / 2 - 4, by + 6), (cx - cw / 2, cy - 4)])
    v.lane([(cx - cw / 2, cy + 3), (cx - cw / 2 - 16, cy + 12), (8, 24), (-22, etop + 2),
            (rx + rw / 2, etop + 2), (rx + rw / 2, ry - 2)])
    v.lane([(rx - rw / 2, ry - 3), (rx - rw / 2 + 3, ry - 8), (rx - rw / 2 + 3, etop)], "wire3")
    v.lane([(d[4] + d[0] / 2 - 5, d[5] + d[1] / 2), (d[4] + d[0] / 2 - 5, ebot)])
    v.lane([(a[4] - a[0] / 2, a[5] + 8), (eright, a[5] + 8)])
    v.lane([(kx - kspan / 2 + 8, kguide), (-56, 50), (-50, etop)])
    v.lane([(-44, kguide), (-30, 48), (eright + 6, 40), (eright + 6, ebot + 6), (eright, ebot + 6)])

    # Parts: the centre cross is what you mark, so keep the text off it. A short
    # box only has room for one line.
    for key, name, cls, px, pyy, w, h, _ in parts(L):
        v.rect(px, pyy, w, h, cls, rx=1)
        v.cross(px, pyy, 1.8)
        line = f"{name}  {fmt(w)} × {fmt(h)}"
        if h >= 28:
            v.label(px, pyy - 5.5, name)
            v.label(px, pyy - 9.5, f"{fmt(w)} × {fmt(h)}", "ts")
        elif text_w(line) < w - 2:
            v.label(px, pyy - 5, line)
        elif px > 0:  # no room inside: hang it off the end that faces the middle
            v.label(px + w / 2, pyy + h / 2 + 3, line, anchor="end")
        else:
            v.label(px - w / 2, pyy + h / 2 + 3, line, anchor="start")

    # Edges of the ESP32-L that matter.
    v.label(e[4] + 6, etop - 3.5, "↑ 上排（黑白灰紫蓝绿 · 橙色 2×3 在这头 →）", "ts")
    v.label(e[4], ebot + 5.5, "↓ 下排（← SDA SCL 这头 · T0 T2 T3 →）", "ts")
    v.label(e[4] - e[0] / 2 + 9, e[5] + 9, "USB-C", "ts")
    v.label(eright - 7, e[5] + 9, "8 针", "ts")
    v.label(rx, ry + rh / 2 - 3.2, "← OUT   VIN →", "ts")
    v.label(cx, cy + ch / 2 - 3.2, "← 针脚   USB-C →", "ts")
    v.label(bx, by + bh / 2 - 3.2, "引线这头 →", "ts")

    # Lane captions.
    v.label(14, 26, "⑧ → ⑨ 的两根线走这条空走廊（约 170 mm）", "tn", "start")
    v.label(rx - rw / 2 + 6, etop + 0.8, "约 15 mm", "tn", "start")
    v.label(kx - 38, 52, "按键 9 芯排线", "tn", "start")
    v.label(eright + 9, ebot + 14, "黄橙红绕到下排", "tn", "start")

    # Dimensions: each part's centre from the left and bottom edges. The rest of
    # the numbers are in the table on page 1.
    for i, (x, _lbl) in enumerate([(e[4], "esp32"), (bx, "battery"), (cx, "charger")]):
        v.hdim(left, x, top + 6 + i * 6)
    for i, yv in enumerate([e[5], by, ry]):
        v.vdim(bottom, yv, left - 7 - i * 7)
    v.hdim(left, -left, bottom - 14, f"{fmt(pw)}")
    v.vdim(bottom, top, -left + 7, f"{fmt(ph)}")
    v.hdim(fx - fw / 2, fx + fw / 2, bottom - 5, f"排线槽 {fmt(fw)}")
    v.label(left + nw + 18, bottom + nh / 2, f"← 两角切 {fmt(nw)} × {fmt(nh)}", "ts", "start")
    return p


def page_walls(L):
    iw, ih = L["inner"]
    pwx, pwz = L["prog_hole"]
    cwx, cwz = L["charge_hole"]
    plug_w, plug_h = L["usb_plug"]
    elec, dupont, plate_back, z_lid = L["depth"]
    outer_h = ih + 4.8  # the two 2.4 mm walls
    slot_w, slot_h = plug_w + 0.5, plug_h
    p = Page("两个 USB 开孔，装好之后再钻",
             "一个给开发板烧程序（左墙），一个给 TP4056 充电（右墙）。先把板子都装好，"
             "再按实物位置画线，下面的尺寸是核对用的。")

    y = 32
    for line in [
        f"开孔大小：{fmt(slot_w)} × {fmt(slot_h)} mm 的横槽。做法：钻两个 Ø{fmt(slot_h)} 的孔，"
        f"中心间距 {fmt(slot_w - slot_h)} mm，再把中间的料修掉。",
        "位置：沿墙的方向从边框下边缘量，深度方向从边框正面量（正面就是装屏幕那一面的外表面）。",
        "两个孔在相对的两面墙上，互不相干；钻的时候垫块木头在里面，别让钻头顶到板子。",
        "两面墙都画成“下边缘在左”，所以其中一面和你站在外面看是左右反的；以标注的数字为准。",
    ]:
        p.text(12, y, line)
        y += 5.5

    for i, (name, side, hy, hz, note) in enumerate([
        ("左墙：烧程序（ESP32-L 的 USB-C）", -1, pwx, pwz, "对准开发板自己的 USB-C 口"),
        ("右墙：充电（TP4056 的 USB-C）", 1, cwx, cwz, "对准充电板的 USB-C 口"),
    ]):
        base = 62 + i * 60
        p.text(12, base, name, "h2")
        p.text(12, base + 5.5, f"{note}：从下边缘 {fmt(hy + outer_h / 2)} mm，从正面 {fmt(hz)} mm"
                               f"（= 从边框后沿 {fmt(z_lid - hz)} mm）")
        v = View(p, PAGE_W / 2, base + 40)
        # The wall seen from outside: height along Y, depth along Z (front face at z = 0).
        wall_h, wall_d = outer_h, z_lid
        p.add(f'<rect class="cut" x="{v.X(-wall_h / 2):.2f}" y="{v.Y(wall_d):.2f}" '
              f'width="{wall_h:.2f}" height="{wall_d:.2f}"/>')
        p.text(v.X(-wall_h / 2), v.Y(wall_d) - 2, "边框正面 ↑", "ts")
        p.text(v.X(-wall_h / 2), v.Y(0) + 4, "后盖那一边 ↓（这里再加 3 mm 后盖）", "ts")
        p.text(v.X(-wall_h / 2) - 2, v.Y(wall_d / 2), "下边缘", "ts", "end")
        p.text(v.X(wall_h / 2) + 2, v.Y(wall_d / 2), "上边缘", "ts")
        # The slot, drawn where it lands on this wall.
        sy = hy
        p.add(f'<rect class="hole" x="{v.X(sy - slot_w / 2):.2f}" y="{v.Y(hz + slot_h / 2):.2f}" '
              f'width="{slot_w:.2f}" height="{slot_h:.2f}" rx="{slot_h / 2:.2f}"/>')
        for s in (-1, 1):
            v.circle(sy + s * (slot_w - slot_h) / 2, hz, slot_h)
        v.cross(sy, hz, 2.0)
        v.hdim(-wall_h / 2, sy, -9, f"{fmt(sy + wall_h / 2)}")
        v.vdim(0, hz, wall_h / 2 + 8, f"{fmt(hz)} 从正面")
        v.vdim(hz, wall_d, wall_h / 2 + 16, f"{fmt(wall_d - hz)} 从后沿")

    p.text(12, PAGE_H - 26, "深度这一摞（从边框正面往后）", "h2")
    p.text(12, PAGE_H - 20,
           f"正面 2 + 屏 0.91 + 泡棉 1 + 托板 3 = {fmt(plate_back)} mm，"
           f"托板背面再留 {fmt(elec)} mm，到后盖内面共 {fmt(z_lid)} mm，外面再加 3 mm 后盖。")
    p.text(12, PAGE_H - 14.5,
           f"那 {fmt(elec)} mm 是被杜邦头定死的：板 1.6 + 铜柱 3 + 排针上的母头 {fmt(dupont)} "
           f"= {fmt(1.6 + 3 + dupont)} mm。铜柱必须用 3 mm 的，换成 5 mm 就顶到后盖了。")
    return p


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "enclosure/plate-layout.pdf")
    parser.add_argument("--svg-dir", type=Path, default=ROOT / ".build/enclosure/plate")
    args = parser.parse_args(argv)

    binary = shutil.which("openscad") or "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"
    if not Path(binary).exists():
        raise SystemExit("OpenSCAD not found: brew install --cask openscad@snapshot")
    L = read_layout(binary)

    args.svg_dir.mkdir(parents=True, exist_ok=True)
    pages = [page_overview(L), page_plate(L), page_walls(L)]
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
