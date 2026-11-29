# Spec Index

> Dashboard only — the per-spec `.status` file is the single source of truth.
> Feature numbers come from the filesystem: highest prefix in `specs/` + 1.
> FR/NFR/US/D/Q IDs are **global** and are never renumbered; v1 continues the sequence
> from the archived specs (FR-039, NFR-012, US-010, D-014, Q-016).

## Active

| Spec | Title | Status |
|---|---|---|
| [007](specs/007-simple-pipeline/requirements.md) | Simple Pipeline — batch capture (host + device) → train → export to the UltronVoice Arduino library | `tasks:approved` |

## Archived (historical record — 2026-11-27)

Moved to [`archive/specs/`](archive/specs/) when the product was reduced to the three-step
pipeline. Do not implement from these specs.

| Spec | Title |
|---|---|
| [001](archive/specs/001-can-hear/requirements.md) | Can Hear — CLI, dataset tooling, recorder utilities, MFCC parity |
| [002](archive/specs/002-can-think/requirements.md) | Can Think — features, subset training, host TFLite test, export + parity gate |
| [003](archive/specs/003-can-act/requirements.md) | Can Act — XIAO-only staged console → audio → 2 direct relays |
| [006](archive/specs/006-can-act-full/requirements.md) | Can Act Full — companion SuperMini 9 relays + command rollout (stub) |
| — | [CRITICAL-PATH.md](archive/specs/CRITICAL-PATH.md) — old task dependency graph |

Approval order: 007 remains the only active gate. The simplification proposal that produced this
scope is kept at [SIMPLIFY-PLAN.md](SIMPLIFY-PLAN.md).
