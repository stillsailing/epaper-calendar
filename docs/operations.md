# 烧录与维护手册

日常要做的操作，每样都有可以直接复制的命令。凡是会**写入板子**的命令，AI agent 只能在用户明确要求时运行（见 `AGENTS.md`）。每次写入都记在 `docs/flash-log.md`。

## 0. 一次性准备

| 需要 | 说明 |
| --- | --- |
| Arduino IDE 2（自带 arduino-cli） | 脚本默认用 `/Applications/Arduino IDE.app/…/arduino-cli`，也可以设 `ARDUINO_CLI_BIN` |
| ESP32 支持包 **3.3.11** | `arduino-cli core install esp32:esp32@3.3.11`。esptool 随支持包安装（目前是 5.3.1），脚本会自动找到 |
| Python 依赖 | `python3 -m pip install --user -r scripts/requirements.txt --break-system-packages`（Pillow、pyserial、可选的 qrcode） |
| clang++ | 只有测试用到（`test_png_page.py`），装了 Xcode 命令行工具就有 |
| OpenSCAD | 只有外壳模型用到 |

**找端口**：插上 USB 后运行 `ls /dev/cu.usbserial-*`。板子的 USB 串口芯片是 CH340。经过 USB 扩展坞时只能用 460800 波特率，921600 会断开；脚本里已经固定用 460800。

**打开串口就会复位芯片。** 这块 ESP32-L 在 Mac 上一打开串口（上传、`set_rtc.py`、串口监视器、`read_data.sh` 都会打开）就会重启，屏幕随之重刷一次。DS3231 模式下时间不会丢；内部时钟模式下时间会丢，需要重新校时。

## 1. Flash 里的四块内容

4 MB Flash 分区见 `firmware/epaper_calendar/partitions.csv`。几样东西分开烧，互不覆盖：

| 分区 | 位置 | 内容 | 怎么写入 | 什么时候会被清掉 |
| --- | --- | --- | --- | --- |
| `nvs` | 0x9000 | 保存的 Wi-Fi 名称和密码 | 设备上配网 | 擦除整片 Flash |
| `app0` | 0x10000，1.25 MB | 固件 | `scripts/upload_firmware.sh` | 每次上传固件 |
| `calendar` | 0x150000，1.81 MB | 本地页面数据（`pack_calendar.py` 的输出） | `scripts/flash_data.sh` | 擦除整片 Flash；分区表改了位置 |
| `cache` | 0x320000，896 KB | 从服务器下载的页面（LittleFS） | 设备每日同步 | 分区表改动时由固件重新格式化 |

上传固件**不会**动页面数据和 Wi-Fi 设置，前提是 Arduino IDE 里没开 "Erase All Flash"。改了 `partitions.csv` 以后，要先上传固件，再重新写页面数据。

## 2. 固件：编译 → 上传

```sh
scripts/compile.sh                                    # 只编译，输出在 .build/epaper_calendar/
scripts/upload_firmware.sh /dev/cu.usbserial-XXXX     # 上传刚才编译的结果，并记入 flash-log
```

如果固件源码在上次编译之后又改过，`upload_firmware.sh` 会拒绝上传，避免把旧的编译结果烧进去。也可以在 Arduino IDE 里打开 `firmware/epaper_calendar/epaper_calendar.ino`，开发板选 **WEMOS LOLIN32**，点上传。这样不会自动记录，需要自己在 `flash-log.md` 里补一行。

## 3. 页面数据：生成 → 打包 → 写入

```sh
python3 scripts/generate_pages.py --start 2026-11-09 --days 386   # → .build/pages/
python3 scripts/pack_calendar.py .build/pages                     # → .build/calendar-data.bin，打印覆盖范围和容量
python3 scripts/data_info.py                                      # 看数据覆盖哪些日期、今天有没有
scripts/flash_data.sh /dev/cu.usbserial-XXXX                      # 写入 calendar 分区，并记入 flash-log
```

- 本地页面是"黄历风"的兜底页面。服务器上的日序 2027 是另一套图片，靠 Wi-Fi 下载，不在这里。
- 目前的数据覆盖 **2026-11-09 .. 2027-11-29**。超出这个范围又没联网时，固件会自己画一张基础页（只有公历，没有农历和节日），所以**每年最好重新生成一次**，2027 年 11 月之前做。
- 页面数据大约占分区的 87%。一整年都是照片类页面放不下，只有黄历风这种小页面放得下。

## 4. 校时

```sh
python3 scripts/set_rtc.py /dev/cu.usbserial-XXXX     # 固定发送北京时间；需要其他时区时加 --tz
```

脚本打开串口后等板子重启，在开机的 5 秒窗口内发送 `SET YYYY-MM-DD HH:MM:SS`，然后一直读串口，直到刷屏结束。配好 Wi-Fi 后，每天同步时会用 NTP 自动校时，一般不需要手动做。

## 5. 看串口日志

```sh
arduino-cli monitor -p /dev/cu.usbserial-XXXX -c baudrate=115200
# 或者：python3 -m serial.tools.miniterm /dev/cu.usbserial-XXXX 115200
```

日志以 `[calendar]`、`[wifi]`、`[sync]` 开头。打开时芯片会复位，所以看到的是一次完整的开机过程。DS3231 模式下，开机后约 30 秒是按键时间，之后同步一次，然后深度睡眠，串口就没有输出了。

## 6. 读回板子上的页面数据（只读）

```sh
scripts/read_data.sh /dev/cu.usbserial-XXXX          # 读出 calendar 分区 → .build/calendar-dump.bin，然后打印范围
python3 scripts/data_info.py .build/calendar-dump.bin --date 2027-01-01   # 查某一天
```

读出的内容会显示：覆盖范围、今天在不在范围内、缺了哪几天、特殊页面齐不齐。显示 `no calendar data` 就是这个分区从没写过。

## 7. 设备上的操作

| 操作 | 作用 |
| --- | --- |
| 长按最右键 3 秒 | 配网：屏幕显示热点名称、密码和二维码，手机连上后填 Wi-Fi。热点信息在 `.build/pages/wifi-hotspot.txt` |
| 按"今天" | 回到今天并重刷 |
| 长按"今天" 2 秒 | 立即联网拉最新的页面（2026-12-17 的固件才有，见 flash-log） |
| 其他键 | 翻日期、翻节日、切换月历；30 秒内没有操作就继续睡 |

## 8. 擦除（慎用）

```sh
ESP=$(ls -d ~/Library/Arduino15/packages/esp32/tools/esptool_py/*/esptool | sort -V | tail -1)
$ESP --chip esp32 --port /dev/cu.usbserial-XXXX --baud 460800 erase-region 0x320000 0xE0000   # 清掉下载缓存，固件下次会重新格式化
$ESP --chip esp32 --port /dev/cu.usbserial-XXXX --baud 460800 erase-region 0x9000 0x5000      # 忘掉 Wi-Fi
```

不要用 `erase-flash`（擦除整片）。它会把固件、页面数据、Wi-Fi 一起清掉，之后三样都要重新烧。

## 9. 故障排查

### 屏幕是一张没有农历、没有节日的简单日历（基础页）

左边大号日期和星期、右边整月月历、右上角 `DAY NNN`，就是基础页：时钟是好的，只是缓存和本地都没有今天这一页，固件按日期自己画了一张（2026-12-21 起的固件）。页面上不写原因，串口日志里有 `drawing the basic page`。日期是对的，只缺农历和节日。`read_data.sh` 读回来看本地数据的覆盖范围；重新生成、打包、`flash_data.sh`，或者配网让它下载。

### 屏幕显示"还不知道今天是几号"（fallback 页）

2026-12-21 起的固件只在**时钟无效**时显示这一页。旧固件的提示是"暂时无法显示今天的页面"，缺页面时也会显示它；用旧固件时按一下"下一天"区分：

| 现象 | 说明 | 怎么办 |
| --- | --- | --- |
| 屏幕刷新了（刷出明天，或者又刷出 fallback） | 时钟是好的，**缺页面**（仅旧固件） | `read_data.sh` 读回来看覆盖范围；重新生成、打包、`flash_data.sh`；或者配网让它下载；或者升级固件，会改画基础页 |
| 屏幕完全没反应 | **时钟无效**，翻页被禁止 | 配网（NTP 会自动校时），或者 `set_rtc.py`；再查下表找原因 |

串口日志会直接写明是哪种：

| 日志 | 原因 |
| --- | --- |
| `RTC time lost; run scripts/set_rtc.py` | DS3231 时间丢失：主电源和纽扣电池同时断过电。检查纽扣电池有没有装、方向、电量 |
| `DS3231 not found; using the internal clock` | I²C 不通：检查 SDA = GPIO21、SCL = GPIO22、VCC、GND，装壳时有没有拉松 |
| `Page 2026xxxx: …; drawing the basic page` | 缺这一天的页面，画了基础页（新固件） |
| `Page 2026xxxx: …; trying fallback page` | 缺这一天的页面（旧固件），看上面"缺页面"那一行 |
| `Nothing to show: …` | 连 fallback 都读不到：calendar 分区是空的或损坏。屏幕停在以前的旧画面 |

时钟无效又没有 Wi-Fi 时，DS3231 模式每 6 小时醒一次重试联网。

### 其他

| 现象 | 先查 |
| --- | --- |
| 刷屏到一半重启，日志开头是 `reset reason 9`（brownout，掉电） | 稳压板输出端没并 470 µF 电容；电池电压低 |
| 上传失败、端口消失 | 波特率不能用 921600；换线（要能传数据）；直接插 Mac 不经过扩展坞 |
| 一直不换天 | 看 `Deep sleep for N s` 是否合理；DS3231 时间对不对 |
| 服务器上换了图，屏幕没变 | 每天只同步一次（零点）；长按"今天" 2 秒（需要新固件）；或者重新上电，30 秒后会同步 |
