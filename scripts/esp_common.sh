# Shared by the scripts that talk to a connected board (sourced, not run):
# upload_firmware.sh, flash_data.sh and read_data.sh.

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
partitions="$project_root/firmware/epaper_calendar/partitions.csv"
flash_log="$project_root/docs/flash-log.md"
# 921600 drops the CH340 behind the user's USB hub.
baud=460800

# Prints "offset size" of a partition in partitions.csv.
partition() {
  awk -F, -v name="$1" '$1 ~ "^" name "[[:space:]]*$" {gsub(/[[:space:]]/, ""); print $4, $5}' "$partitions"
}

find_esptool() {
  if [[ -n "${ESPTOOL_BIN:-}" ]]; then
    esptool_bin="$ESPTOOL_BIN"
  else
    # `|| true`: with no match, set -e would otherwise exit before the message below.
    esptool_bin="$(ls -d "$HOME"/Library/Arduino15/packages/esp32/tools/esptool_py/*/esptool 2>/dev/null | sort -V | tail -1 || true)"
  fi
  if [[ -z "$esptool_bin" || ! -x "$esptool_bin" ]]; then
    echo "esptool not found. Install the ESP32 core in Arduino IDE or set ESPTOOL_BIN." >&2
    exit 1
  fi
}

# Appends a row to docs/flash-log.md: what was written, and from what.
log_flash() {
  local what="$1" detail="$2" port="$3"
  printf '| %s | %s | %s | `%s` |\n' "$(date '+%Y-%m-%d %H:%M')" "$what" "$detail" "$port" >> "$flash_log"
  echo "Recorded in docs/flash-log.md"
}

# Short commit of the checkout, marked "+uncommitted" when the firmware differs
# from it -- including new files, which Arduino compiles in too.
firmware_version() {
  local rev
  rev="$(git -C "$project_root" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  if [[ -n "$(git -C "$project_root" status --porcelain --untracked-files=all -- firmware 2>/dev/null)" ]]; then
    rev="$rev+uncommitted"
  fi
  echo "$rev"
}
