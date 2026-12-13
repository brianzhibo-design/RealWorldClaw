"""RWC-H1A 机器人软件（参考实现）。

- proto/      核心与上位机之间的帧和编码（RWC 模块标准 v2 第 8 节 + H 档补充）
- manifest    模块清单：读取、校验、摘要、按清单生成 agent 工具
- sim/        核心板模拟器：没有机器人也能把整套软件和 agent 跑起来
- core_client 上位机（树莓派）一侧的协议客户端
- kin         手臂正逆解、X 形全向底盘运动学
- safety      整机安全规则（翻倒、过载、过热、坡道、动作预算）
- robot       整机接口：给程序和 agent 用的高层动作
- server      局域网接口（HTTPS + 令牌 + 配对 + 事件流）
- mcp_server  MCP 服务器：任何支持 MCP 的 agent 都能接
- cli         命令行：配对、查看状态、急停

设计稿：没有在真机上跑过；模拟器里测过（tests/）。
"""
__version__ = "0.1.0"
