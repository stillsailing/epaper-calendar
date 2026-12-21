#!/bin/bash
# Write packed calendar pages to the "calendar" partition of a connected board.
# This programs hardware; scripts/compile.sh stays build-only.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "usage: $0 /dev/cu.usbserial-XXXX [calendar-data.bin]" >&2
  exit 2
fi

source "$(dirname "${BASH_SOURCE[0]}")/esp_common.sh"
port="$1"
data="${2:-$project_root/.build/calendar-data.bin}"

if [[ ! -f "$data" ]]; then
  echo "Data file not found: $data (run scripts/pack_calendar.py first)" >&2
  exit 1
fi

read -r offset size < <(partition calendar)
if [[ -z "${offset:-}" ]]; then
  echo "No calendar partition in $partitions" >&2
  exit 1
fi
data_size=$(stat -f %z "$data")
if (( data_size > size )); then
  echo "Data is $data_size bytes; the calendar partition holds $((size))" >&2
  exit 1
fi
info="$(python3 "$project_root/scripts/data_info.py" "$data")"
echo "$info"
find_esptool

echo "Writing $data ($data_size bytes) to $port at $offset"
"$esptool_bin" --chip esp32 --port "$port" --baud "$baud" write-flash "$offset" "$data"
range="$(sed -n 's/^day pages: //p' <<< "$info")"
log_flash "页面数据" "$(basename "$data")，$data_size B，$range" "$port"
