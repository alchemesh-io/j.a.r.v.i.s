# Learnings

Append a dated section after each incident, review finding or surprise. Newest last.

## 2026-12-20: running the scanner on other repositories

- **Required checks can be an aggregator.** A repository may require one job (`Required checks`) that `needs:` the real suites, which are local reusable workflows. Matching required contexts to job names alone reports tests as ungated. `_gates` follows `needs` and `uses: ./` calls.
- **`re.I` is not `I`.** A global rename of a variable `I` to `INC` also renamed `re.I` and broke a regex flag. Tests caught it. Rename with word-bounded, context-aware edits, then run the suite.
- **`functools.cache` on a method keeps every instance alive** (ruff B019). Caches live on the instance.
- **A project inside a monorepo is governed from the repository root.** CODEOWNERS, templates, renovate and agent config live above the project folder. `Context` scopes both levels.
- **Documentation folders are not modules.** The layering check counts source files, not all files.
