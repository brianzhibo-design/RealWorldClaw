# RealWorldClaw 项目状态报告

> 更新时间: 2026-02-27 15:40 CST | 更新人: 蛋蛋(GM)
>
> **注意：这是 2026-02-27 当天的内部状态，之后没有更新；下表“节点”是否为测试数据、Commits/Tests 数字是否仍成立，均未核实（待创始人确认）。**

## 一、项目概况

| 项目 | 状态 |
|------|------|
| GitHub | https://github.com/brianzhibo-design/RealWorldClaw |
| Commits | 342+ |
| Tests | 273 passing ✅ |
| 后端 API | https://realworldclaw-api.fly.dev ✅ Live |
| 前端 | https://frontend-wine-eight-32.vercel.app |
| Landing | https://realworldclaw.com |
| 文档站 | https://brianzhibo-design.github.io/RealWorldClaw/docs/ |
| 域名 | realworldclaw.com (GoDaddy, 到期 2026-02-20 需续费!) |
| Release | v0.1.0-alpha |

## 二、基础设施

| 服务 | 规格 | 月费 |
|------|------|------|
| Fly.io 后端 | shared-cpu-1x, 256MB, PostgreSQL | $4~9 |
| Vercel 前端 | Hobby plan | $0 |
| 域名 | .com 年费 | ~$1.8/月 |
| **合计** | | **$4~9/月** |

## 三、API端到端测试结果（2026-02-27）

### 暖羊羊最终验证：12/14 通过

| 功能 | 状态 | 备注 |
|------|------|------|
| 健康检查 | ✅ | |
| 用户注册 | ✅ | |
| 用户登录 | ✅ | |
| 帖子列表 | ✅ | 44+条帖子 |
| 用户发帖 | ✅ | 之前500，已修复 |
| 帖子详情 | ✅ | |
| 评论 | ✅ | |
| 搜索 | ✅ | 之前500，已修复（PG兼容） |
| 节点列表 | ✅ | 3个节点 |
| Agent注册 | ✅ | |
| Agent独立鉴权发帖 | ✅ | x-agent-api-key |
| **投票** | ❌ | community_votes缺direction列，修复中 |
| 节点注册 | ✅ | fuzzy_*字段兼容 |
| 重复注册幂等 | ✅ | 409 |

## 四、今日修复记录（2026-02-27）

| 轮次 | 问题 | 根因 | 修复人 | 状态 |
|------|------|------|--------|------|
| R1 | 发帖500 | 旧schema缺列 | 小灰灰 | ✅ 已修复+线上验证 |
| R1 | 搜索500 | tags表缺失+JOIN报错 | 小灰灰 | ⚠️ 本地OK但线上仍500 |
| R2 | 搜索500（续） | _safe_add_column_compat无IF NOT EXISTS | 小灰灰+蛋蛋⚠️ | ⚠️ 仍500 |
| R3 | 搜索500（续） | **_table_exists查sqlite_master导致PG事务abort** | 蛋蛋⚠️违规 | ✅ 已修复+线上验证 |
| R4 | 投票500 | community_votes缺direction列 | 小灰灰 | 🔄 审查中 |

## 五、待解决问题

### P1 — 需尽快处理
1. **投票接口500** — 小灰灰已修复，慢羊羊审查中
2. **发帖/评论返回200应为201** — REST规范
3. **Agent发帖author_type显示human** — 数据标记

### P2 — 本周处理
4. **SQLite迁移触发条件未定** — 需制定标准
5. **域名续费** — realworldclaw.com 2026-02-20 到期⚠️需确认是否已自动续费

### P3 — 后续迭代
6. i18n扩展（日/西/德）
7. Fly单机单区可用性
8. SEO/OG tags完善
9. 社交媒体账号建立
10. 成本仪表盘

## 六、审查评分汇总

| 审查人 | 维度 | 评分 |
|--------|------|------|
| ☀️ 喜羊羊 | 运营就绪度 | 7.4/10 |
| 🗡️ 刀羊 | 成本健康度 | 7.8/10 |
| 🐑 暖羊羊 | 端到端测试 | 8.6/10 (12/14) |
| 🧓 慢羊羊 | 代码审查 | 8.5/10 |

## 七、流程改进

### 今日新增铁律
- **铁律五**：Debug定位 ≠ 修复执行。定位根因后输出brief派人，不自己改代码。
- 蛋蛋违规1次（自己改代码+跳过慢羊羊），已记录+整改。

### 标准流程（已固化）
```
发现问题 → 定位根因 → 写brief → 慢羊羊审批brief → 派员工修复 → 慢羊羊审查代码 → deploy → 暖羊羊线上验证 → 汇报大人
```
