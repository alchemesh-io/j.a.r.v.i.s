---
name: python-development
description: Python development best practices. Use when writing, modifying, or reviewing any Python code (classes, models, modules, scripts, tests), when designing object-oriented Python, or when auditing a pull request or diff for Python quality. Enforces Pydantic models, a strict method-vs-function split, typing, and common Python conventions.
---

# Python Development Best Practices

Apply these rules when writing Python. In **review mode** (auditing a diff or PR), use the output format in the Workflow section (MUST ≈ `Important`, SHOULD ≈ `Nit` in REVIEW.md vocabulary; cap SHOULD findings at 5 per review when the repo's REVIEW.md says so, flagging the whole class once). Detailed examples live in [references/rules.md](references/rules.md); read it when a rule is unclear.

Severity: **MUST** = block the change. **SHOULD** = flag, fix unless justified in a comment.

## Core rules

### PY-1 (MUST) Model objects with Pydantic
- Every class that carries data (config, messages, orders, state, DTOs, results, API payloads) is a `pydantic.BaseModel` — not a plain class with `__init__`, not a bare `dict`/`tuple`, not a `dataclass`/`NamedTuple`/`TypedDict`.
- Prefer immutability: `model_config = ConfigDict(frozen=True, extra="forbid")`. Mutable models need a reason.
- Validate at the edge with `Field(...)` constraints, `field_validator`, `model_validator`; never re-validate downstream.
- Use `model_validate` / `model_dump` / `model_copy(update=...)` for conversion and evolution; no hand-written `to_dict`/`from_dict`.
- Use `Enum`/`Literal` and discriminated unions instead of string flags.
- Behavioural (non-data) classes — services, adapters, port wrappers, `Protocol` implementations owning a resource (sockets, hardware, threads) — may be plain classes, but their configuration is a `BaseModel`, and they stay thin (PY-2). Mutable simulation/domain state inside a fake is still data: put it in a model.
- Exemptions (no justification comment needed): `Protocol`/ABC contracts, exceptions, test doubles (fakes/stubs in `tests/` may be plain classes, but must still delegate logic to functions), and tiny geometric tuple aliases (e.g. `Point = tuple[float, float]`) in numeric hot paths. If the repo does not yet depend on pydantic, flag it once as a dependency to add rather than flagging every class.
- `argparse.Namespace`/query-dicts used as configuration should be validated into a model right after parsing.
- Pydantic `BaseSettings` (pydantic-settings) for environment configuration; no scattered `os.environ`.

### PY-2 (MUST) Methods access the instance; logic lives in functions
A **method** exists only to access or mutate `self` state. All other logic is a **module-level pure function** that takes data in and returns data out.
- **MUST**: no branching/computation over data inside a method beyond trivial glue. **SHOULD**: bodies stay short (≤ ~10 lines). A resource-safety loop (`try/finally`, I/O loop) calling functions for each decision is glue, not logic.
- Framework callbacks with a fixed signature (`do_GET`, `setUp`, `__enter__`, hooks) are exempt from the length limit, but should still delegate routing/decisions to functions.
- A method that only forwards all its work to one function is fine (that *is* the glue pattern); a method whose body is pure logic with 0–1 trivial `self` reads should be a function.
- "Trivial glue" = no loops and at most one conditional.
- Business logic, computations, parsing, formatting, decisions, algorithms → functions taking explicit arguments (models or primitives), not `self`.
- A function never receives `self` or a whole object just to read one or two fields: pass those fields.
- Why: functions are trivially unit-testable, composable, and overriding behaviour means swapping a function (pass it as a parameter / field / `Callable`), not subclassing.
- Therefore: **avoid inheritance for behaviour reuse**. Prefer composition and injected callables/`Protocol`s. Subclassing is allowed for `BaseModel` schema extension, `Protocol`/ABC contracts, and `Exception`s only.
- Do not use `@staticmethod` — make it a module function. `@classmethod` only as alternate constructors (`from_...`). `@property`/`computed_field` only for trivial derived values (no I/O, no heavy compute).
- Methods must not hide side effects: separate I/O methods from pure functions.

```python
# BAD: logic in method, override means subclassing
class Planner(BaseModel):
    speed: float

    def plan(self, dist: float) -> float:
        return dist / self.speed * 1.1


# GOOD: method only reads self; logic is a swappable function
def travel_time(distance: float, speed: float, margin: float = 1.1) -> float:
    return distance / speed * margin


class Planner(BaseModel):
    speed: float
    margin: float = 1.1

    def plan(self, distance: float) -> float:  # glue: reads self, delegates
        return travel_time(distance, self.speed, self.margin)
```

## Consensual best practices

- **PY-3 (MUST) Type everything**: full annotations on all signatures, `from __future__ import annotations`, modern syntax (`list[str]`, `X | None`), no unjustified `Any`, strict type-checker clean (mypy/pyright).
- **PY-4 (MUST) No mutable default arguments**; use `Field(default_factory=...)` or `None`.
- **PY-5 (MUST) Specific exceptions**: never bare `except:` or silent `except Exception: pass`; domain failures get a domain exception (builtin `ValueError`/`TypeError` is fine for plain argument validation; `parser.error` for argparse); chain with `raise ... from err` (`from None` only when hiding the cause is deliberate and commented); no `assert` for runtime validation.
- **PY-6 (MUST) No secrets, `eval`/`exec`, `shell=True`, or unsafe `pickle`/`yaml.load`** on untrusted input.
- **PY-7 (SHOULD) Dependency injection over globals**: no module-level mutable state or hidden singletons; pass collaborators (ideally as functions/`Protocol`s) explicitly.
- **PY-8 (SHOULD) Small focused units**: functions ≤ ~30 lines, one level of abstraction, ≤ ~5 parameters (group into a model beyond that), early returns over deep nesting.
- **PY-9 (SHOULD) Pythonic idioms**: `pathlib` not `os.path`, f-strings, context managers for resources, comprehensions/generators, `enumerate`/`zip`, `logging` (lazy `%s` args) not `print` in library code (`print` is fine in CLI `main`), `if __name__ == "__main__":` guard for scripts.
- **PY-10 (SHOULD) Docstrings and names**: public modules/classes/functions get a one-line-plus docstring explaining *why/contract*; names are descriptive `snake_case`/`PascalCase`; no unexplained magic numbers (name constants or make them `Field` defaults).
- **PY-11 (SHOULD) Tests**: use the repo's test framework (pytest by default; do not flag a repo that standardises on unittest), one behaviour per test, pure functions tested directly without mocks; fakes over mocks for ports; new behaviour is covered.
- **PY-12 (SHOULD) Tooling**: code passes the project's formatter/linter (ruff) with no new suppressions; imports at top, no wildcard imports, no circular imports.
- **PY-13 (SHOULD) No import-path hacks**: no `sys.path.insert` + `# noqa: E402`; configure packaging or pytest `pythonpath`. No duplicated registries/constants across modules (DRY: define once, import).
- **PY-14 (SHOULD) Numeric/untrusted input**: validate ranges, reject NaN/inf (`Field(allow_inf_nan=False)`), escape user data in HTML/SVG, set timeouts on network calls.

## Workflow

1. **Write mode**: before coding, decide which data shapes are models (PY-1) and which logic are functions (PY-2); then implement. Run the repo's lint/type/test commands.
2. **Review mode**: obtain the diff (`gh pr diff <n>`, or `git diff <base>...HEAD` locally), scan changed `.py` files only (tests get the same rules, with the test-double exemption), and output a table `RULE | severity | file:new-file-line | problem | fix` sorted MUST first, then a verdict (`PASS` / `CHANGES REQUESTED`) and counts. Cite new-file line numbers; do not report pre-existing code outside the diff unless asked. Do not edit protected paths (e.g. CODEOWNERS-guarded acceptance tests) — only comment.
3. Never weaken a rule silently; if an exception is justified, require a code comment `# python-development: allow PY-N because ...`.
