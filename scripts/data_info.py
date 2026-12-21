#!/usr/bin/env python3
"""Print what a calendar data file holds: date range, gaps, special pages, size.

Works on pack_calendar.py output and on a dump of the board's calendar partition
(scripts/read_data.sh): the dump is padded with 0xFF after the data, which is cut
off by the size in the header. Every page is checked the way the firmware checks it.
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

import pack_calendar as pc


def describe(blob, today=None):
    """Lines describing a blob; raises ValueError if it is not valid calendar data."""
    if len(blob) < pc.HEADER.size:
        raise ValueError("too short for a header")
    magic, version, count, _, _, total = pc.HEADER.unpack_from(blob)
    if magic != pc.MAGIC:
        raise ValueError("no calendar data (bad magic: partition empty or never flashed?)")
    if version != pc.VERSION:
        raise ValueError(f"format version {version}, this checkout reads {pc.VERSION}")
    if total > len(blob):
        raise ValueError(f"header says {total:,} B but only {len(blob):,} B were read")
    blob = blob[:total]
    pages = pc.read_blob(blob)

    to_date = lambda k: date(k // 10000, k // 100 % 100, k % 100)
    days = sorted(k for k in pages if k >= 10000000 and k % 100)
    months = sorted(k for k in pages if k >= 10000000 and k % 100 == 0)
    special = [name for name, key in pc.SPECIAL_PAGES.items() if key in pages]
    lines = [f"format v{version}, {total:,} B, {count} entries"]
    if days:
        first, last = to_date(days[0]), to_date(days[-1])
        have = {to_date(k) for k in days}
        gaps = [first + timedelta(n) for n in range((last - first).days + 1)
                if first + timedelta(n) not in have]
        lines.append(f"day pages: {len(days)}, {first} .. {last}"
                     + (f", missing {', '.join(map(str, gaps[:10]))}" if gaps else ""))
        if today:
            state = ("has a page" if today in have
                     else "BEFORE the range" if today < first
                     else "AFTER the range" if today > last else "MISSING")
            lines.append(f"{today}: {state}")
    else:
        lines.append("day pages: none")
    if months:
        lines.append(f"month views: {len(months)}, {to_date(months[0] + 1):%Y-%m} .. "
                     f"{to_date(months[-1] + 1):%Y-%m}")
    lines.append("special pages: " + (", ".join(special) or "none"))
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("data", type=Path, nargs="?", default=pc.DEFAULT_OUTPUT,
                        help="data file or partition dump (default: %(default)s)")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(),
                        help="date to look up (default: today)")
    args = parser.parse_args(argv)
    try:
        lines = describe(args.data.read_bytes(), args.date)
    except (OSError, ValueError) as error:
        parser.exit(1, f"error: {args.data}: {error}\n")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
