# 联网与配对

| 项目 | 内容 |
|---|---|
| 文档号 | RWC-H1A-NET-001 |
| 版本 | 0.1 |
| 日期 | 2026-12-14 |
| 状态 | 草案：在电脑上用模拟器和固件对照测过，未上真机 |
| 适用 | RWC-H1A 轮式人形机器人（树莓派 5 + 核心板）的局域网接入、证书、配对和令牌 |
| 配套文档 | RWC-H1A-API-001《机器人接口与 agent 工具》 |

## 前言

使命：让每个 AI 拥有身体。

机器人要让 agent 用起来，先要解决三件事：电脑怎么找到它、怎么确认连的是它、怎么让它认得这台电脑。本文只讲这三件事，以及与之相关的安全边界。接口和工具见 API-001。

本文的事实都出自软件包源码，括号里标出处，路径相对软件包根目录。凡是“未实测”的地方，都是只在模拟器或代码层面核对过，没有在真机上跑过。

名词：

- 机器人：整机。其中树莓派 5 上跑守护进程 `rwc-robotd`，提供 HTTPS 接口。
- 电脑：运行 agent 或命令行 `rwc` 的那台机器。
- 确认键：机器人背部的物理按键，接在核心板上。

---

## 1. 网络拓扑

### 1.1 总体

```
 agent ── MCP ──> rwc-mcp（电脑上） ─┐
 命令行 rwc（电脑上） ───────────────┼── HTTPS，端口 8443 ──> rwc-robotd（机器人里的树莓派 5）
 自己写的程序（Python / curl） ──────┘                              │ USB 虚拟串口 /dev/rwc-core
                                                                    └─> 核心板 ──> 各模块
```

- 机器人连用户自己的 Wi-Fi（树莓派自带的无线网卡）。电脑和机器人在同一个局域网里。
- 软件不依赖任何云服务。守护进程不主动连接任何外部地址（代码里没有对外的连接；见 `rwc_h1a/robotd.py`、`rwc_h1a/server.py`）。
- 接口只用标准库实现，HTTPS，JSON（见 `rwc_h1a/server.py`）。

### 1.2 地址和端口

| 项目 | 值 | 出处 |
|---|---|---|
| 默认端口 | 8443。`/etc/rwc/robot.json` 里的 `port` 优先，命令行 `--port` 更优先 | `rwc_h1a/robotd.py`、`deploy/install.sh`（建配置文件时写 8443） |
| 默认监听 | `0.0.0.0`（所有网卡）；加 `--http`（只在模拟器用）时是 `127.0.0.1`。配置文件的 `bind`、命令行 `--bind` 可改 | `rwc_h1a/robotd.py`（`--bind`） |
| 机器人名字 | 默认取树莓派的主机名（第一段）。配置文件的 `name` 优先，命令行 `--name` 更优先 | `rwc_h1a/robotd.py`、`deploy/install.sh`（建配置文件时写主机名） |
| 局域网域名 | `主机名.local` | `deploy/install.sh` 最后一行的提示、`rwc_h1a/robotd.py`（证书 CN 和二维码里的 host） |
| 服务发现 | avahi，服务类型 `_rwc._tcp`，端口跟着 `/etc/rwc/robot.json` 的 `port`（`install.sh` 填进去，默认 8443） | `deploy/rwc.service`、`deploy/install.sh` |
| 服务发现附带的文字记录 | `api=rwc-h1a/1`、`model=RWC-H1A` | `deploy/rwc.service` |

服务发现只广播名字、端口和这两条文字记录，不广播任何密钥（见 `deploy/rwc.service` 的注释）。

### 1.3 用主机名找到机器人

电脑用 `主机名.local` 访问机器人，例如 `rwc-h1a-1a2b.local`。主机名在写卡时设定（见 2.1）。这个名字能否解析，取决于电脑系统是否支持 mDNS，本软件管不到，也没有逐个系统实测。解析不了时，直接用机器人的 IP 地址代替：客户端不校验主机名，只校验证书指纹（见 3.3，`rwc_h1a/client.py` 中 `check_hostname = False`）。

---

## 2. 首次联网和安装

### 2.1 设 Wi-Fi

`deploy/install.sh` 不保存 Wi-Fi 密码（见该脚本第 3 行注释）。设 Wi-Fi 有两种办法：

1. 给树莓派写系统卡时，在 Raspberry Pi Imager 里填 Wi-Fi 名称和密码，同时设定主机名。
2. 机器人已经开机、能接键盘和屏幕时，在机器人上运行 `nmtui`，选择无线网络。

系统要求：Raspberry Pi OS Bookworm 64 位（见 `deploy/install.sh` 第 2 行）。

### 2.2 安装控制软件（在机器人上）

把软件包放到机器人上，进入软件包根目录，运行：

```
sudo sh deploy/install.sh
```

脚本按顺序做这些事（见 `deploy/install.sh`）：

| 步骤 | 做了什么 |
|---|---|
| 1 | `apt-get update`，再 `apt-get install -y --no-install-recommends python3 openssl ffmpeg espeak-ng avahi-daemon`。 |
| 2 | 没有 `rwc` 用户就建一个系统用户：家目录 `/var/lib/rwc`，登录 shell 为 `/usr/sbin/nologin`。 |
| 3 | 把 `rwc` 用户加入 `dialout`、`video`、`audio` 三个组（串口、摄像头、声卡）。 |
| 4 | 建目录 `/opt/rwc`（权限 0755）。 |
| 5 | 把 `rwc_h1a` 和 `manifests` 复制到 `/opt/rwc/`。 |
| 6 | 安装 `deploy/99-rwc.rules` 到 `/etc/udev/rules.d/99-rwc.rules`（设备固定名，见 8.2）。 |
| 7 | 建目录 `/etc/rwc`（0755）。没有 `/etc/rwc/robot.json` 就建一个：`name` 取主机名，`port` 为 8443；已有就不覆盖。文件权限 0644（内容见 2.5）。 |
| 8 | 从 `robot.json` 读出端口，把 `deploy/rwc.service` 里的 `<port>8443</port>` 换成它，装到 `/etc/avahi/services/rwc.service`（服务发现）。 |
| 9 | 安装 `deploy/rwc-robotd.service` 到 `/etc/systemd/system/rwc-robotd.service`。 |
| 10 | `udevadm control --reload && udevadm trigger`。 |
| 11 | `systemctl daemon-reload`。 |
| 12 | `systemctl enable --now avahi-daemon rwc-robotd`：开机自启并立即启动。 |
| 13 | 打印提示：`rwc pair <主机名>.local --port <端口>`，并提醒先在机器人背后长按确认键 3 秒；再提醒换了前壳要用 `rwc face-type F2`（见 2.5）。 |

守护进程的运行方式（见 `deploy/rwc-robotd.service`）：

- 以 `rwc` 用户运行，附加组 `dialout video audio`。
- 环境变量 `PYTHONPATH=/opt/rwc`。
- 命令：`/usr/bin/python3 -P -s -m rwc_h1a.robotd --config /etc/rwc/robot.json --core /dev/rwc-core --state-dir /var/lib/rwc --manifests /opt/rwc/manifests`。
- 失败后 2 秒重启（`Restart=on-failure`、`RestartSec=2`）。
- 状态目录 `/var/lib/rwc`，权限 0700（`StateDirectory=rwc`、`StateDirectoryMode=0700`）。
- 收紧权限：`NoNewPrivileges`、`ProtectSystem=strict`（只有 `/var/lib/rwc` 可写）、`ProtectHome`、`PrivateTmp`、空的 `CapabilityBoundingSet`、只许 `AF_INET`/`AF_INET6`/`AF_UNIX`。

为什么不用 `-I`：`-I`（隔离模式）会忽略 `PYTHON*` 环境变量，包括 `PYTHONPATH`，服务就找不到 `/opt/rwc` 下的 `rwc_h1a`，起不来（在电脑上对一个临时包验证过：加了 `-I` 报 `No module named ...`，去掉才找得到）。单元里改用 `-P`（不把当前目录加进搜索路径）加 `-s`（不读用户目录的包），隔离的效果一样严。`-P` 选项自 Python 3.11 起提供，因此按该 systemd 单元运行守护进程要求 **Python 3.11 及以上**（客户端/命令行仍为 3.9+）。这一点未在真机上实测，上机时第一件事仍是看 `systemctl status rwc-robotd`。

### 2.3 安装命令行（在电脑上）

电脑上需要 `rwc`（命令行）和 `rwc-mcp`（MCP 桥）。它们由 `pyproject.toml` 定义：

| 命令 | 入口 |
|---|---|
| `rwc` | `rwc_h1a.cli:main` |
| `rwc-robotd` | `rwc_h1a.robotd:main`（机器人上用） |
| `rwc-mcp` | `rwc_h1a.mcp_server:main` |

要求 Python 3.9 及以上，没有第三方依赖（见 `pyproject.toml`）。用 `pip` 从软件包根目录安装即可；软件包以后怎么发布，待定。

### 2.4 没有机器人时：模拟器

```
python3 -m rwc_h1a.robotd --sim --http --port 8765 --pair-now
```

模拟器不加密：`--http` 时 `--bind` 默认就是 127.0.0.1，给别的地址会报错（`--http 只能配 --bind 127.0.0.1`）。启动时自动打开配对窗口，并在标准输出打印配对码。电脑上配对时加 `--http`：`rwc pair 127.0.0.1 --port 8765 --http`。

### 2.5 守护进程的参数和配置文件

配置文件 `/etc/rwc/robot.json`：JSON，由 `--config` 指定（服务单元里已经写了；没指定、或文件不存在就不读）。`install.sh` 建出来的是 `{"name": "<主机名>", "port": 8443}`。可以写的键：

| 键 | 含义 | 没写时 |
|---|---|---|
| `name` | 机器人名字（也是证书的 `CN=<名字>.local` 和二维码里的主机名） | 主机名第一段 |
| `port` | 端口 | 8443 |
| `face_type` | 面型号 F0 / F1 / F2 / F3；写了就每次启动以它为准 | 用屏板里记的；从没设过按 F0 |
| `core` | 核心板串口，或 `tcp:主机:端口` | `/dev/rwc-core` |
| `bind` | 监听地址 | `0.0.0.0`；`--http` 时 `127.0.0.1` |

命令行参数优先于配置文件。其余参数：`--sim`（用内置模拟核心）、`--http`（不加密，只许 127.0.0.1）、`--state-dir`（默认 `/var/lib/rwc`，或环境变量 `RWC_STATE`）、`--manifests`、`--face-dev`（默认 `/dev/rwc-face`）、`--pair-now`（模拟时启动就开配对窗口）、`-v`。

面型号（F0 标准面罩、F1 全屏面、F2 隐私面、F3 开放面）存在屏板的闪存里，重启也记得。换了前壳后，用 operator 令牌运行 `rwc face-type F2` 设一次（`POST /v1/face_type`，见 API-001 2.14）。如果配置文件里写了 `face_type`，每次启动以配置为准：和屏里记的不同，就把屏里的改写成配置的；这时用 `rwc face-type` 改的，下次启动会被配置改回去。

---

## 3. 加密和身份

### 3.1 自签名证书

- 守护进程第一次启动时，如果 `/var/lib/rwc/tls/` 里没有证书，就用 `openssl` 生成一张自签名证书（见 `rwc_h1a/robotd.py` 的 `ensure_cert`）：
  - 算法 RSA 2048，有效期 3650 天（10 年）。
  - 主体只有一项：`CN=<机器人名>.local`（`ensure_cert` 在调用 `openssl` 前校验 `cn`：仅允许 1–64 个 ASCII 字母、数字、点、下划线、连字符或空格，且不能全为空白或含 `/` 与控制字符）。
  - 文件：`/var/lib/rwc/tls/cert.pem`、`/var/lib/rwc/tls/key.pem`。目录权限 0700，私钥权限 0600。
- 证书生成后不会自动更换。只要这两个文件还在，指纹就不变。
- TLS 最低版本 TLS 1.2（见 `rwc_h1a/server.py`）。
- 指纹：证书 DER 编码的 SHA-256，写成 `AA:BB:...` 的 32 段大写十六进制（见 `rwc_h1a/server.py` 的 `cert_fingerprint`）。`GET /v1/info` 的 `fingerprint` 字段给出它。

### 3.2 为什么用自签名证书加指纹固定

机器人在用户家里的局域网内，没有公网域名，也没法让公共证书机构给 `xxx.local` 签证书。所以：

- 通信仍然全程加密（TLS）。
- 身份靠“指纹固定”：配对时记下机器人证书的指纹，之后每次连接都核对。证书一变就拒绝连接。这样同一局域网里的人没法冒充机器人去骗走令牌。

### 3.3 客户端怎么核对

见 `rwc_h1a/client.py`。

1. 客户端不用系统的证书库，也不核对主机名（`verify_mode = CERT_NONE`、`check_hostname = False`），改为自己算对方证书的 SHA-256 指纹。
2. 配对时，`rwc pair` 把看到的指纹记进 `robots.json` 的 `fingerprint` 字段（见 4.4）；仅首次拉取 `/v1/info` 核对指纹前临时启用 `insecure_no_pin=True`，核对通过后立即钉扎并关闭该标志。
3. 之后每次 `https://` 连接**必须**提供 `fingerprint`（否则 `RobotAPI` 拒绝连接并抛出 `PinError`，除非显式传入 `insecure_no_pin=True`；`rwc-mcp --url https://` 同样要求 `--fingerprint`，除非显式加 `--insecure-no-pin`）。对比不区分大小写；对不上就抛出 `PinError`，连接立即关闭，不发送任何请求，令牌不会发出去。
4. 命令行遇到 `PinError` 打印“安全检查不过：…”并以退出码 3 结束；MCP 桥把它作为 `E_LINK` 错误交给 agent（见 `rwc_h1a/cli.py`、`rwc_h1a/mcp_server.py`）。`rwc-mcp` 支持 `--token-file` 与 `RWC_TOKEN` 环境变量，避免把令牌暴露在命令行 `ps` 中（见 API-001 1.1）。
5. 客户端用明文 `http` 的唯一例外是本机（`127.0.0.1`、`localhost`、`::1`），给模拟器用。

### 3.4 首次配对时的指纹核对

首次配对时没有可比对的记录，所以要人工核对。`rwc pair` 在发出配对码**之前**强制做这一步（见 `rwc_h1a/cli.py` 的 `cmd_pair`）：

- 机器人面部屏幕在配对窗口里显示证书指纹的前 16 位十六进制（前 8 字节，写成 `AA:BB:CC:DD:EE:FF:00:11`，带冒号共 23 个字符；见 `rwc_h1a/robotd.py` 的 `wire_pairing`）。
- 有终端：`rwc pair` 打印它连上的那张证书的同样 23 个字符，问“和机器人面部屏上显示的指纹一样吗？”，输入 `y`（`yes`、`是` 也行）才继续，别的回答就停止。
- 没有终端（脚本、agent）：必须加 `--fingerprint <屏上显示的前 16 位>`（冒号、大小写不限，至少 16 位十六进制）。没有终端又不加，命令拒绝执行，不发配对码。
- 对不上：报“证书指纹对不上：你给的是 …，连上的是 …。可能有人冒充机器人，先别配。”，退出码 3，不发配对码。
- 发配对码的那条请求钉在刚核对过的这张证书上：核对和发码之间换了证书，连接直接拒绝。
- 模拟器（`--http`，不加密）没有指纹，跳过这一步。

核对仍是人做的：随手输入 `y`，或者把别处抄来的指纹填进 `--fingerprint`，就等于没核对。

### 3.5 指纹对不上时

典型报错（见 `rwc_h1a/client.py`）：

> 证书指纹对不上：记录的是 …，现在是 …。机器人重装过就重新配对；没重装过就可能有人冒充，先别连。

处理：

| 情况 | 做法 |
|---|---|
| 机器人重装过系统或删过 `/var/lib/rwc/tls/` | 正常。在电脑上删掉这台机器人在 `robots.json` 里的记录（见 7.3），重新配对。 |
| 没有做过上述操作 | 先别连。确认电脑连的是自家 Wi-Fi，确认机器人的 IP 地址，在机器人上核对指纹后再配对。 |

---

## 4. 配对

### 4.1 三种角色

角色在配对时由申请方在请求里指定（`role` 字段，默认 `agent`），之后固定在令牌上；要 `operator` 还要现场的人按一下确认键（4.3）。权限判断见 `rwc_h1a/server.py` 的 `_who` 和 `rwc_h1a/robot.py` 的 `ROLES`、`TOOLS`。

| 能做的事 | observer | agent | operator |
|---|---|---|---|
| `GET /v1/info`（不需要令牌） | 是 | 是 | 是 |
| 看状态 `GET /v1/status`、模块 `GET /v1/modules` | 是 | 是 | 是 |
| 取工具表 `GET /v1/tools`（只列出本角色能用的） | 是（3 个） | 是（全部） | 是（全部） |
| 订阅事件 `GET /v1/events` | 是 | 是 | 是 |
| 急停 `POST /v1/stop`（`stop_all`） | 是 | 是 | 是 |
| 调用 `robot_status`、`list_modules` | 是 | 是 | 是 |
| 拍照 `GET /v1/camera/...`、`camera_snapshot` | 否 | 是（配对窗口开着时否，见 4.2） | 是 |
| 调用动作工具（转头、移动底盘、手臂、手、触控笔） | 否 | 是 | 是 |
| 调用 `face` | 否 | 是（配对/确认期间否，见 4.2） | 是（配对/确认期间否，见 4.2） |
| 调用 `say`、模块生成的工具 | 否 | 是 | 是 |
| 看审计日志 `GET /v1/audit` | 否 | 否 | 是 |
| 列出令牌 `GET /v1/tokens` | 否 | 否 | 是 |
| 吊销令牌 `DELETE /v1/tokens/<id>` | 否 | 否 | 是 |
| 恢复保护停止 `POST /v1/resume`（还要现场按确认键，见 6.2） | 否 | 否 | 是 |
| 开检修模式 `POST /v1/bench`（避障、防跌落、防撞圈不参与停车；打开要现场按确认键） | 否 | 否 | 是 |
| 告诉机器人换了面 `POST /v1/face_type` | 否 | 否 | 是 |

说明：

- observer 的工具表只有 `robot_status`、`list_modules`、`stop_all`（`tests/test_api.py` 中 `test_02_roles` 核对过）。
- 角色高低：observer < agent < operator，高的包含低的全部权限。
- 全部角色都能急停。`stop_all` 不受限速约束（见 6.3）。
- 建议：给 agent 配 `agent` 角色；`operator` 留给人。理由见 6.5。
- 配对窗口开着时，agent 不能拍照（`E_BUSY`），operator 可以。

### 4.2 配对步骤

前提：电脑和机器人在同一局域网，机器人已启动，`rwc-robotd` 在运行。

1. 在机器人背后，长按确认键 3 秒。核心板检测到长按，发出 `confirm_long_press` 事件，守护进程随即打开 120 秒的配对窗口（见 `rwc_h1a/robot.py` 的 `_on_core_event`、`rwc_h1a/robotd.py` 的 `wire_pairing`）。
2. 面部屏幕显示（都显示 120 秒）：
   - 6 位配对码；
   - 证书指纹的前 16 位十六进制（23 个字符，带冒号）；
   - 二维码，内容是 `rwc://pair?host=<机器人名>.local&port=<端口>&code=<配对码>&fp=<64 位十六进制指纹>`。只有支持二维码的面型才会显示（F1 全屏面、F3 开放面；F0 标准面罩和 F2 隐私面只有文字）。见 `rwc_h1a/face.py` 的 `FACE_TYPES`。

   没有屏幕（屏没接、`/dev/rwc-face` 打不开）时，配对码改打到系统日志，同时有指纹前 16 位。在机器人上运行：`journalctl -u rwc-robotd -n 5`。
3. 在电脑上运行：

   ```
   rwc pair rwc-h1a-1a2b.local
   # 或直接粘贴扫码得到的二维码链接：
   rwc pair --uri 'rwc://pair?host=rwc-h1a-1a2b.local&port=8443&code=482913&fp=<64 位十六进制指纹>'
   ```

   命令做的事（见 `rwc_h1a/cli.py` 的 `cmd_pair`）：

   1. 连 `https://<host>:<端口>`，调用 `GET /v1/info`，打印机器人名字、型号，核对证书指纹前 16 位（交互确认，或用 `--fingerprint`；对不上就停，见 3.4）。
   2. 如果 `pairing_open` 为 `false`，提示你去长按确认键。
   3. 提示输入 6 位配对码（输入时不回显；也可用 `--code` 直接给）。
   4. 如果 `--role operator`，提醒你：发出配对码后 10 秒内，要在机器人背后短按一下确认键。
   5. 调用 `POST /v1/pair`（请求超时 30 秒，给操作员留出按键的时间），请求里带配对码、这台电脑的名字（`--as`，默认是系统用户名，最长 40 个字符）和角色（`--role`，默认 `agent`）。这一条请求钉在第 1 步看到的证书上。
   6. 把令牌和指纹写进本机的 `robots.json`（见 4.4），打印“配对成功”。令牌只在这一次返回，不会再显示。

   选项：`--uri`（解析 `rwc://pair?...` 配对链接并校验字段，拒绝控制字符与重复键；传 `--uri` 时可省略 `<主机>`，若同时给不同的 `<主机>` 与 `--uri` 会拒绝；显式 `--port`/`--code`/`--fingerprint` 优先于链接中的值）、`--port`（默认 8443，传 `--uri` 且链接带 `port` 时取链接值）、`--name`（这台机器人在本机叫什么，默认用机器人自己的名字）、`--as`、`--role`、`--code`、`--fingerprint`（屏上指纹的前 16 位，没有终端时必填）、`--http`（仅模拟器）。

4. 之后直接用：`rwc status`。

配对窗口的规则（见 `rwc_h1a/auth.py`）：

| 规则 | 值 |
|---|---|
| 窗口时长 | 120 秒 |
| 配对码 | 6 位数字，随机生成 |
| 输错次数 | 最多 5 次，第 5 次错误后窗口立即关闭，要重新长按 |
| 每次输错的延迟 | 服务器多等 0.5 秒再回复（拖慢猜码，期间占用同 IP 并发槽，见 `rwc_h1a/server.py`） |
| 按 IP 限流 | 同一来源 IP 最多 1 个并发、60 秒内最多 5 次失败尝试；超限回 429 `E_RATE`（附 `Retry-After`），不消耗配对码重试次数，且 60 秒内只记一条失败审计 |
| 一次长按发几个令牌 | 一个。配对码一提交且对了，窗口立即关闭（先认领，后发令牌）；要 operator 却没人按确认键，窗口也已经关了，要重新长按 |
| 要 operator 令牌 | 配对码对了之后，现场的人还要在 10 秒内短按确认键（见 4.3） |
| 再长按 | 重新生成配对码，旧码作废 |

窗口开着期间的保护（最长 120 秒）：

- agent 不能拍照（`camera_snapshot` 和 `/v1/camera/...` 回 `E_BUSY`）；operator 不受限。
- 所有外部 `face` 调用（含 operator）在配对窗口开着或等待背部确认键期间均回 `E_BUSY`，防止覆盖屏上的配对码、指纹或确认提示；`public_state()` 也不给配对码、二维码和屏上文字（`text` 为空并带 `"pairing": true`）。
- 配对码不出现在 `robot_status` 和审计日志里。`robot_status` 的 `warnings` 里会写“配对窗口开着”。

### 4.3 `POST /v1/pair`

不需要令牌。请求（JSON）：

```json
{"code": "482913", "name": "my-laptop", "role": "agent"}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `code` | 是 | 屏幕上的 6 位配对码 |
| `name` | 是 | 1–40 个字符，不能含 ASCII 控制字符或换行（`< 0x20` 或 `0x7f`），显示在令牌列表和审计日志里 |
| `role` | 否 | `observer`、`agent` 或 `operator`，默认 `agent`。要 `operator` 还要现场按确认键，见下 |

成功（200）：

```json
{"ok": true, "token": "rwc_...", "id": "a1b2c3d4", "role": "agent",
 "fingerprint": "AA:BB:...:FF"}
```

失败：

| HTTP | code | 含义 |
|---|---|---|
| 400 | `E_PAYLOAD` | 请求体 `Content-Length` 非法、不是 JSON 对象、`role` 不对、`name` 长度不对或含控制字符/换行 |
| 413 | `E_PAYLOAD` | 请求体超过 64 KiB |
| 429 | `E_RATE` | 同来源 IP 并发请求或 60 秒内失败已达 5 次（附 `Retry-After`） |
| 403 | `E_PAIRING_CLOSED` | 窗口没开、已过期，或已输错 5 次 |
| 403 | `E_PAIRING_CODE` | 配对码不对，消息里带“还能试 N 次” |
| 403 | `E_CONFIRM` | 要 `operator`，配对码对了，但 10 秒内没有人按背部确认键；没发令牌 |

处理顺序（见 `rwc_h1a/server.py` 的 `_pair`）：

1. 核对配对码并认领：对了，窗口立即关闭，一次长按只配一次。错了按 4.2 的规则计次。
2. 要的是 `operator`：面部屏显示“「名字」要当操作员？是就短按确认键”，机器人等现场的人在 10 秒内短按背部确认键。没按（或和核心板的链路出了问题）：403 `E_CONFIRM`，消息“10 秒内没有按背部确认键，没有发操作员令牌”，**不发令牌**，屏上的配对显示结束。要再配，就重新长按确认键开窗口。`observer`、`agent` 没有这一步。
3. 发令牌，推一条 `paired` 事件（`data` 为 `{name, role, id}`，不含令牌和配对码），屏幕显示“配对成功：<名字前 16 个字符>”，持续 5 秒。

成功和 `E_CONFIRM` 每次都写审计；配对码错、窗口没开、参数错或被限流等失败审计按来源 IP 每 60 秒最多记一条（复用 401 审计节流机制，防刷爆日志）。`tool` 为 `pair`，不记配对码（见 6.4）。

这样，已经有 agent 令牌的程序就算从别处弄到了配对码，也给不了自己 operator 权限：operator 令牌总要有人在机器人跟前按键。

### 4.4 令牌怎么存

机器人上（见 `rwc_h1a/auth.py`）：

- 令牌是 `rwc_` 加 32 字节随机数的 URL 安全编码（256 位随机）。
- 机器人只存 SHA-256 哈希，不存原文。原文只在配对成功那一次返回。
- 文件：`/var/lib/rwc/tokens.json`，权限 0600，写入时先写临时文件并 `flush` + `os.fsync`，再原子替换。
- 每条记录的字段：`id`（8 位十六进制）、`name`、`role`、`sha256`、`created`、`last_used`。
- 校验时用恒定时间比较。

电脑上（见 `rwc_h1a/client.py`、`rwc_h1a/cli.py`）：

- 文件：`~/.config/rwc/robots.json`。用环境变量 `RWC_CONFIG` 可以改位置。目录权限 0700，文件权限 0600。
- 令牌是明文存在这里的，谁能读这个文件，谁就是这个角色。不要把它放进网盘、备份或代码仓库。
- 格式：

```json
{
 "default": "rwc-h1a-1a2b",
 "robots": {
  "rwc-h1a-1a2b": {
   "url": "https://rwc-h1a-1a2b.local:8443",
   "token": "rwc_...",
   "fingerprint": "AA:BB:...:FF",
   "role": "agent",
   "token_id": "a1b2c3d4"
  }
 }
}
```

| 字段 | 含义 |
|---|---|
| `default` | 默认用哪台。第一次配对的那台自动成为默认 |
| `robots.<名字>.url` | 机器人地址 |
| `token` | 令牌原文 |
| `fingerprint` | 配对时记下的证书指纹，之后每次连接都核对 |
| `role` | 配对时的角色（仅供显示） |
| `token_id` | 令牌编号，吊销时用 |

选哪台机器人：命令行 `--robot 名字`，或环境变量 `RWC_ROBOT`，或 `default`（见 `rwc_h1a/client.py` 的 `api_for`）。`rwc robots` 列出本机配过的机器人，`rwc robots --use 名字` 改默认。

### 4.5 列出和吊销令牌

需要 operator 令牌。

```
rwc tokens                    # 列出
rwc tokens --revoke a1b2c3d4  # 吊销
```

对应接口：

- `GET /v1/tokens`：返回 `{"tokens": [{"id", "name", "role", "created", "last_used"}, ...]}`，不含哈希。
- `DELETE /v1/tokens/<id>`：成功 200 `{"ok": true}`；编号不存在 404 `{"ok": false}`。

吊销立即生效：下一次用这个令牌的请求得到 401 `E_AUTH`，且会立刻唤醒并关闭该令牌已建立的事件流（`/v1/events`，每次心跳或推送事件前均复查令牌有效性；见 `rwc_h1a/server.py`）。另 `/v1/events` 最多允许 16 条并发连接（`MAX_SSE`），超出回 503 `E_BUSY`，避免占满工作线程池影响 `POST /v1/stop`。

注意：`last_used` 每次校验在内存里更新，除配对和吊销立即落盘外，每 10 分钟（600 秒）也会自动存盘一次（见 `rwc_h1a/auth.py` 的 `check` 和 `_save`，以减少 SD 卡写入）。守护进程若在两次落盘之间异常重启，列表里的 `last_used` 可能比实际最后使用时间略旧（最多约 10 分钟）。

配对和吊销都写审计日志（`tool` 为 `pair`、`revoke`，见 6.4）。

---

## 5. 远程使用

本软件不提供公网访问，也不提供任何中转服务。机器人只在局域网里说话。

需要在外面用时：

1. 用你自己的 VPN，把电脑接进机器人所在的局域网。本文不推荐具体商家。
2. 接进去以后，用法和在家里完全一样：`rwc status`、MCP 桥等都不用改，只要电脑能连到机器人的 8443 端口。

不要把 8443 端口映射到公网（路由器的端口转发、公网 IP 直连、内网穿透都算），理由：

- 令牌是长期有效的，没有过期时间（见 `rwc_h1a/auth.py`，记录里没有过期字段）；暴露在公网上，任何人都可以不停地尝试，防护只靠令牌的随机性。
- 接口没有登录失败的锁定：错误令牌直接回 401，不限次数。401 会写审计，但同一来源地址 60 秒只记一条，只是留痕，不拦（见 `rwc_h1a/server.py` 的 `_who`）。
- 接口能让一台真机器人在你家里动起来。攻击面应该越小越好。
- 守护进程用的是标准库的 HTTP 服务器，没有做过抗连接洪泛的处理（未实测）。

---

## 6. 安全边界

### 6.1 信任根：物理确认键

软件层的所有保护，最后都落在“有人在机器人跟前”这件事上。

| 操作 | 是否要按确认键 | 出处 |
|---|---|---|
| 打开配对窗口 | 要，长按 3 秒 | `rwc_h1a/auth.py`、固件 `firmware/h-core/src/core.cpp`（`confirm_long_press`） |
| 配对要 operator 令牌 | 要，配对码对了之后 10 秒内短按 | `rwc_h1a/server.py` 的 `_pair`、`rwc_h1a/robot.py` 的 `physical_confirm` |
| 恢复保护停止 | 要，请求后 10 秒内短按 | `rwc_h1a/server.py` 的 `/v1/resume`、`rwc_h1a/robot.py` 的 `resume` |
| 开检修模式（关掉不用） | 要，请求后 10 秒内短按 | `rwc_h1a/server.py` 的 `/v1/bench`、`rwc_h1a/robot.py` 的 `bench` |
| 改核心板的限值（调低，或恢复到清单值） | 要，请求后 10 秒内按键 | `rwc_h1a/sim/core_sim.py` 的 `_limits_lower`、`_need_confirm` |
| 改上位机超时（0.2–5 秒） | 要，请求后 10 秒内按键 | `rwc_h1a/sim/core_sim.py` 的 `_port_ctrl`，固件 `core.cpp` 的 `h_port_ctrl` |
| 清单里标了需要物理确认的动作 | 要 | `rwc_h1a/manifest.py`：这类动作不生成 agent 工具 |
| 急停 | 按下是物理动作；旋开也是 | 见 6.2 |

两点说明：

- 改限值、改超时这两项的请求只能由核心板协议里 `caller` 为 `human` 的帧发起；agent 的调用一律以 `agent` 的身份发给核心板，核心板会以 `E_PERMISSION` 拒绝（见 `rwc_h1a/robot.py` 的 `_run`、`rwc_h1a/core_client.py`）。HTTPS 接口里没有对应的端点，所以这两项目前只能在机器人本机用核心协议客户端做（`rwc_h1a/core_client.py` 的 `limits_lower`、`port_ctrl`）。配对确认和恢复也是以 `human` 身份发给核心板的，但入口是要认证的 HTTPS 接口（配对码，或 operator 令牌），再加一次现场按键。
- “调高限值”在代码里的做法是：清单给的是硬上限，人工只能在硬上限以内调低，或恢复到清单值，不能超过清单值（见 `rwc_h1a/manifest.py` 的 `limit_of`）。

### 6.2 保护停止和恢复

保护停止的原因（见 `rwc_h1a/sim/core_sim.py`、固件 `firmware/h-core/src/core.cpp`）：

| 原因 | 说明 |
|---|---|
| `estop` | 急停开关被按下。所有模块断力 |
| `host_timeout` | 核心板在 1 秒（默认；固件 `core.hpp` 的 `host_timeout_ms`）内没收到树莓派的帧。树莓派每 250 毫秒发一次 PING |
| `battery` | 电池低于截止电压（固件） |

恢复：

- 急停要人工旋开。旋开后核心板发出 `estop_released` 事件，提示“要人工 resume 才能恢复”。
- 然后由 operator 恢复：`rwc resume`，即 `POST /v1/resume`。核心板检查通过后，要现场的人在 10 秒内短按一下背部确认键才真正恢复；`rwc resume` 会先提醒“请在 10 秒内按一下机器人背部的确认键……”。
- agent 永远不能自己恢复保护停止：`/v1/resume` 要求 operator 角色，agent 令牌得到 403 `E_PERMISSION`（`tests/test_api.py` 中 `test_05_estop_and_resume` 核对过）。
- 急停没旋开时，恢复会被核心板拒绝（`E_SAFE_STOP`）；固件还会在电量太低时拒绝恢复（要先充电）。没人按确认键则是 `E_CONFIRM`。两种在接口上都回 409，带 `hint`，并写审计（见 API-001 2.10）。
- `host_timeout` 这一种原因，在树莓派重新握手后由核心板自动清除，不需要 `resume`（见 `rwc_h1a/core_client.py`、固件 `core.cpp` 的 `h_hello`）。
- 恢复要现场按键：光有 operator 令牌不够，必须有人在机器人跟前。

### 6.3 限速

对每个令牌的编号（`id`，8 位十六进制）单独计数，见 `rwc_h1a/safety.py` 的 `RATE`、`RateLimiter` 与 `rwc_h1a/robot.py` 的 `call`：

| 限制 | 值 |
|---|---|
| 统计窗口 | 10 秒 |
| 窗口内最多调用 | 40 次（所有工具合计） |
| 运动类工具 | 每秒最多 5 条 |
| 超出时 | 返回 `E_RATE`（HTTP 422），消息和建议见 API-001 第 6 节 |
| 不受限制 | `stop_all` |

说明：

- 运动类工具指 `look`、`look_at`、`move_base`、`arm_pose`、`arm_reach`、`arm_joints`、`hand_open`、`hand_grasp`、`hand_release`、`tap_at`。
- 被拒绝的调用（参数错、没权限）同样计入次数，因为限速检查在参数检查之前。
- 限速按令牌编号（`id`）计，不按 `name` 计：两个令牌即使配对时用了同一个名字，也各自拥有独立额度。

### 6.4 审计日志

见 `rwc_h1a/safety.py` 的 `Audit`。

- 文件 `/var/lib/rwc/audit.jsonl`，权限 0600，一行一个 JSON，只追加。满 5 MB 就换文件：旧的改名为 `audit.jsonl.1`（只留这一份旧的，再满就覆盖它），所以审计最多占约 10 MB 加一点。
- 读取时（`GET /v1/audit`）从文件尾往前读，不把整个文件读进内存。只读当前文件，已经换走的 `audit.jsonl.1` 要在机器人上自己看。
- 每次工具调用（成功或失败）记一行，字段：`ts`、`who`（令牌名）、`role`、`tool`、`args`、`ok`、`ms`；失败时多一个 `code`。
- 其他也记（没有 `ms`）：
  - `POST /v1/resume`：`tool` 为 `resume`，成功和失败都记，失败带 `code`；`POST /v1/stop` 作为 `stop_all` 记。
  - 配对：`tool` 为 `pair`，成功与 `E_CONFIRM` 每次都记；失败与限流（400/403/429）按来源 IP 每 60 秒最多记一条；`args` 里有来源地址，成功时还有令牌编号。**不记配对码。**
  - 吊销令牌：`tool` 为 `revoke`，`args` 里是编号，`ok` 随结果（编号不存在记 `false`）。
  - 换面：`tool` 为 `face_type`（屏未连接或写入失败时记 `ok: false` 与 `code`）。
  - 认证失败（401）：`tool` 为 `auth`，`who` 为 `?`，`args` 里有来源地址和路径；同一来源地址 60 秒只记一条。
- 不记令牌，不记配对码，不记图像。
- 没有记录的：`GET /v1/tools`、`/v1/info`、`/v1/events`、`/v1/audit`、`/v1/tokens` 这几个只读请求本身。
- 读取：operator 用 `GET /v1/audit?n=100`（`n` 要 1–1000），或 `rwc audit -n 50`。

### 6.5 局域网里的攻击者能做什么、不能做什么

假设对方和机器人在同一个局域网里，但没有令牌，也不在机器人跟前。

能做的：

- 发现机器人：服务发现里有名字和端口。
- `GET /v1/info`：读到名字、接口版本、型号、是否模拟、证书指纹、配对窗口是否开着。不需要令牌（见 `rwc_h1a/server.py`）。`pairing_open` 为兼容 `rwc pair` 未开窗提示与既有接口契约而保留；配合 `POST /v1/pair` 按 IP 限流（1 并发、5 次失败/60 s）与失败审计合并（1 条/60 s），单 IP 无法靠并发突发关停窗口或刷爆 `audit.jsonl`。
- 在配对窗口开着时（只有 120 秒、且有人刚长按过），猜配对码：每次错误延迟 0.5 秒，错 5 次窗口就关了，要有人再去长按。6 位码空间是 100 万，所以一个窗口内猜中的概率不超过 5/100 万（约 0.0005%）。
- 对 8443 端口发大量连接，让它变慢。没做过抗洪泛处理（未实测）。
- 在第一次配对之前冒充机器人（中间人）：如果使用者没有真的核对屏幕上的指纹，冒充者有可能骗到配对码和令牌。这是自签名证书加“首次信任”的固有弱点。`rwc pair` 现在在发码之前强制核对（3.4），但核对是人做的。

不能做的：

- 读到或解开通信内容：全程 TLS 1.2 及以上。
- 没有令牌就调用任何工具、看状态、取图像、订阅事件：都是 401。
- 冒充机器人骗走已配对电脑的令牌：电脑端会核对指纹，对不上就不发请求（3.3）。
- 恢复保护停止、改限值、改超时：恢复要 operator 令牌加现场按键，限值和超时要物理按键（6.1、6.2）。
- 在配对窗口里直接领到 operator 令牌：要现场的人按确认键（4.3）。
- 从 agent 令牌这一侧读到配对码或覆盖配对/确认提示：`face` 在配对窗口和物理确认期间对所有外部调用回 `E_BUSY`，机器人状态和审计里也没有配对码，窗口开着时 agent 也不能拍照（4.2）。
- 绕过固件的硬保护：核心板按清单独立检查每个参数，上位机挂了也有效（见 `rwc_h1a/safety.py` 文件头注释）。

已知限制（待定修复）：

1. 角色由配对申请方自己选。`operator` 要现场按键，但 `observer`、`agent` 不需要：拿到配对码的人可以直接申请 `agent`。所以配对窗口开着的时候，屏幕前的人要自己看住。给 agent 配对时，在命令里明确写 `--role agent`。
2. operator 令牌在窗口开着时仍可拍照（`face` 已在配对/确认期间一并锁定）：它本来就是给人用的，不要交给 agent。
3. 令牌没有过期时间。

已经封堵的（原来的两条限制）：拿到配对码就能直接要 operator 令牌；已经有 agent 令牌的程序能从 `face` 工具的返回里读到配对码。前者现在要现场按键，后者现在读不到码（见 4.2、4.3；`tests/test_api.py` 的 `test_08_pairing_privacy` 核对过）。

---

## 7. 多台机器人、换电脑、重置

### 7.1 多台机器人

- 每台机器人有自己的名字（主机名）、证书、令牌。给每台设不同的主机名，否则 `.local` 会冲突。
- 电脑上对每台机器人各配对一次，`robots.json` 里就有多项。用 `--robot 名字` 或环境变量 `RWC_ROBOT` 选；`rwc robots --use 名字` 改默认。
- 同一台电脑上配对第二台机器人时，如果 `--name` 和已有的重名，会覆盖旧记录（见 `rwc_h1a/cli.py` 的 `cmd_pair`）。

### 7.2 换电脑

令牌存在电脑上，不能从机器人上取回。换电脑的做法：

1. 在新电脑上装好软件，重新配对（长按确认键，`rwc pair`），得到新令牌。
2. 在旧电脑还可用时，用 operator 令牌吊销旧令牌（4.5）；旧电脑不可用时，在新电脑上用 operator 令牌吊销。
3. 不要把旧电脑的 `robots.json` 直接复制到新电脑：令牌会同时存在两处，不好追踪。

### 7.3 重置

| 要做什么 | 做法 |
|---|---|
| 吊销某一台电脑 | operator 令牌：`rwc tokens --revoke <id>` |
| 清空这台机器人的所有配对 | 在机器人上：`sudo systemctl stop rwc-robotd`，删除 `/var/lib/rwc/tokens.json`，再 `sudo systemctl start rwc-robotd`。令牌是启动时读进内存的，所以必须重启服务才生效 |
| 换一张证书（指纹随之改变） | 同样停服务，删除 `/var/lib/rwc/tls/` 目录，再启动，会自动生成新证书。所有电脑下次连接都会报指纹对不上，要重新配对 |
| 全部重来 | 以上两项都做 |
| 让电脑忘记这台机器人 | 删除 `~/.config/rwc/robots.json` 里这台机器人的那一项；或删掉整个文件 |

删除 `tokens.json` 之后，没有 operator 令牌了，所以要立刻长按确认键，重新配对一个 operator（`rwc pair <主机> --role operator`），配对码输对后，在 10 秒内短按一下确认键。

---

## 8. 故障排除

### 8.1 总表

| 现象 | 可能原因 | 做法 |
|---|---|---|
| 点亮前或配对前想先核对本机环境/清单/指纹格式 | — | 运行离线自检：`rwc doctor`（支持 `--json`、`--repo-root`、`--tls-pin`、`--insecure-no-pin`），不联网、不碰硬件 |
| 配对后首次落地开车前想做低速轮向核对 | — | 先将机器人架上 `M1` 抬升维护支架（4 轮悬空 `≥ 20 mm`），运行 `rwc base-test --wheels-lifted --dry-run` 预览，确认无误后再去掉 `--dry-run` 执行（缺 `--wheels-lifted` 拒绝并退出 2；联机 `finally` 自动下发 `stop_all`） |
| `rwc pair` 连不上，提示找不到主机 | 电脑不能解析 `.local`；机器人没联网；机器人和电脑不在同一个局域网 | 先在路由器里找机器人的 IP，改用 IP：`rwc pair 192.168.x.x`；确认机器人在同一个网络（访客网络通常互相隔离）；在机器人上运行 `systemctl status avahi-daemon rwc-robotd` |
| 连接被拒绝、超时 | 守护进程没起来；端口不是 8443 | 机器人上 `systemctl status rwc-robotd`、`journalctl -u rwc-robotd`。如果日志里有 `No module named rwc_h1a`，看服务单元里的命令是不是 `python3 -P -s`（不能是 `-I`，见 2.2） |
| “证书指纹对不上” | 机器人重装过或删过 `/var/lib/rwc/tls/`；或者有人冒充 | 见 3.5 |
| 配对时 `E_PAIRING_CLOSED`：窗口没开或已过期 | 没长按；超过 120 秒；输错 5 次 | 重新长按确认键 3 秒，在 120 秒内输入 |
| `E_PAIRING_CODE`：配对码不对 | 输错了；上一个窗口的码 | 按屏幕上最新的码；每次长按都会换码 |
| 配对 operator 时 `E_CONFIRM` | 配对码对了，但 10 秒内没有人按背部确认键；窗口已经关了 | 重新长按 3 秒开窗口；`rwc pair --role operator`，输完码后立刻短按确认键 |
| 按了确认键，屏幕上没有配对码 | 面部屏串口不在（没接、`/dev/rwc-face` 不存在） | 看系统日志：`journalctl -u rwc-robotd -n 5`，里面有配对码和证书指纹前 16 位（模拟器打到标准输出）。屏的串口能打开、但屏没显示时，日志里不会有码，见 8.2 |
| 屏幕上看不到二维码，只有文字 | 面型是 F0 或 F2，没有二维码能力；或面型号没设对 | 正常，用文字上的配对码（`rwc_h1a/face.py` 的 `FACE_TYPES`）。面型号不对就 `rwc face-type`（见 2.5）。二维码内容见 4.2；包里不内置扫码程序，但可用 `rwc pair --uri 'rwc://pair?...'` 直接解析扫码得到的链接 |
| 401 `E_AUTH`：没有令牌或令牌无效 | 令牌被吊销；机器人上的 `tokens.json` 被删；`robots.json` 里的令牌不对；连错机器人了 | 重新配对。服务端不区分“被吊销”和“从没有过”，两种都是同一个报错 |
| 403 `E_PERMISSION`：角色不能做这件事 | 令牌角色不够（例如 agent 去读审计或恢复保护停止） | 用 operator 令牌，或重新配对一个更高的角色 |
| 工具调用返回 `E_PERMISSION`（HTTP 422） | observer 令牌调用了动作工具 | 同上 |
| 工具调用返回 `E_SAFE_STOP` | 保护停止中（急停、上位机超时、电量低） | 请人到现场检查；旋开急停；operator 运行 `rwc resume`，现场的人在 10 秒内按一下确认键。只是上位机超时（`host_timeout`）的话，链路恢复后自己解除。详见 API-001 |
| `rwc resume` 回 409 `E_CONFIRM` | 10 秒内没人按确认键 | 重新运行，提示出来后立刻去按 |
| `rwc status` 里模块是空的或状态不是 `ready` | 模块没插好；核心板串口没连上 | `rwc modules` 看每个口的状态；重新插拔模块 |
| `rwc status` 里 `core_connected` 为假，工具返回 `E_LINK` | 核心板串口 `/dev/rwc-core` 不存在，或核心板没电、在重启 | 见 8.2；修好后守护进程几秒内自己连上 |
| 事件流断了 | 守护进程重启；网络波动 | 重连。守护进程重启后事件编号从 1 重新开始：重连时给的 `since` 比机器人当前编号大，服务器会从 0 重给；事件里的 `boot` 变了就是重启过（见 API-001 7.1） |
| 吊销令牌后，旧事件流断开 | 服务端在 `DELETE /v1/tokens/<id>` 时立即唤醒并关闭已吊销令牌的 `/v1/events` 连接（每次心跳或推事件前也会复查） | 正常行为；如需恢复请重新配对并重连 |
| 摄像头取图失败：`E_NO_MODULE` | `/dev/rwc-cam-*` 不存在：口位规则不对，或模块没插好 | 见 8.2 |

### 8.2 串口和摄像头的固定名（udev 规则）

守护进程只认固定名，不认 `/dev/ttyACM*`（见 `deploy/99-rwc.rules`）：

| 固定名 | 认的什么 | 规则 |
|---|---|---|
| `/dev/rwc-core` | 核心板，USB 产品名 `RWC H Core` | 按产品名，组 `dialout`，权限 0660 |
| `/dev/rwc-face` | 面部屏，USB 产品名 `RWC Face` | 按产品名，组 `dialout`，权限 0660 |
| `/dev/rwc-cam-head` | 头部摄像头 | 按 USB 口位：核心板集线器的 1 口 |
| `/dev/rwc-cam-rwrist` | 右腕摄像头 | 按 USB 口位：2 口 |
| `/dev/rwc-cam-lwrist` | 左腕摄像头 | 按 USB 口位：3 口（DN3） |
| `/dev/rwc-cam-waist` | 腰口预留（P4，当前无标配摄像头） | 按 USB 口位：核心板集线器的 4 口（DN4，首台物理板需核对精确 `KERNELS` / `ID_PATH`） |

三只摄像头是同款，只能按口位区分。规则里的 `ID_PATH` 结尾是按设计口位写的，首台机器人要核对：

```
sh deploy/probe-usb.sh
```

它列出摄像头和串口的口位路径，以及已经建好的 `/dev/rwc-*`。口位对不上，就改 `99-rwc.rules` 里对应的口位规则行，再 `sudo udevadm control --reload && sudo udevadm trigger`（见 `deploy/probe-usb.sh`、`deploy/99-rwc.rules`）。这一步未在真机上做过。

后果：

- `/dev/rwc-core` 不存在，或运行中被拔掉：`rwc-robotd` 不退出，接口照常应答，动作类工具回 `E_LINK`，后台每隔几秒（最长 5 秒）重试，插上就自己连上（见 `rwc_h1a/core_client.py`）。
- `/dev/rwc-face` 不存在：守护进程只记一条警告，其他功能照常；面部表情和文字不显示，配对码改打到系统日志（`journalctl -u rwc-robotd -n 5`，见 4.2；`rwc_h1a/robotd.py` 的 `wire_pairing`、`rwc_h1a/face.py` 的 `FaceLink`）。
- 摄像头固定名不存在：`camera_snapshot` 返回 `E_NO_MODULE`（见 `rwc_h1a/media.py`）。
- 机器人上没装 `ffmpeg`：返回 `E_UNSUPPORTED`；`install.sh` 会装。
- 没装 `espeak-ng`：`say` 只显示表情，不出声（返回里 `spoken` 为 `false`）。

### 8.3 查看日志

```
journalctl -u rwc-robotd -f        # 守护进程日志
journalctl -u rwc-robotd -n 5      # 屏不在时，配对码在这里
systemctl status avahi-daemon      # 服务发现
ls -l /dev/rwc-*                   # 固定名是否存在
```

守护进程启动成功时，标准输出有一行：`rwc-robotd 就绪：https://0.0.0.0:8443  名字 <名>  证书指纹 <前 23 个字符>…`（见 `rwc_h1a/robotd.py`）。

---

## 附录 A：文件位置

| 位置 | 内容 | 权限 |
|---|---|---|
| 机器人 `/opt/rwc/` | 程序（`rwc_h1a`）和模块清单（`manifests`） | 0755 |
| 机器人 `/var/lib/rwc/tokens.json` | 令牌哈希、名字、角色 | 0600 |
| 机器人 `/var/lib/rwc/tls/cert.pem`、`key.pem` | 自签名证书和私钥 | 目录 0700，私钥 0600 |
| 机器人 `/var/lib/rwc/audit.jsonl`、`audit.jsonl.1` | 审计日志（满 5 MB 换文件，留一份旧的） | 0600 |
| 机器人 `/etc/rwc/robot.json` | 机器人配置：名字、端口，可选面型号、核心板串口、监听地址（见 2.5） | 0644 |
| 机器人 `/etc/udev/rules.d/99-rwc.rules` | 设备固定名 | 0644 |
| 机器人 `/etc/avahi/services/rwc.service` | 服务发现 | 0644 |
| 机器人 `/etc/systemd/system/rwc-robotd.service` | 守护进程单元 | 0644 |
| 电脑 `~/.config/rwc/robots.json` | 机器人地址、令牌、指纹 | 目录 0700，文件 0600 |

## 附录 B：本文对应的源码

`rwc_h1a/server.py`、`auth.py`、`client.py`、`cli.py`、`mcp_server.py`、`robotd.py`、`robot.py`、`safety.py`、`face.py`、`media.py`；`deploy/install.sh`、`rwc-robotd.service`、`rwc.service`、`99-rwc.rules`、`probe-usb.sh`；`pyproject.toml`；`tests/test_api.py`、`test_safety.py`、`test_face_link.py`。

测试：`sh tests/run_all.sh` 一条命令跑全部（两块固件的编译和检查，加九组 Python 用例，共 273 条），明细见 API-001 附录后的“测试”一节。
