# RWC-H1A 软件包

H1A 人形机器人的全部软件：核心板固件、面部屏固件、V1 吸盘手参考固件、感知板参考固件、树莓派上的守护进程、局域网接口、MCP 桥、命令行、agent 技能和文档。
上位机部分只用 Python 标准库，不需要装第三方库：客户端、命令行（`rwc`）与 MCP 桥（`rwc-mcp`）要求 **Python 3.9 或更新**；机器人端守护进程 `rwc-robotd` 在 systemd 服务单元（`deploy/rwc-robotd.service`）中使用 `python3 -P`，要求 **Python 3.11 或更新**。

> **2026-12 设计快照（暂停主动开发）· 状态与免责提示**
> 本目录为 **2026-12 设计快照，现已暂停主动开发**（`design snapshot, on hold`）。全部软件与固件仅在电脑端测通（模拟器和“电脑上跑的主机编译固件”两种对端），**从未上过真机或真实 ESP32-S3 开发板**；**无任何安全认证**，按 [Apache-2.0](../../LICENSE)“按现状（AS IS）”提供。**请勿部署到实体硬件或生产环境，使用风险自担**（本提示不构成法律意见）。凡是要硬件才能确认的数字，文档里都标了“未实测”。

## 先在电脑上跑起来（不需要机器人）

```bash
python3 -m rwc_h1a.robotd --sim --http --port 8765 --pair-now
```

模拟器启动后会打印配对码。另开一个终端配对、看状态、动一下：

```bash
python3 -m rwc_h1a.cli pair 127.0.0.1 --port 8765 --http --name sim --code <配对码>
python3 -m rwc_h1a.cli status
python3 -m rwc_h1a.cli call arm_pose arm=right pose=ready
python3 -B -m rwc_h1a.cli doctor   # 离线自检（不联网、不碰硬件；支持 --json / --repo-root / --tls-pin）
python3 -B -m rwc_h1a.cli base-test --wheels-lifted --dry-run  # 底盘抬升点动干跑预览（实测须先架在 M1 支架上悬空 ≥ 20 mm）
```

具体参数见 `docs/RWC-H1A-NET-001_联网与配对.md` 第 2.4 节和 `docs/RWC-H1A-SC-001_使用手册.md` 第 12 节。

## 接 agent

电脑上跑 MCP 桥，agent 客户端把它当一个 MCP 服务器：

```json
{
  "mcpServers": {
    "rwc-h1a": { "command": "rwc-mcp", "args": ["--robot", "<机器人名>"] }
  }
}
```

agent 能用的工具、返回格式、错误码和可达范围见 `docs/RWC-H1A-API-001_机器人接口与agent工具.md`。
给 agent 读的操作技能在 `skill/`（`SKILL.md` 加 `reference/` 下四份参考）。

## 装到机器人上（树莓派）

```bash
sudo sh deploy/install.sh
```

会装守护进程 `rwc-robotd`（systemd）、udev 规则、mDNS 广播和配置文件 `/etc/rwc/robot.json`。
联网、配对、证书指纹核对、令牌和角色见 `docs/RWC-H1A-NET-001_联网与配对.md`。

## 目录

| 目录 | 内容 |
|---|---|
| `rwc_h1a/` | 上位机：守护进程 `robotd`、机器人逻辑 `robot`、安全层 `safety`、局域网接口 `server`、配对和令牌 `auth`、MCP 桥 `mcp_server`、命令行 `cli`、离线自检 `doctor`、底盘抬升点动 `bringup`、运动学 `kin`、面部屏链路 `face`、协议 `proto/`、模拟核心 `sim/` |
| `firmware/h-core/` | 核心板固件（ESP32-S3）。`sh build.sh` 在电脑上编译并跑单元检查，另出一个“电脑上的核心板” `build-host/core_host` |
| `firmware/head-display/` | 面部屏固件（320×240 横屏）。`sh build.sh` 在电脑上跑排版检查和协议对照 |
| `firmware/hand-v1/` | V1 吸盘手参考固件（`STM32G030F6P6`，主机 I²C1 `0x40` + 私有 I²C2 `INA219` `0x45` + `XGZP6847A` + NTC + 失效安全常开阀）。`sh build.sh` 在电脑上跑单元检查与板级桩编译检查（仅主机仿真，未上真片） |
| `firmware/guard-board/` | 感知板参考固件（RP2040，主机仿真版）。`sh build.sh` 在电脑上跑单元检查并与核心板 `guard.cpp` 做 32 字节线协议对接测试 |
| `manifests/` | 七个模块的清单（头、臂、底盘、夹爪、吸盘手、触控笔、通用腕座）。`build_manifests.py` 生成，固件表和对照向量都从这里来 |
| `deploy/` | 安装脚本、systemd 服务、udev 规则 |
| `docs/` | 五份文档，见下 |
| `skill/` | agent 操作技能 |
| `tests/` | 全部测试 |

## 文档

| 编号 | 内容 | 给谁看 |
|---|---|---|
| `RWC-H1A-PR-001` | 核心板和上位机之间的接口与通信协议：帧格式、消息、口位、身份记录、事件、面部屏协议、固件与模拟器的差别 | 写固件、做新模块的人 |
| `RWC-H1A-API-001` | 机器人接口与 agent 工具：HTTPS 接口、MCP 桥、每个工具的参数和返回、坐标和可达范围、错误码 | 接 agent、写程序控制机器人的人 |
| `RWC-H1A-NET-001` | 联网与配对：发现、配对、证书指纹、令牌角色、威胁模型 | 装机器人、管网络的人 |
| `RWC-H1A-SC-001` | 使用手册：开箱、开关机、急停和恢复、换手、换脸、日常操作、排障 | 用机器人的人 |
| `RWC-H1A-FH-001` | 可换面部与手部：F0–F3 面型号与安全区、换面、P1/V1/T1/G1 可换手与工具、RWC-FT1 指尖口（含 J1 拔指夹具）、自动识别、自制指南、首件验收与排障 | 换面换手、装配或自制面壳/指尖的人 |

## 测试

```bash
sh tests/run_all.sh
```

要指定 Python：`PYTHON=/path/to/python3 sh tests/run_all.sh`。需要 clang++ 或 g++（C++17）。
包括：四块固件的单元检查（核心板 3054 项、参数对照 568 条；面部屏排版 80 种、协议对照 57 条；V1 吸盘手参考固件 194 项与 STM32G030 桩编译检查；感知板参考固件 134 项，含核心板 `guard.cpp` 线协议对接），
上位机 276 条用例（协议、断线重连、安全层、面部屏链路、停车规则、模拟核心、真固件接上位机、局域网接口两种对端）。

## 许可

Apache-2.0。
