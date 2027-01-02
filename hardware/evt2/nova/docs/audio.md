# Nova 本地音频与六轴自检

## 上电和操作

接通电源前把 8 Ω、1 W 喇叭接在 J2 的 SPK_P、SPK_N 两端。两端均为功放驱动，不能接地或接耳机。保持 U4 底部拾音孔畅通。上电后 GPIO4 保持低，功放关闭。本地响度表默认工作，只使用每 10 ms 音频块计算标量驱动表情，不保留连续录音。执行 `audio mute` 可同时关闭音频时钟和功放。静音状态不跨重启保存。

| 本地命令 | 行为和检查点 |
|---|---|
| `audio status` | 查看 I²S、输入变化、静音、功放、平滑响度和 IMU 快照。讲话时 `level` 应升高。静音或回放时表情输入为 0 |
| `audio test` | 从低音量开始，以 700 Hz、200 ms 的单次测试音验证左声道。测试音峰值为 16 位满幅的约 1.5%。需现场听辨，软件无法确认外接喇叭发声 |
| `audio record` | 由本地按键或串口显式触发。先录入最多 2.5 秒，结束后单次低音量播放。不会把现场输入实时送到扬声器。播放结束自动关闭功放，清零并释放缓存 |
| `audio stop` | 结束当前录入或播放，保持响度表开启。已经静音时继续保持静音 |
| `audio mute` / `audio unmute` | 立即拉低功放使能，后台停止收发和 BCLK。取消静音后重新启动时钟，丢弃起始帧 |
| `imu` | 读取 `online`、`id`、INT1 电平、样本计数和六轴读数。正常 ID 十进制 106 即 0x6A，静止时加速度向量模应接近 1000 mg，角速度接近 0 mdps |
| `imu test` | 板子放平并保持静止，等约 1–2 秒再次执行 `imu`。检查 `self_test` 为 `pass`。移动、振动、总线故障和芯片故障均可能导致失败 |

麦克风活动检测依据采样值是否变化。持续常值、未装麦克风或硬件静音时返回 0。数字噪声也可能造成活动假阳性，不能凭 `signal=1` 判定拾音质量。`no_mic_signal` 时先确认供电、声孔和焊接。录音临时申请 80,000 字节连续内存；空间不足时跳过回放，避免长期占用显示和网络内存。无存储卡、闪存或网络音频路径。模块不做语音识别。

## 设计和首板测试

- [Knowles SPH0645LM4H-B](https://www.knowles.com/docs/default-source/model-downloads/sph0645lm4h-b-datasheet-rev-c.pdf) 的 SELECT 接地，WS 低时驱动左声道。采样为 16 kHz、每帧左右各 32 位，BCLK 1.024 MHz。GPIO5 为 BCLK，6 为 WS，15 为麦克风输入，7 为喇叭输出。使用 [ESP-IDF 标准 I²S 全双工](https://docs.espressif.com/projects/esp-idf/en/v5.5.2/esp32s3/api-reference/peripherals/i2s.html)，Philips 格式，取有符号高 16 位，去直流后做能量平滑。
- [MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX98357A-MAX98357B.pdf) 的 SD_MODE 由 GPIO4 控制，高电平选择左声道。录入期间关闭功放，回放期间停止处理输入。回放峰值限幅在 1536/32768，最大数字增益 16 倍，首尾有短淡入淡出。实际声压取决于喇叭灵敏度和壳体，需实测。
- [LSM6DS3TR-C](https://www.st.com/resource/en/datasheet/lsm6ds3tr-c.pdf) 位于 I²C0 0x6A，GPIO17/18 为 SDA/SCL，GPIO16 为 INT1。配置 BDU、寄存器递增、104 Hz、±2 g 和 ±245 dps。按状态寄存器读取三轴加速度、三轴角速度，并将 INT1 设置为加速度数据就绪。断线或样本超时清除有效状态并后台重试，动画不等待传感器。
- 自检按 [ST AN5130 第 10 节](https://www.st.com/resource/en/application_note/an5130-lsm6ds3trc-alwayson-3d-accelerometer-and-3d-gyroscope-stmicroelectronics.pdf#page=97)及 [ST 开源自检示例](https://github.com/STMicroelectronics/STMems_Standard_C_drivers/blob/master/lsm6ds3tr-c_STdC/examples/lsm6ds3tr_c_self_test.c)实施。分别用 52 Hz、±4 g 和 208 Hz、±2000 dps 采样。开启内部正向激励前后各丢弃首帧、平均其后五个新样本。要求三个加速度轴变化量各在 90–1700 mg，三个角速度轴各在 150–700 dps。测试结束关闭激励，复位并恢复采集。
- 已做 Xtensa 独立编译和宿主机模拟检查，覆盖无信号、有输入时的响度、回放限幅、测试音和回放块数、静音中止。首板还需实测 I²S 相位和时钟、拾音幅值、扬声器失真和电流、按钮中止以及 IMU 自检结果。未完成实物声学或传感器验证。
