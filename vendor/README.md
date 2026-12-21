# 厂商资料

- `panel-spec.png`：屏幕 GDEP073E01 的厂商参数表截图（用户提供，2026-12-03），要点记在 `docs/hardware.md`。
- 其余图片是用户拍的实物或卖家商品图：`esp32.png` 开发板，`ds3231.jpg` 时钟模块，`buttons-*.png` 按键模块，`charge.png` 电源模块商品图，`battery.png` 电源模块和锂电池实物（这块模块没有输出，2026-12-06 已退货），`charge-tp4056.png` 和 `regulator-mp1584.png` 是换购时的商品图，TP4056 充电板和 MP1584EN 降压板（后者最低输入 5.3 V，带不了单节锂电池，已退货），`power-boards.png` 是 2026-12-10 到货的实物：上面黑板是升降压稳压板（`VIN`/`EN`/`GND` 进、`OUT`/`GND` 出，三对焊盘选 5V/4V2/3V3），下面蓝板是 TP4056 充电板（丝印 `ZX-056`，四针 `B+`/`B−`/`OUT+`/`OUT−`），接法见 `docs/hardware.md`，`settled.png` 第一次刷出日历页时屏幕、DESPI-C73 和开发板的整体照片（能看到排线从屏幕下边中间出来）。

# 厂商源码来源

原始文件由用户提供：`ESP32-GDEP073E01.zip`。

SHA-256：`3c0136e7bfc45925d134f3dd550813faac4dc7fd2023daa382db88649099a430`。

压缩包中的工程位于 `ESP32/GDEP073E01/`。这里保留原始压缩包，便于随时比对厂商版本。

以下文件复制到当前工程：

- `Display_EPD_W21_spi.cpp`、`Display_EPD_W21_spi.h`：与原厂字节一致。
- `Display_EPD_W21.cpp`、`Display_EPD_W21.h`：2026-12-20 删掉了固件从不调用的函数和宏（`EPD_init_fast`、`Color_get`、`PIC_display`、`PIC_display_Clear`、`EPD_Display_*` 六个纯色演示、颜色宏和几个只有声明的函数）。留下的部分（`EPD_W21_Init`、`EPD_init`、`EPD_sleep`、`lcd_chkstatus` 和寄存器名）没改一个字节，仍是 CRLF 换行。要看删掉的原文，打开压缩包。
- `image.h`（厂商示例图）：2026-12-20 从固件目录删除，只留在压缩包里；`scripts/test_convert_image.py` 直接从压缩包读它做比对。

项目自己的入口 `epaper_calendar.ino` 替代原厂 `GDEP073E01.ino`，主要调整：

- 添加 115200 波特率的阶段日志。
- 明确 GPIO 映射，先启动 SPI 总线，再开启事务。
- 使用普通全刷 `EPD_init()`，而不是原厂入口里的 `EPD_init_fast()`。
- 页面数据从 Flash 的 calendar 分区读取，按厂商 `PIC_display()` 的时序（0x10 → 数据 → 0x12 → 等待 BUSY）发送；每个日期只刷新一次，然后调用原厂 `EPD_sleep()`。
- 去掉入口里的连续纯色演示和最终清屏；刷新后主控进入深度睡眠。
- 保留原厂的底层驱动参数和关闭屏幕驱动流程；留下的驱动代码没有修改。

原压缩包未附独立许可证文件；本项目不为厂商代码另行声明许可证。
