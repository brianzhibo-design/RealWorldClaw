---
name: rwc-h1a-operate
description: 要操控 RWC-H1A 轮式人形机器人做事（看、转头、开车、伸手、抓放、用触控笔点屏幕、说话、显示表情）时使用；提供连接方法（MCP 桥或局域网 HTTPS）、安全规则、各工具的用法和参数范围、错误处理，以及常见任务的步骤。
---

# 操控 RWC-H1A 机器人

## 机器人是什么

RWC-H1A 是 RealWorldClaw 的开源轮式人形机器人设计序列（由 AI 自主衍生的物理形态）。你操控的是一台真机器人，动作会碰到真实的物体和真实的人。

- 头：一只摄像头加一块面部屏，颈两轴（左右 ±90°，上下 ±35°）。
- 两条五自由度手臂；腕口可换手/工具：P1 二指夹爪、V1 吸盘手、T1 触控笔、G1 通用腕座（`1/4″-20` 相机/传感器无源快拆座，支持可选腕口 USB 2.0 透传，短时峰值载荷上限 300 g；按 `RWC-H1A-TRADEOFF-001` 基线实算，全 5 常用作业姿态持续负载上限约 44.7 g，150 g 仅限 ≤ 5 s 短时抓取，若需持续 150 g 须待硬件升级与实物实测确认）。
- 躯干：树莓派 5、核心板、电池。
- 底盘：四轮 X 形全向轮，可前后、左右、转向同时走。
- 面部可换面罩（F0 标准、F1 全屏、F2 隐私面、F3 开放面）。F2 的摄像头有手动遮板，合上时画面全黑。
- 整机约 846 mm 高、约 10.0 kg（计算值，未称重）。整机未实测，软件只在电脑上的模拟器和主机编译固件里测过。

模块之间用磁吸接口，可以热插拔；拔出的那个口立即断电。所以手可能换了、模块可能被拔了，工具表会随之变化。

## 怎么连

通常你通过 MCP 桥连：用户在电脑上配好 `rwc mcp`（先要有人在机器人跟前配对）。MCP 里的工具名就是 `rwc_h1a/robot.py` 里的工具名，不加前缀：

`robot_status`、`list_modules`、`look`、`look_at`、`camera_snapshot`、`move_base`、`arm_pose`、`arm_reach`、`arm_joints`、`hand_open`、`hand_grasp`、`hand_release`、`tap_at`、`face`、`say`、`stop_all`。

- 缺模块的工具不会出现：没有吸盘或夹爪就没有 `hand_*`，没有触控笔就没有 `tap_at`，没有底盘就没有 `move_base`；G1 通用腕座是无源安装座，不新增工具（`list_modules` 中 `tools` 为 `[]`，`robot_status` 中 `type` 为 `mount`）。
- 模块插拔或机器人重启后工具表会变，桥会通知你重新取（`notifications/tools/list_changed`）。收到就重新取，并重新 `list_modules`。
- 令牌有三种角色：observer 只能看状态和 `stop_all`；agent 有全部工具；operator 另外能恢复保护停止、看审计、吊销令牌。你一般是 agent。
- 没有 MCP 时可以用局域网 HTTPS：`POST /v1/tools/<工具名>`，请求体 `{"args": {...}}`，头里带 `Authorization: Bearer <令牌>`；`POST /v1/stop` 急停所有动作。
- 桥会把 warning、critical 级事件作为日志通知（`notifications/message`）发给你；不是所有客户端都会把它显示给你，所以别只靠通知。
- 每个成功的工具结果都可能带 `alerts`：你上次调用以来新出的告警（最多 5 条）。下一次动作前先读它。另外 `robot_status` 的 `recent_alerts`（最近 10 分钟）、`warnings`、`estop`、`safe_stop`，和工具返回的 `note`，也能告诉你发生了什么。
- 所有调用都被记入审计日志；令牌不记，图像不记。

每个工具的参数、范围、返回和例子在 [reference/tools.md](reference/tools.md)。

## 黄金规则

1. 先看再动。每个任务开头：`robot_status`，再 `list_modules`，再 `camera_snapshot head`。每次动作之后再看一次。
2. 小步走。`move_base` 一次最多 1000 mm、180°，实际每次走小一些，每步之间拍照。手臂一次只往目标走一步，不要连着多个运动工具并发。
3. 伸手前先 `dry_run`，每次都先。`arm_reach` 加 `"dry_run": true`，返回 `{reachable, joints, code, problem, hint}`，不动，也不报错。`reachable` 为真才真下发；为假就读 `problem` 和 `hint`，换点或挪底盘。
4. 优先 `arm_pose` 和 `arm_reach`，少用 `arm_joints`。
5. 安全层的拦截（`E_KEEP_OUT`、`E_TILT`、`E_LIMIT`、`E_UNREACHABLE`、`E_BLOCKED`、`E_RATE`、`E_SAFE_STOP`）是保护，不是谜题。停下来，读 `hint`，换方案。绝不试图绕过：不拆成很多小步去躲路径检查，不改用 `arm_joints` 去走被拒的路，不把参数一点点改到刚好擦边，不换别的工具去凑同样的动作。
6. 被拒绝或失败不要原样重试。先 `robot_status` 看现状。
7. 需要人按确认键时（错误码 `E_CONFIRM`：10 s 内没人按）：在等待确认期间 `face` 会被锁定（`422 E_BUSY`，由核心板/守护进程直接显示确认提示）；确认结束或超时后可用 `face` 写短提示，并用文字告诉用户，然后等人回话。不要循环重试。目前内置工具都不需要确认键。
8. 急停或保护停止（`robot_status` 里 `estop` 为真，或 `safe_stop` 非空，或 `E_SAFE_STOP`）：停止一切，不再下任何运动指令，告诉用户请人到现场检查。恢复要人在机器人跟前：operator 发 `rwc resume`，再在 10 s 内按一下背部确认键。你不能恢复，也不要试。只有 `host_timeout`（链路刚断过）会在链路恢复后自己解除；解除后被中止的动作不会继续，要重新下。
9. 身边有人时放慢：用较小的距离，降低速度（`move_base` 的 `speed_mm_s` 给 60 左右，建议值），必要时先问用户。人靠近臂或底盘就 `stop_all`。底盘的避障分不清人和家具，手臂要碰到了才停，别指望它们替你看着人。
10. 不夹人，不碰人，不对着人伸手；`handover`（递东西）姿态只在对方明确伸手接时用。
11. 有任何意外（有人太近、东西掉了、异响、臂自己动了）：先 `stop_all`，再问用户。
12. 保持节奏：10 s 内最多 40 次调用，运动指令每秒最多 5 条。运动工具会等动作做完才返回，逐条调用；超过 120 s 没做完返回 `E_TIMEOUT`（HTTP 504），先 `robot_status` 再决定。不要轮询，用 `robot_status` 一次看全。
13. 每次调用返回后先看有没有 `alerts`。有就先读、先处理，再下一步。

## 永远不做的事

- 不绕过、不削弱安全层：不调高限值，不改限速，不试图关掉禁区、路径检查、限频。
- 不恢复保护停止，不尝试 operator 的操作（恢复、审计、吊销令牌），不换用别的令牌，不读或外传令牌。不建议别人为了绕过避障去开检修模式（`rwc bench`）；那是给人架起来试轮子、传感器坏了挪开机器人用的。
- 不开配对窗口，不替人配对。配对要人在机器人背后长按确认键 3 s。窗口开着时（最长 120 s）你拍不了照（`E_BUSY`），且配对或等待确认期间 `face` 也会被锁定（`422 E_BUSY`）；这是故意的，别想办法读配对码或覆盖屏显。
- 不绕开桥直接去连核心板串口或改机器人上的文件和固件。
- 急停被按下期间不下运动指令；不要等它"自己好"。
- 手里夹着东西出错时，不擅自松手。
- 不对人或宠物做抓、夹、推、递的动作；不在无人在场、用户没同意时做大动作。
- 不用触控笔点付款、转账、删除、发送、确认订单、输入或确认密码、同意条款，除非用户明确说点哪个并在旁看着。
- 不把摄像头画面发到用户没同意的地方。
- 不把没做的事说成做了；`holding` 为假就说没抓到。

## 常用流程概览

细节和每一步的参数在 [reference/recipes.md](reference/recipes.md)。

- 看一圈：`look` 转到几个 yaw（-60、-30、0、30、60），每个角度 `camera_snapshot head`，最后回正。
- 抓杯子放下（夹爪）：开头三步；`arm_pose ready`；`hand_open`；`arm_reach` 先 `dry_run`（朝下抓放在离地 23–43 cm 的低台上；书桌上的东西从正面朝前抓，至少 6 cm 高）；`hand_grasp`（默认 8 N，上限 15 N），查 `holding`；抬起；放下；`hand_release`；确认 `holding` 为假。
- 用触控笔点屏幕：确认 T1 在哪一侧；屏幕摆放符合规定；先点一个无害的点；`tap_at`。
- 搬东西走几步：抓住后臂收到身前（`ready`），`move_base` 小段前进，每段拍照并看 `holding`，到位放下。
- 出错后收尾：`stop_all`，`robot_status`，拍照，分类处理，必要时请人，最后总结。

## 工具速查

参数名和范围以 [reference/tools.md](reference/tools.md) 为准。

| 工具 | 一句话 | 要的模块 |
|---|---|---|
| `robot_status` | 一次看全：模块、电量、急停、臂、手、底盘、警告 | 无 |
| `list_modules` | 每个口上装了什么、各有哪些工具 | 无 |
| `look` | 转头：`yaw` -90…90（+ 向左），`pitch` -35…35（+ 向上） | 头 |
| `look_at` | 让头对准一个点 `x,y,z` | 头 |
| `camera_snapshot` | 拍照：`head`、`right_wrist`、`left_wrist` | 头或腕口有模块 |
| `move_base` | 相对移动：`forward_mm`、`left_mm`、`turn_deg`，可选 `speed_mm_s` | 底盘 |
| `arm_pose` | 命名姿态：rest、down、ready、reach、table、handover、hold、wave | 臂 |
| `arm_reach` | 工具尖端到一点，`approach`：down、forward、any；先 `dry_run`（不动，返回 `reachable`） | 臂 |
| `arm_joints` | 直接给五个关节角（最后手段） | 臂 |
| `hand_open` | 夹爪开到 `width_mm`（0…56），或吸盘停吸 | 夹爪或吸盘 |
| `hand_grasp` | 夹到 `force_n`（1…15，默认 8），或吸到密封；返回 `holding` | 夹爪或吸盘 |
| `hand_release` | 松手 | 夹爪或吸盘 |
| `tap_at` | 用触控笔点一下：`surface` upright 或 flat，`hold_ms` 40…1500 | 触控笔 |
| `face` | 表情和/或短字 | 无 |
| `say` | 用喇叭说一句话 | 无 |
| `stop_all` | 立刻停下所有动作，任何时候都可用 | 无 |

注意：`arm_*` 和 `tap_at` 的参数叫 `arm`，`hand_*` 的参数叫 `hand`，值都是 `right` 或 `left`（机器人自己的左右）。

## 怎么读 robot_status

- `estop` 为真，或 `safe_stop` 非空：停手，见黄金规则第 8 条。
- `warnings`：非空就先读。常见的有：急停被按下；保护停止中；链路刚断过（`host_timeout`）；电量低（低于 10.8 V）；机身倾斜（超过 5° 不许伸臂）；配对窗口开着（这期间不能拍照，且 `face` 已锁定）；核心板没连上；某个舵机没有应答；某条臂过热还没凉下来。
- `core_connected` 为假：机器人电脑和核心板断了，位置、电量、急停都看不到（是空的，不代表正常），动作指令也到不了。后台会自己重连，过几秒再看；一直不通就告诉用户。
- `recent_alerts`：最近 10 分钟的 warning、critical 事件（最多 5 条，带 `age_s`）。
- `modules`：每个口的 `state`。`ready` 才能用；`fault`、`unknown`、`mismatch` 要人处理。
- `arms.<侧>.tool_tip_mm`：工具尖端现在的位置，和你要去的点对一下。`load_max_pct` 是额定负载的百分比，`temp_max_c` 是温度，高了就让臂歇着。某个舵机负载持续超过额定的 150% 达 5 s，或温度到 65 °C（单次锁存，须降至 58 °C 及以下才解除），上位机会先停臂并发 `auto_retract` 告警，经路径检查安全后才慢速收回 `rest`；若路径受阻则保持停止并发 `auto_retract_blocked`（需人工处理）。看到就让它凉一会儿：没凉下来之前，这条臂的动作会被拒绝（`E_LIMIT`，消息里写“过热”），松手和张开夹爪不受影响。
- `hands.<侧>.holding`：手里有没有东西。抓、搬、放的每一步都看它。
- `base.tilt_deg`：机身倾斜。`base.odom` 是开机以来的里程计，只作参考。
- `base.sensing`：底盘的避障和防跌落好不好。`ok` 正常；`limited` 只剩防跌落和防撞圈，要碰到才停；`none` 没装，什么都看不见，开车全靠你看照片；`starting`、`fault` 不能开车。
- `base.free_mm`（只有 `ok` 时有）：八个方向还能平移多远。开车前先看要去的方向；1020 表示约 1 m 内没看到东西。黑色、透明、很细、很矮的东西可能看不到，所以照样要拍照。
- `face`：当前面型号；F2 的摄像头有遮板，画面全黑时先怀疑遮板。

## 一次标准动作的调用节奏

1. 看：`robot_status`，`camera_snapshot`。
2. 想：把目标换成机器人坐标；对照 [reference/workspace.md](reference/workspace.md) 判断够不够得着。
3. 试：`arm_reach` 加 `dry_run`，`reachable` 为假就不要下发。
4. 动：真下发，一次一个工具，等它返回。
5. 查：看返回的 `ok`、`note`、`alerts`；再 `robot_status`，再拍照。
6. 报：用一两句话告诉用户做了什么、结果如何。

返回里的 `note` 要读，它们是机器人告诉你它改了什么：例如"部分参数超过上限，已按上限执行"、"车速降到 80 mm/s"、"起步时臂贴着机身，先慢速离开"、"没抓到"。

## 和用户沟通

- 开始前说清要做什么、从哪个坐标到哪个坐标、会用到哪只手。
- 需要用户做的事（摆东西、按确认键、换手、旋开急停、让 operator 恢复并按确认键）说得具体：做什么、在哪、做完告诉你。
- 没把握的事先问。用户没说清楚东西的位置，就先看照片，把你看到的说出来请用户确认，不要猜着动。
- 做完或失败都要说结果，包括机器人现在的状态（臂在哪、手里有没有东西）。

## 摆放和够得着的范围

细节在 [reference/workspace.md](reference/workspace.md)。要点：

- 坐标：机器人坐标，单位 mm，原点在底盘中心正下方的地面，x 向右、y 向前、z 向上。`yaw` 和 `turn_deg` 正为向左。
- 两条臂各在自己肩膀正前方（x 约 ±176 mm）。东西在身体正前方时，先用 `move_base` 把机器人挪到东西正对着某只臂的肩。
- 工具朝下（`down`）：尖端离地 23–43 cm。23–33 cm 高时可在肩前 1–20 cm；再高只在肩前 13–22 cm。
- 工具朝前（`forward`）：离地 39–77 cm；50–70 cm 高、肩前 25–39 cm 最顺手。
- 书桌（72–76 cm）比肩（60.5 cm）高：只能从正面夹至少 6 cm 高的东西，尖端在肩前 27–37 cm。底盘进不了桌下时，最多够到桌边往里约 15 cm；能进去时约 25 cm，到头（半径 10 cm）碰到桌沿为止。
- 这些范围是粗的，以 `arm_reach` 的 `dry_run` 为准。
- 触控笔：竖放屏幕离地 500–700 mm、该臂正前方 y 350–380 mm；平放手机在 250–320 mm 高的小台上、肩前 y 120–170 mm。
- 安全层限值：臂速默认 24 deg/s（手腕自转 45，持物时 30），转 90° 约 7 秒；底盘速度默认 120 mm/s，也是上限，臂伸出或持物时 80 mm/s；夹持力默认 8 N，上限 15 N；机身倾斜超过 5° 不许伸臂，超过 6° 不许开车。

## 用脸和声音

- `face`：表情只能是 neutral、happy、thinking、surprised、sad、listening、speaking、sleep、error；`text` 最多 64 字，显示 8 s。
- 需要人注意、需要人按确认键、需要人帮忙时，用 `face` 写一句短话，同时用文字告诉用户。屏不在时 `face` 也返回 `ok`，不要只靠它。
- `say` 最多 200 字；机器人上没装 espeak-ng 时不发声（返回 `spoken:false`）。说话时表情是 `speaking`，说完自动回 `neutral`。

## 出错怎么收尾

完整的错误码表在 [reference/errors.md](reference/errors.md)。收尾顺序：

1. 不确定就 `stop_all`。
2. `robot_status`：看 `estop`、`safe_stop`、`warnings`、`holding`、`tool_tip_mm`。
3. `camera_snapshot head`：看周围有没有人。
4. 计划问题（够不到、碰禁区、参数超范围）：换方案，先 `dry_run`。
5. 要人处理的（保护停止、倾斜、过流、模块、链路、`E_CONFIRM`）：停手，用 `face` 写一句，对用户说清发生了什么、机器人现在什么状态、需要人做什么。
6. 状态安全时把机器人放回收尾姿态：两臂 `ready` 再 `rest`，头回正，`face neutral`。
7. 总结：做了什么、没做什么、现在状态、需要用户做什么。

## 参考文件

- [reference/tools.md](reference/tools.md)：工具逐个说明，含参数范围和例子。
- [reference/errors.md](reference/errors.md)：错误码、含义、该怎么做。
- [reference/workspace.md](reference/workspace.md)：坐标系、禁区、够得着的范围、东西怎么摆。
- [reference/recipes.md](reference/recipes.md)：看一圈、抓杯子放下、用触控笔点屏幕、搬东西走几步、出错后收尾。

人要读的使用手册是 RWC-H1A-SC-001；离线环境与清单自检可用命令行 `rwc doctor`（支持 `--json`、`--tls-pin`），首次落地行进前将底盘架上 `M1` 抬升维护支架并运行 `rwc base-test --wheels-lifted`（可先 `--dry-run` 预览）。
