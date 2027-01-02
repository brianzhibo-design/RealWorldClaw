# Prism 专用悬浮显示板 · EVT 01

[电路图](output/pdf/Prism-Schematic.pdf) · [PCB 图层](output/pdf/Prism-PCB.pdf) · [板卡渲染](output/Prism-Preview.png) · [动画预览](output/Prism-avatar.gif) · [遮光显示台](mechanical/README.md)

54 × 54 mm，四层，独立 ESP32-S3-WROOM-1U-N16R2。显示台只露出玻璃块。可单独运行，配同批同套号的 Node-1 时自动读取它的表情状态，也能与 Nova 同时工作。外接模组两选一。板上没有麦克风、扬声器、语音识别或对话模型，Nova 保留语音硬件。屏下 45° 分光面产生从一侧观察的二维虚像，无双眼视差，绕到背面看不到角色后脑。

[Luma 玻璃块光路模拟](output/Prism-glass-sim.mp4) · [七种状态](output/Prism-states.mp4) · [预览条件与实板验收](../delivery/Luma.md)

## 接线

[采购和报价](../delivery/棱镜采购.md)。主选微雪 14747，1.5 英寸彩色 SSD1351 OLED，默认四线 SPI，128 × 128。备选微雪 15867，1.3 英寸 ST7789 IPS，240 × 240。两者都需使用带驱动和电源转换的成品模组。没有给裸屏 FPC 提供接口。Nova 的 29422 扩展板有不同连接器，不能直接插在 Prism 上。

断电后将模组附带的 PH2.0 线按信号逐个接到 Prism 的 J1，主板一端为 2.54 mm 单排公针，线束需有相应母端。不要直接将两种间距的插头相接。按实际丝印和万用表通断表接线。微雪 [OLED 示意图](https://files.waveshare.com/upload/a/a3/1.5inch_RGB_OLED_Module_Schematic.pdf)与[另一版图](https://files.waveshare.com/upload/a/a3/1.5inch_RGB_OLED_Module_Schematic-v0.1.pdf)的 J1 数字顺序相反，模组 P1 也可能反序。主板方焊盘为 1 脚。先定位地和电源，禁止带电更换。

| Prism J1 | 模组丝印 | 主板侧 |
|---|---|---|
| 1 | VCC | 3.3 V 输出 |
| 2 | GND | 公共地 |
| 3 | DIN / SDA | MOSI，GPIO11 经 22 Ω |
| 4 | CLK / SCK | GPIO12 经 22 Ω |
| 5 | CS | GPIO10，低有效 |
| 6 | DC | GPIO9，低为命令 |
| 7 | RST / RES | GPIO13，低有效 |
| 8 | BL | [15867 背光控制](https://docs.waveshare.net/1.3inch_LCD_Module/)，GPIO14 经 1 kΩ。OLED 留空，禁止接灯珠电源 |

## 出厂前

1. 外接合适的 2.4 GHz 天线。J101 使用稳压 5 V USB-C 电源和数据线，独立试机建议 5 V / 2 A，未做 PD 升压协商。先无屏限流验电，再断电接屏。断开 USB，检查屏板防反、极性及排针连接，严禁向 J1 另供电。[烧录说明](../device/烧录.md)。
2. 默认 OLED。第一次用 LCD 时按住 FACE 再上电约一秒，选择 LCD 并记忆。按住 VIEW 上电可恢复 OLED。也可用 `panel oled` 或 `panel lcd` 保存，下次启动生效。切换模组前断电。显示无回读，驱动无法自动检测型号。
3. 初次长按 DIM 切换诊断图。先裸屏查看四角和中心十字，再放入棱镜，从最终观察面检查左上红、右上绿、左下蓝、右下白，F 正读。短按 VIEW 转 90°，长按 VIEW 镜像。红蓝颠倒时经 USB 发 `swap 1`。用 `x -4` 到 `x 4` 和 `y -4` 到 `y 4` 微调实际面板像素，必要时将托板机械居中。调整后留足边距，恢复零位用 `x 0` 和 `y 0`。
4. 再长按 DIM 退出，短按 DIM 四档明暗。OLED 改 SSD1351 对比度，LCD 改像素强度，IPS 黑底仍可能漏光。短按 FACE 切换表情，长按 FACE 恢复跟随，长按门限 750 ms。手动表情最多保留 120 秒。断开 Node-1 超过 4 秒则回本地待机。合盖前验证各按钮，合盖后通过 USB 串口控制。
5. 输入 `status` 看 `panel`、`link`、`spi_tx`、`pending_restart`，`help` 查询其余命令。串口 115200 8N1，换行结尾。亮度、方向和偏移可断电保存。烧录完整工厂镜像会重置设置。需在实际模组和玻璃上确定出厂方向。

## 光路与驱动

[OLED 资料](https://www.waveshare.net/shop/1.5inch-RGB-OLED-Module.htm)、[厂商驱动示例](https://github.com/waveshare/1.5inch-RGB-OLED-Module/blob/master/python/OLED_Driver.py)及 [SSD1351 时序](https://files.waveshare.com/upload/a/a7/SSD1351-Revision_1.5.pdf)。OLED 采用 4 MHz，纯像素数据每帧至少 65.54 ms。LCD 采用 10 MHz，至少 92.16 ms。两者均为模式 0，RGB565 高字节先发。实际刷新率还受命令、调度和绘图耗时影响。

OLED 26.855 mm 发光区比 25.4 mm 方块更宽，固件将全画面缩入中央 108 像素，约 22.66 mm。LCD 用中央 224 像素，约 21.84 mm。四周黑边，常态每 45 秒偏移 1 像素，诊断图固定。屏中央有效视场受棱镜通光口径、观察角度及盖板距离影响。90% 净口径仅 22.86 mm，边界测试图可能被裁，优先选净口径至少 23.6 mm 的样品。正常画面主体另有留黑。

## 复现

保留同一包里的 nova/firmware/main/orbit.c、orbit.h 和 device/firmware-common。工程采用 ESP-IDF 5.5.2。在 prism 目录执行 `bash tools/check.sh sch solve route` 可重建图板，会覆盖手改版，先另存。依赖标准 macOS KiCad 10、Python 3.12、Shapely 2 和 C++17。随后运行 `bash tools/export.sh`、`bash tools/quote.sh` 和 `python3 tools/verify.py`。图纸检查和 [512 帧主机回归](output/review/renderer.txt)尚不能证明屏板点亮、成像、热或量产工艺。预览由 `bash tools/preview.sh` 调用 Clang 与 FFmpeg 生成，仅预览固件画面。
