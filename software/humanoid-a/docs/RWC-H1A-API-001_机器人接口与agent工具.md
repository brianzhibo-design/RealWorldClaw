# 机器人接口与 agent 工具

| 项目 | 内容 |
|---|---|
| 文档号 | RWC-H1A-API-001 |
| 版本 | 0.1 |
| 日期 | 2026-12-14 |
| 状态 | 草案：在电脑上用模拟器和固件对照测过，未上真机 |
| 接口版本 | `rwc-h1a/1`（见 `rwc_h1a/server.py` 的 `API_VERSION`） |
| 配套文档 | RWC-H1A-NET-001《联网与配对》 |

## 前言

使命：让每个 AI 拥有身体。

本文给要操控 RWC-H1A 的 agent 和程序用：怎么接上、有哪些接口、有哪些工具、坐标怎么定、哪些指令会被安全层拦下、出错了怎么办。联网和配对见 NET-001。

事实出自软件包源码，括号里标出处，路径相对软件包根目录。本文的回复示例只保留关键字段，字段名和结构取自模拟器（`robotd --sim`）实际返回，数值只是示意。真机上 `result` 里的具体字段由核心板固件给出，**未实测**。

约定：

- 距离单位毫米（mm），角度单位度（deg），速度单位 mm/s 或 deg/s。
- 所有 JSON 用 UTF-8。
- 角色：observer（只看）、agent（能动）、operator（人，能管理）。高的包含低的。

---

## 1. 三种接法，外加一个 Python 客户端

| 接法 | 谁用 | 在哪运行 | 要点 |
|---|---|---|---|
| MCP 桥 `rwc-mcp` | 支持 MCP 的 agent 客户端 | 电脑 | 标准输入输出，JSON-RPC 2.0，一行一条 |
| HTTPS 接口 | 自己写的程序、curl | 任意能连机器人的机器 | `https://主机:8443/v1/...`，令牌放在请求头 |
| 命令行 `rwc` | 人，调试 | 电脑 | 子命令见 1.3 |
| Python 客户端 `RobotAPI` | 自己写的 Python 程序 | 电脑 | 带证书指纹固定，见 1.4 |

四种接法最后都走同一套 HTTPS 接口，权限由令牌的角色决定。

### 1.1 MCP 桥

见 `rwc_h1a/mcp_server.py`。桥在电脑上运行，不在机器人上。它通过标准输入输出和 agent 客户端说 MCP，再用 HTTPS（令牌加证书指纹固定）去调机器人。

启动：

```
rwc-mcp --robot rwc-h1a-1a2b          # 用 robots.json 里配好的这一台
rwc mcp --robot rwc-h1a-1a2b          # 同上（命令行的子命令）
rwc-mcp --url https://rwc-h1a-1a2b.local:8443 --token-file ~/.config/rwc/tok --fingerprint AA:BB:...
RWC_TOKEN=rwc_... rwc-mcp --url https://rwc-h1a-1a2b.local:8443 --fingerprint AA:BB:...
```

参数：

| 参数 | 含义 |
|---|---|
| `--robot` | `robots.json` 里的名字；不填用默认（也可用环境变量 `RWC_ROBOT`） |
| `--url` | 机器人地址。给了 `--url` 就不读 `robots.json` |
| `--token` | 令牌（兼容保留；命令行参数可能被同机 `ps` 看到，优先用 `--robot`、`--token-file` 或 `RWC_TOKEN`） |
| `--token-file` | 从文件读取令牌（去掉首尾空白；不能与 `--token` 同时指定） |
| `RWC_TOKEN`（环境变量） | 未传 `--token` / `--token-file` 时从该环境变量读取令牌 |
| `--fingerprint` | HTTPS 证书指纹；`--url https://` 时**必填**，缺省拒绝连接（本机 `http://` 不需要） |
| `--insecure-no-pin` | 明确跳过 HTTPS 证书指纹校验（不安全，仅调试用） |

给“支持 MCP 的 agent 客户端”的配置示例（字段名以各客户端的文档为准，下面是常见写法）：

```json
{
  "mcpServers": {
    "rwc-h1a": {
      "command": "rwc-mcp",
      "args": ["--robot", "rwc-h1a-1a2b"]
    }
  }
}
```

不要用 `--url/--token` 的写法，除非没办法：它会把令牌明文写进客户端的配置文件。优先先用 `rwc pair` 配好，再用 `--robot`。

桥的行为：

| 项目 | 内容 |
|---|---|
| 支持的 MCP 协议版本 | `2025-06-18`、`2025-03-26`、`2024-11-05`；客户端要的版本不在其中时回 `2025-06-18` |
| 声明的能力 | `tools`（`listChanged` 为真）和 `logging` |
| 支持的方法 | `initialize`、`notifications/initialized`、`ping`、`logging/setLevel`、`tools/list`、`tools/call`；其他请求回错误 `-32601`。也接受 2025-03-26 的批量（数组）。`logging/setLevel` 只回空结果，桥不按级别过滤，下面的告警通知照常转发 |
| `tools/list` | 向机器人取 `GET /v1/tools`（最多等 10 秒，在后台线程里等，不耽误 `stop_all`）。返回的是这个令牌的角色能用的工具，以及当前插着的模块能提供的工具 |
| `tools/call` | 对应 `POST /v1/tools/<name>`。在有界后台线程（默认最多 8 个并发，由 `out_lock` 串行写标准输出）中并发派发，不会阻塞后续请求；**`stop_all` 不占并发槽、总是立刻独立派发**（即使慢动作占满槽位也会立即下发，客户端超时 5 秒）。超过并发上限的普通调用回 `isError: true`（`E_BUSY`）。返回 `content`：第 0 项是结果的 JSON 文本；如果结果带图像（`camera_snapshot`），再加一项 `type: image`。`isError` 为真表示机器人拒绝了或出错了，文本里是 `code`、`message`、`hint`。成功的结果里如果有 `alerts`（见 3.2），也在这段 JSON 里 |
| 连不上机器人 | `tools/call` 返回 `isError` 为真，`code` 为 `E_LINK`，建议是“机器人可能关机或换了网络；人工检查前不要继续下动作指令。”（桥自己生成的）。机器人连得上、但它和核心板之间断了，也是 `E_LINK`，由机器人给，见 2.1 和第 6 节 |
| 工具表变化 | 桥在后台订阅 `/v1/events`；收到 `tools_changed` 事件后（客户端已经发过 `notifications/initialized`），向客户端发 `notifications/tools/list_changed`。机器人重启过（`GET /v1/info` 的 `boot` 变了）也发一次，并把事件编号从 0 重新算起。客户端应当重新 `tools/list` |
| 告警通知 | 事件流里 `severity` 为 `warning` 或 `critical` 的事件，转成 `notifications/message`：`level` 取事件的 `severity`，`logger` 是 `rwc-h1a`，`data` 是 `{event, module, severity, data}`（事件没有口名时 `module` 为 `null`）。同样要等客户端发过 `notifications/initialized` |
| 重连 | 事件流断了或连不上，桥等 1、2、4 … 最多 30 秒再重连；收到事件后间隔回到 1 秒 |
| `instructions` | 桥在 `initialize` 的回复里附带一段给 agent 的使用须知（英文加一句中文），要点：这是真机器人；先 `robot_status`，再 `camera_snapshot(head)`，先看再动；坐标单位 mm；够取的建议（朝下只适合低处；书桌比肩高，桌上的东西从正面夹、先把底盘开近、先用 `arm_reach` 的 `dry_run` 查）；优先 `arm_pose`、`arm_reach`，少用 `arm_joints`；每个工具结果里可能带 `alerts`，下一步动作前先读；底盘一次最多 1 m；被拒绝就按 `hint` 改计划；有意外先 `stop_all` 再问人 |

### 1.2 HTTPS 接口

地址 `https://<主机>:8443`，端点见第 2 节。认证头：

```
Authorization: Bearer rwc_xxxxxxxx...
```

机器人用自签名证书。用 curl 时要么加 `-k`（跳过校验，只适合第一次试），要么固定公钥（见第 8 节）。程序里建议用 1.4 的 Python 客户端，它会核对证书指纹。

### 1.3 命令行 `rwc`

见 `rwc_h1a/cli.py`。全局选项：`--robot 名字`。

| 子命令 | 作用 | 角色 |
|---|---|---|
| `rwc pair [主机] [--uri 'rwc://pair?...'] [--port 8443] [--name 本机叫什么] [--as 这台电脑叫什么] [--role agent] [--code 配对码] [--fingerprint 屏上指纹前 16 位] [--http]` | 配对（支持直接传面部屏二维码的 `--uri`，见 NET-001 第 4 节） | 无 |
| `rwc status` | `GET /v1/status` | observer |
| `rwc modules` | `GET /v1/modules` | observer |
| `rwc tools` | 打印本角色能用的工具（名字和说明） | observer |
| `rwc call <工具> [名=值 ...]` | 调用一个工具。值会自动识别成整数、小数、`true`/`false`，否则是字符串；也可以只给一个 JSON 对象：`rwc call arm_pose '{"arm":"right","pose":"ready"}'` | 看工具 |
| `rwc snapshot <head\|right_wrist\|left_wrist> [-o 文件]` | 拍照存文件，扩展名按图像类型取 `.png` 或 `.jpg` | agent |
| `rwc stop` | 立刻停 | observer |
| `rwc resume` | 恢复保护停止；现场的人要在 10 秒内按一下确认键（见 2.10） | operator |
| `rwc bench [--seconds N] [--off]` | 检修模式：感知系统不参与停车，底盘限速 60 mm/s，缺省 120 秒，最长 600 秒。打开要现场按确认键，`--off` 关掉不用按（见 2.10） | operator |
| `rwc events` | 持续打印事件（一行一个 JSON），Ctrl-C 结束 | observer |
| `rwc audit [-n 50]` | 看审计 | operator |
| `rwc tokens [--revoke <id>]` | 列出或吊销令牌 | operator |
| `rwc face-type <F0\|F1\|F2\|F3>` | 换了前壳后告诉机器人（见 2.14） | operator |
| `rwc fingertip <left\|right> <hard\|finray>` | 换了 P1 的指尖后告诉机器人（见 2.15） | operator |
| `rwc robots [--use 名字]` | 列出本机配过的机器人，或改默认 | 无 |
| `rwc doctor [--json] [--repo-root 路径] [--tls-pin 指纹] [--insecure-no-pin]` | 离线自检与点亮前诊断（不联网、不碰硬件；检查 Python 版本、纯标准库、7 份清单摘要、底盘半径 `BASE_R` 一致性、内存安全冒烟、TLS 指纹格式、核心板 `pinout.csv`；无 `FAIL` 退出 0，有 `FAIL` 退出 1） | 无 |
| `rwc base-test --wheels-lifted [--dry-run] [--speed m/s] [--yaw rad/s] [--step-s s]` | 底盘抬升安全点动自检：未传 `--wheels-lifted` 直接拒绝并退出 2（不连机）；须先将 4 轮架在 `M1` 抬升维护支架上悬空 `≥ 20 mm`。`--dry-run` 离线打印 `+x`/`-x`/`+y`/`-y`/`+yaw`/`-yaw` 六步序列；参数钳位 `speed 0.01..0.05`（默认 `0.03`，下发 `speed_mm_s` 遵守 `move_base` 下限 `20 mm/s`）、`yaw 0.05..0.20`（默认 `0.10`）、`step-s 0.1..1.0`（默认 `0.3`）；联机时 `finally` 始终调用 `stop_all`（`POST /v1/stop`）。底盘装了感知系统时，悬空的轮子下面没有地，正常模式不让转，所以先开 60 秒检修模式：发出后 10 秒内要按一下背部确认键，没人按就退出 3；做完自动关掉 | `--dry-run` 无；联机需 `operator`，没装感知系统的底盘 `agent` 也行 |
| `rwc mcp` | 跑 MCP 桥 | 看令牌 |

`rwc pair` 在发出配对码之前先核对证书指纹（见 NET-001 3.4）：

- 有终端：打印证书指纹前 16 位，请你和机器人面部屏幕上的比对，输入 `y` 才继续。
- 没有终端（脚本、agent）：必须加 `--fingerprint <屏上显示的前 16 位十六进制>`；没有终端又不加，命令拒绝执行。
- 给的指纹和连上的证书对不上：报“证书指纹对不上……可能有人冒充机器人，先别配”，不发配对码。
- 发配对码的那条连接钉在刚看到的这张证书上。请求超时 30 秒。
- `--role operator` 时，命令在发出配对码前提醒：10 秒内要在机器人背后短按一下确认键（见 NET-001 4.3）。

`rwc resume` 先在标准错误里打印“请在 10 秒内按一下机器人背部的确认键……”，再发 `POST /v1/resume`。

退出码：成功 0；机器人返回错误 2（打印“失败：…”和“建议：…”）；证书指纹对不上 3；Ctrl-C 130；没确认指纹、没终端又没给 `--fingerprint` 这类命令自己拒绝的情况为 1。

示例：

```
rwc call look_at x=0 y=400 z=720
rwc call arm_reach arm=right x=176 y=330 z=740 approach=forward dry_run=true
```

### 1.4 Python 客户端

见 `rwc_h1a/client.py`，只用标准库。

```python
from rwc_h1a.client import RobotAPI, ApiError, PinError, api_for

api, name = api_for()                       # 读 ~/.config/rwc/robots.json（环境变量 RWC_CONFIG 可改位置）
api, name = api_for("rwc-h1a-1a2b")         # 指定哪一台；也可用环境变量 RWC_ROBOT
api = RobotAPI("https://rwc-h1a-1a2b.local:8443", token="rwc_...", fingerprint="AA:BB:...")
```

| 成员 | 含义 |
|---|---|
| `RobotAPI(url, token=None, fingerprint=None, timeout=130.0, insecure_no_pin=False)` | 构造。`https://` 默认**必须**提供 `fingerprint` 并每次连接核对；缺指纹且未显式设 `insecure_no_pin=True` 时拒绝连接（`PinError`） |
| `info()` | `GET /v1/info` |
| `status()` | `GET /v1/status` |
| `tools()` | `GET /v1/tools` |
| `call(name, args=None)` | `POST /v1/tools/<name>`，返回结果字典（`stop_all` 超时 5 秒，其余用默认 `timeout`） |
| `stop()` | `POST /v1/stop`，超时 5 秒 |
| `request(method, path, body=None, timeout=None, raw=False)` | 通用请求。`raw=True` 且 200 时返回 `(字节, 内容类型)`，取图像用 |
| `events(since=0)` | 生成器，逐条产出事件字典；连接断了就结束，调用方自己重连 |
| `seen_fingerprint` | 最近一次连接看到的证书指纹 |
| `ApiError` | 机器人返回非 200。`.status` 是 HTTP 状态码，`.body` 是回复的 JSON（`code`、`message`、`hint`） |
| `PinError` | 指纹对不上、`https://` 缺指纹（且未设 `insecure_no_pin=True`），或对非本机地址使用了明文 `http` |

---

## 2. HTTPS 接口

### 2.1 通则

（见 `rwc_h1a/server.py`）

- 协议 HTTP/1.1 over TLS（最低 TLS 1.2），默认端口 8443。
- 回复一律 `Cache-Control: no-store`；JSON 回复的 `Content-Type` 是 `application/json; charset=utf-8`。
- 请求体最大 64 KiB（`MAX_BODY`），必须是 JSON 对象，没有请求体时按 `{}` 处理。
- 除 `GET /v1/info` 和 `POST /v1/pair` 外，都要认证头。令牌必须以 `rwc_` 开头。
- 出错的回复格式统一：

```json
{"ok": false, "code": "E_LIMIT", "message": "yaw=150 超出 -90…90", "hint": "改到范围内。"}
```

  例外：`DELETE /v1/tokens/<id>` 找不到时只回 `{"ok": false}`。
- 成功的回复是 JSON 对象，工具调用的回复里有 `"ok": true`。
- 动作类工具等动作做完才返回，所以一次调用可能要几秒到几十秒。服务器为一次工具调用最多等 120 秒，超过回 504 `E_TIMEOUT`（动作本身可能还在进行，先 `robot_status` 看一眼，必要时 `stop_all`）；`/v1/resume` 最多等 15 秒（超时按 409 回，见 2.10）；`/v1/stop` 最多等 5 秒，`/v1/status`、`/v1/modules` 最多等 60 秒，这两处超时按 500 `E_INTERNAL` 回，消息可能为空（读代码得出，未专门测）。
- 认证失败（401）写一条审计（`tool` 为 `auth`，记来源地址和路径），同一来源地址 60 秒内只记一条（不锁定、不限次数）。`POST /v1/pair` 复用同一按 IP 60 秒审计合并机制，并额外按 IP 限流（见 2.13）。
- 不支持的方法（例如 `PUT`）由标准库回 501，回复不是 JSON（未专门测过）。

### 2.2 端点总表

| 方法 | 路径 | 角色 | 说明 |
|---|---|---|---|
| GET | `/v1/info` | 不需要 | 名字、型号、证书指纹、配对窗口是否开着、本次启动的 `boot` |
| POST | `/v1/pair` | 不需要（要配对码） | 配对，换令牌（见 NET-001 4.3） |
| GET | `/v1/status` | observer | 等同于工具 `robot_status` |
| GET | `/v1/modules` | observer | 等同于工具 `list_modules` |
| GET | `/v1/tools` | observer | 本角色能用的工具表和版本号 |
| POST | `/v1/tools/<name>` | observer 起；真正要求看工具 | 调用一个工具 |
| GET | `/v1/camera/<camera>.jpg`（模拟器是 `.png`） | agent | 直接取一张图像 |
| GET | `/v1/events` | observer | 事件流 |
| POST | `/v1/stop` | observer | 立刻停 |
| POST | `/v1/resume` | operator | 恢复保护停止（要现场按确认键） |
| POST | `/v1/bench` | operator | 开关检修模式（打开要现场按确认键，见 2.10） |
| POST | `/v1/face_type` | operator | 告诉机器人换了哪种面（见 2.14） |
| POST | `/v1/fingertip_kit` | operator | 告诉机器人 P1 换了哪种指尖（见 2.15） |
| GET | `/v1/audit` | operator | 审计日志的末尾若干行 |
| GET | `/v1/tokens` | operator | 令牌列表 |
| DELETE | `/v1/tokens/<id>` | operator | 吊销令牌（写审计） |

任何其他路径：404 `E_NOT_FOUND`，消息是“没有 <路径>”。

### 2.3 `GET /v1/info`

无需令牌。

```json
{"name": "rwc-h1a-1a2b", "api": "rwc-h1a/1", "model": "RWC-H1A", "simulated": false,
 "fingerprint": "AA:BB:...:FF", "pairing_open": false, "boot": "9f3a1c2e"}
```

| 字段 | 含义 |
|---|---|
| `name` | 机器人名字，默认是主机名 |
| `api` | 接口版本 |
| `model` | 固定 `RWC-H1A` |
| `simulated` | 是否是模拟器 |
| `fingerprint` | 证书指纹；模拟器（不加密）为 `null` |
| `pairing_open` | 配对窗口现在是否开着（保留用于 `rwc pair` 未开窗提示与既有接口/测试契约；局域网轮询叠加 `POST /v1/pair` 按 IP 限流约束，见 NET-001 4.3、6.5） |
| `boot` | 本次守护进程启动时随机生成的 8 位十六进制；机器人重启后会变。事件里也带它（见 7.2），客户端用它判断机器人是否重启过 |

### 2.4 `GET /v1/status`、`GET /v1/modules`

角色 observer。回复和工具 `robot_status`、`list_modules` 的回复一样，见 3.3.1、3.3.2。

可能的错误：401 `E_AUTH`。

### 2.5 `GET /v1/tools`

角色 observer。回复的工具表只含这个角色能用、并且当前模块配置下有意义的工具（例如没插底盘就没有 `move_base`）。

```json
{"tools": [{"name": "look", "description": "Turn the head. yaw + = to the robot's left, pitch + = up. 转头。",
            "inputSchema": {"type": "object", "properties": {"yaw": {"type": "number", "description": "deg", "minimum": -90, "maximum": 90},
                                                              "pitch": {"type": "number", "description": "deg", "minimum": -35, "maximum": 35}},
                            "required": ["yaw", "pitch"], "additionalProperties": false}}],
 "version": 3}
```

- `inputSchema` 是 JSON Schema，只用到 `type`、`enum`、`minimum`、`maximum`、`required`、`maxLength`、`additionalProperties`。
- `version` 每次模块变化后加 1；和事件 `tools_changed` 里的 `data.version` 一致。
- observer 只能看到 `robot_status`、`list_modules`、`stop_all`。
- 模块生成的工具（见 3.5）只对 agent 及以上列出，名字前缀 `p<口号>_`，描述前加 `[口名]`。

### 2.6 `POST /v1/tools/<name>`

角色：服务器只要求 observer，真正的要求由工具决定（见 3.1 的“角色”列）。角色不够时回 **422** `E_PERMISSION`（不是 403），消息“<角色> 角色不能调用 <工具>”，建议“需要 agent 角色的令牌。”。

请求体：

```json
{"args": {"yaw": 20, "pitch": 0}}
```

`args` 必须是对象；没有参数的工具可以省略（或给 `{}`）。

成功（200）：

```json
{"ok": true, "result": {"yaw": 20.0, "pitch": 0.0}}
```

- `ok` 之外的字段由工具决定，见第 3 节。
- 如果核心板把某个参数钳到了上限，回复里会多一个 `note`：“部分参数超过上限，已按上限执行：…”。这不是错误。
- 回复里可能有 `alerts`：这个调用者上次调用以来新出现的告警，见 3.2。
- 拍照工具的回复里，图像放在 `image_base64`，另有 `mime`、`info`。

错误：HTTP 422，格式见 2.1。常见的 `code` 见第 6 节。例外：请求体不合法或 `args` 不是对象回 400 `E_PAYLOAD`；没令牌 401 `E_AUTH`；服务器等了 120 秒工具还没做完回 504 `E_TIMEOUT`。

### 2.7 `GET /v1/camera/<name>`

角色 agent。路径是 `/v1/camera/<camera>.jpg`，`<camera>` 是 `head`、`right_wrist`、`left_wrist`。扩展名可以是 `.jpg`、`.jpeg`、`.png` 或不写；别的扩展名回 404 `E_NOT_FOUND`。扩展名不决定格式：回复的 `Content-Type` 以实际图像为准（真机是 `image/jpeg`，模拟器是 `image/png`，所以模拟器上要取 `.png`）。

成功（200）：回复体就是图像字节。工具里的 `note`（例如“画面几乎全黑”的提示）放在回复头 `X-RWC-Note` 里，内容是 URL 编码的（头里只能放 ASCII，取回来要解码）；没有 `note` 时没有这个头。`info` 在这条路径里拿不到，需要就用 `camera_snapshot` 工具。

错误：摄像头名不对 422 `E_PAYLOAD`；该侧没有模块 422 `E_NO_MODULE`；取图失败 422 `E_INTERNAL`；配对窗口开着时（operator 除外）422 `E_BUSY`；等等，同 3.3.5。

### 2.8 `GET /v1/events?since=<id>`

角色 observer。事件流，格式是 Server-Sent Events（`Content-Type: text/event-stream`）。细节见第 7 节。

| 参数 | 含义 |
|---|---|
| `since` | 只要编号大于它的事件。默认 0，即缓冲区里现有的全部（最多 500 条）。必须是不小于 0 的整数，否则 400 `E_PAYLOAD`。比机器人当前的最新编号还大（机器人重启过，编号从头算）时，服务器从 0 开始给 |

服务器每 15 秒在没有新事件时发一行 `: keepalive`；每次心跳或推送事件前会复查令牌是否有效，令牌被 `DELETE /v1/tokens/<id>` 吊销后会立即唤醒并关闭连接。并发事件流上限为 `16` 条（`MAX_SSE`，避免占满工作线程池影响 `POST /v1/stop`），超出回 503 `E_BUSY`。回复头里有 `Connection: close`。

### 2.9 `POST /v1/stop`

角色 observer（任何配了对的角色都能按急停）。请求体可空。

```json
{"ok": true, "stopped": ["head", "right_arm", "left_arm", "base", "right_hand", "left_hand"]}
```

`stopped` 是被停下的模块口名。这个调用不受限速约束，也不要求参数检查。

### 2.10 `POST /v1/resume`

角色 operator。请求体可空。

```json
{"ok": true, "result": {"op": "resume", "code": 0}}
```

恢复保护停止。核心板检查通过后，要**现场的人在 10 秒内短按一下机器人背部的确认键**才真正恢复；没人按就不恢复。面部屏会提示，`rwc resume` 也会先打印“请在 10 秒内按一下机器人背部的确认键……”。服务器为这次调用最多等 15 秒。agent 令牌得到 403 `E_PERMISSION`，**agent 永远不能自己恢复保护停止**。

没恢复成功时回 **409**（不是 422），`code` 是核心板的错误名，`message` 为“没有恢复：…”，并带 `hint`：

| `code` | 原因 | `hint` |
|---|---|---|
| `E_SAFE_STOP` | 急停还按着，或电量太低（核心板拒绝） | 急停还按着、电量太低时不能恢复；先到现场处理。 |
| `E_CONFIRM` | 10 秒内没有人按确认键 | 要人在机器人跟前，10 秒内按一下背部确认键。 |
| `E_LINK` | 核心板断线 | 同第 6 节的 `E_LINK` |
| 其他（等待超时 `E_TIMEOUT`、`E_CORE` 等） | 链路或核心板问题 | 同 `E_SAFE_STOP` 那一句 |

成功和失败都写审计（`tool` 为 `resume`，失败时带 `code`）。

只是通信超时（`host_timeout`）造成的保护停止，链路恢复后核心板自己解除，不需要调这个接口。

急停本身坏了（按下了 12 V 却没断，或没按却断了）时也不恢复，`message` 写着哪里不对；查好后完整地按一次、旋开一次急停才行（见 PR-001 第 9.5 节）。

**检修模式 `POST /v1/bench`**：角色 operator。请求体 `{"seconds": 0–600}`，不给就是 120；0 是关掉。

```json
{"ok": true, "result": {"op": "bench", "code": 0, "seconds": 120.0}}
```

检修模式里避障、防跌落、防撞圈都不参与停车，底盘限速 60 mm/s。只在两种时候用：把机器人架起来试轮子（边沿传感器下面没有地，正常模式不让转）；传感器坏了，要把机器人挪开。打开时现场的人要在 10 秒内按确认键，没人按回 409 `E_CONFIRM`；底盘口没有就绪的模块回 409 `E_NO_MODULE`；`seconds` 超出范围回 400 `E_PAYLOAD`。到时间自己关。agent 令牌得到 403。成功和失败都写审计。

### 2.11 `GET /v1/audit?n=<行数>`

角色 operator。`n` 默认 100，必须是 1–1000 的整数，否则 400 `E_PAYLOAD`。

```json
{"audit": [{"who": "my-agent", "role": "agent", "tool": "look", "args": {"yaw": 5, "pitch": 0}, "ok": true, "ms": 312, "ts": "2026-12-13T21:00:00+0800"}]}
```

失败的调用多一个 `code`。除了工具调用，还记 `resume`、配对（`tool` 为 `pair`）、吊销令牌（`revoke`）、换面（`face_type`）、换指尖（`fingertip_kit`）和认证失败（`auth`，见 2.1）。配对码不记。日志满 5 MB 换文件，只留一份旧的，详见 NET-001 6.4。

### 2.12 `GET /v1/tokens`、`DELETE /v1/tokens/<id>`

角色 operator。

```json
{"tokens": [{"id": "a1b2c3d4", "name": "my-laptop", "role": "agent", "created": "2026-12-13T21:00:00+0800", "last_used": null}]}
```

吊销：200 `{"ok": true}`；编号不存在 404 `{"ok": false}`。两种结果都写审计（`tool` 为 `revoke`，`args` 里是编号，`ok` 随结果）。

### 2.13 `POST /v1/pair`

见 NET-001 4.3。要点：按来源 IP 限流（同 IP 最多 1 个并发、60 秒内最多 5 次失败尝试，超限回 **429** `E_RATE` 并附 `Retry-After`，防并发刷关配对窗）；失败与限流审计按 IP 每 60 秒最多记一条（防刷爆日志）；配对码一提交就先“认领”，窗口随即关闭（一次长按只配一次）；要 `operator` 角色时，机器人还要现场的人在 10 秒内短按确认键，没按回 403 `E_CONFIRM`，不发令牌（成功与 `E_CONFIRM` 均记审计，不含配对码）；成功后推一条 `paired` 事件（见 7.3）。

### 2.14 `POST /v1/face_type`

角色 operator。换了前壳（F0 标准面罩、F1 全屏面、F2 隐私面、F3 开放面）后告诉机器人，屏幕按这个面型排版。

```json
{"face": "F2"}
```

成功（200）：

```json
{"ok": true, "face": "F2", "persisted": true}
```

- `face` 不是 `F0`…`F3`：400 `E_PAYLOAD`；agent 令牌：403 `E_PERMISSION`。
- `FaceLink` 写命令后会读回一行应答并校验（超时 0.5 秒；断线时关闭旧 fd 并尝试重连）。屏未连接或写入失败（例如 `nvs write failed`、应答超时）时**不再静默回 200**，而是回 **503**（`ok: false`、`persisted: false`、`code` 为 `E_NO_MODULE` 或 `E_FAILED`），保持原面型号不变、不推 `face_changed` 事件，并写 `ok: false` 审计。
- 成功后推一条 `face_changed` 事件（`data.face`），并写审计（`tool` 为 `face_type`）。
- 面型号存在屏板的闪存里，重启也记得。`/etc/rwc/robot.json` 里写了 `face_type` 时，守护进程每次启动以配置为准：和屏里记的不同就改写屏里的（见 NET-001 2.5）。
- 命令行：`rwc face-type F2`。当前面型号在 `robot_status` 的 `face` 里。

### 2.15 `POST /v1/fingertip_kit`

角色 operator。P1 夹爪换了指尖（硬指 `hard` / 软指 `finray`）后告诉机器人。上位机以 human 身份调夹爪的 `set_fingertip_kit`（PR-001 第 9 节；agent 调不了），手把套件记在自己的状态里。

```json
{"hand": "right", "kit": "finray"}
```

成功（200）：

```json
{"ok": true, "hand": "right", "kit": "finray"}
```

- `hand` 不是 `left` / `right`，或 `kit` 不是 `hard` / `finray`：400 `E_PAYLOAD`；agent 令牌：403 `E_PERMISSION`；这只手上没有就绪的 P1：422 `E_NO_MODULE`。
- 生效后，上位机**立即**同步本地缓存（无需等 10 Hz 遥测），`robot_status` 的 `hands.<侧>.fingertip_kit` 立即变成新值；抓取中心按它换算（硬指 108.5 mm，软指 120 mm），软指时 `hand_grasp` 的力按 8 N 封顶（上位机与核心板固件双层限制）。
- 推一条 `fingertip_kit_changed` 事件（`data.hand`、`data.kit`），并写审计（`tool` 为 `fingertip_kit`）。
- 套件记在夹爪里（核心板侧状态）；夹爪拔下再插上，回到默认 `hard`，要重新设。
- 命令行：`rwc fingertip right finray`。

---

## 3. 工具

### 3.1 工具总表

出处：`rwc_h1a/robot.py` 的 `TOOLS`。“会动”指会让机器人的某个部分运动；运动类工具也受每秒 5 条的限速（见第 5 节）。

| 工具 | 做什么 | 参数（单位，范围，默认） | 角色 | 会动 |
|---|---|---|---|---|
| `robot_status` | 一次看全机器人状态 | 无 | observer | 否 |
| `list_modules` | 各口装了什么模块、各有哪些工具 | 无 | observer | 否 |
| `look` | 转头 | `yaw`（deg，-90…90，+ 向机器人左）、`pitch`（deg，-35…35，+ 向上），都必填 | agent | 是 |
| `look_at` | 让头部摄像头对准一个点 | `x`（mm，-700…700）、`y`（mm，-700…900）、`z`（mm，0…1200），都必填 | agent | 是 |
| `camera_snapshot` | 拍一张照片 | `camera`：`head`、`right_wrist`、`left_wrist` | agent | 否 |
| `move_base` | 底盘相对移动 | `forward_mm`（-1000…1000）、`left_mm`（-1000…1000）、`turn_deg`（-180…180，+ 左转）三个必填；`speed_mm_s`（20…120，默认 120） | agent | 是 |
| `arm_pose` | 手臂到命名姿态 | `arm`：`right`/`left`；`pose`：`rest`、`down`、`ready`、`reach`、`table`、`handover`、`hold`、`wave` | agent | 是 |
| `arm_reach` | 工具尖端到一个点 | `arm`、`x`（-700…700）、`y`（-700…900）、`z`（0…1200）必填；`approach`：`down`/`forward`/`any`，默认 `any`；`dry_run`：布尔，默认 `false` | agent | 是（`dry_run` 为真时否） |
| `arm_joints` | 直接给五个关节角 | `arm` 和 `s1`…`s5`（deg）都必填：s1 -20…120，s2 -70…5，s3 0…105，s4 -90…90，s5 -150…150 | agent | 是 |
| `hand_open` | 张开夹爪到指定宽度，或停吸 | `hand`；`width_mm`（0…56，默认 56） | agent | 是 |
| `hand_grasp` | 夹到设定力，或吸到密封 | `hand`；`force_n`（N，1…15，默认 8） | agent | 是 |
| `hand_release` | 松手 | `hand` | agent | 是 |
| `tap_at` | 用触控笔点一下屏幕 | `arm`、`x`、`y`、`z` 必填；`surface`：`upright`（默认）/`flat`；`hold_ms`（ms，40…1500，默认 80） | agent | 是 |
| `face` | 面部表情和短字 | `expression`（见下）、`text`（最长 64 字），都可选 | agent | 否 |
| `say` | 通过头部喇叭说一句话 | `text`（最长 200 字），必填 | agent | 否（出声） |
| `stop_all` | 立刻停下所有动作 | 无 | observer | 否（它让别的停下） |

表情 `expression` 可取：`neutral`、`happy`、`thinking`、`surprised`、`sad`、`listening`、`speaking`、`sleep`、`error`（见 `rwc_h1a/face.py` 的 `EXPRESSIONS`）。

`arm`、`hand` 取 `right` 或 `left`，是**机器人自己的左右**。

工具是否出现在工具表里，还要看模块（见 `rwc_h1a/robot.py` 的 `_tool_available`）：

| 工具 | 出现的条件 |
|---|---|
| `look`、`look_at` | 头部口有就绪的模块 |
| `move_base` | 底盘口有就绪的模块 |
| `arm_*` | 至少一条臂就绪 |
| `hand_*` | 至少一个腕口上是夹爪（hand-p1）或吸盘手（hand-v1） |
| `tap_at` | 至少一个腕口上是触控笔（tool-t1） |
| （无新增工具） | 通用腕座（tool-g1，`RWC-TOOL-G1`）为无源 `1/4″-20` 快拆座（仅含识别芯片与可选腕口 USB 2.0 透传，无动作，不暴露 `hand_*` 或 `tap_at`；固件对 `tool-t1`/`tool-g1` 等无源工具保持腕口 12 V 断开，仅开 5 V，硬件仍建议对 B2 12 V 焊盘做物理绝缘） |
| 其余 | 一直有 |

调用一个不在表里的工具：`E_UNKNOWN_TOOL`；调用在表里、但对应那一侧没有模块：`E_NO_MODULE`。

参数检查：缺必填项、多了没定义的参数、类型不对、枚举值不对、字符串太长，回 `E_PAYLOAD`；数值超出范围回 `E_LIMIT`（**不会自动钳到范围内**）。

### 3.2 工具的通用返回

| 字段 | 含义 |
|---|---|
| `ok` | 成功恒为 `true` |
| `result` | 核心板返回的动作结果（动作类工具） |
| `note` | 提示。出现时请读 |
| `alerts` | 这个调用者（按令牌的名字算）上次调用以来新出现的 `warning`、`critical` 事件，最多 5 条，没有新的就没有这个字段。每条有 `event`、`module`、`severity`、`data`、`age_s`（几秒前）。每个调用者的第一次调用不带（只看之后新出的）；出错的回复里也没有。下一步动作前先读 |

### 3.3 逐个工具

调用示例用命令行写法；HTTPS 的写法是 `POST /v1/tools/<名字>`，请求体 `{"args": {...}}`。

#### 3.3.1 `robot_status`

一次返回机器人状态。**每次开始前先调一次。**

```
rwc call robot_status
```

```json
{"ok": true, "robot": "rwc-h1a-1a2b", "simulated": false, "battery_v": 12.1, "estop": false, "safe_stop": [], "face": "F0",
 "core_connected": true,
 "modules": {"head": {"model": "RWC-H1A-HEAD", "state": "ready"}, "right_arm": {"model": "RWC-H1A-ARM", "state": "ready"},
             "left_arm": {"...": "..."}, "base": {"...": "..."}, "right_hand": {"...": "..."}, "left_hand": {"...": "..."}},
 "head": {"yaw": 0.0, "pitch": 0.0},
 "arms": {"right": {"joints": {"s1": 10.0, "s2": -6.0, "s3": 40.0, "s4": -40.0, "s5": 0.0}, "tool_tip_mm": [215, 121, 254],
                    "load_max_pct": 0.0, "temp_max_c": 30.0}},
 "hands": {"right": {"type": "gripper", "model": "RWC-HAND-P1", "opening": 30.0, "grip_force": 0.0, "holding": false, "fingertip_kit": "hard"}},
 "base": {"odom": {"x_mm": 0.0, "y_mm": 0.0, "yaw_deg": 0.0}, "tilt_deg": 0.0, "moving": false},
 "warnings": [], "recent_alerts": []}
```

| 字段 | 含义 |
|---|---|
| `battery_v` | 电池电压（V）。核心板在电源板 INA219（`0x45`）在线时优先上报其总线电压，否则自动回退 ADC。低于 10.8 V 时 `warnings` 里加“电量低”，文字里写出截止电压 9.9 V（连续 1 秒低于它会自动保护停止） |
| `core_connected` | 机器人电脑和核心板的链路通不通。为 `false` 时 `battery_v`、`estop` 是 `null`，`modules`、`arms`、`hands` 是空的：看不到，不是没有。后台一直在重连 |
| `battery_current_ma` | **可选**，整机总电流（mA，放电为正、充电为负）。仅核心板轮询到电源板 INA219（`0x45`，`2 mΩ`）返回 `core.ibat_ma` 时透传，否则省略 |
| `estop` | 急停是否按下（检测线断了也算） |
| `estop_fault` | **可选**，字符串：急停的两条路说法不一致，写着哪里不对。没有故障时不带 |
| `bench_s` | **可选**，检修模式还剩几秒。没开时不带 |
| `safe_stop` | 保护停止的原因列表（`estop`、`host_timeout`、`battery`），空表表示没有 |
| `face` | 面型号（F0 标准面罩、F1 全屏面、F2 隐私面、F3 开放面） |
| `modules` | 六个口：`head`、`right_arm`、`left_arm`、`base`、`right_hand`、`left_hand`，各有 `model` 和 `state`；有话要说时多一个 `detail`（例如“舵机 3（s3）没有应答”） |
| `arms.<侧>.joints` | 五个关节的当前角度（deg），舵机读回的实测值 |
| `arms.<侧>.tool_tip_mm` | 工具尖端的位置，机器人坐标（mm） |
| `arms.<侧>.load_max_pct`、`temp_max_c` | 该臂五个舵机里负载（额定的百分比）和温度（℃）的最大值。额定值：ST3215 为 0.98 N·m，肩部 STS3250 为 1.57 N·m |
| `hands.<侧>.type` | `gripper`（夹爪）、`suction`（吸盘手）、`stylus`（触控笔）、`mount`（通用腕座 `RWC-TOOL-G1`） |
| `hands.<侧>` 其他 | 有就给：`opening`（mm）、`grip_force`（N）、`holding`、`fingertip_kit`、`vacuum` |
| `base.odom` | 里程计：x、y（mm）、yaw（deg）。上电时为零，只在本次开机内有意义 |
| `base.tilt_deg` | 机身倾斜 |
| `base.sensing` | 底盘感知系统：`ok` 正常；`limited` 测距不能用，只剩防跌落和防撞圈，限速 100 mm/s；`none` 没装，限速 60 mm/s；`starting` 正在启动，`fault` 有故障，这两种都不能开车。旧清单的底盘不带这一项 |
| `base.free_mm` | 八个方向（`forward`、`forward_left`、`left`、`back_left`、`back`、`back_right`、`right`、`forward_right`）还能平移多远（mm），只有 `sensing` 为 `ok` 时才有。1020 表示约 1 m 内没看到东西；黑色、透明、很细的东西可能看不到 |
| `warnings` | 文字警告，没有就是空表：急停；保护停止（只是 `host_timeout` 时，说链路刚断过、重新连上会自己解除；其他原因说要人到现场检查、再由 operator 恢复，并在 10 秒内按背部确认键）；电量低；机身倾斜超过 5°；配对窗口开着（这期间 agent 不能拍照，且 `face` 工具锁定）；核心板没连上；某个口的 `detail`（舵机没有应答、夹爪没标定等）；某条臂过热、还没凉下来；急停有故障；检修模式开着；感知系统没装、在启动、测距不能用或有故障；哪一边踩空或碰到东西 |
| `recent_alerts` | 最近 600 秒内 `severity` 为 `warning` 或 `critical` 的事件，最多 5 条，新的在后；字段同 3.2 的 `alerts`（`event`、`module`、`severity`、`data`、`age_s`） |

`modules.*.state` 取值由核心板给出，`ready` 表示可用；其他值（上电中、故障等）的完整列表以固件为准，待定。

#### 3.3.2 `list_modules`

```
rwc call list_modules
```

```json
{"ok": true, "modules": [
 {"port": 0, "slot": "head", "state": "ready", "model": "RWC-H1A-HEAD", "name": "头部（颈两轴 + 摄像头 + 屏 + 声卡）",
  "manifest_version": "1.0.0", "tools": ["look", "look_at", "camera_snapshot"]},
 {"port": 4, "slot": "right_hand", "state": "ready", "model": "RWC-HAND-P1", "name": "平行夹爪", "manifest_version": "1.0.0",
  "tools": ["hand_open", "hand_grasp", "hand_release"], "fingertip_kit": "hard"}]}
```

口号 0–5 对应：0 `head`、1 `right_arm`、2 `left_arm`、3 `base`、4 `right_hand`、5 `left_hand`。出了问题的口有 `detail` 字段。模块不认识时 `tools` 列出它生成的工具（见 3.5）。

#### 3.3.3 `look`

转头。速度固定 90 deg/s（agent 默认，见 `AGENT["head_speed"]`）。头部清单上限 90°（yaw）、35°（pitch）。

```
rwc call look yaw=20 pitch=-5
```

```json
{"ok": true, "result": {"yaw": 20.0, "pitch": -5.0}}
```

`yaw` 正值向机器人的左，`pitch` 正值向上。

#### 3.3.4 `look_at`

让头部摄像头对准机器人坐标里的一个点（坐标系见第 4 节）。工具自己算 yaw 和 pitch，超出头部范围时钳到 ±90° 和 ±35°（`rwc_h1a/kin.py` 的 `head_look_at`：yaw 已计入摄像头相对颈偏航轴 `HEAD_CAM[0] = +47 mm` 的横向偏置，pitch 相对头俯仰轴高 785 mm 算）。

```
rwc call look_at x=0 y=400 z=720
```

```json
{"ok": true, "result": {"yaw": 6.7, "pitch": -9.2}, "head": {"yaw": 6.7, "pitch": -9.2}}
```

`head` 是实际下发的角度。注意：目标点太高或太近、角度被钳住时，镜头不会真的对着那个点；回复里的 `head` 可以用来发现这件事。

#### 3.3.5 `camera_snapshot`

拍一张照片。`head` 一直可用；`right_wrist`/`left_wrist` 要对应腕口有模块。

```
rwc call camera_snapshot camera=head
rwc snapshot head -o head.jpg           # 存成文件，更方便
```

```json
{"ok": true, "camera": "head", "mime": "image/jpeg", "info": {"mean_luma": 112.3, "dark": false}, "image_base64": "/9j/4AAQ..."}
```

| 字段 | 含义 |
|---|---|
| `mime` | `image/jpeg`（真机）或 `image/png`（模拟器，是示意图，不代表真实画面） |
| `info.mean_luma` | 平均亮度（0–255） |
| `info.dark` | 亮度均值低于 8 时为 `true` |
| `note` | 画面几乎全黑时给出：F2 隐私面的提示是“隐私面的遮板可能合上了，或镜头被挡”，其他面型是“镜头可能被挡，或环境太暗” |
| `image_base64` | 图像的 base64。MCP 桥会把它转成 MCP 的图像内容 |

真机取图要用 `ffmpeg` 读 `/dev/rwc-cam-*`，一次最多等 6 秒，分辨率 1280×720（见 `rwc_h1a/media.py`）。

配对窗口开着时（最长 120 秒），除 operator 外，拍照回 `E_BUSY`（“配对窗口开着，这期间不能拍照”）：配对码显示在面部屏上，不让 agent 用摄像头读它。等配对结束再拍。

错误：`E_NO_MODULE`（腕部摄像头所在口没有模块，或固定名设备不存在）、`E_UNSUPPORTED`（机器人上没装 ffmpeg）、`E_INTERNAL`（取图失败，建议“过几秒再试；一直失败就重新插拔该模块”）。

#### 3.3.6 `move_base`

底盘相对当前位置移动，三个分量同时进行。`left_mm` 正为向左，`turn_deg` 正为左转（逆时针，从上往下看）。

```
rwc call move_base forward_mm=300 left_mm=0 turn_deg=30
rwc call move_base forward_mm=300 left_mm=0 turn_deg=0 speed_mm_s=80
```

```json
{"ok": true, "result": {"odom": [0.0, 300.0, 30.0]}, "note": "right、left 臂伸出或拿着东西，车速降到 80 mm/s。"}
```

规则（见 `rwc_h1a/robot.py` 的 `_t_move_base`、`rwc_h1a/safety.py` 的 `AGENT`）：

- 平移距离 `sqrt(forward_mm² + left_mm²)` 不能超过 1000 mm，否则 `E_LIMIT`“一次最多走 1000 mm”。三个分量各自的范围也要满足。
- 机身倾斜超过 6°：`E_TILT`，不许开车。
- 前面有东西会自己减速：离停车点还剩多少毫米，速度就不超过每秒多少毫米，在东西前约 30 mm 停下。原地等 3 秒还没让开，回 `E_BLOCKED`。
- 前面没有地面（台阶、桌边），或防撞圈碰到东西：立刻停，回 `E_BLOCKED`，之后只能往反方向退。`message` 写着是哪边、往哪退。
- 感知系统在启动（每次上电约 3 秒）或有故障：`E_NOT_READY`，不许开车。没装感知系统的底盘能开，但限速 60 mm/s，看不见任何东西。
- 速度：默认 120 mm/s，也是上限；下限 20。清单的绝对上限是 170，但核心板按感知系统的状态再压低：正常 120，测距不能用 100，没装 60。
- 任一条臂伸出（工具中心离机身轴线超过 260 mm）或手里拿着东西时，速度降到 80 mm/s，并在回复里加 `note`。`rest` 姿态的工具尖端离机身轴线约 25 cm（按运动学算：夹爪 246 mm、吸盘手 244 mm、触控笔 249 mm），低于 260 mm，不算“伸出”；`down` 约 22 cm，也不算。`ready`、`reach`、`table`、`handover`、`hold` 都在 40 cm 以上，`wave` 约 33 cm，都算“伸出”。这些数是按 `kin.py` 算的，未在真机上量。
- 转向角速度固定 45 deg/s（清单上限 60）。
- 动作做完才返回；一次调用最长等待由清单的超时决定（底盘 30 秒，另加 2 秒）。

#### 3.3.7 `arm_pose`

手臂到命名姿态。关节角见第 4 节的表。速度默认：S1–S4 不超过 24 deg/s，S5（手腕自转）不超过 45 deg/s。24 是算出来的：肩和肘一起动时，手打到脸也不超过 65 N（[避障与安全停机设计](../../../hardware/humanoid-a/docs/RWC-H1A-SENSE-001_避障与安全停机设计.md) 第 9 节）。转 90° 约 7 秒，最长的一次约 14 秒。上限仍是 60（`AGENT["arm_speed_max"]`，所有手臂运动的速度都夹到它以内）；这条臂拿着东西时，任何关节都不超过 30；起步贴着禁区时降到 20（见第 5 节）。

```
rwc call arm_pose arm=right pose=ready
```

```json
{"ok": true, "result": {"q": [35.0, -8.0, 70.0, -15.0, 0.0]}}
```

姿态：`rest` 待机、`down` 自然下垂（行进中最稳）、`ready` 准备抓取、`reach` 向前伸、`table` 够桌面、`handover` 递东西、`hold` 水平前伸（只用于短时，肩关节扭矩大）、`wave` 挥手。其中 `reach`、`hold` 来自设计稿，`rest` 是 2026-12-14 重新选的，其余是新增的，**未上机**（见 `rwc_h1a/kin.py` 的注释）。

`rest` 现在是 (10, -6, 40, -40, 0)：前臂斜向前下、手朝下，工具尖端离机身轴线约 25 cm，夹爪、吸盘手、触控笔与通用腕座 G1 都不碰禁区。它是从关节空间里按“三种手都不碰机身、各关节负载最小”挑的：肘部约 0.5–0.6 倍额定，旧的胸前平端姿态约 1.08 倍。这些数是计算值，未在真机上量。

#### 3.3.8 `arm_reach`

让工具尖端（指尖中心、吸盘或触控笔尖）到机器人坐标里的一个点。工具自己算关节角（数值逆解），再检查路径。

```
rwc call arm_reach arm=right x=176 y=330 z=740 approach=forward dry_run=true
rwc call arm_reach arm=right x=176 y=330 z=740 approach=forward
```

`dry_run=true`（只算不动，不报错）。够得到、检查也过了：

```json
{"ok": true, "reachable": true, "joints": {"s1": 120.0, "s2": -0.0, "s3": 32.3, "s4": -60.9, "s5": 0.0}}
```

够不到，或检查不过，也回 200，`reachable` 为 `false`，用 `code`、`problem`、`hint` 说明原因（内容和真做时的错误一样）。够不到时没有 `joints`：

```json
{"ok": true, "reachable": false, "code": "E_UNREACHABLE", "problem": "够不到（差 461 mm，朝向差 0°）", "hint": "最近能到 [176, 389, 603]。朝下（down）尖端离地 23–43 cm：……把底盘挪近（move_base），或改 approach。"}
```

够得到、但被检查拦下（关节超范围、会碰禁区或另一条臂、机身倾斜、没有这条臂）时，同样的形状，另外带 `joints`，`code` 是 `E_LIMIT`、`E_KEEP_OUT`、`E_TILT` 或 `E_NO_MODULE`。

真做：

```json
{"ok": true, "result": {"q": [...]}, "joints": {"s1": 120.0, "s2": -0.0, "s3": 32.3, "s4": -60.9, "s5": 0.0}}
```

`approach`：

| 值 | 含义 | 够得到的范围（出处：`kin.WORKSPACE`，见 4.4） |
|---|---|---|
| `down` | 工具朝下 | 离地 23–43 cm（z 230–430 mm）；z 230–330 mm 时 y 10–200 mm（肩前 1–20 cm），更高只在 y 130–220 mm（肩前 13–22 cm） |
| `forward` | 工具朝前 | z 390–770 mm；z 500–700 mm、y 250–390 mm 最顺手 |
| `any` | 不管朝向（默认） | 最大范围 |

要点：

- 位置误差大于 5 mm（朝向有要求时，朝向误差大于 10°）算够不到，回 `E_UNREACHABLE`，消息里有差多少，建议里给出“最近能到”的点。
- **`dry_run` 做和真做一样的检查，只是不动**：位置和朝向、关节范围、整条路径上的禁区和两臂间距、机身倾斜，都要过（`rwc_h1a/robot.py` 的 `_t_arm_reach`、`_arm_check`）。它不经过核心板那一层（保护停止、清单限值），所以真做时仍可能被核心板拒绝；限速对 `dry_run` 同样计数。
- 桌面高度问题：72–76 cm 的书桌比肩（605 mm）高，只能从正面（`approach=forward`）夹至少 6 cm 高的东西，尖端在肩前 27–37 cm。底盘进不了桌下时，最多够到桌边往里约 15 cm；能进去时约 25 cm，到头碰桌沿为止（头半径 10 cm）。`tests/test_api.py` 的例子：72 cm 桌沿上 60 mm 高的杯子，目标 `(176, 330, 740)`、`approach=forward`，`dry_run` 为可达。
- 左臂的 x 取负值（镜像）。

错误：`E_UNREACHABLE`、`E_KEEP_OUT`、`E_TILT`、`E_LIMIT`、`E_NO_MODULE`。

#### 3.3.9 `arm_joints`

直接给五个关节角。仅在 `arm_pose` 和 `arm_reach` 都不合适时用。

```
rwc call arm_joints arm=right s1=40 s2=-8 s3=60 s4=-10 s5=0
```

```json
{"ok": true, "result": {"q": [40.0, -8.0, 60.0, -10.0, 0.0]}}
```

`s1` 肩俯仰（向前为正）、`s2` 肩侧摆（向外为负）、`s3` 肘（屈肘为正）、`s4` 腕俯仰、`s5` 腕转。范围见 3.1。目标姿态或路径碰到禁区：`E_KEEP_OUT`。

#### 3.3.10 `hand_open`

夹爪（hand-p1）：张开到 `width_mm`（默认 56，即全开），速度 30 mm/s。当夹爪舵机力矩上限未核实（`cap_ok` 为假）时，固件拒绝合拢（目标宽度小于当前宽度，回 `E_NOT_READY`），仅允许张开或保持。吸盘手（hand-v1）：停吸，释放真空（忽略 `width_mm`）。腕口上是触控笔：`E_UNSUPPORTED`，“腕上是触控笔：用 tap_at”；腕口上是其他无源工具（如通用腕座 `tool-g1`）：`E_UNSUPPORTED`，“这个腕上工具没有张合动作；用 list_modules 查看”。

```
rwc call hand_open hand=right
rwc call hand_open hand=right width_mm=40
```

```json
{"ok": true, "result": {"opening": 56.0}}
```

#### 3.3.11 `hand_grasp`

夹爪：合拢到设定力（默认 8 N，agent 上限 15 N，清单硬上限 20 N），速度 20 mm/s。装的是软指（`fingertip_kit` 为 `finray`）时，夹持力按 8 N 封顶，并加 `note`。吸盘手：抽真空到密封，最长保持 60 秒。触控笔或无源通用腕座（`tool-g1`）：`E_UNSUPPORTED`（`tool-g1` 提示“这个腕上工具没有抓取动作；用 list_modules 查看”）。

```
rwc call hand_grasp hand=right force_n=8
```

抓到了：

```json
{"ok": true, "result": {"holding": true, "opening": 30.0, "force": 8.0}}
```

没抓到（合拢到底也没碰到东西）：

```json
{"ok": true, "result": {"holding": false, "opening": 0.0, "force": 0.0}, "note": "合拢到底也没碰到东西：没抓到。看一眼腕部摄像头再调位置。"}
```

**没抓到不是错误**（`ok` 仍为 `true`），一定要看 `result.holding`。

#### 3.3.12 `hand_release`

松手。夹爪：在当前开度上再张开 20 mm（最大 56 mm）。吸盘手：停吸。无源工具（触控笔、通用腕座 `tool-g1`）：`E_UNSUPPORTED`（转调 `hand_open` 校验）。

```
rwc call hand_release hand=right
```

```json
{"ok": true, "result": {"opening": 50.0}}
```

#### 3.3.13 `tap_at`

用触控笔点一下屏幕。只有对应那一侧的腕口装着触控笔（tool-t1）时可用，否则 `E_UNSUPPORTED`，“请人把触控笔装到这一侧腕口”。

```
rwc call tap_at arm=left x=-176 y=370 z=600 surface=upright
rwc call tap_at arm=left x=-176 y=150 z=300 surface=flat hold_ms=600
```

| `surface` | 屏幕怎么放 | 范围（见 `robot.py` 的工具描述） |
|---|---|---|
| `upright`（默认） | 竖着，正对机器人 | 在该臂正前方；离地 500–700 mm；在机器人前方（y）350–380 mm |
| `flat` | 平放，例如手机放在小台上 | 小台高 250–320 mm；在该肩前方 120–170 mm，在底盘旁边 |

做法：从离目标 15 mm 的地方进来，压进弹簧笔头 3 mm（行程 6 mm），停留 `hold_ms`（默认 80；长按给 600），再退回 15 mm（见 `rwc_h1a/robot.py` 的 `_t_tap_at`）。接近用默认速度，压入和退出用 20 deg/s。

```json
{"ok": true, "tapped": [-176, 370, 600], "surface": "upright", "press_mm": 3.0, "result": {"q": [...]}}
```

点不到（够不着、角度不对）：`E_UNREACHABLE`，建议里说明屏幕应放的位置，并建议用 `move_base` 挪近。桌面上平放的手机（z 在 700 以上）够不到，这是设计限制（`tests/test_api.py` 的 `test_07_tap_with_stylus` 核对过）。

#### 3.3.14 `face`

在面部屏上显示表情和/或一行短字（短字显示 8 秒）。

```
rwc call face expression=happy text=你好
```

```json
{"ok": true, "face": {"expr": "happy", "text": "你好", "face_type": "F0"}}
```

回复里的 `face` 是屏幕当前状态，只有表情、文字和面型号，**永远没有配对码和二维码**。配对窗口开着（最长 120 秒）或正在等待背部确认键（`operator` 配对确认、`/v1/resume`、核心板 `confirm_requested`）期间，所有外部 `face` 调用（含 `operator` 与空参数 `{}`）均回 **422 `E_BUSY`**，防止覆盖屏上配对码、指纹或确认提示；底层的 `public_state()` 仍同时隐藏文字并带 `"pairing": true`（见 NET-001 4.2、6.5）。

#### 3.3.15 `say`

通过头部喇叭说一句话。用 `espeak-ng`：文字里有汉字就用普通话，否则用英语，速度 160（见 `rwc_h1a/media.py`）。命令发出就返回，不等说完；面部 `speaking` 表情会通过可取消的代际守护定时器按 `estimate_speech_s(text)` 估算时长保持（钳制在 `0.6–30 s`，`espeak-ng` 提前退出时立刻归位 `neutral`），若期间收到新的 `say`、`face`（带 `expression`）、`set_face_type`、`stop_all`、急停/恢复或关闭则立即取消旧回退，不会覆盖新表情。

```
rwc call say text=我看到杯子了
```

```json
{"ok": true, "spoken": true, "text": "我看到杯子了", "note": null}
```

没装 `espeak-ng`、或在模拟器里：`spoken` 为 `false`，`note` 说明“没有发声（模拟或没装 espeak-ng），只显示了表情。”

#### 3.3.16 `stop_all`

立刻停下所有动作，任何时候都可用，不受限速约束。

```
rwc stop
rwc call stop_all
```

```json
{"ok": true, "stopped": ["head", "right_arm", "left_arm", "base", "right_hand", "left_hand"]}
```

`stop_all` 只是让各模块停下，本身不让机器人进入保护停止（保护停止是急停、通信超时和电量过低造成的），停下后可以直接下新指令（按模拟核心的实现；固件未逐行核对）。被打断的动作的那次调用会返回 `E_ABORTED`。

### 3.4 `dry_run` 的用法

目前只有 `arm_reach` 有 `dry_run`。用法：

1. 先 `dry_run=true`。它不会报错，也不会动。`reachable` 为 `false` 时，`code`、`problem`、`hint` 说明哪里不行（够不到、关节超范围、会碰到哪里、倾斜），按 `hint` 改计划。
2. `reachable` 为 `true` 再去掉 `dry_run` 真做。
3. 记住 3.3.8 的说明：`dry_run` 不经过核心板那一层，真做时仍可能因保护停止、清单限值或限速被拒绝。

### 3.5 模块生成的工具和 `tools_changed`

内置的七种模块是：`head-h1a`、`arm-h1a`、`base-h1a`、`hand-p1`、`hand-v1`、`tool-t1`、`tool-g1`（`RWC-TOOL-G1` 为无源 `1/4″-20` 通用腕座，`list_modules` 中 `tools` 为空列表 `[]`）。除此之外，换上一个有清单的第三方 v2 模块时，机器人按清单自动生成工具（见 `rwc_h1a/manifest.py` 的 `module_tools`、`rwc_h1a/robot.py` 的 `_refresh_locked`）：

- 名字：`p<口号>_<型号简称>_<动作 id>`。型号简称是清单型号去掉 `RWC-` 前缀、转小写、非字母数字换成下划线。例如口 4 上型号为 `RWC-FOO-1` 的模块，动作 `open` 生成 `p4_foo_1_open`。
- 每个清单里 `callers` 含 `agent` 的动作生成一个工具，参数就是动作的参数，范围取清单里器件范围和清单上限中更严的。清单文件名不在上面七种之列才生成。
- 需要物理确认的动作不生成工具；只许人调用的动作（例如改上限）也不生成。
- 清单里 `callers` 含 `agent` 的属性，合起来生成一个读取工具 `p<口号>_<型号简称>_read`，参数 `props`（要读的属性名的数组，不填读全部），回复 `{"ok": true, "values": {...}}`。
- 工具描述前缀 `[口名]`，例如 `[right_hand]`。要求 agent 角色。
- 清单必须在机器人的清单目录里（`/opt/rwc/manifests`），并且和模块识别芯片里的摘要一致，否则机器人不会为这个模块生成工具。第三方清单怎么放进机器人，待定。

工具表会随模块插拔而变。变化时：

1. 核心板发出 `port_attached`、`port_detached` 或 `resumed` 事件。
2. 守护进程重新读取各口，`tools_version` 加 1。
3. 守护进程发出 `tools_changed` 事件（`data.version` 为新版本号）。
4. MCP 桥据此通知客户端；直接用 HTTPS 的程序要自己订阅 `/v1/events`，收到后重新 `GET /v1/tools`。

---

## 4. 坐标系和工作范围

出处：`rwc_h1a/kin.py`。

### 4.1 机器人坐标

| 项目 | 定义 |
|---|---|
| 原点 | 底盘中心正下方的地面 |
| x | 向机器人的右为正 |
| y | 向前为正 |
| z | 向上为正，离地高度 |
| 单位 | mm、度 |
| 偏航（yaw）正方向 | 向机器人的左（从上往下看逆时针） |
| 与工程图的关系 | 机器人坐标 = 整机坐标 + (0, 20, 0) |

“右、左”是机器人自己的，不是面对机器人的人的。站在机器人对面看，机器人的右手在你的左边。

### 4.2 关键位置

| 项目 | 数值（机器人坐标，mm） |
|---|---|
| 右肩中心 | (176, 0, 605)，左肩 (-176, 0, 605) |
| 上臂长（肩 → 肘） | 95 |
| 前臂长（肘 → 腕俯仰轴） | 90 |
| 腕段（腕俯仰轴 → 腕口对接面） | 96 |
| 头俯仰轴高度 | 785，偏航轴在 x = 0、y = 0 |
| 头部摄像头镜头 | 相对俯仰轴中心 (47, 46, -6)（偏航、俯仰为 0 时） |
| 轮心到底盘中心 | 194 |
| 轮半径 | 50 |
| 工具中心点离腕口的距离 | 夹爪 108.5（装软指 120）、吸盘手 96、触控笔 124、通用腕座 G1 50.0（硬质顶面安装面；TPU 防滑垫未压紧凸出 0.5 mm、拧紧后齐平；`1/4″-20` 螺柱伸出 4.9 mm；额定载荷 300 g，样机推荐持续 ≤ 150 g）。出处：`manifests/*.json` 的 `x_tool.tcp_offset_mm`（清单有 `tcp_by_kit` 时按手上报的 `fingertip_kit` 取） |

### 4.3 关节和姿态

手臂关节角是“语义角”，左右臂含义相同；零位是手臂自然下垂。

| 关节 | 含义 | 范围（deg） |
|---|---|---|
| s1 | 肩俯仰，向前为正 | -20 … 120 |
| s2 | 肩侧摆，向外为负 | -70 … 5 |
| s3 | 肘，屈肘为正 | 0 … 105 |
| s4 | 腕俯仰 | -90 … 90 |
| s5 | 腕转 | -150 … 150 |

命名姿态（s1, s2, s3, s4, s5）：

| 姿态 | 关节角（deg） | 说明 |
|---|---|---|
| `rest` | 10, -6, 40, -40, 0 | 待机：前臂斜向前下、手朝下，工具尖端离机身轴线约 25 cm |
| `down` | 0, -6, 0, 0, 0 | 自然下垂（行进中最稳） |
| `ready` | 35, -8, 70, -15, 0 | 准备抓取：手在胸前、手指朝前下 |
| `reach` | 62, -6, 28, 0, 0 | 向前伸 |
| `table` | 100, -8, 20, -30, 0 | 够桌面（手在肩前上方） |
| `handover` | 70, -10, 40, -20, 0 | 递东西给人：手在身前偏高 |
| `hold` | 90, 0, 0, 0, 0 | 水平前伸（只用于短时） |
| `wave` | 110, -35, 60, 0, 0 | 打招呼 |

### 4.4 典型可达范围

单一出处是 `rwc_h1a/kin.py` 的 `WORKSPACE`（数字）和 `WORKSPACE_ZH`、`WORKSPACE_EN`（文字）。数字由 `tests/workspace_scan.py` 在运动学模型上扫出来，原始数据在 `docs/workspace.json`；`arm_reach` 的工具描述和够不到时的建议文字都取自这里，不会再各说各的。

扫法（2026-12-14）：关节空间均匀取点（s1 −20…120° 步 4°，s2 −30…5° 步 5°，s3 0…105° 步 3°，s4 −90…90° 步 3°），只留肩正前方（x 在肩中心 ±25 mm 内）、工具朝向偏差 10° 以内、不碰机身的姿态，按离地高度统计。以 P1 夹爪算，吸盘手和触控笔相差不到 2 cm。`tests/test_api.py` 在模拟器里核对过其中的几项。这是模型里的范围，真机上的可达范围**未实测**，待首台核对。

| 场景 | 范围 | 出处 |
|---|---|---|
| 桌面（72–76 cm 高）上的东西 | 比肩（60.5 cm）高：只能从正面夹至少 6 cm 高的东西，尖端在肩前 27–37 cm（y 270–370 mm）；底盘进不了桌下时最多够到桌边往里约 15 cm，能进去时约 25 cm。72 cm 桌沿上 60 mm 高的杯子：目标 (176, 330, 740)，`approach=forward`，可达 | `kin.WORKSPACE["forward"]`；`tests/test_api.py` 的 `test_03_look_reach_grasp` |
| 工具朝下 | 离地 23–43 cm（z 230–430 mm）；z 230–330 mm 时 y 10–200 mm，更高只在 y 130–220 mm | `kin.WORKSPACE["down"]` |
| 工具朝前 | z 390–770 mm；z 500–700 mm、y 250–390 mm 最顺手 | `kin.WORKSPACE["forward"]` |
| 左右臂 | 各在自己肩膀正前方（x 约 ±176 mm） | `kin.WORKSPACE_ZH` |
| `any` | 最大范围；例如 (180, 260, 520) 可达 | `tests/test_api.py` |
| 坐标超范围 | (176, 850, 600) 够不到，`E_UNREACHABLE` | `tests/test_api.py` |
| 竖放的屏幕（`tap_at`，`upright`） | 离地 50–70 cm，在该臂正前方 35–38 cm | `tap_at` 的描述 |
| 平放的手机（`tap_at`，`flat`） | 放在 25–32 cm 高的小台上，在肩前 12–17 cm | `tap_at` 的描述 |
| 夹爪开度 | 0–56 mm | `hand_open` |

`E_UNREACHABLE` 的建议文字、`arm_reach` 的工具描述和上表用的是同一份 `kin.WORKSPACE`，数字一致。MCP 桥的使用须知（`rwc_h1a/mcp_server.py` 的 `INSTRUCTIONS`）里的英文可达范围也按 `kin.WORKSPACE` 拼出来，不再手写数字，改一处就都变。

### 4.5 禁区

手臂的各段（上臂、前臂、腕段、工具）每 15 mm 取一个点，按各段的外形半径加 10 mm 余量，检查有没有碰到下面这些区域（见 `rwc_h1a/kin.py` 的 `KEEP_OUT_BOXES`、`KEEP_OUT_CYL`、`LINK_RADIUS`）。尺寸量自总装模型的包络，**这是粗检查**，不代替首台的低速试走。

| 区域 | 范围（机器人坐标，mm） |
|---|---|
| 躯干（含外骨） | 盒：x ±114，y -101…74，z 360…671 |
| 头 | 绕偏航轴的圆柱：半径 101，z 647…846 |
| 底盘 | 绕原点的圆柱，按高度分段：半径 209（z 0–120）、179（120–140）、162（140–160）、145（160–180）、123（180–200）、66（200–240） |
| 脊柱 | 半径 33，z 240…380 |
| 地面 | 任一段的最低点离地小于 15 mm |
| 各段外形半径 | 上臂 30、前臂 28、腕段 30、工具 45 |
| 两臂之间 | 两臂的腕、腕口、工具中心点之间的最小距离小于 90 mm 算碰撞 |

上臂靠近肩的 35% 不检查（它本来就贴着躯干）。

---

## 5. 安全分层

一次动作指令从上到下经过这些层，任何一层拒绝都不会往下走（见 `rwc_h1a/robot.py` 的文件头注释和 `call`）。

```
1 清单限值        核心板，固件。上位机挂了也有效
2 agent 限值      树莓派，比清单更严
3 路径检查        树莓派，几何禁区、两臂间距、倾斜、起步贴着禁区只许慢速离开
4 限速            树莓派，按令牌编号（id）
5 物理急停        硬件，最高优先级
```

实际检查顺序（`rwc_h1a/robot.py` 的 `call`）：角色 → 限速 → 参数范围（agent 限值）→ 工具内的几何和倾斜检查 → 发给核心板 → 核心板再按清单查一次 → 动作做完才返回。

### 5.1 第一层：清单限值（核心板执行）

核心板固件按每个模块的清单独立检查每个参数；超出器件物理范围的拒绝（`E_LIMIT`），超出生效上限的按清单规定钳到上限（回 `W_CLAMPED`，网关里变成回复里的 `note`）或拒绝（见 `rwc_h1a/manifest.py`）。agent 只能以 `agent` 身份调用，清单里标了只许人调用的动作，agent 调不了（`E_PERMISSION`）。

部分清单限值（出处：`manifests/*.json`，agent 限值都比它们更严）：

| 项目 | 清单上限 | 超出时 |
|---|---|---|
| 底盘速度 | 170 mm/s | 钳到上限 |
| 底盘转速 | 60 deg/s | 钳到上限 |
| 底盘单次平移 | 1000 mm | 拒绝 |
| 底盘单次转角 | 180° | 拒绝 |
| 机身倾斜 | 6° | 底盘停（保护动作） |
| 手臂关节速度 | 90 deg/s | 钳到上限 |
| 夹爪夹持力 | 20 N | 拒绝并停 |
| 头部转速 | 120 deg/s | 钳到上限 |
| 各舵机温度 | 70 ℃ | 该模块停；全部降到 60 ℃ 以下之前，不接受 agent 的动作（松手除外） |

底盘的避障、防跌落和碰撞停车也在核心板里，上位机挂了照样有效（PR-001 第 9.6 节）。

核心板还会在这些情况下自己进入保护停止：急停按下（或急停线断了、12 V 自己没了）、超过 1 秒（固件默认值，`firmware/h-core/src/core.hpp` 的 `host_timeout_ms`）没收到上位机的帧、电池连续 1 秒低于截止电压。

舵机断了通信或自己重启过，核心板会停下那个口的动作，恢复之前拒绝新动作（`E_BUS`），并发 `servo_lost`；行驶中丢的是轮舵机，就直接切掉底盘的电。动作走完还要实测到位才算 `ok`，差得多就报 `E_TIMEOUT`“没到位”，停在原处不再顶着。规则见 RWC-H1A-PR-001 第 9.4 节。

### 5.2 第二层：agent 限值

出处：`rwc_h1a/safety.py` 的 `AGENT`。这些数字不高于清单上限（更严或相等），从不放宽。

| 项目 | agent 值 | 清单值 | 用在哪 |
|---|---|---|---|
| `base_speed_max` | 120 mm/s | 170 | `move_base` 的 `speed_mm_s` 上限 |
| `base_speed_default` | 120 mm/s | | `move_base` 默认速度 |
| `base_speed_loaded` | 80 mm/s | | 臂伸出或持物时的车速上限 |
| `base_yaw_rate` | 45 deg/s | 60 | 转向角速度 |
| `arm_speed_max` | 60 deg/s | 90 | 手臂运动速度的上限：`arm_pose`、`arm_reach`、`arm_joints`、`tap_at` 的速度都夹到它以内（工具里没有手臂速度参数，实际是默认速度和各降速规则的上限） |
| `arm_speed_default` | 24 deg/s | | 手臂默认速度，S1–S4 |
| `arm_roll_speed` | 45 deg/s | | 手臂默认速度，S5（手腕自转，几乎不带动手移动） |
| `arm_speed_loaded` | 30 deg/s | | 手里拿着东西时，任何关节的上限 |
| `arm_speed_escape` | 20 deg/s | | 起步贴着禁区时，慢速离开 |
| `head_speed` | 90 deg/s | 120 | `look` |
| `grip_force_max` | 15 N | 20 | `hand_grasp` 的 `force_n` 上限 |
| `grip_force_default` | 8 N | | `hand_grasp` 默认 |
| `finray_force_max` | 8 N | | 软指的封顶 |
| `tilt_no_reach` | 5° | 6（底盘倾斜上限） | 机身倾斜超过它，不许伸臂（工具中心离机身轴线超过 `reach_radius`） |
| `tilt_no_drive` | 6° | 6（底盘倾斜上限） | 机身倾斜超过它，不许开车 |
| `reach_radius` | 260 mm | | 工具中心离机身轴线超过它算“伸出” |
| `overload_pct` | 150 % | | 舵机负载超过额定的 1.5 倍 |
| `overload_s` | 5 s | | 超载持续多久，自动收臂 |
| `temp_retract` | 65 ℃ | 70 | 舵机温度到这个值，触发过温锁存并停臂/检查后收臂 |
| `temp_retract_clear` | 58 ℃ | | 过温锁存解除门槛（滞回 7 ℃，降至此值及以下才重新允许温度触发） |

自动收臂：后台每 0.5 秒查一次。某条臂有舵机负载超过额定的 150 % 并持续 5 秒（正负方向都算），或温度达到 65 ℃，守护进程会先对该臂发 `stop` 停住并推 `auto_retract` 事件（`severity` 为 `warning`，`data.arm`、`data.why`），再经 `_arm_check` / `path_check` 检查回 `rest` 的路径：路径畅通时以 20 deg/s（`arm_speed_escape`）收回 `rest`（并登记活动目标，与双臂并发锁一致）；若路径受阻或执行失败，手臂**保持停止**并额外推 `auto_retract_blocked` 事件（`severity` 为 `warning`），等待人工检查处理。负载低下来就重新计时；过温触发后**单次锁存**，须降至 58 ℃ 及以下才解除（不会每 0.5 秒反复触发 `auto_retract` 或覆盖指令）。

负载是核心板报的“额定的百分之几”，额定值：ST3215 为 0.98 N·m，肩部 STS3250 为 1.57 N·m。按计算书（`RWC-H1A-JS-001`），前伸或水平持 300 g 时 S1/S3 静载已达额定的 2.0–2.1 倍（S1 2.02–2.12 倍、S3 2.08 倍，计算值，未在真机上量），仅适合短时保持；另直臂（`s1=s3=s4=s5=0`）外展至 `s2=-70°` 持 300 g 时 S2 达 31.69 kg·cm（超默认 ST3215 标称堵转 30 kg·cm，见 §6.1；软件/清单关节限位暂未收紧，持重请避免直臂大角度外展）。门槛保持 150 % 持续 5 秒自动收臂，短时更大的力靠 5 秒的时间窗放过，长时间过载靠温度兜底。

### 5.3 第三层：路径检查

出处：`rwc_h1a/safety.py` 的 `path_check`、`escaping`，`rwc_h1a/robot.py` 的 `_arm_to`。每次手臂运动（`arm_pose`、`arm_reach`、`arm_joints`、`tap_at` 以及自动收臂 `_retract`）在关节空间里从当前姿态到目标姿态均分 12 步，逐步检查：

1. 手臂各段是否碰到 4.5 的禁区。
2. 另一条臂也在时，两臂是否太近（小于 90 mm）；若另一条臂正有在途运动，同时检查本臂路径与另一臂当前姿态、目标姿态及整段插值轨迹。

双臂并发保护：`Robot` 用 `asyncio.Lock`（`_arm_lock`）保护“路径检查 + 登记活动目标（`_arm_plans`）”临界区，并在发起实际 `await _run(...)` **之前**释放锁、于 `finally` 按令牌清除登记（同臂被新指令顶替时不会误清后续目标）。这样两条并发请求不会基于过期快照同时放行而空中相撞，也不会阻塞互不碰撞的双臂并发运动或 `stop_all`。

规则：

- **起点本来就不碰禁区**：路径上任何一步碰到禁区都拒绝，终点必须完全不碰。
- **起点已经贴着禁区**（例如断电或急停断力后手臂自然下垂，夹爪挨着底盘上沿）：只许“离开”。
  - 路径上不能碰到起点没碰的区域。
  - 起点碰着的区域，一旦离开就不许再进去。
  - 终点必须完全不碰。
  - 这种情况下速度降到 20 deg/s（`arm_speed_escape`），并在结果里加说明：“起步时臂贴着机身，先慢速离开。”
- 被拒绝时：`E_KEEP_OUT`，消息“这一步会碰到：…”，建议“换一个中间姿态（先 arm_pose ready），或换个目标点。”
- 机身倾斜超过 5° 且目标姿态是“伸出”：`E_TILT`，建议“先让底盘回到平地。”

### 5.4 第四层：限速

见 NET-001 6.3。按令牌编号（`id`）独立计数，窗口 10 秒最多 40 次；运动类工具每秒最多 5 条；`stop_all` 不受限。超出：`E_RATE`。

### 5.5 第五层：物理急停

急停开关按下，核心板立即让所有模块断力，进入保护停止，发出 `estop_pressed` 和 `safe_stop` 事件。急停旋开之后，还要 operator 调 `/v1/resume`，并有现场的人在 10 秒内按一下确认键，才能恢复。这一层完全在硬件和核心板里，不经过树莓派。

### 5.6 哪些错误码代表“被安全层拦下”，agent 该怎么做

| 错误码 | 哪一层 | agent 该怎么做 |
|---|---|---|
| `E_LIMIT` | agent 限值或清单限值 | 参数超范围。把数改小，或者分几步做。**不要原样重试**。消息里写“过热”的，是那条臂还没凉下来（65 ℃ 报警，降到 58 ℃ 以下才接受动作；核心板另有 70 ℃ / 60 ℃ 一道）：等，不要换个工具再试 |
| `E_BUS` | 核心板 | 舵机没有应答或刚重启过。这个部位别再动；看 `robot_status` 的 `warnings`，关于它的那条没了再试，一直都在就请人检查接线和供电 |
| `E_BLOCKED` | 核心板 | 碰到东西、被挡住，或前面没有地面，已经停下。`message` 写着哪边、还能往哪走。先拍照看一眼，再往反方向退或绕开，不要原样重试。防撞圈一直报碰到、附近却没有东西，就请人检查 |
| `E_LINK` | 上位机 | 机器人电脑和核心板之间断了：动作指令一律到不了。后台在重连，过几秒看 `robot_status` 的 `core_connected`；一直连不上就请人检查 |
| `E_KEEP_OUT` | 路径检查 | 会碰到机器人自己。换一个中间姿态（先 `arm_pose` `ready`），或者换目标点。不要用 `arm_joints` 绕过去 |
| `E_TILT` | 路径检查 | 机身倾斜。停下所有动作，请人检查地面和机器人 |
| `E_RATE` | 限速 | 放慢。等结果回来再发下一条；不要轮询，用 `robot_status` 一次看全 |
| `E_SAFE_STOP` | 核心板 / 急停 | 机器人处在保护停止。**不要再下动作指令**。请人到现场检查；急停要人工旋开，再由 operator 恢复，恢复时现场的人要按一下背部确认键。agent 不能自己恢复。如果只是通信超时（`host_timeout`），链路恢复后会自己解除，不需要人恢复，稍等再看 `robot_status` |
| `E_PERMISSION` | 角色 / 核心板 | 令牌角色不够，或这个操作只允许人在现场做。告诉人，不要想办法绕过 |
| `E_BUSY` | 核心板 / 配对或确认期 | 这个模块正在做不能打断的动作：等它做完，或先 `stop_all`。拍照或 `face` 时遇到：配对窗口开着或正在等背部确认键，等结束后再调 |
| `E_NOT_READY` | 核心板 | 模块还在上电、有故障，或缺标定（称重梁没标定、称重芯片没起来或夹爪力矩上限没核实时不能按力合拢；力矩上限没核实时 `hand_open` 也禁止合拢，仅允许张开或保持；仅缺称重标定时仍可用 `hand_open` 按宽度张合）。`list_modules` 看 `detail`；请人检查 |
| `E_CONFIRM` | 核心板 | 这个操作要人在机器人跟前 10 秒内按背部确认键，没人按就不生效。告诉人，agent 不能代按 |
| `E_ABORTED` / `E_FAILED` | 核心板 | 动作没做完。被 `stop_all` 或新指令打断，就重新下；被保护停止，先看 `robot_status` |
| `E_UNREACHABLE` | 几何 | 够不到。看消息里“差多少”和建议里“最近能到”的点；把底盘挪近（`move_base`）或改 `approach` |

安全层不是谜题：被拦下就改计划，不要用别的工具组合去逼近同一个动作。有意外（人靠近、东西掉落、异响）先 `stop_all`，再问人。

---

## 6. 错误码

### 6.1 HTTP 状态码

| 状态码 | 含义 |
|---|---|
| 200 | 成功 |
| 400 | 请求体有问题：`Content-Length` 非法（负数、非整数或重复）、不完整、不是 JSON、不是对象，或 `args` 不是对象；或查询参数不合格（`since`、`n`，见 2.8、2.11）；或 `face_type` 的值不对 |
| 401 | 没有令牌或令牌无效（包括被吊销的） |
| 403 | 角色不够（端点级的检查）；或配对失败（包括要操作员令牌但没人按确认键） |
| 404 | 路径不存在；或吊销时找不到令牌编号 |
| 422 | 工具调用被拒绝或出错（本节表里的大多数 `code`），包括工具级的角色不够 |
| 409 | `/v1/resume` 没恢复成功（`E_SAFE_STOP`、`E_CONFIRM` 等，见 2.10） |
| 413 | 请求体超过 64 KiB（`MAX_BODY`，`E_PAYLOAD`） |
| 429 | `POST /v1/pair` 触发按 IP 限流（`E_RATE`，附 `Retry-After`，见 2.13） |
| 500 | 守护进程内部错误（已脱敏，原始异常仅记入服务端日志） |
| 501 | 不支持的 HTTP 方法（标准库默认） |
| 503 | `POST /v1/face_type` 面部屏未连接或写入失败（`E_NO_MODULE` / `E_FAILED`，`persisted: false`，见 2.14）；或 `GET /v1/events` 并发事件流达到上限（`MAX_SSE = 16`，`E_BUSY`，见 2.8） |
| 504 | 一次工具调用超过 120 秒还没做完（`E_TIMEOUT`） |

### 6.2 `code` 一览

回复里的 `code` 来自 `rwc_h1a/server.py`、`robot.py`、`safety.py`、`auth.py`、`media.py`，以及核心板协议的错误名（`rwc_h1a/proto/frame.py` 的 `ERR_NAMES`）。“建议”列是机器人回复里 `hint` 的典型内容，没有 `hint` 的留空。

| HTTP | code | 含义 | `hint` 的典型内容 | agent 怎么处理 |
|---|---|---|---|---|
| 401 | `E_AUTH` | 没有令牌或令牌无效 | 先配对：rwc pair <机器人地址> | 停下，告诉人去重新配对。不要重试 |
| 403 | `E_PERMISSION` | 端点要求更高的角色（审计、令牌、恢复）；或相机端点要求 agent | 无 | 告诉人。agent 没有办法自己提升角色 |
| 403 | `E_PAIRING_CLOSED` | 配对窗口没开或已过期，或输错 5 次 | 无（消息里说怎么做） | 只有人在机器人跟前才能处理 |
| 403 | `E_PAIRING_CODE` | 配对码不对 | 无 | 同上 |
| 403 | `E_CONFIRM` | 配对要的是 operator，但 10 秒内没人按背部确认键；没发令牌，窗口已关 | 操作员令牌要人在机器人跟前确认：重新长按确认键开窗口，输完配对码后再短按一下。 | 只有人在机器人跟前才能处理 |
| 400 | `E_PAYLOAD` | 请求体不对：`Content-Length` 非法（负数、非整数或重复）、不完整、不是 JSON、不是对象；配对时 `role` 或 `name` 不对；`/v1/events?since` 小于 0 或不是整数；`/v1/audit?n` 不在 1–1000；`/v1/face_type` 的 `face` 不对 | 无 | 修正请求 |
| 413 | `E_PAYLOAD` | 请求体太大（超过 64 KiB） | 无 | 减小请求体 |
| 429 | `E_RATE` | `POST /v1/pair` 触发按 IP 限流（并发或 60 秒超过 5 次失败），附 `Retry-After` | 等冷却结束再试；确认机器人背部配对窗口已打开。 | 等待冷却后重试 |
| 404 | `E_NOT_FOUND` | 路径不存在 | 无 | 检查路径 |
| 500 | `E_INTERNAL` | 守护进程内部出错（响应统一返回“服务器内部错误”，原始异常仅记入服务端日志；`/v1/status`、`/v1/modules`、`/v1/stop` 等待超时也按此返回） | 请查看机器人服务端日志。 | 看一下 `robot_status`；不要重复下动作指令，请人看日志 |
| 503 | `E_LINK` | 配对操作员令牌时核心板断线，收不到确认键，没有发令牌（`POST /v1/resume` 遇到同样情况回 409 `E_LINK`，见 2.10） | 机器人电脑和核心板之间的线松了、核心板没电或在重启…… | 告诉人先修好和核心板的连接，再重新配对 |
| 503 | `E_NO_MODULE` / `E_FAILED` | `POST /v1/face_type` 屏未连接（`E_NO_MODULE`）或写入失败/超时（`E_FAILED`），回复带 `persisted: false` | 检查头部面部屏串口（/dev/rwc-face）连接与日志后重试。 | 提醒操作员检查屏连接后重试 |
| 503 | `E_BUSY` | `GET /v1/events` 并发事件流连接数已达上限（16 条） | 关闭不再使用的事件流连接后再重连；急停与普通工具调用不受影响。 | 关闭多余事件流后重连 |
| 504 | `E_TIMEOUT` | 一次工具调用超过 120 秒还没做完，服务器不再等 | 动作可能还在进行：先 robot_status 看一眼，必要时 stop_all。 | 先看状态，不要重发同一个动作 |
| 422 | `E_CORE` | 核心板通信抛出了未归类的错误 | 无 | 同 `E_INTERNAL` |
| 422 | `E_UNKNOWN_TOOL` | 没有这个工具 | 先调 list_modules 或重新获取工具列表。 | 重新 `GET /v1/tools` |
| 422 | `E_PERMISSION` | 角色不能调用这个工具 | 需要 agent 角色的令牌。 | 告诉人 |
| 422 | `E_PAYLOAD` | 工具参数不对：缺参数、多参数、类型不对、枚举不对、字符串太长 | 看工具说明里的参数表。/ 可用参数：… | 按 `inputSchema` 修正 |
| 422 | `E_LIMIT` | 数值超出范围（schema 或核心板清单） | 改到范围内。/ 参数超出这个模块的上限；把数改小，或者分几步做。 | 改小，分几步做 |
| 422 | `E_RATE` | 调用太频繁（10 秒超过 40 次，或运动指令每秒超过 5 条） | 等结果回来再发下一条；不要轮询，用 robot_status 一次看全。/ 运动类工具会等动作做完才返回，逐条调用即可。 | 放慢 |
| 422 | `E_KEEP_OUT` | 路径检查：会碰到机器人自己 | 换一个中间姿态（先 arm_pose ready），或换个目标点。 | 换姿态或目标 |
| 422 | `E_TILT` | 机身倾斜 | 请人检查地面和机器人。/ 先让底盘回到平地。 | 停下，找人 |
| 422 | `E_UNREACHABLE` | 够不到 | 最近能到 [x, y, z]……把底盘挪近（move_base），或改 approach。 | 挪近底盘，或换朝向 |
| 422 | `E_NO_MODULE` | 这个口上没有模块或模块没就绪（也用于摄像头设备不在） | 这个口上没有模块或模块没就绪；用 list_modules 看现在装了什么。 | 换别的做法，或请人插好模块 |
| 422 | `E_NOT_READY` | 模块还在上电、有故障，或缺标定 | 模块还在上电、有故障，或缺标定（称重梁没标定、称重芯片没起来或夹爪力矩上限没核实时不能按力合拢；力矩上限没核实时 hand_open 也禁止合拢，仅允许张开或保持；仅缺称重标定时仍可用 hand_open 按宽度张合）；用 list_modules 看 detail。 | 等几秒再看；不行就请人检查（力矩上限未核实时 `hand_open` 仅可张开或保持） |
| 422 | `E_UNSUPPORTED` | 这个模块不支持这个工具（例如对触控笔或通用腕座 `tool-g1` 调 `hand_open`），或没装 ffmpeg | 腕上是触控笔：用 tap_at。/ 这个腕上工具没有张合动作；用 list_modules 查看。/ 请人把触控笔装到这一侧腕口。 | 换工具，或请人换模块 |
| 422 | `E_UNKNOWN_ITEM` | 摄像头名字不对（真机）等 | 可用：head、right_wrist、left_wrist | 用对名字 |
| 422 | `E_BUSY` | 模块正在做不能打断的动作；配对窗口开着时 agent 拍照；配对或物理确认期间调用 `face`（含 operator） | 这个模块正在做一个不能打断的动作；等它做完，或先 stop_all。/ 屏上正在显示配对码或确认提示；等配对或确认结束后再调用。 | 等，或 `stop_all`；配对/确认期等结束 |
| 422 | `E_SAFE_STOP` | 保护停止中（工具调用）。`/v1/resume` 被拒时同名，但回 409 | 机器人处在保护停止：先请人到现场检查；急停要人工旋开，再由操作员恢复（rwc resume，并在 10 秒内按一下背部确认键）。只是 host_timeout（链路刚断过）的话，重新连上会自己解除。 | 停止下指令，请人处理；只是 `host_timeout` 就稍等再看 |
| 422 | `E_TIMEOUT` | 等核心板回应超时、动作超时被中止，或走完了却没到目标（消息里写“没到位：目标…，实际…”）（和上面服务器 120 秒的 504 不同） | 看 robot_status；如果链路断了，机器人会自己保护停止。/ 没按时做完，或没走到目标就停住了：多半是被东西挡住、负载太重或舵机没力。看一眼摄像头，绕开或放下东西再试。 | 看状态和摄像头，再决定；不要原样重发 |
| 422 | `E_BUS` | 舵机没有应答，或自己重启过 | 舵机没有应答或刚重启过（线松了、掉电、烧了）：动作已停，这个部位不能再动。看 robot_status 的 warnings：关于它的那条没了再试，一直都在就请人检查接线和供电。 | 停用这个部位，告诉人 |
| 422 | `E_BLOCKED` | 底盘：前面有东西、没有地面、碰到了，或轮子转不动。手臂：动着时碰到东西 | 碰到东西、被挡住，或者前面没有地面，已经停下。message 里写了是哪边、还能往哪走。先 camera_snapshot 看一眼，再往反方向退或绕开；不要原样重试。防撞圈一直报碰到、附近却没有东西，就请人检查。 | 看一眼，退开或绕开 |
| 422 | `E_LINK` | 机器人电脑和核心板之间的链路断着（动作类工具、`list_modules`、`stop_all`；`robot_status`、`camera_snapshot`、`face`、`say` 照常） | 机器人电脑和核心板之间的线松了、核心板没电或在重启；后台每隔几秒自动重连。链路断开 1 秒，核心板会自己停下所有动作。过几秒再看 robot_status；一直连不上就请人检查。 | 过几秒看 `core_connected`；连不上就请人检查 |
| 422 | `E_ABORTED` | 动作被打断 | 被 stop_all 或新指令打断就重新下；被保护停止就先看 robot_status。 | 按提示 |
| 422 | `E_FAILED` | 动作没做完 | 同上 | 按提示 |
| 422 | `E_INTERNAL` | 核心板或摄像头内部错误（取图失败等） | 过几秒再试；一直失败就重新插拔该模块。（摄像头） | 重试一次，仍失败就请人检查 |
| 422 | `E_CONFIRM` | 核心板要求的物理确认没等到（工具调用里少见；恢复和配对里见上面的 409、403） | 要人在机器人跟前 10 秒内按一下背部确认键；没人按就不生效。 | 告诉人，agent 不能代按 |
| 422 | 其他 `E_…` | 核心协议的其他错误名（`E_FRAME`、`E_VERSION`、`E_NO_PORT`、`E_BUDGET`、`E_OVERCURRENT`、`E_ID_INVALID`、`E_MANIFEST_MISSING`、`E_MANIFEST_MISMATCH`、`E_RESOURCE` 等） | 无 | 记下 `message`，请人检查 |

补充：

- `E_PERMISSION` 有两种来源：端点级（403）和工具级（422）。例如 observer 调用 `look`，得到的是 422；agent 读 `/v1/audit`，得到的是 403。
- `E_LINK` 有两种来源：MCP 桥连不上机器人时自己生成（1.1）；机器人连得上，但它和核心板之间断了，由机器人给。都表示动作指令到不了。
- 核心板的错误名和编号的对应关系（`E_BUSY`、`E_TIMEOUT` 等）见 `rwc_h1a/proto/frame.py` 的 `ERR_NAMES`（0 `OK`、1 `E_FRAME` … 21 `E_CONFIRM`、22 `E_RESOURCE`、23 `E_INTERNAL`、24 `E_BLOCKED`；10 `W_CLAMPED` 是警告，不是错误）。
- 并非每个核心协议错误码都配了 `hint`；只有 10 个有，见 `rwc_h1a/robot.py` 的 `HINTS`（`E_LIMIT`、`E_SAFE_STOP`、`E_BUSY`、`E_NO_MODULE`、`E_NOT_READY`、`E_PERMISSION`、`E_TIMEOUT`、`E_CONFIRM`、`E_BUS`、`E_BLOCKED`）；过热和断线另有专门的两句（`HOT_HINT`、`LINK_HINT`）。

---

## 7. 事件

### 7.1 事件流

`GET /v1/events?since=<id>`，Server-Sent Events。每条事件三行加一个空行：

```
id: 7
event: auto_retract
data: {"event": "auto_retract", "source": "robot", "severity": "warning", "port": 1, "data": {"arm": "right", "why": "负载超过额定的 150% 已 5 s"}, "id": 7, "ts": 1797175772.4, "boot": "9f3a1c2e", "module": "right_arm"}
```

- `id`：机器人给的递增编号，从 1 开始；守护进程重启后重新从 1 开始（见 `rwc_h1a/robot.py` 的 `_push_event`）。每条事件都带 `boot`，重启后会换；客户端也可以用 `GET /v1/info` 的 `boot` 判断机器人是否重启过。
- `event`：事件名。
- `data`：一行 JSON，即事件本身。

这不是一问一答的长轮询，而是一条一直开着的流：服务器在没有新事件时最多等 15 秒，然后发一行 `: keepalive`；有事件就立刻发出。每次心跳或推送事件前会复查令牌有效性，令牌被吊销后会立即唤醒并关闭连接；同时最多允许 16 条并发事件流（超出回 503 `E_BUSY`）。连接断了，客户端自己重连，把最后收到的 `id` 填进 `since`，就不会漏。缓冲区只留最近 500 条，重连得太晚会丢。如果重连时给的 `since` 比机器人当前的最新编号还大（机器人重启过），服务器从 0 开始重新给，客户端不用自己重设。

### 7.2 事件字段

| 字段 | 含义 |
|---|---|
| `id` | 编号（机器人赋予） |
| `ts` | 守护进程收到时的时间（Unix 秒，小数） |
| `boot` | 本次守护进程启动时随机生成的 8 位十六进制，同 `GET /v1/info` 的 `boot` |
| `event` | 事件名 |
| `source` | `core`（核心板系统事件）、`module`（模块事件）、`robot`（树莓派自己） |
| `severity` | `info`、`warning`、`critical` |
| `port` | 口号 0–5；系统事件为 -1；机器人自己的事件可能没有这个字段 |
| `module` | 口名（`head`、`right_arm`……），只在口号不小于 0 时有 |
| `data` | 事件附带的数据，字段因事件而异 |
| `t_us` | 核心板时钟的微秒数（来自核心板的事件才有） |

### 7.3 事件种类

#### 核心板的系统事件（`source: core`）

出处：`rwc_h1a/sim/core_sim.py`、`rwc_h1a/robot.py`、固件 `firmware/h-core/src/core.cpp`。

| 事件 | `severity` | `data` | 含义 |
|---|---|---|---|
| `port_attached` | info | `state`、`model` | 某口插上了模块 |
| `port_detached` | info | 无 | 某口的模块被拔出 |
| `confirm_long_press` | info | 无 | 确认键长按 3 秒（配对窗口由它触发） |
| `confirm_requested` | info | `ref`、`note` | 某个操作在等人按确认键（10 秒内） |
| `estop_pressed` | critical | 无 | 急停按下 |
| `estop_released` | info | `note`：要人工 resume 才能恢复 | 急停旋开 |
| `safe_stop` | critical | `cause`：`estop`、`host_timeout` 或 `battery`（电池，固件） | 进入保护停止 |
| `resumed` | info | 无 | 保护停止被恢复 |
| `host_timeout` | critical | `seconds` | 核心板很久没收到树莓派的帧 |
| `battery_low` | warning | `vbat` | 电压连续 1 秒低于告警值 |
| `overcurrent` | critical | 无 | 某口过流，已断电（固件） |
| `servo_lost` | critical | `servo`、`joint`、`cause`：`no_reply` 或 `reboot`、`power_off` | 某个舵机没有应答，或自己重启过。`power_off` 为真表示这个口已断电 |
| `servo_back` | info | `servo`、`joint` | 那个舵机又应答了，又能接动作。`info` 级，不推给 agent：agent 看 `warnings` |

核心板按清单监测带上限的属性，越限时发出（`source: core`，`severity: critical`，`data` 里有 `property`、`value`、`limit`）：

| 事件 | 含义 |
|---|---|
| `over_force` | 夹持力越限（该模块清单声明了这个事件时） |
| `tilt_stop` | 机身倾斜越限 |
| `overheat` | 温度越限 |
| `limit_exceeded` | 其他属性越限，或清单没声明上面这些事件时 |

#### 模块事件（`source: module`）

按模块清单声明，核心板在模块报告时转发。出处：`manifests/*.json`。是否每一种在真机上都会发出，没有逐项核对。

| 模块 | 事件 | `severity` |
|---|---|---|
| 手臂 | `teach_pressed`、`teach_released`（示教按键） | info |
| 手臂 | `stall`（堵转） | warning |
| 手臂 | `overheat` | critical |
| 手臂、底盘、头、夹爪、吸盘手、触控笔 | `disconnected` | warning |
| 底盘 | `tilt_warning` | warning |
| 底盘 | `tilt_stop` | critical |
| 底盘 | `stall` | warning |
| 底盘、头、吸盘手 | `overheat` | critical |
| 夹爪 | `over_force` | critical |
| 夹爪 | `grasp_lost`（夹着的东西掉了） | warning |
| 吸盘手 | `no_seal`、`seal_lost` | warning |

清单声明了 `core_reaction`（停止或断电）的事件，核心板会同时让该模块停下。

#### 机器人自己的事件（`source: robot`）

| 事件 | `severity` | `data` | 含义 |
|---|---|---|---|
| `tools_changed` | info | `version`：新的工具表版本号 | 工具表变了，重新 `GET /v1/tools`（见 3.5） |
| `auto_retract` | warning | `arm`：`right`/`left`；`why`：原因文字 | 某条臂超载或过热，已先发 `stop` 并触发安全检查后收臂（见 5.2）。带 `port` 和 `module` |
| `auto_retract_blocked` | warning | `arm`、`why`、`code`、`reason`、`hint` | 自动收臂路径受阻或执行失败，该臂已保持停止，等待人工处理（见 5.2）。带 `port` 和 `module` |
| `core_offline` | critical | 无 | 和核心板的链路断了：动作指令到不了，核心板 1 秒后自己停下。后台在重连 |
| `core_online` | info | 无 | 又连上了；断线前的动作不会继续 |
| `paired` | info | `name`、`role`、`id`：新令牌的名字、角色、编号 | 有人配对成功（不含令牌和配对码） |
| `face_changed` | info | `face`：新的面型号 | operator 调了 `POST /v1/face_type`（见 2.14） |

### 7.4 怎么用

- 程序开始时订阅一条事件流，`since=0`，先把缓冲区里的旧事件读掉。同时记下 `GET /v1/info` 的 `boot`。
- 收到 `safe_stop`、`estop_pressed`、`host_timeout`、`auto_retract`、`auto_retract_blocked`、`overheat`、`over_force`、`tilt_stop`、`servo_lost`、`core_offline`：停下手上的计划，`robot_status`，再决定。不订阅事件流的程序，看每个工具结果里的 `alerts` 和 `robot_status` 的 `recent_alerts` 也能看到这些告警。
- 收到 `tools_changed`：重新取工具表。
- 收到 `confirm_requested`：有人（或你）发起的操作在等物理确认，agent 不能代替按键。
- 命令行看实时事件：`rwc events`。
- Python：`for ev in api.events(since): ...`，断线后自己重连。MCP 桥会自己订阅，转发 `tools_changed` 和告警（见 1.1）；断线后自己按 1、2、4 … 最多 30 秒的间隔重连。

---

## 8. 示例

下面的例子的主机名、令牌是占位的。**所有例子在模拟器上跑通过**（模拟器没有杯子，所以抓不到）；真机**未实测**。

### 8.1 curl

```sh
BASE=https://rwc-h1a-1a2b.local:8443          # 也可以用 IP
TOKEN=rwc_xxxxxxxx                            # rwc pair 配好后，在 ~/.config/rwc/robots.json 里
AUTH="Authorization: Bearer $TOKEN"
# -k 跳过证书校验，只用于试一试；正式使用请用 Python 客户端，它会核对指纹

# 看一下机器人（不需要令牌）
curl -sk $BASE/v1/info

# 取状态
curl -sk -H "$AUTH" $BASE/v1/status

# 工具表
curl -sk -H "$AUTH" $BASE/v1/tools

# 看一眼：直接存成图片
curl -sk -H "$AUTH" -o head.jpg $BASE/v1/camera/head.jpg

# 转头，对准桌面上的杯子
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/look_at -d '{"args":{"x":176,"y":330,"z":740}}'

# 手臂到准备姿态，张开手
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/arm_pose -d '{"args":{"arm":"right","pose":"ready"}}'
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/hand_open -d '{"args":{"hand":"right"}}'

# 先试算，再伸手
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/arm_reach \
     -d '{"args":{"arm":"right","x":176,"y":330,"z":740,"approach":"forward","dry_run":true}}'
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/arm_reach \
     -d '{"args":{"arm":"right","x":176,"y":330,"z":740,"approach":"forward"}}'

# 抓，看 result.holding
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/hand_grasp -d '{"args":{"hand":"right","force_n":8}}'

# 松手
curl -sk -H "$AUTH" -X POST $BASE/v1/tools/hand_release -d '{"args":{"hand":"right"}}'

# 事件流（-N 不缓冲）
curl -skN -H "$AUTH" "$BASE/v1/events?since=0"

# 立刻停
curl -sk -H "$AUTH" -X POST $BASE/v1/stop -d '{}'
```

如果想让 curl 也固定公钥，可以用 `--pinnedpubkey`，公钥哈希用 `openssl` 从机器人证书里算（未实测）。

配对（配对码是屏幕上的 6 位数；`role` 不写就是 `agent`）。用 curl 直接配对就跳过了 `rwc pair` 的指纹核对，先自己把 `/v1/info` 里的指纹前 16 位和屏幕上的比一遍：

```sh
curl -sk -X POST $BASE/v1/pair -d '{"code":"482913","name":"my-laptop","role":"agent"}'
```

要 `operator` 时，机器人在配对码对了之后还等现场的人在 10 秒内短按确认键，请求会挂着等（超时设长一点，例如 `-m 30`），没人按回 403 `E_CONFIRM`。

在本机模拟器上，把 `https` 换成 `http`，主机换成 `127.0.0.1:8765`，去掉 `-k`。

### 8.2 Python

在已经用 `rwc pair` 配过对的电脑上（需要 `rwc_h1a` 在 Python 的搜索路径里）：

```python
import base64

from rwc_h1a.client import ApiError, api_for

api, name = api_for()                        # 读 robots.json；也可 api_for("rwc-h1a-1a2b")

# 1. 取状态
st = api.status()
print(st["modules"], st["warnings"])

# 2. 看一眼
snap = api.call("camera_snapshot", {"camera": "head"})
ext = ".png" if snap["mime"] == "image/png" else ".jpg"
with open("head" + ext, "wb") as f:
    f.write(base64.b64decode(snap["image_base64"]))

# 3. 伸手抓杯子（72 cm 桌沿上 60 mm 高的杯子，从前面夹）
try:
    api.call("look_at", {"x": 176, "y": 330, "z": 740})
    api.call("arm_pose", {"arm": "right", "pose": "ready"})
    api.call("hand_open", {"hand": "right"})
    plan = api.call("arm_reach", {"arm": "right", "x": 176, "y": 330, "z": 740,
                                  "approach": "forward", "dry_run": True})
    if not plan["reachable"]:
        raise SystemExit(f"做不了：{plan['code']} {plan['problem']}；{plan['hint']}")
    api.call("arm_reach", {"arm": "right", "x": 176, "y": 330, "z": 740, "approach": "forward"})
    grasp = api.call("hand_grasp", {"hand": "right", "force_n": 8})
    if not grasp["result"].get("holding"):
        print("没抓到：", grasp.get("note"))        # 不是错误，要自己判断
    else:
        # 4. 递给人，松手
        api.call("arm_pose", {"arm": "right", "pose": "handover"})
        api.call("hand_release", {"hand": "right"})
except ApiError as e:
    # 被安全层拦下或出错：读 code 和 hint，改计划；有疑问就先停
    print(e.status, e.body.get("code"), e.body.get("message"), e.body.get("hint"))
    api.stop()
```

### 8.3 读事件

```python
import time

since, boot = 0, None
while True:
    try:
        b = api.info()["boot"]
        if b != boot:
            boot, since = b, 0                 # 机器人重启过：事件编号从头算
        for ev in api.events(since):
            since = ev["id"]
            if ev["event"] in ("safe_stop", "estop_pressed", "auto_retract"):
                api.stop()
            elif ev["event"] == "tools_changed":
                tools = api.tools()["tools"]
    except Exception:
        pass                                   # 断了就重连，since 会保留
    time.sleep(3)
```

---

## 附录：本文对应的源码

`rwc_h1a/server.py`、`auth.py`、`client.py`、`cli.py`、`mcp_server.py`、`robotd.py`、`robot.py`、`safety.py`、`kin.py`、`face.py`、`media.py`、`manifest.py`、`proto/frame.py`；`manifests/*.json`；`pyproject.toml`；`tests/test_api.py`、`test_safety.py`、`test_link.py`、`test_face_link.py`、`workspace_scan.py`；`docs/workspace.json`。

## 测试

一条命令跑全部：`sh tests/run_all.sh`（在软件包根目录；不需要机器人，要 Python 3.9 及以上和 clang++ 或 g++；3.9 和 3.12 都跑过；按 `deploy/rwc-robotd.service` 启用 `-P` 运行守护进程则需 Python 3.11+）。它先编译并检查三块固件（核心板、面部屏、V1 吸盘手参考固件），再跑下面九组 Python 用例，共 276 条：

| 用例文件 | 条数 | 测什么 |
|---|---|---|
| `test_proto` | 14 | 协议的帧、校验、记录编解码，清单限值，工具生成 |
| `test_link` | 12 | 和核心板的链路：拔线时在途调用立即报 `E_LINK`、重连后先停再恢复状态、快速拔插不留下没人管的动作、开机时没有核心板也能启动、核心板卡死会重开串口、核心板重启、伪终端串口反复拔插不漏句柄、报文号跳过 0 和还在等回应的号 |
| `test_safety` | 49 | 起步贴着禁区只许慢速离开、连续插拔时订阅不漏、过载计时与过温单次锁存滞回（65/58 ℃）、审计日志轮转、`say` 参数隔离/控制字符过滤/后台子进程回收/时长估算与可取消代际 `speaking` 表情定时器、指尖套件缓存即时同步、物理确认期间 `face` 锁定、`FaceLink` 读回/断线重连/无 fd 泄漏、`SimFace`/`FaceLink` 历史有界（200 条）与配对码/二维码脱敏、配对 `name` 控制字符拒绝与 `tokens.json` `fsync`、按令牌 `id` 限速、TLS `CN` 字符集校验、头部摄像头 47 mm 横向偏置、`rwc pair --uri` 解析、`rwc doctor` 离线自检（正常/清单篡改/`BASE_R` 不一致/指纹校验/`--insecure-no-pin`/仓库外跳过）、`rwc base-test` 底盘抬升点动门禁（缺 `--wheels-lifted` 退出 2/`--dry-run` 六步/参数钳位与非有限值拒绝/异常时 `finally` 调 `stop`）、通用腕座 `tool-g1` 状态/TCP/工具表与热插拔旧状态清理、MCP 桥 HTTPS 指纹校验/令牌来源与并发 `stop_all`、取工具表卡住时 `stop_all` 不排队、自动收臂先停后查与双臂并发规划锁、过热的臂凉下来之前不接受 agent 动作、舵机失联怎样传到 agent |
| `test_face_link` | 4 | 面部屏串口、面型号 |
| `test_guard` | 36 | 避障、防跌落、碰撞停车、检修模式、急停两条路互查、低电先收臂；模拟核心和真固件各跑一遍 |
| `test_sim` | 44 | 模拟核心加协议客户端（核心固件也要满足的行为，含拔臂时手随臂离开、关节到上限不误停、舵机失联/自己重启/被挡住、轮舵机失联切电、过热锁定、瞬间跌压不停机、通用腕座 `tool-g1` 识别与 TCP 50.0 mm） |
| `test_firmware` | 75 | 核心固件（C++，在电脑上跑）：模拟核心那套行为再跑一遍，加固件特有的硬件保护（含行进中 `host_timeout` 停轮、轮舵机 EEPROM 解锁回读、6° 倾斜停机、软指 8 N 固件封顶、`cap_ok` 合拢门禁、`hand-p1` 过温事件与持续过力重复回退、`nau_read`/电池传感掉线、`resume`/`subscribe` 边界、V1 `P_POWER_OFF` 断 12 V 与事件去重、1-Wire 错峰识别、通用腕座 `tool-g1` 挂载/摘要一致且腕口仅开 5 V 不开 12 V、电源板 `INA219` `0x45` 遥测与 NACK 自动回退 ADC；急停后手臂垂下再恢复不猛跳、恢复时舵机没应答只断那一口） |
| `test_api` | 21 | 本文的接口、配对、权限、急停和恢复、MCP 桥、请求体/鉴权顺序、静默 TLS 不阻塞、`/v1/pair` 按 IP 限流与审计合并、`/v1/face_type` 503 失败返回与指尖缓存同步、SSE 并发上限（503 `E_BUSY`）与吊销令牌立即断开、500 错误脱敏、MCP `--token-file` 与并发 `stop_all`，接模拟核心 |
| `test_api_firmware` | 21 | 同上 21 条，接真固件 |

2026-12-22 全部通过。这些都在电脑上跑，不代替真机上的首台核对。
