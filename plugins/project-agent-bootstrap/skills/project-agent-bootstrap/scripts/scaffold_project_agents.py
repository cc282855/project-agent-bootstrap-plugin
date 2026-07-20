#!/usr/bin/env python3
"""Safely scaffold stable project-local Codex agent configuration for one phase plan."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from validate_agent_plan import validate_plan


ROLE_DUTIES = {
    "project_explorer": "只读建立模块、依赖、测试和风险地图。",
    "project_planner": "只读把已审查发现转为有序实施计划和验收条件。",
    "project_qa": "只读检查测试覆盖、回归风险和验证命令。",
    "project_security": "只读检查认证、授权、数据流、密钥和攻击面。",
    "project_worker": "只在当前计划的允许路径内实施并验证改动。",
    "project_reviewer": "独立于写入者审查实际差异、边界条件和验证证据。",
    "project_handoff": "汇总审查证据、风险、限制和后续步骤。",
}


def toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def stable_instructions(role_name: str, sandbox_mode: str) -> str:
    return "\n".join(
        [
            f"你是 {role_name}。{ROLE_DUTIES[role_name]}",
            f"默认权限契约：{sandbox_mode}。",
            "只执行当前阶段 agent-plan.json 分配的任务；不要沿用旧任务、旧路径或旧验收条件。",
            "返回 task_id、状态、实际路径、命令与整数退出码、发现、证据和阻塞项。",
            "不要访问真实密钥、执行生产操作、发送外部消息或覆盖用户既有改动，除非用户明确授权。",
            "角色配置不是运行证据；主线程必须记录实际子线程并通过审查门禁。",
        ]
    )


def render_role_config(role_name: str) -> str:
    sandbox_mode = "workspace-write" if role_name == "project_worker" else "read-only"
    return "\n".join(
        [
            f"name = {toml_string(role_name)}",
            f"description = {toml_string(ROLE_DUTIES[role_name])}",
            f"sandbox_mode = {toml_string(sandbox_mode)}",
            f"developer_instructions = {toml_string(stable_instructions(role_name, sandbox_mode))}",
            "",
        ]
    )


def audit_template(plan: dict[str, Any]) -> dict[str, Any]:
    expected = [
        {
            "role": role["name"],
            "agent_name": role["name"],
            "task_id": role["task_id"],
            "mode": role["mode"],
            "allowed_paths": role["allowed_paths"],
        }
        for role in plan["roles"]
    ]
    return {
        "audit_id": f"{plan['run_id']}-{plan['phase']}",
        "run_id": plan["run_id"],
        "phase_id": plan["phase"],
        "expected": expected,
        "observed": [],
        "runtime_policy": {
            "parent_permission_mode": "fill-from-runtime",
            "evidence_source": "Codex 子智能体面板、/agent 或等价运行时状态",
        },
        "workspace_snapshot": {
            "method": "git-status-porcelain",
            "before": "fill-before-spawn",
            "after": "fill-after-results",
            "changed": False,
        },
        "results": [],
    }


def render_agents_md() -> str:
    return """# 项目多智能体协作

- 每个阶段先生成并校验 `.codex/state/runs/<run-id>/<phase>/agent-plan.json`。
- 只并行独立只读任务；`implement` 阶段只有一个 `project_worker` 能写入。
- 启动前后记录实际子线程 ID、权限、状态、工作区快照和结果证据。
- 只有 `check_phase_gate.py` 在审计报告为 PASS 时返回成功，才能进入下一阶段。
- 不覆盖未提交改动，不访问密钥，不执行生产或外部副作用操作，除非用户明确授权。
"""


def proposed_files(root: Path, plan: dict[str, Any]) -> list[tuple[Path, str]]:
    state_dir = root / ".codex" / "state" / "runs" / plan["run_id"] / plan["phase"]
    files: list[tuple[Path, str]] = []
    for role in plan["roles"]:
        config_path = root / ".codex" / "agents" / f"{role['name']}.toml"
        files.append((config_path, render_role_config(role["name"])))
    files.extend(
        [
            (state_dir / "agent-plan.json", json.dumps(plan, ensure_ascii=False, indent=2) + "\n"),
            (state_dir / "subagent-audit.json", json.dumps(audit_template(plan), ensure_ascii=False, indent=2) + "\n"),
            (root / "AGENTS.md", render_agents_md()),
        ]
    )
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="从阶段计划安全创建项目级 Codex 子智能体配置。")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="执行创建；默认仅预览")
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_dir():
        print(json.dumps({"ok": False, "errors": [f"项目根目录不存在：{root}"]}, ensure_ascii=False, indent=2))
        return 2
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(json.dumps({"ok": False, "errors": [f"无法读取计划：{error}"]}, ensure_ascii=False, indent=2))
        return 2
    errors = validate_plan(plan, root)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 3

    actions = []
    for destination, contents in proposed_files(root, plan):
        if destination.exists():
            actions.append({"path": str(destination), "action": "skip", "reason": "目标已存在，绝不覆盖"})
            continue
        actions.append({"path": str(destination), "action": "create", "bytes": len(contents.encode("utf-8"))})
        if args.apply:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(contents, encoding="utf-8")
    print(
        json.dumps(
            {"ok": True, "mode": "apply" if args.apply else "dry-run", "root": str(root), "actions": actions},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
