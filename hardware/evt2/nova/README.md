# Nova 圆形显示台 · EVT 01

[PCB 渲染](output/Nova-Preview.png) · [表情预览](output/Nova-avatar.gif) · [电路图](output/pdf/Nova-Schematic.pdf) · [PCB 图层](output/pdf/Nova-PCB.pdf) · [装配模板](docs/assembly-template.svg)

直径 86 mm、六层、ESP32-S3-WROOM-1U-N16R2。圆形指显示台的 PCB。显示台内藏一个外购 1.3 英寸的方形 SPI 显示模组，用配套玻璃块看反射图。显示组件单独装配。渲染仅供看板，模型库缺件、天线、外壳、屏板和玻璃块以实物为准。

## 上电前

先看[下单与首件说明](../delivery/首件说明.md)、[供电](docs/电源.md)和[机械装配](docs/assembly.md)。装天线，断电核对 [J1 的 1 脚和 40 针线序](docs/display.md)。J1 禁止再接另一台主机。J2 接 8 Ω、1 W 外接扬声器，两端均不可接地。屏板上的功放、耳机路径没有供电。避免胶、助焊剂和外壳封住 U4 的底部声孔。

## 首件固件

开机在黑底上实时绘制[发光小精灵 Luma](../delivery/Luma.md)。可看[追光短片](output/Luma.mp4)和[七种状态](output/Nova-states.mp4)。配对成功后读取 Node-1 通过本地 Wi-Fi 提供的状态。仅支持表情状态，不传录音、测量值或控制命令。失去有效更新超过 4 秒回到独立待机。收到手动选定的本地表情时优先显示两分钟。天线接头和状态灯位于显示组件下方，不能靠灯判断是否正常。

| 操作 | 行为 |
|---|---|
| 显示台 KEY 或方向右、左 | KEY 或右切换下一个表情，左切换上一个 |
| 方向上、下 | 聆听动画、睡眠动画 |
| Start | 离开测试图、恢复跟随 |
| Select | 切换四个角的色块、边界和 F 字校准图 |
| X、Y | X 旋转 90°，Y 镜像。写入本机 NVS，掉电后保留 |
| A、B | 最多录 2.5 秒并低音量回放一次，B 中止 |
| TL、TR | 停止音频时钟并静音、恢复本地响度检测 |

通过 J101 USB 串口或 UART0 焊盘收发 ASCII 命令。UART0 为 3.3 V、115200 8N1，每条以换行结束。首件用 `test on` 显示诊断图。最终观察面左上红、右上绿、左下蓝、右下白，F 正读。用 `view 0` 至 `view 7` 选八种变换，默认值 4 是初始镜像假设。执行 `test off`，断电再上电复查。命令 `status` 中 `spi_tx` 只说明驱动成功提交像素，屏幕没有回读通道，需目视确认。

用 `face idle`、`face listen`、`face think`、`face speak`、`face ok`、`face fault`、`face sleep` 选表情，`face auto` 恢复跟随。胸前星光会随连接状态改变亮度。麦克风默认做本地响度检测，开机恢复检测，听音动画会响应声音。只在按 A 或输入录音命令后暂存音频到内存并回放。见[音频与 IMU](docs/audio.md)。未接入语音识别、大模型或语音合成服务。

## 复现

用 KiCad 10 打开 `eda/Nova.kicad_pro` 即可查图。对已交付的 PCB 执行 `bash tools/export.sh` 运行 ERC、DRC、导出 PDF 和贴片坐标。重建生成文件会覆盖手动编辑，先另存副本。重建需要 KiCad 10 的 macOS 安装、Python 3.12、Shapely 2 及 C++17 编译器。在 nova 目录运行以下命令。

```bash
bash tools/check.sh sch solve route
bash tools/export.sh
bash tools/quote.sh
python3 tools/verify.py
bash tools/preview.sh
```

预览需 FFmpeg 和支持消毒器的 Clang。与板端使用同一份绘图代码，以正向显示模拟观察面，未模拟玻璃的重影、亮度、刷新时序或 IPS 漏光。ESP-IDF 与配对脚本说明见[烧录流程](../device/烧录.md)。禁止公开包含私有配对信息的烧录包。
