# 分阶段计划与运行审计格式

所有文件使用 UTF-8 JSON。每个阶段使用一个新的 `run_id/phase` 目录和新的 `task_id`。

## `agent-plan.json`

```json
{
  "run_id": "inventory-20260713-01",
  "phase": "discovery",
  "project": {
    "name": "库存服务",
    "risk": "high",
    "risk_reasons": ["包含登录和数据库迁移"],
    "scope": ["src", "tests", "migrations"],
    "acceptance_criteria": ["迁移可升级与回滚", "认证测试可执行"]
  },
  "prior_audit_report": null,
  "roles": [
    {
      "name": "project_explorer",
      "task_id": "inventory-20260713-01-discovery-explorer",
      "stage": "discovery",
      "mode": "read-only",
      "task": "基于项目目标定位相关模块和风险。",
      "expected_output": "模块地图、证据路径和风险清单。",
      "allowed_paths": ["src", "tests", "migrations"]
    }
  ]
}
```

规则：

- `run_id`、`phase`、项目名、风险理由、范围和验收标准都必填。
- `phase` 只能为 `discovery`、`planning`、`implement`、`review` 或 `handoff`。
- 角色集合必须精确匹配 [routing.md](routing.md) 中该风险和阶段的花名册。
- `discovery` 不得引用前置报告；其他阶段必须引用磁盘上结论为 `PASS` 的前置审计报告。
- 只有 `implement` 的唯一 `project_worker` 使用 `write`；所有其他角色使用 `read-only`。

## `subagent-audit.json`

```json
{
  "audit_id": "inventory-20260713-01-discovery",
  "run_id": "inventory-20260713-01",
  "phase_id": "discovery",
  "expected": [
    {
      "role": "project_explorer",
      "agent_name": "project_explorer",
      "task_id": "inventory-20260713-01-discovery-explorer",
      "mode": "read-only",
      "allowed_paths": ["src", "tests"]
    }
  ],
  "observed": [
    {
      "role": "project_explorer",
      "agent_name": "project_explorer",
      "agent_thread_id": "真实子线程 ID",
      "permission_mode": "read-only",
      "state": "done"
    }
  ],
  "runtime_policy": {
    "parent_permission_mode": "workspace-write",
    "evidence_source": "Codex 子智能体面板或 /agent"
  },
  "workspace_snapshot": {
    "method": "git-status-porcelain",
    "before": "<启动前 git status --porcelain 输出>",
    "after": "<回收结果后的输出>",
    "changed": false
  },
  "results": [
    {
      "task_id": "inventory-20260713-01-discovery-explorer",
      "agent_thread_id": "真实子线程 ID",
      "status": "done",
      "summary": "定位了认证入口与迁移目录。",
      "evidence": [
        {"kind": "command", "value": "rg --files src tests migrations", "exit_code": 0},
        {"kind": "path", "value": "src/auth.py"},
        {"kind": "finding", "value": "认证入口依赖令牌验证模块。"}
      ],
      "blockers": "none"
    }
  ]
}
```

`agent_thread_id` 必须来自实际运行时，而不是昵称、计划 ID 或角色名。审查器会拒绝额外角色、重复线程 ID、权限缺失、非零命令退出码和没有定位证据的结果。
