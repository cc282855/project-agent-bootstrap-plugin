# 新项目多智能体编排器 / Project Agent Bootstrap

> 英文标识：`project-agent-bootstrap`
> 面向 Codex 的新项目启动、子智能体分工与运行审查插件。

## 项目作用

“新项目多智能体编排器”把一个新项目从模糊需求推进到可审查的执行流程。它不会只生成一份角色配置就宣称已经完成协作，而是要求每个阶段都具有可核验的真实运行证据。

调用插件后，它会：

1. 读取项目约束、现有结构和版本控制状态，识别目标、范围、验收标准与风险。
2. 按 `lite`、`standard`、`high` 三个风险级别，生成发现、规划、实现、审查、交接五个阶段的计划。
3. 为当前阶段实际分配合适的 Codex 子智能体；只允许唯一的实现角色写入代码。
4. 收集真实线程 ID、权限、命令退出码、结果证据和工作区前后快照。
5. 运行审查门禁：只有 `PASS` 才能进入下一阶段；证据缺失为 `INCONCLUSIVE`，角色/权限/命令不合格为 `FAIL`。

这特别适合多模块开发、认证与权限、数据库迁移、接口改造、需要测试回归或需要清晰交接的项目。

## 工作方式

| 阶段 | 核心职责 | 默认角色 |
| --- | --- | --- |
| 发现 | 理解仓库、风险与约束 | explorer；标准风险增加 qa；高风险增加 security |
| 规划 | 输出可执行的范围、任务与验收标准 | planner |
| 实现 | 在允许的路径内完成代码改动 | 唯一的 worker（唯一可写角色） |
| 审查 | 复核实现、测试与安全影响 | reviewer；按风险增加 qa/security |
| 交接 | 总结改动、验证、风险和回滚建议 | handoff |

所有非实现阶段都是只读的。插件不会让多个写入智能体争抢同一组文件。

## 如何使用

在一个明确的项目目录中，用自然语言说明目标和验收标准：

```text
使用 $project-agent-bootstrap 自动启动当前项目：
开发库存管理 API，需要登录鉴权、数据库迁移和接口测试；
验收标准是未登录请求被拒绝、迁移可执行、核心接口测试通过。
```

插件默认进入 `auto` 模式，会判断风险、启动本阶段所需的子智能体并执行审查。

如果只想要方案而不启动子智能体，请明确说明：

```text
使用 $project-agent-bootstrap 只规划，不启动智能体：
为现有订单系统设计一次支付模块改造方案。
```

如果需要核验已有协作结果，请使用：

```text
使用 $project-agent-bootstrap 审查当前项目的子智能体运行结果。
```

## 审查与安全边界

- 没有可观察的真实子线程、权限或结果时，插件会返回 `INCONCLUSIVE`，不会假装已运行。
- 只读阶段出现写入、命令失败、角色缺失或权限错配时，审查会返回 `FAIL`，下一阶段被阻止。
- 高风险项目（认证、权限、支付、数据库迁移、发布、外部网络）会自动加入更严格的 QA 与安全审查。
- 涉及生产操作、外部发送、删除数据、密钥或未授权副作用时，插件会暂停并请求明确授权。

## 从 GitHub 安装

仓库发布后，可在任意本地目录运行：

```text
codex plugin marketplace add cc282855/project-agent-bootstrap-plugin --ref main
codex plugin add project-agent-bootstrap@personal
```

也可以克隆仓库后，从本地路径安装：

```text
codex plugin marketplace add <仓库根目录>
codex plugin add project-agent-bootstrap@personal
```

安装或更新后，请在新的 Codex 任务中调用插件，以便重新加载其中的 Skill。

## 项目结构

```text
.agents/plugins/marketplace.json                 # Codex Marketplace 目录
plugins/project-agent-bootstrap/
├── .codex-plugin/plugin.json                    # 插件元数据与中文展示名称
└── skills/project-agent-bootstrap/
    ├── SKILL.md                                  # 自动编排与审查工作流
    ├── agents/openai.yaml                        # Skill 展示与调用配置
    ├── references/                               # 角色、流程与审计记录规范
    └── scripts/                                  # 计划生成、审查与阶段门禁脚本
```
