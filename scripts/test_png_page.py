"""Tests for the firmware's PNG decoder (png_page.cpp), built on the Mac with
host/miniz.h standing in for the ESP32 ROM inflater.
Run: python3 -m unittest discover -s scripts"""

import random
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image

import convert_image as ci
import pack_calendar as pc

SCRIPTS = Path(__file__).resolve().parent
SKETCH = SCRIPTS.parent / "firmware/epaper_calendar"
COLORS = [rgb for _, _, rgb in ci.PALETTE]


def six_color_image(seed, mode="RGB"):
    """Random blocks and noise in the six panel colors."""
    rng = random.Random(seed)
    image = Image.new("RGB", (ci.WIDTH, ci.HEIGHT), (255, 255, 255))
    for _ in range(60):
        x, y = rng.randrange(ci.WIDTH), rng.randrange(ci.HEIGHT)
        image.paste(rng.choice(COLORS), (x, y, x + rng.randrange(1, 200), y + rng.randrange(1, 120)))
    pixels = image.load()
    for _ in range(5000):
        pixels[rng.randrange(ci.WIDTH), rng.randrange(ci.HEIGHT)] = rng.choice(COLORS)
    return image if mode == "RGB" else image.convert(mode)


def expected(image):
    """Panel bytes the Mac pipeline (pack_calendar.py) makes of the same image."""
    return pc.pack_nibbles(ci.quantize(ci.prepare(image)))


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def paeth(a, b, c):
    p = a + b - c
    pa, pb, pc_ = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc_ else b if pb <= pc_ else c


def filtered(rows, bpp, rng):
    """Rows with a random filter each, so all five filters are exercised."""
    out, prev = bytearray(), bytes(len(rows[0]))
    for row in rows:
        kind = rng.randrange(5)
        line = bytearray([kind])
        for i, v in enumerate(row):
            a = row[i - bpp] if i >= bpp else 0
            c = prev[i - bpp] if i >= bpp else 0
            pred = [0, a, prev[i], (a + prev[i]) >> 1, paeth(a, prev[i], c)][kind]
            line.append((v - pred) & 0xFF)
        out += line
        prev = row
    return bytes(out)


def raw_png(image, seed=0, idat_size=97, interlace=0):
    """An RGB PNG written by hand: random filters, IDAT split into small chunks."""
    rng = random.Random(seed)
    data = image.tobytes()
    stride = image.width * 3
    rows = [data[i:i + stride] for i in range(0, len(data), stride)]
    stream = zlib.compress(filtered(rows, 3, rng), 6)
    header = struct.pack(">IIBBBBB", image.width, image.height, 8, 2, 0, 0, interlace)
    body = b"".join(chunk(b"IDAT", stream[i:i + idat_size]) for i in range(0, len(stream), idat_size))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"tEXt", b"note\0x") + body + \
        chunk(b"IEND", b"")


@unittest.skipUnless(shutil.which("clang++"), "needs clang++")
class PngPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.tool = cls.dir / "png_check"
        subprocess.run(["clang++", "-std=c++17", "-O2", "-Wall", "-Werror",
                        "-I", str(SCRIPTS / "host"), "-I", str(SKETCH),
                        str(SCRIPTS / "host/png_check.cpp"), str(SKETCH / "png_page.cpp"),
                        "-lz", "-o", str(cls.tool)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def decode(self, png_bytes):
        path = self.dir / "page.png"
        path.write_bytes(png_bytes)
        return subprocess.run([str(self.tool), str(path)], capture_output=True)

    def save(self, image, **options):
        path = self.dir / "saved.png"
        image.save(path, **options)
        return path.read_bytes()

    def assertDecodes(self, png_bytes, image):
        result = self.decode(png_bytes)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(len(result.stdout), pc.PAGE_BYTES)
        self.assertEqual(result.stdout, expected(image))

    def assertRejected(self, png_bytes, message):
        result = self.decode(png_bytes)
        self.assertEqual(result.returncode, 1)
        self.assertIn(message, result.stderr.decode())

    def test_pillow_modes(self):
        image = six_color_image(1)
        self.assertDecodes(self.save(image), image)
        self.assertDecodes(self.save(image, optimize=True), image)
        palette = image.quantize(colors=6, dither=Image.Dither.NONE)
        self.assertDecodes(self.save(palette), image)
        self.assertDecodes(self.save(palette, bits=4), image)
        self.assertDecodes(self.save(image.convert("RGBA")), image)

    def test_low_bit_depths(self):
        two = Image.new("1", (ci.WIDTH, ci.HEIGHT), 1)
        two.paste(0, (100, 50, 433, 401))
        self.assertDecodes(self.save(two), two.convert("RGB"))
        gray = two.convert("L")
        self.assertDecodes(self.save(gray), gray.convert("RGB"))

    def test_transparency_over_white(self):
        image = six_color_image(2).convert("RGBA")
        image.paste((0, 0, 0, 0), (0, 0, 400, 240))  # Fully transparent: white.
        flat = Image.new("RGB", image.size, (255, 255, 255))
        flat.paste(image, mask=image.getchannel("A"))
        self.assertDecodes(self.save(image), flat)

    def test_every_filter_and_split_data(self):
        image = six_color_image(3)
        self.assertDecodes(raw_png(image, seed=3, idat_size=97), image)
        self.assertDecodes(raw_png(image, seed=4, idat_size=65536), image)

    def test_rejects_bad_files(self):
        image = six_color_image(4)
        good = raw_png(image)
        bad_crc = bytearray(good)
        bad_crc[8 + 8 + 13] ^= 0x01  # IHDR's CRC.
        self.assertRejected(bytes(bad_crc), "CRC")
        bad_data = bytearray(good)
        bad_data[len(good) // 2] ^= 0x55  # Caught by the inflater, a filter or the CRC.
        self.assertEqual(self.decode(bytes(bad_data)).returncode, 1)
        self.assertRejected(good[:len(good) // 2], "truncated")
        self.assertRejected(good[:-12], "truncated")
        self.assertRejected(b"GIF89a" + good[6:], "not a PNG")
        self.assertRejected(raw_png(image.resize((400, 240))), "800 x 480")
        self.assertRejected(raw_png(image, interlace=1), "interlaced")
        self.assertRejected(self.save(image.convert("I;16")), "bit depth")


if __name__ == "__main__":
    unittest.main()
