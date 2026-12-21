#!/bin/bash
# Read the "calendar" partition back from a connected board and print what it
# holds (scripts/data_info.py). Read-only, but connecting resets the chip, so
# the panel redraws once afterwards.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "usage: $0 /dev/cu.usbserial-XXXX [dump.bin]" >&2
  exit 2
fi

source "$(dirname "${BASH_SOURCE[0]}")/esp_common.sh"
port="$1"
dump="${2:-$project_root/.build/calendar-dump.bin}"

read -r offset size < <(partition calendar)
find_esptool
mkdir -p "$(dirname "$dump")"
"$esptool_bin" --chip esp32 --port "$port" --baud "$baud" read-flash "$offset" "$size" "$dump"
python3 "$project_root/scripts/data_info.py" "$dump"
