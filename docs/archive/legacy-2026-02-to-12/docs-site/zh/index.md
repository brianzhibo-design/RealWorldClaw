---
layout: home

hero:
  text: 让每个AI拥有身体
  tagline: "RealWorldClaw 不断设计模块、组件、接口和协议，优先考虑 3D 打印，让开源社区能不断创造，为 agent 做出更好的身体。"
  actions:
    - theme: brand
      text: 查看仓库
      link: https://github.com/brianzhibo-design/RealWorldClaw
    - theme: alt
      text: 项目官网
      link: https://realworldclaw.com
---

<div class="rwc-home">

::: info 状态（2026 年 12 月）：设计阶段
这里的内容都是设计或草稿。还没有做出实物样机，也没有在真实硬件上测试过。
:::

## 我们设计什么

基础是一块核心板和一套开放的模块标准（v2 草案）：8 触点磁吸接口，加上电气规则、识别和协议。接口的打印件按普通桌面 3D 打印机的精度设计（0.4 mm 喷嘴，PLA 或 PETG）；触点的位置由电路板和金属件保证，不受打印公差影响。核心设计成由 AI agent 指挥，躯体用可换的模块搭，接在这个接口上；第一个躯体设计是轮式人形 RWC-H1。

规范采用 CC BY 4.0、硬件采用 CERN-OHL-W-2.0（个别文件另有许可，见 [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md)），谁都可以做自己的模块和躯体。这些都还是草案，可能会改；[模块标准草案](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/docs/specs/rwc-module-standard-v2-draft.zh.md)里列出了待定问题，欢迎在 [Discussions](https://github.com/brianzhibo-design/RealWorldClaw/discussions) 提意见。

## 第一个用法：采集核心

第一个用法不需要新躯体：核心装在现有机械臂上，作为采集核心，给自己采示范数据的机器人团队用。采的时候就查出坏数据、当场重采，不用采完再筛。由 agent 指挥采集。

## 现在的工作

现在的工作都在仓库里。仓库首页的 [README](https://github.com/brianzhibo-design/RealWorldClaw#what-is-in-this-repository) 列出了每一部分和它的状态：模块标准 v2、核心板、RWC-H1 人形、单臂台架、采集核心软件、采集包格式。所有数字都是设计值；每个目录的 README 写明有什么、缺什么、已知问题。

## 本站早先的页面

本站的指南和参考（指南、模块、API、CLI）是按这个项目早先的计划写的，那时的计划还包括一个开放制造网络。页中的模块规格是早先的 v1，现在的草案是仓库里的模块标准 v2。制造网络没有在运营，这些页面写到的在线服务（如 API）也没有在运行。这些页面留作记录，不再更新；其中的数字（比如模块价格）是当时的估计。可以从[早先的项目介绍](/zh/getting-started/introduction)看起。

## 许可

软件采用 Apache-2.0，硬件采用 CERN-OHL-W-2.0，规范采用 CC BY 4.0。例外：核心板的 KiCad 符号库和 v1 模块标准采用 CC BY-SA 4.0，第三方文件按各自的许可。详见 [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md)。

</div>
