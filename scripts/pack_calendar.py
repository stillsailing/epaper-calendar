#!/usr/bin/env python3
"""Pack dated calendar pages into the firmware's "calendar" flash partition.

Input is a directory of images named YYYY-MM-DD.png (or .jpg/.bmp), month views
named YYYY-MM.png, plus an optional fallback.png shown when the clock is unset or
a date has no page, an optional battery.png shown when the batteries run low, and
the Wi-Fi setup pages wifi-setup.png and wifi-ok.png with wifi-hotspot.txt (the
setup hotspot's name and password, one per line; all three written by
generate_pages.py).
An optional festivals.txt (lines "YYYY-MM-DD name", written by generate_pages.py)
lists the days the festival keys jump between.
Each page is quantized with convert_image.py, packed two pixels per byte in
the panel's own 4-bit codes, and zlib-compressed.

Blob layout (little-endian), read by calendar_store.cpp:
  header  16 B: "ECAL", u16 version=3, u16 count, u16 width, u16 height, u32 total size
  entries 16 B each, sorted by key: u32 YYYYMMDD (YYYYMM00 = month view,
          0 = fallback, 1 = Wi-Fi setup page, 2 = "Wi-Fi saved" page,
          3 kept for a Wi-Fi failure page, 4 = battery page, 5 = hotspot text),
          u32 offset, u32 length, u32 CRC-32 of the stored bytes.
          Text entries (key 5: "name\npassword", UTF-8) are stored raw.
          Festival markers follow the pages: key 100000000 + YYYYMMDD, offset,
          length and CRC all 0, one per festival day that has a page.
  data    page zlib streams, each inflating to 192,000 bytes, and raw text
"""

import argparse
import re
import struct
import sys
import zlib
from datetime import date, timedelta
from pathlib import Path

import convert_image as ci

ROOT = Path(__file__).resolve().parent.parent
PARTITIONS = ROOT / "firmware/epaper_calendar/partitions.csv"
DEFAULT_OUTPUT = ROOT / ".build/calendar-data.bin"

MAGIC = b"ECAL"
VERSION = 3
HEADER = struct.Struct("<4sHHHHI")
ENTRY = struct.Struct("<IIII")
FALLBACK_DATE = 0
# Special keys, as k*Key in epaper_calendar.ino.
WIFI_SETUP_KEY = 1
WIFI_OK_KEY = 2
BATTERY_KEY = 4
HOTSPOT_KEY = 5
TEXT_KEYS = {HOTSPOT_KEY}
SPECIAL_PAGES = {"fallback": FALLBACK_DATE, "wifi-setup": WIFI_SETUP_KEY,
                 "wifi-ok": WIFI_OK_KEY, "battery": BATTERY_KEY}
HOTSPOT_FILE = "wifi-hotspot.txt"
FESTIVAL_BASE = 100_000_000  # kFestivalBase in calendar_store.h
FESTIVALS_FILE = "festivals.txt"
PAGE_BYTES = ci.WIDTH * ci.HEIGHT // 2

# Array byte -> nibble sent to the panel, as in the vendor Color_get().
PANEL_NIBBLE = {0x00: 0x0, 0xFF: 0x1, 0xFC: 0x2, 0xE0: 0x3, 0x03: 0x5, 0x1C: 0x6}
CODE_BY_NIBBLE = {nibble: code for code, nibble in PANEL_NIBBLE.items()}
NAME_PATTERN = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
MONTH_PATTERN = re.compile(r"(\d{4})-(\d{2})")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp"}


def pack_nibbles(data):
    return bytes((PANEL_NIBBLE[data[i]] << 4) | PANEL_NIBBLE[data[i + 1]]
                 for i in range(0, len(data), 2))


def unpack_nibbles(packed):
    out = bytearray()
    for b in packed:
        out.append(CODE_BY_NIBBLE[b >> 4])
        out.append(CODE_BY_NIBBLE[b & 0xF])
    return bytes(out)


def date_key(day):
    return day.year * 10000 + day.month * 100 + day.day


def build_blob(pages, festivals=(), texts=None):
    """pages: {key: palette bytes (one per pixel)}, festivals: date keys, texts: {key in
    TEXT_KEYS: bytes} -> blob bytes."""
    texts = texts or {}
    if set(texts) - TEXT_KEYS or set(texts) & set(pages):
        raise ValueError(f"text entries must use keys {sorted(TEXT_KEYS)} and no page's key")
    stored = {key: zlib.compress(pack_nibbles(data), 9) for key, data in pages.items()}
    stored.update(texts)
    markers = sorted(set(festivals))
    offset = HEADER.size + ENTRY.size * (len(stored) + len(markers))
    entries, payloads = [], []
    for key in sorted(stored):
        data = stored[key]
        entries.append(ENTRY.pack(key, offset, len(data), zlib.crc32(data)))
        payloads.append(data)
        offset += len(data)
    entries += [ENTRY.pack(FESTIVAL_BASE + key, 0, 0, 0) for key in markers]
    header = HEADER.pack(MAGIC, VERSION, len(entries), ci.WIDTH, ci.HEIGHT, offset)
    return header + b"".join(entries) + b"".join(payloads)


def blob_festivals(blob):
    """Festival date keys marked in a blob."""
    count = HEADER.unpack_from(blob)[2]
    keys = [ENTRY.unpack_from(blob, HEADER.size + i * ENTRY.size)[0] for i in range(count)]
    return [key - FESTIVAL_BASE for key in keys if key >= FESTIVAL_BASE]


def blob_text(blob, key):
    """A text entry's bytes, or None when the blob has none."""
    count = HEADER.unpack_from(blob)[2]
    for i in range(count):
        entry, offset, length, crc = ENTRY.unpack_from(blob, HEADER.size + i * ENTRY.size)
        if entry == key:
            data = blob[offset:offset + length]
            if zlib.crc32(data) != crc:
                raise ValueError(f"CRC mismatch for {key}")
            return data
    return None


def read_blob(blob):
    """Pages of a build_blob result, with the same checks the firmware makes."""
    magic, version, count, width, height, total = HEADER.unpack_from(blob)
    if (magic, version, width, height) != (MAGIC, VERSION, ci.WIDTH, ci.HEIGHT):
        raise ValueError("bad header")
    if total != len(blob):
        raise ValueError("size mismatch")
    pages = {}
    for i in range(count):
        key, offset, length, crc = ENTRY.unpack_from(blob, HEADER.size + i * ENTRY.size)
        if key >= FESTIVAL_BASE or key in TEXT_KEYS:
            continue
        compressed = blob[offset:offset + length]
        if zlib.crc32(compressed) != crc:
            raise ValueError(f"CRC mismatch for {key}")
        packed = zlib.decompress(compressed)
        if len(packed) != PAGE_BYTES:
            raise ValueError(f"page {key} inflates to {len(packed)} bytes")
        pages[key] = unpack_nibbles(packed)
    return pages


def partition_size(name="calendar", path=PARTITIONS):
    for line in path.read_text().splitlines():
        fields = [f.strip() for f in line.split("#", 1)[0].split(",")]
        if len(fields) >= 5 and fields[0] == name:
            return int(fields[4], 0)
    raise ValueError(f"partition {name!r} not found in {path}")


def collect(directory):
    """Return {date key, month key (YYYYMM00) or a SPECIAL_PAGES key: path}."""
    found = {}
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        if path.stem in SPECIAL_PAGES:
            key = SPECIAL_PAGES[path.stem]
        elif match := NAME_PATTERN.fullmatch(path.stem):
            key = date_key(date(*map(int, match.groups())))
        elif (match := MONTH_PATTERN.fullmatch(path.stem)) and 1 <= int(match[2]) <= 12:
            key = int(match[1]) * 10000 + int(match[2]) * 100
        else:
            print(f"skipping {path.name}: name is not YYYY-MM-DD, YYYY-MM or one of "
                  f"{', '.join(SPECIAL_PAGES)}", file=sys.stderr)
            continue
        if key in found:
            raise ValueError(f"two images for the same date: {found[key].name}, {path.name}")
        found[key] = path
    return found


def read_hotspot(directory):
    """The setup hotspot's "name\\npassword" from HOTSPOT_FILE, or None without one."""
    path = directory / HOTSPOT_FILE
    if not path.exists():
        return None
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(lines) != 2:
        raise ValueError(f"{HOTSPOT_FILE}: expected two lines, the hotspot name and password")
    name, password = lines
    if not 1 <= len(name.encode()) <= 32:
        raise ValueError(f"{HOTSPOT_FILE}: the name must be 1-32 bytes")
    if not (8 <= len(password) <= 63 and password.isascii() and password.isprintable()):
        raise ValueError(f"{HOTSPOT_FILE}: the password must be 8-63 printable ASCII characters")
    return f"{name}\n{password}".encode()


def read_festivals(directory, pages):
    """Date keys from festivals.txt that have a day page; others are reported and skipped."""
    path = directory / FESTIVALS_FILE
    if not path.exists():
        return []
    keys = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = NAME_PATTERN.match(line.strip())
        if not match:
            raise ValueError(f"{FESTIVALS_FILE}: cannot read {line!r}")
        key = date_key(date(*map(int, match.groups())))
        if key in pages:
            keys.append(key)
        else:
            print(f"skipping festival {line.strip()}: no page for that day", file=sys.stderr)
    return keys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pages", type=Path,
                        help="directory of YYYY-MM-DD.png, YYYY-MM.png and the optional special pages")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--fit", choices=ci.FITS, default="exact")
    parser.add_argument("--rotate", type=int, choices=sorted(ci.ROTATIONS), default=0)
    parser.add_argument("--background", choices=list(ci.CODE_BY_NAME), default="white")
    parser.add_argument("--dither", action="store_true")
    args = parser.parse_args(argv)

    try:
        sources = collect(args.pages)
        if not sources:
            raise ValueError(f"no pages found in {args.pages}")
        pages = {}
        for key, path in sources.items():
            with ci.Image.open(path) as image:
                pages[key] = ci.quantize(
                    ci.prepare(image, args.fit, args.rotate, args.background), args.dither)
        festivals = read_festivals(args.pages, pages)
        hotspot = read_hotspot(args.pages)
        if (hotspot is None) != (WIFI_SETUP_KEY not in pages):
            raise ValueError(f"wifi-setup.png and {HOTSPOT_FILE} go together; rerun generate_pages.py")
        blob = build_blob(pages, festivals, {HOTSPOT_KEY: hotspot} if hotspot else None)
        capacity = partition_size()
    except (OSError, ValueError) as error:
        parser.exit(1, f"error: {error}\n")

    special = [name for name, key in SPECIAL_PAGES.items() if key in pages]
    dated = sorted(k for k in pages if k % 100 and k >= 10000)
    months = len(pages) - len(dated) - len(special)
    count = HEADER.unpack_from(blob)[2]
    entries = [ENTRY.unpack_from(blob, HEADER.size + i * ENTRY.size) for i in range(count)]
    sizes = [length for key, _, length, _ in entries if key in pages]
    print(f"{len(dated)} dated pages, {months} month views, special pages: "
          + (", ".join(special) or "none"))
    if hotspot:
        print(f"Wi-Fi setup hotspot: {hotspot.decode().splitlines()[0]}")
    if dated:
        first, last = (date(k // 10000, k // 100 % 100, k % 100) for k in (dated[0], dated[-1]))
        missing = (last - first).days + 1 - len(dated)
        print(f"range {first} .. {last}" + (f", {missing} days without a page" if missing else ""))
    print(f"{len(festivals)} festival days marked for the festival keys")
    print(f"pages: average {sum(sizes) // len(sizes):,} B, largest {max(sizes):,} B")
    print(f"total {len(blob):,} B of {capacity:,} B partition ({len(blob) * 100 / capacity:.1f}%)")
    if len(blob) > capacity:
        parser.exit(1, "error: data does not fit the calendar partition\n")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(blob)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
