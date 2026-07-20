#!/usr/bin/env python3
"""Audit a phase using real subagent records and the current Git workspace state."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DONE = {"done", "completed", "complete"}
ACTIVE = {"active", "running", "queued", "pending"}
FAILED = {"error", "failed", "interrupted", "cancelled", "canceled"}
GENERIC_SUMMARIES = {"done", "completed", "ok", "完成", "无问题", "没有问题"}


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def add(reasons: list[dict[str, str]], level: str, code: str, message: str) -> None:
    reasons.append({"level": level, "code": code, "message": message})


def normalized_status(value: str) -> str:
    return value.replace("\r\n", "\n").rstrip("\n")


def git_status(root: Path) -> tuple[str | None, str | None]:
    result = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain=v1"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        return None, result.stderr.strip() or "git status 失败"
    return normalized_status(result.stdout), None


def status_paths(status: str) -> set[str]:
    paths: set[str] = set()
    for line in status.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip().replace("\\", "/")
        if " -> " in path:
            path = path.rsplit(" -> ", 1)[-1].strip()
        if path:
            paths.add(path)
    return paths


def framework_path(path: str) -> bool:
    return path == "AGENTS.md" or path.startswith(".codex/")


def path_allowed(path: str, allowed_paths: list[str]) -> bool:
    normalized = path.replace("\\", "/").strip("/")
    for allowed in allowed_paths:
        candidate = allowed.replace("\\", "/").strip().strip("/")
        if candidate in {"", "."}:
            return True
        if normalized == candidate or normalized.startswith(candidate + "/"):
            return True
    return False


def group(items: list[Any], key: str) -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        if isinstance(item, dict) and nonempty(item.get(key)):
            output.setdefault(item[key], []).append(item)
    return output


def verify_evidence(result: dict[str, Any], task_id: str, reasons: list[dict[str, str]]) -> None:
    if result.get("status") != "done":
        add(reasons, "fail", "RESULT_STATUS", f"{task_id} 的结果状态不是 done。")
    summary = result.get("summary")
    if not nonempty(summary) or summary.strip().lower() in GENERIC_SUMMARIES:
        add(reasons, "fail", "RESULT_SUMMARY", f"{task_id} 缺少可复查结果摘要。")
    evidence = result.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        add(reasons, "fail", "RESULT_EVIDENCE", f"{task_id} 没有证据项。")
        return
    kinds: set[str] = set()
    command_count = 0
    for item in evidence:
        if not isinstance(item, dict) or not nonempty(item.get("kind")) or not nonempty(item.get("value")):
            add(reasons, "fail", "MALFORMED_EVIDENCE", f"{task_id} 含格式不正确的证据项。")
            continue
        kind = item["kind"].strip().lower()
        kinds.add(kind)
        if kind == "command":
            command_count += 1
            if item.get("exit_code") != 0:
                add(reasons, "fail", "COMMAND_FAILED", f"{task_id} 的命令未以 0 退出。")
    if command_count == 0:
        add(reasons, "fail", "MISSING_COMMAND", f"{task_id} 缺少带退出码的命令证据。")
    if not kinds.intersection({"path", "diff", "log"}):
        add(reasons, "fail", "MISSING_LOCATION", f"{task_id} 缺少路径、差异或日志证据。")
    if not kinds.intersection({"finding", "test", "diff"}):
        add(reasons, "fail", "MISSING_SUBSTANCE", f"{task_id} 缺少发现、测试或差异证据。")


def verify(audit: Any, root: Path) -> dict[str, Any]:
    reasons: list[dict[str, str]] = []
    checked_roles: list[str] = []
    if not isinstance(audit, dict):
        return {"verdict": "INCONCLUSIVE", "reasons": [{"level": "inconclusive", "code": "AUDIT_ROOT", "message": "审计根对象不是 JSON object。"}], "checked_roles": []}

    for field in ("audit_id", "run_id", "phase_id"):
        if not nonempty(audit.get(field)):
            add(reasons, "inconclusive", "AUDIT_IDENTIFIER", f"缺少 {field}。")

    expected = audit.get("expected")
    observed = audit.get("observed")
    results = audit.get("results")
    if not isinstance(expected, list) or not expected:
        add(reasons, "inconclusive", "EXPECTED_SCHEMA", "expected 必须是非空数组。")
        expected = []
    if not isinstance(observed, list):
        add(reasons, "inconclusive", "OBSERVED_SCHEMA", "observed 必须是数组。")
        observed = []
    if not isinstance(results, list):
        add(reasons, "inconclusive", "RESULTS_SCHEMA", "results 必须是数组。")
        results = []

    runtime_policy = audit.get("runtime_policy")
    if not isinstance(runtime_policy, dict):
        add(reasons, "inconclusive", "RUNTIME_POLICY", "缺少 runtime_policy。")
    else:
        for field in ("parent_permission_mode", "evidence_source"):
            if not nonempty(runtime_policy.get(field)):
                add(reasons, "inconclusive", "RUNTIME_POLICY", f"缺少 runtime_policy.{field}。")

    expected_by_role = group(expected, "role")
    observed_by_role = group(observed, "role")
    results_by_task = group(results, "task_id")
    expected_roles = set(expected_by_role)
    observed_roles = set(observed_by_role)
    if observed_roles - expected_roles:
        add(reasons, "fail", "UNPLANNED_AGENT", f"出现未计划角色：{', '.join(sorted(observed_roles - expected_roles))}。")
    if expected_roles - observed_roles:
        add(reasons, "fail", "NOT_STARTED", f"未观察到计划角色：{', '.join(sorted(expected_roles - observed_roles))}。")

    thread_ids: list[str] = []
    expected_task_ids: set[str] = set()
    phase_modes: set[str] = set()
    write_allowed_paths: list[str] = []
    for role, entries in expected_by_role.items():
        checked_roles.append(role)
        if len(entries) != 1:
            add(reasons, "fail", "DUPLICATE_EXPECTED", f"{role} 在 expected 中出现多次。")
            continue
        item = entries[0]
        task_id = item.get("task_id")
        agent_name = item.get("agent_name")
        mode = item.get("mode")
        allowed_paths = item.get("allowed_paths")
        if not nonempty(task_id) or not nonempty(agent_name):
            add(reasons, "inconclusive", "EXPECTED_IDENTIFIERS", f"{role} 缺少 task_id 或 agent_name。")
            continue
        if task_id in expected_task_ids:
            add(reasons, "fail", "DUPLICATE_TASK", f"task_id 重复：{task_id}。")
        expected_task_ids.add(task_id)
        if mode not in {"read-only", "write"}:
            add(reasons, "inconclusive", "EXPECTED_MODE", f"{role} 的 mode 不可识别。")
        else:
            phase_modes.add(mode)
        if not isinstance(allowed_paths, list) or not allowed_paths or not all(nonempty(path) for path in allowed_paths):
            add(reasons, "inconclusive", "EXPECTED_PATHS", f"{role} 缺少 allowed_paths。")
            allowed_paths = []
        if mode == "write":
            write_allowed_paths.extend(allowed_paths)

        actual_entries = observed_by_role.get(role, [])
        if len(actual_entries) != 1:
            if actual_entries:
                add(reasons, "fail", "DUPLICATE_OBSERVED", f"{role} 有多个实际线程记录。")
            continue
        actual = actual_entries[0]
        if actual.get("agent_name") != agent_name:
            add(reasons, "fail", "ROLE_MISMATCH", f"{role} 的实际 agent_name 不匹配。")
        thread_id = actual.get("agent_thread_id")
        if not nonempty(thread_id):
            add(reasons, "inconclusive", "THREAD_ID", f"{role} 缺少真实 agent_thread_id。")
        else:
            thread_ids.append(thread_id)
        expected_permission = "workspace-write" if mode == "write" else "read-only"
        if actual.get("permission_mode") != expected_permission:
            add(reasons, "fail", "PERMISSION_MISMATCH", f"{role} 的有效权限不是 {expected_permission}。")
        state = actual.get("state")
        if not nonempty(state):
            add(reasons, "inconclusive", "AGENT_STATE", f"{role} 缺少状态。")
        elif state.lower() in ACTIVE:
            add(reasons, "inconclusive", "AGENT_ACTIVE", f"{role} 仍在运行。")
        elif state.lower() in FAILED:
            add(reasons, "fail", "AGENT_FAILED", f"{role} 状态为 {state}。")
        elif state.lower() not in DONE:
            add(reasons, "inconclusive", "UNKNOWN_STATE", f"{role} 状态不可识别：{state}。")

        task_results = results_by_task.get(task_id, [])
        if not task_results and nonempty(state) and state.lower() in ACTIVE:
            add(reasons, "inconclusive", "PENDING_RESULT", f"{task_id} 的子线程仍在运行，尚无结果。")
            continue
        if len(task_results) != 1:
            add(reasons, "fail", "RESULT_CARDINALITY", f"{task_id} 必须恰有一个结果。")
            continue
        result = task_results[0]
        if result.get("agent_thread_id") != thread_id:
            add(reasons, "fail", "RESULT_THREAD_MISMATCH", f"{task_id} 的结果不属于 {role} 的线程。")
        verify_evidence(result, task_id, reasons)

    if len(thread_ids) != len(set(thread_ids)):
        add(reasons, "fail", "DUPLICATE_THREAD", "多个角色使用了相同 agent_thread_id。")
    result_task_ids = set(results_by_task)
    if result_task_ids - expected_task_ids:
        add(reasons, "fail", "UNPLANNED_RESULT", f"出现未计划结果：{', '.join(sorted(result_task_ids - expected_task_ids))}。")
    if phase_modes == {"write"} and len(write_allowed_paths) == 0:
        add(reasons, "fail", "WRITE_PATHS", "写入阶段没有允许路径。")
    if len(phase_modes) > 1:
        add(reasons, "fail", "MIXED_MODE", "一个审计阶段混合了只读与写入角色。")

    snapshot = audit.get("workspace_snapshot")
    if not isinstance(snapshot, dict):
        add(reasons, "inconclusive", "WORKSPACE_SNAPSHOT", "缺少工作区快照。")
    else:
        if snapshot.get("method") != "git-status-porcelain":
            add(reasons, "inconclusive", "SNAPSHOT_METHOD", "仅支持 git-status-porcelain 快照。")
        before = snapshot.get("before")
        after = snapshot.get("after")
        changed = snapshot.get("changed")
        if not isinstance(before, str) or not isinstance(after, str) or not isinstance(changed, bool):
            add(reasons, "inconclusive", "WORKSPACE_SNAPSHOT", "快照必须包含 before、after 和 changed。")
        else:
            before = normalized_status(before)
            after = normalized_status(after)
            actual_status, git_error = git_status(root)
            if git_error is not None:
                add(reasons, "inconclusive", "GIT_STATUS", f"无法读取当前 Git 状态：{git_error}。")
            elif actual_status != after:
                add(reasons, "fail", "AFTER_SNAPSHOT_MISMATCH", "审计 after 快照与当前工作区状态不一致。")
            if changed != (before != after):
                add(reasons, "fail", "SNAPSHOT_CHANGED_FLAG", "changed 与 before/after 快照不一致。")
            if phase_modes == {"read-only"} and (changed or before != after):
                add(reasons, "fail", "READ_ONLY_MUTATION", "只读阶段的工作区快照发生变化。")
            if phase_modes == {"write"}:
                dirty_before = {path for path in status_paths(before) if not framework_path(path)}
                if dirty_before:
                    add(reasons, "inconclusive", "DIRTY_WRITE_BASELINE", "写入前已有非框架改动，无法安全归因：" + ", ".join(sorted(dirty_before)) + "。")
                changed_user_paths = {path for path in status_paths(after) if not framework_path(path)}
                outside = sorted(path for path in changed_user_paths if not path_allowed(path, write_allowed_paths))
                if outside:
                    add(reasons, "fail", "WRITE_OUT_OF_SCOPE", "写入阶段出现允许路径外改动：" + ", ".join(outside) + "。")

    has_fail = any(reason["level"] == "fail" for reason in reasons)
    has_inconclusive = any(reason["level"] == "inconclusive" for reason in reasons)
    verdict = "FAIL" if has_fail else "INCONCLUSIVE" if has_inconclusive else "PASS"
    return {
        "audit_id": audit.get("audit_id") if nonempty(audit.get("audit_id")) else None,
        "run_id": audit.get("run_id") if nonempty(audit.get("run_id")) else None,
        "phase_id": audit.get("phase_id") if nonempty(audit.get("phase_id")) else None,
        "verdict": verdict,
        "checked_roles": checked_roles,
        "reasons": reasons,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="审查 Codex 子智能体是否真实、完整并按阶段计划运行。")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_dir():
        print(json.dumps({"verdict": "INCONCLUSIVE", "reasons": [{"level": "inconclusive", "code": "ROOT", "message": f"项目根目录不存在：{root}"}]}, ensure_ascii=False, indent=2))
        return 2
    try:
        audit = json.loads(args.audit.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        report = {"verdict": "INCONCLUSIVE", "reasons": [{"level": "inconclusive", "code": "READ_AUDIT", "message": f"无法读取审计文件：{error}"}]}
    else:
        report = verify(audit, root)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return {"PASS": 0, "INCONCLUSIVE": 2, "FAIL": 3}[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
