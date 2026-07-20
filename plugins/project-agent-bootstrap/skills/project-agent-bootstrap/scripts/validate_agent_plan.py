#!/usr/bin/env python3
"""Validate one auditable phase plan for project-agent-bootstrap."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


PHASES = ("discovery", "planning", "implement", "review", "handoff")
RISKS = ("lite", "standard", "high")
ROLE_MATRIX = {
    "discovery": {
        "lite": ("project_explorer",),
        "standard": ("project_explorer", "project_qa"),
        "high": ("project_explorer", "project_qa", "project_security"),
    },
    "planning": {risk: ("project_planner",) for risk in RISKS},
    "implement": {risk: ("project_worker",) for risk in RISKS},
    "review": {
        "lite": ("project_reviewer",),
        "standard": ("project_reviewer", "project_qa"),
        "high": ("project_reviewer", "project_qa", "project_security"),
    },
    "handoff": {risk: ("project_handoff",) for risk in RISKS},
}
ROLE_PATTERN = re.compile(r"^project_[a-z][a-z0-9_]*$")


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def string_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(nonempty(item) for item in value)


def expected_role_names(risk: str, phase: str) -> tuple[str, ...]:
    return ROLE_MATRIX[phase][risk]


def expected_mode(phase: str) -> str:
    return "write" if phase == "implement" else "read-only"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def relative_to_root(root: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    return candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()


def validate_plan(plan: Any, root: Path) -> list[str]:
    errors: list[str] = []
    if not isinstance(plan, dict):
        return ["根对象必须是 JSON object。"]

    run_id = plan.get("run_id")
    phase = plan.get("phase")
    if not nonempty(run_id):
        errors.append("run_id 必须是非空字符串。")
    if phase not in PHASES:
        errors.append(f"phase 必须是 {', '.join(PHASES)} 之一。")
        phase = None

    project = plan.get("project")
    risk: str | None = None
    if not isinstance(project, dict):
        errors.append("project 必须是 object。")
    else:
        if not nonempty(project.get("name")):
            errors.append("project.name 必须是非空字符串。")
        risk_candidate = project.get("risk")
        if risk_candidate not in RISKS:
            errors.append("project.risk 必须是 lite、standard 或 high。")
        else:
            risk = risk_candidate
        for field in ("risk_reasons", "scope", "acceptance_criteria"):
            if not string_list(project.get(field)):
                errors.append(f"project.{field} 必须是非空字符串数组。")

    prior_report = plan.get("prior_audit_report")
    if phase == "discovery":
        if prior_report is not None:
            errors.append("discovery 阶段的 prior_audit_report 必须为 null。")
    elif phase is not None:
        if not nonempty(prior_report):
            errors.append(f"{phase} 阶段必须引用前一阶段的 PASS 审计报告。")
        else:
            report_path = relative_to_root(root, prior_report)
            if not report_path.is_file():
                errors.append(f"prior_audit_report 不存在：{report_path}。")
            else:
                try:
                    report = load_json(report_path)
                except (OSError, json.JSONDecodeError) as error:
                    errors.append(f"无法读取 prior_audit_report：{error}。")
                else:
                    if not isinstance(report, dict) or report.get("verdict") != "PASS":
                        errors.append("prior_audit_report 的 verdict 必须为 PASS。")

    roles = plan.get("roles")
    if not isinstance(roles, list) or not roles:
        return errors + ["roles 必须是非空数组。"]

    names: list[str] = []
    task_ids: set[str] = set()
    for index, role in enumerate(roles):
        label = f"roles[{index}]"
        if not isinstance(role, dict):
            errors.append(f"{label} 必须是 object。")
            continue
        name = role.get("name")
        task_id = role.get("task_id")
        if not nonempty(name):
            errors.append(f"{label}.name 必须是非空字符串。")
        else:
            names.append(name)
            if not ROLE_PATTERN.fullmatch(name):
                errors.append(f"{label}.name 必须采用 project_ 前缀：{name}。")
        if not nonempty(task_id):
            errors.append(f"{label}.task_id 必须是非空字符串。")
        elif task_id in task_ids:
            errors.append(f"task_id 重复：{task_id}。")
        else:
            task_ids.add(task_id)
        if role.get("stage") != phase:
            errors.append(f"{label}.stage 必须与根 phase 相同。")
        if role.get("mode") != expected_mode(phase) if phase is not None else role.get("mode") not in {"read-only", "write"}:
            expected = expected_mode(phase) if phase is not None else "有效权限"
            errors.append(f"{label}.mode 必须为 {expected}。")
        for field in ("task", "expected_output"):
            if not nonempty(role.get(field)):
                errors.append(f"{label}.{field} 必须是非空字符串。")
        allowed_paths = role.get("allowed_paths")
        if not string_list(allowed_paths):
            errors.append(f"{label}.allowed_paths 必须是非空字符串数组。")
        elif phase == "implement" and any(path.strip() == "." for path in allowed_paths):
            errors.append(f"{label}.allowed_paths 在 implement 阶段不能使用宽泛路径 .。")

    if len(names) != len(set(names)):
        errors.append("角色名称必须唯一。")
    if phase is not None and risk is not None:
        expected_names = set(expected_role_names(risk, phase))
        actual_names = set(names)
        if actual_names != expected_names:
            errors.append(
                f"{risk}/{phase} 阶段角色应为 {', '.join(sorted(expected_names))}；"
                f"实际为 {', '.join(sorted(actual_names)) or '无'}。"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="校验新项目多智能体的单阶段计划。")
    parser.add_argument("--root", required=True, type=Path, help="项目根目录")
    parser.add_argument("--plan", required=True, type=Path, help="agent-plan.json 路径")
    parser.add_argument("--output", type=Path, help="可选 JSON 报告路径")
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_dir():
        print(json.dumps({"valid": False, "errors": [f"项目根目录不存在：{root}"]}, ensure_ascii=False, indent=2))
        return 2
    try:
        plan = load_json(args.plan)
    except (OSError, json.JSONDecodeError) as error:
        print(json.dumps({"valid": False, "errors": [f"无法读取计划：{error}"]}, ensure_ascii=False, indent=2))
        return 2
    errors = validate_plan(plan, root)
    report = {"valid": not errors, "plan": str(args.plan), "errors": errors}
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if not errors else 3


if __name__ == "__main__":
    sys.exit(main())
