# AGENTS.md — guidance for AI agents working on this repo

Ultron: Spanish voice-actuation **car manager** — always-on **"hey ultron"** wake word, then a
command phrase (e.g. *"enciende luz alta"*). **v1 is one loop: collect batch audio → train →
export to the UltronVoice Arduino library**, on a **single target — the Seeed XIAO ESP32S3
Sense**. The library emits events only; relays/actuation are application code outside this repo
(owner decision 2026-11-27). PyTorch is the source of truth; there is no cloud service in v1.

## Development flow (Spec-Driven Development)

1. Every feature has a spec in `.ai/sdd/specs/NNN-name/`
2. Read the feature's `.status` file BEFORE implementing anything
3. Never write implementation code before `tasks:approved`
4. Phase order: requirements → design → tasks, each gated by explicit human approval
5. Ambiguity during implementation: STOP and ask
6. `.ai/sdd/INDEX.md` is a dashboard, not truth — the `.status` file is truth
7. File existence does not imply approval; only `*:approved` in `.status` unlocks the next phase

## Mandatory rules

1. **Changelog discipline**: every inference-affecting change (dataset, DSP, model architecture,
   training, thresholds, conversion, esp32 inference path) is documented in its **PR
   title/description** with a conventional prefix (`feat:`, `fix:`, `dataset:` …) —
   `CHANGELOG.md` is generated from PR merges and is never hand-edited.
2. Never commit secrets or data: `.env`, `dataset/`, `build/`, `.venv/` stay gitignored.
3. **Local-only pipeline**: v1 has no Edge Impulse, no cloud sync and no runtime network access.
   Do not reintroduce them without an owner decision.
4. Destructive dataset operations require a printed target list and explicit user confirmation.
   `ultron dataset import` never deletes; it only refuses to overwrite without `--force`.
5. **Single target (owner decision, 2026-11-26): the XIAO ESP32S3 Sense.** The Orange Pi Zero 2W is
   out of scope: there is no second runtime to keep in step, and the removed Pi code is not to be
   reintroduced without an owner decision. Should a second target ever return, it must consume the
   **identical model flatbuffer** and identical event semantics — divergence would be a bug.
6. **v1 CLI surface (owner decision 2026-11-27, extended 2026-11-28)**: `collect`, `train`,
   `export`, plus `listen` (device console review) and the `dataset export/import` data-safety
   utility. Always drive the board through `uv run ultron` — do not add pipeline commands; grow
   the model with the same three steps instead.
