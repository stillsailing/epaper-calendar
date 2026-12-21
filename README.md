# 墨水屏日历

适用于 **ESP32-L + DESPI-C73 + GDEP073E01** 的离线电子日历。屏幕为 7.3 英寸、800 × 480、六色。实物主控是经典 ESP32；本项目不使用 ESP32E6-E01 / ESP32-S3 的配置。

日历页面在 Mac 上提前生成，压缩后写入开发板 Flash。设备由 DS3231 时钟模块提供日期，每天零点后醒来，刷新当天的页面，然后深度睡眠到第二天。配好 Wi-Fi 后，每天还会从服务器下载“日序 2027”的页面，优先显示；不联网时照常用 Flash 里的页面。

还没有 DS3231 时，固件会自动改用**内部时钟模式**：芯片保持唤醒，用晶振计时，必须一直插着 USB 电源（见下文）。

> 当前状态（2026-12-20）：已在实物上跑通刷屏、DS3231、按键、配网、下载和电池供电，2026-12-19 装进外壳。还没测：睡满一整天、睡眠电流。哪些验证过、哪些没有，见 `AGENTS.md` 的“实物验证状态”。
>
> **烧录、校时、看日志、故障排查：见 `docs/operations.md`。板子上装的是哪个版本：见 `docs/flash-log.md`。**

## 需要的硬件

| 部件 | 说明 |
| --- | --- |
| ESP32-L + DESPI-C73 + GDEP073E01 | 已有。接线见 `docs/hardware.md` |
| DS3231 时钟模块 | I²C 接口，已接好。带纽扣电池座，主电源断开后继续计时。没有它时只能长期插 USB 电源 |
| 电池 | 计划用 3.7 V、2000 mAh 的可充电锂电池，焊在 TP4056 充电板的 B+/B− 上，TP4056 的输出经一块升降压稳压板（输出选 3.3 V）接橙色排针，绕开板载 AMS1117。2026-12-10 接好并点亮，实测电池 3.87 V → 充电板 3.8 V → 稳压板 3.27 V。最早买的充电 + 3.3V/5V 一体模块排针上量不到任何电压，2026-12-06 退货；中途还买错过 MP1584EN 降压板（最低输入 5.3 V，带不了单节锂电池），也退了。用 TP4056 的 USB-C 口充电。怎么接、为什么、续航估算见 `docs/hardware.md`。不做电量检测，电池耗尽后屏幕停在最后一页；外壳里电池和模块的位置见 `docs/enclosure.md`（按占位尺寸画的示意） |

DS3231 接在 ESP32-L 下排的 SDA（GPIO21）和 SCL（GPIO22），已在实物上验证。排针上印的是 A4、T0、MISO 这类别名，对应的 GPIO 编号见 `docs/hardware.md`，整体接线见 `preview/wiring.html`。

## 每年一次：生成并写入页面

```sh
python3 -m pip install --user -r scripts/requirements.txt   # Pillow、pyserial（见下方说明）

python3 scripts/generate_pages.py --start 2026-11-09         # 365 张 PNG + fallback.png、battery.png → .build/pages/
python3 scripts/pack_calendar.py .build/pages                # 压缩打包 → .build/calendar-data.bin
scripts/compile.sh                                           # 编译固件（不上传）
```

Homebrew 安装的 Python 默认禁止直接用 pip 装包（PEP 668），上面的命令会报 `externally-managed-environment`。解决办法二选一：
- 在命令末尾加上 `--break-system-packages`：包只会装进用户目录 `~/Library/Python/`，不会改动 Homebrew 的 Python；
- 或者先建一个虚拟环境（`python3 -m venv .venv && source .venv/bin/activate`），然后去掉 `--user` 再安装。

连接开发板后：

```sh
# 1. 上传固件（或者在 Arduino IDE 里点 →，那样要自己在 docs/flash-log.md 里记一笔）
scripts/upload_firmware.sh /dev/cu.usbserial-XXXX

# 2. 写入页面数据（只写 calendar 分区，不影响固件）
scripts/flash_data.sh /dev/cu.usbserial-XXXX

# 3. 把北京时间写入时钟（DS3231 或内部时钟）
python3 scripts/set_rtc.py /dev/cu.usbserial-XXXX
```

默认的 921600 波特率经过 USB 扩展坞时，板子上的 CH340 会断开连接，所以这里降到 460800。`flash_data.sh` 也用 460800。

`set_rtc.py` 固定发送北京时间（`Asia/Shanghai`），不受 Mac 上 `TZ` 环境变量的影响；需要其他时区时用 `--tz`。

固件和页面数据分开烧录：更新代码不用重写页面，换页面也不用重新编译。上传固件**不会**擦除页面数据，除非在 IDE 中启用了 “Erase All Flash”。

### 页面与容量

- `generate_pages.py` 默认使用**黄历风**（`--style almanac`）：大号衬线日期；竖排红色农历印章；节气和节日用黄色标签；底部显示一年中的第几天，以及距离下一个重要节日还有几天。周末和重要节日的日期显示为红色。另外两种风格是月历风 `--style grid`（左侧当天日期，右侧带农历的整月月历）和海报风 `--style poster`（整版色块，底部显示本周七天）。
- 11 个常用节日有单独设计的节日页，替换当天的普通页：元旦、除夕、春节、元宵节、清明、劳动节、端午节、七夕、中秋节、国庆节、圣诞节（`generate_pages.py` 里的 `FESTIVAL_PAGES`）。同一套海报版式：每页最多三种颜色、一个大尺寸几何主图、宋体标题配竖排诗句，日期信息放在固定位置。每张压缩后 4–9 KB，同样只用屏幕的六种颜色。不想要节日页时加 `--no-festivals`。
- 农历来自 macOS 自带的中国历法（`calendar_info.py` 通过 JavaScript for Automation 调用），干支、生肖、闰月都能正确处理。节气根据太阳视黄经计算，误差约 15 分钟，如果某个节气恰好落在零点前后几分钟，日期可能差一天。节日包括春节、除夕、元宵、端午、七夕、中秋、重阳等传统节日，以及元旦、劳动节、国庆、母亲节等公历节日。**国务院每年公布的放假和调休安排没有包含**。
- 页面用到的字体都是 macOS 自带的：宋体、冬青黑体、Bodoni 72、DIN Condensed、Futura。文字不做抗锯齿，渲染出来的每个像素都正好是六色之一。
- 生成页面后，用浏览器打开 `preview/calendar.html` 就能预览：页面上有和外壳一样的 7 个按键（也可以用键盘操作），能把“今天”设成任意日期，旁边显示和固件一样的串口日志。改了页面设计后，重新运行 `generate_pages.py`，再刷新网页即可。
- 每个月还会生成一张整月月历 `YYYY-MM.png`，给月历键用。13 张约 76 KB。固件按 `generate_pages.py` 里 `MONTH_GRID_*` 的格子位置给今天那一格换色。改月历版式时，要同步修改固件里的 `kMonthGrid*`，测试会检查两边是否一致。
- 也可以用其他工具设计页面。只要文件名是 `YYYY-MM-DD.png`（月历是 `YYYY-MM.png`），尺寸是 800 × 480，放进同一个目录即可。`fallback.png` 用于时钟未设置或缺少当天页面的情况，`battery.png` 是电量不足时显示的“请更换电池”页面。
- 黄历风每张页面压缩后约 4 KB，365 天约 1.56 MB，数据分区容量是 1.81 MB（1,900,544 字节；2026-12-01 和 2026-12-04 两次让出空间给下载页面的缓存）。照片类页面每张约 66 KB，放不下一整年，只能联网下载。`pack_calendar.py` 会打印用量，超出容量时直接报错。
- `pack_calendar.py` 支持 `--fit`、`--rotate`、`--dither`，含义和 `convert_image.py` 相同。

## 固件行为

开机时检测 DS3231，根据结果进入两种模式之一：

| | DS3231 模式 | 内部时钟模式（没有 DS3231） |
| --- | --- | --- |
| 计时 | DS3231，断电后仍然继续 | ESP32 晶振（`esp_timer`），任何复位或断电都会丢失时间 |
| 刷新后 | 深度睡眠到第二天 | 保持唤醒，跨过零点时刷新 |
| 供电 | 可以用电池 | **必须一直插着 USB 电源**，芯片持续耗电约几十毫安 |
| 校时 | 复位后 5 秒窗口内 | 任何时候都可以（但测试用的 ESP32-L 打开串口就会复位，见下文） |

内部时钟模式只是 DS3231 到货前的过渡方案。晶振计时通常每天只差几秒，实际误差需要测量：每次运行 `set_rtc.py`，固件都会打印“Clock was +N s off after X h (+Y s/day)”，也就是距上次校时偏了多少秒、按天折算的误差。建议先每周校一次。注意，以下操作都会复位芯片，内部时间随之丢失，屏幕会显示 fallback 页面，需要重新校时：
- 上传固件；
- 按复位键；
- **打开串口**：测试用的 ESP32-L（CH340）在 Mac 上只要打开串口就会复位，`set_rtc.py` 和 Arduino 串口监视器都一样。`set_rtc.py` 打开串口后会等板子重启，在 5 秒窗口内发送时间，校时成功后保持串口打开，一直读到刷屏结束。校时之后不要再打开串口，否则时间会丢失；
- Mac 休眠或扩展坞断电导致 USB 断电。

### 按键

7 个按键从左到右依次是：月历、上个节日、上一天、今天、下一天、下个节日、配网（长按 3 秒）。接线见 `docs/hardware.md`。

- **翻页：**
  - 翻页键连按会累计，停手 1.5 秒后才刷屏，避免每按一次闪一次；
  - 翻到没有页面的日期时停在原处；
  - 翻看时 2 分钟不操作，或者过了零点，自动回到今天。
- **今天：** 回到今天并强制重刷（松开时才刷，因为可能是长按）。
- **长按今天 2 秒：** 立刻联网拉服务器上最新的页面（今天和之后 6 天，不受“每天一次”限制）。今天这页变了就刷成新的；没变就不刷，屏幕上的已经是最新。没配过网或连不上时，只是回到今天。联网期间屏幕没有提示，通常几秒，要下载新图时每张 10–20 秒。
- **上个节日 / 下个节日：** 从正在看的日期往前或往后，跳到最近一个有节日页的日子（`generate_pages.py` 写的 `festivals.txt`，打包时变成页面数据里的节日标记）。
- **月历：** 在当天页和这个月的整月月历之间切换。今天那一格显示成红底白字的圆角块：月历底图是提前画好的，固件在显示时给这一格换色。月历视图里按上一天、下一天翻的是整月（日期按月底截断，3 月 31 日 → 2 月 28/29 日）；按节日键或“今天”，回到单日页。
- **时钟没设置时：** 只有“今天”有用。
- **刷屏期间：** 屏幕刷新要二三十秒，这段时间按键无效。
- **配网：** 长按最右边的键 3 秒，见下面的“Wi-Fi 配网”。

DS3231 模式下芯片平时在深度睡眠，按任何一个键都能叫醒它，醒来后直接执行这个键（2026-12-01 起；按键改成按下接 3.3 V，见 `docs/hardware.md`）。醒来后 30 秒内其他键都能用，没有操作就继续睡。用“今天”叫醒时，屏幕上已经是今天就不刷屏。如果还在翻看其他日期，2 分钟后会自己醒来切回今天。

DS3231 模式每次醒来：读取 DS3231 时间 → 如果日期变了，从 Flash 找到当天页面，先完整解压一遍校验 CRC 和长度，校验通过才开始刷屏 → 关闭屏幕驱动 → 深度睡眠。

- **刷新时间**：每天 00:00:30 之后。ESP32 睡眠计时用的是内部 RC 振荡器，误差可能有百分之几，所以长时间睡眠只睡剩余时间的 90%，醒来后用 DS3231 重新计算剩余时间，最后 10 分钟以内一次睡完。预计实际刷新时间会在零点后一分钟以内，需要实物验证。
- **每个日期只刷新一次**：已显示的日期记录在 RTC 内存里，深度睡眠后保留，断电后清空。重新上电会刷新一次。
- **时钟问题**：DS3231 没有响应，或时间丢失（首次上电、纽扣电池没电）时，显示 `fallback.png`，之后每 6 小时检查一次。
- **校时**：上电或按复位键后，固件等待 5 秒，接收 `SET YYYY-MM-DD HH:MM:SS` 命令；内部时钟模式下随时都能接收。`set_rtc.py` 打开串口后先直接发送一次；设备没有回应时，再复位板子并在这个窗口内发送。从深度睡眠醒来时不等待。
- **电量不足**：目前不检测，电池耗尽后屏幕停在最后一次刷新的页面。固件里有可选的电量检测（默认关闭）：接好分压电路并打开 `kBatterySense` 后，每次醒来先测电池电压，低于 3.4 V 时显示 `battery.png`，然后只睡不醒，直到换电池。详见 `docs/hardware.md`。
- **卡死保护**：厂商的 BUSY 等待没有超时。固件开启了 120 秒任务看门狗：如果刷新卡住，芯片会复位，复位后跳过刷屏，直接睡到第二天。这只能限制电池被持续耗光，**不能修复卡住的原因，也不是过热保护**。看门狗复位时屏幕驱动可能还没关闭。欠压复位后同样跳过刷屏。

### Wi-Fi 配网

长按最右边的键 3 秒（睡着时也一样，按住就行）：
1. 屏幕换成配网页，上面有日历热点的名称和密码（装了 `qrcode` 库时还有二维码，用手机相机扫一下就能连上）；
2. 手机连上热点后会自动弹出配网网页，没弹出就用浏览器打开 `192.168.4.1`；
3. 选择家里的 Wi-Fi（只支持 2.4 GHz），填写密码，点“连接并保存”；
4. 设备先试连，连上了才把 Wi-Fi 信息存进 NVS，然后用 NTP 校时（北京时间，写进 DS3231），屏幕显示“配网成功”，2 分钟后回到今天。连不上时网页会提示原因，可以重填。

试连成功的那一刻，设备的热点会跟着路由器换信道，手机可能断开，网页收不到“成功”：这时看屏幕就行。热点最多开 5 分钟，按“今天”可以随时取消，取消或超时都回到今天的页面。热点开着时耗电约 100 mA。

热点名称和密码在第一次运行 `generate_pages.py` 时随机生成，存在 `.build/pages/wifi-hotspot.txt`，以后一直沿用；打包时和配网页一起写进页面数据，所以屏幕上显示的和设备实际用的总是一致。Wi-Fi 密码在 NVS 里明文存放（没开 Flash 加密）。

### 每日下载页面

配过网以后，设备每天联网一次。

- **零点：** 醒来后先连上保存的 Wi-Fi → NTP 校时（顺便校准 DS3231）→ 只问服务器今天这一页有没有变（变了就下载）→ 关掉 Wi-Fi → 刷屏 → 再连上 Wi-Fi 下载之后 6 天 → 关掉 Wi-Fi → 睡觉。这样服务器上换了图，零点只刷一次就是新图，不会先刷旧图再刷新图。连不上网时最多等 15 秒，照常显示缓存里的页面。（2026-12-17 起；之前是先刷屏再同步，变了再刷一次。）
- **上电、按键叫醒时：** 先照常显示，30 秒按键时间结束后再同步，不让人等网络。配网成功后，等这次按键时间结束就会下载一次。
- **随时：** 长按“今天” 2 秒，见上面的按键说明。

- **页面地址：** 固件里的 `kPageUrl`，现在是 `https://img.framepop.site/rishu2027-8df8b8ffbbb8/pages/YYYY-MM-DD.png`（“日序 2027”，365 张）。换地址要改这个常量并重新上传固件。
- **图片要求：** 800 × 480 的 PNG，最好已经只用屏幕的六种颜色（日序 2027 就是）。设备按最近色映射，不做抖动；照片之类先用 `convert_image.py` 转好再上传。单张不超过 256 KB，不支持隔行扫描和 16 位 PNG。
- **显示顺序：** 下载的页面 → 本地烧录的页面 → `fallback.png`。下载的页面没有 2026 年 12 月的，这个月照常显示本地黄历页，2027-01-01 起换成日序。月历键、节日键仍用本地数据。
- **更新：** 每次都带上次的 ETag 去问，服务器上的图没变只回 304，几乎不耗流量；换了图（同一个文件名）就重新下载。零点会先查今天这页再刷屏；其他时候同步后，正在显示的那一页变了会马上重刷。白天在服务器上换了今天的图，长按“今天”就能马上换上。服务器上删掉的图（404），设备也删掉缓存，回到本地页面。
- **缓存：** 存在 Flash 的 `cache` 分区（896 KB，LittleFS），保留昨天和未来 7 天，更早的自动删掉。服务器上的名画页平均每张 66 KB、最大 110 KB，任意连续 8 天最多 612 KB。每张下载后先完整解码一遍，解不出来就不用。
- **失败时：** 连不上 Wi-Fi 或服务器就跳过，第二天再试，屏幕不受影响。HTTPS 用固件里内置的 Let's Encrypt 和 ZeroSSL 根证书校验服务器证书（不检查证书日期）。
- **耗电：** 页面没变时实测一次同步 6–8 秒。每天通常只有新进窗口的 1 张要下载（约 66 KB），耗时需要实测。

细节见 `docs/connectivity.md`。

## 在 Arduino IDE 中开发

1. 打开 `firmware/epaper_calendar/epaper_calendar.ino`。文件夹名与主 `.ino` 文件名需要一致，同目录的 `.h`、`.cpp`、`partitions.csv` 要一起保留。
2. 开发板选择 **WEMOS LOLIN32**（esp32 by Espressif Systems，支持包 **3.3.11**）。同目录下的 `partitions.csv` 会自动替换默认分区表，**不需要**在菜单里选择 Partition Scheme。
3. 用能传输数据的 USB 线接入 Mac，选择新出现的 `/dev/cu.usbserial-…` 端口。
4. 串口监视器波特率设为 **115200**。每个阶段都会输出以 `[calendar]` 开头的日志。

2026-12-17 使用 ESP32 core 3.3.11 编译：程序 1,184,696 / 1,310,720 字节（90%，主要是 Wi-Fi、HTTPS 和 LittleFS）。

## 项目结构

| 位置 | 用途 |
| --- | --- |
| `firmware/epaper_calendar/epaper_calendar.ino` | 入口：读时钟、选页面、刷新、深度睡眠 |
| `firmware/epaper_calendar/calendar_store.*` | 读取 Flash 中的页面数据，用 ESP32 ROM 中的 miniz 流式解压 |
| `firmware/epaper_calendar/rtc_ds3231.*` | DS3231 读写和日期计算 |
| `firmware/epaper_calendar/provision.*` | Wi-Fi 配网：热点、配网网页、试连后存进 NVS；连接已保存的 Wi-Fi，NTP 校时 |
| `firmware/epaper_calendar/net_sync.*` | 每日用 HTTPS 下载页面（ETag 条件请求），内置根证书 |
| `firmware/epaper_calendar/page_cache.*` | 下载页面的缓存（`cache` 分区，LittleFS） |
| `firmware/epaper_calendar/png_page.*` | 在设备上逐行解码 PNG 页面，直接送给屏幕 |
| `firmware/epaper_calendar/partitions.csv` | 4 MB Flash 分区：程序 1.25 MB，页面数据 1.81 MB，下载缓存 896 KB |
| `firmware/epaper_calendar/Display_EPD_W21*` | 厂商屏幕驱动（删掉了没用到的函数，见 `vendor/README.md`） |
| `scripts/generate_pages.py` | 生成每日页面、月历、fallback、“请更换电池”和配网页面 PNG |
| `scripts/pack_calendar.py` | 页面 → 压缩数据文件 |
| `scripts/convert_image.py` | 单张图片 ↔ 六色 C 数组 / 预览图 |
| `scripts/compile.sh` | 只编译，不上传 |
| `scripts/upload_firmware.sh` | 把编译好的固件上传到已连接的开发板，并记入 `docs/flash-log.md` |
| `scripts/flash_data.sh` | 把页面数据写入已连接开发板的 calendar 分区，并记入 `docs/flash-log.md` |
| `scripts/read_data.sh`、`scripts/data_info.py` | 从板子读回页面数据（只读），看覆盖哪些日期 |
| `scripts/esp_common.sh` | 上面几个脚本共用的函数 |
| `scripts/set_rtc.py` | 通过 USB 串口校时 |
| `docs/connectivity.md` | 联网方案：手机浏览器配网 + Wi-Fi 每日下载页面（都已实现，待上板验证） |
| `docs/operations.md` | 烧录与维护手册：每步的命令、Flash 分区、故障排查 |
| `docs/flash-log.md` | 烧录记录：板子上装的是哪个版本 |
| `docs/dev-log.md` | 开发过程的详细记录（旧版 AGENTS.md 原文） |
| `AGENTS.md`、`CLAUDE.md` | 给 AI agent 的项目说明（CLAUDE.md 只是引用 AGENTS.md） |
| `docs/hardware.md` | GPIO、DS3231 接线、电池供电与电量检测、分区与数据格式 |
| `preview/calendar.html` | 网页版日历模拟器：显示 `.build/pages/` 里的页面，按键逻辑和固件一致，浏览器直接打开 |
| `preview/wiring.html` | 接线图：屏幕、DS3231、按键、电池怎么接，附接线表和材料清单，浏览器直接打开 |
| `enclosure/calendar_frame.scad` | 相框模型（OpenSCAD，参数化）：现在的方案，只打印边框一件，外形 200 × 140 mm |
| `enclosure/plate_layout.py`、`enclosure/plate-layout.pdf` | 托板背面排布：板子、电池、电源板的位置和走线，1:1 图纸可以直接打印来描位置 |
| `enclosure/laser_cut.py`、`enclosure/laser-cut.pdf` | 激光切割版本（备选）：出 DXF 切割文件和核对用的 PDF，切割文件在 `.build/enclosure/laser/` |
| `enclosure/build_viewer.py` | 导出 STL，生成 three.js 3D 预览页面 |
| `enclosure/viewer.html` | 3D 预览页面，浏览器直接打开（由上面的脚本生成） |
| `docs/enclosure.md` | 外壳尺寸记录、打印/切割与组装说明 |
| `vendor/ESP32-GDEP073E01.zip` | 用户提供的原始厂商压缩包 |

## 单张图片转换

```sh
python3 scripts/convert_image.py encode page.png -o page.h --preview page-preview.png
python3 scripts/convert_image.py encode portrait.png -o page.h --rotate 90          # 480 × 800 竖版
python3 scripts/convert_image.py encode photo.jpg -o page.h --fit cover --dither     # 照片
python3 scripts/convert_image.py preview page.h -o preview.png                     # C 数组 → 预览图
```

- 输出格式与厂商 `image.h` 相同（`gImage_1[384000]`，每像素 1 字节）。现在的固件不使用这种数组，这个工具主要用来预览页面在六色屏上的效果。
- 默认要求输入恰好是 800 × 480；需要缩放时用 `--fit contain`（留边）或 `--fit cover`（裁切）。
- 最近色按 CIELAB 色差计算，避免抗锯齿文字边缘的灰色被误判为黄色。
- `--rotate` 表示设计稿顺时针旋转的角度。屏幕实际安装方向尚未确认。
- 预览图使用纯 RGB 颜色，实物会更暗、更偏灰。

## 测试

```sh
python3 -m unittest discover -s scripts
```

测试覆盖以下内容：
- 厂商示例的双向比对；
- 色彩量化；
- 打包格式的往返转换和损坏检测；
- 生成页面的大小上限；
- 六周月份和闰日；
- 固件的 PNG 解码（`test_png_page.py`）：用 clang++ 把 `png_page.cpp` 编译成 Mac 上的小程序（`scripts/host/`，用系统 zlib 代替 ESP32 ROM 里的解压器），和 `pack_calendar.py` 的结果逐字节比对，包括各种 PNG 类型、五种行过滤、拆成多段的数据和损坏的文件。日序 2027 的 365 张也这样比对过，全部一致。

固件中的 C++ 存储读取、DS3231 驱动和日期换算另外在 Mac 上用模拟的 I²C 和 zlib 测试过。这些测试脚本没有放进仓库，测不到 ESP32 ROM 里的解压器本身。

## 上板前要确认的事

1. ~~内部时钟模式~~：已验证。不接 DS3231 时进入内部时钟模式，显示 `fallback.png`；运行 `set_rtc.py` 后切换到当天的页面。
2. ~~ESP32-L 的 Flash 大小~~：已经用 `esptool flash-id` 确认是 4 MB（芯片 ESP32-D0WD v1.1，USB 串口芯片 CH340）。
3. ~~GPIO21/22 和 DS3231 校时~~：已验证。识别到 DS3231，`set_rtc.py` 校时成功，断电 5 分钟后时间还在。把时钟设到 23:58 模拟过零点：深度睡眠 93 秒后在 00:00:29 自己醒来，换成了第二天的页面。睡满一整天的情况还要再看一晚。
4. ~~屏幕方向和实际颜色~~：已确认，显示正常，不需要 `--rotate`。
5. 深度睡眠电流：需要在电池供电下实测，用来估算续航。电流主要取决于开发板上的稳压芯片、USB 串口芯片和指示灯，代码只能控制 ESP32 本身。量法和改法见 `docs/hardware.md` 的“供电”一节。
7. 电量检测（可选，目前不用）：如果以后接了分压电路、打开 `kBatterySense` 后，看串口日志里的“Battery N mV”和万用表量的电池电压是否一致；再用可调电源或旧电池确认 3.4 V 以下会显示“请更换电池”页面。
8. ~~Wi-Fi 配网~~：2026-12-01 已验证：红键叫醒并按住 3 秒进入配网，手机连热点后填写 Wi-Fi，屏幕显示“配网成功”，NTP 校准了 DS3231。屏幕上的二维码用手机相机能扫出并连上热点。原来的检查项：要看的是：最右边的键（红线，T3 / GPIO15）长按 3 秒能进配网；手机连上热点后配网网页会自动弹出（iPhone、安卓各试一次）；填错密码时网页提示，填对后屏幕显示“配网成功”，串口里有“Clock set to …”。
9. ~~每日下载~~：2026-12-01 已验证：联网 1.25 秒，HTTPS 访问 `img.framepop.site` 正常；用临时测试固件下载了 2027-01-01 到 01-07，翻页时显示的是下载的日序页（`Showing downloaded page`）。原来的检查项：配网后看串口里的 `[wifi] Joined …`、`[sync] 20270101: … bytes`；改 DS3231 时间到 12 月底，确认 2027-01-01 起显示日序的页面（`Showing downloaded page …`）。公司网络拦截了 `framepop.site`，在 Mac 上没法直接测这个地址。
6. 屏幕深度睡眠：厂商代码把深睡眠命令（0x07）注释掉了，目前只发送断电命令（0x02）。是否启用 0x07 来进一步省电，需要对照屏幕资料并在实物上测量后再决定。

调试时不要反复快速复位，以免频繁刷新屏幕。插拔排线、改接线之前先断电。若再次出现异常发热，立即断电检查。
