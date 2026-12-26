# 采集包格式说明：`rwc-episode/0.1` 与 `rwc-arm-episode/0.1`

> **Summary.** This document describes the two on-disk "episode" formats used by the RealWorldClaw data-collection code: `rwc-episode/0.1` (handheld gripper with a phone) and `rwc-arm-episode/0.1` (arm bench). It is written from the parser code in `platform/api/collection/` and the recorder in `platform/rig/`, not from a separate design. Status: draft. The formats have only been exercised by rule self-tests (tests written from the rule definitions, not blind tests) and by simulation; no real-robot data exists yet. Licensed under CC BY 4.0.

状态：草案，版本 0.1。最后更新：2026-12-11。

## 1. 状态与范围

- 这份说明是照代码写的：以 `platform/api/collection/episode_format.py`（夹爪）和 `arm_format.py`（臂台架）里的常量与解析逻辑为准。文档和代码不一致时，以代码为准，并请提 issue。
- 两种格式目前只在规则自测和模拟里用过。规则自测是照规则定义写的测试，不是盲测。没有任何真机采集的数据。
- 合成数据由 `platform/api/collection/synth.py`（夹爪）和 `platform/rig/sim.py`（臂台架）生成，manifest 里 `synthetic: true` 的包不是真实数据。
- 质检阈值是占位值，没有用真机数据校准过。

## 2. 共同约定

- 一个采集包是一个目录。里面必须有 `manifest.json`。
- `manifest.json` 的 `files` 列出其余每个文件的 `sha256`（64 位小写十六进制）和 `size_bytes`。manifest 自己不在列表里。
- 文件名只允许普通文件名，或带至多一层子目录的相对路径（如 `depth/000000.png`）。每段匹配 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`，不允许 `..`、绝对路径和隐藏文件。
- `episode_id`、`task_id`、`device_id`（夹爪）匹配 `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`；不符合时整包拒读。
- 表格是 UTF-8 的 CSV，第一行是表头。读取按列名，不按位置；多出来的列忽略，所以以后只在行尾加列。缺必需列时整个文件不读。
- 所有 `t_ns` 是 int64 纳秒。其余数值列按 float64 读；标为整数的列同时另存一份 int64 原值（大整数转 float64 会丢精度）。
- 空行跳过；无法解析的行跳过并记一条 `rows_unparseable`。数值列里有 NaN 或无穷记 `non_finite_values`。
- 读取时发现的问题不会中断读取，记成 `issues`（`code`、`message`、`stream`），由质检决定严重程度。只有 manifest 不是合法 JSON 对象、`schema_version` 不支持、ID 或文件名不合规、文件缺 sha256 这几种情况直接抛 `FormatError`。
- 视频是 MP4，由 `mp4probe.py` 只解析容器结构，不解码。

## 3. `rwc-episode/0.1`（夹爪 + 手机）

### 3.1 目录结构

| 文件 | 必需 | 内容 |
|---|---|---|
| `manifest.json` | 是 | 元数据，见 3.2 |
| `wrist.mp4` | 是 | 腕部相机视频 |
| `wrist_frames.csv` | 是 | 逐帧时间戳 |
| `pose.csv` | 是 | 手机位姿 |
| `gripper.csv` | 是 | 夹爪开度 |
| `force.csv` | 是 | 指尖力 |
| `imu.csv` | 是 | 传感板惯性数据 |
| `sync.csv` | 是 | 同步灯事件 |
| `calibration.json` | 是 | 标定 |
| `phone_imu.csv` | 否 | 手机自带惯性数据 |
| `quality.json` | 否 | 采集端自报的质量指标 |
| `depth/` | 否 | 深度图（读取代码不解析） |
| `servo.csv` | 否 | 舵机数据（读取代码不解析） |

缺少可选文件不算错。manifest 里 `files` 没列出必需文件时记 `file_not_listed`；列出了但目录里没有记 `file_missing`。

### 3.2 manifest.json 字段

“必需”指缺失或为空（`null`、`""`、`{}`、`[]`）时记 `manifest_field_missing`；代码不因此拒读。

| 字段 | 类型 | 单位 | 必需 | 说明 |
|---|---|---|---|---|
| `schema_version` | 字符串 | — | 是 | 必须是 `rwc-episode/0.1`，否则拒读 |
| `episode_id` | 字符串 | — | 是 | 标识符，规则见第 2 节 |
| `task_id` | 字符串 | — | 是 | 同上 |
| `device_id` | 字符串 | — | 是 | 同上 |
| `device_model` | 字符串 | — | 是 | |
| `firmware_version` | 字符串 | — | 是 | 传感板固件版本 |
| `app_version` | 字符串 | — | 是 | 手机端应用版本 |
| `operator_id` | 字符串 | — | 是 | |
| `scene_type` | 字符串 | — | 是 | |
| `started_at` | 字符串 | ISO 8601 | 是 | 开始的墙钟时间 |
| `duration_s` | 数 | 秒 | 是 | 不是数字时记 `manifest_field_invalid`，按 0 处理 |
| `streams` | 对象 | — | 是 | 各路数据的说明；`wrist_video`、`pose`、`gripper`、`force`、`imu` 五项必须有，否则记 `stream_not_described`。每项可含 `rate_hz`（Hz，质检用它做频率检查） |
| `calibration_id` | 字符串 | — | 是 | 与 `calibration.json` 对应 |
| `files` | 对象 | — | 是 | 文件名 → `{sha256, size_bytes}` |
| `consent_version` | 字符串 | — | 是 | 为空记 `consent_missing`（单独判定） |
| `privacy` | 对象 | — | 是 | 质检读 `audio`、`location`、`face_detected`、`face_blurred`、`screen_detected` |
| `sync` | 对象 | — | 否 | 时钟换算，见第 5 节 |
| `mode` | 字符串 | — | 否 | 默认 `handheld`；注释里列的取值有 `handheld`、`robot_replay`、`teleop` |
| `phone` | 对象 | — | 否 | 手机型号等 |

合成脚本还会写 `timebase`、`gripper`、`task`、`synthetic` 等键，读取代码不使用它们，但原样保留在 `Manifest.raw` 里。

### 3.3 数据文件的列

列顺序是写出时的表头顺序；读取只看列名。“可选列”有就读，没有不报错。

| 文件 | 必需列 | 可选列 | 单位和说明 |
|---|---|---|---|
| `wrist_frames.csv` | `frame_index`, `t_ns` | `exposure_ns`, `fx`, `fy`, `cx`, `cy` | 帧序号；纳秒；曝光时间 ns；内参 fx、fy、cx、cy 单位像素 |
| `pose.csv` | `t_ns`, `px`, `py`, `pz`, `qx`, `qy`, `qz`, `qw`, `tracking_state` | — | 位置 m；四元数 xyzw 顺序；`tracking_state` 整数：0 不可用，1 受限，2 正常 |
| `gripper.csv` | `t_ns`, `width_mm`, `encoder_raw` | `t_mcu_us` | 开度 mm；编码器原始计数（整数）；传感板微秒计数（整数） |
| `force.csv` | `t_ns`, `f_left_n`, `f_right_n` | `raw_left`, `raw_right`, `t_mcu_us` | 左右指尖法向力 N；`raw_*` 是 ADC 原始值（整数） |
| `imu.csv` | `t_ns`, `ax`, `ay`, `az`, `gx`, `gy`, `gz` | `t_mcu_us` | 加速度 m/s²；角速度 rad/s |
| `sync.csv` | `t_ns`, `t_mcu_us`, `led`, `state`, `seq` | — | 同步灯事件；`led` 取 `A` 或 `B`；`state` 1 亮 0 灭；`seq` 是闪烁序号，开头编码段为 0–15，之后每秒加 1 |
| `phone_imu.csv` | `t_ns`, `ax`, `ay`, `az`, `gx`, `gy`, `gz` | — | 单位同 `imu.csv`；手机时钟 |

`wrist_frames.csv` 中 `frame_index` 和 `exposure_ns` 按整数读。

### 3.4 calibration.json

必须是 JSON 对象，且包含：`calibration_id`、`device_id`、`width_lut`、`force_gain`、`force_offset`、`T_G_C`、`camera`。缺任何一项记 `calibration_incomplete`。其余键代码不检查；合成数据里还有 `created_at`、`printer_scale`、`backlash_mm`、`force_residual_n`、`tip_mass_kg`、`R_G_B`、`markers`、`adc_delay_us`、`encoder_delay_us`，含义以采集端实现为准，这里不做定义。

### 3.5 quality.json（可选）

采集端自报的指标，平台不复算。质检会读这些键并与建议合格线比较：`pose_board_residual_mm`、`sync_disagreement_ms`、`sync_residual_ms_rms`、`width_visual_residual_mm`、`force_zero_drift_n`、`force_saturated_ratio`、`mcu_lost_samples`。合成数据里还有 `video_dropped_frames`、`pose_tracking_normal_ratio`、`pose_max_jump_mm`、`privacy_flags`。

## 4. `rwc-arm-episode/0.1`（臂台架）

### 4.1 目录结构

| 文件 | 必需 | 内容 |
|---|---|---|
| `manifest.json` | 是 | 元数据，见 4.2 |
| `joints.csv` | 是 | 关节读数 |
| `<相机名>.mp4` | 是 | 每个相机一个视频；相机名取自 `manifest.cameras` 的键（例如 `wrist`、`overview`） |
| `<相机名>_frames.csv` | 是 | 对应的逐帧时间戳 |
| `events.json` | 是 | 事件列表 |
| `calibration.json` | 是 | 标定 |
| `force.csv` | 否 | 夹爪力传感器 |

### 4.2 manifest.json 字段

| 字段 | 类型 | 单位 | 必需 | 说明 |
|---|---|---|---|---|
| `schema_version` | 字符串 | — | 是 | 必须是 `rwc-arm-episode/0.1` |
| `episode_id` | 字符串 | — | 是 | 标识符规则同第 2 节 |
| `task_id` | 字符串 | — | 是 | 同上 |
| `instruction` | 字符串 | — | 是 | agent 给操作者的指令，同时是这一条的任务标签；为空记 `instruction_missing` |
| `agent` | 对象 | — | 是 | 如 `model_id`、`instruction_id`，内部键不检查 |
| `module_id` | 字符串 | — | 是 | |
| `device_model` | 字符串 | — | 是 | |
| `software_version` | 字符串 | — | 是 | |
| `operator_id` | 字符串 | — | 是 | |
| `scene_type` | 字符串 | — | 是 | |
| `started_at` | 字符串 | ISO 8601 | 是 | |
| `duration_s` | 数 | 秒 | 是 | |
| `mode` | 字符串 | — | 是 | 只能是 `teach` 或 `replay`，否则记 `manifest_field_invalid` |
| `joints` | 列表 | — | 是 | 每项 `{name, servo_id, kind}`，顺序即关节顺序；没有 `name` 字符串的项被丢弃 |
| `cameras` | 对象 | — | 是 | 相机名 → `{fps, width, height, primary}`；`primary` 为真的是主相机，没有则取第一个 |
| `calibration_id` | 字符串 | — | 是 | |
| `files` | 对象 | — | 是 | 同夹爪格式 |
| `consent_version` | 字符串 | — | 是 | 为空记 `consent_missing` |
| `privacy` | 对象 | — | 是 | 质检读 `audio` |
| `replay_of` | 字符串 | — | 否 | 重放时指向被重放的 `episode_id` |
| `sync_measured` | 对象 | — | 否 | 实测同步误差；没测过就是空对象，不填默认值 |
| `recording` | 对象 | — | 否 | 录制过程的实测统计 |

录制端另外写入 `bench_id`、`streams`、`module_kind`、`config_status`、`goal_joints`、`current_unit`、`clock`（`{"source": "host monotonic", "unit": "ns"}`）等键；解析器不使用它们，保留在 `raw` 里。

`sync_measured` 里质检读取的键：`max_abs_offset_ms`、`inter_camera_ms`、`cameras`（相机名 → `{offset_ms, decoded_ratio, …}`）、`measured_at_wall`、`display_latency_included`、`uncertainty_ms`、`method`、`absolute`。没有 `max_abs_offset_ms` 视为没测过。

`recording` 里录制端写入 `joint_rows`、`joint_rate_hz_measured`、`bus_read_us`（`p50`、`p95`、`max`，微秒）、`incomplete_reads`、`bus_errors`、`loop_overruns`、`frames_written`；质检读其中的 `bus_read_us.p95`。

### 4.3 数据文件的列

| 文件 | 必需列 | 可选列 | 单位和说明 |
|---|---|---|---|
| `joints.csv` | `t_ns`，以及对每个关节名 `<名>_pos`、`<名>_load`、`<名>_temp` | `<名>_cur`、`<名>_goal`、`bus_read_us` | 全部是舵机寄存器的原始整数：`_pos` 为刻度（每转 4096 刻度），`_load`、`_temp`、`_cur` 为原始寄存器值（负载与电流的物理单位尚未核对）；`_goal` 是这一路发给舵机的目标位置命令（刻度），没有命令的行为 −1；`bus_read_us` 是一次总线读耗时，微秒 |
| `<相机名>_frames.csv` | `frame_index`, `t_ns` | — | 帧序号，纳秒 |
| `force.csv` | `t_ns`, `raw`, `force_n` | — | ADC 原始值（整数）；力 N |

`joints.csv` 的 `t_ns` 是一次总线读取前后两次取时钟的中点。

### 4.4 events.json

JSON 列表，每项是对象；不是对象的项丢弃，文件不是列表记 `events_unreadable`。录制端写的事件形如 `{"t_ns": 整数, "kind": 字符串, "detail": 对象}`。录制代码里出现的 `kind`：`torque_on`、`torque_off`、`leader_torque_off`、`teach_start`、`teach_end`、`record_start`、`record_end`、`replay_start`、`approach_done`、`gripper_toggle`、`soft_stop`、`protection_stop`。解析器不限制 `kind` 的取值；质检只读 `protection_stop` 和 `soft_stop`（重放中途被打断即判不通过）。

### 4.5 calibration.json

必须是 JSON 对象，且包含 `calibration_id`、`joints`、`cameras`。录制端实际写入：`joints`（每项 `name`、`servo_id`、`kind`、`zero_ticks`、`invert`、`min_ticks`、`max_ticks`）、`ticks_per_rev`、`cameras`（宽、高、帧率、内参）、`force`、`load_mask`、`module_kind`、`leader`、`teleop`、`current`，以及 `module_id`。

`calibration_id` 的定义：去掉 `calibration_id` 和 `module_id` 两个键之后，其余内容按键排序、紧凑分隔符序列化为 JSON，取 sha256 的前 12 位十六进制。`arm_format.calibration_id_of` 按此重算。

## 5. 时间戳与时钟

**夹爪格式。** 所有 `t_ns` 都在手机单调时钟上。视频帧、位姿、手机惯性数据直接打在手机时钟上。传感板数据（开度、力、传感板惯性、同步灯）先在传感板时钟上记微秒计数 `t_mcu_us`，再换算：

`t_ns = a × t_mcu_us × 1000 + b`

`a`、`b` 和拟合残差在 manifest 的 `sync` 里（`a`、`b`、`residual_ms_rms`，以及三种对时方法各自的估计 `method_a_ms`、`method_b_ms`、`method_c_ms`）。原始 `t_mcu_us` 作为附加列保留。质检要求 `t_ns` 与该换算的最大偏差不超过 1 ms，至少有 3 次同步灯点亮。

**臂台架格式。** 所有 `t_ns` 来自同一个台架时钟，即主机单调时钟（manifest 的 `clock` 记为 `host monotonic`、单位 ns）。不做时钟换算。相机与关节的对齐由 `sync_measured` 记录的实测偏差说明。

**有效时长。** 质检把各路数据都有覆盖的时间交集算作有效时长；只有判定为通过的包才记入台账（台账属于早期方案的后台，见 `platform/api/collection/README.md`）。

## 6. 质检报告字段

两种格式的报告结构一致，由 `qc.run_qc`（规则版本 `qc-rules/0.2.0`）和 `arm_qc`（规则版本 `arm-qc-rules/0.1.0`）生成：

| 字段 | 说明 |
|---|---|
| `rules_version` | 规则版本 |
| `schema_version` | 被检包的格式版本 |
| `episode_id` | |
| `verdict` | `passed`、`needs_review` 或 `rejected`。任何一项 `fail` 即拒收；无 `fail` 但有 `warn` 为待复核；否则通过 |
| `valid_duration_s` | 仅通过时为有效时长，否则 0 |
| `measured_duration_s` | 实测的有效时长 |
| `video_duration_s` | 夹爪格式的视频时长 |
| `failed_checks`、`warned_checks` | 对应状态的检查项 id 列表 |
| `checks` | 列表，每项 `{id, title, status, message, measured}`；`status` 取 `pass`、`warn`、`fail`、`skipped` |
| `thresholds` | 本次使用的全部阈值 |

夹爪格式的检查项 id：`completeness`、`consent`、`consistency`、`timestamps_monotonic`、`rates`、`video`、`sync`、`clock_alignment`、`duration`、`tracking`、`device_quality`、`duplicate`。
臂台架格式的检查项 id：`completeness`、`consent`、`consistency`、`timestamps_monotonic`、`rates`、`video`、`sync`、`duration`、`joint_gaps`、`joint_values`、`protection`、`duplicate`。

阈值的默认值见 `qc.py` 的 `QCConfig` 和 `arm_qc.py` 的 `ArmQCConfig`，都是占位值。

批次质量报告（随导出生成，`rwc-quality-report/0.1`）由 `quality_report.py` 生成，内容是漏斗统计、指标分布、分组统计、使用的规则版本与阈值、已知局限，以及逐条清单；字段以该文件为准，这里不逐项展开。

## 7. 两种格式的差异

| 方面 | `rwc-episode/0.1` | `rwc-arm-episode/0.1` |
|---|---|---|
| 采集对象 | 手持夹爪，加手机 | 臂台架 |
| 时钟 | 手机时钟，传感板数据需换算 | 单一主机时钟 |
| 视频 | 一路 `wrist.mp4` | 每个相机一路，名字来自 manifest |
| 主要数据 | 位姿、开度、力、惯性、同步灯 | 关节读数、事件、可选力 |
| 任务标签 | `task_id`（`task.instruction` 不被解析） | `instruction` 为必需语义，空则记问题 |
| 模式 | `mode` 可选，默认 `handheld` | `mode` 必需，`teach` 或 `replay` |
| 设备标识 | `device_id` 必需 | `module_id` 必需，没有 `device_id` |
| 标定必需键 | 7 项（见 3.4） | 3 项（见 4.5） |
| 文件名固定与否 | 固定 | 随关节名和相机名变化 |

两者共用同一套读表、校验和、文件名与标识符规则（臂格式直接复用夹爪格式的实现）和同一套质检报告结构；导出各有一个文件（`export_lerobot.py`、`export_lerobot_arm.py`），后者复用前者的公共部分。臂格式的采集包没有接早期方案后台里的上传、台账和复核，那一套只认 `rwc-episode/0.1`（见 `platform/api/collection/README.md`）。

## 8. 版本字段的含义

- `schema_version` 是 manifest 里的格式版本字符串，读取时必须在解析器支持的集合里（目前每种格式各一个值：`rwc-episode/0.1`、`rwc-arm-episode/0.1`），否则拒读。
- `0.1` 表示草案阶段：字段还可能改。规格只在行尾加列，所以解析器按列名读、忽略多出的列。
- 解析器只接受自己列出的版本号；出现新版本号时需要在代码里显式加入。
- 这与质检的 `rules_version` 无关：后者记录判定用的规则版本，规则改了版本号就变，格式版本不变。

## 9. 与代码的出入（截至 2026-12-11）

- `arm_format.py` 的文件头注释把 `joints.csv` 写成“`t_ns, <关节名>_pos, _load, _temp`”，没有提 `_cur`、`_goal`、`bus_read_us` 三种可选列；以代码里的 `joints_spec` 为准，本文已按代码写。
- 夹爪格式的 `depth/` 和 `servo.csv` 只在 `episode_format.py` 的注释里被称为可选文件，读取代码并不解析它们，本文因此不定义它们的内容。
- 合成数据的 `calibration_id`（如 `c0ffee000001`）不是按第 4.5 节的定义算出来的哈希；夹爪格式的代码也不校验 `calibration_id` 的算法。臂格式的 `calibration_id_of` 存在，但读取时不自动调用。

## 10. 许可证

本文档采用 CC BY 4.0，见仓库根目录 [`LICENSING.md`](../../LICENSING.md)。
