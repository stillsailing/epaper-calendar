"""Tests for pack_calendar.py and generate_pages.py. Run: python3 -m unittest discover -s scripts"""

import re
import tempfile
import unittest
import zlib
from datetime import date
from pathlib import Path

from PIL import Image

import convert_image as ci
import data_info
import generate_pages as gp
import pack_calendar as pc


def solid(code):
    return bytes([code]) * (ci.WIDTH * ci.HEIGHT)


class Blob(unittest.TestCase):
    def test_nibbles_match_vendor_color_get(self):
        # Color_get(): black 0, white 1, yellow 2, red 3, blue 5, green 6; first pixel high.
        self.assertEqual(pc.pack_nibbles(bytes([0x00, 0xFF, 0xFC, 0xE0, 0x03, 0x1C])),
                         bytes([0x01, 0x23, 0x56]))

    def test_round_trip_and_layout(self):
        pages = {20261109: solid(0xE0), pc.FALLBACK_DATE: solid(0xFF), 20261110: solid(0x03)}
        blob = pc.build_blob(pages)
        self.assertEqual(pc.read_blob(blob), pages)
        magic, version, count, width, height, total = pc.HEADER.unpack_from(blob)
        self.assertEqual((magic, version, count, width, height, total),
                         (b"ECAL", 3, 3, 800, 480, len(blob)))
        dates = [pc.ENTRY.unpack_from(blob, 16 + 16 * i)[0] for i in range(count)]
        self.assertEqual(dates, [0, 20261109, 20261110])

    def test_data_info_reads_a_partition_dump(self):
        pages = {20261109: solid(0xE0), 20261111: solid(0xFF), 20261100: solid(0xFF),
                 pc.FALLBACK_DATE: solid(0xFF)}
        dump = pc.build_blob(pages) + b"\xff" * 4096  # an erased partition's tail
        lines = data_info.describe(dump, date(2026, 11, 10))
        self.assertIn("day pages: 2, 2026-11-09 .. 2026-11-11, missing 2026-11-10", lines)
        self.assertIn("2026-11-10: MISSING", lines)
        self.assertIn("special pages: fallback", lines)
        with self.assertRaisesRegex(ValueError, "never flashed"):
            data_info.describe(b"\xff" * 4096)

    def test_festival_markers(self):
        pages = {20261225: solid(0xE0), 20270101: solid(0xFF)}
        blob = pc.build_blob(pages, [20270101, 20261225])
        self.assertEqual(pc.read_blob(blob), pages)
        self.assertEqual(pc.blob_festivals(blob), [20261225, 20270101])
        entries = [pc.ENTRY.unpack_from(blob, 16 + 16 * i) for i in range(4)]
        self.assertEqual(entries[2:], [(pc.FESTIVAL_BASE + 20261225, 0, 0, 0),
                                       (pc.FESTIVAL_BASE + 20270101, 0, 0, 0)])

    def test_text_entries(self):
        pages = {pc.WIFI_SETUP_KEY: solid(0xFF), 20261225: solid(0x00)}
        blob = pc.build_blob(pages, [20261225], {pc.HOTSPOT_KEY: b"Calendar-AB12\nabcdefgh"})
        self.assertEqual(pc.read_blob(blob), pages)
        self.assertEqual(pc.blob_text(blob, pc.HOTSPOT_KEY), b"Calendar-AB12\nabcdefgh")
        self.assertIsNone(pc.blob_text(blob, 3))
        self.assertEqual([pc.ENTRY.unpack_from(blob, 16 + 16 * i)[0] for i in range(4)],
                         [pc.WIFI_SETUP_KEY, pc.HOTSPOT_KEY, 20261225, pc.FESTIVAL_BASE + 20261225])
        with self.assertRaises(ValueError):
            pc.build_blob(pages, (), {pc.BATTERY_KEY: b"not a text key"})

    def test_format_constants_match_firmware(self):
        store = (pc.ROOT / "firmware/epaper_calendar/calendar_store.cpp").read_text()
        header = (pc.ROOT / "firmware/epaper_calendar/calendar_store.h").read_text()
        self.assertEqual(re.findall(r"kVersion = (\d+);", store), [str(pc.VERSION)])
        self.assertEqual(re.findall(r"kFestivalBase = (\d+);", header), [str(pc.FESTIVAL_BASE)])

    def test_corruption_is_detected(self):
        blob = bytearray(pc.build_blob({20261109: solid(0x00)}))
        blob[-5] ^= 0xFF
        with self.assertRaises(ValueError):
            pc.read_blob(bytes(blob))

    def test_partition_size_matches_csv(self):
        self.assertEqual(pc.partition_size(), 0x1D0000)


class MonthView(unittest.TestCase):
    def test_firmware_grid_matches_generator(self):
        sketch = (pc.ROOT / "firmware/epaper_calendar/epaper_calendar.ino").read_text()
        found = {name.lower(): int(value) for name, value in
                 re.findall(r"constexpr int kMonthGrid(\w+) = (\d+);", sketch)}
        self.assertEqual(found, {"left": gp.MONTH_GRID_LEFT, "right": gp.MONTH_GRID_RIGHT,
                                 "top": gp.MONTH_GRID_TOP, "bottom": gp.MONTH_GRID_BOTTOM})


class SpecialKeys(unittest.TestCase):
    KEYS = {"WifiSetup": pc.WIFI_SETUP_KEY, "WifiOk": pc.WIFI_OK_KEY, "Battery": pc.BATTERY_KEY,
            "Hotspot": pc.HOTSPOT_KEY}

    def test_firmware_keys_match_packer(self):
        sketch = (pc.ROOT / "firmware/epaper_calendar/epaper_calendar.ino").read_text()
        found = {name: int(value) for name, value in
                 re.findall(r"constexpr uint32_t k(\w+)Key = (\d+);", sketch)}
        self.assertEqual(found, self.KEYS)

    def test_keys_are_not_dates_or_months(self):
        keys = list(self.KEYS.values())
        self.assertEqual(len(set(keys)), len(keys))
        self.assertTrue(all(0 < key < 100 for key in keys))

    def test_hotspot_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self.assertIsNone(pc.read_hotspot(d))
            name, password = gp.hotspot(d)
            self.assertEqual(gp.hotspot(d), (name, password))  # Made once, then kept.
            self.assertEqual(pc.read_hotspot(d), f"{name}\n{password}".encode())
            (d / pc.HOTSPOT_FILE).write_text("Calendar-1\nshort\n")
            with self.assertRaises(ValueError):
                pc.read_hotspot(d)


class EndToEnd(unittest.TestCase):
    def test_generated_pages_pack_within_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            pages_dir, out = Path(tmp) / "pages", Path(tmp) / "data.bin"
            # Includes a six-week month (2027-05) and a leap day.
            gp.main(["-o", str(pages_dir), "--start", "2027-05-30", "--days", "3"])
            gp.main(["-o", str(pages_dir), "--start", "2028-02-29", "--days", "1"])
            # 2028-01-01 is a festival: it gets a page and a marker, kept across both runs.
            gp.main(["-o", str(pages_dir), "--start", "2028-01-01", "--days", "1"])
            pc.main([str(pages_dir), "-o", str(out)])
            pages = pc.read_blob(out.read_bytes())
            self.assertEqual(pc.blob_festivals(out.read_bytes()), [20280101])
            name, password = gp.hotspot(pages_dir)
            self.assertEqual(pc.blob_text(out.read_bytes(), pc.HOTSPOT_KEY),
                             f"{name}\n{password}".encode())
            del pages[20280101], pages[20280100]
            self.assertEqual(sorted(pages), [0, pc.WIFI_SETUP_KEY, pc.WIFI_OK_KEY, pc.BATTERY_KEY,
                                             20270500, 20270530, 20270531,
                                             20270600, 20270601, 20280200, 20280229])
            entries = [pc.ENTRY.unpack_from(out.read_bytes(), 16 + 16 * i) for i in range(len(pages))]
            sizes = {key: length for key, _, length, _ in entries}
            # 366 day pages plus 13 month views of this average size must fit. The
            # margin is thin since the download cache grew (2026-12-04); the real
            # 2027 data is 1.66 MB, and pack_calendar.py refuses data that does not
            # fit. The few special pages (the setup page with its QR code is the
            # largest) are left out.
            dated = [length for key, length in sizes.items() if key >= 10000]
            self.assertLess(sum(dated) / len(dated) * (366 + 13), pc.partition_size())

    def test_festival_pages_stay_in_palette_and_budget(self):
        import calendar_info as info
        palette = {(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0)}
        days = info.build(date(2026, 12, 1), 365)
        found = {}
        for today in days:
            for name in today.festivals + [today.term]:
                if name in gp.FESTIVAL_PAGES and name not in found:
                    found[name] = gp.festival_page(today)
        self.assertEqual(sorted(found), sorted(gp.FESTIVAL_PAGES))
        for name, image in found.items():
            self.assertEqual(image.size, (800, 480), name)
            self.assertLessEqual({c for _, c in image.getcolors(1 << 16)}, palette, name)
            packed = pc.pack_nibbles(ci.quantize(image))
            self.assertLess(len(zlib.compress(packed, 9)), 12000, name)

    def test_rejects_duplicate_and_ignores_unrelated_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            Image.new("RGB", (800, 480), "white").save(d / "2026-11-09.png")
            Image.new("RGB", (800, 480), "white").save(d / "notes.png")
            Image.new("RGB", (800, 480), "white").save(d / "2026-11.png")
            Image.new("RGB", (800, 480), "white").save(d / "2026-13.png")
            Image.new("RGB", (800, 480), "white").save(d / "battery.png")
            Image.new("RGB", (800, 480), "white").save(d / "wifi-ok.png")
            self.assertEqual(sorted(pc.collect(d)), [pc.WIFI_OK_KEY, pc.BATTERY_KEY, 20261100, 20261109])
            Image.new("RGB", (800, 480), "white").save(d / "2026-11-09.jpg")
            with self.assertRaises(ValueError):
                pc.collect(d)


if __name__ == "__main__":
    unittest.main()
