# 错误码 → 含义 → agent 该怎么做

出处：`robot.py`（工具层、`HINTS`）、`safety.py`、`server.py`、`mcp_server.py`、`proto/frame.py`（核心板错误名）。

先读返回里的 `message` 和 `hint`，再按下表处理。成功的结果里如果带 `alerts`，也先读。共同原则：

- 被拒绝就换方案，不要原样重试，也不要把一步拆成很多小步去躲过检查。
- 凡是涉及保护停止、急停、过流、过热、倾斜的，停下来，告诉用户，等人处理。
- 一次失败后先 `robot_status` 看现状，再决定下一步。

## 一、参数和权限

| 码 | 含义 | 怎么做 |
|---|---|---|
| E_PAYLOAD | 缺参数、多了参数、类型不对、枚举值不对、字符串太长 | 对照 [tools.md](tools.md) 改参数；message 里写了缺哪个、可用哪些 |
| E_LIMIT | 参数超出范围（工具表层）；或一次平移超过 1000 mm；或核心板拒绝（超出模块上限） | 改到范围内，或分几步做；`move_base` 太远就分几次，中间拍照 |
| E_UNKNOWN_TOOL | 没有这个工具 | 重新取工具表（`tools/list`）或调 `list_modules`；模块被拔了工具就没了 |
| E_PERMISSION | 当前令牌的角色不够（observer 调了运动工具） | 告诉用户需要 agent 角色的令牌；不要尝试别的令牌 |
| E_RATE | 10 s 内超过 40 次调用，或运动指令每秒超过 5 条 | 等一会儿；运动工具会等动作做完才返回，逐条调用；不要轮询，用 `robot_status` 一次看全 |

## 二、安全层拦截（上位机）

| 码 | 含义 | 怎么做 |
|---|---|---|
| E_KEEP_OUT | 这一步（沿关节空间直线插值的 12 个点之一）会碰到躯干、头、底盘、地面，或两臂靠得太近（间距小于 90 mm）。起步贴着禁区的话，路上不能进新区域，离开后不许再进去，终点必须完全不碰 | 先 `arm_pose` 到 `ready` 当中间姿态，再换目标点；不要用 `arm_joints` 绕路，不要拆成小步硬挤 |
| E_TILT | 机身倾斜超过限值：开车超过 8°，伸臂超过 5° | 停止动作，请人检查地面和机器人；不要等它自己好 |
| E_UNREACHABLE | 工具尖端够不到：位置差大于 5 mm，或指定朝向差大于 10°（`tap_at` 是 3 mm、8°） | 看 hint 里"最近能到"的点和可达范围；`move_base` 挪近，或改 `approach`；确认东西摆在 [workspace.md](workspace.md) 说的范围里。以后每次先 `arm_reach` 加 `dry_run=true`：它不报错，返回 `reachable`、`code`、`problem`、`hint` |

## 三、模块和动作

| 码 | 含义 | 怎么做 |
|---|---|---|
| E_NO_MODULE | 这个口没有就绪的模块（或摄像头不在） | `list_modules` 看状态；请人插好；该工具不能用就换方案 |
| E_UNSUPPORTED | 这个腕上的东西不干这件事：触控笔或通用腕座 G1 不能张合/抓，夹爪不能 `tap_at`；或机器人上没装 ffmpeg | 请人换工具；不要换成别的动作去凑 |
| E_NOT_READY | 模块还在上电、有故障，或缺标定（称重梁没标定、称重芯片没起来或夹爪力矩上限没核实时不能按力合拢；力矩上限没核实时 `hand_open` 也禁止合拢，仅允许张开或保持；仅缺称重标定时仍可用 `hand_open` 按宽度张合） | `list_modules` 看 `state` 和 `detail`；缺标定时请人处理，`hand_grasp` 不要再试；力矩上限没核实时 `hand_open` 仅可张开或保持 |
| E_BUSY | 模块正在做不能打断的动作；配对窗口开着（最长 120 s）期间 `camera_snapshot` 不让 agent 用；配对窗口开着或等待背部确认键期间，所有外部 `face` 调用（含 `operator` 与 `{}`）均被锁定（HTTP 422 `E_BUSY`） | 等它做完，或 `stop_all`；配对或确认期间等结束后再拍照或调用 `face`，不要试图读或覆盖屏上的码与提示 |
| E_ABORTED | 动作被 `stop_all` 或新指令打断（reason 可能是 superseded、deadline、reset） | 先弄清为什么被打断；确认现状后再决定是否重新下 |
| E_FAILED | 动作没做完（message 里有状态和原因，例如过流、过热、卡住） | `robot_status`；有告警就停下报告，不要重试 |
| E_TIMEOUT | 动作超时被中止；走完了却没到目标（消息里写“没到位：目标…，实际…”，已停在原处）；等核心板回应超时；或整个调用超过 120 s 没做完（局域网接口返回 HTTP 504） | 拍一张照看是不是被挡住；`robot_status` 确认链路；动作可能还在做，必要时 `stop_all`；链路断了机器人会自己保护停止 |
| E_UNKNOWN_ITEM | 没有这个摄像头或动作 | 摄像头只有 head、right_wrist、left_wrist |
| E_INTERNAL | 取图失败等内部错误 | 过几秒再试一次；仍失败就报告用户 |
| W_CLAMPED | 不是错误：部分参数超出清单上限，核心板按上限执行了 | 返回里有 `note`，把它当作事实记下，后面按实际值计划 |

## 四、保护停止和急停

| 码 | 含义 | 怎么做 |
|---|---|---|
| E_SAFE_STOP | 机器人处在保护停止：急停被按下、`host_timeout`（上位机 1 s 没心跳）或电池过低（`battery`）；或核心板拒绝恢复（急停还按着、电量太低）。hint 原文：机器人处在保护停止：先请人到现场检查；急停要人工旋开，再由操作员恢复（rwc resume，并在 10 秒内按一下背部确认键）。只是 host_timeout（链路刚断过）的话，重新连上会自己解除。 | 立即停止一切，不再下运动指令；用 `robot_status` 读 `safe_stop` 和 `warnings`；告诉用户请人到现场检查。恢复要人在机器人跟前：operator 发 `rwc resume`，再在 10 s 内按背部确认键。agent 不能恢复，也不要尝试。只有 `host_timeout` 会在链路恢复后自己解除，解除后被中止的动作要重新下 |
| E_OVERCURRENT | 模块上电或运行中过流，端口被切断 | 停下，告诉用户；该口 `state` 会是 fault，要人拔出重插 |
| E_CONFIRM | 需要人在机器人跟前按背部确认键，10 s 内没人按（恢复保护停止、给 operator 令牌时会碰到）。hint 原文：要人在机器人跟前 10 秒内按一下背部确认键；没人按就不生效。 | 不要循环重试。用 `face` 在脸上写"请按背部确认键"，并用文字告诉用户，请人到机器人跟前按；人回话以后再继续 |
| E_BUS | 舵机没有应答，或因为跌压自己重启过；消息写着是哪个（例如“舵机 3（s3）没有应答”） | 这个部位别再动，告诉用户是哪个舵机，请人检查接线和供电；有 `servo_back` 告警或 `warnings` 里那一条消失后才能再用。其他部位可以继续，但手里有东西时先问用户 |
| E_BUDGET、E_RESOURCE | 电流预算、订阅数等内部资源问题 | 停下，报告用户；不要重试 |
| E_MANIFEST_MISSING、E_MANIFEST_MISMATCH、E_ID_INVALID | 模块的清单或识别芯片有问题（端口 `state` 为 unknown、mismatch、fault） | 报告用户，请人处理；这个模块的工具不会出现 |
| E_NO_PORT、E_FRAME、E_VERSION | 协议层错误，正常使用不会碰到 | 报告用户 |

自动保护（agent 看不到事件，只能从状态里推断）：

- 臂的任一舵机负载持续超过额定的 150% 达 5 s，或温度达到 65 °C：上位机先停止该臂并发 `auto_retract` 告警，再做碰撞与路径检查——路径畅通才慢速（20 deg/s）收回 `rest`，若路径受阻则保持停止并发 `auto_retract_blocked` 告警（需人工处理）。过温触发后单次锁存，须降至 **58 °C 及以下**才解除（不会每 0.5 s 反复触发）。核心板在 70 °C（吸盘泵 60 °C）直接停。`load_max_pct` 是额定负载的百分比。看到臂自己动了或报受阻，先 `robot_status` 读 `load_max_pct` 和 `temp_max_c`，让它凉一会儿。没凉下来之前，这条臂的动作回 `E_LIMIT`（消息里写“过热”）；松手、张开夹爪仍然可以。
- 行驶中有轮舵机失联：核心板切掉底盘的电（`servo_lost`，`power_off` 为真），`move_base` 随之下架，要人检查后重新上电。
- 机身倾斜：超过 5° 有 `tilt_warning`，超过 8° 底盘停（`tilt_stop`）。
- 上位机卡死或网络断：核心板 1 s 后进保护停止（`host_timeout`），重新握手后这一项自动解除，但已中止的动作不会继续。急停和其他原因的保护停止不会自己解除，要人在现场恢复。

## 五、连接和接口（HTTP 与 MCP 桥）

| 码 | 来自 | 含义 | 怎么做 |
|---|---|---|---|
| E_AUTH | HTTP 401 | 没有令牌或令牌无效 | 告诉用户重新配对（`rwc pair`）；不要自己配对 |
| E_PERMISSION | HTTP 403 | 角色不够 | 同上 |
| E_NOT_FOUND | HTTP 404 | 路径不存在 | 检查工具名或路径 |
| E_CORE | HTTP 422 | 核心板返回的错误，message 有原文 | 按上面各码处理 |
| E_RATE | HTTP 429 | `POST /v1/pair` 触发按 IP 限流（附 `Retry-After`） | 等待冷却后由人重试 |
| E_INTERNAL | HTTP 500 | 守护进程内部错误（已脱敏，原始异常仅记服务端日志） | 报告用户并请人查看服务端日志 |
| E_NO_MODULE / E_FAILED | HTTP 503 | `POST /v1/face_type` 面部屏未连接或写入失败（`persisted: false`） | 提醒操作员检查屏连接后重试 |
| E_BUSY | HTTP 503 | `GET /v1/events` 并发事件流达到上限（16 条） | 关闭不再使用的事件流后重连（急停不受影响） |
| E_LINK | MCP 桥 | 连不上机器人（关机、换了网络、证书指纹对不上） | 停止下动作指令；请人检查；证书指纹对不上可能是有人冒充，不要绕过 |
| E_LINK | HTTP 422 | 机器人连得上，但它和核心板之间断了：动作、`list_modules`、`stop_all` 都到不了；链路断 1 s 后核心板自己停下 | 过几秒用 `robot_status` 看 `core_connected`；连上后先看各部位现在的位置再继续（断线前的动作不会接着做）；一直不通就请人检查 |
| E_PAIRING_CLOSED、E_PAIRING_CODE | 配对 | 配对窗口没开或已过期；配对码错 | 这是人要做的事：在机器人背后长按确认键 3 s。agent 不配对 |
| E_TIMEOUT | HTTP 504 | 一次工具调用超过 120 s | 见上表 E_TIMEOUT |

## 收到错误后的固定收尾

1. 不确定是否安全：`stop_all`。
2. `robot_status`：看 `estop`、`safe_stop`、`warnings`、`holding`、`tool_tip_mm`。
3. 拍一张 `head` 的照片，确认周围有没有人和东西。
4. 能自己换方案的（`E_UNREACHABLE`、`E_KEEP_OUT`、`E_LIMIT`）：换方案，先 `dry_run`。
5. 要人处理的（保护停止、倾斜、过流、模块问题、链路断）：用 `face` 写一句短话，对用户说清楚发生了什么、机器人现在是什么状态、需要人做什么，然后停手等。
6. 手里拿着东西出错时，不要擅自松手；先问用户东西往哪放。
