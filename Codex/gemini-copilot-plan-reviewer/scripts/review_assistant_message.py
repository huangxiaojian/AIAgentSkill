#!/usr/bin/env python3
"""Extract a plan from an assistant message and run one provider review round."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract a markdown plan from an assistant message and review it."
    )
    parser.add_argument(
        "assistant_message_file",
        help="Path to the assistant message file containing the plan.",
    )
    parser.add_argument(
        "--provider",
        required=True,
        choices=["gemini", "copilot"],
        help="Reviewer provider to use.",
    )
    parser.add_argument(
        "--goal",
        required=True,
        help="Short statement of the user's actual objective.",
    )
    parser.add_argument(
        "--context-file",
        action="append",
        default=[],
        help="Additional markdown or text context files. Repeat as needed.",
    )
    parser.add_argument(
        "--mode",
        choices=["fast", "full"],
        default="fast",
        help="Review prompt mode.",
    )
    parser.add_argument(
        "--max-rounds",
        type=int,
        default=1,
        help="Maximum rounds metadata to pass to the review engine.",
    )
    parser.add_argument(
        "--round",
        type=int,
        default=1,
        help="Current review round number.",
    )
    parser.add_argument(
        "--output-dir",
        default="./plan-review-workspace/review-rounds",
        help="Directory for round artifacts.",
    )
    parser.add_argument(
        "--prior-context",
        help="Path to a review log for follow-up rounds.",
    )
    parser.add_argument(
        "--severity-filter",
        default="all",
        choices=["all", "critical+major"],
        help="Filter findings after parsing.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=120,
        help="Hard timeout for the provider CLI call. Use 0 to disable.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    base_dir = Path(__file__).resolve().parent
    extract_script = base_dir / "extract_plan.py"
    review_script = base_dir / "plan_review.py"

    if not extract_script.exists() or not review_script.exists():
        print("required helper scripts are missing", file=sys.stderr)
        return 127

    python = shutil.which("python3") or sys.executable
    with tempfile.TemporaryDirectory(prefix="plan-review-input-") as tmpdir:
        tmp_plan = Path(tmpdir) / "current-plan.md"

        extracted = subprocess.run(
            [python, str(extract_script), args.assistant_message_file],
            text=True,
            capture_output=True,
        )
        if extracted.returncode != 0:
            if extracted.stdout:
                sys.stdout.write(extracted.stdout)
            if extracted.stderr:
                sys.stderr.write(extracted.stderr)
            return extracted.returncode

        tmp_plan.write_text(extracted.stdout, encoding="utf-8")

        cmd = [
            python,
            str(review_script),
            "--provider",
            args.provider,
            "--plan-file",
            str(tmp_plan),
            "--goal",
            args.goal,
            "--round",
            str(args.round),
            "--max-rounds",
            str(args.max_rounds),
            "--output-dir",
            args.output_dir,
            "--severity-filter",
            args.severity_filter,
            "--mode",
            args.mode,
            "--timeout-seconds",
            str(args.timeout_seconds),
        ]
        if args.prior_context:
            cmd.extend(["--prior-context", args.prior_context])
        for context_file in args.context_file:
            cmd.extend(["--context-file", context_file])

        completed = subprocess.run(cmd, text=True)
        return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
