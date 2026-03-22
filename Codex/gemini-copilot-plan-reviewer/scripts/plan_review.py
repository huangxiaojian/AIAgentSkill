#!/usr/bin/env python3
"""Run one structured markdown plan review round with Gemini or Copilot."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROUND1_PROMPT_FULL = """You are a senior technical reviewer performing round {round} of {max_rounds} of an adversarial plan review.

Critically examine the plan below and find:
1. Logical gaps or flawed assumptions
2. Missing edge cases or failure handling
3. Ambiguous or under-specified sections
4. Feasibility concerns
5. Internal contradictions
6. Missing dependencies or prerequisites

For each issue, output exactly:

FINDING-<N>: <CRITICAL|MAJOR|MINOR>
<clear description of the problem>
SUGGESTION: <concrete, actionable fix>

After all findings, output exactly one verdict:
VERDICT: APPROVED
VERDICT: NEEDS_REVISION

Do not use tools. Do not inspect files. Review only the plan and context in this prompt.

USER GOAL:
{goal}

===== PLAN TO REVIEW =====
{plan_content}
"""

ROUND1_PROMPT_FAST = """Review this execution plan.

Find the most important issues only.
Use exactly this format:

FINDING-<N>: <CRITICAL|MAJOR|MINOR>
<problem>
SUGGESTION: <fix>

VERDICT: APPROVED
or
VERDICT: NEEDS_REVISION

Do not use tools. Review only the text in this prompt.

USER GOAL:
{goal}

===== PLAN TO REVIEW =====
{plan_content}
"""

FOLLOWUP_PROMPT_FULL = """You are a senior technical reviewer performing round {round} of {max_rounds} of an adversarial plan review.

This is a follow-up round. The prior decision log below contains previous findings and decisions.

When you encounter a previously rejected or modified suggestion:
- do not repeat it if the rejection reason is valid
- you may re-raise it only if you have a specific counterargument

For re-raised issues, use:
FINDING-<N>: <CRITICAL|MAJOR|MINOR> [RE-RAISED]
Previously raised because: <summary>
COUNTERARGUMENT: <why the prior resolution is insufficient>
SUGGESTION: <revised fix>

For new issues, use:
FINDING-<N>: <CRITICAL|MAJOR|MINOR>
<clear description>
SUGGESTION: <concrete fix>

After all findings, output exactly one verdict:
VERDICT: APPROVED
VERDICT: NEEDS_REVISION

Do not use tools. Do not inspect files. Review only the plan and context in this prompt.

USER GOAL:
{goal}

===== PRIOR REVIEW DECISIONS =====
{prior_context}
===== END PRIOR REVIEW DECISIONS =====

===== PLAN TO REVIEW =====
{plan_content}
"""

FOLLOWUP_PROMPT_FAST = """Review this updated execution plan.

If previous rejections were reasonable, do not repeat them.
Only raise the most important remaining issues.

Use exactly this format:
FINDING-<N>: <CRITICAL|MAJOR|MINOR>
<problem>
SUGGESTION: <fix>

If re-raising:
FINDING-<N>: <CRITICAL|MAJOR|MINOR> [RE-RAISED]
COUNTERARGUMENT: <why the prior resolution is insufficient>
SUGGESTION: <fix>

VERDICT: APPROVED
or
VERDICT: NEEDS_REVISION

Do not use tools. Review only the text in this prompt.

USER GOAL:
{goal}

===== PRIOR REVIEW DECISIONS =====
{prior_context}
===== END PRIOR REVIEW DECISIONS =====

===== PLAN TO REVIEW =====
{plan_content}
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one provider review round for a markdown plan")
    parser.add_argument("--provider", required=True, choices=["gemini", "copilot"])
    parser.add_argument("--plan-file", required=True, help="Path to the markdown plan file")
    parser.add_argument("--goal", required=True, help="Short statement of the user's actual objective")
    parser.add_argument("--round", type=int, default=1, help="Current review round number")
    parser.add_argument("--max-rounds", type=int, default=5, help="Maximum number of rounds")
    parser.add_argument(
        "--output-dir",
        default="./plan-review-workspace/review-rounds",
        help="Directory for review artifacts",
    )
    parser.add_argument("--prior-context", help="Path to the review log for follow-up rounds")
    parser.add_argument(
        "--severity-filter",
        default="all",
        choices=["all", "critical+major"],
        help="Filter findings by severity after parsing",
    )
    parser.add_argument(
        "--mode",
        default="fast",
        choices=["fast", "full"],
        help="Prompt mode",
    )
    parser.add_argument(
        "--context-file",
        action="append",
        default=[],
        help="Extra files to append as plain review context",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=120,
        help="Hard timeout for the provider CLI call. Use 0 to disable.",
    )
    return parser.parse_args()


def read_file(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def ensure_dir(path: str | Path) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def build_prompt(
    *,
    plan_content: str,
    goal: str,
    round_num: int,
    max_rounds: int,
    mode: str,
    prior_context: str | None,
    extra_context: list[tuple[str, str]],
) -> str:
    if prior_context and round_num > 1:
        template = FOLLOWUP_PROMPT_FAST if mode == "fast" else FOLLOWUP_PROMPT_FULL
        base = template.format(
            round=round_num,
            max_rounds=max_rounds,
            prior_context=prior_context,
            plan_content=plan_content,
            goal=goal,
        )
    else:
        template = ROUND1_PROMPT_FAST if mode == "fast" else ROUND1_PROMPT_FULL
        base = template.format(
            round=round_num,
            max_rounds=max_rounds,
            plan_content=plan_content,
            goal=goal,
        )
    if not extra_context:
        return base

    rendered = "\n\n".join(
        f"===== EXTRA CONTEXT: {path} =====\n{content}" for path, content in extra_context
    )
    return f"{base}\n\n{rendered}\n"


def call_provider(provider: str, prompt: str, timeout_seconds: int) -> tuple[int, str]:
    timeout = None if timeout_seconds <= 0 else timeout_seconds
    if provider == "gemini":
        binary = shutil.which("gemini")
        if not binary:
            return 127, "REVIEW_ERROR: gemini CLI not found"
        cmd = [binary, "-p", prompt, "--output-format", "text"]
    else:
        binary = shutil.which("copilot")
        if not binary:
            return 127, "REVIEW_ERROR: copilot CLI not found"
        cmd = [
            binary,
            "-p",
            prompt,
            "--output-format",
            "text",
            "--stream",
            "off",
            "--no-ask-user",
            "--no-custom-instructions",
        ]

    try:
        with tempfile.TemporaryDirectory(prefix=f"{provider}-plan-review-") as tmpdir:
            result = subprocess.run(
                cmd,
                text=True,
                capture_output=True,
                cwd=tmpdir,
                timeout=timeout,
            )
    except subprocess.TimeoutExpired:
        return 124, f"REVIEW_ERROR: timeout after {timeout_seconds}s"

    output = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if result.returncode != 0:
        combined = "\n".join(part for part in [stderr, output] if part)
        return result.returncode, f"REVIEW_ERROR: {combined or 'provider CLI failed'}"
    return 0, output or stderr


def parse_findings(response: str) -> list[dict]:
    def normalize(text: str | None) -> str | None:
        if text is None:
            return None
        return re.sub(r"\s+", " ", text).strip()

    findings: list[dict] = []
    cleaned = re.sub(r"(?m)^[^\S\r\n]*[●*-]\s*", "", response)
    parts = re.split(r"(?=FINDING-\d+:)", cleaned, flags=re.IGNORECASE)
    for part in parts:
        chunk = part.strip()
        if not chunk or not re.match(r"^FINDING-\d+:", chunk, re.IGNORECASE):
            continue

        verdict_split = re.split(r"(?i)\bVERDICT:", chunk, maxsplit=1)
        chunk = verdict_split[0].strip()

        header_match = re.match(
            r"^FINDING-(\d+):\s*(CRITICAL|MAJOR|MINOR)(\s*\[RE-RAISED\])?\s*(.*)$",
            chunk,
            re.IGNORECASE | re.DOTALL,
        )
        if not header_match:
            continue

        remainder = header_match.group(4).strip()
        counterargument = None
        suggestion = ""

        if "SUGGESTION:" in remainder:
            before_suggestion, suggestion = remainder.split("SUGGESTION:", 1)
        else:
            before_suggestion = remainder

        if "COUNTERARGUMENT:" in before_suggestion:
            description, counterargument = before_suggestion.split("COUNTERARGUMENT:", 1)
        else:
            description = before_suggestion

        findings.append(
            {
                "id": f"F-{header_match.group(1)}",
                "severity": header_match.group(2).upper(),
                "description": normalize(description) or "",
                "suggestion": normalize(suggestion) or "",
                "reraised": bool(header_match.group(3)),
                "counterargument": normalize(counterargument),
            }
        )
    return findings


def parse_verdict(response: str) -> str:
    match = re.search(r"VERDICT:\s*(APPROVED|NEEDS_REVISION)", response, re.IGNORECASE)
    return match.group(1).upper() if match else "UNKNOWN"


def main() -> int:
    args = parse_args()

    if not os.path.isfile(args.plan_file):
        print(f"ERROR: Plan file not found: {args.plan_file}", file=sys.stderr)
        return 1
    if args.round > args.max_rounds:
        print(f"ERROR: Round {args.round} exceeds max rounds {args.max_rounds}", file=sys.stderr)
        return 1

    plan_content = read_file(args.plan_file)
    word_count = len(plan_content.split())
    prior_context = None
    if args.prior_context and os.path.isfile(args.prior_context):
        prior_context = read_file(args.prior_context)
    extra_context = []
    for context_file in args.context_file:
        if os.path.isfile(context_file):
            extra_context.append((context_file, read_file(context_file)))

    prompt = build_prompt(
        plan_content=plan_content,
        goal=args.goal,
        round_num=args.round,
        max_rounds=args.max_rounds,
        mode=args.mode,
        prior_context=prior_context,
        extra_context=extra_context,
    )

    round_dir = Path(args.output_dir) / f"round-{args.round:02d}"
    ensure_dir(round_dir)
    (round_dir / "plan-snapshot.md").write_text(plan_content, encoding="utf-8")
    (round_dir / "prompt.txt").write_text(prompt, encoding="utf-8")

    print(
        f"=== {args.provider} review round {args.round}/{args.max_rounds} ===",
        file=sys.stderr,
    )
    print(f"Plan: {args.plan_file} ({word_count} words)", file=sys.stderr)
    print(f"Mode: {args.mode}", file=sys.stderr)

    returncode, response = call_provider(args.provider, prompt, args.timeout_seconds)
    raw_response_path = round_dir / f"{args.provider}-response.md"
    raw_response_path.write_text(response, encoding="utf-8")

    if returncode != 0:
        result = {
            "status": "error",
            "provider": args.provider,
            "round": args.round,
            "max_rounds": args.max_rounds,
            "plan_file": args.plan_file,
            "error_code": returncode,
            "error_message": response,
            "raw_response_path": str(raw_response_path),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        (round_dir / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(response, file=sys.stderr)
        return 1

    findings = parse_findings(response)
    verdict = parse_verdict(response)
    if args.severity_filter == "critical+major":
        findings = [f for f in findings if f["severity"] in {"CRITICAL", "MAJOR"}]

    result = {
        "status": "success",
        "provider": args.provider,
        "round": args.round,
        "max_rounds": args.max_rounds,
        "plan_file": args.plan_file,
        "verdict": verdict,
        "finding_count": len(findings),
        "findings": findings,
        "severity_summary": {
            "critical": sum(1 for f in findings if f["severity"] == "CRITICAL"),
            "major": sum(1 for f in findings if f["severity"] == "MAJOR"),
            "minor": sum(1 for f in findings if f["severity"] == "MINOR"),
        },
        "parse_status": "parsed" if findings or verdict != "UNKNOWN" else "unknown",
        "raw_response_path": str(raw_response_path),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    (round_dir / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"Verdict: {verdict}", file=sys.stderr)
    print(f"Findings: {len(findings)}", file=sys.stderr)
    print(f"Artifacts: {round_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
