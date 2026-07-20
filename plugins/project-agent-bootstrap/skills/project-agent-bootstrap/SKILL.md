---
name: project-agent-bootstrap
description: 自动为新软件项目或跨模块开发任务识别范围与风险、生成分阶段计划、分配并启动 Codex 子智能体、生成项目角色配置，并审查真实运行证据。用户交付新项目、要求自动分工、多智能体编排、子智能体运行审查，或显式调用 $project-agent-bootstrap 时使用。
---

# 新项目多智能体编排器

## 默认行为

把显式调用 `$project-agent-bootstrap` 视为 `auto` 模式：在项目目录和目标明确时，自动完成风险判断、计划生成、角色配置、实际子智能体分配和阶段审查。不要只生成 TOML 或计划后就声称已编排。

只有以下情况使用 `plan` 模式而不启动子智能体：用户明确说“只规划/只讨论/不要执行”，没有项目目录，或项目目标、范围或授权无法安全确定。`bootstrap` 只生成项目配置；`run` 与 `auto` 相同，执行完整的可审查流程。

不要为角色选择反复向用户提问。目标、项目目录和验收标准已清楚时，自主选择合适级别；只有涉及生产操作、外部发送、删除数据、密钥或其他未授权副作用时暂停并说明需要的授权。

## 1. 识别项目与选择风险级别

先读取项目的 `AGENTS.md`、根目录说明、已有 `.codex/agents/`、构建/测试命令和版本控制状态。保留用户已有文件和未提交改动。

记录项目名称、目标、范围、验收标准和风险理由。选择风险级别：

| 级别 | 适用情况 |
| --- | --- |
| `lite` | 单模块、低风险、少量文件且验收清楚。 |
| `standard` | 多模块、三处以上文件、依赖不确定或必须验证测试。 |
| `high` | 认证、权限、支付、数据库迁移、外部网络、发布或安全敏感变更。 |

不要把同一文件集合交给多个写入者。并行只用于互不依赖的只读工作。

## 2. 自动生成分阶段计划

为每个阶段建立独立计划；同一角色在后续阶段复用时必须使用新的 `task_id`。使用 `scripts/create_phase_plan.py` 生成初稿，再补充基于仓库事实的任务、范围与验收项：

```powershell
python "<skill-dir>/scripts/create_phase_plan.py" `
  --root "." --output ".codex/state/runs/<run-id>/discovery/agent-plan.json" `
  --run-id "<run-id>" --phase discovery --risk standard `
  --project-name "<项目名>" --goal "<目标>" `
  --scope "src" "tests" --risk-reason "多模块且需要回归验证" `
  --acceptance "关键测试可执行"
```

阶段与自动花名册固定如下：

| 阶段 | `lite` | `standard` | `high` |
| --- | --- | --- | --- |
| `discovery` | explorer | explorer + qa | explorer + qa + security |
| `planning` | planner | planner | planner |
| `implement` | worker | worker | worker |
| `review` | reviewer | reviewer + qa | reviewer + qa + security |
| `handoff` | handoff | handoff | handoff |

`implement` 只能有一个 `project_worker`，且它是唯一可写角色；其他阶段全部只读。`planning`、`implement`、`review` 和 `handoff` 必须引用上一阶段的 `PASS` 审查报告。

每次启动前执行：

```powershell
python "<skill-dir>/scripts/validate_agent_plan.py" --root "." --plan "<计划路径>"
python "<skill-dir>/scripts/scaffold_project_agents.py" --root "." --plan "<计划路径>" --apply
```

脚手架仅创建缺失的稳定角色配置；任务、路径与验收要求保存到 `.codex/state/runs/<run-id>/<phase>/`，不会把旧任务固化进角色 TOML，也不会覆盖用户文件。

## 3. 实际分配并回收子智能体

计划校验通过后，必须调用当前 Codex 环境的原生子智能体能力实际创建花名册中的每个角色。若可调用 `spawn_agent`，为每个计划角色建立一个独立子线程；否则使用当前界面等价的子智能体功能。

为每个角色下达任务时，明确写出：`task_id`、阶段、权限、允许路径、禁止操作、预期输出、验收标准和必需证据。要求返回：实际路径、命令与退出码、发现、证据、阻塞项和状态。

在启动读阶段前记录工作区快照和父线程实际权限。收集每一个实际 `agent_name`、`agent_thread_id`、有效权限和终止状态。必须等待所有预期子线程结束；`active`、`interrupted`、`error`、缺失线程 ID 或显示昵称都不构成完成证据。

若当前环境不能创建或观察子智能体，交付计划和配置，但把阶段结论标为 `INCONCLUSIVE`。不要虚构启动、结果或通过状态。

## 4. 审查门禁

把已填写的审计记录保存为 `.codex/state/runs/<run-id>/<phase>/subagent-audit.json`，然后运行：

```powershell
python "<skill-dir>/scripts/verify_subagents.py" `
  --root "." `
  --audit ".codex/state/runs/<run-id>/<phase>/subagent-audit.json" `
  --output ".codex/state/runs/<run-id>/<phase>/audit-report.json"
python "<skill-dir>/scripts/check_phase_gate.py" `
  --report ".codex/state/runs/<run-id>/<phase>/audit-report.json"
```

只有上述门禁返回成功才创建下一阶段计划。审查器要求：花名册与实际线程一一对应、线程 ID 全局唯一、角色权限匹配、所有命令成功且有可定位证据、没有未计划角色或结果、只读阶段无工作区变化、写入阶段只有唯一负责人且改动位于允许路径。

| 结论 | 含义 |
| --- | --- |
| `PASS` | 证据完整且满足权限、线程、结果和工作区约束。 |
| `FAIL` | 已证实未启动、角色/权限错配、读阶段写入、越界写入、失败线程或证据违规。 |
| `INCONCLUSIVE` | 无法确认真实线程、权限、当前工作区或结果；不能按通过处理。 |

## 5. 完成与交接

主线程在每一阶段报告风险级别、计划角色、实际线程 ID、状态、工作区比较、审查结论和下一步。最终交接应列出改动、验证命令和结果、风险、限制、回滚建议及未完成事项。

使用 [routing.md](references/routing.md) 了解阶段顺序，使用 [role-contracts.md](references/role-contracts.md) 编写角色任务，使用 [artifact-schema.md](references/artifact-schema.md) 填写计划与审计记录。
