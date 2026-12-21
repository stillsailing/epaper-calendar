# AGENTS.md — 墨水屏日历

给 AI agent（Claude Code、Codex 等）的项目说明。先读这份；要命令看 `docs/operations.md`，要追查某个决定为什么这样做看 `docs/dev-log.md`（旧版 AGENTS.md 的完整原文，按时间记录了实测数据和踩过的坑）。

用户用简体中文交流。

## 硬规则

1. **不碰硬件，除非用户这次明确要求。** 上传固件（`scripts/upload_firmware.sh` 或 arduino-cli upload）、`scripts/flash_data.sh`、`scripts/set_rtc.py`、`scripts/read_data.sh`、esptool 擦除，以及打开串口，都会让芯片复位并重刷屏幕。这些都要等用户说了再做。
2. **`scripts/compile.sh` 永远只编译**，不要给它加上传功能。
3. **不要提交**，除非用户要求。工作区里经常有用户自己没提交的改动，编辑时只改相关的几段，不要回退别人的改动。
4. 硬件是**经典 ESP32**（ESP32-L / WEMOS LOLIN32，CH340，4 MB Flash）加 DESPI-C73 转接板和 GDEP073E01 屏幕（7.3 寸，800×480，六色 Spectra 6）。不要套用 ESP32-S3 / ESP32E6-E01 的配置。
5. **编译通过不等于实物验证。** 没在板子上跑过的东西，文档里要写"未上板验证"。
6. 改了固件的行为，要同时更新 `README.md`、相关的 `docs/*.md` 和本文件的"实物验证状态"；按键逻辑变了还要同步 `preview/calendar.html`。
7. 写入板子后，确认 `docs/flash-log.md` 多了一行。脚本会自动追加；在 IDE 里手动上传的要自己补。

## 它是怎么工作的

```
Mac:  generate_pages.py → .build/pages/*.png → pack_calendar.py → .build/calendar-data.bin ──flash_data.sh──┐
                                                                                                          ▼
ESP32:  醒来 → 读 DS3231 → 选页面 → 解压并校验 → 刷屏（15–22 s）→ 屏幕断电 → 深度睡眠到下一个零点后 30 s
          ▲ 7 个按键随时叫醒（ext1，高电平）     │
          └── Wi-Fi 每日同步：NTP 校时 + 从 img.framepop.site 下载今天和之后 6 天的 PNG → LittleFS 缓存
```

- **找页面的顺序**：下载缓存（只有日页面）→ 本地 `calendar` 分区 → **基础页**（只限日页面，固件按日期自己画，`basic_page.cpp`）→ fallback 页（key 0）。所以只要时钟正常，任何一天都有日历；fallback 实际上只在时钟无效时出现。
- **服务器上的页面**是用户另一个项目"日序 2027"（`~/Desktop/hub/dayform-calendar-2027`）导出的 PNG。地址见 `kPageUrl`，用 ETag 条件请求，没变时服务器回 304。公司网络拦截了 framepop.site，在 Mac 上测不了这个地址。
- **本地页面**是这个仓库自己生成的"黄历风"页面，作为兜底，目前覆盖 2026-11-09 .. 2027-11-29。**2027 年 11 月之前要重新生成并烧录。**
- **两种时钟模式**，开机时看 DS3231 有没有响应来决定：
  - DS3231 模式（正常）：深度睡眠，可以用电池。
  - 内部时钟模式：保持唤醒，用晶振计时，必须一直插 USB，复位就会丢时间。
- **零点流程**（2026-12-17 起）：先联网，只查今天这一页（变了就下载）→ 关 Wi-Fi → 刷一次屏 → 再联网下载之后 6 天。上电或按键叫醒时：先刷屏，30 秒按键时间结束后再同步。

## 代码地图

| 文件 | 负责什么 | 关键函数和常量 |
| --- | --- | --- |
| `firmware/epaper_calendar/epaper_calendar.ino` | 主流程：时钟、按键、选页面、刷屏、同步、睡眠 | `setup()` 是 DS3231 模式的一次完整唤醒；`loop()` 只在内部时钟模式下运行；`wantedKey()` 决定该显示哪一页；`updateDisplay()`/`showPage()` 负责刷屏；`service()` 处理按键；`syncBegin()`/`syncDays()`/`syncPages()` 负责同步；`k*` 常量都在文件开头 |
| `calendar_store.*` | 读 `calendar` 分区：查找页面，校验 CRC，用 ROM miniz 流式解压 | `storeFind`、`storeDecode`、`storeFestival`、`storeText`；`kFallbackDate`、`kFestivalBase` |
| `page_cache.*` | 下载缓存（LittleFS，`/YYYYMMDD.png` 加 `.tag` 存 ETag） | `cacheCommit`、`cachePrune` |
| `net_sync.*` | HTTPS 下载，内置根证书 | `downloadPages()` 返回"哪几天变了"的位掩码 |
| `provision.*` | 配网热点和网页，连接已保存的 Wi-Fi，NTP | `runWifiPortal`、`wifiJoinSaved`、`networkTime`、`wifiOff` |
| `basic_page.*`、`basic_font.h` | 基础页：按日期画大号日期、星期、整月月历；`basic_font.h` 由 `scripts/basic_page.py` 生成，不要手改 | `basicDecode()`；排版常量和 Python 版一一对应 |
| `png_page.*` | 在设备上逐行解码 PNG，取六色中最近的颜色，不抖动 | `pngDecode` |
| `rtc_ds3231.*` | DS3231 读写和日期换算 | `rtcRead` 返回 Ok、NotFound 或 TimeLost（OSF 标志） |
| `Display_EPD_W21*`、`Display_EPD_W21_spi*` | 厂商屏幕驱动，基本原样保留 | BUSY 等待没有超时，靠 120 秒看门狗兜底 |
| `partitions.csv` | 4 MB 分区表，Arduino 会自动使用 | 见 `docs/operations.md` 第 1 节 |
| `scripts/generate_pages.py` | 生成本地页面、月历、fallback、电量、配网页，以及热点名称和密码 | `MONTH_GRID_*`、`FESTIVAL_PAGES`、`render_fallback()` |
| `scripts/pack_calendar.py` | PNG → 打包数据（格式 v3） | `*_KEY` 常量、`build_blob`/`read_blob` |
| `scripts/basic_page.py` | 基础页的字形生成器和 Python 参考实现，`--preview 日期` 出预览图（默认写到 `.build/basic-page.png`） | `GROUPS`（要渲染哪些字）、`ops_for()`（排版） |
| `scripts/data_info.py` | 看数据文件或从板子读回的数据覆盖哪些日期 | |
| `scripts/calendar_info.py` | 农历、节气、节日，农历通过 JXA 调用 macOS 历法 | |
| `scripts/convert_image.py` | 六色量化和预览（CIELAB 最近色） | |
| `scripts/esp_common.sh` | 写板子的几个脚本共用：找 esptool、读分区表、写 flash-log | |
| `scripts/host/` | 让 `png_page.cpp` 能在 Mac 上编译测试的替身 | |
| `preview/calendar.html` | 浏览器模拟器，按键逻辑和固件一致 | |
| `preview/wiring.html` | 接线图和材料清单，引脚和 `.ino` 一致 | |
| `enclosure/` | 3D 打印相框（OpenSCAD）、托板排布图；激光切割是备选方案 | 见 `docs/enclosure.md` |

## 改动时必须同步的地方

测试会检查标了 ✔ 的几项：

- 打包格式：`pack_calendar.py` 和 `calendar_store.cpp` 要一起改，并把 `VERSION` 加一。✔
- 特殊页面的 key：`*_KEY`（pack_calendar.py）↔ `k*Key`（.ino），`FESTIVAL_BASE` ↔ `kFestivalBase`。✔
- 月历格子：`MONTH_GRID_*`（generate_pages.py）↔ `kMonthGrid*`（.ino）。✔
- PNG 解码：`png_page.cpp` 的输出必须和 `pack_calendar.py` 的量化逐字节一致。✔（需要 clang++）
- 基础页：`basic_page.cpp`、`scripts/basic_page.py` 的 `ops_for()`、`preview/calendar.html` 的 `basicPage()` 是同一套排版的三份实现，改一处要改三处。测试比对前两者逐像素一致 ✔；模拟器那份没有自动测试，改完用 node 比一下或者打开模拟器看。字形改了要重新运行 `python3 scripts/basic_page.py`，测试会检查 `basic_font.h` 和 `preview/basic-font.js` 是否最新 ✔。
- 引脚：`.ino` 里的常量 ↔ `preview/wiring.html` ↔ `docs/hardware.md`。
- 按键、翻页、超时的逻辑：`.ino` ↔ `preview/calendar.html`。
- 分区表：改了以后要先上传固件，再重新 `flash_data.sh`；`cache` 会被重新格式化。

## 构建和测试

```sh
scripts/compile.sh                          # FQBN esp32:esp32:lolin32，ESP32 core 3.3.11；目前约 1.22 MB / 1.25 MB（93%），所剩不多
python3 -m unittest discover -s scripts     # 37 个以上的测试；PNG 解码测试需要 clang++
```

烧录、校时、看日志、读回数据、擦除和故障排查都在 `docs/operations.md`。

## 硬件要点（细节见 `docs/hardware.md`）

- **DS3231**：SDA 接 GPIO21，SCL 接 GPIO22，带纽扣电池。主电源和纽扣电池同时断电后，OSF 标志会被置位，日志显示 `RTC time lost`，屏幕显示 fallback 页。
- **按键**：从左到右依次是月历 26、上个节日 25、上一天 32、今天 33、下一天 4、下个节日 2、配网 15（长按 3 秒）。
  - 高电平有效，内部下拉。键盘模块是 HS-KEY7P，故意反接电源（G 接 3V3，V 接 GND）。
  - 不要用 GPIO0，GPIO19 不能唤醒。
  - 排针上印的是 Arduino 别名（A4、T0……），不是 GPIO 编号，对照表在 `docs/hardware.md`。
- **供电**：3.7 V 锂电池 → TP4056（用 OUT+/OUT−）→ 升降压稳压板（3V3 焊盘要桥接）→ 板子的 3.3V 引脚。
  - 5V 引脚不接。
  - 稳压板输出端的 470 µF 电容还没焊，刷屏时掉电重启要先怀疑这个。
  - 没有电量检测，`kBatterySense` 是关的。
- **串口**：Mac 上一打开串口就复位芯片；上传只能用 460800，经过扩展坞时 921600 会失败。

## 实物验证状态（2026-12-20）

| 项目 | 状态 |
| --- | --- |
| 刷屏、方向、颜色、Flash 读页面 | ✅ 2026-11 |
| DS3231 读写、断电保持 5 分钟、23:58 模拟过零点 | ✅ 2026-11-26 |
| 7 个按键、任意键唤醒、长按配网 | ✅ 2026-12-01 |
| 配网、NTP、HTTPS 下载、显示下载的页面 | ✅ 2026-12-01 |
| 电池供电点亮 | ✅ 2026-12-10 |
| 睡满一整天、睡眠电流、刷屏时的电压跌落 | ❌ 未测 |
| 零点先查服务器、长按"今天"强制同步（2026-12-17 的改动） | ❌ 已编译，**还没上传** |
| 缺页面时画基础页（2026-12-21） | ❌ 已编译，Mac 上逐像素测过，**还没上传** |
| 审查修复（2026-12-21）：握手/下载超时与喂狗、连接复用、缓存窗口清理和腾位置、跨零点重醒 | ❌ 已编译，**还没上传**；网络异常路径只能上板或断网时观察 |
| 2026-12-19 组装后显示 fallback 页 | ⚠️ 原因待查（见 `docs/operations.md` 第 9 节） |

## 相关路径

- 服务器页面的链接表：`~/Documents/Playground/artifacts/framepop-image-hosting-20261201/日序2027图片链接.csv`
- 日序 2027 页面的生成项目：`~/Desktop/hub/dayform-calendar-2027`（`output/2027/pages/`）
- 厂商原始资料：`vendor/ESP32-GDEP073E01.zip`、`vendor/*.png`
