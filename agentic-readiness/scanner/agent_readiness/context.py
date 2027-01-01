"""Read-only view of the repository under scan: tracked files, file contents, git history, GitHub API.

Every probe is cached and never writes. GitHub calls go through the `gh` CLI when it is available and
authenticated; otherwise they return None so the check can record INCONCLUSIVE instead of guessing.
"""

from __future__ import annotations

import ast
import fnmatch
import json
import os
import posixpath
import re
import shutil
import subprocess
from functools import cached_property
from pathlib import Path
from typing import Any

VENDORED = re.compile(r"(^|/)(node_modules|\.venv|venv|vendor|dist|build|_site|\.git|\.claude/worktrees|site-packages|__pycache__)(/|$)")


class Context:
    def __init__(self, root: Path, use_github: bool = True):
        self.root = root.resolve()
        self.use_github = use_github and shutil.which("gh") is not None
        self._text: dict[str, str] = {}
        self._api: dict[str, tuple[int | None, object]] = {}

    # ------------------------------------------------------------------ scope
    @cached_property
    def repo_root(self) -> Path:
        """Top of the git repository containing `root`. Equal to `root` when scanning a whole repository."""
        top = self.git("rev-parse", "--show-toplevel").strip()
        return Path(top).resolve() if top else self.root

    @cached_property
    def prefix(self) -> str:
        """Path of the scanned project inside the repository ('' for the whole repository)."""
        rel = self.root.relative_to(self.repo_root).as_posix()
        return "" if rel == "." else rel

    @cached_property
    def repo_files(self) -> list[str]:
        """Every tracked file of the repository, relative to the repository root."""
        if not self.prefix:
            return self.files
        out = self.git("ls-files", "-z", cwd=self.repo_root)
        return sorted(p for p in out.split("\0") if p and not VENDORED.search(p))

    @cached_property
    def scoped_files(self) -> list[str]:
        """Project files plus repository-level files: what governs the project (templates, CODEOWNERS, agent config)."""
        return sorted(set(self.files) | set(self.repo_files))

    def exists_scoped(self, *paths: str) -> str | None:
        """First of `paths` tracked in the project, else at the repository root (monorepo-wide governance)."""
        fs, rf = set(self.files), set(self.repo_files)
        return next((p for p in paths if p in fs), None) or next((p for p in paths if p in rf), None)

    def glob_scoped(self, *patterns: str) -> list[str]:
        return [f for f in self.scoped_files if any(fnmatch.fnmatchcase(f, p) for p in patterns)]

    # ------------------------------------------------------------------ files
    @cached_property
    def files(self) -> list[str]:
        """Tracked files (git ls-files), vendored folders excluded. Falls back to a walk outside git."""
        try:
            out = subprocess.run(["git", "-C", str(self.root), "ls-files", "-z"], capture_output=True, check=True).stdout
            paths = [p for p in out.decode().split("\0") if p]
        except (subprocess.CalledProcessError, FileNotFoundError):
            paths = [str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()]
        return sorted(p for p in paths if not VENDORED.search(p))

    def exists(self, *paths: str) -> str | None:
        """First of `paths` that is tracked, exact match (case-sensitive, like Linux and GitHub)."""
        fs = set(self.files)
        return next((p for p in paths if p in fs), None)

    def glob(self, *patterns: str) -> list[str]:
        return [f for f in self.files if any(fnmatch.fnmatchcase(f, p) for p in patterns)]

    def named(self, *names: str) -> list[str]:
        """Tracked files whose basename is one of `names`, at any depth."""
        ns = set(names)
        return [f for f in self.files if f.rsplit("/", 1)[-1] in ns]

    def read(self, path: str, limit: int = 2_000_000) -> str:
        """Content of a tracked file: the project's own copy first, else the repository-level one."""
        if path not in self._text:
            base = self.root if path in set(self.files) or path not in set(self.repo_files) else self.repo_root
            try:
                self._text[path] = (base / path).read_text(errors="replace")[:limit]
            except OSError:
                self._text[path] = ""
        return self._text[path]

    def grep(self, regex: str, files: list[str], flags: int = re.I) -> list[tuple[str, int, str]]:
        rx = re.compile(regex, flags)
        hits = []
        for f in files:
            for i, line in enumerate(self.read(f).splitlines(), 1):
                if rx.search(line):
                    hits.append((f, i, line.strip()[:160]))
        return hits

    @cached_property
    def workflows(self) -> list[str]:
        """CI workflows that cover the project. For a whole repository: all of them. For a project inside a repository:
        the repository's workflows that mention the project path (path filter, working directory, command)."""
        found = [
            f
            for f in self.repo_files
            if fnmatch.fnmatchcase(f, ".github/workflows/*.yml") or fnmatch.fnmatchcase(f, ".github/workflows/*.yaml")
        ]
        if not self.prefix:
            return found
        scoped = [w for w in found if self.prefix in self.read(w)]
        # A central workflow that calls a scoped one (`uses: ./.github/workflows/x.yml`) covers the project too.
        changed = True
        while changed:
            changed = False
            for w in found:
                if w in scoped:
                    continue
                if any(f"uses: ./{s}" in self.read(w) for s in scoped):
                    scoped.append(w)
                    changed = True
        return sorted(scoped)

    @cached_property
    def workflow_text(self) -> str:
        """Workflow files plus the recipes of the make targets they invoke (CI usually calls `make <target>`)."""
        return self.expand_make("\n".join(self.read(w) for w in self.workflows))

    # ------------------------------------------------------------------ make targets
    @cached_property
    def make_recipes(self) -> dict[str, str]:
        """target -> its recipe lines and prerequisite names, from every tracked Makefile (first definition wins)."""
        recipes: dict[str, str] = {}
        for mk in self.named("Makefile", "makefile", "GNUmakefile"):
            current: list[str] = []
            for line in self.read(mk).splitlines():
                head = re.match(r"^([A-Za-z0-9_.-]+(?:[ \t]+[A-Za-z0-9_.-]+)*)\s*:(?!=)\s*(.*)$", line)
                if head and not line.startswith(("\t", " ", "#")):
                    current = head.group(1).split()
                    for target in current:
                        recipes[target] = recipes.get(target, "") + head.group(2).split("##")[0] + "\n"
                elif current and line.startswith("\t"):
                    runner = re.search(r"\bpython3?\s+(\S+\.py)\s+\$@", line)
                    for target in current:
                        recipes[target] += line.strip() + "\n"
                        if runner:
                            # make runs a recipe from its Makefile's directory, and so is the path relative.
                            path = posixpath.normpath(posixpath.join(posixpath.dirname(mk), runner.group(1)))
                            recipes[target] += self.runner_commands(path, target)
                elif line.strip() and not line.startswith(("\t", "#")):
                    current = []
        return recipes

    def runner_commands(self, path: str, task: str) -> str:
        """What the Python task runner `path` runs for `task`: the literal words of each `_run`/`_tool` call in that
        function and in the module functions it names, one command per line."""
        try:
            tree = ast.parse(self.read(path))
        except SyntaxError:
            return ""
        functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        commands, seen, todo = "", set(), [task]
        while todo:
            name = todo.pop(0)
            if name in seen or name not in functions:
                continue
            seen.add(name)
            for node in ast.walk(functions[name]):
                if isinstance(node, ast.Name) and node.id in functions:
                    todo.append(node.id)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_run", "_tool"):
                    words = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                    commands += " ".join(words) + "\n" if words else ""
        return commands

    def expand_make(self, text: str, _depth: int = 0) -> str:
        """`text` followed by the recipes of every `make <target>` it mentions, followed transitively (depth-limited)."""
        if _depth > 4 or not self.make_recipes:
            return text
        extra: list[str] = []
        for target in dict.fromkeys(re.findall(r"\bmake\s+(?:-\S+\s+)*([A-Za-z0-9_.-]+)", text)):
            recipe = self.make_recipes.get(target)
            if recipe:
                prereqs = recipe.splitlines()[0].split() if recipe.splitlines() else []
                refs = "\n".join(f"make {p}" for p in prereqs if p in self.make_recipes)
                extra.append(self.expand_make(recipe + refs, _depth + 1))
        return text + ("\n" + "\n".join(extra) if extra else "")

    # ------------------------------------------------------------------ git
    def git(self, *args: str, cwd: Path | None = None) -> str:
        try:
            return subprocess.run(["git", "-C", str(cwd or self.root), *args], capture_output=True, text=True, check=True).stdout
        except (subprocess.CalledProcessError, FileNotFoundError):
            return ""

    @cached_property
    def head(self) -> str:
        return self.git("rev-parse", "--short", "HEAD").strip()

    @cached_property
    def repo_slug(self) -> str | None:
        url = self.git("remote", "get-url", "origin").strip()
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
        if m:
            return m.group(1)
        # CI checkouts may have no `origin` remote; GitHub Actions names the repository in the environment.
        env_slug = os.environ.get("GITHUB_REPOSITORY", "")
        return env_slug if re.fullmatch(r"[\w.-]+/[\w.-]+", env_slug) else None

    def last_commit_days(self, *paths: str) -> int | None:
        out = self.git("log", "-1", "--format=%ct", "--", *paths).strip()
        if not out:
            return None
        now = int(self.git("log", "-1", "--format=%ct").strip() or out)
        return max(0, (now - int(out)) // 86400)

    # ------------------------------------------------------------------ github
    def gh(self, endpoint: str) -> tuple[int | None, object]:
        """(http_status, json) for a GET on the GitHub API, or (None, None) when gh is unusable. Cached per endpoint."""
        if endpoint not in self._api:
            self._api[endpoint] = self._gh_get(endpoint)
        return self._api[endpoint]

    def _gh_get(self, endpoint: str) -> tuple[int | None, object]:
        if not self.use_github or not self.repo_slug:
            return None, None
        ep = endpoint.replace("{repo}", self.repo_slug)
        r = subprocess.run(["gh", "api", "-i", ep], capture_output=True, text=True)
        head, _, body = r.stdout.partition("\r\n\r\n")
        if not body:
            head, _, body = r.stdout.partition("\n\n")
        m = re.match(r"HTTP/\S+ (\d+)", head)
        code = int(m.group(1)) if m else None
        try:
            data = json.loads(body) if body.strip() else None
        except json.JSONDecodeError:
            data = None
        return code, data

    @cached_property
    def default_branch(self) -> str:
        code, data = self.gh("repos/{repo}")
        if code == 200 and isinstance(data, dict):
            return str(data.get("default_branch", "main"))
        return "main"

    @cached_property
    def branch_rules(self) -> list[dict[str, Any]] | None:
        code, data = self.gh(f"repos/{{repo}}/rules/branches/{self.default_branch}")
        return data if code == 200 and isinstance(data, list) else None

    @cached_property
    def rules_plan_limited(self) -> bool:
        """True when GitHub refuses the rules API because of the repository's plan (private repository on Free)."""
        code, data = self.gh(f"repos/{{repo}}/rules/branches/{self.default_branch}")
        if code != 403 or not isinstance(data, dict):
            return False
        message = str(data.get("message", "")).lower()
        return "upgrade to github" in message or "make this repository public" in message

    def latest_run(self, workflow_path: str) -> tuple[str | None, str | None]:
        """(conclusion, finished-at) of the latest completed run of a workflow on the default branch."""
        name = workflow_path.rsplit("/", 1)[-1]
        code, data = self.gh(f"repos/{{repo}}/actions/workflows/{name}/runs?branch={self.default_branch}&status=completed&per_page=1")
        if code != 200 or not isinstance(data, dict):
            return None, None
        runs = data.get("workflow_runs") or []
        if not runs:
            return None, None
        return str(runs[0].get("conclusion")), str(runs[0].get("updated_at"))

    @cached_property
    def required_checks(self) -> list[str] | None:
        """Required status-check contexts on the default branch, from rulesets and classic protection."""
        found: list[str] = []
        known = False
        if self.branch_rules is not None:
            known = True
            for r in self.branch_rules:
                if r.get("type") == "required_status_checks":
                    found += [c.get("context", "") for c in r.get("parameters", {}).get("required_status_checks", [])]
        code, data = self.gh(f"repos/{{repo}}/branches/{self.default_branch}/protection/required_status_checks")
        if code == 200 and isinstance(data, dict):
            known = True
            found += list(data.get("contexts", [])) + [c.get("context", "") for c in data.get("checks", [])]
        return sorted(set(found)) if known else None

    # ------------------------------------------------------------------ kinds
    def _runs_a_server(self) -> bool:
        """A deployable service: it listens on a port or builds an image that runs a long-lived process.

        A Dockerfile alone is not enough (`FROM scratch` packaging of documents is not a service), and neither is a
        file called main.py. Look for a web framework or server socket, or a Dockerfile with CMD/ENTRYPOINT/EXPOSE.
        """
        sources = [f for f in self.files if f.endswith((".py", ".ts", ".js", ".go", ".java", ".kt", ".rb"))]
        serving = re.compile(
            r"^\s*(?:from|import)\s+(?:fastapi|flask|django|aiohttp|starlette|uvicorn|http\.server|socketserver)\b"
            r"|^\s*(?:const|let|var)\s+\w+\s*=\s*(?:require\(['\"]express['\"]\)|express\(\))"
            r"|^\s*http\.ListenAndServe\(|^\s*@SpringBootApplication\b",
            re.M,
        )
        if any(serving.search(self.read(f)) for f in sources[:2000]):
            return True
        for f in (n for n in self.files if n.rsplit("/", 1)[-1].startswith("Dockerfile")):
            body = self.read(f)
            if re.search(r"^\s*(CMD|ENTRYPOINT|EXPOSE)\b", body, re.M) and not re.search(r"^\s*FROM\s+scratch\b", body, re.M | re.I):
                return True
        return False

    @cached_property
    def kinds(self) -> set[str]:
        """Repository kinds inferred from tracked files. Drives check relevance."""
        k = {"general"}
        names = {f.rsplit("/", 1)[-1] for f in self.files}
        if names & {"pyproject.toml", "setup.py", "requirements.txt", "Pipfile"}:
            k.add("python")
        if "package.json" in names:
            k.add("node")
        if names & {"go.mod"}:
            k.add("go")
        if names & {"pom.xml", "build.gradle", "build.gradle.kts"}:
            k.add("jvm")
        if any(f.endswith((".tsx", ".jsx", ".vue", ".svelte")) for f in self.files):
            k.add("web-frontend")
        if any(f.endswith(".tf") for f in self.files) or "Chart.yaml" in names:
            k.add("infrastructure")
        if self._runs_a_server():
            k.add("service")
        return k
