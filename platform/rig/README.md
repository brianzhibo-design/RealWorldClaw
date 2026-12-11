# 采集核心软件（rig）

> **Summary.** Software half of a data-collection core meant to be mounted on an existing robot arm: recording, clock sync, quality checks and LeRobot export. It has only been exercised with rule-based self-tests and simulation. It has never run on a physical arm, and the SO-101 leader/follower bench has not arrived yet. Licensed under Apache-2.0 (see the root `LICENSING.md`).

最后更新：2026-12。

## 是什么

装在现有机械臂上的采集核心的软件部分：

- 录制：舵机总线读数、相机画面、力传感器，写成采集包（`rwc-episode/0.1`）。
- 同步：主机单调时钟、屏幕靶标与 LED 基准的同步测量。
- 质检：采集现场的规则检查（`api/collection/qc.py`、`arm_qc.py`），不合格的片段当场标出。
- 保护：负载、电流、总电流三道自动保护，主从遥操作时读不到从臂会结束当前一条。
- 导出：采集包转成 LeRobot 数据集（`api/collection/export_lerobot.py`）。
- 指挥（agent）：`rig/agent.py` 的 `Director` 在每条开始前给操作的人一句演示指令，每条录完读质检报告：合格就接受，不合格且还有次数就请对方重来并说明原因，次数用完就留给人工复核；指令原文写进采集包的任务标签。指令由可替换的语言模型接口 `LanguageModel` 生成；模型出错或返回空文本时退回固定模板，并在采集包里标 `fallback_template`。`rig/llm.py` 有两个真实模型的适配器，目前只用脚本模型（`ScriptedModel`）和假传输测过，真实大模型适配器从未联网调用。

命令行入口是 `cli/rig_cli.py`（`python -m cli.rig_cli --help`）；每个命令的用法见 [`docs/rig/bench-operation-guide.md`](../../docs/rig/bench-operation-guide.md)。

## 现在的状态

- 只有规则自测和模拟：没有在真机上跑过。涉及真机的步骤都列在 [`docs/rig/untested-checklist.md`](../../docs/rig/untested-checklist.md)。
- 台架计划用现成的 SO-101 Pro 主从臂，尚未到货；配置里的型号、限位、减速比是资料值或占位，到货后要逐项核对。
- 规则自测是按规则定义写的测试，不算盲测；阈值没有用真机数据校准。
- 没有实物样机。

## 怎么运行自测

```bash
cd platform
python -m pytest tests/test_rig_*.py tests/test_collection_qc.py tests/test_lerobot_scan.py
```

模拟一整条流水线（不需要硬件）：

```bash
python -m cli.rig_cli sim-session --out /tmp/rig-demo --defective-first --with-force
```

`tests/test_collection_e2e.py` 需要完整的 API 依赖（见 `requirements.txt`），不在上面的命令里。它测的是早期方案的后台（任务、上传、台账、导出），不是现在的方向，见 `api/collection/README.md`。

## 依赖

- Python 3.10 及以上；`numpy>=1.26`。
- 录制：`pyserial`（舵机串口）、`opencv-python-headless`（相机取图、写 mp4）。
- 导出 LeRobot 数据：`pyarrow>=15.0`。
- 只在需要时：`gpiozero`（LED 基准）、`lerobot==0.7.0`（官方加载器检查）。
- 本软件不会自行安装任何包、不会联网；树莓派上的清单见 `docs/rig/day-one-checklist-details.md` 第 8 节。

## 还缺什么

- 真机上的任何一步：舵机读写、相机、力传感器、总电流、遥操作与保护。
- 同意书文本与隐私检查（`privacy.face_check` 目前固定写 `not_performed`）。
- 真实大模型适配器从未联网调用过。
- 采集包格式说明是草案，见 `docs/specs/rwc-episode-format.zh.md`；代码里的定义在 `api/collection/episode_format.py` 和 `arm_format.py`。
- 官方 LeRobot 加载器那一段没有在真实环境里跑过。

## 已知问题

- 舵机负载与电流的单位没有核对；保护阈值是占位值。
- 同步精度只在模拟里估过。
- 部分文档里的“拖动示教”指自造臂，SO-101 台架用主从遥操作。

许可证：Apache-2.0，见仓库根目录 [`LICENSING.md`](../../LICENSING.md)。
