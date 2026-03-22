#!/usr/bin/env python3
"""Extract the most likely plan section from a larger assistant message."""

from __future__ import annotations

import argparse
import re
import sys


PREFERRED_HEADERS = (
    "Goal",
    "Constraints and Assumptions",
    "Proposed Plan",
    "Validation",
    "Risks and Mitigations",
    "Open Questions",
    "Rollback Strategy",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract a likely plan block from a larger assistant message."
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        help="Optional file to read. If omitted, read from stdin.",
    )
    return parser.parse_args()


def read_input(path: str | None) -> str:
    if path:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    return sys.stdin.read()


def extract_header_sections(text: str) -> str:
    matches = list(re.finditer(r"(?m)^# ([^\n]+)\n", text))
    if not matches:
        return ""

    sections: list[str] = []
    for index, match in enumerate(matches):
        header = match.group(1).strip()
        if header not in PREFERRED_HEADERS:
            continue
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append(text[start:end].strip())

    if not sections:
        return ""
    return "\n\n".join(sections).strip() + "\n"


def extract_list_plan(text: str) -> str:
    lines = text.splitlines()
    best_block: list[str] = []
    current: list[str] = []

    def looks_like_plan_line(line: str) -> bool:
        stripped = line.strip()
        return bool(
            re.match(r"^(\d+\.|- )\s+", stripped)
            or stripped.startswith("## ")
            or stripped.startswith("### ")
        )

    for line in lines:
        if looks_like_plan_line(line) or (current and line.strip() == ""):
            current.append(line)
        else:
            if len(current) > len(best_block):
                best_block = current[:]
            current = []

    if len(current) > len(best_block):
        best_block = current[:]

    block = "\n".join(best_block).strip()
    return block + "\n" if block else ""


def extract_plan(text: str) -> str:
    proposed_plan_match = re.search(
        r"(?ms)<proposed_plan>\s*(.*?)\s*</proposed_plan>",
        text,
    )
    if proposed_plan_match:
        return proposed_plan_match.group(1).strip() + "\n"

    header_sections = extract_header_sections(text)
    if header_sections:
        return header_sections

    fenced_match = re.search(r"(?ms)```(?:md|markdown)?\n(.*?)\n```", text)
    if fenced_match:
        fenced = fenced_match.group(1).strip()
        if extract_header_sections(fenced) or extract_list_plan(fenced):
            return fenced + "\n"

    list_plan = extract_list_plan(text)
    if list_plan:
        return list_plan

    return text.strip() + "\n" if text.strip() else ""


def main() -> int:
    args = parse_args()
    text = read_input(args.input_file)
    if not text.strip():
        print("input text is empty", file=sys.stderr)
        return 2
    sys.stdout.write(extract_plan(text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
