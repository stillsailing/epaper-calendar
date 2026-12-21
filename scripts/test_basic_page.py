"""Tests for the basic page: the firmware's basic_page.cpp, built on the Mac, must draw
exactly what scripts/basic_page.py draws, and basic_font.h must be up to date.
Run: python3 -m unittest discover -s scripts"""

import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path

import basic_page as bp
import pack_calendar as pc

SCRIPTS = Path(__file__).resolve().parent
SKETCH = SCRIPTS.parent / "firmware/epaper_calendar"


class Font(unittest.TestCase):
    def test_generated_files_are_current(self):
        glyphs = bp.build_glyphs()
        self.assertEqual(bp.HEADER.read_text(), bp.header_text(glyphs),
                         "basic_font.h is stale: run python3 scripts/basic_page.py")
        self.assertEqual(bp.PREVIEW_JS.read_text(), bp.preview_js(glyphs),
                         "preview/basic-font.js is stale: run python3 scripts/basic_page.py")


@unittest.skipUnless(shutil.which("clang++"), "needs clang++")
class Firmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tool = Path(cls.tmp.name) / "basic_check"
        subprocess.run(["clang++", "-std=c++17", "-O2", "-Wall", "-Werror", "-I", str(SKETCH),
                        str(SCRIPTS / "host/basic_check.cpp"), str(SKETCH / "basic_page.cpp"),
                        "-o", str(cls.tool)], check=True)
        cls.glyphs = bp.build_glyphs()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def firmware(self, key):
        return subprocess.run([str(self.tool), str(key)], capture_output=True)

    def test_matches_the_python_layout(self):
        # Single and double digits, weekends, 4/5/6-row months, a leap day, year ends.
        for day in (date(2028, 1, 15), date(2027, 2, 1), date(2028, 2, 29), date(2027, 12, 31),
                    date(2030, 3, 31), date(2027, 11, 30), date(2099, 12, 31), date(2000, 1, 1)):
            with self.subTest(day=day):
                result = self.firmware(day.year * 10000 + day.month * 100 + day.day)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, pc.pack_nibbles(bp.render(day, self.glyphs)))

    def test_rejects_dates_that_do_not_exist(self):
        for key in (20270229, 20271301, 20270100, 19991231, 21000101, 0):
            with self.subTest(key=key):
                self.assertEqual(self.firmware(key).returncode, 1)


if __name__ == "__main__":
    unittest.main()
