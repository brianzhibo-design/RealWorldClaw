# RWC-H1A 接口与通信协议

| 项目 | 内容 |
|---|---|
| 文档号 | RWC-H1A-PR-001 |
| 版本 | 0.2 |
| 日期 | 2026-12-22 |
| 状态 | 草案：协议和固件已在电脑上对照测试，未上板验证 |
| 适用范围 | RWC-H1A 轮式人形机器人（头、双臂、躯干、四轮全向底盘）的核心板固件 `h-core-0.1.0`、面部屏固件 `0.2.0`、上位机软件包 `rwc_h1a`、模块清单 `manifests/*.json`（均为 1.0.0 版）。H 型磁吸接口的电气和识别规则，核心板与上位机的串口协议，面部屏协议，标定与引脚表 |
| 配套文档 | RWC-H1A-API-001《机器人接口与 agent 工具》；RWC-H1A-NET-001《联网与配对》 |
| 引用的规范 | 《RWC 模块标准 v2.0 草案》（`docs/specs/rwc-module-standard-v2-draft.zh.md`，以下简称“v2 草案”）；`hardware/_archive/legacy-2026-12/humanoid-v1/design-notes.md` 第 3.3 节（H 型接口） |

## 前言

使命：让每个 AI 拥有身体。

本文规定 RWC-H1A 机器人内部各部件之间的接口和通信协议：模块怎样接到核心板上、核心板怎样认出模块并给它上电、核心板怎样和树莓派说话、头里的屏幕怎样接收指令，以及首台样机点亮时要核对的项目。

本文只写源码、清单和设计说明里已经有的事实，出处写在括号里。路径除特别说明外，都相对软件包根目录 `software/humanoid-a/`。写法约定：

- “（见 `文件` 的 `常量名`）”：数字取自该处，改动那里就要同步改本文。
- “待定”：源里没有定，后面写明由什么来决定。
- “未实测”：只在电脑上或代码层面核对过，没有在板上或实物上测过。本文没有一个数字是实测值。
- 电脑上的“参照实现”指上位机里的核心板模拟器（`rwc_h1a/sim/core_sim.py`、`rwc_h1a/sim/modules.py`）。固件（`firmware/h-core/`）的行为以它和对照测试为准，两者的已知差别见第 10 节。

---

## 1. 范围与术语

### 1.1 范围

| 内容 | 本文是否规定 |
|---|---|
| H 型接口的触点、电气保护和上电顺序 | 是（第 3、5 节） |
| 识别芯片里 96 字节身份记录、标定区 | 是（第 4、9 节） |
| 口内总线：舵机总线、I²C、智能模块寄存器 | 是（第 6 节） |
| 核心板与树莓派之间的帧、消息、错误码、事件 | 是（第 7 节） |
| 头部面部屏的 JSON 行协议 | 是（第 8 节） |
| 核心板和面部屏的引脚表 | 是（第 11 节） |
| 局域网接口、令牌、配对 | 否，见 RWC-H1A-NET-001 |
| agent 工具、权限角色、上位机安全监督 | 否，见 RWC-H1A-API-001 |
| 接口的机械尺寸、磁铁、锁板 | 否，见 `hardware/_archive/legacy-2026-12/humanoid-v1/` 的设计说明和图纸 |

### 1.2 术语

| 术语 | 含义 |
|---|---|
| 上位机 | 树莓派 5。运行守护进程 `rwc-robotd`（`rwc_h1a/robotd.py`），经 USB 连核心板和面部屏 |
| 核心板 | “H Core”，ESP32-S3-WROOM-1-N8 主控板，USB 产品名 `RWC H Core`（见 `firmware/h-core/sdkconfig.defaults`）。管理各口供电、识别模块、执行保护上限，是上位机和模块之间唯一的通道 |
| 面部屏 | 头里的屏幕控制板，ESP32-S3，USB 产品名 `RWC Face`（见 `firmware/head-display/sdkconfig.defaults`） |
| 模块 | 经 H 型接口接到口上的可装拆部件：头、臂、底盘、手（夹爪、吸盘手）、工具（触控笔） |
| 口 | 核心板上的一个 H 型接口。编号 0 颈、1 右肩、2 左肩、3 腰（见 `firmware/h-core/src/core.hpp` 的 `NPORT`、`board/board_h1a.hpp`） |
| 腕口 | 臂末端的 H 型接口，编号 4（右腕）、5（左腕）。腕口的器件在臂板上，核心经肩口的 I²C 扩展口操作；它的“父口”是 1 或 2（见 `core.cpp` 的 `PARENT`） |
| 口位编码 | 身份记录 0x42 字节：1 颈、2 肩、3 腰、4 腕。两个肩口同一编码，左右臂可互换 |
| 清单 | 描述模块属性、动作、事件、单位、上限和调用权限的 JSON 文件（`manifests/*.json`），核心固件里有编译进去的离线副本（`src/manifest_tables.hpp`，由 `tools/gen_tables.py` 生成） |
| 摘要 | 清单规范化 JSON 的 SHA-256 前 8 字节，写在识别芯片 0x30，核心上电前核对（见 `rwc_h1a/manifest.py` 的 `digest`） |
| 调用者 `caller` | 每个 READ、INVOKE、SUBSCRIBE 都带 `caller`：`agent`（AI 程序）或 `human`（现场的人，经上位机自己的界面）。核心按清单里每项的 `callers` 检查 |
| 保护停止 `safe_stop` | 核心的一种状态，原因有三个：`host_timeout`（上位机失联）、`estop`（急停）、`battery`（电量过低）。期间需要输出的动作一律拒绝 |
| 确认键 | 机器人背部、电源键旁的物理按键，接核心板 GPIO47。短按确认待办事项，长按 3 s 开配对窗口 |
| 智能模块 | 带自己微控制器、实现标准寄存器块的模块（目前只有吸盘手 `hand-v1`）；其余模块是“直连型”，核心直接操作其上的舵机和 I²C 器件 |

### 1.3 与 v2 小接口规范的关系

v2 草案定义的是小模块用的 8 触点接口。承力、走大电流的关节（颈、肩、腰、腕）用 H 型接口：15 根弹簧顶针（电源 6、信号 9）、4 对磁铁，机械锁板承力。v2 草案“与 H 型接口的关系”一节写明：两档之间哪些部分共用（识别、上电顺序、总线），尚未写成统一条文；H 型接口同样是设计值，未打样、未实测。

本文是 H 档目前的实际规定。与 v2 草案的对应关系如下：

| 项目 | 与 v2 草案的关系 |
|---|---|
| 身份记录 96 字节 | 沿 v2 第 4.2 节布局，`layout_ver` 改为 0x21；0x10/0x12 的电流改指 5 V 支路，上限改为 1200/1500 mA（v2 为 700/750）；0x42 起 28 字节厂商自定区改成固定的“H 扩展区”（第 4.3 节）；`class` 增加 0x06 无源工具 |
| 读取顺序 R-C12 | 一致（第 4.4 节） |
| R-C14（ID 线上多颗芯片） | H 档有差别：臂的 ID 线上同时挂着臂和腕部模块两颗非线缆芯片，靠 0x42 口位字节区分，不再要求“非线缆记录恰好一条”（见 `src/core.cpp` 的 `ow_step` / `ow_finish_scan`） |
| 上电时序 | v2 为 20 ms 消抖后读 ID、上 5 V；H 档为 50 ms 消抖、识别、5 V、等 20 ms、12 V、等 50 ms（第 5 节） |
| 每口独立 I²C 段 | H 档由核心板上 TCA9546A 多路开关按口分段；腕口与父口共用一段（第 6.3 节） |
| 智能模块寄存器块 | 按 v2 第 5.3 节，但本机固件的使用方式有差别（第 6.4 节） |
| 帧、消息、错误码 | 按 v2 第 8 节，协议版本 2.1（在 2.0 上增加 UNSUBSCRIBE、STOP_ALL、子口、PORT_CTRL 的 `resume` 和 `confirm`）；v2 里定义而固件未实现的部分见第 7.7、7.8 节 |
| 清单格式 | 按 v2 第 9 节，H 档增加 `x_h`（口位、舵机号、I²C 器件等）和 `x_tool` 字段 |
| 固件完整性（R-C29、R-C30） | 未实现：核心固件没有 FW_BEGIN/FW_DATA/FW_END，也没有启用 Secure Boot。用开发板做的样机按 v2 第 8.9 节不能把固件上限当作保护依据 |

---

## 2. 系统组成与拓扑

### 2.1 组成

| 部件 | 型号或位置 | 与上位机的连接 |
|---|---|---|
| 上位机 | 树莓派 5，在躯干胸腔里 | — |
| 核心板 | ESP32-S3-WROOM-1-N8（8 MB 闪存，无 PSRAM） | 原生 USB 虚拟串口，直连树莓派；udev 名 `/dev/rwc-core`，产品名 `RWC H Core`（见 `deploy/99-rwc.rules`、`board/board_h1a.hpp`） |
| 面部屏 | 头里，ESP32-S3，2.8 英寸屏，原生 240×320（竖），横装，逻辑分辨率 320×240（微雪 ESP32-S3-Touch-LCD-2.8，屏和控制板是一块板） | 经颈口的口内 USB，由头部板集线器引出；udev 名 `/dev/rwc-face`，产品名 `RWC Face`（见 `rwc_h1a/face.py`、`deploy/99-rwc.rules`） |
| 头部摄像头 | 头里，USB 摄像头 | 经颈口的口内 USB（udev 名 `/dev/rwc-cam-head`） |
| 腕部摄像头 | 每臂一只，装在腕法兰上 | 经臂板集线器，再经肩口的口内 USB（`/dev/rwc-cam-rwrist`、`/dev/rwc-cam-lwrist`） |
| 头部声卡 | 头里，USB 声卡（双麦加 Φ40 喇叭） | 经颈口的口内 USB（见 `manifests/head-h1a.json` 的 `x_h.usb`） |
| 口内 USB 集线器 | 核心板上的 USB2514B：1 口（DN1）接颈、2 口（DN2）接右肩、3 口（DN3）接左肩、4 口（DN4）接腰口 P4（固件口 3，预留扩展；见 `core-board-h` 与 `deploy/99-rwc.rules`） | 集线器上行按线束方案接树莓派；DN4 精确 `KERNELS` / `ID_PATH` 须首台物理板用 `probe-usb.sh` 实测核对 |

### 2.2 拓扑图

```
                    +-----------------------------------+
                    |        树莓派 5（上位机）          |
                    |   rwc-robotd / rwc_h1a            |
                    +-----+------------------------+----+
   USB 虚拟串口           |                        |  USB（核心板 USB2514B 集线器）
   /dev/rwc-core          |                        |  口内 USB：摄像头、面部屏、声卡
   "RWC H Core"           v                        v
+-------------------------+------------------------------------------------------+
| 核心板  ESP32-S3-WROOM-1-N8                                                    |
|  舵机总线 A（UART1）：口0 颈、口3 腰      I²C：TCA9546A 0x70（口0..3 各一通道） |
|  舵机总线 B（UART2）：口1 右肩、口2 左肩         TCA9535 0x21（电源使能/故障/灯） |
|  每口：DET、ID 单线、5 V eFuse、12 V eFuse   确认键 GPIO47  急停检测 GPIO42     |
|  电池电压 GPIO1（分压 100k/22k）                                               |
+-----+---------------+---------------+---------------+--------------------------+
      | 口0 颈        | 口1 右肩      | 口2 左肩      | 口3 腰
      v               v               v               v
  +--------+      +----------+    +----------+    +----------+
  | 头部   |      | 右臂     |    | 左臂     |    | 底盘     |
  | S7 S8  |      | S1..S5   |    | S1..S5   |    | S11..S14 |
  | 面部屏 |      | 臂板     |    | 臂板     |    | IMU 0x6A |
  | 摄像头 |      | TCA9534  |    | TCA9534  |    +----------+
  | 声卡   |      | 0x20     |    | 0x20     |
  +--------+      |   腕口4  |    |   腕口5  |
                  |  (父口1) |    |  (父口2) |
                  +----+-----+    +----+-----+
                       v               v
                  手 S6 / 吸盘手   手 S6 / 吸盘手 / 触控笔
                  NAU7802 0x2A     NAU7802 0x2A
```

说明：

1. 腕口 4、5 没有核心板上的引脚。它的在位检测、5 V/12 V 使能、过流故障、示教键都在臂板 TCA9534（0x20）上，核心经肩口的 I²C 通道读写（见 `core.cpp` 的 `det`、`power`、`fault`）。
2. 腕口的舵机总线并入父口的总线段：右腕口的手（舵机号 6）与右臂 S1–S5 在同一段上（见 `core.cpp` 的 `bus_of`）。
3. 臂的 ID 线上同时挂着臂的识别芯片和腕部模块的识别芯片（第 4.5 节）。
4. 腰口（口 3）在 udev 注释里没有集线器下行口，底盘不使用口内 USB（`manifests/base-h1a.json` 的 `x_h` 没有 `usb`）。

### 2.3 口表

| 口 | 名称 | `kind` | 父口 | 允许的模块 | 舵机总线 | I²C 多路通道 |
|---|---|---|---|---|---|---|
| 0 | 颈口 | `neck` | — | 头 `head-h1a` | A | 0 |
| 1 | 右肩口 | `shoulder` | — | 臂 `arm-h1a` | B | 1 |
| 2 | 左肩口 | `shoulder` | — | 臂 `arm-h1a` | B | 2 |
| 3 | 腰口 | `waist` | — | 底盘 `base-h1a` | A | 3 |
| 4 | 右腕口 | `wrist` | 1 | 夹爪 `hand-p1`、吸盘手 `hand-v1`、触控笔 `tool-t1`、通用腕座 `tool-g1` | B（随父口） | 1（随父口） |
| 5 | 左腕口 | `wrist` | 2 | 同上 | B（随父口） | 2（随父口） |

（见 `core.cpp` 的 `PARENT`、`KIND`、`KIND_NAME`；`board/board_h1a.hpp` 的 `BUS_UART`；`board/hal_esp32.cpp` 的 `PARENT_CH`。）上位机里口的名字：0 head、1 right_arm、2 left_arm、3 base、4 right_hand、5 left_hand（见 `rwc_h1a/robot.py` 的 `PORT_NAMES`）。

### 2.4 模块一览

| 清单 `key` | 型号 | 厂商号/产品号 | 口位 | 接口类型 | 摘要（0x30，8 字节） |
|---|---|---|---|---|---|
| `head-h1a` | RWC-H1A-HEAD | 1 / 4097 (0x1001) | 颈 | `h_bus` | `671028aecb188fac` |
| `arm-h1a` | RWC-H1A-ARM | 1 / 4098 (0x1002) | 肩 | `h_bus` | `55cdc8bef1746d0e` |
| `base-h1a` | RWC-H1A-BASE | 1 / 4099 (0x1003) | 腰 | `h_bus` | `91b97bb462bc60e3` |
| `hand-p1` | RWC-HAND-P1 | 1 / 4353 (0x1101) | 腕 | `h_bus` | `a3d321c492e34066` |
| `hand-v1` | RWC-HAND-V1 | 1 / 4354 (0x1102) | 腕 | `smart`（I²C 0x40） | `228e08cb658bbc21` |
| `tool-t1` | RWC-TOOL-T1 | 1 / 4355 (0x1103) | 腕 | `passive`（无源，只有识别芯片） | `433774ff413c7e14` |
| `tool-g1` | RWC-TOOL-G1 | 1 / 4356 (0x1104) | 腕 | `passive`（无源，只有识别芯片；可选无源腕口 USB 2.0 透传） | `419e2daafe61b644` |

（见 `manifests/*.json` 的 `identity`、`interface`；`manifests/digests.json`。）

---

## 3. H 型接口触点与电气

本节取自 `hardware/_archive/legacy-2026-12/humanoid-v1/design-notes.md` 第 3.3 节。接口是设计值，未打样、未实测；该说明第 5 节列出的没验证项（磁铁吸力、USB 信号经顶针后的质量、A 面口板布线等）本文不重复。

### 3.1 触点

15 根弹簧顶针，分电源区和信号区：

| 区 | 触点 | 根数 | 顶针 | 说明 |
|---|---|---|---|---|
| 电源区（上排） | 12 V | 2 | Mill-Max 0853（大电流） | 每口 12 V 经 eFuse 限流 |
| 电源区 | 5 V | 1 | Mill-Max 0853 | 逻辑和 USB 电源，每口经 eFuse |
| 电源区 | 地 | 3 | Mill-Max 0853 | 最先接通、最后断开（大针焊盘上加 0.5 mm 铜靶） |
| 信号区 | 舵机总线 | 1 | Mill-Max 0907（2 A，节距 3.0 mm） | 1 Mbps 半双工，第 6.1 节 |
| 信号区 | 备用 | 1 | 同上 | 用途未定义；核心板固件不使用 |
| 信号区 | ID | 1 | 同上 | 单线识别，第 4 节 |
| 信号区 | DET | 1 | 同上，短一档 | 到位检测；模块侧直接接地；最后接通、最先断开 |
| 信号区 | I²C SDA、SCL | 2 | 同上 | 第 6.3 节 |
| 信号区 | USB 2.0 D+、D− | 2 | 同上 | 口内 USB（摄像头、面部屏、声卡） |
| 信号区（正中下方） | USB 地 | 1 | 同上 | 核心侧经 1 Ω 并 100 nF 接到电源地 |

合计电源 6、信号 9。设计说明没有给出触点编号，本文不编号。信号触点的耐压“要另定（建议 14 V，D+/D− 另说），原理图时定”：待核心板和模块原理图决定。

### 3.2 每口开关和限流

| 项目 | 核心板口（0–3） | 腕口（4、5，在臂板上） |
|---|---|---|
| 12 V | TPS25982 eFuse，限流 8 A | 臂板上的 eFuse，限流 4 A |
| 5 V | TPS2557，限流 1.2 A | 臂板上的 eFuse |
| 使能 | TCA9535（0x21）P0.0–0.3 为 5 V 使能，P0.4–0.7 为 12 V 使能，高有效（见 `board_h1a.hpp`） | 臂板 TCA9534（0x20）P0 为 5 V 使能、P4 为 12 V 使能（见 `core.cpp` 的 `power`，已与清单对齐，见第 6.3 节） |
| 故障输入 | TCA9535 P1.0–1.3，两只 eFuse 的 FLT 线或，低 = 故障 | 臂板 TCA9534 P3，低 = 故障 |
| 上电复位期间 | 扩展口全是输入，EN 线靠板上 100 kΩ 下拉保持断电 | 待臂板原理图定 |

12 V 8 A、腕口 4 A、5 V 1.2 A 的数值取自设计说明；5 V 降压在电源板原理图里是两路各 8 A：树莓派一路，核心板和四口一路（四口按限流公差 +15% 共 5.5 A，树莓派 5 A，核心板自身约 1.2 A，合计约 11.7 A，均为估算）。清单声明的每口电流见下表，核心固件不做电源预算检查（没有 `E_BUDGET` 的产生路径）。

| 模块 | 5 V 稳态/峰值 mA | 12 V 稳态/峰值 mA | 输入电容 µF |
|---|---|---|---|
| 头 | 900 / 1100 | 1500 / 3000 | 100 |
| 臂 | 600 / 900 | 4000 / 8000 | 220 |
| 底盘（含感知系统） | 800 / 1100 | 3000 / 8000 | 220 |
| 夹爪 | 50 / 80 | 800 / 2500 | 47 |
| 吸盘手 | 60 / 100 | 500 / 900 | 47 |
| 触控笔 | 0 / 0 | 0 / 0 | 0 |

（见 `manifests/*.json` 的 `power`。）

### 3.3 USB 开关与 5 V 使能

本机核心板上，口内 USB 开关 TS3USB221 的 /OE 由同一根线经 74LVC04 反相驱动，所以 5 V 一开 USB 就接通；核心固件的 `usb()` 在这块板上是空操作（见 `board_h1a.hpp`、`hal_esp32.cpp` 的 `HalEsp32::usb`）。设计说明写的顺序是“5 V、12 V、USB 和总线”，本板实际是 USB 随 5 V 先通，早于 12 V。这一点是否会影响头里 USB 设备的上电，未实测。

### 3.4 插拔保护

- 接通顺序靠针长：地针最先接通、最后断开；DET 针最短，最后接通、最先断开。
- 运行中 DET 断开按故障处理：立即关断、锁住到拔出重插、记录。
- 释放钮按下时，串在 DET（或独立 `PREBREAK_RAW`）上的预断开关先断开，核心板“用硬件立即关断该口，不经软件”。核心板固件除读取 DET（`board_h1a.hpp` 的 `DET_PIN`）外，已在 `board_h1a.hpp` / `hal_esp32.cpp` / `core.cpp` 实现 `PIN_LATCH_RST`（GPIO2）与 `PIN_SYS_ARM`（GPIO48）驱动，并在主机 `SimHal` 建模对应锁存与 `U52` 跨口隔离（未用 ESP-IDF 构建、未上板实测）；核心侧硬件锁存原理图草案见 `hardware/humanoid-a/electronics/core-board-h/`（已通过 KiCad ERC，未布线、未打样，正式实现待原理图评审与首台实测）。
- 固件一侧的反应见第 5 节：拔出立即断电，连带腕口。
- 防插错口：编码键按口位不同角度（肩 180°、颈 225°、腰 270°、腕 315°），插错口位在入口 4 mm 处被挡住，触点不接触；左右肩口同一规格。固件另外核对口位编码（第 4.4 节），是第二道。

### 3.5 机械承载

机械锁板承载模块的重量和力矩，磁铁只管电路：4 对 Φ6×5 N42 磁铁吸合、对正，提供顶针接触压力，不在载荷路径上。拔出必须按住释放钮。尺寸和公差见设计说明，本文不重复。

---

## 4. 识别

### 4.1 识别芯片

- 每个模块一颗单线串行存储芯片，数据脚接 ID 触点；核心板每口一根 ID 线，开漏，2.2 kΩ 上拉到 3.3 V，标准速度（见 `board_h1a.hpp` 的 `ID_PIN`）。
- 固件按 DS28E07 一类芯片的命令写：搜索 ROM（0xF0）、匹配 ROM（0x55）、读存储器（0xF0，起始地址 0x0000）读 128 字节；ROM 号做 CRC-8（多项式 x⁸+x⁵+x⁴+1）校验；读出的记录 CRC-16 不对时重读一次（见 `hal_esp32.cpp` 的 `ow_search_step`、`ow_read_begin`、`ow_read_chunk`、`crc8_maxim` 与 `core.cpp` 的 `ow_step`）。
- 型号：H1A 各板原理图选 DS28E07（见 `hardware/humanoid-a/electronics/`）；v2 草案附录 B 仍写“全部未定”。命令和时序没有在实物上核对过。
- 单线时序（标准速度）：复位低 480 µs、释放后 70 µs 采样应答、再等 410 µs；写 1 为低 6 µs，写 0 为低 60 µs；读为低 6 µs、释放后 9 µs 采样（见 `hal_esp32.cpp` 的 `ow_reset`、`ow_write_bit`、`ow_read_bit`）。时序未实测，见附录 B。

### 4.2 96 字节身份记录（layout_ver 0x21）

小端。`build_record` 为出厂写入和模拟器所用，`parse_record` 为上位机解码（见 `rwc_h1a/ident.py`）。

| 偏移 | 长度 | 字段 | 取值和来源 |
|---|---|---|---|
| 0x00 | 2 | `magic` | 0x52 0x57（“RW”） |
| 0x02 | 1 | `layout_ver` | 0x21（H 档）；0x20（v2 小接口）也被核心接受 |
| 0x03 | 1 | `length` | 96 |
| 0x04 | 1 | `class` | 1 sense 采集、2 function 功能、3 bridge 转接、4 cable 线缆、5 relay 中继、6 passive_tool 无源工具；0 和大于 6 无效（见 `ident.CLASS`、`core.cpp` 的 `identify`） |
| 0x05 | 1 | `flags` | bit1 需要锁定（H 型接口都有机械锁，恒为 1）；bit2 智能型；bit3 自报电流；bit0、bit4–7 写 0 |
| 0x06 | 2 | `vendor_id` | 清单 `identity.vendor_id`（本机全部为 1）；0 无效 |
| 0x08 | 2 | `product_id` | 清单 `identity.product_id` |
| 0x0A | 1 | `hw_major` | 硬件版本主号，出厂默认 1 |
| 0x0B | 1 | `hw_minor` | 硬件版本次号，出厂默认 0 |
| 0x0C | 4 | `serial` | 厂商序列号（模拟器用 1000+口号，`SimCore` 的 `Port.serial`） |
| 0x10 | 2 | `v5_max_ma` | **5 V 支路**稳态电流，≤ 1200（v2 为 700） |
| 0x12 | 2 | `v5_peak_ma` | **5 V 支路**峰值电流，≤ 1500（v2 为 750） |
| 0x14 | 1 | `input_cap_uf` | 输入电容 µF，超过 255 写 255 |
| 0x15 | 1 | `boot_ms_10` | 0（v2 规定 0 表示 100 ms；H 档固件不读它） |
| 0x16 | 1 | `i2c_addr` | 智能型写 7 位地址（吸盘手 0x40），其余写 0 |
| 0x17 | 1 | `i2c_speed` | 0：100 kHz；1：400 kHz（清单 `i2c_speed_khz` ≥ 400 写 1，`passive` 的触控笔因没有该字段写 0） |
| 0x18–0x1F | 8 | AUX 字段 | H 档不使用，写 0；固件不读 |
| 0x20 | 16 | `model` | 型号，ASCII，不足补 0x00，最多 16 字符 |
| 0x30 | 8 | `manifest_digest` | 清单摘要（见第 2.4 节） |
| 0x38 | 1 | `manifest_major` | 清单版本主号 |
| 0x39 | 1 | `manifest_minor` | 清单版本次号 |
| 0x3A | 2 | `manifest_patch` | 清单版本修订号 |
| 0x3C | 1 | 生产周 | 默认 50 |
| 0x3D | 1 | 生产年 | 年份减 2000，默认 26（2026 年第 50 周） |
| 0x3E–0x41 | 4 | 保留 | 写 0（v2 为线缆专用字段） |
| 0x42–0x5D | 28 | **H 扩展区** | 见第 4.3 节 |
| 0x5E | 2 | `crc16` | CRC-16/CCITT-FALSE（多项式 0x1021，初值 0xFFFF），覆盖 0x00–0x5D，小端存放 |
| 0x60–0x7F | 32 | 标定区 | 见第 4.6 节、第 9 节（不在 96 字节记录内；芯片存储 128 字节） |

### 4.3 H 扩展区（0x42 起）

| 偏移 | 长度 | 字段 | 说明 |
|---|---|---|---|
| 0x42 | 1 | `port_kind` | 口位编码：1 颈、2 肩、3 腰、4 腕；0 表示清单没写口位 |
| 0x43 | 1 | `h_flags` | bit0 有子口（臂的腕口）；bit1 口内有 USB；bit2 有总线舵机；bit3 有 I²C 器件或为智能型；bit4 底盘装了感知系统（避障、防跌落、防撞圈）。其余写 0 |
| 0x44 | 2 | `v12_max_ma_10` | **12 V 支路**稳态电流，单位 10 mA（存放值 = 清单 mA ÷ 10，整数除） |
| 0x46 | 2 | `v12_peak_ma_10` | 12 V 支路峰值电流，单位 10 mA |
| 0x48 | 4 | `servo_mask` | 舵机号占用表：第 n 位置 1 表示该模块占用总线上的舵机号 n |
| 0x4C–0x5D | 18 | 保留 | 写 0 |

七个模块的扩展区取值（用 `ident.build_record` 逐个生成核对）：

| 模块 | `port_kind` | `h_flags` | `servo_mask` | 占用的舵机号 | 12 V 存放值（稳态/峰值） |
|---|---|---|---|---|---|
| 头 | 1 | 0x06 | 0x00000180 | 7、8 | 150 / 300 |
| 臂 | 2 | 0x0F | 0x0000003E | 1–5 | 400 / 800 |
| 底盘（装了感知系统） | 3 | 0x1C | 0x00007800 | 11–14 | 300 / 800 |
| 夹爪 | 4 | 0x0C | 0x00000040 | 6 | 80 / 250 |
| 吸盘手 | 4 | 0x08 | 0x00000000 | — | 50 / 90 |
| 触控笔（T1） | 4 | 0x00 | 0x00000000 | — | 0 / 0 |
| 通用腕座（G1） | 4 | 0x00 | 0x00000000 | — | 0 / 0 |

`flags` 字节（0x05）取值：头、臂、底盘、夹爪、触控笔、通用腕座为 0x02；吸盘手为 0x0E（智能型加自报电流）。

固件核对 0x42（口位），并看 `h_flags` 的 bit4：底盘没装感知系统的写 0x0C，核心就按“什么都看不见”限速 60 mm/s（第 9.6 节）；写了 1 却收不到感知系统的数据，就不许开车。`h_flags` 的其余位、12 V 电流和 `servo_mask` 只在上位机解码（`parse_record`）和出厂写入时用；固件不用它们做预算或舵机号冲突检查。

### 4.4 读取与校验：R-C12 的检查顺序和口状态

核心在口检测到模块并消抖 50 ms 后识别（`core.cpp` 的 `identify`）。每一步失败都停在下表的状态，并写进该口的 `detail`（`LIST_PORTS` 里返回）。

| 步骤 | 检查 | 失败时口状态 | `detail` |
|---|---|---|---|
| 1 | 单线搜索 ROM（CRC-8）并读出 128 字节；读不到或线上没有应答 | `fault` | `E_ID_INVALID：读不到识别芯片` |
| 2 | `magic` = “RW”；`layout_ver` ∈ {0x20, 0x21}；`length` = 96 | `fault` | `E_ID_INVALID：格式` |
| 3 | CRC-16 覆盖 0x00–0x5D 与 0x5E 一致 | `fault` | `E_ID_INVALID：CRC` |
| 4 | `class` 在 1–6；`vendor_id` ≠ 0 | `fault` | `E_ID_INVALID：类或厂商号` |
| 5 | 5 V 电流字段：0x21 时 ≤ 1200 / 1500，0x20 时 ≤ 700 / 750 | `fault` | `E_ID_INVALID：电流字段` |
| — | 以上通过：记录有效（`rec_ok`），`LIST_PORTS` 开始返回型号、厂商号、产品号、序列号、摘要 | | |
| 6 | 按（厂商号，产品号）查离线清单，无此项 | `unknown` | `E_MANIFEST_MISSING` |
| 7 | 有此项但 0x30 摘要与清单摘要不一致 | `mismatch` | `E_MANIFEST_MISMATCH` |
| 8 | 清单的口位与本口不符；或 layout 0x21 时 0x42 字节与本口不符 | `fault` | `模块不该插在这个口（口位编码不符）` |
| 9 | 腕口：父口不是 `ready` | `fault` | `上级口没就绪` |
| 10 | 读标定区 0x60–0x7F（CRC 不对不算失败，只是没标定，第 9 节） | — | — |

上位机 `ident.parse_record` 的检查顺序是长度、magic、版本和长度字节、CRC、class、厂商号、电流字段，与固件的结果一致（只是固件先判 magic 和版本再判 CRC，二者对同一份坏记录给出的结论相同）。

状态为 `fault`、`unknown`、`mismatch` 的口不会自动重试，要拔出模块（DET 释放，口回到 `empty`）重新插入，或由人发 `PORT_CTRL reset`（第 7.14 节；读不到识别芯片的口因没有有效记录，`reset` 回 `E_NO_MODULE`，只能拔插）。

### 4.5 一根 ID 线上的多颗芯片

- 臂的 ID 线上同时有臂的芯片和腕部模块的芯片。固件用单线分片搜索读出线上全部芯片（最多 4 颗，`OW_MAX_CHIPS = 4`），`class` 为 4（线缆）的记录跳过，其余按 0x42 字节分类：0x42 = 4 的是腕部模块，其他是口上的模块（见 `core.cpp` 的 `ow_step` / `ow_finish_scan`，`hal.hpp` 的 `ow_search_*` / `ow_read_*`）。
- 口 0–3 读“第 0 只”（口上的模块）；腕口 4、5 读父口 ID 线上的“第 1 只”（腕部模块）。线上只有一颗时，口 0–3 取它（即使它是腕部模块，这样把手插错到肩口时也能读出来并报口位不符）；腕口需要线上至少两颗非线缆芯片才有“第 1 只”。
- 为避免单口长时间阻塞 `host_timeout_ms`（最低 200 ms）与 2 s 看门狗，`Core::ow_step` 采用**每拍最多 1 口、每拍最多 1 步**的非阻塞分片状态机（利用 1-Wire 位时隙之间开漏上拉空闲无上限的特性，优先扫完当前口后再由轮询游标切到下一口；中途拔出、父臂拔出、急停或 1500 ms 超时 `OW_DETECT_TIMEOUT_MS` 均立即中止并释放游标）。按 `hal_esp32.cpp` 标准速度位时序（1 bit 70 µs、reset 960 µs，未实测）复算：
  - 单拍占线上限：搜索首拍（reset + `0xF0` + 32 位 × 3 时隙）**`8.24 ms`**；搜索次拍（32 位 + CRC-8）**`6.72 ms`**；读建立（reset + 12 B）**`7.68 ms`**；读数据分片（`OW_READ_CHUNK = 16 B`）**`8.96 ms`**（最坏单拍占线 **`8.96 ms < 15 ms`**）。
  - 100 Hz 节拍下累计总耗时（总占线时间 / 拍数）：单芯 `94.32 ms` / `11` 拍 ≈ `110 ms`（CRC 重试 `173.68 ms` / `20` 拍 ≈ `200 ms`）；双芯（臂+手）`188.64 ms` / `22` 拍 ≈ `220 ms`（全重试 `347.36 ms` / `40` 拍 ≈ `400 ms`）；4 芯上限 `377.28 ms` / `44` 拍 ≈ `440 ms`（全重试 `694.72 ms` / `80` 拍 ≈ `800 ms`）。扫描期间 `poll_estop`、串口帧、舵机运动与看门狗每拍正常执行（见附录 B）。

### 4.6 标定区 0x60–0x7F

| 芯片偏移 | 长度 | 字段 | 说明（见 `ident.build_calib`、`parse_calib`；`core.cpp` 的 `identify`） |
|---|---|---|---|
| 0x60 | 4 | `load_scale` | 称重梁系数，float32，N/计数 |
| 0x64 | 4 | `load_offset` | 称重梁零点，int32，计数 |
| 0x68 | 10 | `zeros[5]` | 5 个 int16，各舵机零位（步，默认 2048）。头用前 2 个，臂用 5 个，夹爪用第 1 个 |
| 0x72 | 2 | `grip_torque_cap` | 夹爪力矩上限，uint16，单位 0.1 %；0 表示用固件默认值 150，只能比 150 低，不能放宽（见第 9 节） |
| 0x74–0x7D | 10 | 保留 | 写 0 |
| 0x7E | 2 | `crc16` | CRC-16/CCITT-FALSE，覆盖 0x60–0x7D，小端 |

CRC 不对时核心把标定当作“没标定”（`Calib.valid = false`，零位用默认 2048，`load_ok` 为假，`grip_cap` 为 0）。CRC 对时固件读 `load_scale`、`load_offset`、`zeros` 和 `grip_torque_cap`（存为 `Calib.grip_cap`），并算出 `Calib.load_ok`：`load_scale` 是有限数且不为 0。`load_ok` 为假时夹爪不能按力合拢；`grip_cap` 只能把夹爪力矩上限调得比固件默认值低（第 9 节）。

---

## 5. 口状态机与上电顺序

### 5.1 状态

| 内部状态 | 对外 `state` | 含义 |
|---|---|---|
| Empty | `empty` | 没有模块 |
| Detect | `powering` | DET 到位，消抖和识别中 |
| Power5 | `powering` | 5 V 已开，等 20 ms 后检查故障 |
| Power12 | `powering` | 12 V 已开，等 50 ms 后检查故障 |
| Ready | `ready` | 就绪，可读、可调用 |
| Fault | `fault` | 识别失败、口位不符、上级口没就绪或过流 |
| Unknown | `unknown` | 清单里没有此模块（`E_MANIFEST_MISSING`） |
| Mismatch | `mismatch` | 摘要与清单不一致（`E_MANIFEST_MISMATCH`） |

（见 `core.cpp` 的 `pstate_name`；`LIST_PORTS` 里的 `state` 字段取自它。）模拟器只有 `empty`、`ready`、`fault`、`unknown`、`mismatch` 五种，没有 `powering`（见 `rwc_h1a/sim/core_sim.py` 的 `Port.state`）。

### 5.2 上电顺序

```
 Empty ──DET 到位──> Detect ──消抖 50 ms──> 识别（第 4.4 节）
                        │                       │ 失败：Fault / Unknown / Mismatch（停在此态）
                        │                       v 通过
                        │                  开 5 V ──> Power5 ──等 20 ms，查 eFuse 故障──> 开 12 V ──> Power12
                        │                                                │ 故障：断电，Fault，事件 overcurrent
                        │                                 等 50 ms，查 eFuse 故障
                        │                                                v
                        │                                          attach_ready ──> Ready，事件 port_attached
                        └─ DET 释放：回 Empty
```

| 步骤 | 条件或动作 | 时间 | 出处 |
|---|---|---|---|
| 1 | DET 到位 | — | `port_fsm` |
| 2 | 消抖 | 50 ms | `port_fsm` 的 `Detect` 分支 |
| 3 | 识别（单线非阻塞分片读 ID、查清单、口位和上级口检查；每拍最多 1 口推进 1 步，完成后游标轮转） | 单拍占线 ≤ 8.96 ms；100 Hz 总计单芯 11 拍 ≈ 110 ms（重试 20 拍 ≈ 200 ms）、双芯 22 / 40 拍（220 / 400 ms）、超时 1500 ms（时序复算，未实测） | `ow_step`、`identify`、`tick` |
| 4 | 开 5 V | — | `power(p.id, true, false)` |
| 5 | 等 | ≥ 20 ms | `Power5` 分支 |
| 6 | 检查 eFuse 故障线；无故障开 12 V（腕口若为无源工具 `class == 0x06` 或 H 扩展 `v12_max_ma == 0` 则仅保持 5 V、不拉高 P4） | — | `fault()`、`wrist_needs_12v()` |
| 7 | 等 | ≥ 50 ms | `Power12` 分支 |
| 8 | 再查故障；无故障就等这个口的舵机都应答（舵机上电后要先启动；启动时间没有实测数据，最多等 1 s） | ≤ 1000 ms | `servos_awake`、`SERVO_BOOT_MS` |
| 8a | 进入就绪：初始化模块（见下） | — | `attach_ready` |
| 9 | 发事件 `port_attached` | — | `attach_ready` |

计时以核心的 100 Hz 节拍（10 ms）检查，所以实际等待是 10 ms 的整数倍，最长多出一拍。

`attach_ready` 对各模块的初始化（见 `core.cpp`）：

| 模块 | 动作 |
|---|---|
| 底盘 | 四个轮舵机写运行模式 = 1（轮式）；读 IMU 的 WHO_AM_I，是 0x6A、0x6C 或 0x69 则认为有 IMU，并写加速度控制寄存器 0x10 = 0x40；清零速度，刹住 |
| 臂 | 臂板 TCA9534：配置寄存器 0x03 写 0xEE，输出寄存器 0x01 写 0x00 |
| 夹爪 | NAU7802 分步上电（第 6.3.4 节）：上电这一步不等校准，校准在之后每拍分步做完；核实并设置舵机力矩上限（第 9.3 节）。NAU7802 上电失败时口仍为 `ready`，口的 `detail` 写“称重芯片没起来（NAU7802 初始化失败），只能按宽度夹” |
| 智能模块 | 写模块看门狗寄存器 0x07 = 50（500 ms） |
| 头、臂、夹爪 | 先读各舵机的实测位置，再把目标位置写成它，然后才上力，上力后再写一次目标（`servos_hold`）。任何一个读不到：口置 `fault`，不上力 |
| 全部 | 若系统处于保护停止，则不上力（`output` 为假） |

### 5.3 腕口的特殊处理

- 腕口的在位检测读父口臂板 TCA9534 的输入寄存器，P1 低 = 在位；父口不是 `ready` 时视为不在位。
- 腕口 5 V、12 V 通过写臂板 TCA9534 输出寄存器 0x01：bit0 = 5 V、bit4 = 12 V。当腕口已识别模块为无源工具（`class == 0x06`，如 `tool-t1`、`tool-g1`）或 H 扩展 `v12_max_ma == 0` 时，固件在首次上电（`Power5` → `Power12`）、急停复电（`rearm_ports`）与 `Core::power` 入口均保持 bit4（P4，12 V）断开，仅开启 bit0（P0，5 V）以供 `DS28E07` 与 `G1` 可选 USB 透传（硬件侧仍建议对 `B2` 12 V 焊盘做物理绝缘）。
- 腕口故障读 P3，低 = 故障；读不到按故障处理。

### 5.4 拔出、故障

| 事件 | 固件反应 | 出处 |
|---|---|---|
| 就绪或上电中 DET 释放 | 立即断电（5 V、12 V）；进行中的动作结束为 `aborted`，码 `E_NO_MODULE`，`reason` 为“模块被拔出”；清除该口的订阅；口原来是 `ready`、且清单声明了 `disconnected` 时，先发 `disconnected`（`source` = `core`，`severity` = `warning`，`data` = {`reason`}，`reason` 就是上述原因字符串）；口回到 `empty`；发 `port_detached`。上电中（还没 `ready`）拔出只发 `port_detached` | `detach` |
| 拔出的是臂 | 腕口一并处理：腕口动作结束为 `aborted`，`reason` 为“上级口断开”，腕口回到 `empty`。发出顺序：腕口的 `disconnected`（手已 `ready` 时，`reason` = 上级口断开）、腕口的 `port_detached`，然后才是臂自己的 `disconnected`、`port_detached`。臂的 ID 线和腕部模块同在臂上，手随臂一起离开 | `detach` |
| 就绪后 eFuse 故障 | 进行中的动作结束为 `aborted`，码 `E_OVERCURRENT`，`reason` 为“过流”；腕口一并拔出；断电；口为 `fault`，`detail` 为 `E_OVERCURRENT：eFuse 断开`；发 `overcurrent` | `port_fsm` 的 `Ready` 分支 |
| 上电过程中 eFuse 故障 | 断电；口为 `fault`，`detail` 为 `E_OVERCURRENT：上电时过流`；发 `overcurrent` | `port_fsm` 的 `Power5`、`Power12` 分支 |
| 故障、未知、不符的口 DET 释放 | 断电，回到 `empty`，发 `port_detached` | `port_fsm` |
| `PORT_CTRL reset` | 见第 7.14 节 | `h_port_ctrl` |

固件没有 v2 草案第 3.7 节的“拔出后 200 ms 内不接受新到位”和“带电期间每 50 ms 在 ID 线上做一次在位检查”，只靠 DET；固件也没有“上电前做电源预算”和“总线卡低时 9 个时钟恢复”。这些是否需要，待核心板原理图和首台测试决定。

---

## 6. 口内总线

### 6.1 舵机总线

#### 6.1.1 物理层

| 项目 | 值 | 出处 |
|---|---|---|
| 速率 | 1 Mbps，8N1，半双工 | `board_h1a.hpp` 的 `BUS_BAUD` |
| 总线数 | 两路 UART：A（UART1，TX 17、RX 18、DIR 16）接口 0 颈和 3 腰；B（UART2，TX 4、RX 5、DIR 6）接口 1 右肩和 2 左肩 | `BUS_UART` |
| 口选择 | 每口一组半双工缓冲器（74LVC1G125/126），`SEL` 脚高 = 该口接到总线；同一路 UART 上两个口，每次只接通要说话的那个 | `SEL = {15, 13, 14, 7}`；`hal_esp32.cpp` 的 `bus_txrx` |
| 方向 | DIR 接 UART 的 RTS，用 RS485 半双工模式，发送期间自动拉高 | `uart_setup` |
| 回声 | 缓冲器在发送期间关掉接收，所以认为没有回声；若首台读到回声，把 `BUS_ECHO` 改成 `true` | `hal_esp32.cpp`；附录 B |
| 切换口后等待 | 2 µs | `bus_txrx` |
| 应答超时参数 | 1500 µs（读、写寄存器均用此值；HAL 换算成整 tick） | `core.cpp` 的 `servo_write`、`servo_read` |

腕口的舵机和父口臂的舵机在同一段总线上（口 4 → 总线随口 1，口 5 → 总线随口 2）。写寄存器的应答不检查；舵机在不在、力矩还在不在、有没有走到位，都由运行中的轮询读数判断，出问题会报事件和错误码（第 9.4 节）。应答包里的状态字节（电压、角度、过热、过流、过载报警位）目前没有用。固件没有使用 STS 的 PING 指令。

#### 6.1.2 包格式

舵机协议是 STS 系列（ST3215、STS3250）总线舵机的串行协议（见 `firmware/h-core/src/sts.hpp`、`sts.cpp`）。多字节寄存器低字节在前。

指令包（核心 → 舵机）：

| 偏移 | 字段 | 说明 |
|---|---|---|
| 0 | 0xFF | 帧头 |
| 1 | 0xFF | 帧头 |
| 2 | `ID` | 舵机号；0xFE 为广播（用于同步写） |
| 3 | `LEN` | 参数个数 + 2 |
| 4 | `INSTR` | 指令 |
| 5… | `PARAM` | 参数 |
| 末 | `CHK` | `~(ID + LEN + INSTR + ΣPARAM) & 0xFF` |

应答包（舵机 → 核心）：`FF FF ID LEN ERR PARAM… CHK`，`ERR` 取代指令字节，校验算法相同。核心解析时要求头为 FF FF、`LEN` ≥ 2、总长够、校验对（`sts::parse_status`）。

| 指令 | 码 | 固件是否使用 |
|---|---|---|
| PING | 0x01 | 否 |
| READ | 0x02 | 是：参数 = 起始寄存器、字节数 |
| WRITE | 0x03 | 是：参数 = 起始寄存器、数据 |
| SYNC_READ | 0x82 | 否 |
| SYNC_WRITE | 0x83 | 是：`ID` = 0xFE，参数 = 起始寄存器、每个舵机的数据长度、然后每个舵机“号、数据”；无应答 |

#### 6.1.3 用到的寄存器

| 地址 | 名称 | 长度 | 区 | 固件用法 |
|---|---|---|---|---|
| 0x10 | `MAX_TORQUE` 最大力矩 | 2 | EEPROM | 夹爪：读；高于生效上限（默认 150，标定区可给更低的值）则解锁、写入、上锁、读回核对（第 9.3 节） |
| 0x21 | `MODE` 运行模式 | 1 | EEPROM 区 | 底盘上电后读；不为 1 时解锁、写 1（轮式模式）、上锁、读回核对，任一轮失败则口置 `fault`（不上力）；其余模块不写 |
| 0x28 | `TORQUE_ENABLE` 力矩使能 | 1 | SRAM | 写 1 上力、写 0 断力（急停、示教、拔出）；每次轮询都读回来：该上力却读到 0，说明舵机自己重启过（第 9.4 节） |
| 0x29 | `ACC` 加速度 | 1 | SRAM | 底盘 `halt` 时先同步写 `WHEEL_STOP_ACC = 73`、再写轮速 0（按 STS3215 手册 1 单位 = 100 steps/s² 假设，对应直行约 792 mm/s²，未实测），避免 0 = 无限制急刹 |
| 0x2A | `GOAL_POS` 目标位置 | 2 | SRAM | 同步写，关节和手每 10 ms 一次 |
| 0x2E | `GOAL_SPEED` 目标速度 | 2 | SRAM | 同步写，四个轮子（符号位见下） |
| 0x30 | `TORQUE_LIMIT` 力矩限制 | 2 | SRAM | 夹爪：写生效上限值（同上） |
| 0x37 | `LOCK` EEPROM 锁 | 1 | SRAM | 写 0 解锁、写 1 上锁（用于夹爪 0x10 与底盘轮舵机 0x21 写入） |
| 0x38 | `PRESENT_POS` 当前位置 | 2 | 只读 | 就绪前和恢复上力前逐关节读取（任一失败就不上力）；运行中每次从 0x28 起连读 24 字节到 0x3F：力矩使能（0x28）、位置（0x38）、速度（0x3A）、负载（0x3C）、电压（0x3E）、温度（0x3F）；用力矩使能、位置、负载、温度。比只读 8 字节每包多占总线约 160 µs（1 Mbps，计算值） |

`sts.hpp` 另外定义了 0x05 `ID`、0x09/0x0B 角度限位、0x1F `OFFSET`、0x2C `GOAL_TIME`、0x42 `MOVING`、0x45 `PRESENT_CURRENT` 的地址，固件没有读写它们。关节只写目标位置，不写加速度、目标速度和目标时间；关节的运动曲线由核心每 10 ms 一拍生成（最小加加速度曲线），舵机自身的速度和加速度设置是出厂默认值，未核对。

“EEPROM 写要先解锁”：写 EEPROM 区的寄存器（夹爪 0x10、底盘轮舵机 0x21）前，先把 0x37 写 0，写完再写 1 并读回核对。

#### 6.1.4 编码

| 项目 | 规则 | 出处 |
|---|---|---|
| 圈分辨率 | 4096 步/圈，中心 2048 | `sts::STEPS_PER_REV`、`CENTER` |
| 角度 → 步 | `步 = 零位 + round(符号 × 角度 × 4096 / 360)`；写入前钳到 0–4095 | `sts::deg_to_steps`、`core.cpp` 的 `servos_goal` |
| 步 → 角度 | `角度 = 符号 × (步 − 零位) × 360 / 4096` | `sts::steps_to_deg` |
| 零位 | 标定区 `zeros[k]`，没标定为 2048 | 第 4.6 节 |
| 符号 | 清单 `x_h.servos` 的 `sign`（头、夹爪、底盘）或 `sign_right`/`sign_left`（臂）；左边的口（2、5）用 `sign_left` | `core.cpp` 的 `joint_steps`、`left()` |
| 速度（目标速度）符号位 | bit15 为符号，其余为幅值 | `sts::enc_signed` |
| 负载 | bit10 为符号，其余为幅值，单位 0.1 % 输出占空比；读回后除以 10 得占空比 %，再乘系数换成“额定力矩的 %”：ST3215 乘 3（额定 0.98 N·m，堵转 2.94 N·m）；臂的肩 S1（STS3250）乘 3.12（额定 1.57 N·m 即 16 kg·cm 标称，堵转 4.9 N·m）。把满占空比当作堵转力矩，是近似，运动时读数偏大。清单里负载属性的范围是 −300～300（%）。额定和堵转取值取自代码注释，未实测 | `sts::dec_signed`、`readback` |
| 夹爪开口 → 舵机角 | `角度 = (56 − 开口) ÷ 20 × 180/π`（`mm_per_rad` = 20，两指各走 10 mm/rad）；开口 56 mm 为零位，合拢方向为正，行程约 160°（计算值） | `drive_gripper`、`servos_goal` |

#### 6.1.5 各模块的舵机

| 模块 | 舵机号 | 关节 | 型号 | 符号 |
|---|---|---|---|---|
| 头 | 7 | 偏航 yaw | ST3215 | +1 |
| 头 | 8 | 俯仰 pitch | ST3215 | +1 |
| 臂 | 1 | S1 肩俯仰 | STS3250 | 右 +1，左 −1 |
| 臂 | 2 | S2 肩侧摆 | ST3215 | 右 +1，左 +1 |
| 臂 | 3 | S3 肘 | ST3215 | 右 +1，左 −1 |
| 臂 | 4 | S4 腕俯仰 | ST3215 | 右 +1，左 −1 |
| 臂 | 5 | S5 腕转 | ST3215 | 右 +1，左 +1 |
| 夹爪 | 6 | 夹爪 | ST3215 | +1 |
| 底盘 | 11 | w1_fr 右前轮（φ = 45°） | ST3215，轮式模式 | −1 |
| 底盘 | 12 | w2_fl 左前轮（φ = 135°） | ST3215，轮式模式 | −1 |
| 底盘 | 13 | w3_rl 左后轮（φ = 225°） | ST3215，轮式模式 | −1 |
| 底盘 | 14 | w4_rr 右后轮（φ = 315°） | ST3215，轮式模式 | −1 |

（见 `manifests/*.json` 的 `x_h.servos`。）两只臂都用 1–5，因为它们在不同的总线段上（右肩口和左肩口各有 `SEL`）；夹爪的 6 在所在臂的段上。底盘轮子的 `sign` 清单写明“首台逐轮核对”，未实测。底盘轮速换算见 `core.cpp` 的 `servos_goal`（轮环半径 194 mm、轮半径 50 mm，对应清单 `kinematics`）。

### 6.2 总线与舵机号的关系

舵机号在各自的总线段内唯一即可。本机一路 UART 上挂两个口，核心用 `SEL` 把其中一个口接到总线，所以右臂和左臂可以都用 1–5。腕口的手（6）与所在臂同段，所以臂用 1–5、手用 6 不冲突。身份记录里的 `servo_mask`（第 4.3 节）声明模块占用的号，固件目前不用它检查冲突。

### 6.3 I²C

#### 6.3.1 拓扑

核心板主 I²C 总线：SDA 8、SCL 9，400 kHz，板上 2.2 kΩ 上拉（见 `board_h1a.hpp` 的 `I2C_HZ`）。主侧挂 TCA9546A（0x70，通道 0..3 对应口 0..3）、TCA9535（0x21）及可选电源板 INA219（0x45，经核心板 J2/W07 直连主总线）。模块侧不得使用 0x21、0x70。主总线器件不经多路开关，急停复位 TCA9546A 时仍可访问。

模块的 I²C 器件挂在各口的通道上；腕口的器件在臂板上，走父口（1、2）的通道（见 `hal_esp32.cpp` 的 `PARENT_CH`）。读写前核心先选通道，记住当前通道，不变则不重发（`HalEsp32::mux`）。读写超时 20 ms；读器件用“写寄存器地址再读”的格式。

#### 6.3.2 I²C 地址表

| 地址 | 器件 | 位置 | 通道 | 用途 |
|---|---|---|---|---|
| 0x20 | TCA9534 | 臂板 | 1 或 2（所在肩口） | 腕口使能、在位、示教键、过流（下表） |
| 0x21 | TCA9535 | 核心板，主总线 | —（不经多路开关） | 口电源使能、故障输入、灯环；**核心保留** |
| 0x2A | NAU7802 | 夹爪 | 随父口 1 或 2 | A 指称重梁，清单写 80 Hz |
| 0x30 | 感知主板（RP2040） | 底盘，`guard-board` | 3 | 测距、边沿检测、防撞圈，汇成一个 32 字节的寄存器块（第 9.7 节） |
| 0x40 | 智能模块 | 吸盘手 | 随父口 1 或 2 | v2 标准寄存器块（第 6.4 节） |
| 0x45 | INA219（可选） | 电源板，主总线（J2/W07） | —（不经多路开关） | 整机总线电压（4 mV/LSB）与总电流（R1 = 2 mΩ，±320 mV PGA，5 mA/LSB）；10 Hz 轮询，NACK 自动回退至核心板 ADC |
| 0x6A | IMU（6 轴，底盘板原理图选 ST LSM6DSLTR） | 底盘 | 3 | 倾角 |
| 0x70 | TCA9546A | 核心板，主总线 | — | 通道开关；**核心保留** |

固件读 IMU 的 0x0F（WHO_AM_I，接受 0x6A、0x6C、0x69），写 0x10、0x11（加速度 ±2 g、陀螺仪 ±250 °/s，都是 104 Hz），读三轴角速度和三轴加速度。倾角由两者合起来算（`guard.cpp` 的 `TiltFilter`）：平时跟加速度计，磕碰和刹车的瞬间靠陀螺仪，站着不动时顺便校零偏。底盘板原理图选的 LSM6DSLTR 的 WHO_AM_I 就是 0x6A，寄存器地址也对得上（按数据手册，未上板）；清单文字里还写着“型号未定”，改它会改变清单摘要和已写好的识别芯片，等下次改清单时一起改。

#### 6.3.3 臂板 TCA9534（0x20）各脚

寄存器：0x00 输入、0x01 输出、0x03 配置（1 = 输入）。就绪时写配置 0xEE（P0、P4 为输出，其余为输入）、输出 0x00。

| 脚 | 方向 | 定义（固件，见 `core.cpp` 的 `det`、`power`、`fault`、`drive`） | 清单 `x_h.i2c` 的写法 |
|---|---|---|---|
| P0 | 输出 | 腕口 5 V 使能 | 腕口 5 V 使能 |
| P1 | 输入 | 腕口 DET，低 = 在位 | 腕口在位 |
| P2 | 输入 | 示教键，低 = 按下；20 Hz 读 | 示教键 |
| P3 | 输入 | 腕口 eFuse 故障，低 = 故障 | 腕口过流 |
| P4 | 输出 | 腕口 12 V 使能 | 腕口 12 V 使能（加 100 kΩ 下拉确保上电复位断电） |
| P5–P7 | 输入 | 不用 | — |

P4 已与清单 `manifests/arm-h1a.json` 对齐为**腕口 12 V 使能**（`attach_ready` 写配置 0xEE 将 P0、P4 设为输出）；固件对 `passive_tool`（`class == 0x06`，如 `T1`/`G1`）及 `v12_max_ma == 0` 的腕口模块保持 P4 断开（`core.cpp` 的 `wrist_needs_12v`），硬件侧仍建议对 `B2` 12 V 焊盘做物理绝缘，且臂板原理图草案已为 P4 加 100 kΩ 下拉确保上电复位断电（见 [`hardware/humanoid-a/electronics/arm-board/`](../../../hardware/humanoid-a/electronics/arm-board/README.md) `R17`；KiCad 10+ 原理图草案，未运行 ERC，无 PCB/Gerber/PnP）。

#### 6.3.4 夹爪 NAU7802（0x2A）

上电分两段，都不卡主循环（见 `core.cpp` 的 `nau_init`、`nau_step`）。固件里的状态 `nau`：0 没起来、1 已上电等稳定、2 校准中、3 在转换。寄存器值按器件数据手册的上电流程写，未上板核对。

`nau_init`（口就绪时一次做完）：

| 步 | 寄存器 | 动作 | 作用 |
|---|---|---|---|
| 1 | 0x00（PU_CTRL） | 先写 0x01，再写 0x02 | 复位（RR），再解除复位并数字上电（PUD） |
| 2 | 0x00 | 读，最多 20 次，等 bit3（PUR）置位 | 等上电就绪；读 20 次仍没置位算失败 |
| 3 | 0x00 | 写 0x96 | 模拟上电（PUA）、用内部 LDO（AVDDS）、开始转换（CS），数字上电保持 |
| 4 | 0x01（CTRL1） | 写 0x2F | LDO 3.0 V（板上 3.3 V 供电，留压差），增益 128 |
| 5 | 0x02（CTRL2） | 写 0x30 | 采样率 80 次/秒 |
| 6 | 0x15 | 写 0x30 | 关斩波时钟（数据手册推荐） |
| 7 | 0x1C | 读出，bit7 置位后写回 | PGA_CAP_EN，通道 2 去耦电容 |

任何一次 I²C 读写失败（或第 2 步超时），`nau` = 0，口的 `detail` 写“称重芯片没起来（NAU7802 初始化失败），只能按宽度夹”。全部成功则 `nau` = 1，记下时刻。

`nau_step`（夹爪每拍调一次，10 ms）：

- `nau` = 1 且距上电 ≥ 20 ms：把 0x02 写成 0x34（80 次/秒加 CALS，发起内部偏移校准），`nau` = 2，重新记时；写失败则 `nau` = 0。
- `nau` = 2：读 0x02。CALS（bit2）已清零时，CAL_ERR（bit3）置位算失败（`nau` = 0），否则校准完成，`nau` = 3；CALS 还没清零且距发起校准已超过 1 s，也算失败；读不到同样算失败。
- 校准失败时口的 `detail` 写“称重芯片校准失败，只能按宽度夹”。失败后固件不重试，要拔插或 `PORT_CTRL reset` 才重新上电初始化。

读数：只有 `nau` = 3 且 `load_ok`（第 4.6 节）时才读 0x12 起 3 字节（24 位有符号 ADC 结果）；力 = (计数 − `load_offset`) × `load_scale`，小于 0 取 0（`drive_gripper`、`nau_read`）。不满足时不更新力读数。采样率已按 80 次/秒配置（清单也写 80 Hz），实际速率、增益 128 下的量程和稳定时间未实测。

### 6.4 智能模块寄存器

v2 草案第 5.3 节定义标准寄存器块（8 位地址，多字节小端，浮点为 IEEE-754 单精度）。固件对智能模块（目前是吸盘手）的使用如下。

#### 6.4.1 固件用到的寄存器

| 地址 | v2 名称 | 读写 | 固件用法 | 出处 |
|---|---|---|---|---|
| 0x03 | STATUS | 读 | 每 100 ms 读一次；bit4（0x10，EVT 有待读事件）为 1 时读 0x40 取事件序号（固件记录上次序号 `smart_last_ev` 去重，直到序号变化或 EVT 清零） | `drive_smart` |
| 0x05 | CONTROL | 写 | 写 0x02（STOP）：`halt`、`relax`、`stop` 动作时 | `halt`、`relax` |
| 0x07 | WDT_TIMEOUT | 写 | 就绪时写 50（单位 10 ms，即 500 ms） | `attach_ready` |
| 0x08 | HEARTBEAT | 写 | 每 100 ms 写 1，喂模块看门狗 | `drive_smart` |
| 0x20 | ACT_INDEX | 写 | 动作序号 = 清单该动作的 `index` | `begin` |
| 0x21 | ACT_SEQ | 写 | 调用流水号，每次动作加 1 | `begin` |
| 0x22–0x3D | ACT_ARGS | 写 | 最多 7 个参数，每个 float32，按清单参数顺序；固件取前 7 个 | `begin` |
| 0x3E | ACT_GO | 写 | 写 1 开始执行 | `begin` |
| 0x3F | ACT_STATE | 读 | 动作进行中每 100 ms 读：2 完成 → `done`；3 中止 → `aborted`（`reason` = module）；4 拒绝 → `failed`，码 `E_LIMIT`，`detail` = 模块拒绝 | `drive_smart` |
| 0x80 + 4k | PROP | 读 | 属性 k（按清单属性序号）的 float32；每 100 ms 读一轮，最多 8 个属性 | `drive_smart` |

动作的写入顺序：0x21 → 0x22 起的参数 → 0x20 → 0x3E。

#### 6.4.2 本机约定与 v2 草案的差别

| 项 | v2 草案 | 本机固件 |
|---|---|---|
| 0x40 | LIM_INDEX（写，上限序号） | 读作“事件序号”：EVT 置位时，值 = 该事件在清单 `events` 数组里的位置（0 起），不是清单里的 `index` 字段 |
| 0x10–0x1B | EVT_POP，每读弹出一条事件 | 不用；固件也没有 EVT_COUNT（0x0F）读取。固件在 `STATUS.EVT` 持续置位期间按 `smart_last_ev` 对连续相同序号去重，待模块清零 `STATUS.EVT` 后复位重新允许上报；V1 MCU 固件仍需在读后清 EVT 或在后续版本改用 `EVT_POP`（见第 10.3 节） |
| 0x41–0x45 | LIM_VALUE、LIM_COMMIT，核心在上电时把每个硬上限写进模块（R-C17） | 不写；上限只在核心一侧执行 |
| 0x00–0x02 | MAGIC、REGMAP_VER | 不读；没有检查 READY |
| 0x05 的 bit0 | OUTPUT_EN | 不写；动作靠 ACT_GO 触发 |
| PROP | 最多 32 个 | 最多 8 个 |

吸盘手清单 `manifests/hand-v1.json` 的 `safe_state` 已对齐固件，仅写 `0x05 = 0x02`（STOP）；当前 BOM 电磁阀为二位三通常态通大气，12 V 断电或急停时立即泄气（如需断电保压须改用单向阀+常闭泄气阀，未选用）。V1 控制板已有通过 KiCad 10.0.9 ERC（`0 errors, 0 warnings`、`0 TBD-PINOUT`）的原理图（见 [`hardware/humanoid-a/electronics/hand-v1-board/`](../../../hardware/humanoid-a/electronics/hand-v1-board/README.md)，无 PCB/Gerber/PnP），并已提供主机测试的最小 C++17 参考固件 [`firmware/hand-v1/`](../firmware/hand-v1/README.md)（仅主机仿真与 STM32G030 桩编译，未在真实 STM32G030 芯片上验证）。

---

## 7. 核心板 ↔ 上位机协议 2.1

### 7.1 链路

- 物理链路：核心板 ESP32-S3 的原生 USB 全速虚拟串口（CDC-ACM），直连树莓派；USB 产品名 `RWC H Core`，制造商字符串 `RealWorldClaw`，树莓派上 udev 规则生成 `/dev/rwc-core`，属 `dialout` 组，权限 0660（见 `deploy/99-rwc.rules`、`firmware/h-core/sdkconfig.defaults`）。
- 上位机把串口设为原始模式；波特率对 USB CDC 没有意义（见 `rwc_h1a/core_client.py` 的 `open_serial`）。
- 电脑上的模拟器和测试用 TCP（默认 127.0.0.1:7300）代替串口，帧格式相同。
- 核心的 `host_write` 在上位机没有打开串口（CDC 未连接）时丢弃要发的字节；堵塞超过 20 ms 丢弃剩下的半帧，上位机凭 CRC 丢弃它（见 `hal_esp32.cpp`）。

### 7.2 帧格式

COBS 解码后的一帧（见 `rwc_h1a/proto/frame.py` 的 `HDR`、`firmware/h-core/src/proto.hpp`）。多字节字段一律小端。

| 偏移 | 长度 | 字段 | 说明 |
|---|---|---|---|
| 0 | 1 | `ver` | 协议主版本，0x02（`PROTO_MAJOR`）。不是 0x02 的帧，核心回 `E_VERSION`（`detail` = 帧版本不对） |
| 1 | 1 | `type` | 消息类型（第 7.7 节） |
| 2 | 1 | `flags` | bit0 `F_ACK_REQ` 需要确认（0x01，定义了但没有使用）；bit1 `F_MORE` 后面还有分片（0x02，仅 Python 的 `fragments` 辅助函数使用，核心不使用）；bit2 `F_FINAL` 最终结果（0x04，`ACTION_DONE` 置位）；其余保留 |
| 3 | 2 | `seq` | 发送方流水号，各方向独立递增，16 位回绕 |
| 5 | 2 | `ref` | 本帧回应的对方 `seq`；没有则 0 |
| 7 | 2 | `len` | 载荷长度 |
| 9 | `len` | `payload` | MessagePack 编码的映射（`len` = 0 时按空映射处理） |
| 9 + `len` | 4 | `crc32` | CRC-32，覆盖第 0 字节到载荷末尾 |

- 头长 9 字节（`HDR_LEN`），尾 4 字节，解码后一帧最大 1024 字节（`MAX_FRAME`），所以载荷最大 1011 字节。超过时 Python 的 `to_bytes` 抛 `FrameError`，固件的 `frame_build` 返回 0 不发。对于 `LIST_PORTS`（`PORTS` 应答），若 6 口同时携带较长 `detail` 导致载荷超过 1011 字节，固件按有 `detail` 的口数均分剩余字节预算并按 UTF-8 字符边界截断（不切出半个码点；6 口全满含 16 字节 `model` 与 3 项 `safe_stop` 时单口上限 41 字节），单口/少量口报错时完整保留。
- 固件的 `seq` 从 1 起每发一帧加 1。上位机的 `seq` 在 1–65535 循环，不用 0（`ref` = 0 表示“不是应答”，拿 0 当请求号就认不出它的应答），也跳过还在等应答的号。应答的 `ref` 等于请求的 `seq`；事件、遥测的 `ref` 为 0。`ACTION_DONE` 的 `ref` 是对应 `INVOKE` 的 `seq`。
- 载荷里未知的映射键应忽略（固件只按名字取需要的键）。
- 完整的 `LIST_PORTS` 应答在模拟器默认六口满配时载荷为 605 字节（本文起草时用模拟器量得），未超过 1011 字节；固件最坏情形（六口全满且均带长 `detail`）已按上条均分预算截断至 `≤ 1006` 字节载荷（整帧 `≤ 1019` 字节）并在主机单元测试中验证（`test_units.cpp`），尚未在 ESP32-S3 真机上实测。

### 7.3 COBS 与分帧

- 每帧先按 COBS 编码，再以 0x00 结尾；0x00 不会出现在帧内，收端遇 0x00 即重新同步（`proto/cobs.py`、`proto.cpp` 的 `cobs_encode`/`cobs_decode`）。
- 编码：每块以长度码开头，非零字节 1–254 个；满 254 个字节（码 0xFF）后不隐含 0x00。解码：码 0 非法；块内出现 0x00 非法；码 < 0xFF 且后面还有数据时补一个 0x00。
- 最坏编码长度 = 解码长度 + ⌈解码长度 / 254⌉，加结尾 0x00。1024 字节的帧编码后最长 1030 字节（计算值）。固件接收缓冲 = `MAX_FRAME + MAX_FRAME/254 + 4` = 1032 字节，发送缓冲 `MAX_FRAME + MAX_FRAME/254 + 8`。
- 收端丢弃的情形，都只计数、不回应答（避免回环）：COBS 非法、缓冲溢出（丢到下一个 0x00）、长度不符、CRC 错、载荷无法解码、载荷不是映射。计数值在 `LIST_PORTS` 的 `core.frame_errors` 里。Python 的 `Deframer` 上限默认 4096 字节。
- 对应 v2 草案的 `E_FRAME`：这个码在固件里只作为名字存在，不会发出（第 7.8 节）。

### 7.4 CRC-32

与 zlib 的 `crc32` 相同：多项式 0x04C11DB7，反射（实现用 0xEDB88320），初值和结果异或均为 0xFFFFFFFF；以小端写在帧尾（见 `frame.py` 的 `zlib.crc32`、`proto.cpp` 的 `crc32`）。

### 7.5 MessagePack 规则

载荷是键为短字符串的映射。固件和上位机用同一个子集，逐字节一致（见 `rwc_h1a/proto/mpack.py`、`firmware/h-core/src/mpack.cpp`）。

| 项目 | 规则 |
|---|---|
| 支持的类型 | nil、bool、整数（含 uint64、int64）、浮点、字符串、二进制、数组、映射 |
| 整数编码 | 取最短的定长形式（fixint、uint8/16/32/64、int8/16/32/64） |
| 浮点 | **发送一律 float64（0xCB）**；接收 float32（0xCA）和 float64 都认 |
| 字符串 | 必须是合法 UTF-8（严格：拒绝过长编码、代理区、超过 U+10FFFF）；用 fixstr/str8/str16/str32 |
| 二进制 | bin8/16/32；用于 96 字节身份记录、8 字节摘要 |
| 嵌套深度 | ≤ 32，超过为错误 |
| 多余尾字节 | 载荷解码后不许有剩余字节，否则为错误 |
| 映射键 | Python 解码允许字符串或整数键，其余为错误；固件只按字符串键取值 |
| 不支持 | 扩展类型（ext）、保留码 0xC1，一律错误 |
| 固件节点上限 | 一帧载荷里的值（含容器本身）最多 192 个（`mp::Doc::CAP`），超过按格式错误丢弃；Python 无此限制，只受 1011 字节限制 |
| 无效载荷的处理 | 解码失败按 `E_FRAME` 处理：计数、不回 |

### 7.6 握手与版本协商

1. 上位机上电或重新连接后先发 `HELLO`：`versions`（支持的版本串列表）、`max_frame`、`host`（程序名、版本）。上位机发 `["2.1", "2.0"]`、1024（见 `core_client.py` 的 `_do_hello`、`frame.SUPPORTED_VERSIONS`）。固件只读 `versions`。
2. 核心从 `versions` 里选支持的最高版本：有 "2.1" 选 2.1，否则有 "2.0" 选 2.0；没有交集回 `ERROR`，码 `E_VERSION`，`detail` = `支持：2.1,2.0`。
3. 核心回 `HELLO_ACK`：

| 键 | 值 |
|---|---|
| `version` | 选定版本 |
| `fw` | 固件版本，固件为 `h-core-0.1.0`，模拟器为 `sim-0.1.0` |
| `board` | `RWC-H-CORE`（模拟器为 `RWC-H-CORE (sim)`） |
| `ports` | 6 |
| `caps` | `["h_bus", "smart_i2c", "subports", "stop_all"]` |
| `max_frame` | 1024 |
| `safe_stop` | 当前保护停止的原因列表（按字母序：`battery`、`estop`、`host_timeout`） |
| `t_us` | 核心时钟，微秒 |

4. `HELLO` 之前，核心只回应 `HELLO`；其他类型（包括 `PING`）一律回 `ERROR`，码 `E_VERSION`，`detail` = 先发 HELLO。这些帧仍算心跳（刷新最后收帧时刻）。
5. `HELLO` 到达时，核心清空所有订阅（上位机重订），清除 `host_timeout` 保护停止原因；若此时没有别的保护停止原因，各口恢复输出许可。上位机在 `HELLO_ACK` 之后收到的先攒着的事件按序补发。
6. `HELLO` 之后收到不认识的类型：`ERROR`，码 `E_UNSUPPORTED`，`detail` = `类型 0x..`。
7. 次版本只做不破坏旧版本的增加。2.1 比 2.0 多：`UNSUBSCRIBE`、`STOP_ALL`、子口（腕口）、`PORT_CTRL` 的 `resume` 和 `confirm`。

### 7.7 消息类型总表

方向：上 = 上位机，核 = 核心。“回复”列写正常情况下的回复类型；任何请求出错时回 `ERROR`（第 7.8 节）。

| 码 | 名称 | 方向 | 载荷字段 | 回复 | 固件 | 说明 |
|---|---|---|---|---|---|---|
| 0x01 | HELLO | 上→核 | `versions`、`max_frame`、`host` | HELLO_ACK | 是 | 第 7.6 节 |
| 0x02 | HELLO_ACK | 核→上 | 见第 7.6 节 | — | 是 | |
| 0x03 | PING | 上→核 | `t_host_us` | PONG | 是 | `HELLO` 前回 `ERROR`（`E_VERSION`，`detail` = 先发 HELLO），上位机据此重新握手；任何合法帧都算心跳 |
| 0x04 | PONG | 核→上 | `t_core_us`、`t_host_us`（回显） | — | 是 | 上位机用它估时间偏移和往返时间 |
| 0x10 | LIST_PORTS | 上→核 | 空 | PORTS | 是 | |
| 0x11 | PORTS | 核→上 | `ports[]`、`core{}`，见下 | — | 是 | |
| 0x12 | GET_IDENTITY | 上→核 | `port` | IDENTITY | 是 | 口没有有效记录回 `E_NO_MODULE` |
| 0x13 | IDENTITY | 核→上 | 固件：`port`、`raw`（96 字节）、`calib_valid`、`state`；模拟器：`port`、`raw`、`decoded` | — | 是 | 上位机缺 `decoded` 时自己用 `ident.parse_record` 解码 |
| 0x14 | PUT_MANIFEST | 上→核 | （v2 定义：清单分片） | MANIFEST_ACK | **否** | 固件和模拟器都回 `E_UNSUPPORTED`；清单靠编译进固件的离线副本 |
| 0x15 | MANIFEST_ACK | 核→上 | （v2 定义） | — | 否 | |
| 0x20 | READ | 上→核 | `port`、`props[]`（空 = 调用者可读的全部）、`caller` | READ_RESULT | 是 | 一次最多 32 个属性 |
| 0x21 | READ_RESULT | 核→上 | `port`、`values{}`、`t_us` | — | 是 | 读不到的值为 nil |
| 0x22 | INVOKE | 上→核 | `port`、`action`、`args{}`、`caller`、`call_id`、`deadline_ms`（可选） | INVOKE_ACK，随后 ACTION_DONE | 是 | 第 7.9 节 |
| 0x23 | INVOKE_ACK | 核→上 | `call_id`、`status`、`applied{}`、`code`、`detail` | — | 是 | |
| 0x24 | ACTION_DONE | 核→上 | `call_id`、`port`、`status`、`code`、`result{}`，`flags` 带 `F_FINAL` | — | 是 | |
| 0x25 | SUBSCRIBE | 上→核 | `port`、`props[]`（最多 32 个）、`rate_hz`、`caller` | SUB_ACK | 是 | v2 定义的 `events` 订阅未实现：事件无需订阅，一律推送 |
| 0x26 | SUB_ACK | 核→上 | `sub_id`、`rate_hz` | — | 是 | |
| 0x27 | UNSUBSCRIBE | 上→核 | `sub_id` | SUB_ACK（`rate_hz` = 0） | 是 | H 档补充 |
| 0x28 | STOP_ALL | 上→核 | `caller`（固件不读） | STOP_ALL（回复也用 0x28） | 是 | H 档补充；回复载荷 `stopped[]`、`code` |
| 0x30 | TELEMETRY | 核→上 | `sub_id`、`port`、`t_us`、`values{}` | — | 是 | |
| 0x31 | EVENT | 核→上 | `port`、`event`、`source`、`t_us`、`data{}`、`severity` | — | 是 | 第 7.11 节 |
| 0x40 | PORT_CTRL | 上→核 | `op`、`port`、`caller`、（`seconds`、`note`） | PORT_CTRL | 部分 | 只接受 `caller` = `human`；`op` 见第 7.14 节：`resume`、`confirm`、`set_host_timeout`、`reset`、`bench` |
| 0x50 | LIMITS_GET | 上→核 | `port` | LIMITS | 是 | |
| 0x51 | LIMITS | 核→上 | `port`、`limits[]` | — | 是 | 第 7.15 节 |
| 0x52 | LIMITS_LOWER | 上→核 | `port`、`limit`、`caller`、`max`、`min`、`restore` | LIMITS（按确认键后） | 是 | 第 7.15 节 |
| 0x60 | FW_BEGIN | 上→核 | （v2 定义） | — | **否** | 回 `E_UNSUPPORTED`；固件升级走核心板 J3 管理口（`CMakeLists.txt` 注释） |
| 0x61 | FW_DATA | 上→核 | （v2 定义） | — | 否 | |
| 0x62 | FW_END | 上→核 | （v2 定义） | — | 否 | |
| 0x7E | ERROR | 核→上 | `code`、`name`、`ref`、`detail` | — | 是 | `ref` 同时写在帧头 |

`PORTS` 的载荷：

| 键 | 说明 |
|---|---|
| `ports[]` | 每口一项：`port`、`kind`（`neck`/`shoulder`/`waist`/`wrist`）、`state`（第 5.1 节）、`detail`（有则返回）、`parent`（腕口有）；记录有效且口不在 `empty`/识别前时，再加 `model`、`vid`、`pid`、`serial`、`digest`（8 字节二进制） |
| `core.vbat` | 电池电压，V（电源板 INA219 `0x45` 在线时优先采用其总线电压，NACK 时自动回退至核心板 ADC） |
| `core.ibat_ma` | **可选**，整机总电流，mA（仅电源板 INA219 `0x45` 在线时返回，R1 = 2 mΩ → 5 mA/LSB，放电为正、充电为负；未接/NACK 时省略以保持向后兼容） |
| `core.estop` | 急停是否按下 |
| `core.safe_stop` | 保护停止原因列表 |
| `core.estop_fault` | **可选**，字符串。急停的两条路说法不一致，写着哪里不对；没有故障时不带这个键（第 9.5 节） |
| `core.bench_s` | **可选**，检修模式还剩几秒；没开时不带这个键 |
| `core.frame_errors` | 收到的坏帧计数 |

### 7.8 错误码总表

出现在 `ERROR` 帧的 `code`、`INVOKE_ACK` 和 `ACTION_DONE` 的 `code`。名称与含义见 `rwc_h1a/proto/frame.py` 的 `ERR_NAMES`、`firmware/h-core/src/proto.hpp` 的 `Err`（二者一致）。“固件产生”列写固件实际产生它的地方；“未产生”表示只有定义，固件和模拟器都没有发出的路径。

| 码 | 名称 | 含义 | 固件产生 |
|---|---|---|---|
| 0 | OK | 成功 | — |
| 1 | E_FRAME | COBS 或 CRC 错误，核心丢弃并计数，不回应答 | 未产生（只计数） |
| 2 | E_VERSION | 版本未协商或不支持 | 帧 `ver` 不是 2；`HELLO` 无共同版本；`HELLO` 前发了别的请求（包括 `PING`；失联超时清掉握手状态后也一样） |
| 3 | E_UNSUPPORTED | 未知消息类型或操作 | 未知类型；`PORT_CTRL` 未知 `op`；动作没有实现；PUT_MANIFEST、FW_* |
| 4 | E_PAYLOAD | 载荷缺字段或类型错 | `caller` 不是 agent/human；缺 `call_id`；`args` 不是映射；缺参数；参数类型错；非有限数；枚举值不在清单里 |
| 5 | E_NO_PORT | 口号不存在 | 口号越界或不是整数 |
| 6 | E_NO_MODULE | 口上没有模块，或动作执行中模块被拔出 | 口为 `empty`；拔出时的 `aborted`；`GET_IDENTITY` 没有记录；`reset` 没有记录 |
| 7 | E_NOT_READY | 口未就绪 | 口在上电、`fault`、`unknown`、`mismatch`（`detail` 带状态名）；夹爪“按力合拢”时标定没做好、称重芯片没起来/还在校准/运行中连续 3 次读失败、力矩上限没核实，以及力矩上限未核实时 `open` **合拢**（`open` 张开或保持仍允许）（先回 `INVOKE_ACK` 的 `accepted`，再由 `ACTION_DONE` 报 `failed`，`detail` 为中文原因，第 9.3 节） |
| 8 | E_UNKNOWN_ITEM | 清单中没有该属性、动作或事件 | 属性名、动作名、限值名不在清单里 |
| 9 | E_PERMISSION | 调用者类别不被允许 | 动作或属性的 `callers` 不含该调用者；`PORT_CTRL`、`LIMITS_LOWER` 的 `caller` 不是 `human`；限值不允许人工调整 |
| 10 | W_CLAMPED | 已执行，但参数被钳到上限（警告） | `INVOKE_ACK` 的 `code`，`status` = `clamped` |
| 11 | E_LIMIT | 参数超上限，拒绝 | 口过热锁定中拒绝 `agent` 的动作（第 9.4 节）；参数超出器件范围；超上限且清单 `on_exceed.arg` 为 `reject`；属性越限中止动作；`set_host_timeout` 的 `seconds` 不在 0.2–5；智能模块拒绝 |
| 12 | E_BUSY | 模块正在执行不可并行的动作 | 见第 7.9 节：当前七份清单里没有能触发它的动作 |
| 13 | E_TIMEOUT | 模块或动作超时 | 动作超过 `deadline`；上位机失联中止动作；规划走完却没到位（`failed`，第 9.4 节） |
| 14 | E_BUS | 总线故障 | 舵机失联或自己重启过：动作 `failed`，恢复前拒绝新动作（第 9.4 节）。I²C 故障不发这个码 |
| 15 | E_BUDGET | 电源预算不足 | 未产生 |
| 16 | E_OVERCURRENT | 过流 | 过流中止动作（`aborted`）；`detail` 字符串 |
| 17 | E_ID_INVALID | 身份校验失败 | 只出现在口的 `detail` 字符串里，不作为码发出 |
| 18 | E_MANIFEST_MISSING | 没有清单 | 只出现在口的 `detail` 字符串里 |
| 19 | E_MANIFEST_MISMATCH | 清单摘要不符 | 只出现在口的 `detail` 字符串里 |
| 20 | E_SAFE_STOP | 系统处于保护停止状态 | 保护停止中调用需要输出的动作；急停或电量低中止动作；`resume` 被拒（急停还按着、电量太低或采样异常、按确认键时急停/低电复发，或仍有 `host_timeout` 未解除） |
| 21 | E_CONFIRM | 需要核心板按键确认而未按 | 10 s 内没有按确认键（`detail` = 10 s 内没有按确认键），或待办被新的确认请求取代（`detail` = 被新的确认请求取代）；作为 `ERROR` 回给被等待的那条请求（第 7.16 节） |
| 22 | E_RESOURCE | AUX 所需外设不足；本机用于订阅满 | `SUBSCRIBE` 已有 16 个订阅 |
| 23 | E_INTERNAL | 核心内部错误 | 未产生 |
| 24 | E_BLOCKED | 碰到东西、被挡住，或前面没有地面，已经停下 | 底盘：开车前那个方向就走不了（`INVOKE_ACK`）、半路被挡住 3 s、踩空、防撞圈碰到、轮子转不动。手臂：动着时碰到东西。`detail` 写着哪边、还能往哪退（第 9.6 节）。H 档补充，v2 草案没有 |

### 7.9 调用流程

#### 7.9.1 INVOKE

请求：`port`、`action`、`args`（映射）、`caller`、`call_id`（字符串，非空；固件缓冲 32 字节，超过 31 字节被截断）、`deadline_ms`（可选）。

核心按下列顺序处理，第一处失败即回应（见 `core.cpp` 的 `h_invoke`、`check_invoke`）：

| 顺序 | 检查 | 失败回应 |
|---|---|---|
| 1 | `port` 是整数且在 0–5；口为 `ready` | `ERROR`：`E_NO_PORT`；口 `empty` 为 `E_NO_MODULE`；其他状态为 `E_NOT_READY`（`detail` = 状态名） |
| 2 | `caller` 是 `agent` 或 `human` | `ERROR`：`E_PAYLOAD` |
| 3 | `call_id` 是非空字符串 | `ERROR`：`E_PAYLOAD`（缺 call_id） |
| 4 | `action` 为 `stop` | 任何时候都可用，不查权限、不查保护停止：中止该口进行中的动作（`aborted`，码 0，`reason` = stop），模块保持原位上力；回 `INVOKE_ACK`（`accepted`）和 `ACTION_DONE`（`done`，只有 `call_id`、`status`、`code` 三键） |
| 5 | 清单里有该动作 | `INVOKE_ACK`：`rejected`，码 `E_UNKNOWN_ITEM`，`detail` = 没有动作 xxx |
| 6 | 调用者在该动作的 `callers` 里 | `INVOKE_ACK`：`rejected`，`E_PERMISSION` |
| 7 | 逐个参数按清单顺序检查（见下） | `INVOKE_ACK`：`rejected`，`E_PAYLOAD` 或 `E_LIMIT` |
| 8 | 保护停止中且该动作的 `preconditions` 含 `output_enabled` | `INVOKE_ACK`：`rejected`，`E_SAFE_STOP`，`detail` = `保护停止中：` 加原因（逗号分隔） |
| 8a | 该动作的 `preconditions` 含 `output_enabled`，而这个口有舵机失联（第 9.4 节） | `INVOKE_ACK`：`rejected`，`E_BUS`，`detail` 如“舵机 3（s3）没有应答” |
| 8b | 同上，而这个口过热锁定中，且 `caller` 是 `agent`（第 9.4 节；夹爪张开、吸盘 `release` 不拦） | `INVOKE_ACK`：`rejected`，`E_LIMIT`，`detail` 如“temp_s1 过热（72 °C），降到 60 °C 以下再动” |
| 9 | 动作要物理确认（`confirm: physical`） | 发事件 `confirm_requested`，等按键（第 7.16 节）。当前七份清单里没有动作要求它 |
| 10 | 口上有进行中的动作 | 它可被打断：旧动作先发 `ACTION_DONE`（`aborted`，码 0，`reason` = `superseded`），再继续；不可被打断：`INVOKE_ACK` `rejected`，`E_BUSY` |
| 11 | 接受 | 发 `INVOKE_ACK`（`accepted` 或 `clamped`），开始执行 |

第 7 步逐参数的规则（上位机 `rwc_h1a/manifest.py` 的 `check_invoke` 与固件逐条对应，顺序、码、取整方式一致）：

| 情形 | 结果 |
|---|---|
| 清单里的参数 `args` 里没有 | `E_PAYLOAD`，`detail` = 缺参数 xxx（`args` 里多出来的键忽略） |
| 数值参数不是数（布尔不算数） | `E_PAYLOAD` |
| 不是有限数（NaN、无穷） | `E_PAYLOAD` |
| 超出清单的器件范围 `range` | `E_LIMIT`，`detail` = `xxx=值 超出器件范围 [下限, 上限]` |
| 超出生效上限（清单硬上限，或人工调低后的值）且该上限的 `on_exceed.arg` = `clamp` | 钳到上限，记入钳制列表；整条调用结果为 `status` = `clamped`、`code` = 10（W_CLAMPED）、`detail` = `已钳到上限：参数名,…` |
| 超出生效上限且 `on_exceed.arg` = `reject` | `E_LIMIT`，`detail` = `xxx=值 超过上限 上限名` |
| 整数参数 | 四舍六入五成双取整（`nearbyint`，同 Python `round`） |
| 布尔参数不是布尔 | `E_PAYLOAD` |
| 枚举参数不在清单 `values` 里 | `E_PAYLOAD` |

#### 7.9.2 INVOKE_ACK

| 键 | 值 |
|---|---|
| `call_id` | 回显 |
| `status` | `accepted`、`clamped` 或 `rejected` |
| `applied` | 实际下发的参数（只含清单声明的参数；数值为 float64，整数为整数，枚举为字符串）；`rejected` 时为空映射 |
| `code` | 0；钳制时 10；拒绝时为错误码 |
| `detail` | 钳制或拒绝的说明；`E_BUSY` 和 `stop` 的应答没有该键 |

`status` = `rejected` 时没有后续 `ACTION_DONE`。上位机客户端遇到 `rejected` 会合成一个 `done` 结果（`core_client.py` 的 `invoke`）。

#### 7.9.3 ACTION_DONE

| 键 | 值 |
|---|---|
| `call_id` | 回显 |
| `port` | 口号（`stop` 动作的应答没有） |
| `status` | `done`、`aborted`、`failed` |
| `code` | 0 或错误码 |
| `result` | 动作结果（第 7.12 节）；`aborted`、`failed` 时为单键映射 |

`aborted` 的原因和码（见 `core.cpp` 的 `finish` 调用）：

| `reason` | `code` | 触发 |
|---|---|---|
| `stop` | 0 | `stop` 动作 |
| `stop_all` | 0 | `STOP_ALL` |
| `superseded` | 0 | 被新动作打断 |
| `reset` | 0 | `PORT_CTRL reset` |
| `teach` | 0 | 示教模式下按下示教键 |
| 事件名（如 `overheat`） | 0 | 清单事件的 `core_reaction` 为 `stop` 或 `power_off` |
| `module` | 0 | 智能模块报告中止 |
| `deadline` | `E_TIMEOUT` | 超过截止时间，随后停住 |
| `host_timeout` | `E_TIMEOUT` | 上位机失联 |
| `急停` | `E_SAFE_STOP` | 急停 |
| `battery` | `E_SAFE_STOP` | 电量过低 |
| `<属性名> 越限` | `E_LIMIT` | 带上限的属性越限 |
| `过流` | `E_OVERCURRENT` | eFuse 故障 |
| `模块被拔出`、`上级口断开`、`上级口复位` | `E_NO_MODULE` | 拔出、父口断开、父口复位 |

`failed` 的结果键为 `detail`：

| `code` | 触发 | `detail` |
|---|---|---|
| `E_NOT_READY` | 动作开始就失败：夹爪“按力合拢”条件不满足 | 中文原因（四句，见第 9.3 节） |
| `E_BUS` | 动作途中有舵机失联或自己重启过（第 9.4 节） | “舵机 3（s3）没有应答”“舵机 3（s3）重启过” |
| `E_TIMEOUT` | 规划走完 0.8 s 后，实测位置仍没到目标（第 9.4 节） | “s3 没到位：目标 60.0°，实际 20.0°”“夹爪没张开到位：目标 50.0 mm，实际 20.0 mm”“夹爪没合拢到位：目标 0.0 mm，实际 …” |
| `E_LIMIT` | 智能模块拒绝 | 模块拒绝 |
| 其他 | 没有原因文字的失败 | 错误名 |

#### 7.9.4 `deadline_ms` 与超时

动作的截止时间 = 清单 `timeout_ms` 与请求 `deadline_ms` 中较小者（`deadline_ms` 为 0 或缺省时用 `timeout_ms`），从动作开始起算。到时动作结束为 `aborted`，码 `E_TIMEOUT`，`reason` = deadline，并停住（`halt`）。上位机等 `ACTION_DONE` 的超时是 `timeout_ms` 加 2 s（`rwc_h1a/robot.py` 的 `_run`）。

#### 7.9.5 `E_BUSY`

只有当口上已有动作且该动作的清单 `interruptible` 为 `false` 时才回 `E_BUSY`。七份清单里 `interruptible` 为 `false` 的只有 `stop`，而 `stop` 在第 4 步就被特殊处理，不会成为“进行中的动作”。所以按现有清单，`E_BUSY` 不会发生；它是为以后的清单留的。

#### 7.9.6 各模块动作与上限

| 模块 | 动作 | 调用者 | 参数（范围；上限；超限时） | `timeout_ms` | 需输出许可 |
|---|---|---|---|---|---|
| 头 | `look` | agent、human | `yaw` ±90° 上限 yaw_range 钳制；`pitch` ±35° 上限 pitch_range 钳制；`speed` 5–180 °/s 上限 neck_speed_max（120）钳制 | 4000 | 是 |
| 头 | `relax` | human | 无 | 3000 | 否 |
| 臂 | `move_joints` | agent、human | `s1` −20..120、`s2` −70..5、`s3` 0..105、`s4` ±90、`s5` ±150（度，各有 `sN_range`，钳制）；`speed` 5–180 °/s 上限 joint_speed_max（90）钳制；`duration_ms` 0–20000，上限 duration_min（下限 200）钳制 | 22000 | 是 |
| 臂 | `teach_mode` | human | `on` 布尔 | 3000 | 否 |
| 底盘 | `move_relative` | agent、human | `dx`、`dy` ±1000 mm 上限 step_max **拒绝**；`dyaw` ±180° 上限 turn_max **拒绝**；`speed` 10–170 mm/s 上限 speed_max 钳制；`yaw_rate` 5–60 °/s 上限 yaw_rate_max 钳制 | 30000 | 是 |
| 底盘 | `set_velocity` | agent、human | `vx`、`vy` ±170 mm/s 上限 speed_max 钳制；`wz` ±60 °/s 上限 yaw_rate_max 钳制；`accel` 50–800 mm/s² 上限 accel_max 钳制；`ttl_ms` 50–500 上限 ttl_max 钳制 | 600 | 是 |
| 夹爪 | `open` | agent、human | `width` 0–56 mm 上限 width_range 钳制；`speed` 2–60 mm/s 上限 speed_max（40）钳制 | 3000 | 是 |
| 夹爪 | `close_to_force` | agent、human | `force` 0.5–40 N 上限 force_max（20）**拒绝**；`speed` 2–60 mm/s 上限 speed_max 钳制 | 5000 | 是 |
| 夹爪 | `set_fingertip_kit` | human | `kit` 枚举 hard/finray | 3000 | 否 |
| 吸盘手 | `grip` | agent、human | `target` −70000..−10000 Pa 上限 vacuum_min（−70000）钳制；`hold_s` 1–600 s 上限 pump_time_max（120）钳制 | 4000 | 是 |
| 吸盘手 | `release` | agent、human | 无 | 3000 | 是 |
| 全部有清单动作的模块 | `stop` | agent、human | 无 | 100 | 否 |
| 触控笔 | 无动作 | — | — | — | — |

（见 `manifests/*.json` 的 `actions`、`limits`。）`force_max` 的 `on_exceed` 是 `{arg: reject, property: stop}`：参数超过时拒绝，实测力超过时停。

**监测余量 `monitor_margin`**（上限的可选字段，单位同属性）：只用于属性监测，参数钳制和拒绝仍按 `min`/`max`。关节角的七个上限（臂 `s1_range`…`s5_range`、头 `yaw_range`、`pitch_range`）取 3°：动作可以把关节送到上限，读回的角度超过上限再加 3° 才算越限。原因是舵机读数 0.088° 一格，带载时还有 1–2° 的跟随误差；没有余量时，关节一走到上限就可能被自己的读数判成越限（触控笔点平放的屏幕时腕俯仰正好到 −90°，在电脑上复现过）。对应属性 `q_*`、`yaw`、`pitch` 的值域也各放宽 3°。其他上限没有余量。（`core.cpp` 的 `monitor`；`rwc_h1a/sim/core_sim.py` 的 `_monitor`；`tests/test_sim.py` 的 `test_joint_at_limit_is_not_a_fault`，模拟器和真固件都跑。）

### 7.10 读与订阅

**READ**：`props` 为空或缺省时返回该调用者可读的全部属性；指定的属性不在清单里回 `E_UNKNOWN_ITEM`，调用者无权回 `E_PERMISSION`。上位机用 `agent` 读。

**SUBSCRIBE**：

| 项 | 规则 |
|---|---|
| 数量 | 同时最多 16 个订阅（`MAX_SUBS`，核心和模拟器一致），满了回 `E_RESOURCE`，`detail` = 订阅满了（16 个） |
| 速率 | `rate_hz` 缺省 10；非有限数（`NaN`/`Inf`）直接回 `E_PAYLOAD`；其余钳到 0.5–50 Hz；核心按 100 Hz 节拍检查，周期 = ⌊1000/Hz⌋ ms，实际间隔是 10 ms 的整数倍；`SUB_ACK` 返回的是钳后的请求值，不是实际间隔 |
| 内容 | 每个订阅最多带 32 个属性：`props` 为空时取该调用者可读的全部（同样最多 32 个）；`props` 里列了超过 32 个时，多出的忽略。指定的属性名不在清单里回 `E_UNKNOWN_ITEM`，调用者无权回 `E_PERMISSION` |
| `sub_id` | 1–65535 的流水号，回绕时跳过 0 和在用的号 |
| 遥测 | 载荷 `sub_id`、`port`、`t_us`、`values{}`，每个订阅一帧；订阅的口不在 `ready` 时不发 |
| 取消 | `UNSUBSCRIBE` 总是回 `SUB_ACK`（`rate_hz` = 0），号不存在也一样 |
| 失效 | 口拔出时该口的订阅被清除；新 `HELLO` 清空所有订阅 |

上位机对每个就绪且有属性的口订一个 10 Hz 的 `agent` 订阅（`rwc_h1a/robot.py` 的 `_refresh_locked`），最多 6 个。固件发遥测的循环检查全部 16 个订阅槽（`core.cpp` 的 `tick` 末尾），16 个订阅都发遥测。

### 7.11 事件

事件载荷：`port`（系统级事件为 −1）、`event`、`source`（`core` 或 `module`）、`t_us`、`data{}`、`severity`（`info`、`warning`、`critical`）。

上位机还没握手时，核心把事件先存在队列里（最多 16 条，每条最多带 3 个数据项，字符串截断），握手后补发；队列满了丢最新的（握手后 `LIST_PORTS` 可补全状态）。

#### 7.11.1 系统事件（`source` = `core`）

| 事件 | 口 | `severity` | `data` | 触发 |
|---|---|---|---|---|
| `port_attached` | 该口 | `info` | `state`、`model` | 识别完成（成功时状态为 `ready`，失败时为 `fault`/`unknown`/`mismatch`） |
| `port_detached` | 该口 | `info` | — | 拔出，或父口断开 |
| `overcurrent` | 该口 | `critical` | — | eFuse 故障 |
| `host_timeout` | −1 | `critical` | `seconds` | 上位机失联超时 |
| `safe_stop` | −1 | `critical` | `cause`（`host_timeout`、`estop`、`rail_off`、`battery`）；电量低时另有 `vbat`。`rail_off` = 检测线说没按，12 V 却断了 | 进入保护停止 |
| `estop_pressed` | −1 | `critical` | — | 急停按下 |
| `estop_released` | −1 | `info` | `note` = 要人工 resume 才能恢复 | 急停释放 |
| `estop_fault` | −1 | `critical` | `why` | 急停的两条路说法不一致（第 9.5 节） |
| `battery_low` | −1 | `warning` | `vbat` | 电压连续 1 s 低于 10.8 V（回到 11.0 V 以上后才能再报） |
| `confirm_requested` | 目标口，或 −1 | `info` | `ref`（请求的 `seq`）、`note`：调低限值、设失联超时、要确认的动作写“请在 10 s 内按核心板确认键（背部电源键旁）”；`resume` 写“请在 10 s 内按背部确认键，确认恢复”；`confirm` 写请求里的 `note`，没给则“请在 10 s 内按背部确认键” | 有待确认的操作（第 7.16 节） |
| `confirm_long_press` | −1 | `info` | — | 确认键长按 3 s |
| `resumed` | −1 | `info` | — | `PORT_CTRL resume` 成功 |
| `servo_lost` | 该口 | `critical` | `servo`（总线舵机号）、`joint`（`yaw`、`pitch`、`s1`–`s5`、`w1`–`w4`、`grip`）、`cause`（`no_reply` 不应答；`reboot` 自己重启过、力矩没了）、`power_off`（这个口是否因此断了电） | 舵机失联（第 9.4 节） |
| `servo_back` | 该口 | `info` | `servo`、`joint` | 失联的舵机又连续应答了 10 次，又能接动作（没力的已按实测位置重新上力） |
| `disconnected` | 该口 | `warning` | `reason`（拔出的原因，如“模块被拔出”“上级口断开”“上级口复位”） | 口为 `ready` 且清单声明了该事件时，在口被清除前发出，先于 `port_detached`（第 5.4 节）。清单把 `reason`（字符串）声明为它的 `data` |

`severity` 由固件按事件名决定：`safe_stop`、`estop_pressed`、`estop_fault`、`host_timeout`、`overcurrent`、`servo_lost` 为 `critical`；`battery_low` 为 `warning`；其余 `info`（`core.cpp` 的 `sys_event`）。模拟器的规则相同，只是没有过流，不会发 `overcurrent`。

另有一类由核心监测属性越限而发的事件，`source` 也是 `core`、`severity` 为 `critical`，`data` 为 `property`、`value`、`limit`（其中 `limit` 按实际越界方向填写 `lo` 或 `hi`）：事件名按属性选——`grip_force` → `over_force`，`tilt` → `tilt_stop`，名字以 `temp` 开头 → `overheat`；若该模块清单没有声明这个事件名，则发通用的 `limit_exceeded`（索引 254；头、臂、底盘、夹爪、吸盘手的清单都声明了它，无源工具没有属性，没有）。（见 `core.cpp` 的 `monitor`。）这些事件的 `data` 与清单声明一致（`property`、`value`、`limit`）。

#### 7.11.2 各模块事件（清单声明）

| 模块 | 事件 | `index` | `source` | `severity` | `core_reaction` | `data`（清单声明） | 固件是否发出 |
|---|---|---|---|---|---|---|---|
| 头 | `overheat` | 0 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（颈部温度越 `neck_temp_max`，经属性监测） |
| 头 | `limit_exceeded` | 254 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（`yaw`、`pitch` 越 `yaw_range`、`pitch_range`） |
| 臂 | `teach_pressed` | 0 | module | `info` | `none` | — | 是（示教键按下） |
| 臂 | `teach_released` | 1 | module | `info` | `none` | — | 是 |
| 臂 | `overheat` | 2 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（经属性监测） |
| 臂 | `limit_exceeded` | 254 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（`q_s1`…`q_s5` 越各自的 `sN_range`） |
| 底盘 | `tilt_warning` | 0 | module | `warning` | `none` | `tilt` | 是（倾角 > 5° 发一次，≤ 4° 后才能再发；`data` 为 `tilt`） |
| 底盘 | `tilt_stop` | 1 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（经属性监测，倾角 > 6°） |
| 底盘 | `overheat` | 3 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（经属性监测） |
| 底盘 | `edge` | 4 | core | `critical` | `stop` | `why`（哪边、只能往哪退） | 是（开着车时行进方向踩空） |
| 底盘 | `bump` | 5 | core | `critical` | `stop` | `why` | 是（开着车时防撞圈碰到东西） |
| 底盘 | `guard_lost` | 6 | core | `critical` | `stop` | `why` | 是（开着车时感知系统 0.2 s 没有新数据，或自己报故障） |
| 底盘 | `base_blocked` | 7 | core | `critical` | `stop` | `why` | 是（开着车时轮子转不动，或手臂碰到东西） |
| 底盘 | `limit_exceeded` | 254 | core | `critical` | `stop` | `property`、`value`、`limit` | 清单声明；底盘带上限的属性只有温度和倾角，各有自己的事件，目前没有触发路径 |
| 夹爪 | `over_force` | 0 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（经属性监测，夹持力超过生效上限；立即松开 2 mm 卸力，若持续过力每 200 ms 再松 2 mm 至全开 56 mm 或力回落，不重复刷事件） |
| 夹爪 | `grasp_lost` | 1 | module | `warning` | `none` | `force` | 是（握住后力从 0.5 N 以上降到 0.5 N 及以下，`data` 为 `force`） |
| 夹爪 | `overheat` | 2 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（`temp` 越 `grip_temp_max`，经属性监测） |
| 夹爪 | `limit_exceeded` | 254 | core | `critical` | `stop` | `property`、`value`、`limit` | 清单声明；夹爪带上限的属性（`grip_force`、`temp`）各有自己的事件，目前没有触发路径 |
| 吸盘手 | `no_seal` | 0 | module | `warning` | `none` | — | 经模块寄存器 0x40 事件序号（序号 0）发出 |
| 吸盘手 | `seal_lost` | 1 | module | `warning` | `none` | `vacuum` | 经 0x40（序号 1） |
| 吸盘手 | `overheat` | 2 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（泵温 `temp` 越 `pump_temp_max`，经属性监测；模块自己不发这个事件） |
| 吸盘手 | `limit_exceeded` | 254 | core | `critical` | `stop` | `property`、`value`、`limit` | 是（`pump_current` 越 `pump_current_max`；该上限的反应是 `power_off`，核心会 `relax`、调用 `power(port, false, false)` 切断腕口 5 V/12 V 并置 `fault`，需拔插或 `PORT_CTRL reset` 恢复） |
| 全部七个模块 | `disconnected` | 255 | core | `warning` | `none` | `reason` | 是（核心代模块发，第 5.4 节） |

`core_reaction` 为 `stop` 时核心中止进行中的动作并 `halt`（保持力矩），为 `power_off` 时再 `relax`、切断该口 5 V/12 V（`power(port, false, false)`，若为主口先断开下挂腕口）并置 `fault`；`none` 不处理。清单没有声明的事件，核心不发（`mod_event`）。

### 7.12 各动作的 result 字段

`ACTION_DONE`（`status` = `done`）里的 `result`（见 `core.cpp` 的 `write_done_result` 和 `rwc_h1a/sim/modules.py`）：

| 模块、动作 | 固件 `result` | 模拟器 `result` |
|---|---|---|
| 头 `look` | `yaw`、`pitch`（度，到位后的实测角度） | 同 |
| 头 `relax`、臂 `relax` | 空映射 | 同 |
| 臂 `move_joints` | `q`：5 个 float64（度，到位后的实测角度） | 同 |
| 臂 `teach_mode` | `teach`：布尔 | 同 |
| 底盘 `move_relative` | `odom`：`[x, y, yaw]`（mm、mm、度） | 同 |
| 底盘 `set_velocity` | `reason` = `ttl`（时间到后停下） | 同 |
| 夹爪 `open` | `opening`：mm，实测。按宽度合拢时夹到东西也算 `done`，`opening` 就是夹住处的开口 | 同 |
| 夹爪 `close_to_force`，夹住 | `holding` = true、`opening`、`force` | 同 |
| 夹爪 `close_to_force`，合拢到底没夹到 | `holding` = false、`opening` = 0.0、`force`、`note` = 合拢到底，没夹到东西 | 同 |
| 夹爪 `set_fingertip_kit` | `kit`：`hard` 或 `finray` | 同 |
| 智能模块（吸盘手）全部动作 | 全部属性（最多 8 个）：`vacuum`、`holding`、`pump_on`、`temp`、`pump_current` | 动作各自不同：`grip` 成功为 `holding`、`vacuum`；`release` 为空；`grip` 2 s 没吸住为 `holding` = false、`note` |
| 任何动作的 `stop` 结束 | `ACTION_DONE` 只有 `call_id`、`status`、`code` | 同 |

夹爪合拢的过程：默认从当前开口以 `speed` 合拢；接触后（力 > 0.3 N）放慢到 3 mm/s；力达到目标 → `holding` = true；开口到 0 → 结束，`holding` = (力 > 0.5 N)（见 `drive_gripper`）。

### 7.13 心跳与上位机超时

| 项 | 值 | 出处 |
|---|---|---|
| 上位机发帧间隔 | 每 250 ms 发一次 `PING`（v2 要求至少每 500 ms 一帧） | `core_client.py` 的 `_keepalive` |
| `PING` 应答超时（上位机侧） | 1 s | `_keepalive` |
| 请求默认超时（上位机侧） | 2 s；`PORT_CTRL`、`LIMITS_LOWER` 用 12 s（要等人按确认键），其中 `resume`、`confirm` 用 13 s；`run` 默认 30 s | `core_client.py`、`robot.py` |
| 核心的失联超时 | 默认 1000 ms（`host_timeout_ms`） | `core.hpp` |
| 可设范围 | 0.2–5 s，用 `PORT_CTRL set_host_timeout`，**须按确认键**；agent 不可设（只接受 `caller` = `human`） | `h_port_ctrl` |
| 什么算心跳 | 收到任何通过 CRC 和解码检查的帧（不要求握手） | `on_frame` |

核心在握手后超过 `host_timeout_ms` 没有收到任何合法帧：对所有口进入保护停止，原因 `host_timeout`（保持力矩，不断电），动作结束为 `aborted`（码 `E_TIMEOUT`，`reason` = host_timeout）；然后把握手状态清掉，之后不再发任何帧（包括事件，事件先攒着）；发出（先攒着）`host_timeout` 和 `safe_stop` 事件。握手状态清掉后，所有请求（包括 `PING`）都回 `E_VERSION`（先发 HELLO）。

上位机收到 `E_VERSION` 的 `ERROR`，或收到这次握手之后发生的 `host_timeout` 事件（按 `t_us` 比较；断线期间攒下补发的不算），就在下一次保活时重新握手（重订订阅）。握手状态清掉后，保活的 `PING` 本身就会收到 `E_VERSION`，所以 `host_timeout` 事件丢了也能重新握手。重新握手后，握手前还没等到结果的动作一律按链路断开报错。

**断线重连（守护进程一侧）。** 链路断开（USB 拔掉、串口报错、对端关闭，或连续 3 次 `PING` 没回音）时，`core_client.py` 马上让所有在等的请求和动作报 `LinkDown`，作废缓存的状态，关掉旧串口，然后隔 0.5、1、2、4、5、5… 秒重新打开；打开后先 `HELLO`，再发一次 `STOP_ALL`（断线前的动作可能还在走，而调用方已经收到失败），再重新取模块表、重订订阅。守护进程启动时核心板没接也不退出，接口照常应答，后台一直试。这期间接口报 `E_LINK`（RWC-H1A-API-001）。

### 7.14 保护停止的原因与恢复

| 原因（`safe_stop` 列表里的名字） | 触发 | 核心反应 | 恢复 |
|---|---|---|---|
| `host_timeout` | 上位机失联超过 `host_timeout_ms` | 各口 `halt`（舵机保持当前位置，不断电；底盘刹住）；输出许可关；需要输出的动作被拒 | 新的 `HELLO` 即清除；不要求按键，也不走 `PORT_CTRL resume`（失联后握手状态已清，`resume` 会先收到 `E_VERSION`）。恢复后被中止的动作不自动继续 |
| `estop` | 急停按下、检测线断了（GPIO42 低），或 12 V 自己没了 0.2 s 以上。硬件已经直接切了 12 V，固件跟着置状态 | 各口 `relax`（断力：手臂自然下垂，底盘自由滑行）；动作 `aborted`，码 `E_SAFE_STOP`，`reason` = 急停；发 `estop_pressed`、`safe_stop` | 人把急停旋开（发 `estop_released`），再发 `PORT_CTRL resume`，并在 10 s 内按确认键。急停还按着时回 `E_SAFE_STOP`（`detail` = 急停还按着）；等按键的这 10 s 里又按了急停，也回这个。急停本身有故障（`estop_fault`）时也不许恢复，见第 9.5 节 |
| `battery` | 电池电压连续 1 s 低于 9.9 V；或连续 200 ms 低于 9.0 V，含曾见 `> 1.0 V` 有效读数后跌至 `≤ 1.0 V`（采样异常/断线）。电机起步的瞬间跌压、偶尔一次坏读数不触发 | 底盘停住，两臂慢慢垂到身侧（45 °/s，最多 8 s），然后各口 `relax`；低于 9.0 V 不等，直接断力。读数 `≤ 1.0 V` 例外：核心板和电机用同一块电池，板子还活着就说明是采样线断了，照样先收臂。动作 `aborted`，码 `E_SAFE_STOP`，`reason` = battery（采样跌零为 `battery_sensor`）；发 `safe_stop`（带 `vbat`） | 电压 ≥ 10.5 V（9.9 + 0.6）才许 `PORT_CTRL resume`，否则回 `E_SAFE_STOP`（`detail` = 电量太低或采样异常，先检查电源）；通过后还要在 10 s 内按确认键。开机起始终 `≤ 1.0 V` 视为无电池读数，不检查 |

- 电压连续 1 s 低于 10.8 V 先发一次 `battery_low`（警告），回到 11.0 V 以上才能再报。核心以 10 Hz（每 100 ms）轮询主 I²C 总线上的电源板 INA219（`0x45`，R1 = 2 mΩ，`0x00` 配 `0x399F`，读 `0x01` 分流电压 `5 mA/LSB` 与 `0x02` 总线电压 `4 mV/LSB`）；在线时以 INA219 总线电压作为 `vbat` 判据并上报可选 `core.ibat_ma`，未接或 NACK 时无缝回退至核心板 ADC：电池电压经 100 kΩ / 22 kΩ 分压后由 ADC 读，读数做简单低通（新值占 0.2）以免舵机电流尖峰误报（`hal_esp32.cpp` 的 `vbat` 与 `read_power_ina219`）。
- 保护停止期间，会动的动作被拒（`E_SAFE_STOP`）。不需要输出的动作仍可调用：`stop`、`relax`、`teach_mode`、`set_fingertip_kit`。
- `PORT_CTRL resume`（只接受 `human`，H 档补充，v2 草案没有）。放宽保护要人在现场，所以要按确认键（v2 第 8.6 节）：
  1. 先检查。核心先调一次 `Core::poll_estop`，把急停脚的当前电平读进来（否则刚松开急停、还没到下一个 10 ms 拍，会被当成还按着）：急停还按着，回 `E_SAFE_STOP`（`detail` = 急停还按着）；电压 `> 1.0 V` 且低于 10.5 V（`BATT_CUT` + 0.6 V），或曾见 `> 1.0 V` 后跌至 `≤ 1.0 V`，回 `E_SAFE_STOP`（`detail` = 电量太低或采样异常，先检查电源）。
  2. 通过后发事件 `confirm_requested`（`data.note` = 请在 10 s 内按背部确认键，确认恢复），等 10 s 内短按确认键。
  3. 按下时核心再调一次 `poll_estop` 并复查 `vbat`：急停仍按着或电压异常，回 `E_SAFE_STOP`；否则**仅清除 `estop` 与 `battery` 位**。若此时仍有其他保护停止（如 `host_timeout`），保持各口输出关闭且回 `E_SAFE_STOP`（待重新握手解除）；仅当全部保护位清零时，若此前处于硬件撤防态（`disarmed_`），`rearm_ports` 在 `EN_5V_MCU = 0` 下先发一次脉冲布防，再按口逐一错峰复电（每口 `5 V 开 → 等 20 ms → 查故障并恢复 TCA9534/IMU → 12 V 开 → 等 20 ms → 查故障，等舵机应答（≤ 1 s）、读实测位置，恢复 NAU7802/夹爪力矩上限/智能模块看门狗，按实测位置上力`，腕口遵循 `wrist_needs_12v` 使 `T1`/`G1` 保持 12 V 断开；6 口全载约 220–240 ms，避免四口同时上电浪涌冲击电源板 30 A 主保险），全部稳压完成后发事件 `resumed` 并回 `PORT_CTRL`（`op` = resume，`code` = 0）。若错峰复电中途再次触发急停或严重欠压，立即撤防清零全部口电源并向待决 `resume` 回 `E_SAFE_STOP`；复电进行中收到重复 `resume` 回 `E_BUSY`。
  4. 10 s 内没有按键：回 `E_CONFIRM`（`detail` = 10 s 内没有按确认键）。

  上位机超时引起的保护停止不是靠它清除的：重新发 `HELLO` 就清除 `host_timeout`。
- `PORT_CTRL confirm`（只接受 `human`，H 档补充）：`note`（字符串，固件缓冲区 124 字节，最多取 123 字节；截断时按 UTF-8 字符边界退，不留半个字。上位机最多发 40 个字）。核心发 `confirm_requested`（`data.note` = 请求里的 `note`，没给则“请在 10 s 内按背部确认键”）；10 s 内短按确认键，回 `PORT_CTRL`（`op` = confirm，`code` = 0），否则回 `E_CONFIRM`。不改变核心的任何状态。上位机在发操作员令牌之前用它请现场的人确认（`robot.py` 的 `physical_confirm`）。固件从请求里取字符串一律经 `mpack.cpp` 的 `Doc::copy_str`，截断都按字符边界（单元检查覆盖）。
- `PORT_CTRL reset`（只接受 `human`）：对一个有有效记录的口，结束进行中的动作（`reason` = reset），把它的腕口一并拔出，断电，回到 `empty`，下一拍重新识别、重新上电；回复 `op` = reset、`code` = 0、`state` = powering。没有有效记录回 `E_NO_MODULE`。
- `PORT_CTRL bench`（检修模式，只接受 `human`，H 档补充）：`seconds` 0–600，缺省 600。开着的时候感知系统不参与停车，底盘限速 60 mm/s，灯环黄色常亮；用来架起来试轮子，或传感器坏了要把机器人挪开。打开要在 10 s 内按确认键；`seconds` = 0 是关掉，不用按键。底盘拔出、`reset` 或到时间都自动关掉。底盘口没有就绪的 `base-h1a` 回 `E_NO_MODULE`。
- v2 草案还列了 `release_unknown`、`confirm_locked`、`set_priority` 三个 `op`，固件回 `E_UNSUPPORTED`。

### 7.15 限值读取与调低

**LIMITS_GET**（`port`）→ **LIMITS**：`limits[]`，每项 `id`、`max`、`min`（没有为 nil）、`source`（`manifest` 清单硬上限，或 `lowered` 人工调低值）、`human_adjustable`。

**LIMITS_LOWER**：只接受 `caller` = `human`；`limit` 必须是清单里 `human_adjustable` 为 true 的上限；`max`/`min` 只能在清单硬上限以内调低（高于硬上限的值取硬上限）；`restore` = true 为恢复清单值。**须在 10 s 内按核心板确认键**，按键后回 `LIMITS`（新的上限表）。不能调高到清单硬上限以上；协议里没有任何让 agent 改变上限的消息。

| 模块 | 人工可调的上限 | 人工不可调的上限 |
|---|---|---|
| 头 | `neck_speed_max`（120 °/s） | `yaw_range`、`pitch_range`、`neck_temp_max` |
| 臂 | `joint_speed_max`（90 °/s） | `s1_range`…`s5_range`、`arm_temp_max`、`duration_min` |
| 底盘 | `speed_max`（170 mm/s）、`yaw_rate_max`（60 °/s）、`accel_max`（800 mm/s²） | `step_max`、`turn_max`、`ttl_max`、`wheel_temp_max`、`tilt_max`（6°） |
| 夹爪 | `force_max`（20 N）、`speed_max`（40 mm/s） | `width_range`、`grip_temp_max`（70 °C） |
| 吸盘手 | `pump_time_max`（120 s） | `vacuum_min`、`pump_temp_max`（60 °C）、`pump_current_max`（900 mA） |
| 触控笔（T1） | — | — |
| 通用腕座（G1） | — | — |

- 人工调低在口拔出或 `reset` 重新就绪后清除（`attach_ready` 清 `low[]`）；核心重启也清除（不存盘）。
- 哪些要按确认键：`LIMITS_LOWER`、`PORT_CTRL set_host_timeout`、`PORT_CTRL resume`、`PORT_CTRL confirm`、`PORT_CTRL bench`（`seconds` > 0）、清单里标 `confirm: physical` 的动作（目前没有）。`reset` 不要求。

### 7.16 确认键

确认键接核心板 GPIO47（按下 = 低）。核心每 10 ms 检查：

| 操作 | 判定 | 结果 |
|---|---|---|
| 短按 | 按下后在 3 s 内松开，且此刻有未过期的待办 | 松开时执行待办：调低限值、设失联超时、启动要求确认的动作、恢复保护停止（`resume`）、或回复上位机的确认请求（`confirm`） |
| 长按 | 按住满 3000 ms | 发一次 `confirm_long_press` 事件；松开时不执行待办。上位机收到后开 120 s 配对窗口，并在面部屏上显示 6 位配对码（见 `rwc_h1a/robotd.py`、`rwc_h1a/auth.py`，细节见 RWC-H1A-NET-001） |
| 待办 | 同时只有一个（`pending_`，由 `arm_pending` 登记）；新的、需要按键的请求登记时，旧的立即收到 `E_CONFIRM`（`detail` = 被新的确认请求取代） | 登记时核心发 `confirm_requested` 事件；10 s 内没有按键，待办作废，请求收到 `E_CONFIRM`（`detail` = 10 s 内没有按确认键） |

待办有五种：

| 种类 | 来源 | 按键后 |
|---|---|---|
| 1 调低限值 | `LIMITS_LOWER` | 生效，回 `LIMITS` |
| 2 设失联超时 | `PORT_CTRL set_host_timeout` | 生效，回 `PORT_CTRL`（`op`、`code`、`seconds`） |
| 3 要确认的动作 | `INVOKE` 的动作标 `confirm: physical`（目前没有） | 此时才发 `INVOKE_ACK` 并开始执行 |
| 4 恢复保护停止 | `PORT_CTRL resume` | 见第 7.14 节 |
| 5 上位机请人确认 | `PORT_CTRL confirm` | 回 `PORT_CTRL`（`op` = confirm，`code` = 0），不改核心状态 |

灯环（第 11.1 节）的颜色随这些状态变化。上位机在收到 `confirm_requested` 时在面部屏上显示事件里的 `note`（没有则“请按背部确认键”）10 s（`robot.py`）。

---

## 8. 面部屏协议

面部屏是头里的一块独立控制板（ESP32-S3，ST7789 屏，原生 240×320，横装，逻辑分辨率 320×240，LVGL 显示），经颈口口内 USB 接树莓派，是一个独立的 USB 串口设备，和核心板协议无关（见 `firmware/head-display/src/face_proto.cpp`、`rwc_h1a/face.py`）。

### 8.1 链路与行格式

| 项 | 规定 |
|---|---|
| 设备 | `/dev/rwc-face`，USB 产品名 `RWC Face`（见 `deploy/99-rwc.rules`） |
| 编码 | UTF-8 文本，每条指令一行，以换行结尾；每条指令回一行 |
| 行长 | ≤ 1024 字节；超过的行整行丢弃，回 `{"err":"line too long"}` |
| 内容 | 一个 JSON 对象，最多 6 个字段，键名 ≤ 15 字节；嵌套的值跳过不解析（深度 ≤ 8） |
| 指令字段 | `cmd` 为指令名，其余为参数 |
| 回复 | 成功 `{"ok":true}`；失败 `{"err":"原因"}` |

上位机侧的 `FaceLink` 把串口设为原始模式，写一行后读一行；握手 `hello` 的读超时 0.5 s。上位机还保存当前表情，面部屏重连后重发（见 `face.py`）。

### 8.2 指令表

| `cmd` | 参数 | 作用 | 备注 |
|---|---|---|---|
| `hello` | 无 | 查询设备 | 回复见第 8.3 节 |
| `expr` | `name`：表情名 | 设表情 | 9 个：`neutral`、`happy`、`thinking`、`surprised`、`sad`、`listening`、`speaking`、`sleep`、`error`；其他回 `unknown expression` |
| `text` | `text`：字符串；`s`：显示秒数（缺省 5） | 显示一行文字 | 最多 64 个字符（按码点算）；缺 `text` 回 `text missing`；`s` 钳到 1–600 |
| `code` | `code`：4–8 位数字；`s`（缺省 120） | 显示配对码 | 非 4–8 位数字回 `code must be 4-8 digits`；`s` 钳到 1–600 |
| `qr` | `data`：字符串；`s`（缺省 120） | 显示二维码 | `data` 长度 1–256 字节，否则回 `qr data 1-256 bytes`；面部屏类型不带 `qr` 能力（F0、F2，或没设过类型）时拒收，回 `{"err":"no qr on this face (F0/F2 strip)"}`，计入协议错误数 |
| `clear` | 无 | 清除文字、配对码、二维码，回到表情 | |
| `bright` | `v`：0–1 的浮点 | 设背光 | 钳到 0.05–1；缺 `v` 回 `v missing` |
| `set_face` | `face`：`F0`–`F3` | 设面部类型并存入闪存 | 存在 NVS 命名空间 `rwc`、键 `face`；其他值回 `face must be F0-F3`；写失败回 `nvs write failed` |

### 8.3 回复与错误

`hello` 回复（固件 0.2.0）：`{"hello":"rwc-face","face":"F1","w":320,"h":240,"caps":["qr","text"],"safe":[8,18,304,176],"fw":"0.2.0"}`。

| 键 | 含义 |
|---|---|
| `hello` | 固定 `rwc-face` |
| `face` | 面部类型；没用 `set_face` 设过时该键省略 |
| `w`、`h` | 屏的逻辑尺寸：横装，宽 320、高 240（像素）；屏原生是竖的 240×320，横装后由控制器转过来 |
| `caps` | 能力：`text`；带 `qr` 表示显示二维码 |
| `safe` | 能看见的矩形 `[x, y, w, h]`（像素），内容都排在它里面 |
| `fw` | 固件版本 `0.2.0` |

`caps` 和 `safe` 随面部类型而定：

| 面部类型 | `caps` | `safe` |
|---|---|---|
| F0、F2、没设过 | `["text"]` | `[8,64,304,112]` |
| F1 | `["qr","text"]` | `[8,18,304,176]` |
| F3 | `["qr","text"]` | `[6,6,308,228]` |

| 错误字符串 | 出现条件 |
|---|---|
| `not utf-8` | 行不是合法 UTF-8 |
| `not a json object` | 行不是 JSON 对象 |
| `bad json` | JSON 语法错误 |
| `no cmd` | 没有 `cmd` 字段 |
| `unknown cmd` | `cmd` 不认识 |
| `line too long` | 超过 1024 字节 |
| `no qr on this face (F0/F2 strip)` | 面部类型不显示二维码时收到 `qr` |
| 第 8.2 节表里的各条 | 参数错 |

协议错误在设备内计数（`face_proto` 的错误计数），不会让设备停下。

### 8.4 面部类型

| 类型 | 名称 | 能力（`caps`） | 说明 |
|---|---|---|---|
| F0 | 标准面罩 | `text` | 只露中间一条（`safe` 高 112）；眼睛和表情；没有二维码。没设过类型时按 F0（默认类型，上位机仿真也用它） |
| F1 | 全屏面 | `text`、`qr` | 露 304×176 的窗口（上下斜 6°、左右斜 8° 以内整块看得见）；配对码和二维码可显示 |
| F2 | 隐私面 | `text`（面部带遮挡） | 带快门式遮挡；屏上只露中间一条，和 F0 同一排版，没有二维码 |
| F3 | 开放面 | `text`、`qr` | 没有面罩，整屏（四周留 6 像素） |

各类型的 `safe` 见第 8.3 节。`caps` 和 `safe` 的权威定义在固件 `firmware/head-display/src/face_proto.hpp`（`safe_area`、`shows_qr`）；上位机 `rwc_h1a/face.py` 的 `FACE_TYPES` 里 `caps` 只列 `text`、`qr`，顺序和固件的 `hello` 回复不同，只当集合用。类型的实物含义（面罩换装）由头部结构决定，本文不展开。

面部类型存在屏自己的闪存里（`set_face` 写入，断电保留）。上位机启动时先发 `hello`：`/etc/rwc/robot.json` 写了 `face_type`（命令行 `--face-type` 优先于它）且和屏里记的不同时，上位机发 `set_face` 改写屏里的，每次启动都如此；没有写 `face_type` 就用屏里记的；屏里也没设过就按 F0（见 `rwc_h1a/face.py` 的 `FaceLink._open`、`robotd.py`）。

### 8.5 屏、字库与显示参数

| 项 | 值 | 出处 |
|---|---|---|
| 屏 | 原生 240×320（竖），ST7789，SPI2 40 MHz；头里横装，控制器交换 XY 并镜像 X，逻辑分辨率 320×240，LVGL 直接按横屏画 | `firmware/head-display/board/main_face.cpp` |
| 颜色反转 | 开 | 同上 |
| 触摸 | CST328，本版不使用 | 同上 |
| 背光 | GPIO5，LEDC 脉宽调光 | `board/view_lvgl.cpp` |
| 字库 | 中文约 1000 个常用字；字库没有的字显示为方框 | `board/view_lvgl.cpp`；覆盖范围未实测 |
| 配对码和二维码到期 | 到时间自动清除 | `face_proto.cpp` |

面部屏的引脚见第 11.2 节。

排版规则（固件 0.2.0，由纯函数 `face::layout()` 算出，LVGL 照着摆；`firmware/head-display/src/face_proto.cpp`）：

- 所有显示的块都在 `safe` 矩形里，互不重叠。电脑上对 5 种面型号（含没设过）× 有无字 × 配对码 0/4/6/8 位 × 有无二维码，共 80 种组合逐一检查。
- 配对（屏上有配对码，或有二维码）时，眼睛让位，不画眼睛和表情动效。二维码只在 F1、F3 显示，放在左边，边长不超过 150 像素，检查要求不小于 100 像素。
- 配对码上方写“配对码”三个字，数字在其下。数字一位宽 31 像素，字距 4 像素，行高 52 像素（取偏大值）。放不下时拆成两行，每行 ⌈位数/2⌉ 位（6 位拆成 3 + 3）：有二维码时，右栏剩下的宽度不足 100 像素就拆；没有二维码时，一行的宽度超过可用宽度才拆。
- 最下面一行始终留给字：一行，太长就循环滚动；配对期间这一行是证书指纹，让人核对连上的是这台机器。
- 没有配对时：眼睛在上，字在下；只露一条的面（F0、F2、没设过）字只有一行，整屏面（F1、F3）字最多两行（换行）。
- 字区高度每行 22 像素，贴着 `safe` 底边（离底边 2 像素）。以上尺寸取自代码，字库实际字宽、屏上观感未实测。

### 8.6 上位机的使用

上位机在这些时机发面部屏指令（见 `rwc_h1a/robot.py`、`robotd.py`）：

| 时机 | 指令 |
|---|---|
| 启动 | `hello`；面部类型和配置不同时 `set_face`（第 8.4 节）；按保存的表情设 `expr` |
| 长按确认键后开配对窗口 | `code`（6 位配对码，120 s）；有二维码能力（F1、F3）时同时 `qr`（地址 `rwc://pair?…`，见 RWC-H1A-NET-001）；再发 `text`：证书指纹前 16 位（“指纹 …”），本机开发没有证书时为“本机开发：无证书”，120 s |
| 收到 `confirm_requested` | `text`：事件里的 `note`（没有则“请按背部确认键”），10 s |
| 保护停止、急停 | `expr` 设 `error`（具体对应以 `robot.py` 为准） |

---

## 9. 标定与夹爪力矩上限

### 9.1 标定区

标定区在夹爪（以及头、臂）的识别芯片 0x60–0x7F，格式见第 4.6 节。核心在口识别通过后读取；CRC 不对时视为没标定。

| 内容 | 用途 | 缺省 |
|---|---|---|
| `zeros[k]` | 舵机零位（步），公式见第 6.1.4 节 | 2048 |
| `load_scale`、`load_offset` | 夹爪称重梁换算：`力(N) = (计数 − load_offset) × load_scale` | 无。没标定、`load_scale` 为 0 或不是有限数时，夹爪不能按力合拢（第 9.3 节） |
| `grip_torque_cap` | 这只夹爪自己的力矩上限（0.1 %）；出厂用测力计标出来 | 0：用固件默认值 150。只能比 150 低，不能放宽（第 9.3 节） |

标定由出厂流程用 `ident.build_calib` 生成并写入。写入和读回的工具、称重的标定砝码操作流程：待定，由首台样机的测试流程决定。

固件里有两个标志（`Calib`，见 `core.hpp`、`core.cpp` 的 `identify`）：

- `valid`：CRC 通过。
- `load_ok`：`load_scale` 是有限数且不为 0。`valid` 为假时 `load_ok` 也为假。

“按力合拢”要 `valid` 和 `load_ok` 同时为真。`load_scale` 为 0 但 CRC 通过的数据，`valid` 为真、`load_ok` 为假，按力合拢被拒绝，不再出现“力恒为 0”的情形。

### 9.2 夹爪称重

夹爪 A 指上装一只称重梁，NAU7802（I²C 0x2A）读 24 位值。公式见 9.1。固件按 80 次/秒、增益 128 配置芯片，上电后做内部偏移校准（第 6.3.4 节）；力读数只在芯片在转换（校准通过）且 `load_ok` 时更新。实际采样速率和增益 128 下的量程未实测。

夹爪的力保护：

- 力上限：清单 `force_max` = 20 N；当指尖套件设为软指（`finray`，`p.kit == 1`）时，固件 `effective_limit` 自动将其生效上限压至 `8 N`（与 `hand-p1.json` `x_h.finray_force_max` 一致，且 `LIMITS_GET` 同步返回 `8.0`）。超过生效上限的 `close_to_force` 请求被拒绝（`E_LIMIT`）；人可在现场调低（第 7.15 节）。
- agent 的安全上限在上位机一侧另有限制：`rwc_h1a/safety.py` 的 `AGENT` 中夹爪力最大 15 N、默认 8 N、软指套（finray）8 N。
- 属性监测与称重失效：夹持力超过生效上限时，核心发 `over_force` 事件，中止动作，并把手指松开 2 mm 卸力（`core.cpp` 的 `monitor`）；软指状态下 `open` 合拢达到 `8 N` 亦提前中止（`E_LIMIT`）。运行中 NAU7802 连续 3 次读失败时，核心暂停合拢并置 `nau = 0`，若正在 `close_to_force` 则报 `failed`（`E_NOT_READY`）。

### 9.3 夹爪力矩上限

目的：不依赖软件的力限值，由舵机自己的力矩寄存器限制夹爪能给出的最大力。

| 项 | 值 | 出处 |
|---|---|---|
| 固件默认上限 `GRIP_TORQUE_CAP` | 150（单位 0.1 %，即 15.0 %） | `core.cpp` |
| 这只夹爪的上限 `grip_torque_cap` | 标定有效（CRC 对）且 0 < 值 < 150 时用它；其余情况（0、≥ 150、标定无效）用 150。只能调低，不能调高 | `cap_gripper` |
| 舵机堵转力矩 | 2.94 N·m（ST3215；寄存器的 100 % 假设对应此值） | 代码注释，设计取值 |
| 舵机额定力矩 | 0.98 N·m（ST3215） | 代码注释，设计取值 |
| 默认上限对应的力矩 | 150 × 0.1 % × 2.94 N·m ≈ 0.441 N·m | 计算值 |
| 机构 | 一个齿轮（模数 1、20 齿，节圆半径 10 mm）同时驱动两条齿条 | 设计 |
| 每指最大力（默认上限） | ≤ 0.441 ÷ (2 × 0.010) ≈ 22 N（效率取 1，不考虑摩擦） | 计算值 |
| 其他上限的每指最大力 | 与上限成正比：上限（0.1 %）× 0.001 × 2.94 ÷ (2 × 0.010)，单位 N | 计算值 |

这个 22 N 是上限，不是实测力；它略高于软件的 20 N（以压低对 2 kg 称重梁的过载风险），软件上限先起作用，力矩上限是软件失效时的最后一道。该数字假设寄存器的“100 %”对应 2.94 N·m（堵转）。舵机负载读数现在统一按“额定力矩的 %”报告（固件把读回的占空比乘 3，第 6.1.4 节），和模拟器 `RATED`（0.98 N·m）是同一个基数，原先写的“二者不一致”已不成立。剩下没核对的是寄存器 0x10 的 100 % 是否真的对应 2.94 N·m，要在首台上用测力计标定后才能确认（第 10.3 节、附录 B）。

写入步骤（`core.cpp` 的 `cap_gripper`，夹爪就绪时执行）：

1. 算生效上限 `lim`：标定有效且 0 < `grip_cap` < 150 取 `grip_cap`，否则取 150。
2. 读 0x10（`MAX_TORQUE`，EEPROM）。读不到则 `cap_ok` = false，结束。
3. 若读出值大于 `lim`：解锁（0x37 写 0），写 0x10 = `lim`，上锁（0x37 写 1），再读 0x10 核对；读不到或仍大于 `lim`，`cap_ok` = false，结束。读出值本来就不大于 `lim` 的，不改写 EEPROM。
4. 写 0x30（`TORQUE_LIMIT`，SRAM）= `lim`。
5. `cap_ok` = true。

只会往低调：`lim` 不会大于 150，EEPROM 里原来更低的值保持不动。

门控：`close_to_force` 开始时按顺序查下列条件，不满足就先回 `INVOKE_ACK`（`accepted`），再由 `ACTION_DONE` 报 `failed`，码 `E_NOT_READY`，`detail` 为下表的中文原因（`core.cpp` 的 `begin`）：

| 顺序 | 条件 | 不满足时的 `detail` |
|---|---|---|
| 1 | 标定有效（`valid`）且 `load_ok` | 称重梁没标定，不能按力合拢；可以用 open 按宽度夹 |
| 2 | 称重芯片在转换（`nau` = 3） | `nau` 为 1 或 2（上电后还在校准）：称重芯片还在校准，稍等再试；`nau` 为 0（没起来或校准失败）：称重芯片没起来，不能按力合拢 |
| 3 | `cap_ok` | 夹爪舵机力矩上限没核实，不能按力合拢 |

三个条件共四句原因。`open` **合拢**（目标宽度小于当前宽度）同样要求 `cap_ok` 为真，否则返回 `E_NOT_READY`（“夹爪舵机力矩上限没核实，不能合拢”）；`open` 张开（或保持）与 `set_fingertip_kit` 不受影响。仿真器没有这些门控（第 10 节）。

### 9.4 舵机失联、到位和过热锁定

目的：报“做完了”的动作要真的做完；舵机出了问题要停得住、说得清是哪一个；重新上力时手臂不能猛跳。上报的关节角、开口（`q_*`、`yaw`、`pitch`、`opening`）和动作结果都是舵机读回的实测值，不是发出去的目标；`dq_*` 是规划速度。

**轮询。** 每拍每个口问一个舵机，轮着来：手臂每个关节 50 ms 一次，头 20 ms，夹爪 10 ms，每个轮子 40 ms。

| 判断 | 条件 | 常量 |
|---|---|---|
| 失联 | 连续至少 5 次不应答，且离上次应答至少 200 ms（手臂约 0.25 s 发现） | `SERVO_MISS_MAX`、`SERVO_LOST_MS` |
| 自己重启过 | 有应答，但力矩使能读回 0，而核心让它上着力 | `readback` |
| 恢复 | 失联后连续应答 10 次 | `SERVO_BACK_N` |

| 情形 | 核心反应 |
|---|---|
| 舵机失联 | 这个口的动作结束为 `failed`、`E_BUS`；其余舵机停在原位；发 `servo_lost`；口的 `detail` 写哪个舵机；恢复之前，需要输出的动作一律拒绝（`E_BUS`，对 `human` 也一样） |
| 失联的是轮子，而且失联前后底盘还在走 | 除上面以外，切掉腰口的电（`fault`，`power_off` = true）。轮舵机断了通信会按最后收到的速度一直转，发停它也收不到。查好后用 `PORT_CTRL reset` 恢复。底盘停着时不切电：轮子刹着，只是拒绝移动 |
| 舵机自己重启过（多半是跌压） | 同“失联”，`cause` = `reboot`；马上按实测位置重新上力，不切电 |
| 舵机恢复 | 还有力的（只是线断了一会儿）接着用它自己的目标，夹着东西的手不松；没力的按实测位置重新上力（夹爪先重新核实力矩上限）。发 `servo_back`，又能接动作 |
| 急停后按确认键恢复时，某个舵机（含轮子）1 s 内不应答 | 只断这一个口的电并发 `servo_lost`（`power_off` = true），其余口照常恢复。断电期间手臂会垂下，不知道它在哪就不上力 |
| 低电停机后恢复时，某个舵机不应答 | 低电停机不断 12 V，所以不切电；这个口不许动，等它回来 |

**上力只有一种做法**（`servos_hold`：停住、恢复、示教松手、断线、舵机恢复都走它）。先问每个关节有没有力、在哪：有力的停在规划角；没力的从实测角接着保持；没应答的既不写目标也不上力。所以一条臂的 12 V 跌一下、五只舵机一起重启时，手臂停在垂下的地方，不会弹回原来的姿势。

**到位。** 规划曲线走完只说明目标都发出去了。头和臂：等每个关节都有新读数、且都在目标 5° 以内，才报 `done`；0.8 s 后还差得多，报 `failed`、`E_TIMEOUT`，写明差得最多的关节，并停在实测位置，不再顶着障碍物或人。半路就被挡住的，不等走完就停（`E_BLOCKED`，第 9.6 节）。夹爪：张开到离目标 3 mm 以内、合拢到底到 3 mm 以内（或夹着东西）算到位。被 `stop` 等停住以后也同样检查一次：顶着东西就松到实测位置，不发事件。

**过热锁定。** 属性越过温度上限时照旧停住并发 `overheat`。此后直到这个口的所有温度都降到上限以下 10 °C，核心拒绝 `agent` 的动作（`E_LIMIT`）；`human` 不受限（上位机的自动收臂用这个身份），夹爪张开、吸盘 `release` 也不受限，要让人能把东西取下来。

| 要在第一台样机上量了再改的值 | 现在 | 为什么要量 |
|---|---|---|
| `ARRIVE_TOL` 到位容差（头、臂） | 5° | 带载时舵机有静差，估计 1–2°，没有实测。静差若超过 5°，正常动作会被报成没到位，而且每停一次手臂就低一截 |
| `OPEN_TOL` 到位容差（夹爪） | 3 mm | 齿隙和指尖变形没有实测 |
| `ARRIVE_MS` 等到位的时间 | 0.8 s | 舵机跟随滞后没有实测 |
| `SERVO_BOOT_MS` 等舵机启动 | 1 s | 舵机启动时间没有数据 |

模拟器按同样的规则走，时间换成 0.25 s 判失联、0.5 s 判恢复。同一批用例（`tests/test_sim.py` 的 `TestServoFaults`）两边都跑；固件另有几条（`tests/test_firmware.py` 的 `FwHardware`）查上力前写的目标。固件的每条用例结束时都查一遍：没有一只舵机在上力的瞬间跳过 5° 以上。

### 9.5 急停：两条路互相核对

急停按钮有两组独立的常闭触点，按下时各切各的：

| 触点 | 切什么 | 固件从哪里看到 |
|---|---|---|
| 1 | 电源板的 Q3 关断整条 12 V 主路 | `RAIL12_OK`（TCA9535 P1.7）：高 = 有电 |
| 2 | `ESTOP_OK` 变低，核心板用硬件清掉四个口的锁存，每个口自己断电 | GPIO42：高 = 没按，低 = 按下 |

`ESTOP_OK` 高才算正常，所以断线、插头掉了、电源板没电都等于按下。固件每 10 ms 看一次，规则在 `core.cpp` 的 `poll_estop`：

| 情况 | 核心反应 |
|---|---|
| 检测线变低 | 立刻按急停处理（第 7.14 节） |
| 检测线说没按，12 V 却断了 0.2 s 以上（开机后见过 12 V 才算） | 也按急停处理，`safe_stop` 的 `cause` = `rail_off`，同时发 `estop_fault` |
| 按下 3 s 后 12 V 还在 | 发 `estop_fault`：“急停按下了，12 V 却没断”。3 s 是等电容放电（最坏约 1.2 s） |

`estop_fault` 期间 `resume` 回 `E_SAFE_STOP`，`detail` 写着哪里不对。清除办法只有一个：查好以后完整地按一次、旋开一次，两条路都断开过、又都接通。重启核心板也会清掉记录，但毛病还在的话，下一次按急停会再报出来。

这套核对发现不了的情况、单个零件坏掉的后果，见电源板设计说明的单点故障表。

### 9.6 底盘停车规则和“碰到东西”

规则在 `firmware/h-core/src/guard.cpp`，上位机的 `rwc_h1a/guard.py` 是同一套（同一批用例两边都跑）。每 10 ms 算一次当前方向最多能走多快。

**感知系统的状态**（底盘属性 `guard`）：

| 状态 | 什么时候 | 车速上限（按走得最快的那只轮子算） |
|---|---|---|
| `ok` | 都正常 | 120 mm/s |
| `limited` | 测距不能用或没装，边沿和防撞圈正常 | 100 mm/s |
| `none` | 识别芯片说没装感知系统 | 60 mm/s |
| `starting` | 上电后 6 s 内还没好（通常约 3 s） | 不许开，`E_NOT_READY` |
| `fault` | 0.2 s 没有新数据，或感知主板自己报故障 | 不许开，`E_NOT_READY`；开着车时停下并发 `guard_lost` |

检修模式开着时，按“没装”处理。

**三道规则，从硬到软：**

1. 踩空或防撞圈碰到：立刻停（`edge` 或 `bump` 事件，`E_BLOCKED`）。之后只许往反方向退，最快 60 mm/s，不许转；一个轮舱报警时，退的方向和正反方向差 45° 以内都行，相邻两个轮舱报警时要在 16° 以内。对角的轮舱都报警，或八只边沿传感器全报（被抬起来了），哪边都不许动。
2. 测距：离停车点还剩多少毫米，速度就不超过每秒多少毫米。停车点在障碍物前 30 mm。`agent` 在停车点停住；`human` 可以用不超过 30 mm/s 的速度贴上去，但只限防撞圈碰得到的东西。
3. 转动同理：离停车点还剩多少度，转速就不超过每秒多少度，停车点留 3°。

被挡住时先原地等：3 s 内让开了就接着走，没让开就结束，`failed`、`E_BLOCKED`。减速和停车按 560 mm/s² 刹（往哪个方向开都做得到），不按动作给的加速度。

120 mm/s 是这样定的：黑的、透明的东西测距看不见，全速碰上时，也要在防撞圈 25 mm 的行程里停住。清单里的 `speed_max`（170 mm/s）是模块的绝对上限，这里再往下压。

**轮子转不动**：轮缘的实测速度比指令慢了 20 mm/s 以上、持续 0.3 s，停下并发 `base_blocked`。

**手臂碰到东西**：动着时，实测角度落后规划超过 8° + 0.2 s × 角速度；停着而底盘在开时，被顶偏超过 6°。整条臂停在实测位置，不再顶着；动作结束为 `failed`、`E_BLOCKED`；底盘正在开就一起停（`base_blocked`）。

这些数都是算出来的，没有在实物上量过。推导见 [RWC-H1A-SENSE-001](../../../hardware/humanoid-a/docs/RWC-H1A-SENSE-001_避障与安全停机设计.md)。

### 9.7 感知系统的寄存器块（0x30）

感知主板是腰口 I²C 总线上的从机，核心每 20 ms 从 0x00 一次读 32 字节；读开始时主板锁存一份快照，读到的一定是同一轮的数据。多字节都是小端。

| 偏移 | 名称 | 含义 |
|---|---|---|
| 0x00 | ID | 0x47 |
| 0x01 | VER | 1 |
| 0x02 | STATUS | 位 0 READY、位 1 EDGE_OK、位 2 BUMP_OK、位 3 RANGE_OK、位 4 RANGE_FITTED（装了测距）、位 7 FAULT（0x03 不为 0；只供查看，核心按位 0–4 决定停不停）|
| 0x03 | FAULT | 0 没有；1–8 第几只边沿传感器；9–12 第几段防撞圈；17–28 第几只测距传感器 |
| 0x04 | SEQ | 每算完一轮加 1。不变就是旧数据 |
| 0x05 | EDGE | 每位一只边沿传感器，1 = 下面没有地。位 0 起逆时针：右前轮舱的右、左，左前的右、左，左后，右后 |
| 0x06 | BUMP | 位 0 右前、位 1 左前、位 2 左后、位 3 右后；1 = 碰到或断线 |
| 0x07 | — | 保留，0 |
| 0x08–0x17 | FREE[16] | 沿 k × 22.5° 方向（0 = 右，逆时针）整台机器人还能平移多远，4 mm 一格；255 = 1 m 内没有东西 |
| 0x18、0x19 | FREE_CCW、FREE_CW | 还能左转、右转多少度；255 = 没有东西 |
| 0x1A–0x1B | HARD | 每位一个方向：1 = 那个东西防撞圈碰不到（高处的桌沿之类） |
| 0x1C | NEAR | 最近的东西有多远，4 mm 一格。核心现在不用 |
| 0x1D | — | 保留，0 |
| 0x1E–0x1F | CRC | CRC-16/CCITT-FALSE，算 0x00–0x1D |
| 0x20 | MASK（可写） | 位 0 右臂抬起、位 1 左臂抬起：忽略那只手臂自己挡住的区域。固件现在不写，留给手臂会挡住测距的姿势 |

编号、版本或 CRC 不对的一次读数直接丢掉；连续 0.2 s 没有新的就当故障。感知主板自己的程序还没有写，固件和模拟器现在用的是按这张表造出来的数据。

---

## 10. 固件与模拟器的已知差别，以及未决疑点

### 10.1 固件与模拟器的差别

第一行是最需要注意的一项。已经对齐的部分（拔出臂时手随臂离开、腕口先报 `disconnected` 和 `port_detached`，`HELLO` 前的 `PING`、`resume` 和 `confirm` 的按键确认、`E_CONFIRM`、`disconnected` 事件、电池和急停的保护逻辑、`limit_exceeded`）不再列出。

| 项 | 固件（`firmware/h-core`） | 模拟器（`rwc_h1a/sim`） |
|---|---|---|
| `IDENTITY` 应答 | `port`、`raw`、`calib_valid`、`state` | `port`、`raw`、`decoded` |
| 口状态和过流 | 有 `powering`；有过流（`overcurrent` 事件、`E_OVERCURRENT`） | 没有 `powering`，也没有过流，不会发 `overcurrent` |
| 急停和电压的来源 | 每拍从硬件读（`poll_estop`），处理 `resume` 和按下确认键之前各再读一次；开机起始终 `≤ 1.0 V` 当作没有读数，曾见 `> 1.0 V` 后跌至 `≤ 1.0 V` 触发 `battery` 保护停止 | 测试程序直接设置（`set_estop`、`set_vbat`），没有“读脚”这一步；阈值和 `resume` 的检查与固件一致 |
| 舵机启动 | 上电、恢复时等舵机应答，最多 1 s | 舵机一上电就应答 |
| 夹爪默认开口 | 56 mm | 30 mm |
| 夹爪标定与按力合拢 | 读标定区（`load_ok`、`grip_torque_cap`）；NAU7802 分步上电校准；按力合拢要标定、称重芯片在转换、力矩上限核实三道门，不满足 `failed`、`E_NOT_READY`，`detail` 为中文原因 | 没有标定区、NAU7802 和舵机力矩上限的概念，也没有这些门控 |
| 舵机负载读数 | 读回占空比乘 3（臂 S1 乘 3.12），换成额定力矩的 % | 直接由模型转矩除以额定转矩（`RATED`：S1 为 1.57，其余 0.98 N·m）；两边都是“额定的 %”，数值各自是近似 |
| 订阅的权限和个数 | 指定的 `props` 逐个查调用者权限（无权回 `E_PERMISSION`）；每个订阅最多 32 个属性 | 只查属性名在不在清单里，不查调用者权限，不限个数 |
| `PORT_CTRL confirm` 的 `note` | 最多取 123 字节，按 UTF-8 字符边界截断 | 最多取 40 个字符（上位机本来就只发 40 个字，两边结果相同） |
| 智能模块 `ACTION_DONE.result` | 全部属性 | 各动作自己的字段 |
| 吸盘手 `grip` 没吸住 | 模块拒绝时 `failed`，码 `E_LIMIT` | `failed`，码 0；2 s 没吸住则 `done`、`holding` = false |
| `PORT_CTRL reset` 应答 `state` | `powering`；同时把腕口拔出 | 当前实际状态 |
| `LIST_PORTS` 的 `detail` 截断 | 95 字节 | 60 字节 |
| 事件队列 | 握手前 16 条，每条最多 3 个数据项 | 容量和裁剪规则不同 |
| `sub_id` | 16 位流水号，回绕跳过 0 | 实现不同 |
| 属性读 | 智能模块最多 8 个 | 无此限制 |

### 10.2 协议里有定义但固件不实现

- `PUT_MANIFEST`、`MANIFEST_ACK`、`FW_BEGIN`、`FW_DATA`、`FW_END`：回 `E_UNSUPPORTED`。
- `PORT_CTRL` 的 `release_unknown`、`confirm_locked`、`set_priority`。
- 事件订阅（`SUBSCRIBE` 的 `events`）、`port_fault`、`budget_changed` 事件、`HELLO_ACK` 里的限值摘要。
- 电源预算检查（`E_BUDGET`）、I²C 总线卡死恢复、内部错误（`E_INTERNAL`）。
- 20 ms 消抖（固件用 50 ms）、拔出后 200 ms 的再接入等待、带电期间每 50 ms 的在位复查。

### 10.3 疑点（代码阅读所得，未在板上验证）

下表每条都给出出处。修不修、怎么修由首台测试和相应负责人定，本文只记录。

| # | 疑点 | 出处 |
|---|---|---|
| 1 | **已修（2026-12-14）**：`PORT_CTRL confirm` 的 `note` 原来缓冲区 48 字节、按字节截断，长中文提示会被切出半个字，上位机严格解码时整帧丢掉、收不到 `confirm_requested`。现在 `Doc::copy_str` 截断时按 UTF-8 字符边界退，`note` 缓冲区加到 124 字节（够 40 个汉字） | `mpack.cpp` 的 `Doc::copy_str`；`core.cpp` 的 `h_port_ctrl`；`test_units.cpp` 的 `test_mpack` |
| 2 | **已修（2026-12-14）**：六个模块清单的 `disconnected` 都声明了 `data` = `reason`；吸盘手 `overheat` 改为 `source` = core、`data` 为 `property`、`value`、`limit`（只由核心属性监测发出，模块自己不发） | `manifests/build_manifests.py` |
| 3 | **已修（2026-12-14）**：`grasp_lost` 的清单说明改成和固件一致：握住后夹持力从 0.5 N 以上掉到 0.5 N 及以下 | `manifests/hand-p1.json`；`core.cpp` 的 `drive_gripper` |
| 4 | **已对齐（2026-12-17）**：臂板 TCA9534 的 P4 已在 `manifests/arm-h1a.json` 与固件统一为**腕口 12 V 使能**（`attach_ready` 写配置 0xEE，`power` 写输出 bit4）；臂板原理图需加 100 kΩ 下拉确保上电复位断电，待原理图定稿核对 | `manifests/arm-h1a.json` 的 `x_h.i2c`；`core.cpp` 的 `power`、`attach_ready` |
| 5 | USB 上电顺序：设计说明是 5 V、12 V、USB；本板 USB 随 5 V 先通，`usb()` 是空操作。`power` 里 `usb(port, on5 && on12)` 的调用没有作用。USB 早于 12 V 接通是否影响头里 USB 设备上电，未实测 | `hardware/_archive/legacy-2026-12/humanoid-v1/design-notes.md` 第 3.3 节；`board/board_h1a.hpp`、`hal_esp32.cpp` |
| 6 | 智能模块寄存器用法与 v2 草案不同：0x40 读作事件序号（v2 为 LIM_INDEX，事件用 EVT_POP）；固件不弹事件，不写 LIM_*，不读 MAGIC/READY，不设 OUTPUT_EN。`drive_smart` 已补 `smart_last_ev` 去重，在 `STATUS.EVT` 持续置位期间不再每 100 ms 重复上报同序号事件（清零后重新允许上报）；与 v2 草案的寄存器偏移及 V1 MCU 固件仍待后续冻结与补齐 | `core.cpp` 的 `drive_smart`；v2 草案第 5.3 节 |
| 7 | 固件不检查 12 V 电源预算，也不检查模块之间的舵机号冲突：身份记录里的 12 V 电流和 `servo_mask` 只在上位机解码和出厂写入时用 | `core.cpp` 的 `identify`；第 4.3、6.2 节 |
| 8 | **已修（2026-12-17）**：底盘上电先读 0x21（运行模式），不为 1 时先写 0x37 = 0 解锁、写 1、再写 0x37 = 1 上锁并读回核对；任一轮失败则口置 `fault` 且不上力（仍待首台实物核对） | `core.cpp` 的 `attach_ready`；`sts.hpp` |
| 9 | v2 草案的 R-C14“非线缆记录恰好一条”在臂上不成立（一根 ID 线两颗非线缆芯片），H 档靠 0x42 区分；`class` 6 和 `layout_ver` 0x21 是 H 档新增，尚未写回 v2 草案。R-C14 要求的“一根 ID 线一条记录”没有被满足 | `src/core.cpp` 的 `ow_step` / `ow_finish_scan`；v2 草案第 4.4 节 |
| 10 | 设计说明里的 DET 硬件锁存原理图草案已起草于 `hardware/humanoid-a/electronics/core-board-h/`；固件侧已在 `board_h1a.hpp` / `hal_esp32.cpp` / `core.cpp` 实现 `PIN_LATCH_RST`（GPIO2）与 `PIN_SYS_ARM`（GPIO48）驱动、急停期间清零 `EN_5V_MCU` 并屏蔽 `LATCH_TRIP` 误报、`rearm_ports` 逐口 20 ms 错峰复电（含中途急停中止与外设稳压后初始化）以及电源板 `INA219`（`0x45`，2 mΩ）10 Hz 轮询与 ADC 回退（仅主机仿真与语法检查通过，PCB 与实体硬件未实测） | `hardware/humanoid-a/electronics/core-board-h/`；`board/board_h1a.hpp`、`board/hal_esp32.cpp`、`src/core.cpp` |
| 11 | `core-board-h` 草案已将 `USB2514B` 第 4 下行口（`DN4`）接至腰口 `P4`（固件口 3）；`99-rwc.rules` 已补充 `DN4` 预留规则（`/dev/rwc-cam-waist`，精确 `KERNELS` / `ID_PATH` 口位路径须首台物理板用 `probe-usb.sh` 实测核对） | `deploy/99-rwc.rules`；`core-board-h` |
| 12 | 智能模块属性在固件里最多 8 个（v2 允许 32 个）；一帧载荷最多 192 个值 | `core.cpp`；`mpack.hpp` 的 `Doc::CAP` |
| 13 | 22 N 的换算假设寄存器 0x10 的 100 % = 2.94 N·m（堵转）；没有实测，要用测力计标定 | 第 9.3 节 |
| 14 | NAU7802 分步上电：寄存器序列、上电后等 20 ms、校准 1 s 超时都取自数据手册的流程和代码，未上板。校准失败后固件不重试，要拔插或 `PORT_CTRL reset`；失败时口仍为 `ready`，只在 `detail` 里写原因，上位机若不读 `detail` 看不出来 | `core.cpp` 的 `nau_init`、`nau_step`；第 6.3.4 节 |
| 15 | 舵机负载换成“额定的 %”用的系数（×3、S1 ×3.12）把满占空比当堵转力矩，是近似，运动时读数偏大；额定和堵转值取自代码注释，未实测 | `core.cpp` 的 `readback`；第 6.1.4 节 |

---

## 11. 引脚表

### 11.1 核心板（ESP32-S3-WROOM-1-N8）

见 `firmware/h-core/board/board_h1a.hpp`。板上原理图未随软件包提供，下表以该文件为准；与原理图不符时以原理图为准并更新该文件。

#### 11.1.1 GPIO

| 功能 | GPIO | 说明 |
|---|---|---|
| USB D− / D+ | 19 / 20 | 原生 USB 到树莓派 |
| 调试串口 UART0 TX / RX | 43 / 44 | 排针 J3，用于刷写和日志 |
| 舵机总线 A（UART1）TX / RX / DIR | 17 / 18 / 16 | 口 0、3 |
| 舵机总线 B（UART2）TX / RX / DIR | 4 / 5 / 6 | 口 1、2 |
| 口选择 `SEL`（口 0、1、2、3） | 15、13、14、7 | 高 = 该口接到总线 |
| I²C SDA / SCL | 8 / 9 | 400 kHz，板上 2.2 kΩ 上拉 |
| ID 单线（口 0、1、2、3） | 10、11、12、21 | 开漏，2.2 kΩ 上拉到 3.3 V |
| DET（口 0、1、2、3） | 38、39、40、41 | 低 = 到位（模块侧接地），板上 10 kΩ 外部上拉（`GPIO_FLOATING`，非内部上拉，见 `hal_esp32.cpp:95`；硬件锁存草案见 `hardware/humanoid-a/electronics/core-board-h/`，已通过 KiCad ERC，未布线） |
| 硬件锁存脉冲 `PIN_LATCH_RST` | 2 | 4 口共用短脉冲（`0 → 1 → 0`，2 µs），经 `U52` 仅布防 `EN_5V_MCU = 0` 且在位的口；板上 10 kΩ 下拉，启动置低、常态保持低（非启动脚；未上板实测） |
| 锁存总使能 `PIN_SYS_ARM` | 48 | 高 = 允许布防；低 = 异步清零全部 4 口锁存并复位 `TCA9546A`；板上 10 kΩ 下拉，启动与急停保持低，非急停初始化完成后拉高（非启动脚；未上板实测） |
| 急停检测 `ESTOP_OK` | 42 | 高 = 正常；低 = 按下、断线或电源板没电（第 9.5 节） |
| 确认键 `CONFIRM_BTN` | 47 | 低 = 按下，内部上拉 |
| 电池电压 ADC `VBAT` | 1 | 分压 100 kΩ / 22 kΩ，12.6 V 时约 2.27 V |
| 未用 | 0、3、45、46、26–32、33–37 | 0、3、45、46 是启动或下载引脚，26–37 被模组内部闪存占用 |
| 空闲可用 | 无 | 原预留 GPIO2、48 已分配给 DET 硬件锁存（`PIN_LATCH_RST`、`PIN_SYS_ARM`） |

#### 11.1.2 I²C 扩展口

TCA9535（0x21，直接挂在主总线上）：

| 引脚 | 方向 | 功能 |
|---|---|---|
| P0.0–P0.3 | 输出 | 口 0–3 的 5 V 使能（高有效） |
| P0.4–P0.7 | 输出 | 口 0–3 的 12 V 使能（高有效） |
| P1.0–P1.3 | 输入 | 口 0–3 的 eFuse 故障（核心板 H 草案中与 `LATCH_TRIP` 线或，低 = 故障；急停撤防期间由固件屏蔽） |
| P1.4 | 输出 | 灯环红 |
| P1.5 | 输出 | 灯环绿 |
| P1.6 | 输出 | 灯环蓝 |
| P1.7 | 输入 | `RAIL12_OK`：12 V 主路有没有电（高 = 有，第 9.5 节） |

配置寄存器：端口 0 = 0x00（全输出），端口 1 = 0x8F（P1.0–1.3、P1.7 输入，其余输出）。

TCA9546A（0x70）：通道 0–3 对应口 0–3，见第 6.3 节。臂板 TCA9534（0x20）的脚见第 6.3.3 节。

#### 11.1.3 灯环颜色

灯环是一个三色灯（红 1、绿 2、蓝 4 三位），用 TCA9535 P1.4–1.6。按下列优先级决定颜色（见 `core.cpp` 的 `tick` 中灯环一段）：

| 优先级 | 状态 | 灯 |
|---|---|---|
| 1 | 急停按下或处于保护停止 | 红，常亮 |
| 2 | 有待确认的操作 | 黄（红 + 绿）闪，250 ms 一相 |
| 3 | 确认键按住满 1 s | 蓝 |
| 4 | 没有上位机（未握手） | 绿闪，500 ms 一相 |
| 5 | 检修模式 | 黄，常亮 |
| 6 | 其余（正常） | 绿，常亮 |

#### 11.1.4 运行参数

| 项 | 值 | 出处 |
|---|---|---|
| 任务 | 单任务，运行在 CPU1 | `board/main_esp32.cpp` |
| 主循环 | 轮询 1 ms；节拍 10 ms | 同上 |
| 看门狗 | 2 s，超时复位（panic） | `sdkconfig.defaults` |
| USB 接收缓冲 | 2048 字节（覆盖最长 1030 字节 COBS 帧） | `board/hal_esp32.cpp` |
| 闪存 | 8 MB | `sdkconfig.defaults` |

### 11.2 面部屏板

见 `firmware/head-display/board/main_face.cpp`、`board/view_lvgl.cpp`。

| 功能 | GPIO |
|---|---|
| 屏 SCLK | 40 |
| 屏 MOSI | 45 |
| 屏 CS | 42 |
| 屏 DC | 41 |
| 屏 RST | 39 |
| 背光（LEDC） | 5 |

SPI2，40 MHz，屏需颜色反转。触摸芯片 CST328 本版不使用。

---

## 附录 A 验证情况

下列项目都在电脑上完成，没有一项在板上跑过。一条命令全部跑完：`sh tests/run_all.sh`（用 `PYTHON=解释器路径` 指定 Python；只用标准库，需要 clang++ 或 g++，不需要机器人）。

| 项目 | 内容 | 结果 |
|---|---|---|
| 核心板固件单元对照 | 核心固件的 C++ 单元测试，共 3054 项检查（含停车规则、寄存器块和倾角滤波约 2000 项、含 UTF-8 截断 13 项、电池 0 V 启动/跌零 3 项、电压瞬间跌落与持续欠压的区分、1-Wire 错拍轮询 6 项、1-Wire 单口异步分片与急停冷启动构造竞态 60 项、`LIST_PORTS` 6 口满 `detail` UTF-8 安全与持续过力回退/下限 `lo` 24 项、DET 硬件锁存与 `GPIO2`/`GPIO48` 驱动 43 项、腕口无源工具/`v12_max_ma == 0` 12 V 断开与急停复电/热插拔回归 13 项、`rearm_ports` 逐口 20 ms 错峰复电与中途急停中止 14 项、电源板 `INA219` `0x45`/`2 mΩ` 解码/10 Hz 轮询与 NACK 回退 11 项、7 模块身份对照），其中包括 568 条“与上位机实现对照的参数检查”（同一输入分别交给固件和上位机的 `manifest.py`，比较结果） | 全部通过（不一致 0 条） |
| 面部屏固件 | 排版检查 80 种组合（5 种面型号含没设过 × 有无字 × 配对码 0/4/6/8 位 × 有无二维码）；协议对照 57 条向量（协议错误计数 14，是用例里故意发的坏输入） | 全部通过 |
| V1 吸盘手参考固件 | `firmware/hand-v1/` 的 C++17 主机单元测试（194 项检查：引脚/传感器换算、上电失效安全、I²C1 `0x40` 抓放/间歇补气/超时自动释放、`no_seal`/`seal_lost`、500 ms 看门狗、60 °C/55 °C 过温滞回、INA219 900 mA 过流/欠压/NACK、传感器开短路及 `STM32G030` 桩编译；仅主机仿真，未上真片） | 全部通过 |
| 上位机：协议 | `tests/test_proto.py` | 14 项通过 |
| 上位机：断线重连 | `tests/test_link.py`：拔线、快速拔插、开机时没有核心板、核心板卡死或重启、真的打开一个串口（伪终端）反复拔插不漏句柄、守护进程等核心板、报文号回绕、失联后重新握手 | 12 项通过 |
| 上位机：安全 | `tests/test_safety.py` | 49 项通过 |
| 上位机：面部屏链路 | `tests/test_face_link.py`（面型号读写、启动时按配置改写） | 4 项通过 |
| 上位机：模拟器 | `tests/test_sim.py` | 44 项通过 |
| 上位机：停车规则 | `tests/test_guard.py`，同一批用例在模拟器和固件上各跑一遍：墙前停住、突然出现的障碍、让开后继续、看不见的东西由防撞圈接住（正着和斜着撞）、桌边、被抬起来、感知系统中途失联、传感器坏、轮子转不动、手臂碰到东西、急停两条路不一致、低电先收臂；固件另查上电启动过程和倾斜停车 | 36 项通过 |
| 上位机用例接到固件 | `tests/test_firmware.py`：把模拟器那套行为用例原样接到 C++ 固件（在电脑上编译运行）上，再加固件特有的硬件保护用例。每条用例收尾时查一次“重新上力时目标离实际位置有没有超过 5°”，有就算失败（真机上就是手臂猛地一甩） | 75 项通过 |
| 整套 agent 接口 | `tests/test_api.py`（接模拟器）21 项；`tests/test_api_firmware.py`（同样的用例接固件；含配对、权限、急停恢复、避障、检修模式） 21 项 | 全部通过 |
| 编译检查 | 三块固件在电脑上用地址检查器和未定义行为检查器（`-fsanitize=address,undefined`）编译，并开 `-Wall -Wextra -Werror -Wshadow` | 无报告 |

本次修订（2026-12-23）重新运行了 `sh tests/run_all.sh`（Python 合计 276 项，核心板固件 3054 项检查，面部屏 80 项排版 / 57 条协议向量，V1 吸盘手参考固件 194 项检查），以上全部通过。第 9.4 节的固件新用例拿到改之前的固件上跑，全部失败。

## 附录 B 未验证项

| # | 未验证项 | 影响 | 由什么决定 |
|---|---|---|---|
| 1 | ESP32 板级代码（`firmware/h-core/board/*`、`firmware/head-display/board/*`）只做了语法检查，没有用 ESP-IDF 构建，没有上板运行 | 单线、I²C、UART、USB、ADC 的实际行为都未知 | 首台点亮（附录 C） |
| 2 | 单线时序（复位 480 µs、采样点 70 µs、读写时隙） | 读不出识别芯片 | 首台点亮时用示波器或逻辑分析仪核对（芯片选 DS28E07） |
| 3 | RS485 方向脚极性和回声：固件假设 DIR 由 UART 的 RTS 自动控制、发送时接收关闭（无回声） | 舵机读不到 | 首台用逻辑分析仪看；有回声时改 `BUS_ECHO` |
| 4 | 读识别芯片的实板单线分片时序：固件已改为单拍非阻塞分片状态机（每拍 ≤ 32 位搜索或 ≤ 16 B 读出，按标准速度复算最坏单拍占线 `8.96 ms < 15 ms`，1/2/4 芯总计 `11/22/44` 拍、全重试 `20/40/80` 拍，超时 `1500 ms`），主机仿真已通过 1/2/4 芯、CRC 重试、中途拔出、急停与超时验证 | 尚未在真实 ESP32-S3 + DS28E07 上验证跨 10 ms 节拍高电平空闲保持及实际占线时间 | 首台用示波器/逻辑分析仪核对跨拍搜索与读数稳定性及实际单拍耗时 |
| 5 | ST7789 的颜色反转、方向、背光极性 | 屏显示反色、倒置、不亮 | 首台点亮面部屏 |
| 6 | 中文字库覆盖（约 1000 个常用字） | 缺字显示方框 | 使用中的文字统计 |
| 7 | USB 信号经弹簧顶针后的质量（D+/D− 在 15 针接口中穿过一次触点） | 口内 USB 设备掉线 | 首台枚举测试；原理图阶段的信号耐压另定 |
| 8 | 磁铁吸力和接口锁板的实际承载 | 机械 | 设计说明第 5 节的验证项 |
| 9 | 舵机力矩上限（寄存器 0x10 的 0.1 % 单位与 2.94 N·m 堵转力矩的换算）；标定区 `grip_torque_cap` 的出厂标定方法 | 22 N 的上限不确定 | 首台用测力计标定 |
| 10 | 底盘轮子 `sign` | 方向错 | 首台逐轮核对（清单已注明） |
| 11 | NAU7802 分步上电（寄存器序列、上电后 20 ms、校准 1 s 超时）、80 次/秒、增益 128 | 力读数错或不更新；校准失败后不重试 | 按数据手册核对，上板验证 |
| 12 | IMU 型号和寄存器 | 倾角保护失效 | 原理图选 LSM6DSLTR，按数据手册对得上；首台点亮后核对读数和方向 |
| 13 | eFuse 的实际限流值、故障线极性 | 过流不保护或误触发 | 首台点亮 |
| 14 | 急停硬件直接切 12 V 的路径、固件读 GPIO42 的极性 | 急停状态与硬件不一致 | 首台 |
| 15 | 电池电压分压和 ADC 校准 | 低电量保护点不准 | 首台用电源核对 |
| 16 | 硬件 DET 锁存 | 核心板 H 草案已起草（见 `hardware/humanoid-a/electronics/core-board-h/`）；固件侧已实现 `PIN_LATCH_RST`（GPIO2）/ `PIN_SYS_ARM`（GPIO48）与主机 `SimHal` 模型，但原理图未布线、固件未用 ESP-IDF 构建、均未上板实测 | 核心板原理图评审与首台测试 |
| 17 | 固件刷写、升级通道（FW_*）、Secure Boot | 未实现 | 待定，由产品化阶段决定 |
| 18 | 臂板 TCA9534 的 P4（腕口 12 V 使能，第 10.3 节第 4 项） | — | 清单与固件**已对齐**；100 kΩ 下拉待臂板原理图核对 |
| 19 | USB 随 5 V 先通、早于 12 V（第 3.3 节、第 10.3 节第 5 项） | 头里 USB 设备上电异常 | 首台枚举测试 |
| 20 | 智能模块寄存器用法与 v2 草案的差别（第 6.4.2 节、第 10.3 节第 6 项） | 模块上限不由模块自己执行；0x40 与 EVT_POP 存在偏移（`STATUS.EVT` 重复上报**已去重**） | 吸盘手实物、V1 MCU 固件，v2 草案定稿 |
| 21 | 底盘舵机运行模式 0x21 解锁写与 `halt` 轮加速度 0x29 = 73（100 steps/s² 假设） | — | 0x21 解锁写回读**已修**（第 10.3 节第 8 项）；0x21/0x29 实物行为待首台核对 |
| 22 | 固件不检查 12 V 电源预算，也不检查模块之间的舵机号冲突（第 4.3 节、第 10.3 节第 7 项） | 多模块同时大电流时欠压；两个模块用了同一舵机号 | 首台，或补固件检查 |
| 23 | R-C14（一根 ID 线一条记录）在臂上不成立，H 档靠 0x42 区分（第 10.3 节第 9 项） | 与 v2 草案不一致 | v2 草案修订 |
| 24 | `PORT_CTRL confirm` 的长 `note` 被截断成非法 UTF-8（第 10.3 节第 1 项） | — | **已修**，单元检查覆盖 |
| 25 | 到位容差（5°、3 mm）、等到位 0.8 s、等舵机启动 1 s（第 9.4 节） | 太紧：正常动作报“没到位”；太松：没到位也报做完 | 首台带额定负载量各姿态的静差和滞后 |
| 26 | STS 舵机的几处行为：从 0x28 连读 24 字节；断力时收不收目标位置；跌压重启后力矩使能读回 0；断通信后轮式模式是否保持最后速度 | 失联和重启认不出来，或上力时先跳一下 | 首台逐项试；先在桌上用单个舵机试 |

## 附录 C 首台点亮清单

按下列顺序做。每一步通过再做下一步；每步写“怎么测、期望看到什么”。以下期望值均为设计值，未实测；若测得不同，先判断是设计值还是板子的问题再改。

| # | 项目 | 怎么测 | 期望看到什么 |
|---|---|---|---|
| 1 | 电源轨 | 上电前先断开所有模块，用万用表测核心板 12 V、5 V、3.3 V 输入和输出 | 3.3 V 在 ±5 % 内；口的 12 V、5 V 输出此时都为 0 V（EN 靠 100 kΩ 下拉保持断电） |
| 2 | 扩展口 TCA9535 | 刷入固件后看串口日志（UART0，J3）；或用 I²C 扫描 | 主总线上应答 0x21 和 0x70；灯环在无上位机时绿闪 |
| 3 | 多路开关 TCA9546A | 依次选通道 0–3，扫描通道上的器件 | 空口各通道只见到上拉，不挂死 SDA/SCL |
| 4 | DET | 分别把各口 DET 对地短接，再松开 | 日志里该口进入 `powering` 后因读不到识别芯片而 `fault`（`E_ID_INVALID：读不到识别芯片`）；松开后回 `empty` |
| 5 | 识别芯片读取 | 插入带识别芯片的模块（先插臂） | 日志出现该口 `ready` 并发 `port_attached`；`LIST_PORTS` 里 `model`、`vid`、`pid`、`serial`、`digest` 与第 2.4 节一致；用示波器看 ID 线：复位 480 µs 低，应答脉冲 60–240 µs（芯片规格）。同时看读 ID 时主循环停顿的实际时间（附录 B 第 4 项） |
| 6 | 口电源时序 | 用示波器接口的 5 V、12 V、EN | 5 V 先起，20 ms 后 12 V 起，再 50 ms 内无故障；上电电流在模块声明的峰值以内 |
| 7 | 舵机总线 | 对每个口，让固件读舵机当前位置（`READ` 一个关节属性），或在总线上用逻辑分析仪看一个读包 | 头：舵机 7、8；臂：1–5；夹爪：6；底盘：11–14，每个都有应答；逐个拔掉舵机的通信线：约 0.25 s 后该口发 `servo_lost`，写明舵机号，动作被拒；插回后发 `servo_back`，手臂停在原处不跳（底盘先架空再试：转动中拔线，腰口应断电）；检查总线是否有回声（附录 B 第 3 项） |
| 8 | 臂板 TCA9534 | 臂就绪后读 0x20 的输入寄存器；按示教键；插拔腕部模块 | P2 按下时变低，并发 `teach_pressed`；P1 在腕部模块插入时变低；有源腕口（`hand-p1`/`hand-v1`）`ready` 时 P0、P4 为高；无源工具（`tool-t1`/`tool-g1`）`ready` 时 P0 为高、P4 保持为低 |
| 9 | 称重梁 NAU7802 | 夹爪就绪后读 0x2A 的 0x00、0x01、0x02、0x1C 和 0x12；约 20 ms 后看 0x02 的 CALS 位清零（应在 1 s 内） | 0x00 读回里 PUD、PUA 为 1；0x01 读回 0x2F、0x02 读回 0x30（校准已完成）；口 `detail` 里没有“称重芯片”字样；无负载时读数稳定；加已知砝码，计数随之线性变化；据此写标定区（第 9 节） |
| 10 | 夹爪力矩上限 | 看夹爪就绪后 0x10 的读回值；标定区 `grip_torque_cap` 写一个小于 150 的值再试一次 | 默认读回 150，写了更低值时读回该值（不会高于 150）；标定、称重、力矩上限三道门都过后 `close_to_force` 能执行；未核实力矩上限时 `open` 禁止合拢但允许张开；在夹爪上用测力计卡住，力不超过设计的 22 N 上限（更低的上限按比例更低），并校核 2.94 N·m 的换算 |
| 11 | IMU | 底盘就绪后读 0x6A 的 0x0F；底盘倾斜 | WHO_AM_I 为 0x6A、0x6C 或 0x69；倾斜超 5° 发 `tilt_warning`，超 6° 发 `tilt_stop` |
| 12 | 确认键、急停、电池 | 按下确认键；按下急停；用可调电源改电压 | 灯环：按住 1 s 后蓝，待办时黄闪；急停时红，发 `estop_pressed`；电压低于 10.8 V 满 1 s 发 `battery_low`，低于 9.9 V 满 1 s 发 `safe_stop`（`battery`），不到 1 s 的跌落不触发；发 `PORT_CTRL resume` 或 `confirm` 后按一下确认键回 OK，10 s 不按回 `E_CONFIRM`；急停松开后立刻发 `resume` 不会被当成还按着 |
| 13 | 失联保护 | 连上位机后停掉上位机进程；再在手臂慢速移动时拔掉核心板的 USB 线，几秒后插回 | 1 s 后发 `host_timeout`，灯环红，手臂停住；重新握手后恢复。拔线时上位机马上报 `core_offline`，插回后几秒内自己连上（`core_online`），不用重启守护进程 |
| 14 | USB 枚举名 | 核心板和各模块接上树莓派后，在树莓派上列出 USB 设备和 `/dev/rwc-*` | 出现 `RWC H Core`（`/dev/rwc-core`）、`RWC Face`（`/dev/rwc-face`）、头部摄像头和各腕部摄像头的链接；拔出再插入，名字不变；通过顶针后的 USB 误码和掉线情况（附录 B 第 7 项）；运行 `deploy/probe-usb.sh` 取各设备的属性来写规则 |
| 15 | 面部屏 | 向 `/dev/rwc-face` 发 `{"cmd":"hello"}`，再发 `expr`、`text`、`code`、`qr` | `hello` 回复 `rwc-face`、`w` = 320、`h` = 240，`caps` 和 `safe` 随面型号（第 8.3 节）；屏上表情正确，颜色不反、方向不倒、背光可调（附录 B 第 5 项）；中文字显示（附录 B 第 6 项）；F0、F2 上发 `qr` 回 `no qr on this face (F0/F2 strip)`；F1、F3 上配对码、二维码、指纹行都在窗口里，眼睛让位 |
