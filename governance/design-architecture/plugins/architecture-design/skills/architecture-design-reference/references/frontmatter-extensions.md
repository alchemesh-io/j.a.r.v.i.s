# Front-Matter Extension Rules (OKF v0.3)

`governance/design-architecture/` is an Open Knowledge Format (OKF) **v0.3** bundle (see `references/okf.md`). In addition to OKF v0.3 core fields, this referential enforces the following extensions via deterministic CI checks (`.github/scripts/`).

## 1. Common Front-Matter Fields

Every architecture/design record (`AR`, `DR`, `ADR`, `DDR`, `AREF`, `DREF`, `WorkUnit`) MUST define:

| Field | Type | Requirement |
|---|---|---|
| `id` | string | Unique sequential ID matching `<PREFIX>-<NNN>` (zero-padded 3+ digits, no gaps or duplicates) and matching the filename prefix `<ID>-<slug>.md`. |
| `type` | enum | `AR`, `DR`, `ADR`, `DDR`, `AREF`, `DREF`, or `WorkUnit`. |
| `title` | string | Human-readable display title. |
| `description` | string | Strictly **one sentence** and **at most 1,024 characters**. |
| `tags` | list[string] | Non-empty list of lowercase kebab-case tags. |
| `generated` | mapping | `{ by: "<actor>", at: "<RFC3339-datetime-with-offset>" }`. Bump `generated.at` on every meaningful content change. |
| `status` | enum | Must match the record type's lifecycle (see §2). |
| `owner` | string | Single accountable team in OKF actor syntax (`team:<slug>`). Never a list; distinct from `decision_makers`. |

Glossary records (`Glossary`, `Category`, `Term`) define `type`, `title`, `description`, `tags`, `generated`, `status`, and `owner` (no sequential numeric `id` required; filename slug is the identifier).

## 2. Lifecycles

| Record Family | Allowed `status` Values | Transition Path |
|---|---|---|
| Rules (`AR`, `DR`) | `under_discussion`, `active`, `deprecated`, `superseded` | `under_discussion → active → deprecated \| superseded` |
| Decisions (`ADR`, `DDR`) | `proposed`, `accepted`, `deprecated`, `superseded` | `proposed → accepted → deprecated \| superseded` |
| References (`AREF`, `DREF`) | `draft`, `active`, `deprecated` | `draft → active → deprecated` |
| Work Units (`WorkUnit`) | `draft`, `active`, `deprecated` | `draft → active → deprecated` |
| Glossary (`Glossary`, `Category`, `Term`) | `draft`, `stable`, `deprecated` | `draft → stable → deprecated` |

## 3. Bidirectional Typed Links

Every forward link MUST have its exact inverse populated on the target record:

| Source Type & Field | Target Type & Inverse Field | Notes |
|---|---|---|
| `AR.satisfied_by` | `DR.implements` | Empty `AR.satisfied_by` is flagged by CI (error when `active`, warning when `under_discussion`). |
| `ADR.produces` | `AR.established_by` | An ADR produces standing architecture rules. |
| `DDR.implements` | `DR.implemented_by` | A DDR implements a design rule for a specific component. |
| `DDR.deviates_from` | `DR.deviated_by` | A DDR explicitly records a scoped deviation from a design rule. |
| `AREF.realized_by` | `DREF.realizes` | Connects target-state architecture vision to living implementation design. |
| `<Any>.supersedes` | `<Same>.superseded_by` | Replacement record points via `supersedes`; replaced record sets `status: superseded` and `superseded_by` and is **never edited again**. |

## 4. Actor & Timestamp Conventions (OKF v0.3 §5, §7)

- **Actors**: `<producer>/<version>` (e.g. `antigravity/gemini-4`) or `<scheme>:<id>` (`human:<handle>`, `team:<slug>`, `process:<name>`).
- **Timestamps**: Quoted RFC 3339 date-time with explicit UTC offset, e.g. `"2026-12-20T20:45:00Z"`.

## 5. Forcing Functions (Rules Only: `AR`, `DR`)

- Front matter MUST include `forcing_functions: [...]` listing every `FF-N` identifier defined under `## Forcing functions` (and vice versa).
- A rule with `forcing_functions: []` MUST remain at `status: under_discussion` and its `## Forcing functions` section MUST state `_None yet — <reason>_`.
- An `active` rule MUST have at least one forcing function, and every `forcing:deterministic` block MUST exit `0` when executed from the repository root.
- `forcing:llm` blocks are fallback-only, MUST explain why no deterministic check is feasible, and MUST include `prompt:` and `rubric:` (`pass:` and `fail:`).
