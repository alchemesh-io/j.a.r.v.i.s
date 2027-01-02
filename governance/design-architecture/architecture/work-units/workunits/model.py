"""Work unit domain model and deterministic validator (single source of truth)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from .frontmatter import FrontmatterError, parse_frontmatter


class WorkUnitKind(StrEnum):
    """Canonical work unit kinds — each maps to a dedicated subfolder."""

    PRODUCT = "product"
    LIBRARY = "library"
    SERVICE = "service"
    FEATURE = "feature"
    UI = "ui"
    TECHNOLOGY = "technology"


class WorkUnitStatus(StrEnum):
    """Lifecycle states for a work unit."""

    DRAFT = "draft"
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class RuntimeTier(StrEnum):
    """Execution tier where the work unit runs."""

    EDGE = "edge"
    CONTROL_PLANE = "control-plane"
    BACKEND = "backend"
    CLIENT = "client"


WU_ID_RE = re.compile(r"^WU-(\d{3,})$")
ACTOR_RE = re.compile(r"^([a-z][a-z0-9_-]*:[A-Za-z0-9._-]+|[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)$")
OWNER_RE = re.compile(r"^team:[a-z0-9][a-z0-9-]*$")
RFC3339_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
GOVERNED_ID_RE = re.compile(r"^(AR|DR|ADR|DDR|AREF|DREF)-\d{3,}$")
LOGO_FOLDER = "/governance/design-architecture/architecture/work-units/logos/"
LOGO_EXTENSIONS = (".svg", ".png", ".jpg", ".jpeg", ".webp")


@dataclass(frozen=True)
class WorkUnit:
    """In-memory representation of a validated work unit OKF document."""

    id: str
    kind: WorkUnitKind
    title: str
    description: str
    tags: tuple[str, ...]
    status: WorkUnitStatus
    owner: str
    generated_by: str
    generated_at: str
    repo_path: str
    runtime_tier: RuntimeTier
    logo: str = ""
    parent: str | None = None
    depends_on: tuple[str, ...] = field(default_factory=tuple)
    governed_by: tuple[str, ...] = field(default_factory=tuple)
    core_technology: str | None = None
    secondary_technologies: tuple[str, ...] = field(default_factory=tuple)
    source_path: Path | None = None


def default_work_units_root() -> Path:
    """Return the `architecture/work-units/` directory containing this package."""
    return Path(__file__).resolve().parent.parent


def _as_str_list(raw: object, field_name: str, errors: list[str], rel: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        errors.append(f"{rel}: `{field_name}` must be a list of strings.")
        return ()
    return tuple(raw)


def load_work_units(root: Path | None = None) -> tuple[list[WorkUnit], list[str]]:
    """Discover and parse all work unit Markdown files under `root`."""
    base = (root or default_work_units_root()).resolve()
    units: list[WorkUnit] = []
    errors: list[str] = []

    for kind in WorkUnitKind:
        folder = base / kind.value
        if not folder.is_dir():
            errors.append(f"Missing required kind folder: {kind.value}/")
            continue

        for md_file in sorted(folder.glob("*.md")):
            if md_file.name in {"index.md", "log.md"}:
                continue
            rel = str(md_file.relative_to(base))
            try:
                fm, _ = parse_frontmatter(md_file.read_text(encoding="utf-8"))
            except FrontmatterError as exc:
                errors.append(f"{rel}: {exc}")
                continue
            if not fm:
                errors.append(f"{rel}: missing YAML frontmatter.")
                continue

            file_errors: list[str] = []
            wu_id = fm.get("id")
            if not isinstance(wu_id, str) or not WU_ID_RE.match(wu_id):
                file_errors.append(f"{rel}: invalid or missing `id` (expected WU-NNN).")
            elif not md_file.name.startswith(f"{wu_id}-"):
                file_errors.append(
                    f"{rel}: filename must start with `{wu_id}-` to match frontmatter `id`."
                )

            if fm.get("type") != "WorkUnit":
                file_errors.append(f"{rel}: `type` must be `WorkUnit`.")

            raw_kind = fm.get("kind")
            try:
                parsed_kind = WorkUnitKind(str(raw_kind))
            except ValueError:
                file_errors.append(
                    f"{rel}: invalid `kind` {raw_kind!r}; expected one of {[k.value for k in WorkUnitKind]}."
                )
                parsed_kind = kind
            else:
                if parsed_kind != kind:
                    file_errors.append(
                        f"{rel}: `kind` is `{parsed_kind.value}` but file lives in `{kind.value}/`."
                    )

            title = fm.get("title")
            if not isinstance(title, str) or not title.strip():
                file_errors.append(f"{rel}: missing non-empty `title`.")

            description = fm.get("description")
            if not isinstance(description, str) or not description.strip():
                file_errors.append(f"{rel}: missing non-empty `description`.")

            tags = _as_str_list(fm.get("tags"), "tags", file_errors, rel)
            if not tags:
                file_errors.append(f"{rel}: `tags` must be a non-empty list of strings.")

            raw_status = fm.get("status")
            try:
                parsed_status = WorkUnitStatus(str(raw_status))
            except ValueError:
                file_errors.append(
                    f"{rel}: invalid `status` {raw_status!r}; expected one of {[s.value for s in WorkUnitStatus]}."
                )
                parsed_status = WorkUnitStatus.DRAFT

            owner = fm.get("owner")
            if not isinstance(owner, str) or not OWNER_RE.match(owner):
                file_errors.append(f"{rel}: `owner` must be a single team actor (`team:<slug>`).")

            gen = fm.get("generated")
            gen_by = ""
            gen_at = ""
            if not isinstance(gen, dict):
                file_errors.append(f"{rel}: `generated` must be a mapping `{'{by, at}'}`.")
            else:
                gen_by = str(gen.get("by", ""))
                gen_at = str(gen.get("at", ""))
                if not ACTOR_RE.match(gen_by):
                    file_errors.append(f"{rel}: invalid `generated.by` actor {gen_by!r}.")
                if not RFC3339_RE.match(gen_at):
                    file_errors.append(
                        f"{rel}: `generated.at` must be an RFC 3339 date-time with offset."
                    )

            repo_path = fm.get("repo_path")
            if not isinstance(repo_path, str) or not repo_path.strip():
                file_errors.append(f"{rel}: missing non-empty `repo_path`.")

            raw_tier = fm.get("runtime_tier")
            try:
                parsed_tier = RuntimeTier(str(raw_tier))
            except ValueError:
                file_errors.append(
                    f"{rel}: invalid `runtime_tier` {raw_tier!r}; expected one of {[t.value for t in RuntimeTier]}."
                )
                parsed_tier = RuntimeTier.CONTROL_PLANE

            raw_logo = fm.get("logo")
            logo = ""
            if raw_logo is not None and raw_logo != "":
                if not isinstance(raw_logo, str):
                    file_errors.append(f"{rel}: `logo` must be a string.")
                elif parsed_kind != WorkUnitKind.TECHNOLOGY:
                    file_errors.append(f"{rel}: only `technology` work units may declare a `logo`.")
                elif not raw_logo.startswith(LOGO_FOLDER) or not raw_logo.lower().endswith(
                    LOGO_EXTENSIONS
                ):
                    file_errors.append(
                        f"{rel}: `logo` must be an image under `{LOGO_FOLDER}` "
                        f"({', '.join(LOGO_EXTENSIONS)})."
                    )
                elif not (base / "logos" / raw_logo[len(LOGO_FOLDER) :]).is_file():
                    file_errors.append(f"{rel}: `logo` file `{raw_logo}` does not exist.")
                else:
                    logo = raw_logo

            raw_parent = fm.get("parent")
            parent: str | None = None
            if raw_parent is not None and raw_parent != "":
                if not isinstance(raw_parent, str) or not WU_ID_RE.match(raw_parent):
                    file_errors.append(f"{rel}: invalid `parent` {raw_parent!r} (expected WU-NNN).")
                else:
                    parent = raw_parent

            depends_on = _as_str_list(fm.get("depends_on"), "depends_on", file_errors, rel)
            governed_by = _as_str_list(fm.get("governed_by"), "governed_by", file_errors, rel)
            raw_core_tech = fm.get("core_technology")
            core_technology: str | None = None
            if raw_core_tech is not None and raw_core_tech != "":
                if not isinstance(raw_core_tech, str) or not WU_ID_RE.match(raw_core_tech):
                    file_errors.append(
                        f"{rel}: invalid `core_technology` {raw_core_tech!r} (expected WU-NNN)."
                    )
                else:
                    core_technology = raw_core_tech
            secondary_technologies = _as_str_list(
                fm.get("secondary_technologies"), "secondary_technologies", file_errors, rel
            )

            for dep in depends_on:
                if not WU_ID_RE.match(dep):
                    file_errors.append(f"{rel}: invalid work unit ID in `depends_on`: {dep!r}.")
            for sec in secondary_technologies:
                if not WU_ID_RE.match(sec):
                    file_errors.append(
                        f"{rel}: invalid work unit ID in `secondary_technologies`: {sec!r}."
                    )
            for gov in governed_by:
                if not GOVERNED_ID_RE.match(gov):
                    file_errors.append(f"{rel}: invalid record ID in `governed_by`: {gov!r}.")

            if file_errors:
                errors.extend(file_errors)
                continue

            units.append(
                WorkUnit(
                    id=str(wu_id),
                    kind=parsed_kind,
                    title=str(title),
                    description=str(description),
                    tags=tags,
                    status=parsed_status,
                    owner=str(owner),
                    generated_by=gen_by,
                    generated_at=gen_at,
                    repo_path=str(repo_path),
                    runtime_tier=parsed_tier,
                    logo=logo,
                    parent=parent,
                    depends_on=depends_on,
                    governed_by=governed_by,
                    core_technology=core_technology,
                    secondary_technologies=secondary_technologies,
                    source_path=md_file,
                )
            )

    # Reject stray non-reserved .md files directly under work-units/ and unexpected subdirs
    allowed_dirs = {k.value for k in WorkUnitKind} | {"workunits", "tests", "logos", "__pycache__"}
    for child in sorted(base.iterdir()):
        if child.name.startswith("."):
            continue
        if child.is_dir() and child.name not in allowed_dirs:
            errors.append(
                f"Unexpected subdirectory `{child.name}/` under work-units/; "
                f"add it to WorkUnitKind in workunits/model.py or remove it."
            )
        elif child.is_file() and child.suffix == ".md" and child.name not in {"index.md", "log.md"}:
            errors.append(
                f"Stray Markdown file `{child.name}` directly under work-units/; "
                f"place WorkUnit files inside a kind folder ({[k.value for k in WorkUnitKind]})."
            )

    for kind in WorkUnitKind:
        folder = base / kind.value
        if folder.is_dir():
            for sub in sorted(folder.iterdir()):
                if sub.is_dir() and not sub.name.startswith("."):
                    errors.append(
                        f"Unexpected nested subdirectory `{kind.value}/{sub.name}/` inside work-units/."
                    )

    return units, errors


def _detect_cycles(units_by_id: dict[str, WorkUnit]) -> list[str]:
    errors: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(uid: str, path: list[str]) -> None:
        visiting.add(uid)
        for dep in units_by_id[uid].depends_on:
            if dep not in units_by_id:
                continue
            if dep in visiting:
                cycle = " -> ".join([*path[path.index(dep) :], dep])
                errors.append(f"Cyclic dependency detected: {cycle}")
            elif dep not in visited:
                dfs(dep, [*path, dep])
        visiting.remove(uid)
        visited.add(uid)

    for uid in sorted(units_by_id):
        if uid not in visited:
            dfs(uid, [uid])
    return errors


def _find_non_edge_reachable(start_id: str, units_by_id: dict[str, WorkUnit]) -> list[list[str]]:
    """Return dependency paths from `start_id` to any reachable non-edge work unit."""
    violations: list[list[str]] = []
    visited: set[str] = {start_id}
    queue: list[list[str]] = [[start_id]]
    while queue:
        path = queue.pop(0)
        current = units_by_id[path[-1]]
        for dep in current.depends_on:
            if dep not in units_by_id or dep in visited:
                continue
            visited.add(dep)
            next_path = [*path, dep]
            if units_by_id[dep].runtime_tier != RuntimeTier.EDGE:
                violations.append(next_path)
            else:
                queue.append(next_path)
    return violations


def validate_work_units(
    root: Path | None = None,
    known_governance_ids: Iterable[str] | None = None,
) -> list[str]:
    """Validate all work units under `root` and return a list of error strings."""
    units, errors = load_work_units(root)

    # Check ID uniqueness (by integer number), canonical formatting, and contiguous sequence starting at WU-001
    by_id: dict[str, WorkUnit] = {}
    by_num: dict[int, list[str]] = {}
    for unit in units:
        if unit.id in by_id:
            errors.append(f"Duplicate work unit ID: {unit.id}")
        else:
            by_id[unit.id] = unit
        match = WU_ID_RE.match(unit.id)
        if match:
            num = int(match.group(1))
            canonical = f"WU-{num:03d}"
            if unit.id != canonical:
                errors.append(f"{unit.id}: non-canonical zero-padding; expected `{canonical}`.")
            by_num.setdefault(num, []).append(unit.id)

    for num, ids in sorted(by_num.items()):
        if len(ids) > 1:
            errors.append(f"Duplicate numeric work unit ID #{num}: {ids}.")

    if by_num:
        unique_sorted = sorted(by_num.keys())
        expected = list(range(1, len(unique_sorted) + 1))
        if unique_sorted != expected:
            errors.append(
                f"Work unit ID sequence has gaps or does not start at WU-001: found {unique_sorted}."
            )

    # Validate containment hierarchy, bridge/robot/service runtime tier, depends_on resolution, and edge-tier isolation
    for unit in units:
        parent_unit: WorkUnit | None = None
        if unit.parent is not None:
            if unit.parent == unit.id:
                errors.append(f"{unit.id}: cannot declare itself as `parent`.")
            elif unit.parent not in by_id:
                errors.append(f"{unit.id}: unresolved `parent` target `{unit.parent}`.")
            else:
                parent_unit = by_id[unit.parent]

        if unit.kind == WorkUnitKind.PRODUCT and parent_unit is not None:
            errors.append(f"{unit.id}: `product` work unit must not declare a `parent`.")
        elif unit.kind == WorkUnitKind.SERVICE:
            if parent_unit is not None and parent_unit.kind != WorkUnitKind.PRODUCT:
                errors.append(
                    f"{unit.id}: `service` work unit parent `{parent_unit.id}` must be kind "
                    f"`product`, found `{parent_unit.kind.value}`."
                )
        elif unit.kind == WorkUnitKind.FEATURE:
            if unit.parent is None:
                errors.append(f"{unit.id}: `feature` work unit must declare a parent `service`.")
            elif parent_unit is not None:
                if parent_unit.kind != WorkUnitKind.SERVICE:
                    errors.append(
                        f"{unit.id}: `feature` work unit parent `{parent_unit.id}` must be kind "
                        f"`service`, found `{parent_unit.kind.value}`."
                    )
                elif unit.runtime_tier != parent_unit.runtime_tier:
                    errors.append(
                        f"{unit.id}: `feature` work unit must inherit `runtime_tier: "
                        f"{parent_unit.runtime_tier.value}` from parent `{parent_unit.id}`, "
                        f"found `{unit.runtime_tier.value}`."
                    )
        elif (
            unit.kind == WorkUnitKind.UI
            and parent_unit is not None
            and parent_unit.kind != WorkUnitKind.PRODUCT
        ):
            errors.append(
                f"{unit.id}: `ui` work unit parent `{parent_unit.id}` must be kind `product`, "
                f"found `{parent_unit.kind.value}`."
            )

        for dep in unit.depends_on:
            if dep == unit.id:
                errors.append(f"{unit.id}: cannot depend on itself.")
            elif dep not in by_id:
                errors.append(f"{unit.id}: unresolved `depends_on` target `{dep}`.")

        if unit.core_technology is not None:
            if unit.core_technology not in by_id:
                errors.append(
                    f"{unit.id}: unresolved `core_technology` target `{unit.core_technology}`."
                )
            elif by_id[unit.core_technology].kind != WorkUnitKind.TECHNOLOGY:
                errors.append(
                    f"{unit.id}: `core_technology` `{unit.core_technology}` must be kind "
                    f"`technology`, found `{by_id[unit.core_technology].kind.value}`."
                )
        for sec in unit.secondary_technologies:
            if sec not in by_id:
                errors.append(f"{unit.id}: unresolved `secondary_technologies` target `{sec}`.")
            elif by_id[sec].kind != WorkUnitKind.TECHNOLOGY:
                errors.append(
                    f"{unit.id}: `secondary_technologies` `{sec}` must be kind "
                    f"`technology`, found `{by_id[sec].kind.value}`."
                )
            if unit.core_technology is not None and sec == unit.core_technology:
                errors.append(
                    f"{unit.id}: `secondary_technologies` must not duplicate `core_technology` "
                    f"`{sec}`."
                )

        if unit.runtime_tier == RuntimeTier.EDGE:
            for bad_path in _find_non_edge_reachable(unit.id, by_id):
                target = by_id[bad_path[-1]]
                errors.append(
                    f"{unit.id}: edge work unit must not depend on non-edge unit "
                    f"`{target.id}` ({target.runtime_tier.value}) via {' -> '.join(bad_path)}."
                )

    errors.extend(_detect_cycles(by_id))

    if known_governance_ids is not None:
        known = set(known_governance_ids)
        for unit in units:
            for gov in unit.governed_by:
                if gov not in known:
                    errors.append(f"{unit.id}: unresolved `governed_by` record `{gov}`.")

    return errors
