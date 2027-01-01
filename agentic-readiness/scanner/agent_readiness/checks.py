"""The check catalogue. Each check is deterministic (tier A or B) or explicitly NOT_AUTOMATED (tier C).

Rules of the house:
- A check states one invariant (`statement`), how it is verified (`verify`) and what to do (`fix`).
- It returns PASS / FAIL only on evidence it can name; when evidence is unreachable (no API access,
  ambiguous file) it returns INCONCLUSIVE with the reason — never a guess.
- "Exists" is not "enforced": checks about CI gates read the required status checks, not just workflows.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .context import Context
from .model import Check, Result, Status, Tier

P, F, INC, NA = Status.PASS, Status.FAIL, Status.INCONCLUSIVE, Status.NA

CHECKS: list[Check] = []


CheckFn = Callable[[Context], Result]


def check(**meta: Any) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        CHECKS.append(Check(run=fn, tier=meta.pop("tier", Tier.A), **meta))
        return fn

    return deco


def files_list(fs: list[str], n: int = 4) -> str:
    return ", ".join(f"`{f}`" for f in fs[:n]) + (f" (+{len(fs) - n})" if len(fs) > n else "")


# Command words matching a test / lint / coverage step in a workflow or script.
TEST_CMD = r"\b(pytest|python3? -m (pytest|unittest)|unittest discover|go test|cargo test|mvn( -\S+)* (test|verify)|gradlew? test|(npm|pnpm|yarn)( run)? test|vitest|jest|playwright test|make test\S*|rspec|phpunit|dotnet test)\b"
LINT_CMD = r"\b(ruff( check)?|flake8|pylint|mypy|eslint|biome (check|lint)|golangci-lint|clippy|rubocop|ktlint|checkstyle|spotless|tsc --noEmit|(npm|pnpm|yarn)( run)? lint|make lint)\b"
COV_CMD = r"(--cov\b|pytest-cov|coverage (run|xml|report)|c8\b|nyc\b|--coverage\b|jacoco|go test[^\n]*-cover|tarpaulin|codecov|coveralls)"


# =============================================================================================
# Agent context
# =============================================================================================
CAT = "Agent Context"


@check(
    id="ctx-root-instructions",
    category=CAT,
    name="Root agent instructions",
    level=1,
    statement="An AGENTS.md or CLAUDE.md exists at the repository root, with exactly that case.",
    verify="Exact, case-sensitive match on tracked files; `CLAUDE.MD` does not count (not loaded on Linux).",
    fix="Add AGENTS.md at the root; if CLAUDE.md is also wanted, make it import AGENTS.md (`@AGENTS.md`).",
)
def _(c: Context) -> Result:
    hit = c.exists("AGENTS.md", "CLAUDE.md")
    if hit:
        return Result(P, f"`{hit}` at the root.")
    wrong = [f for f in c.files if "/" not in f and f.lower() in ("agents.md", "claude.md")]
    if wrong:
        return Result(F, f"Only {files_list(wrong)}: wrong case, not loaded on case-sensitive filesystems.")
    return Result(F, "No AGENTS.md or CLAUDE.md at the root.")


@check(
    id="ctx-instructions-case",
    category=CAT,
    name="Instruction files load on Linux",
    level=2,
    statement="No nested instruction file is named with a non-standard case (e.g. CLAUDE.MD, Agents.md).",
    verify="Tracked files whose basename is a case variant of AGENTS.md/CLAUDE.md containing an uppercase letter "
    "(CLAUDE.MD, Agents.md…). All-lowercase names are treated as ordinary documents (e.g. a page about the product).",
    fix="Rename each to AGENTS.md or CLAUDE.md.",
)
def _(c: Context) -> Result:
    bad = [
        f
        for f in c.files
        if (b := f.rsplit("/", 1)[-1]).lower() in ("agents.md", "claude.md") and b not in ("AGENTS.md", "CLAUDE.md") and b != b.lower()
    ]
    return Result(F, f"Wrong case: {files_list(bad)}.") if bad else Result(P, "All instruction files use the standard case.")


@check(
    id="ctx-instructions-fresh",
    category=CAT,
    name="Instructions kept fresh",
    level=2,
    statement="At least one root instruction file was committed within the last 60 days.",
    verify="`git log -1` on AGENTS.md / CLAUDE.md, days since the latest commit of the repository.",
    fix="Review and update AGENTS.md whenever structure, commands or conventions change.",
    depends_on=["ctx-root-instructions"],
    on_unmet="fail",
)
def _(c: Context) -> Result:
    d = c.last_commit_days("AGENTS.md", "CLAUDE.md")
    if d is None:
        return Result(INC, "No git history for the instruction files.", "low")
    return Result(P if d <= 60 else F, f"Last commit {d} day(s) before HEAD.")


@check(
    id="ctx-instructions-commands",
    category=CAT,
    name="Instructions name the commands",
    level=2,
    tier=Tier.B,
    statement="The instruction files an agent loads name how to build, test or lint (at least two of the three).",
    verify="Regex over root AGENTS.md/CLAUDE.md and the files they import with `@path`: build/test/lint command words.",
    fix="Add a 'Commands' section to AGENTS.md: setup, build, test, lint, each one line.",
    depends_on=["ctx-root-instructions"],
)
def _(c: Context) -> Result:
    roots = [f for f in ("AGENTS.md", "CLAUDE.md") if c.exists(f)]
    seen, texts = set(), []
    for r in roots:
        for f in [r, *re.findall(r"^@(\S+)", c.read(r), re.M)]:
            if f not in seen and c.exists(f):
                seen.add(f)
                texts.append(c.read(f))
    t = "\n".join(texts)
    kinds = {
        k
        for k, rx in {"build": r"\b(build|make|compile|uv sync|npm (ci|install))\b", "test": TEST_CMD, "lint": LINT_CMD}.items()
        if re.search(rx, t, re.I)
    }
    ev = f"Found {sorted(kinds) or 'none'} in {files_list(sorted(seen))}."
    return Result(P if len(kinds) >= 2 else F, ev, "medium")


@check(
    id="ctx-layered",
    category=CAT,
    name="Layered instruction files",
    level=3,
    statement="Large top-level modules carry their own instruction file.",
    verify="Top-level directories with ≥ 20 source-code files (documentation folders do not count); share that contain an AGENTS.md/CLAUDE.md anywhere inside ≥ 50%.",
    fix="Add a short AGENTS.md to each large module with its own commands and conventions.",
)
def _(c: Context) -> Result:
    from collections import Counter

    code_ext = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".kt", ".rs", ".rb", ".php", ".cs", ".swift", ".tf")
    # A module is a top-level folder with real code (≥ 20 source files). Documentation folders are not modules.
    src = Counter(f.split("/", 1)[0] for f in c.files if "/" in f and f.endswith(code_ext))
    big = [d for d, n in src.items() if n >= 20 and not d.startswith(".")]
    if not big:
        return Result(NA, "No top-level module with ≥ 20 source files.")
    has = [d for d in big if any(f.startswith(d + "/") and f.rsplit("/", 1)[-1] in ("AGENTS.md", "CLAUDE.md") for f in c.files)]
    ok = len(has) * 2 >= len(big)
    return Result(P if ok else F, f"{len(has)}/{len(big)} large modules have one; missing: {files_list(sorted(set(big) - set(has)), 6)}.")


@check(
    id="ctx-readme",
    category=CAT,
    name="Substantive README",
    level=1,
    statement="A root README exists with at least 10 non-empty lines.",
    verify="README.md/README.rst/README at the root; count non-empty lines.",
    fix="Expand the README: purpose, layout, how to run, where docs live.",
)
def _(c: Context) -> Result:
    hit = c.exists("README.md", "README.rst", "README", "readme.md")
    if not hit:
        return Result(F, "No README at the root.")
    n = sum(1 for line in c.read(hit).splitlines() if line.strip())
    return Result(P if n >= 10 else F, f"`{hit}` has {n} non-empty line(s).")


@check(
    id="ctx-architecture-doc",
    category=CAT,
    name="Architecture overview",
    level=3,
    statement="An architecture overview exists and is linked from the instructions or README.",
    verify="ARCHITECTURE.md, docs/architecture*, or an `architecture/` folder; and a link to it from AGENTS.md/CLAUDE.md/README.",
    fix="Add ARCHITECTURE.md (components, data flow, boundaries) and link it from AGENTS.md.",
)
def _(c: Context) -> Result:
    docs = c.glob("ARCHITECTURE.md", "docs/architecture*", "docs/**/architecture*.md") or (
        ["architecture/"] if any(f.startswith("architecture/") for f in c.files) else []
    )
    if not docs:
        return Result(F, "No architecture document found.")
    linkers = [f for f in ("AGENTS.md", "CLAUDE.md", "README.md") if c.exists(f) and re.search(r"architecture", c.read(f), re.I)]
    return Result(P if linkers else F, f"{files_list(docs)}; linked from {files_list(linkers) or 'nothing'}.")


@check(
    id="ctx-judgment-quality",
    category=CAT,
    name="Instructions are accurate and useful",
    level=4,
    tier=Tier.C,
    statement="The instructions are correct, current and sufficient for an agent to deliver a change unaided.",
    verify="Judgment: needs a human review or an LLM evaluation with a rubric. Not auto-scored.",
    fix="Have an agent attempt a representative task using only the instructions; fix what it gets wrong.",
)
def _(c: Context) -> Result:
    return Result(Status.NOT_AUTOMATED, "Requires judgment; supply a reviewed result to score it.")


# =============================================================================================
# Build & environment
# =============================================================================================
CAT = "Build & Environment"


@check(
    id="env-lockfile",
    category=CAT,
    name="Dependencies locked",
    level=1,
    statement="Every package manifest has a committed lockfile next to it.",
    verify="For each package.json / pyproject.toml / go.mod / Cargo.toml / Gemfile, a sibling lockfile is tracked.",
    fix="Commit the lockfile your package manager produces (uv.lock, package-lock.json, go.sum…).",
)
def _(c: Context) -> Result:
    pairs = {
        "package.json": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb"),
        "pyproject.toml": ("uv.lock", "poetry.lock", "pdm.lock", "requirements.txt", "Pipfile.lock"),
        "go.mod": ("go.sum",),
        "Cargo.toml": ("Cargo.lock",),
        "Gemfile": ("Gemfile.lock",),
    }
    fs = set(c.files)
    manifests, missing = [], []
    for f in c.files:
        d, _, base = f.rpartition("/")
        if base not in pairs:
            continue
        # A workspace member is locked by the workspace root's lockfile (npm/pnpm/yarn workspaces, uv workspaces).
        if base == "package.json" and _is_workspace_member(c, f):
            continue
        manifests.append(f)
        if not any((f"{d}/{lock}" if d else lock) in fs or _ancestor_has(c, d, lock) for lock in pairs[base]):
            missing.append(f)
    if not manifests:
        return Result(NA, "No package manifest.")
    return Result(
        F if missing else P,
        f"{len(manifests) - len(missing)}/{len(manifests)} manifests locked" + (f"; unlocked: {files_list(missing)}." if missing else "."),
    )


@check(
    id="env-toolchain-pinned",
    category=CAT,
    name="Toolchain versions pinned",
    level=2,
    statement="Runtime/toolchain versions are pinned in a committed file.",
    verify="A `[tools]` table in mise.toml, or .tool-versions, .python-version, .nvmrc, .node-version, go.mod `go`/`toolchain`, rust-toolchain.",
    fix="Pin languages and package managers (e.g. mise.toml `[tools]` python, node, uv).",
)
def _(c: Context) -> Result:
    hits = c.named(".tool-versions", ".python-version", ".nvmrc", ".node-version", "rust-toolchain", "rust-toolchain.toml", ".sdkmanrc")
    for m in c.named("mise.toml", ".mise.toml"):
        if re.search(r"^\[tools\]", c.read(m), re.M):
            hits.append(m)
    if hits:
        return Result(P, f"Pinned in {files_list(hits)}.")
    return Result(F, "No toolchain pin file; mise.toml has no [tools] table." if c.named("mise.toml") else "No toolchain pin file.")


@check(
    id="env-single-command",
    category=CAT,
    name="Single-command setup",
    level=2,
    statement="One documented command sets up or bootstraps the environment.",
    verify="A Makefile/justfile/Taskfile/mise task named setup|bootstrap|install|init|dev, or a script/ bootstrap file.",
    fix="Add `make setup` (or equivalent) and name it in AGENTS.md.",
)
def _(c: Context) -> Result:
    rx = r"^(setup|bootstrap|install|init|dev|cluster-up)\s*:"
    hits = [(f, ln) for f, ln, _ in c.grep(rx, c.named("Makefile", "justfile", "Taskfile.yml"), re.M)]
    hits += [(f, 0) for f in c.glob("script/bootstrap", "scripts/bootstrap*", "scripts/setup*", "bin/setup")]
    if hits:
        return Result(P, f"{files_list([f'{f}:{ln}' if ln else f for f, ln in hits])}.")
    return Result(F, "No setup/bootstrap target or script.")


@check(
    id="env-env-template",
    category=CAT,
    name="Environment template",
    level=2,
    statement="Every service that reads environment variables ships an example file.",
    verify="A .env.example / .env.sample / .env.template is tracked when code reads env vars.",
    fix="Commit a .env.example listing every variable with a safe placeholder.",
)
def _(c: Context) -> Result:
    ex = c.glob("*.env.example", "**/.env.example", ".env.example", "**/.env.sample", "**/.env.template")
    sources = [f for f in c.glob("*.py", "**/*.py", "**/*.ts", "**/*.js", "**/*.go") if not _is_test_file(f) and not _is_tooling_file(f)]
    # Variables the platform sets (CI, git, the shell) are not configuration a person must provide.
    uses = [
        h
        for h in c.grep(r"os\.environ|os\.getenv|process\.env\.|getenv\(", sources[:4000])
        if not re.search(r"""["'](GITHUB_|CI\b|RUNNER_|PATH\b|HOME\b|PYTHONPATH\b|TMPDIR\b|USER\b|LANG\b|TERM\b)""", h[2])
        and not re.search(r"os\.environ\.copy\(\)", h[2])
    ]
    if not uses:
        return Result(NA, "No code reads environment variables.")
    return Result(P if ex else F, f"{len(uses)} env reads; templates: {files_list(ex) or 'none'}.", "medium")


@check(
    id="env-devcontainer",
    category=CAT,
    name="Reproducible dev container",
    level=3,
    statement="A devcontainer or equivalent reproducible environment is committed.",
    verify=".devcontainer/devcontainer.json, devcontainer.json, or a dev compose file (docker-compose*.dev*, compose.dev*).",
    fix="Add .devcontainer/devcontainer.json mirroring the pinned toolchain.",
)
def _(c: Context) -> Result:
    hits = c.glob(
        ".devcontainer/devcontainer.json",
        ".devcontainer.json",
        ".devcontainer/*/devcontainer.json",
        "docker-compose*.dev*.y*ml",
        "compose.dev*.y*ml",
    )
    return Result(P if hits else F, files_list(hits) or "None found.")


@check(
    id="env-local-secrets-ignored",
    category=CAT,
    name="Local secrets ignored",
    level=1,
    statement="Local secret files (.env, *.pem, *.key) are git-ignored and none is tracked.",
    verify="No tracked file matches .env / .env.* (except examples) / *.pem / *.key / id_rsa*; .gitignore covers .env.",
    fix="Add `.env*` (with `!.env.example`) and key patterns to .gitignore; rotate anything already committed.",
)
def _(c: Context) -> Result:
    bad = [
        f for f in c.files if re.search(r"(^|/)\.env(\.(?!example|sample|template)[^/]+)?$|\.(pem|key|p12|pfx)$|(^|/)id_(rsa|ed25519)", f)
    ]
    gi = c.read(".gitignore") if c.exists(".gitignore") else ""
    if bad:
        return Result(F, f"Tracked secret-looking files: {files_list(bad)}.")
    return Result(
        P if re.search(r"^\s*\.env", gi, re.M) else F,
        ".gitignore covers .env." if re.search(r"^\s*\.env", gi, re.M) else "No tracked secrets, but .gitignore does not cover .env.",
    )


# =============================================================================================
# Testing
# =============================================================================================
CAT = "Testing"


@check(
    id="test-suite-exists",
    category=CAT,
    name="Automated tests exist",
    level=1,
    statement="The repository contains automated tests.",
    verify="Tracked files matching test_*.py, *_test.py, *.test.*, *.spec.*, *_test.go, src/test/**, tests/**.",
    fix="Add a test framework and a first test per module.",
)
def _(c: Context) -> Result:
    t = [
        f for f in c.files if re.search(r"(^|/)(test_[^/]+\.py|[^/]+_test\.(py|go)|[^/]+\.(test|spec)\.[jt]sx?|src/test/.+\.(java|kt))$", f)
    ]
    return Result(P if t else F, f"{len(t)} test file(s)." if t else "No test files.")


@check(
    id="test-runnable",
    category=CAT,
    name="Tests runnable with one command",
    level=2,
    statement="A documented target or script runs the tests.",
    verify="A Makefile/justfile target `test*`, a package.json `test` script, or tox/nox config.",
    fix="Add `make test` (or `npm test`) and name it in AGENTS.md.",
    depends_on=["test-suite-exists"],
    on_unmet="na",
)
def _(c: Context) -> Result:
    hits = [f"{f}:{ln}" for f, ln, _ in c.grep(r"^test[\w-]*\s*:", c.named("Makefile", "justfile"), re.M)]
    hits += [f for f in c.named("package.json") if re.search(r'"test"\s*:', c.read(f))]
    hits += c.named("tox.ini", "noxfile.py")
    return Result(P if hits else F, files_list(hits) or "No test target or script.")


@check(
    id="test-in-ci",
    category=CAT,
    name="CI runs the tests",
    level=2,
    statement="A CI workflow runs a test command.",
    verify="Regex for test commands (pytest, vitest, go test, make test…) in .github/workflows/*.yml.",
    fix="Add a workflow job that runs the test command on every pull request.",
    depends_on=["test-suite-exists"],
    on_unmet="na",
)
def _(c: Context) -> Result:
    hits = _workflows_running(c, TEST_CMD)
    return Result(P if hits else F, f"In {files_list(hits)}." if hits else "No workflow runs tests.")


@check(
    id="test-coverage-in-ci",
    category=CAT,
    name="Coverage measured in CI",
    level=3,
    statement="CI measures test coverage.",
    verify="Coverage flags/tools (--cov, coverage run, c8, --coverage, jacoco, codecov) in workflows; or, when CI runs the tests, "
    "coverage enabled in the test configuration CI uses (pytest addopts --cov, [tool.coverage], .coveragerc, "
    "vitest/jest config `coverage`, Makefile test target with a coverage flag).",
    fix="Collect coverage in the CI test job and publish the report.",
    depends_on=["test-in-ci"],
)
def _(c: Context) -> Result:
    hits = _workflows_running(c, COV_CMD)
    if hits:
        return Result(P, f"In {files_list(hits)}.")
    cfg = [
        f
        for f in c.named("pyproject.toml", "setup.cfg", "pytest.ini", "tox.ini")
        if re.search(r"addopts\s*=.*--cov|^\[tool\.coverage|^\[coverage:", c.read(f), re.M)
    ]
    cfg += c.named(".coveragerc")
    cfg += [f for f in c.files if re.search(r"(^|/)(vitest|vite|jest)\.config\.[cm]?[jt]s$", f) and re.search(r"\bcoverage\s*:", c.read(f))]
    cfg += [f"{f}:{ln}" for f, ln, _ in c.grep(r"^\s+.*(" + COV_CMD + r")", c.named("Makefile", "justfile"))]
    if cfg:
        return Result(P, f"Coverage enabled in the test configuration CI runs: {files_list(cfg)}.", "medium")
    return Result(F, "No coverage tool in any workflow or test configuration.")


@check(
    id="test-e2e",
    category=CAT,
    name="End-to-end tests",
    level=3,
    statement="End-to-end or integration tests exist for user-facing code.",
    verify="Playwright/Cypress config or e2e/ / integration/ test folders.",
    fix="Add a smoke e2e suite for the main user path.",
    kinds={"web-frontend", "service"},
)
def _(c: Context) -> Result:
    hits = c.glob(
        "**/playwright.config.*", "playwright.config.*", "**/cypress.config.*", "**/e2e/**", "**/integration/**", "tests/integration/**"
    )
    return Result(P if hits else F, f"{len(hits)} file(s), e.g. {files_list(hits, 2)}." if hits else "None found.")


# =============================================================================================
# Code quality
# =============================================================================================
CAT = "Code Quality"


@check(
    id="quality-linter",
    category=CAT,
    name="Linter configured",
    level=1,
    statement="Each language present has a linter configured.",
    verify="Python: ruff/flake8/pylint config; JS/TS: eslint/biome config; Go: golangci; per language detected.",
    fix="Configure one linter per language (ruff, eslint/biome, golangci-lint).",
)
def _(c: Context) -> Result:
    langs = {}
    if "python" in c.kinds:
        cfg = c.named("ruff.toml", ".ruff.toml", ".flake8", ".pylintrc", "setup.cfg") + [
            f for f in c.named("pyproject.toml") if re.search(r"\[tool\.(ruff|pylint|flake8)", c.read(f))
        ]
        langs["python"] = cfg
    if "node" in c.kinds:
        langs["js/ts"] = [f for f in c.files if re.search(r"(^|/)(\.eslintrc[^/]*|eslint\.config\.[cm]?[jt]s|biome\.jsonc?)$", f)]
    if "go" in c.kinds:
        langs["go"] = c.glob(".golangci.y*ml", "**/.golangci.y*ml")
    if not langs:
        return Result(NA, "No language with a linter rule.")
    missing = [lang for lang, v in langs.items() if not v]
    ev = "; ".join(f"{lang}: {files_list(v, 2) or 'none'}" for lang, v in langs.items())
    return Result(F if missing else P, ev + ".")


@check(
    id="quality-formatter",
    category=CAT,
    name="Formatter configured",
    level=2,
    statement="Each language present has a formatter configured and checkable.",
    verify="Python: ruff format/black; JS/TS: prettier/biome; Go: gofmt (implicit).",
    fix="Configure a formatter per language and add a `--check` step to CI.",
)
def _(c: Context) -> Result:
    langs = {}
    if "python" in c.kinds:
        langs["python"] = bool(
            [f for f in c.named("pyproject.toml") if re.search(r"\[tool\.(ruff|black)", c.read(f))]
            or c.named("ruff.toml", ".ruff.toml")
            or re.search(r"ruff format|black ", c.workflow_text)
        )
    if "node" in c.kinds:
        langs["js/ts"] = bool([f for f in c.files if re.search(r"(^|/)(\.prettierrc[^/]*|prettier\.config\.[cm]?js|biome\.jsonc?)$", f)])
    if not langs:
        return Result(NA, "No language with a formatter rule.")
    missing = [lang for lang, v in langs.items() if not v]
    return Result(F if missing else P, "; ".join(f"{lang}: {'yes' if v else 'no'}" for lang, v in langs.items()) + ".")


@check(
    id="quality-types",
    category=CAT,
    name="Static types checked",
    level=3,
    statement="Typed languages have a type checker configured.",
    verify="TS: tsconfig.json with `strict`; Python: mypy/pyright config.",
    fix="Enable `strict` in tsconfig; add mypy or pyright for Python.",
)
def _(c: Context) -> Result:
    out, ok = [], True
    if "node" in c.kinds:
        ts = c.named("tsconfig.json")
        strict = [f for f in ts if re.search(r'"strict"\s*:\s*true', c.read(f))]
        out.append(f"ts strict: {files_list(strict, 2) or 'no'}")
        ok &= bool(strict) or not ts
    if "python" in c.kinds:
        py = c.named("mypy.ini", ".mypy.ini", "pyrightconfig.json") + [
            f for f in c.named("pyproject.toml") if re.search(r"\[tool\.(mypy|pyright)", c.read(f))
        ]
        out.append(f"python: {files_list(py, 2) or 'no'}")
        ok &= bool(py)
    if not out:
        return Result(NA, "No typed language detected.")
    return Result(P if ok else F, "; ".join(out) + ".")


@check(
    id="quality-precommit",
    category=CAT,
    name="Pre-commit hooks",
    level=3,
    statement="Fast local checks run before commit.",
    verify=".pre-commit-config.yaml, .husky/, lefthook.yml, or .lefthook.yml.",
    fix="Add pre-commit (lint, format, secret scan) so agent edits fail fast.",
)
def _(c: Context) -> Result:
    hits = c.glob(".pre-commit-config.yaml", ".husky/*", "lefthook.yml", ".lefthook.yml")
    return Result(P if hits else F, files_list(hits) or "None found.")


@check(
    id="quality-editorconfig",
    category=CAT,
    name="EditorConfig",
    level=4,
    statement="An .editorconfig defines indentation and line endings.",
    verify="Root .editorconfig is tracked.",
    fix="Add a root .editorconfig.",
)
def _(c: Context) -> Result:
    return Result(P, "Present.") if c.exists(".editorconfig") else Result(F, "No .editorconfig.")


# =============================================================================================
# CI/CD & merge protection
# =============================================================================================
CAT = "CI/CD"


@check(
    id="ci-exists",
    category=CAT,
    name="CI configured",
    level=1,
    statement="At least one CI workflow runs on pull requests.",
    verify="A .github/workflows file with `pull_request` (or .gitlab-ci.yml / .circleci).",
    fix="Add a workflow triggered on pull_request.",
)
def _(c: Context) -> Result:
    pr = [w for w in c.workflows if re.search(r"\bpull_request(_target)?\b", c.read(w))]
    other = c.glob(".gitlab-ci.yml", ".circleci/config.yml", "Jenkinsfile")
    return Result(P if pr or other else F, f"{len(pr)} PR workflow(s) of {len(c.workflows)}." if (pr or other) else "No PR-triggered CI.")


@check(
    id="ci-pr-only",
    category=CAT,
    name="Changes only through PRs",
    level=1,
    statement="The default branch requires a pull request and blocks force-push and deletion.",
    verify="GitHub rulesets/branch protection on the default branch: pull_request + non_fast_forward + deletion rules.",
    fix="Protect the default branch: require PRs, block force pushes and deletion.",
)
def _(c: Context) -> Result:
    rules = c.branch_rules
    if rules is None:
        return Result(INC, "Branch rules not readable (no gh access or no GitHub remote).", "low")
    types = {r.get("type") for r in rules}
    need = {"pull_request", "non_fast_forward", "deletion"}
    miss = need - types
    return Result(
        F if miss else P,
        f"Rules on `{c.default_branch}`: {sorted(str(t) for t in types)}" + (f"; missing {sorted(miss)}." if miss else "."),
    )


@check(
    id="ci-gate-tests",
    category=CAT,
    name="Tests are a required check",
    level=2,
    statement="A job that runs tests is a required status check on the default branch.",
    verify="A required status-check context (rulesets + protection) is either a job that runs test commands, or an "
    "aggregator job whose `needs` chain (following local reusable workflow calls) reaches one.",
    fix="Mark the test job as a required status check on the default branch, or require an aggregator that needs it.",
    depends_on=["test-in-ci"],
    on_unmet="fail",
)
def _(c: Context) -> Result:
    req = c.required_checks
    if req is None:
        return Result(INC, "Required checks not readable.", "low")
    hit, via = _gates(c, req, TEST_CMD)
    return Result(P if hit else F, f"Required: {req or 'none'}; gated test job(s): {via[:6] or 'none'}.", "medium")


@check(
    id="ci-gate-lint",
    category=CAT,
    name="Lint is a required check",
    level=2,
    statement="A job that runs a linter is a required status check on the default branch.",
    verify="A required status-check context is a job that runs lint commands, or an aggregator job whose `needs` "
    "chain (following local reusable workflow calls) reaches one.",
    fix="Mark the lint job as a required status check on the default branch, or require an aggregator that needs it.",
)
def _(c: Context) -> Result:
    req = c.required_checks
    if req is None:
        return Result(INC, "Required checks not readable.", "low")
    hit, via = _gates(c, req, LINT_CMD)
    return Result(P if hit else F, f"Required: {req or 'none'}; gated lint job(s): {via[:6] or 'none'}.", "medium")


@check(
    id="ci-review-required",
    category=CAT,
    name="Review required",
    level=2,
    statement="Merging requires at least one approving review, and stale approvals are dismissed on push.",
    verify="pull_request rule: required_approving_review_count ≥ 1 and dismiss_stale_reviews_on_push.",
    fix="Require 1+ approval and dismiss stale approvals on new commits.",
)
def _(c: Context) -> Result:
    rules = c.branch_rules
    if rules is None:
        return Result(INC, "Branch rules not readable.", "low")
    prs = [r.get("parameters", {}) for r in rules if r.get("type") == "pull_request"]
    n = max((p.get("required_approving_review_count", 0) for p in prs), default=0)
    stale = any(p.get("dismiss_stale_reviews_on_push") for p in prs)
    return Result(P if n >= 1 and stale else F, f"approvals={n}, dismiss_stale={stale}.")


@check(
    id="ci-actions-pinned",
    category=CAT,
    name="Third-party actions pinned",
    level=2,
    statement="Every `uses:` of an action from another repository is pinned to a full commit SHA.",
    verify="Regex on workflows: `uses: owner/repo@<40-hex>`; local `./` actions and docker:// excluded.",
    fix="Pin each action to a commit SHA (keep the tag as a comment); let Renovate/Dependabot bump them.",
)
def _(c: Context) -> Result:
    uses = c.grep(r"^\s*-?\s*uses:\s*([^\s#]+)", c.workflows)
    ext = [(f, ln, s) for f, ln, s in uses if not re.search(r"uses:\s*(\./|docker://)", s)]
    bad = [f"{f}:{ln}" for f, ln, s in ext if not re.search(r"@[0-9a-f]{40}\b", s)]
    if not ext:
        return Result(NA, "No external actions.")
    return Result(F if bad else P, f"{len(ext) - len(bad)}/{len(ext)} pinned" + (f"; unpinned: {files_list(bad)}." if bad else "."))


@check(
    id="ci-token-permissions",
    category=CAT,
    name="Least-privilege workflow tokens",
    level=3,
    statement="Every workflow declares an explicit `permissions:` block.",
    verify="Each workflow file contains a top-level or job-level `permissions:` key.",
    fix="Add `permissions: contents: read` at the top of each workflow and widen per job only where needed.",
)
def _(c: Context) -> Result:
    if not c.workflows:
        return Result(NA, "No workflows.")
    missing = [w for w in c.workflows if not re.search(r"^\s*permissions:", c.read(w), re.M)]
    return Result(
        F if missing else P,
        f"{len(c.workflows) - len(missing)}/{len(c.workflows)} declare permissions"
        + (f"; missing: {files_list(missing)}." if missing else "."),
    )


@check(
    id="ci-signed-commits",
    category=CAT,
    name="Signed commits required",
    level=4,
    statement="The default branch requires signed commits.",
    verify="`required_signatures` rule on the default branch.",
    fix="Enable 'Require signed commits' on the default branch.",
)
def _(c: Context) -> Result:
    rules = c.branch_rules
    if rules is None:
        return Result(INC, "Branch rules not readable.", "low")
    return Result(P if any(r.get("type") == "required_signatures" for r in rules) else F, "From branch rules.")


# =============================================================================================
# Security
# =============================================================================================
CAT = "Security"


@check(
    id="sec-codeowners",
    category=CAT,
    name="Valid CODEOWNERS",
    level=1,
    statement="A CODEOWNERS file exists where GitHub reads it first, and GitHub reports no errors in it.",
    verify="First of .github/CODEOWNERS, CODEOWNERS, docs/CODEOWNERS; `codeowners/errors` API is empty (presence only if unreadable).",
    fix="Add .github/CODEOWNERS with a catch-all `* @org/team` line.",
)
def _(c: Context) -> Result:
    hit = c.exists_scoped(".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")
    if not hit:
        return Result(F, "No CODEOWNERS file.")
    code, data = c.gh("repos/{repo}/codeowners/errors")
    if code == 200 and isinstance(data, dict):
        errs = data.get("errors", [])
        return Result(F if errs else P, f"`{hit}`; {len(errs)} GitHub error(s).")
    return Result(P, f"`{hit}` (not validated: errors API unreadable).", "medium")


@check(
    id="sec-codeowners-coverage",
    category=CAT,
    name="Every file has an owner",
    level=2,
    statement="Every tracked file, including CI and agent config, is matched by a CODEOWNERS line with an owner.",
    verify="A catch-all `*` line with an owner and no later owner-less line; else match each tracked file.",
    fix="Add a catch-all line, then specific owners for .github/, agent config and sensitive paths.",
    depends_on=["sec-codeowners"],
)
def _(c: Context) -> Result:
    f = c.exists_scoped(".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS") or ""
    lines = [raw.split("#")[0].split() for raw in c.read(f or "").splitlines()]
    lines = [parts for parts in lines if parts]
    idx = max((i for i, parts in enumerate(lines) if parts[0] in ("*", "/**", "**") and len(parts) > 1), default=None)
    if idx is None:
        return Result(F, "No catch-all `*` line with an owner.", "medium")
    ownerless = [parts[0] for parts in lines[idx + 1 :] if len(parts) == 1]
    return Result(
        F if ownerless else P,
        f"Catch-all at line {idx + 1}" + (f"; owner-less after it: {ownerless[:4]}." if ownerless else "; no owner-less line after it."),
    )


@check(
    id="sec-dependency-updates",
    category=CAT,
    name="Automated dependency updates",
    level=2,
    statement="Dependency updates are proposed automatically.",
    verify="renovate.json(5) / .github/renovate.json / .renovaterc / .github/dependabot.yml.",
    fix="Enable Renovate or Dependabot version updates.",
)
def _(c: Context) -> Result:
    hits = c.exists_scoped(
        "renovate.json",
        "renovate.json5",
        ".github/renovate.json",
        ".renovaterc",
        ".renovaterc.json",
        ".github/dependabot.yml",
        ".github/dependabot.yaml",
    )
    return Result(P if hits else F, f"`{hits}`." if hits else "None found.")


@check(
    id="sec-vuln-alerts",
    category=CAT,
    name="Vulnerable dependencies detected",
    level=2,
    statement="Known-vulnerable dependencies are detected automatically.",
    verify="Dependabot alerts API answers 200 (enabled), or an SCA step (osv-scanner, pip-audit, npm audit, trivy fs, snyk) runs in CI.",
    fix="Enable Dependabot alerts, or add an SCA job to CI.",
)
def _(c: Context) -> Result:
    sca = re.search(r"osv-scanner|pip-audit|npm audit|trivy (fs|repo)|snyk|grype|dependency-check", c.workflow_text, re.I)
    if sca:
        return Result(P, f"SCA step in CI: `{sca.group(0)}`.")
    code, data = c.gh("repos/{repo}/dependabot/alerts?per_page=1")
    if code == 200:
        return Result(P, "Dependabot alerts enabled.")
    if code == 403 and isinstance(data, dict) and "disabled" in str(data.get("message", "")).lower():
        return Result(F, "Dependabot alerts disabled and no SCA step in CI.")
    return Result(INC, f"Dependabot alerts not readable (HTTP {code}) and no SCA step in CI.", "low")


@check(
    id="sec-secret-scanning",
    category=CAT,
    name="Secret scanning",
    level=2,
    statement="Secrets are blocked before they land: push protection on, or a secret scanner in pre-commit/CI.",
    verify="Repo security_and_analysis.secret_scanning_push_protection = enabled, or gitleaks/trufflehog/detect-secrets configured.",
    fix="Enable GitHub push protection, or add gitleaks to pre-commit and CI.",
)
def _(c: Context) -> Result:
    tool = re.search(r"gitleaks|trufflehog|detect-secrets|ggshield", c.workflow_text + c.read(".pre-commit-config.yaml"), re.I)
    if tool:
        return Result(P, f"Scanner configured: `{tool.group(0)}`.")
    code, data = c.gh("repos/{repo}")
    if code == 200 and isinstance(data, dict):
        sa = data.get("security_and_analysis") or {}
        pp = (sa.get("secret_scanning_push_protection") or {}).get("status")
        if pp:
            return Result(P if pp == "enabled" else F, f"Push protection: {pp}.")
    return Result(INC, "Push-protection status not readable and no scanner configured.", "low")


@check(
    id="sec-sast",
    category=CAT,
    name="Static security analysis",
    level=3,
    statement="A SAST tool runs on pull requests.",
    verify="CodeQL / semgrep / bandit / gosec / brakeman in workflows, or a CodeQL default setup (code-scanning API).",
    fix="Enable CodeQL default setup or add semgrep to CI.",
)
def _(c: Context) -> Result:
    m = re.search(r"codeql|semgrep|bandit|gosec|brakeman|sonar", c.workflow_text, re.I)
    if m:
        return Result(P, f"`{m.group(0)}` in workflows.")
    code, data = c.gh("repos/{repo}/code-scanning/default-setup")
    if code == 200 and isinstance(data, dict):
        st = data.get("state")
        return Result(P if st == "configured" else F, f"CodeQL default setup: {st}.")
    return Result(
        F if code in (403, 404) and code is not None else INC,
        "No SAST in workflows" + ("" if code else "; code-scanning API not readable."),
        "medium",
    )


@check(
    id="sec-agent-permissions",
    category=CAT,
    name="Agent permission boundaries",
    level=3,
    statement="Committed agent config denies access to secret files or dangerous commands.",
    verify=".claude/settings.json `permissions.deny` (or equivalent agent config) lists at least one secret/command rule.",
    fix="Commit an agent settings file that denies reading .env/keys and destructive commands.",
)
def _(c: Context) -> Result:
    for f in c.glob_scoped(".claude/settings.json", ".cursor/*.json", ".codex/config.*"):
        if re.search(r'"deny"\s*:\s*\[\s*"', c.read(f)):
            return Result(P, f"Deny rules in `{f}`.")
    return Result(F, "No committed deny rules for agents.")


# =============================================================================================
# Observability
# =============================================================================================
CAT = "Observability"


@check(
    id="obs-health",
    category=CAT,
    name="Health endpoint",
    level=2,
    tier=Tier.B,
    statement="Each service exposes a health endpoint.",
    verify="Route patterns /health, /healthz, /livez, /readyz in source, or liveness/readiness probes in manifests.",
    fix="Add /healthz and wire it to the orchestrator probes.",
    kinds={"service"},
)
def _(c: Context) -> Result:
    src = c.glob("**/*.py", "**/*.ts", "**/*.go", "**/*.java", "**/*.kt", "**/*.yaml", "**/*.yml")
    hits = c.grep(r"""['"/](health|healthz|livez|readyz)['"]|livenessProbe|readinessProbe""", src[:6000])
    return Result(
        P if hits else F,
        f"{len(hits)} hit(s), e.g. {files_list([f'{f}:{ln}' for f, ln, _ in hits], 2)}." if hits else "None found.",
        "medium",
    )


@check(
    id="obs-structured-logs",
    category=CAT,
    name="Structured logging",
    level=3,
    tier=Tier.B,
    statement="Services log in a structured format (JSON or equivalent).",
    verify="structlog / python-json-logger / JsonFormatter / pino / winston json / zap / logrus JSON / logstash encoder in source or deps.",
    fix="Configure a JSON log encoder in each service's production profile.",
    kinds={"service"},
)
def _(c: Context) -> Result:
    src = c.glob("**/*.py", "**/*.ts", "**/*.js", "**/*.go", "**/*.java", "**/pyproject.toml", "**/package.json", "**/go.mod", "**/*.xml")
    hits = c.grep(
        r"structlog|python-json-logger|pythonjsonlogger|JsonFormatter|\bpino\b|winston\.format\.json|go\.uber\.org/zap|logrus\.JSONFormatter|logstash-logback-encoder",
        src[:8000],
    )
    return Result(
        P if hits else F, f"{files_list(sorted({f for f, _, _ in hits}))}." if hits else "No structured log encoder found.", "medium"
    )


@check(
    id="obs-tracing",
    category=CAT,
    name="Tracing instrumentation",
    level=3,
    tier=Tier.B,
    statement="Services initialise a tracer (OpenTelemetry, Datadog, …).",
    verify="Tracer *initialisation* in source or startup: opentelemetry sdk/instrumentation, ddtrace-run / ddtrace.patch, dd-trace init — not a bare API dependency.",
    fix="Initialise OpenTelemetry (or your APM) at service start-up.",
    kinds={"service"},
)
def _(c: Context) -> Result:
    src = c.glob("**/*.py", "**/*.ts", "**/*.js", "**/*.go", "**/Dockerfile*", "**/*.sh", "**/*.yaml", "**/*.yml")
    hits = c.grep(
        r"opentelemetry\.(sdk|instrumentation)|from opentelemetry\.sdk|@opentelemetry/(sdk|auto-instrumentations)"
        r"|ddtrace-run|ddtrace\.(patch|auto)|import ddtrace\.auto|dd-trace['\"]\)\.init|dd-trace/init"
        r"|go\.opentelemetry\.io/otel/sdk|OTEL_EXPORTER_OTLP_ENDPOINT",
        src[:8000],
    )
    return Result(
        P if hits else F, f"{files_list(sorted({f for f, _, _ in hits}))}." if hits else "No tracer initialisation found.", "medium"
    )


@check(
    id="obs-error-tracking",
    category=CAT,
    name="Error tracking",
    level=4,
    tier=Tier.B,
    statement="Unhandled errors are reported to an error tracker.",
    verify="Sentry / Rollbar / Bugsnag / Honeybadger SDK init in source.",
    fix="Initialise an error tracker in each service and the frontend.",
    kinds={"service", "web-frontend"},
)
def _(c: Context) -> Result:
    src = c.glob("**/*.py", "**/*.ts", "**/*.tsx", "**/*.js", "**/*.go")
    hits = c.grep(r"sentry_sdk\.init|Sentry\.init|@sentry/|rollbar|bugsnag|honeybadger", src[:8000])
    return Result(P if hits else F, f"{files_list(sorted({f for f, _, _ in hits}))}." if hits else "None found.", "medium")


# =============================================================================================
# Task Discovery & process artifacts
# =============================================================================================
CAT = "Task Discovery"


@check(
    id="task-pr-template",
    category=CAT,
    name="PR template",
    level=2,
    statement="A pull request template guides what a change must state.",
    verify=".github/pull_request_template.md, .github/PULL_REQUEST_TEMPLATE/*, docs/pull_request_template.md.",
    fix="Add a PR template with a checklist (tests, docs, risk).",
)
def _(c: Context) -> Result:
    hits = [f for f in c.scoped_files if re.search(r"(^|/)(\.github|docs)/(pull_request_template\.md|PULL_REQUEST_TEMPLATE/.+)$", f, re.I)]
    return Result(P if hits else F, files_list(hits) or "None found.")


@check(
    id="task-issue-templates",
    category=CAT,
    name="Issue templates",
    level=2,
    statement="Issue templates structure how work is requested.",
    verify=".github/ISSUE_TEMPLATE/* (or DISCUSSION_TEMPLATE counted separately, not as a pass).",
    fix="Add issue templates for bugs and change requests.",
)
def _(c: Context) -> Result:
    hits = c.glob_scoped(".github/ISSUE_TEMPLATE/*")
    disc = c.glob_scoped(".github/DISCUSSION_TEMPLATE/*")
    return Result(P if hits else F, files_list(hits) or f"None (discussion templates: {len(disc)}).")


@check(
    id="task-labels",
    category=CAT,
    name="Labelling system",
    level=3,
    statement="The repository has a labelling system beyond GitHub's defaults.",
    verify="Labels API: at least 5 labels not in GitHub's default set.",
    fix="Define labels for type, area and risk.",
)
def _(c: Context) -> Result:
    code, data = c.gh("repos/{repo}/labels?per_page=100")
    if code != 200 or not isinstance(data, list):
        return Result(INC, "Labels not readable.", "low")
    default = {"bug", "documentation", "duplicate", "enhancement", "good first issue", "help wanted", "invalid", "question", "wontfix"}
    custom = [lab["name"] for lab in data if lab.get("name", "").lower() not in default]
    return Result(P if len(custom) >= 5 else F, f"{len(custom)} custom label(s).")


@check(
    id="task-specs",
    category=CAT,
    name="Specs and plans as files",
    level=3,
    statement="Changes are specified as versioned files (specs, plans, ADRs) agents can read.",
    verify="Folders/files: openspec/, specs/, intents/, docs/adr*, adr/, decisions/, RFC*, *.spec.md, plan.md.",
    fix="Keep a spec or ADR per significant change in the repository.",
)
def _(c: Context) -> Result:
    hits = [
        f
        for f in c.files
        if re.search(r"(^|/)(openspec|specs|intents|adr|adrs|decisions|rfcs?)/|(^|/)(spec|plan)\.md$|(^|/)ADR-\d+", f, re.I)
    ]
    return Result(P if len(hits) >= 3 else F, f"{len(hits)} file(s), e.g. {files_list(hits, 2)}." if hits else "None found.")


@check(
    id="task-learnings",
    category=CAT,
    name="Learnings captured",
    level=4,
    statement="A learnings / gotchas file records what agents and humans learned, and the instructions link it.",
    verify="LEARNINGS.md, lessons*.md, gotchas*.md, docs/learnings/*; linked from AGENTS.md/CLAUDE.md.",
    fix="Start a learnings file and link it from AGENTS.md; append after each incident or review.",
)
def _(c: Context) -> Result:
    hits = [f for f in c.files if re.search(r"(^|/)(learnings?|lessons?[-_ ]learned|lessons|gotchas)(\.md|/)", f, re.I)]
    if not hits:
        return Result(F, "No learnings artifact.")
    linked = any(re.search(re.escape(h.rsplit("/", 1)[-1]), c.read(r)) for h in hits for r in ("AGENTS.md", "CLAUDE.md") if c.exists(r))
    return Result(P if linked else F, f"{files_list(hits)}; linked: {linked}.")


# ------------------------------------------------------------------ helpers
def _workflows_running(c: Context, rx: str) -> list[str]:
    """Workflows whose text, with the recipes of the make targets they call, matches `rx`."""
    return sorted(w for w in c.workflows if re.search(rx, c.expand_make(c.read(w)), re.I))


def _is_tooling_file(path: str) -> bool:
    """Repository tooling (CI helper scripts, hooks) reads the CI environment, not application configuration."""
    return bool(re.search(r"(^|/)\.(github|claude|husky)/", path))


def _is_test_file(path: str) -> bool:
    return bool(
        re.search(r"(^|/)(tests?|__tests__|e2e|spec)/|(^|/)(test_[^/]+\.py|[^/]+_test\.(py|go)|[^/]+\.(test|spec)\.[jt]sx?)$", path)
    )


def _ancestor_has(c: Context, d: str, lockname: str) -> bool:
    """True when a lockfile of that name sits in an ancestor folder (monorepo workspace root)."""
    parts = d.split("/") if d else []
    for i in range(len(parts) - 1, -1, -1):
        anc = "/".join(parts[:i])
        if (f"{anc}/{lockname}" if anc else lockname) in set(c.files):
            return True
    return False


def _is_workspace_member(c: Context, manifest: str) -> bool:
    """package.json under a folder that an ancestor package.json declares as a workspace."""
    d = manifest.rpartition("/")[0]
    parts = d.split("/") if d else []
    for i in range(len(parts)):
        anc = "/".join(parts[:i])
        p = f"{anc}/package.json" if anc else "package.json"
        if p in set(c.files) and re.search(r'"workspaces"\s*:', c.read(p)):
            return True
    return False


def _workflow_jobs(c: Context, wf: str) -> dict[str, dict[str, Any]]:
    """Jobs of one workflow: id -> {name, body, needs, uses}. Coarse YAML-free parse of `jobs:` blocks."""
    text = c.read(wf)
    out = {}
    for m in re.finditer(r"^  ([\w-]+):\s*\n((?:    .*\n|\s*\n)+)", text, re.M):
        jid, body = m.group(1), m.group(2)
        name = re.search(r"^    name:\s*(.+)$", body, re.M)
        uses = re.search(r"^    uses:[ \t]*(\S+)", body, re.M)
        needs: list[str] = []
        nm = re.search(r"^    needs:[ \t]*(.+)$", body, re.M)
        if nm:
            v = nm.group(1).strip()
            needs = re.findall(r"[\w-]+", v) if v.startswith("[") else [v]
        else:
            nb = re.search(r"^    needs:[ \t]*\n((?:      - .*\n)+)", body, re.M)
            if nb:
                needs = re.findall(r"-\s*([\w-]+)", nb.group(1))
        out[jid] = {
            "name": (name.group(1).strip().strip("'\"") if name else jid),
            "body": body,
            "needs": needs,
            "uses": uses.group(1) if uses else None,
        }
    return out


def _runs(c: Context, wf: str, jid: str, rx: str, seen: set[tuple[str, str]]) -> bool:
    """Does job `jid` of `wf` run `rx`, directly or through a local reusable workflow it calls?"""
    key = (wf, jid)
    if key in seen:
        return False
    seen.add(key)
    job = _workflow_jobs(c, wf).get(jid)
    if not job:
        return False
    if job["uses"] and job["uses"].startswith("./"):
        called = job["uses"][2:]
        return any(_runs(c, called, k, rx, seen) for k in _workflow_jobs(c, called))
    return bool(re.search(rx, c.expand_make(job["body"]), re.I))


def _gates(c: Context, required: list[str], rx: str) -> tuple[bool, list[str]]:
    """Required contexts that gate a job running `rx`. Follows aggregator `needs` transitively."""
    wfs = {w: _workflow_jobs(c, w) for w in c.workflows}
    via = []
    for ctx in required:
        matched = False
        for wf, jobs in wfs.items():
            for jid, job in jobs.items():
                if not (_ctx_matches(ctx, job["name"]) or _ctx_matches(ctx, jid)):
                    continue
                # closure over `needs`
                stack, seen = [jid], set()
                while stack and not matched:
                    cur = stack.pop()
                    if (wf, cur) in seen:
                        continue
                    seen.add((wf, cur))
                    if _runs(c, wf, cur, rx, set()):
                        matched = True
                        via.append(cur if cur == jid else f"{ctx} → {cur}")
                        break
                    stack.extend(jobs.get(cur, {}).get("needs", []))
        if matched:
            continue
    return bool(via), via


def _jobs_matching(c: Context, rx: str) -> set[str]:
    """Job ids and `name:` values of workflow jobs whose steps match `rx`. Coarse YAML-free parse."""
    names = set()
    for w in c.workflows:
        text = c.read(w)
        name_m = re.search(r"^name:\s*(.+)$", text, re.M)
        wf_name = name_m.group(1).strip().strip("'\"") if name_m else ""
        for m in re.finditer(r"^  ([\w-]+):\s*\n((?:    .*\n|\s*\n)+)", text, re.M):
            job, body = m.group(1), m.group(2)
            if re.search(rx, body, re.I):
                names.add(job)
                jn = re.search(r"^    name:\s*(.+)$", body, re.M)
                if jn:
                    names.add(jn.group(1).strip().strip("'\""))
                if wf_name:
                    names.add(f"{wf_name} / {job}")
    return names


def _ctx_matches(context: str, job: str) -> bool:
    a, b = context.lower(), job.lower()
    return a == b or a.endswith("/ " + b) or a.endswith("/" + b) or b in a.split(" / ")
