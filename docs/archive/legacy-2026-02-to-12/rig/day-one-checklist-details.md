# 到货第一天：软件上手清单（命令细节版）

软件总说明见 [`platform/rig/README.md`](../../platform/rig/README.md)。

最后更新：2026-12。

> **步骤顺序以 [day-one-checklist.md](day-one-checklist.md)（18 步合并版）为准。** 本文件保留命令细节、各节核对表和“遥操作手感记录”表。

按先后排，前一步没过不做下一步。全部是**真机上才能做的事**，本清单里的命令都只在模拟总线上测过，真机上都是“未实测”。
每一步做完把结果记在“记录”栏，最后连同标定文件一起存档。

约定：命令都在 `platform/` 下执行，前面省略 `python -m cli.rig_cli`；`CFG` 是配置文件（先用 `write-config CFG` 写一份设计值）。
臂通电前先确认急停按钮能按到，旁边有人。

## SO-101 主从臂版（尚未到货，以这一节为准）

台架计划用现成的 SO-101 Pro 主从臂，人用主臂遥控从臂，采集软件装在从臂这一侧。自造臂暂停，下面第 0–8 节是自造臂的清单，保留，切换回去时用；其中设 ID、核对寄存器、标定、udev、LED/力传感器、录制导出的做法仍然适用，SO-101 的差异如下。配置用 `write-config CFG --so101`。

| 步骤 | SO-101 上要这样做 |
|---|---|
| 设 ID | 现成的臂出厂时 ID 可能已经是 1–6：**先 `scan` 看**，两条臂各接一条总线，各扫一次；对不上才用 `set-id`（一次只接一只舵机，其余同第 1 节）。从臂 `--port /dev/<从臂转接板>`，主臂 `--port /dev/<主臂转接板>`。 |
| 读型号 | 12 只都应是 STS3215（号码 777，资料值未核对）：`read-model --port ...` 两条臂各读一次。主臂各关节的减速比（资料值 1:191 / 1:345 / 1:191 / 1:147 / 1:147 / 1:147）看舵机外壳或购买清单核对，填进配置的 `reduction`。 |
| 核对映射前提 | 输出轴每圈 4096 刻度：用量角器把每个关节转 90°，读刻度差应约 1024。**主臂各关节减速比不同，如果每圈刻度数也不同，映射就要改**——这是标定前必须验证的一条。 |
| 负载和电流 | 同第 2.2 节，只在**从臂**上做（主臂不通扭矩）。 |
| 夹爪限力（连上从臂就写） | 软件在连上从臂时自动给夹爪（ID 6）写 Max_Torque_Limit 500、Protection_Current 250、Overload_Torque 25（照 LeRobot so_follower），写完读回核对，不一致就报错停下。**地址（16/28/36）和数值已对照 LeRobot 源码核过**（v0.3.3 的 `tables.py`；数值见 main 的 `so_follower.py`；写之前要把 Lock 写成 0，LeRobot 的关扭矩就是先写 Torque_Enable=0 再写 Lock=0，软件的顺序一致），**但没对照飞特手册、没在真舵机上写过**：第一次连上看日志里 `gripper_limits` 的 `verified`；然后夹一个东西，用电流表或 INA226 看夹住后的电流是否不再是约 2.7 A 的堵转。这三个值写进舵机 EEPROM，断电后还在。 |
| 夹爪夹持电流（抓取测试前先做） | 夹爪的单舵机电流上限是单独一项 `protection.gripper_servo_current_limit_ma`，暂定 2000 mA（待实测）。依据：舵机自己的保护电流 250 格，按 6.5 mA/格约 1.6 A（单位未核实），软件上限放在它之上，让舵机自己限流、软件只管真故障；低于它，夹住东西软件就关扭矩，东西会掉。**抓取测试前先测**：夹木块夹稳，记下夹持时夹爪的电流峰值和稳态（日志里 `max_servo_current`），再把这个值定在“峰值之上、且高于舵机保护电流”；顺便核对 6.5 mA/格。 |
| 总电流（INA226） | 模块要标 R010（10 mΩ）；接在哪条 I²C 总线、地址是不是 0x40，到货后填进配置 `protection.ina226_i2c_bus` / `ina226_address`（不填就不读总电流，保护只剩单舵机负载和电流）。先 `i2cdetect` 确认能看到它，再空载读一次应约 0 mA。总电流上限暂定 6000 mA（依据：电源 6.67 A、保险 7.5 A、夹爪限力后峰值约 5.5 A，均为估算，**待实测**）：做完手感测试后记下最大总电流，按“峰值 × 1.1，不超过 6.5 A”重定。 |
| 主臂关扭矩 | 软件在每次遥操作开始时对主臂总线写关扭矩（照 LeRobot so_leader），并记事件 `leader_torque_off`。通电后用手掰主臂每个关节，应当顺手拖得动；拖不动就停，查日志有没有这个事件。 |
| 急停位置 | 电控盒里的急停切从臂 12 V。通电前先把它放在操作者伸手够得着的地方，**试按一次**确认从臂断电。 |
| 标定 | `calibrate-so101 --config CFG --out so101_calibration.json`：两臂摆同一个零位姿态（设计图或装配说明规定）读零位 → 先从臂、再主臂逐关节掰到两端读行程 → 两臂摆同一个姿态 B（每个关节离开零位约 30°，按正方向）判断方向。再 `apply-calibration --config CFG --calibration so101_calibration.json --out CFG.calibrated.json`。 |
| 通电前核对映射 | `teleop-dryrun --config CFG.calibrated.json --duration 20`：只读两臂、打印映射后的从臂目标，**不写从臂**。逐个动主臂关节，看对应的从臂目标朝不朝期望的方向变；夹爪从全合到全开，目标应从小到大。 |
| udev | 在第 4 节的基础上多一条主臂：`/dev/rwc_leader`（配置里主臂总线设备名）。两个总线转接板型号相同，按插的 USB 口区分：`udev-rules --config CFG --arm-vid <VID> --arm-pid <PID> --arm-port <从臂口> --leader-port <主臂口> --camera-port wrist=<口> --camera-port overview=<口>`（口路径用 `udevadm info -a -n /dev/ttyACM0` 读；规则没在 Linux 上试过）。 |
| 手感测试 | 换成**遥操作手感记录**：记录表见下，结论必填。 |
| 第一条录制 | 配置用 `CFG.calibrated.json`；人先把主臂摆到从臂旁边，终端回车开始、再回车结束；旁边站人、手按从臂电源的断电开关；第一条录 10 秒，先看质检报告再重放。 |
| 导出与官方加载器 | 第 7 节的导出之后跑 `python scripts/verify_lerobot_load.py <数据集目录>`；LeRobot 没装时只做文件检查；本脚本不安装、不联网，需要时请自行安装 LeRobot（版本 0.7.0）。 |
| T9 同步实测 | `python scripts/t9_screen_sync.py --config CFG.calibrated.json --repeats 5 --out t9/`，步骤见操作指南 11.2。 |

遥操作手感记录（每个关节动主臂，看从臂跟随）：

| 关节 | 主臂拖得动吗（费力/顺手） | 从臂跟随延迟（目视） | 有没有抖动或卡顿 | 到限位附近有没有被钳制（`clamped_samples`） | 备注 |
|---|---|---|---|---|---|
| shoulder_pan | | | | | |
| shoulder_lift | | | | | |
| elbow_flex | | | | | |
| wrist_flex | | | | | |
| wrist_roll | | | | | |
| gripper | | | | | |

**结论**（必填）：从臂能不能跟上主臂 ____；`max_step_ticks`（限速）、`soft_start_s`、50 Hz 要不要改 ____；保护阈值（按关节）定多少 ____；USB 转串口延迟是否影响（看 `bus_read_us` 与 `loop_overruns`）____。

## 0. 准备

- [ ] 软件环境：开发机上已装 pyserial、opencv-python-headless（仅供参考）（见第 8 节）。树莓派上要装的东西见第 8 节，请自行安装。
- [ ] `write-config CFG`，`CFG` 里 `config_source` 是“设计值，到货核对”，下面每一步核对完往回改。
- [ ] 总线转接板插电脑，先不接舵机以外的东西。

## 1. 舵机设 ID

出厂 ID 都一样，**一次只接一只舵机**，改成 1–6 再串起来。

```bash
python -m cli.rig_cli scan --port /dev/<转接板设备名>             # 应该只扫到一只（出厂 ID 通常是 1）
python -m cli.rig_cli set-id 3 --port /dev/<转接板设备名>        # 改成 3
python -m cli.rig_cli scan --port /dev/<转接板设备名>             # 确认现在是 3
```

- `set-id` 在总线上不止一只、或一只也没有时**拒绝执行**，不改任何东西；改完会重新扫描确认。
- 每只改完在舵机外壳上贴编号：S1 肩旋转 … S6 夹爪（对照设计配置里的关节顺序）。
- 全部改完串起来，`scan --first 0 --last 10` 应该正好扫到 1–6。
- 寄存器地址（ID、锁）取自资料，**未在实物上核对**；如果写完扫描还是旧 ID，说明地址或解锁流程要改，先停。

记录：6 只舵机 ID 对应表 ____；扫描耗时 ____ 秒（没应答的 ID 每个等一个超时）。

## 2. 核对寄存器

### 2.1 型号

```bash
python -m cli.rig_cli read-model 1 2 3 4 5 6 --port /dev/<转接板设备名>
```

- 对照设计配置：S1、S3 应是 STS3250，S2、S4、S5、S6 应是 ST3215（STS3215 系列）。
- 程序里只知道 STS3215 的号码（777，取自 LeRobot 的表，**未核对**），其他型号读出来是什么就记什么，
  把读到的号码填进下表，以后程序据此识别。

| 舵机 | 读到的型号号码 | 外壳标的型号 | 对得上吗 |
|---|---|---|---|
| S1 | | | |
| S2 | | | |
| S3 | | | |
| S4 | | | |
| S5 | | | |
| S6 | | | |

### 2.2 负载和电流的单位、符号位

“负载”是舵机按占空比估出来的，**不是力矩**；“电流”寄存器（地址 69，约 6.5 mA/LSB，**未核对**）更接近真实受力。
用已知重物核对：

1. 臂水平伸出，在 S2（肩）或 S4 的末端挂一个已知重物（如 200 g、500 g），量出力臂 L（米）。
2. 舵机保持扭矩（用 `record` 或自己写个短脚本读 `read_states`），读稳定后的负载值和电流值（各取 50 个样本平均）。
3. 理论力矩 = m·g·L；多换几个重物，画“力矩—负载”“力矩—电流”两条线，看是否过原点、是否线性、斜率多少。
4. **符号位**：重物从“向下拉”改成“向上托”（或反向挂），看负载值最高位（符号位）是否翻转、电流是否带符号。
5. 把结果填表；电流换算系数填进配置 `current_ma_per_lsb`，核对过再把 `current_unit_verified` 改成 true。

| 重物 g | 力臂 m | 理论力矩 N·m | 负载均值 | 电流均值 | 反向挂时负载 | 反向挂时电流 |
|---|---|---|---|---|---|---|
| | | | | | | |
| | | | | | | |
| | | | | | | |

结论（负载是否能当力矩用、电流单位、符号位、`load_mask` 是否要改）：____

### 2.3 STS3250 的减速比

设计里 S1、S3 的减速比**还没有给出**（待查资料），配置里是占位。核对办法：

1. 断扭矩，用量角器把输出轴（不是舵机本体的轴孔）转 90°、180°，读 S1/S3 的位置刻度差。
2. 一圈应是 4096 刻度（设计值）；90° 应是约 1024。偏差大就是型号或每圈刻度数不对。
3. 把实测值写进配置的 `reduction`，并记下来源（量角器实测）。

记录：S1 90° → ____ 刻度；S3 90° → ____ 刻度。

## 3. 标零位和行程

```bash
python -m cli.rig_cli calibrate --config CFG --port /dev/<转接板设备名> --out rig_calibration.json --operator <名字>
python -m cli.rig_cli apply-calibration --config CFG --calibration rig_calibration.json --out CFG.calibrated.json
```

- 先把臂摆到设计图里的零位姿态（自然下垂），回车读零位；然后 30 秒内把每个关节慢慢掰到两端，程序记最小、最大刻度。
- 方向（`invert`）按设计图规定的正方向各掰一下确认；脚本的 `detect_direction` 给出判断，动得太少会提示“方向没有判断出来”。
- **1:345 的舵机断扭矩后可能掰不动**：行程不到设计限位 80% 时 `warnings` 里会写出来，这是到货当天要看的一项，
  掰不动就不要硬掰，改用“小扭矩单步驱动到两端”的办法（还没有写）。
- `apply-calibration` 把零位、方向写回配置，限位刻度按软件限位（度）重算，配置状态改成 `calibrated_limits_not_hardware_checked`。
  **标定文件不是核对结论**：设计限位在真机上有没有碰到结构件，要慢速驱动到限位附近亲眼确认。

记录：每个关节 零位刻度 ____ / 掰到的行程 ____ ° / 方向 ____ / 有没有碰到结构件 ____。

## 4. 相机和总线转接板的 udev 规则

目标设备名：`/dev/rwc_arm`、`/dev/rwc_cam_wrist`、`/dev/rwc_cam_scene`（取自配置）。

1. 转接板：`udevadm info -a -n /dev/ttyACM0`（或实际设备名）读 VID/PID。
2. 两路相机型号相同，只能按它们插的 USB 口区分：一只一只插，`udevadm info -a -n /dev/video0` 读它的 `KERNELS` 路径（如 `1-1.2`）；
   同一只相机会有两个 video 节点，规则里用 `index==0` 选取图的那个。
3. 生成规则（只在 Linux 主机上放进 `/etc/udev/rules.d/99-rwc.rules`，再 `sudo udevadm control --reload && sudo udevadm trigger`）：

```bash
python -m cli.rig_cli udev-rules --config CFG --arm-vid <VID> --arm-pid <PID> --camera-port wrist=<USB口路径> --camera-port overview=<USB口路径>
```

- 没填完整会报错；先要草稿用 `--draft`。
- 验证：拔插相机、重启后 `ls -l /dev/rwc_*` 应指向对的节点；同一只相机换一个口会变名，这是预期的。
- 这条规则**没有在真机上试过**；macOS 没有 udev，规则只在树莓派/Linux 上有用。

记录：VID/PID ____；wrist 口 ____；overview 口 ____；重启后设备名对不对 ____。

## 5. LED 板自检与力传感器标定

### 5.1 LED 板自检

```bash
python -m cli.rig_cli led-selfcheck --config CFG --led-pins <仓库外的 JSON 文件>
```

- 依次显示序号 0–15（每个 0.4 秒），肉眼看图案在变；然后相机拍 3 秒，看能不能解出序号（`usable`、解码比例）。
- 输出方式的接线信息放在**仓库外**的 JSON 里，不进仓库。
- 树莓派 GPIO 库需自行安装（见第 8 节）；没装时命令会提示。
- 通过标准：解码比例 ≥ 0.5 且 `usable` 为真。

### 5.2 NAU7802 砝码标定

```bash
python -m cli.rig_cli calibrate-force --config CFG --gripper-id <夹爪编号> --out force_calibration.json
```

- 空载回车取零点；然后依次放 3–5 个已知质量的砝码（如 50 g、100 g、200 g、500 g），每次输入克数、回车，程序读 40 个样本取均值；
  空行结束，拟合“过零点的最小二乘”，写出系数（牛/计数）。
- 记录里同时检查线性：每个点的残差；放同一个砝码两次，看重复性。
- 夹爪是否带传感器由模块检测决定；没有传感器的模块这一步跳过。

记录：零点 ____；系数 ____ N/计数；各点残差 ____；重复性 ____。

## 6. 拖动手感测试记录表

目的：确认 S1–S5 断扭矩后能不能顺手拖，用多大力，哪里卡。用弹簧秤勾在末端、沿运动方向慢拉，读刚能拖动时的力。

| 关节 | 方向 | 刚能拖动的力 N | 力臂 m | 卡不卡（是/否、卡在哪个角度） | 松手后能保持姿态吗 | 发热 | 备注 |
|---|---|---|---|---|---|---|---|
| S1 | 正 | | | | | | |
| S1 | 反 | | | | | | |
| S2 | 正 | | | | | | |
| S2 | 反 | | | | | | |
| S3 | 正 | | | | | | |
| S3 | 反 | | | | | | |
| S4 | 正 | | | | | | |
| S4 | 反 | | | | | | |
| S5 | 正 | | | | | | |
| S5 | 反 | | | | | | |

**结论**（必填）：是否可以拖动示教 ____；哪几个关节太重或太卡 ____；是否需要换成力矩更小的舵机或加配重 ____。
夹爪（S6）在示教时保持扭矩，通过键盘 `g` 回车或外接按键开合，开、合刻度（`open_ticks` / `closed_ticks`）要在这一步实测并写进配置。

## 7. 第一条真机录制，再导出

1. 配置用标定后的 `CFG.calibrated.json`；相机用 `ls /dev/rwc_*` 确认。
2. 先测同步：`measure-sync-led`（LED 绝对基准）或 `measure-sync`（屏幕时钟），结果存成 json。
3. 录制：

```bash
python -m cli.rig_cli record --config CFG.calibrated.json --out ./first-real --task "擦桌子" --sync sync.json
```

- 终端按键：回车 = 示教键（开始/结束）；`g` 回车 = 夹爪开合；`s` 回车 = 软件停止（重放时）。软件停止不能代替旁边站人、手按急停。
- 第一次只录一条短的（10 秒），先看质检报告，不要急着重放。重放前把速度压低、旁边站人手按急停。
4. 质检：`qc ./first-real/episodes/<id>`；看 `failed_checks`，真机第一次出现“关节断档”“同步”“视频”类失败是预期的，逐项记下来。
5. 导出：

```bash
python -m cli.rig_cli export ./first-real/episodes/<id> --out ./first-real/dataset
```

- 检查 `meta/info.json` 里的特征（`observation.state`、`observation.joint_current`、`action` 等）形状对不对；
  能 `lerobot` 加载是另一回事，**lerobot 没装，没试过**。

记录：质检结论 ____；失败项 ____；总线耗时 p95 ____ μs；实测关节采样率 ____ Hz；导出成功 ____。

## 8. 树莓派上要装的东西（**本软件不会自行安装，请自行安装**）

下面是清单。版本栏里的“开发机”指开发用的 Mac 上已装的版本（仅供参考）；树莓派（aarch64 Linux）上的实际版本和大小要在树莓派上联网查，
**以下大小和树莓派版本都没有核对**。

| 包 | 用途 | 版本 | 大小（开发机安装目录，仅作参考） | 状态 |
|---|---|---|---|---|
| python3 + python3-venv | 运行环境 | 随系统（Raspberry Pi OS 自带，版本待查） | 系统自带 | 待确认 |
| pyserial | 舵机总线串口 | 3.5（开发机） | 约 0.4 MB | 录制需要 |
| opencv-python-headless | 相机取图、写 mp4 | 5.1.0.95（开发机） | 约 67 MB | 录制需要 |
| numpy | 质检与数组计算（opencv 依赖） | 2.5.5（开发机） | 约 22 MB | opencv 的依赖，随装 |
| pyarrow | 只在导出 LeRobot 数据时用 | 26.0.1（开发机） | 约 126 MB | 录制不需要，可只在 Mac 上导出，树莓派不装 |
| gpiozero（及它的后端，如 lgpio） | 驱动 LED 板 | 待查 | 待查 | 只有测 LED 基准时才需要 |
| i2c-tools（apt） | 检查 NAU7802 是否在总线上 | 随系统 | 很小 | 待确认；也可以不装，用本程序自检 |
| v4l-utils（apt） | 看相机支持的格式与节点 | 随系统 | 很小 | 待确认；排查用，非必须 |

- 力传感器读取用 Linux 标准的 `/dev/i2c-N`，**不需要额外的 Python 包**；需要在系统设置里打开 I²C（`raspi-config`），这一步会改系统设置，请自行操作。
- 只需要 `pyserial` + `opencv-python-headless`（+ numpy）就能录制；GPIO 库只有测 LED 基准时才需要。
- 所有包装在一个独立的虚拟环境里，不动系统自带的 Python 包。
- lerobot 本软件不安装；需要导出验证时请自行安装（版本 0.7.0）。
