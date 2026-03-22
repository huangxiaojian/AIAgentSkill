---
name: gemini-copilot-plan-reviewer
description: Trigger immediately when the user says `gemini review` or `copilot review`. Review and stress-test markdown execution plans with the local Gemini CLI or GitHub Copilot CLI before implementation. Also use for phrases like plan audit, adversarial review, plan validation, second opinion on this plan, review this plan with Gemini, or review this plan with Copilot, when the plan was created in the current session or stored in a markdown file.
---

# Gemini Copilot Plan Reviewer

## Purpose

Use a local reviewer CLI as an adversarial reviewer for markdown plans. Codex remains the primary planner and decision-maker in the main thread:

- the reviewer CLI critiques the plan and returns structured findings
- Codex evaluates each finding independently
- valid findings are applied to the plan
- disagreements are escalated to the user instead of being silently ignored

Supported reviewer providers:
- `gemini`
- `copilot`

## Prerequisites

- The reviewer CLI must be installed and authenticated:
  - `gemini` for Gemini reviews
  - `copilot` for Copilot reviews
- The review target must be a markdown plan, either:
  - a file explicitly provided by the user, or
  - the most recent assistant-authored plan in the current session

Before starting, verify the selected provider exists:

```bash
command -v gemini >/dev/null 2>&1
command -v copilot >/dev/null 2>&1
```

## Workflow

### Step 0: Locate the Plan

Identify the review target:

- If the user points to a markdown plan file, use it directly.
- If the user says `gemini review` or `copilot review` after Codex produced a plan, save the last assistant plan message to a temporary file and run [scripts/extract_plan.py](/home/zh/.codex/skills/gemini-copilot-plan-reviewer/scripts/extract_plan.py) on it.

The default interactive path is:

```bash
python3 ~/.codex/skills/gemini-copilot-plan-reviewer/scripts/review_assistant_message.py /tmp/last-assistant-message.md \
  --provider gemini \
  --goal "..." \
  --mode fast \
  --max-rounds 1
```

Switch `--provider gemini` to `--provider copilot` when the user explicitly asks for Copilot review.

### Step 1: Run One Review Round

Use [scripts/plan_review.py](/home/zh/.codex/skills/gemini-copilot-plan-reviewer/scripts/plan_review.py) as the only review engine.

It will:

- read the plan file
- build a round-1 or follow-up prompt
- call the selected local CLI
- parse structured findings and verdict
- save round artifacts
- emit JSON to stdout

Run exactly one round by default. Do not auto-run additional rounds unless the user explicitly wants another review round.

### Step 2: Process the Structured Result

The review engine returns:

- `verdict`: `APPROVED`, `NEEDS_REVISION`, or `UNKNOWN`
- `findings`: structured findings with severity and suggestions
- `result.json`: saved artifact for the round
- raw reviewer response markdown

If the verdict is `APPROVED`, summarize the result and stop.

If the verdict is `NEEDS_REVISION`, evaluate each finding before modifying the plan.

### Step 3: Evaluate Each Finding

For every finding, choose one of:

#### ACCEPT

The finding is valid. Update the plan and record:

```md
## Round <N> — Finding <ID>: ACCEPTED

- Issue: <description>
- Action: <what changed in the plan>
```

#### REJECT

The finding is not valid. Do not ignore it silently. Escalate to the user:

```md
## Disagreement on Finding <ID>

Reviewer says: <description>
Reviewer suggests: <suggestion>

My assessment: <why this should not be adopted>
```

Record the outcome in the log with the rejection reason.

#### PARTIAL

The concern is valid but the suggested fix is not the best fix. Show both:

```md
## Partial Agreement on Finding <ID>

Reviewer says: <description>
Reviewer suggests: <suggestion>
My proposed alternative: <different fix with reasoning>
```

Record what was adopted and why it differs.

### Step 4: Continue Only If the User Wants Another Round

If the plan was revised and the user explicitly wants another round:

1. increment the round number
2. append this round's decisions to `review-log.md`
3. call `plan_review.py` again with `--prior-context`

If the user does not explicitly ask for another round, stop after round 1 and present the revised plan plus review summary.

### Step 5: Wrap Up

Produce a final summary with:

- provider used
- file reviewed
- rounds completed
- final verdict
- accepted / rejected / partial findings
- whether the result is a true reviewer result or a Codex-only fallback

Save the summary to `review-summary.md`.

## Review Log Format

Maintain a running log at `<workspace>/review-log.md`:

```md
# Review Log: <plan filename>

## Round 1

### Provider
gemini

### Verdict
NEEDS_REVISION

| Finding | Severity | Decision | Notes |
| ------- | -------- | -------- | ----- |
| F-1     | MAJOR    | ACCEPT   | Tightened validation |
| F-2     | MINOR    | REJECT   | Suggestion conflicts with scope |
```

## Edge Cases

### Reviewer output is unparseable

- Save the raw response
- Attempt best-effort extraction
- If still unusable, report parse failure and ask whether to retry or fall back

### Reviewer CLI fails or times out

- Save the raw error text in the round directory
- Mark the result as reviewer failure
- If you provide a Codex-only fallback, say explicitly that it is not a reviewer result

### Plan is very long

- Warn that very large plans may degrade review quality
- Prefer reviewing one round at a time instead of auto-looping

## Configuration

Default behavior:

- provider: from user trigger (`gemini review` or `copilot review`)
- mode: `fast`
- max rounds: `1`
- workspace: `./plan-review-workspace`
- severity filter: `all`

## Safety Principles

1. Never blindly accept reviewer feedback.
2. Escalate disagreements to the user.
3. Keep a full audit trail of findings and decisions.
4. Bound the loop; default to one round.
5. If the reviewer fails, label any fallback as Codex-only.
