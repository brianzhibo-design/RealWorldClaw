# platform/api/collection

> **Summary.** Two things live in this folder: (1) the package formats, quality checks and export code used by the capture core, and (2) a back-end written for an earlier plan (task assignment, upload, review, a ledger of valid recording hours, batch export). Part (2) is not the current direction and is kept for the record.

最后更新：2026-12。

## 采集核心在用的

| 文件 | 作用 |
|---|---|
| `episode_format.py`、`arm_format.py` | 两种采集包格式的读取和校验（说明见 `docs/specs/rwc-episode-format.zh.md`） |
| `qc.py`、`arm_qc.py` | 质检规则 |
| `mp4probe.py` | 只解析视频容器结构，不解码 |
| `export_lerobot.py`、`export_lerobot_arm.py` | 导出为 LeRobot 数据集格式 |
| `lerobot_read.py`、`lerobot_scan.py` | 读取和检查公开的 LeRobot 数据集 |
| `synth.py` | 生成合成采集包，供测试用 |

台架一侧的录制、对时和 agent 指挥在 `platform/rig/`。

## 早期方案的后台（不是现在的方向）

| 文件 | 作用 |
|---|---|
| `service.py`、`store.py` | 任务、领取、采集包状态、人工复核、有效时长台账 |
| `uploader.py` | 采集包的本地校验和上传 |
| `quality_report.py` | 随批次导出生成的质量报告 |
| `../routers/collection.py` | 上面这些的网页接口 |
| `../../cli/collection_cli.py` | 命令行：校验、上传、合成 |
| `../../tests/test_collection_e2e.py` | 这一套的端到端测试 |

- 这一套是按早先的设想写的：给采集的人派任务，按有效时长记账付报酬，把合格的数据成批交给数据的使用方。
- **这不是现在的方向。** 本项目不做数据采集服务，也不卖数据。代码留在这里作为记录。
- 它只认夹爪格式 `rwc-episode/0.1`，没有接臂台架的采集包；没有部署过，只有自带的测试。
- `qc.py` 里“买家要求”之类的注释和提示语也来自这个设想。

许可证：Apache-2.0，见仓库根目录 [`LICENSING.md`](../../../LICENSING.md)。
