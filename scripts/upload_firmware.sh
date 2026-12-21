#!/bin/bash
# Upload the firmware built by scripts/compile.sh to a connected board. Writes
# only the app (and the partition table); the calendar data and the Wi-Fi
# settings stay. This programs hardware; scripts/compile.sh stays build-only.
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "usage: $0 /dev/cu.usbserial-XXXX" >&2
  exit 2
fi

source "$(dirname "${BASH_SOURCE[0]}")/esp_common.sh"
port="$1"
build="$project_root/.build/epaper_calendar"
sketch="$project_root/firmware/epaper_calendar"
bin="$build/epaper_calendar.ino.bin"

if [[ ! -f "$bin" ]]; then
  echo "No build at $bin (run scripts/compile.sh first)" >&2
  exit 1
fi
if [[ -n "$(find "$sketch" -newer "$bin" -type f | head -1)" ]]; then
  echo "The firmware sources changed after the last build; run scripts/compile.sh first" >&2
  exit 1
fi

if [[ -n "${ARDUINO_CLI_BIN:-}" ]]; then
  arduino_cli_bin="$ARDUINO_CLI_BIN"
elif command -v arduino-cli >/dev/null 2>&1; then
  arduino_cli_bin="$(command -v arduino-cli)"
else
  arduino_cli_bin="/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli"
fi

"$arduino_cli_bin" upload -p "$port" --fqbn esp32:esp32:lolin32 \
  --board-options UploadSpeed="$baud" --input-dir "$build" "$sketch"
log_flash "固件" "$(firmware_version)，$(stat -f %z "$bin") B" "$port"
