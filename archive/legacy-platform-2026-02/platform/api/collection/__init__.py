"""数据采集业务（collection）— 设备登记、任务、采集包上传、质检、有效时长台账、数据集导出。

模块划分：
- episode_format : 采集包格式 `rwc-episode/0.1` 的唯一解析入口（格式变化只改这里）
- mp4probe       : 不依赖 ffmpeg 的 MP4 容器元数据读取
- qc             : 自动质检规则
- store          : 表结构与数据访问
- service        : 业务流程（状态机、台账）
- export_lerobot : 导出 LeRobot v3 目录结构
- quality_report : 批次质量报告
"""
