# Learnings & Gotchas

Durable repository lessons, CI pitfalls, and operational surprises. Add a concise entry whenever a resolved failure reveals a non-obvious constraint.

## Governance & CI

- **OKF `index.md` and `log.md` freshness**: Every directory under `governance/design-architecture/` that contains OKF records must keep its `index.md` and `log.md` synchronized via `architecture-design-authoring`; `check_index_log_freshness.py` fails on drift.
- **Stop hook non-empty stdout guardrail**: `.claude/hooks/stop-check.sh` always prints a non-empty line to stdout on exit `2` so stderr containing `"no such file"` is never misclassified as a missing hook script.
- **`gh pr checks` vs `gh run list`**: Fine-grained tokens may lack `checks:read` GraphQL scope; prefer `gh run list` / `gh run watch` / `gh run view <run-id> --log-failed` to verify CI status.
- **Windows `bash` resolution**: A bare `bash` on Windows can invoke System32's WSL launcher; `scripts/tasks.py` resolves Git for Windows' `bash.exe` explicitly.

## Services

- **`urllib` forwards `Authorization` on redirect**: GitHub's tarball endpoint redirects to another host, so a redirect handler must drop the header when the origin changes.
- **Root `.dockerignore` excludes `governance/`**: an image that needs a file from there uses a per-Dockerfile allow list (`<Dockerfile>.dockerignore`, BuildKit).
