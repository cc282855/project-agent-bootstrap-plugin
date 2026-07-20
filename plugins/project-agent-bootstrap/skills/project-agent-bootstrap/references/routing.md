# 分阶段自动路由

每个计划只描述一个阶段。主线程必须先让前一阶段的审查门禁通过，才生成下一阶段计划。

```text
discovery → planning → implement → review → handoff
```

## 自动花名册

| 阶段 | lite | standard | high | 权限 |
| --- | --- | --- | --- | --- |
| discovery | explorer | explorer, qa | explorer, qa, security | 全部只读 |
| planning | planner | planner | planner | 只读 |
| implement | worker | worker | worker | 仅 worker 写入 |
| review | reviewer | reviewer, qa | reviewer, qa, security | 全部只读 |
| handoff | handoff | handoff | handoff | 只读 |

## 决策规则

- 涉及认证、权限、支付、数据库迁移、对外网络、发布或敏感数据时，选择 `high`。
- 涉及多个模块、三个以上文件、未知依赖或明确测试需求时，至少选择 `standard`。
- 不要为节省时间跳过 `review`。高风险项目在 review 阶段必须再次安排 QA 与安全角色。
- 同一阶段只能使用一个 `project_worker`；不要把同一文件或迁移交给多个写入者。
- 对脏工作区，先记录基线；未能可靠隔离既有改动时，不要自动进入写入阶段。
