# Authoring Principles

Apply these principles before writing or modifying any record under `governance/design-architecture/`.

## 1. Decisions state principles and the design layer states mechanisms, so an ADR stays technology-agnostic

An `ADR` commits to an architectural direction, boundary, or trade-off without coupling to a vendor, framework, transport library, or board model. Concrete protocols, libraries, and hardware adapters belong in `DR` and `DDR` records.

- *Abstract example:* "Edge devices delegate orchestration to a remote control plane" belongs in an `ADR`; "Edge adapters stream frames over WebSocket with protobuf envelopes" belongs in a `DR` or `DDR`.
- *Concrete example:* `ADR-001` defines the thin-edge / remote-control-plane split; `DDR-001` specifies how the SunFounder PiCrawler on Raspberry Pi 3 implements it.

## 2. One record per concern

Each rule, decision, reference, work unit, or glossary term addresses exactly one architectural or design concern. If you need "and" to describe two independent invariants, split them into two records and link them.

## 3. Terminology is load-bearing

Words in rules and decisions carry precise operational meaning. Reuse canonical terms from `knowledge-catalog/` rather than inventing synonyms (e.g., do not alternate between "robot bridge", "edge proxy", and "device driver" when referring to the same boundary).

## 4. Define a shared concept once and link to it

Never re-define a domain term inline across multiple rules or decisions. Define it once in `knowledge-catalog/` as a `Term` and link to it with a standard OKF Markdown link.

## 5. Give an abstract example first, then concrete ones

When explaining a rule, pattern, or term, illustrate the general invariant abstractly before grounding it in a specific robot, library, or service (such as PiCrawler or Whisper). This keeps the ecosystem reusable across future robots.

## 6. `owner` is not the same as `decision_makers`

- `owner` is a **single accountable team** (`team:<slug>`) responsible for maintaining, reviewing, and retiring the record over its lifetime.
- `decision_makers` (on `ADR` and `DDR`) lists the specific actor(s) (`human:<handle>`, etc.) who approved the decision at the time it was made.

## 7. Never edit a superseded record

Once a record is replaced by a newer record:
1. Create the new record with `supersedes: [<OLD-ID>]`.
2. Update the old record **only** to set `status: superseded` and `superseded_by: [<NEW-ID>]` (plus bumping `generated.at` on that transition).
3. Never edit the body or substance of a `superseded` record afterward. History stays immutable.
