# Claude Code & Agent Development Setup

This repository enforces the practices from [Rethinking Claude Code best practices](https://claude.dev/blog/rethinking-claude-code-best-practices/) across four layers: steering, approving, checking, and orchestrating.

## What Is Already Enforced in the Repository

| Layer | Enforced by | Purpose |
|---|---|---|
| **Steering** | `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md`), `governance/design-architecture/AGENTS.md` | Lean non-discoverable context, why each rule exists, exact check command (`bash scripts/check.sh`). |
| **Approving (irreversible guardrails)** | `.claude/settings.json` (`permissions.deny`) | Blocks `.env` reads, destructive git commands, `gh pr merge`, and edits to hooks/settings/checks/`REVIEW.md`/`CODEOWNERS` before the classifier sees them. |
| **Checking (in-session)** | `.claude/hooks/stop-check.sh` + `scripts/check.sh` + `tests/acceptance/` | Runs in cloud sessions (`CLAUDE_CODE_REMOTE=true` or `JARVIS_RUN_STOP_HOOK=1`), exits `2` on failure so the agent repairs checks before stopping, capped at 3 consecutive failures. |
| **Checking (pre-PR)** | `.claude/skills/verify/SKILL.md`, `.claude/skills/review-pr/SKILL.md`, `REVIEW.md` | Verbatim test verification and two-stage fresh-context review (finder + verifier, 5-nit cap, 3-round limit). |
| **Checking (CI & ownership)** | `.github/workflows/ci.yml` + 7 governance workflows + `.github/CODEOWNERS` | Unconditional PR checks with `contents: read` (no deploy secrets); `CODEOWNERS` protects checks, hooks, acceptance tests, and governance. |

## 1. Local Machine Setup (`~/.claude/settings.json`)

Keep personal sandbox, personal secret deny rules, and auto-mode trust rules in `~/.claude/settings.json` (never in the repo's `.claude/settings.json`, where they could weaken sandboxes or stall cloud sessions):

```json
{
  "permissions": {
    "deny": [
      "Read(~/.ssh/**)",
      "Read(~/.aws/**)"
    ],
    "ask": [
      "Bash(git push *)"
    ]
  },
  "sandbox": {
    "enabled": true,
    "autoAllowBashIfSandboxed": false,
    "allowUnsandboxedCommands": false,
    "failIfUnavailable": true,
    "credentials": {
      "envVars": [
        { "name": "GITHUB_TOKEN", "mode": "deny" },
        { "name": "GEMINI_API_KEY", "mode": "deny" },
        { "name": "OPENAI_API_KEY", "mode": "deny" }
      ]
    }
  },
  "autoMode": {
    "environment": [
      "$defaults",
      "Source control: alchemesh-io/j.a.r.v.i.s on GitHub"
    ],
    "soft_deny": [
      "$defaults",
      "Pushing directly to main needs an explicit request"
    ]
  }
}
```

### Windows (native)

Install [Git for Windows](https://git-scm.com/download/win), [uv](https://docs.astral.sh/uv/) and
[PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows), then run once:

```powershell
uv python install 3.12 --default
uv python update-shell
```

Open a new PowerShell 7 window (`pwsh`), then run `.\make.ps1 bootstrap` and `.\make.ps1 check`. `make` is not needed:
[make.ps1](../make.ps1) has the same tasks as the `Makefile`.

## 2. Cloud Session Environment (`claude.ai/code` / `claude --cloud`)

Create a dedicated cloud environment for `alchemesh-io/j.a.r.v.i.s`:

- **Network access**: `Limited` — explicitly allowlist only the package registries and hosts needed.
- **Setup script**: `bash scripts/cloud-setup.sh`
- **Environment variables**: Non-secret test configuration only.
- **Network secrets**: Inject external API keys as network secrets so the key is added only after requests leave the VM.

## 3. GitHub Branch Protection & PR Review Setup

Configure branch protection (or a GitHub Ruleset) on `main`:

1. Require a pull request before merging (no direct pushes to `main`).
2. Require **Code Owner** review (`.github/CODEOWNERS`) and dismiss stale approvals on new commits.
3. Require branches to be up to date before merging.
4. Require all conversations to be resolved before merging.
5. Require the **`Required checks`** status check from GitHub Actions.
6. Require signed commits and block force-push / deletion.
7. Keep deployment secrets inside a `main`-only GitHub Environment — never expose deploy secrets to PR CI runs.

## 4. Acceptance-Test-First Task Prompt Template

```text
[Goal: what needs to happen, why, and what is out of scope.]

1. First, write failing acceptance tests under tests/acceptance/ covering the required behavior, run them to confirm they fail, and stop if any requirement is ambiguous.
2. Implement the change across the relevant work unit(s) without modifying existing tests to make them pass.
3. You are done when `bash scripts/check.sh` passes (including tests/acceptance/) and you have run the `review-pr` skill against REVIEW.md.
4. Make small decisions yourself and commit as you go. If blocked, push what you have and explain the blocker.
5. Open a PR using .github/PULL_REQUEST_TEMPLATE.md (commands run + verbatim output, decisions, risk tier, revert plan). Leave the merge to me.
```
