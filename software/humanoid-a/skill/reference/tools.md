# 工具逐个说明

工具名、参数名和范围都出自 `rwc_h1a/robot.py` 的工具表 `TOOLS`。数字以代码为准；"例子"里的返回值取自本机模拟器，真机的字段可能多出几项，整机未实测。

## 通用约定

- 坐标：机器人坐标，单位 mm。原点在底盘中心正下方的地面，x 向机器人右为正，y 向前为正，z 向上为正。详见 [workspace.md](workspace.md)。
- "右"和"左"都是机器人自己的左右。
- 成功返回 `{"ok": true, ...}`；成功的结果里可能多一个 `alerts`：你上次调用以来新出的 warning、critical 事件（最多 5 条，每条有 `event`、`module`、`severity`、`data`、`age_s`）。每次先读它，再下一步。失败返回 `{"ok": false, "code", "message", "hint"}`。MCP 下失败时 `isError` 为真，内容是同样的 JSON。错误码见 [errors.md](errors.md)。
- 运动类工具等动作做完才返回。逐条调用，不要并发。每个工具的等待上限 = 模块清单里的动作超时 + 2 s（头 4 s、臂 22 s、底盘 30 s、夹爪开 3 s、合拢 5 s、吸 4 s、放 3 s，再各加 2 s）。整个调用超过 120 s 没做完，局域网接口返回 HTTP 504 `E_TIMEOUT`；动作可能还在做，先 `robot_status`，必要时 `stop_all`。
- 限频：10 s 内最多 40 次调用；运动类工具每秒最多 5 条。`stop_all` 不受限。
- 工具表随模块变化：缺模块的工具不会出现在 `tools/list`，插拔后或机器人重启后桥会发 `notifications/tools/list_changed`，收到就重新取一次工具表，并重新 `list_modules`。
- 桥还会把 warning、critical 事件作为 `notifications/message` 发给你；客户端不一定显示，所以以结果里的 `alerts` 为准。
- 角色：observer 只有 `robot_status`、`list_modules`、`stop_all`；agent 有全部工具；其余操作（恢复、审计、令牌）只有 operator，不是工具。
- 参数里超出范围的数，工具表层直接报 `E_LIMIT`，不会替你截断。只有核心板在清单上限内"钳制"时才会返回 `note`（"部分参数超过上限，已按上限执行"）。

## 看状态

### robot_status
- 作用：一次看全机器人：模块、电量、急停、保护停止、臂、手、底盘、警告、最近告警。
- 参数：无。角色：observer。
- 返回字段：`robot`、`simulated`、`battery_v`、`estop`、`safe_stop`（列表，可能含 `estop`、`host_timeout`、`battery`）、`face`（面型号 F0–F3）、`core_connected`（为假时电量、急停、各部位都看不到）、`modules`（每个口的型号和状态，有问题时带 `detail`）、`head{yaw,pitch}`、`arms.{right,left}{joints,tool_tip_mm,load_max_pct,temp_max_c}`（`load_max_pct` 是额定负载的百分比）、`hands.{right,left}{type,model,opening,grip_force,holding,fingertip_kit,vacuum}`、`base{odom{x_mm,y_mm,yaw_deg},tilt_deg,moving,sensing,free_mm}`、`estop_fault`（急停坏了才有）、`bench_s`（检修模式开着才有）、`warnings`、`recent_alerts`（最近 10 分钟的 warning、critical 事件，最多 5 条，每条有 `age_s`）。
- `warnings` 的几种：急停被按下；链路刚断过（只有 `host_timeout`，重新连上会自己解除）；保护停止中（列出原因，要人到现场，operator 恢复后还要有人按确认键）；电量低（低于 10.8 V）；机身倾斜超过 5° 不许伸臂；配对窗口开着（这期间不能拍照）；核心板没连上；某个舵机没有应答；某条臂过热还没凉下来；急停有故障；检修模式开着；感知系统没装、在启动、测距不能用或有故障；哪一边踩空或碰到东西。
- 每次动作前后都调一次。例子：`{}`。

### list_modules
- 作用：每个口上装了什么、各提供哪些工具。
- 参数：无。角色：observer。
- 返回 `modules` 列表，每项：`port`（0 头、1 右臂、2 左臂、3 底盘、4 右手、5 左手）、`slot`、`state`（ready / fault / unknown / mismatch / empty）、`model`、`detail`（出问题时的原因）、`name`、`tools`。夹爪还带 `fingertip_kit`（hard 或 finray）。
- 插拔后调一次，确认腕口模块类型（夹爪 RWC-HAND-P1、吸盘 RWC-HAND-V1、触控笔 RWC-TOOL-T1、通用腕座 RWC-TOOL-G1）。

## 头和摄像头

### look
- 作用：转头。最低角色 agent。需要头模块。
- 参数：`yaw`（-90…90，deg，+ 向机器人左），`pitch`（-35…35，deg，+ 向上）。两个都必填。
- 头速固定 90 deg/s。
- 例子：`{"yaw": 30, "pitch": -10}`；返回 `{"ok":true,"result":{"yaw":30.0,"pitch":-10.0}}`。

### look_at
- 作用：把头部摄像头对准机器人坐标里的一个点。
- 参数：`x`（-700…700）、`y`（-700…900）、`z`（0…1200），都必填，mm。
- 头的角度会被截在 yaw ±90、pitch ±35 之内，返回的 `head` 是实际下的角度；点在背后或太高太低时头不会真的对准，看 `head` 判断。
- 例子：`{"x": 0, "y": 400, "z": 720}` → `head: {"yaw": 6.7, "pitch": -9.2}`（yaw 已计入摄像头相对颈偏航轴 +47 mm 的横向偏置）。

### camera_snapshot
- 作用：拍一张照片。最低角色 agent。
- 参数：`camera`：`head`、`right_wrist`、`left_wrist`（必填）。
- 腕部摄像头要对应腕口有模块才行，否则 `E_NO_MODULE`。
- 配对窗口开着时（长按确认键后最长 120 s），agent 拍照返回 `E_BUSY`：等配对结束再拍，不要想办法绕。
- 返回：图像（MCP 下是 image 内容块；HTTP 下是 `image_base64`）、`mime`（真机 image/jpeg，1280×720；模拟器 image/png）、`info{mean_luma,dark}`。`dark` 为真时有 `note`：隐私面的遮板可能合上了，或镜头被挡，或环境太暗。
- 例子：`{"camera": "head"}`。

## 底盘

### move_base
- 作用：相对现在的位置开车；前后、左右、转向同时进行。需要底盘模块。
- 参数（三个必填）：`forward_mm`（-1000…1000，+ 向前）、`left_mm`（-1000…1000，+ 向左）、`turn_deg`（-180…180，+ 左转）；`speed_mm_s`（可选，20…120，默认 120）。
- 一次平移的合距离不能超过 1000 mm（`hypot(forward_mm,left_mm)`），否则 `E_LIMIT`。
- 有一只臂"伸出"（工具中心离机身轴线超过 260 mm）或拿着东西时，车速自动降到 80 mm/s，并在 `note` 里说明。待机姿态 rest 离轴线约 25 cm，不算"伸出"；`ready`、`reach` 等姿态（约 40 cm 以上）算。两臂在 `rest` 或 `down` 且手里没东西时才能用到 120 mm/s。
- 转向速度固定 45 deg/s。机身倾斜超过 6° 拒绝开车（`E_TILT`）。
- 装了感知系统时，前面有东西会自己减速，在东西前约 3 cm 停，等 3 s 没让开就报 `E_BLOCKED`；台阶边、碰到东西立刻停，也是 `E_BLOCKED`，之后只能往反方向退。感知系统在启动或有故障：`E_NOT_READY`。没装的底盘限速 60 mm/s，什么都看不见。
- 出发前看 `robot_status` 的 `base.free_mm`，要去的方向不够远就先绕或少走。
- 例子：`{"forward_mm": 300, "left_mm": 0, "turn_deg": 0}`；返回里 `result.odom` 是里程计 [x, y, yaw]（模拟器的样子）。
- 一次只走一小段，每段之间拍照看。

## 手臂

两个臂工具共同的行为：每一步先查几何禁区和两臂距离（见 workspace.md）；机身倾斜超过 5° 且目标"伸出"时拒绝（`E_TILT`）；手里有东西时手腕也不超过 30 deg/s；起步贴着禁区时降到 20 deg/s，并在 `note` 里说"起步时臂贴着机身，先慢速离开"。默认臂速 24 deg/s（手腕自转 45），没有速度参数可调：转 90° 约 7 秒，最长的一次约 14 秒，等它做完再下一条。

### arm_pose
- 作用：到命名姿态。
- 参数：`arm`（right / left）、`pose`（必填）。姿态名和关节角（s1,s2,s3,s4,s5，度）：

| pose | 含义 | 关节角 |
|---|---|---|
| rest | 待机：前臂斜向前下、手朝下，离机身轴线约 25 cm；肘部负载约为额定的一半 | 10, -6, 40, -40, 0 |
| down | 下垂（行进中最稳） | 0, -6, 0, 0, 0 |
| ready | 准备抓取 | 35, -8, 70, -15, 0 |
| reach | 前伸 | 62, -6, 28, 0, 0 |
| table | 够桌面 | 100, -8, 20, -30, 0 |
| handover | 递东西 | 70, -10, 40, -20, 0 |
| hold | 平举（只用于短时，S1 扭矩大） | 90, 0, 0, 0, 0 |
| wave | 挥手 | 110, -35, 60, 0, 0 |

- 例子：`{"arm": "right", "pose": "ready"}` → `result.q = [35.0,-8.0,70.0,-15.0,0.0]`。
- 源码注明：除 reach、hold 外的姿态（含 rest）都是新增的，未上机。rest 是按"三种手都不碰机身、各关节负载最小"算出来的，肘部约 0.5–0.6 倍额定；真机负载未实测。

### arm_reach
- 作用：让工具尖端（指尖中心 / 吸盘 / 笔尖 / 通用腕座顶面安装面）到机器人坐标里的一点。
- 参数：`arm`、`x`（-700…700）、`y`（-700…900）、`z`（0…1200）必填；`approach`：`down`（工具朝下）、`forward`（工具朝前）、`any`（不管朝向，默认，可达范围最大）；`dry_run`（只算不动）。
- 可达范围（工具说明里同样的话）：朝下（down）尖端离地 23–43 cm：23–33 cm 时可在肩前 1–20 cm，再高只在肩前 13–22 cm；朝前（forward）离地 39–77 cm，50–70 cm 高、肩前 25–39 cm 最顺手。两臂各在自己肩膀正前方（x 约 ±176 mm）。详见 workspace.md。
- 72–76 cm 的书桌比肩（60.5 cm）高：只能从正面夹至少 6 cm 高的东西，尖端在肩前 27–37 cm；底盘进不了桌下时最多够到桌边往里约 15 cm，能进去时约 25 cm，到头（半径 10 cm）碰到桌沿为止。
- 每次真下发前先 `dry_run=true`。
- 误差判据：位置差大于 5 mm，或指定了朝向而朝向差大于 10°，就报 `E_UNREACHABLE`，message 里有差多少，hint 里有"最近能到"的点。
- `dry_run=true`：不动，也不报错，返回 `{"reachable": 真/假, "joints": {s1..s5}, "code", "problem", "hint"}`。`reachable` 为真时只有 `reachable` 和 `joints`；为假时有 `code`（`E_UNREACHABLE`、`E_KEEP_OUT`、`E_TILT`、`E_LIMIT` 等）、`problem`（哪里不行）和 `hint`（怎么改，够不到时含上面的可达范围和"最近能到"的点），够不到时没有 `joints`。检查的和真下发一样：够不够得着、从当前位置到终点的路径会不会碰禁区、另一条臂、倾斜。动了臂之后路径变了，再 `dry_run` 一次。
- 例子：`{"arm":"right","x":176,"y":150,"z":300,"approach":"down","dry_run":true}` → `{"reachable":true,"joints":{"s1":43.9,"s2":0.0,"s3":25.2,"s4":-69.1,"s5":0.0}}`（关节值取自本机计算，未上机）。
- 真下发时返回 `result.q` 和 `joints`。

### arm_joints
- 作用：直接给五个关节角。只在 `arm_pose` 和 `arm_reach` 都不合用时才用。
- 参数（全必填）：`arm`；`s1` -20…120（肩俯仰，向前为正）、`s2` -70…5（肩侧摆，向外为负）、`s3` 0…105（肘，屈肘为正）、`s4` -90…90（腕俯仰）、`s5` -150…150（腕转），deg。
- 例子：`{"arm":"right","s1":35,"s2":-8,"s3":70,"s4":-15,"s5":0}`。
- 超出关节范围报 `E_LIMIT`；会碰到躯干、头、底盘、地面或另一只臂报 `E_KEEP_OUT`。

## 手

`hand_*` 工具用参数 `hand`（right / left）；`tap_at` 和 `arm_*` 用参数 `arm`。四种腕上工具：夹爪 P1、吸盘 V1、触控笔 T1、通用腕座 G1（`RWC-TOOL-G1`，无源 `1/4″-20` 快拆座，无动作工具，额定载荷 300 g / 样机推荐持续 ≤ 150 g，可选腕口 USB 2.0 透传）。至少有一只 P1 或 V1 时才出现 `hand_*` 工具；至少有一只 T1 时才出现 `tap_at`；仅装 G1 时用 `arm_pose`/`arm_reach`/`arm_joints` 摆位即可。

### hand_open
- 夹爪：张开到 `width_mm`（0…56，默认 56 即全开），速度 30 mm/s。若夹爪舵机力矩上限未核实（`cap_ok` 为假），固件拒绝合拢（目标宽度小于当前宽度，返回 `E_NOT_READY`），仅允许张开或保持。吸盘：停吸、放气（不看 `width_mm`）。触控笔或通用腕座 G1：`E_UNSUPPORTED`。
- 例子：`{"hand":"right","width_mm":40}` → `result.opening = 40.0`。

### hand_grasp
- 夹爪：合拢到设定夹持力。`force_n`：1…15，默认 8 N。装软指（finray）时封顶 8 N，并在 `note` 里说明。
- 夹爪缺标定（称重梁标定无效、称重芯片没起来，或舵机力矩上限没核实）时核心板拒绝按力合拢（`E_NOT_READY`）。其中仅缺称重标定/称重芯片时仍可用 `hand_open` 按 `width_mm` 张合；若力矩上限没核实（`cap_ok` 为假），`hand_open` 也禁止合拢，仅允许张开或保持。请人处理标定，`list_modules` 的 `detail` 里有原因。
- 返回 `result.holding`。合拢到底也没碰到东西时 `holding` 为假，并带 `note`："合拢到底也没碰到东西：没抓到。看一眼腕部摄像头再调位置。"
- 吸盘：吸到密封（目标 -40 kPa，最长保持 60 s）；2 s 内表压没到 -15 kPa 会有 `no_seal` 事件。`force_n` 对吸盘无效。
- 触控笔或通用腕座 G1：`E_UNSUPPORTED`。
- 例子：`{"hand":"right","force_n":8}`。

### hand_release
- 夹爪：在当前开口上再张开 20 mm（不超过 56）。吸盘：放气。触控笔或通用腕座 G1：`E_UNSUPPORTED`。
- 例子：`{"hand":"right"}` → `result.opening` 变大。放完后用 `robot_status` 确认 `holding` 为假。

### tap_at
- 作用：用触控笔点一下屏幕。只在这一侧腕上装的是 T1 时可用，否则 `E_UNSUPPORTED`（"请人把触控笔装到这一侧腕口"）。
- 参数：`arm`、`x`、`y`、`z` 必填（屏幕表面上的点，机器人坐标）；`surface`：`upright`（竖放，默认）或 `flat`（平放）；`hold_ms`（40…1500，默认 80，长按给 600）。
- `upright`：屏幕竖立、朝向机器人，在该臂正前方，离地 500–700 mm，y 在 350–380 mm。笔尖从屏前 15 mm 处向前压进 3 mm。
- `flat`：手机平放在 250–320 mm 高的小台上，在该臂肩前 120–170 mm（y），在底盘旁边。笔尖从上方 15 mm 处向下压进 3 mm。
- 笔尖是弹簧笔头，行程 6 mm，压力约 1–3 N（清单）。
- 动作：先慢速到 15 mm 外的预备点，再用 20 deg/s 压下，停 `hold_ms`，再退回 15 mm 外。
- 够不到时 `E_UNREACHABLE`（位置差大于 3 mm 或朝向差大于 8°），hint 里说明屏幕该放哪。
- 返回 `{"tapped":[x,y,z],"surface":...,"press_mm":3.0,"result":...}`。
- 例子：`{"arm":"left","x":-176,"y":370,"z":600,"surface":"upright"}`；平放：`{"arm":"left","x":-176,"y":150,"z":300,"surface":"flat"}`（都出自测试用例）。
- 没有 `dry_run`。分三步走，中途失败时臂可能停在屏前，先 `stop_all`，再看 `robot_status` 的 `tool_tip_mm`。

## 脸和声音

### face
- 作用：在面部屏上显示表情和/或短字。
- 参数：`expression`（neutral、happy、thinking、surprised、sad、listening、speaking、sleep、error）和 `text`（最多 64 字，显示 8 s）；两个都可选。
- 例子：`{"expression":"thinking","text":"请按背部确认键"}`。
- 返回 `ok` 只说明命令发出了，不保证屏上真的显示了（屏不在时只记日志）。
- 屏的能力随面型号：F1、F3 能显示二维码，F0、F2 只显示字。
- 返回的 `face` 里有 `expr`、`text`、`face_type`，**永远没有配对码和二维码**。配对窗口开着（最长 120 s）或正在等待背部确认键期间，所有外部 `face` 调用（含 `operator` 与空参数 `{}`）均返回 HTTP `422` `E_BUSY`，防止覆盖屏上的配对码、指纹或确认提示；底层状态 `public_state()` 仍同时隐藏 `text` 并带 `pairing: true`。

### say
- 作用：用头里的喇叭说一句话。参数：`text`（必填，最多 200 字）。
- 说话时表情是 `speaking`，说完自动回 `neutral`。
- 机器人上没装 espeak-ng（或模拟器）时不发声，返回 `spoken:false` 和 `note`。中文和英文自动选。

## 停

### stop_all
- 作用：立刻停下所有模块的动作。任何角色、任何时候都能用，不受限频。
- 返回 `stopped`：被停的模块名列表。
- 停了之后动作不会自己继续。停下时手里的东西会不会掉，没有实测；停之前先想好东西落在哪。
