---
layout: home

hero:
  text: 机器人示范数据的<br>采集核心
  tagline: "给自己采示范数据的机器人团队：一块装在现有机械臂上的采集核心，采的时候就查出坏数据、当场重采，不用采完再筛。由 agent 指挥采集。"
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

## 现在的工作

现在的工作都在仓库里。仓库首页的 [README](https://github.com/brianzhibo-design/RealWorldClaw#what-is-in-this-repository) 列出了每一部分和它的状态：采集核心软件、采集包格式、核心板、模块标准 v2、单臂台架、RWC-H1 人形。所有数字都是设计值；每个目录的 README 写明有什么、缺什么、已知问题。

同一块核心板和模块接口，也是模块化机器人设计的基础：一个核心、可换模块、8 触点磁吸接口。

## 本站早先的页面

本站的指南和参考（指南、模块、API、CLI）写于这个项目早先的方向：模块化硬件和开放制造网络。模块这条线还在继续：其中的模块规格是早先的 v1，现在的草案是仓库里的模块标准 v2。制造网络没有在运营，这些页面写到的在线服务（如 API）也没有在运行。这些页面留作记录，不再更新；其中的数字（比如模块价格）是当时的估计。可以从[早先的项目介绍](/zh/getting-started/introduction)看起。

## 许可

软件采用 Apache-2.0，硬件采用 CERN-OHL-W-2.0，规范采用 CC BY 4.0。例外：核心板的 KiCad 符号库和 v1 模块标准采用 CC BY-SA 4.0，第三方文件按各自的许可。详见 [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md)。

</div>
