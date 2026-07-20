#!/usr/bin/env python3
"""Return success only for an audit report whose verdict is PASS."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="阻止未通过审计的阶段继续。")
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"INCONCLUSIVE: 无法读取审计报告：{error}")
        return 2
    if not isinstance(report, dict) or report.get("verdict") != "PASS":
        verdict = report.get("verdict") if isinstance(report, dict) else "INCONCLUSIVE"
        print(f"{verdict}: 阶段门禁未通过。")
        return 2
    print("PASS: 阶段门禁通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
