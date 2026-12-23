# 常见任务的步骤

每个任务都从同一个开头开始，下面的步骤里不再重复：

1. `robot_status`：确认 `estop` 为假、`safe_stop` 为空、`warnings` 为空、`modules` 都是 ready。
2. `list_modules`：确认手的类型（夹爪、吸盘、触控笔）和装在哪一侧。
3. `camera_snapshot head`：看周围有没有人，东西在哪。

下面写的距离和高度，凡是没出处的都是"建议值"，按实际情况调整；有出处的数字见 [workspace.md](workspace.md)。每一步都要看返回的 `ok` 和 `alerts`（有新告警先处理），失败就按 [errors.md](errors.md) 处理，不要接着往下做。每次 `arm_reach` 真下发前都先 `dry_run=true`：它不动、不报错，`reachable` 为假就读 `problem` 和 `hint`，换点或挪底盘，不要硬下。

## 一、看一圈

目的：不动身体，把周围看清楚。

1. 开头三步。
2. `look {"yaw": -60, "pitch": -10}`，然后 `camera_snapshot {"camera":"head"}`。
3. 依次对 yaw = -30、0、30、60 重复（yaw 正向左；范围 -90…90，pitch 范围 -35…35）。
4. 需要抬头看高处：`look {"yaw":0,"pitch":20}` 再拍。
5. 回正：`look {"yaw":0,"pitch":0}`。
6. 照片如果是全黑（返回里有 `note`），可能是隐私面（F2）的遮板合上了或镜头被挡；告诉用户，不要自己判断"没有东西"。
   拍照返回 `E_BUSY` 是配对窗口开着（最长 120 s）：等它结束再拍，别去读屏上的码。
7. 回报：每个方向看到了什么，哪里有人、有可够到的东西。

调用数：约 12 次，在 10 s 限频窗口之内分开做，不要连发。

## 二、抓杯子、放下（夹爪 P1）

前提：`list_modules` 里至少一只手是 RWC-HAND-P1。以右臂为例；杯子在左边就用左臂（所有 x 取负）。

### A. 杯子在低台上（离地 23–33 cm，朝下抓）

1. 开头三步。`arm_pose {"arm":"right","pose":"ready"}`。
2. `look_at` 对准杯子，拍照，估计杯子在机器人坐标里的位置（x、y、z）。
3. 让杯子落在右肩前：x 约 +176，y 约 100–150（朝下在 23–33 cm 高时可在肩前 1–20 cm）。差得多就 `move_base` 小步挪（每次先拍照），只用 `forward_mm` / `left_mm`，每次不超过几十厘米。
4. `hand_open {"hand":"right","width_mm":56}`（比杯子宽就行）。
5. 先 `dry_run`：`arm_reach {"arm":"right","x":..,"y":..,"z":..,"approach":"down","dry_run":true}`，z 用杯子比抓取点高约 50 mm 的值（建议）。`reachable` 为假就换位置，不要硬下；上方的点也要在朝下的范围里（23–33 cm 高时肩前 1–20 cm，再高只在肩前 13–22 cm）。
6. 真下发同一个点；再对抓取点 z 下发一次（先到上方，再下降，一步一看）。
7. 拍腕部照片（`right_wrist`）确认杯子在两指之间。
8. `hand_grasp {"hand":"right","force_n":8}`（默认 8 N，上限 15 N，不要一上来就加力）。
9. 看返回的 `result.holding`：假就是没抓到，`hand_open` 后调位置重来；真才继续。
10. 抬起：`arm_reach` 到比抓取点高约 50 mm 的点（`down`），或 `arm_pose ready`。持物时臂速自动降到 30 deg/s。
11. 移到放置点（见"搬东西走几步"），或原地放回：下降到放置点，`hand_release`。
12. `robot_status` 确认 `holding` 为假；`arm_pose {"arm":"right","pose":"ready"}` 再 `rest`；拍照确认杯子放好了。

### B. 杯子在 72–76 cm 的书桌上（朝前抓）

只能从正面夹至少 6 cm 高的东西，尖端在肩前 27–37 cm（肩高 60.5 cm，桌面高于肩）。底盘进不了桌下时最多够到桌边往里约 15 cm；能进去时约 25 cm，到头（头半径 10 cm）碰到桌沿为止。

1. 开头三步；`arm_pose ready`。
2. 机器人正对桌沿，杯子落在某只臂前面：x 约 ±176，尖端 y 270–370 mm（肩前 27–37 cm），z 到 770 mm。测试里验证过的点：(176, 330, 740)。
3. `dry_run`：`arm_reach {"arm":"right","x":176,"y":330,"z":740,"approach":"forward","dry_run":true}`。
4. 先到杯子前方一小段的点（建议约 50 mm，但 y 不要小于 270，否则够不到，那就先 `move_base` 退后一点），再向前到抓取点。
5. 之后同 A 的 7–12。夹持时手腕不要碰桌面。

## 三、用触控笔点屏幕

前提：`list_modules` 里某一侧腕口是 RWC-TOOL-T1，并且工具列表里有 `tap_at`。下面以左臂为例。

1. 开头三步。
2. 请用户确认：屏幕摆在规定位置（竖放：离地 500–700 mm、该臂正前方 350–380 mm；平放：250–320 mm 高的小台上、肩前 120–170 mm）。没摆对就请用户摆，不要自己去推。
3. 把屏幕上的目标点换算成机器人坐标。需要知道屏幕表面的位置和屏幕的物理大小，这些要问用户或量；不会算就说不会，不要猜。
4. `arm_pose {"arm":"left","pose":"ready"}`。
5. 先点一个无害的位置试一次（例如屏幕空白处或用户指定的测试按钮）：`tap_at {"arm":"left","x":-176,"y":370,"z":600,"surface":"upright"}`。
6. 拍照，让用户确认点到了预期的位置。位置不对就修正坐标，不要加大力气。
7. 需要长按：`hold_ms` 给 600（范围 40…1500，默认 80）。
8. 点完一串后 `arm_pose {"arm":"left","pose":"ready"}`，再 `rest`。

平放的手机：`tap_at {"arm":"left","x":-176,"y":150,"z":300,"surface":"flat"}`。

不点的东西：付款、转账、删除、发送、确认订单、输入或确认密码、同意条款。这些要用户自己点，或者用户明确说"点这个"并看着。

## 四、搬东西走几步

前提：已经抓住了东西（见"抓杯子"），`holding` 为真。

1. `robot_status`，确认 `hands.<侧>.holding` 为真。
2. 臂收到身前：`arm_pose ready`。长时间前伸持物扭矩大（S1 前伸持 300 g 只能保持几秒到十几秒）。
3. 看前面的路：`camera_snapshot head`；有人或障碍就停，等人让开。
4. `move_base {"forward_mm":300,"left_mm":0,"turn_deg":0}`。持物时车速自动降到 80 mm/s，返回里有 `note`。一次最多 1000 mm、180°，建议更小。
5. 每走一段：拍照，`robot_status` 看 `holding` 和 `base.tilt_deg`、`warnings`。`holding` 变假就是掉了：停下，告诉用户。
6. 到了放置点：下降（`arm_reach`，先 `dry_run`），`hand_release`，`robot_status` 确认 `holding` 为假。
7. 退回：`arm_pose ready`，`arm_pose rest`；需要再走远，臂先回 `down`（行进中最稳）。
8. 回报：走了多远、东西放在哪、有无异常。

注意：倾斜超过 5° 不许伸臂，超过 6° 不许开车；报 `E_TILT` 就停下请人看。

## 五、出错后怎么收尾

1. 先停：`stop_all`。（任何时候都能用。）
2. `robot_status`：读 `estop`、`safe_stop`、`warnings`、`holding`、臂的 `tool_tip_mm`。
3. `camera_snapshot head`（必要时腕部）：看周围有没有人、东西在哪。
4. 分情况：
   - **急停、保护停止、倾斜、过流、模块出问题、链路断**：不再下任何运动指令。恢复要人在机器人跟前：operator 发 `rwc resume`，再在 10 s 内按背部确认键；你不能恢复。只有 `host_timeout`（链路刚断过）会在链路恢复后自己解除，之后被中止的动作要重新下。用 `face` 写"需要人帮忙"，对用户说：发生了什么（错误码和 message）、机器人现在的状态（臂在哪、手里有没有东西、有没有人受影响）、需要人做什么（检查、旋开急停、让 operator 恢复）。然后等。
   - **`E_UNREACHABLE` / `E_KEEP_OUT` / `E_LIMIT` / `E_PAYLOAD`**：这是计划问题。回到 `ready`（`arm_pose ready`；如果它也被拒绝，就不动，报告），换点或换 `approach`，先 `dry_run`。
   - **`E_CONFIRM`**（10 s 内没人按确认键）：不要循环重试。用 `face` 写"请按背部确认键"，对用户说清楚要谁在哪按，等人回话。
   - **`alerts` 里有新告警**（例如 `auto_retract` / `auto_retract_blocked`：臂过载或过温已先停臂并尝试安全收回 `rest`；若报 `auto_retract_blocked` 表示路径受阻已保持停止）：先读 `event`、`data`，`robot_status` 看 `load_max_pct`、`temp_max_c`，让臂凉一会儿再动（受阻时请人现场处理）。
   - **没抓到**（`holding` 为假）：`hand_open`，看腕部照片，调位置再试一次；两次不行就告诉用户。
   - **手里拿着东西出错**：不要擅自松手；先问用户东西往哪放。
5. 把机器人放到安全的收尾状态（只在没有保护停止、周围没人受影响时）：手里没东西，两臂 `ready` 再 `rest`（行进前用 `down`），头 `look {"yaw":0,"pitch":0}`，`face {"expression":"neutral"}`。
6. 最后总结：做完了什么、没做完什么、现在机器人在什么状态、需要用户做什么。

不要在收尾时"再试一次大一点的力气"或"换一个办法绕过去"。
