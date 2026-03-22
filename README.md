# AIAgentSkill

Custom agent skills for Codex and related local AI tooling.

## Repository Layout

```text
AIAgentSkill/
  Codex/
    gemini-copilot-plan-reviewer/
      SKILL.md
      agents/
      scripts/
```

## Included Skills

- `gemini-copilot-plan-reviewer`
  Review markdown implementation plans with the local `gemini` CLI or local `copilot` CLI before coding.

## Install

Copy the skill folder into your local Codex skills directory:

```bash
mkdir -p ~/.codex/skills
cp -r Codex/gemini-copilot-plan-reviewer ~/.codex/skills/
```

If you are already inside this repository:

```bash
mkdir -p ~/.codex/skills
cp -r ./Codex/gemini-copilot-plan-reviewer ~/.codex/skills/
```

## Requirements

- Codex with local skill support
- Local `gemini` CLI installed and authenticated for `gemini review`
- Local `copilot` CLI installed and authenticated for `copilot review`

## Usage

Create or refine a plan in a Codex conversation, then trigger a review with a short command:

```text
gemini review
```

or:

```text
copilot review
```

The skill will:

1. extract the latest assistant-authored plan
2. run one structured review round with the selected local CLI
3. return a verdict and findings
4. let Codex decide whether to accept, reject, or partially accept each finding

## Notes

- Default behavior is one review round, not an automatic infinite loop.
- Reviewer disagreements should be surfaced to the user instead of being silently ignored.
- The skill stores review artifacts in a workspace directory when its scripts are used directly.
