#!/usr/bin/env python3
"""Generate the deterministic role roster for one project phase."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from validate_agent_plan import PHASES, RISKS, expected_mode, expected_role_names, validate_plan


ROLE_OUTPUTS = {
    "project_explorer": "模块地图、证据路径和风险清单。",
    "project_planner": "有序计划、唯一写入边界和验收条件。",
    "project_qa": "测试矩阵、回归风险和验证命令。",
    "project_security": "安全风险、受影响路径和缓解建议。",
    "project_worker": "实际差异、验证结果、限制和回滚提示。",
    "project_reviewer": "独立审查结论、问题路径和剩余风险。",
    "project_handoff": "交接摘要、证据、风险和后续步骤。",
}


def role_task(role: str, phase: str, goal: str) -> str:
    labels = {
        "project_explorer": "只读定位与目标相关的模块、测试、依赖和风险",
        "project_planner": "基于已审查发现制定实施顺序、边界和验收条件",
        "project_qa": "只读检查测试覆盖、回归风险和验证路径",
        "project_security": "只读检查认证、授权、数据流、密钥和攻击面",
        "project_worker": "仅在允许路径内实施已审查的计划",
        "project_reviewer": "独立审查实际差异、边界条件和验证结果",
        "project_handoff": "汇总已审查结果、风险、限制和后续步骤",
    }
    return f"{labels[role]}；项目目标：{goal}。"


def resolved(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description="生成新项目多智能体的单阶段计划。")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--phase", required=True, choices=PHASES)
    parser.add_argument("--risk", required=True, choices=RISKS)
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--goal", required=True)
    parser.add_argument("--scope", required=True, nargs="+")
    parser.add_argument("--risk-reason", action="append", required=True)
    parser.add_argument("--acceptance", action="append", required=True)
    parser.add_argument("--prior-audit-report")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"项目根目录不存在：{root}", file=sys.stderr)
        return 2
    output = resolved(root, args.output)
    if not output.is_relative_to(root):
        print("计划输出必须位于项目根目录内。", file=sys.stderr)
        return 2
    if output.exists() and not args.overwrite:
        print(f"计划已存在，拒绝覆盖：{output}", file=sys.stderr)
        return 3
    if args.phase == "discovery":
        prior_report = None
    elif not args.prior_audit_report:
        print(f"{args.phase} 阶段必须提供 --prior-audit-report。", file=sys.stderr)
        return 3
    else:
        prior_report = args.prior_audit_report

    roles = []
    for role in expected_role_names(args.risk, args.phase):
        short_role = role.removeprefix("project_")
        roles.append(
            {
                "name": role,
                "task_id": f"{args.run_id}-{args.phase}-{short_role}",
                "stage": args.phase,
                "mode": expected_mode(args.phase),
                "task": role_task(role, args.phase, args.goal),
                "expected_output": ROLE_OUTPUTS[role],
                "allowed_paths": args.scope,
            }
        )
    plan = {
        "run_id": args.run_id,
        "phase": args.phase,
        "project": {
            "name": args.project_name,
            "risk": args.risk,
            "risk_reasons": args.risk_reason,
            "scope": args.scope,
            "acceptance_criteria": args.acceptance,
        },
        "prior_audit_report": prior_report,
        "roles": roles,
    }
    errors = validate_plan(plan, root)
    if errors:
        print(json.dumps({"created": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 3
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"created": True, "plan": str(output), "roles": [role["name"] for role in roles]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
