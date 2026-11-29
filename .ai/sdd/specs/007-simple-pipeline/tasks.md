# Tasks — 007 Simple Pipeline (v1)

## Requirement coverage

| Requirement | Tasks |
|---|---|
| FR-039, FR-040, FR-042, US-010 | T3 |
| FR-041, FR-045 (capture clause), US-011 | T4 |
| FR-043, FR-044, FR-045 (data clause), NFR-015, US-012 | T5 |
| FR-046, FR-047, FR-048, NFR-014, US-013 | T6 |
| FR-049, FR-050, NFR-012, NFR-013, US-014 | T7 |
| FR-051 | T5, T6, T8 |
| FR-052, FR-053, FR-054, NFR-016, US-015 | T2 |
| FR-055 | T2 |
| D-020 (archived specs, global IDs) | T1 |

This spec **is** the v1 product — see [.ai/sdd/PLAN.md](../../PLAN.md). The archived specs
(001/002/003/006) remain the historical record; v1 keeps their proven pieces (shared C MFCC,
PyTorch model, int8 export, UltronVoice library) and removes everything else.

## Implementation readiness check

- [x] `.status` reads `requirements:approved`
- [x] `.status` reads `design:approved`
- [x] `.status` reads `tasks:approved` — **gates all implementation work**
- [x] No open questions remain in requirements.md (Q-016…Q-020 resolved)
- [x] Old specs archived and `PLAN.md`/`INDEX.md` rewritten (T1, 2026-11-27)

Implementation runs in dependency order; each task's Verify line must pass before the next starts.

## Implementation status (2026-11-28)

| Task | Host status | Hardware status |
|---|---|---|
| T1 | ✅ archived + spec written | — |
| T2 | ✅ CLI collapsed, deleted modules, full suite green | — |
| T3–T5 | ✅ capture/train tests green (`99 passed, 5 skipped`) | — |
| T4 | ✅ protocol tests green, sketch compiles | ⏳ on-device batch not yet recorded |
| T6 | ✅ export command + library-refresh tests green | ⏳ full chain skipped locally (optional `--extra export` stack not installed) |
| T7 | ✅ library trimmed, both sketches compile for `esp32:esp32:XIAO_ESP32S3` | ⏳ flash + event check not yet run |
| T8 | ✅ README/docs/AGENTS rewritten | ⏳ clean-venv recipe not re-run |

The checkboxes below track the full Verify line (host **and** hardware); code
boxes are checked where the host side is proven.

## Tasks

### T1 — Archive the old design, write spec 007 ✅ (complete 2026-11-27)
- Covers: D-020, governance. Estimate: done. Deps: owner approval of the simplification plan.
- Checklist:
  - [x] Move `001-can-hear`, `002-can-think`, `003-can-act`, `006-can-act-full` and
        `CRITICAL-PATH.md` to `.ai/sdd/archive/specs/`
  - [x] Write `007-simple-pipeline/{requirements,design,tasks}.md` + `.status`
  - [x] Rewrite `.ai/sdd/PLAN.md` (single pipeline) and `.ai/sdd/INDEX.md` (one active spec)
- Likely files: `.ai/sdd/PLAN.md`, `.ai/sdd/INDEX.md`, `.ai/sdd/specs/007-simple-pipeline/*`.
- Verify: `.ai/sdd/specs/` contains only `007-simple-pipeline`; `INDEX.md` links 007 and the
  archive.

### T2 — Collapse the CLI; keep dataset zip (3 h)
- Covers: FR-052, FR-053, FR-054, FR-055, NFR-016, US-015. Deps: T1. Priority: Must.
- Checklist:
  - [x] `cli.py` exposes `collect`, `train`, `export`, `listen` and `dataset export|import` only
  - [x] Delete `augment.py`, `noise.py`, `synth.py`, `tts.py`, `split.py`, `record_long.py`,
        `config.py`, `clean.py`, `esp32_bench.py`, `esp32_commands.py`, `esp32_deploy.py`,
        `esp32_placeholder.py`
  - [x] Trim `dataset.py` to layout + validate + `export_zip`/`import_zip` (no retag-pi, no
        synthetic rules)
  - [x] Rewrite `test_cli.py`; delete tests for removed modules; keep `test_dataset_zip.py`
  - [x] Drop `silero-vad` and `imageio-ffmpeg` from `cli/pyproject.toml`; `uv sync` clean
- Likely files: `cli/src/ultron/*`, `cli/pyproject.toml`, `tests/*`.
- Verify: `uv run ultron --help` lists exactly `collect`, `train`, `export`, `listen`, `dataset`;
  `uv run ultron dataset export --out /tmp/u.zip && uv run ultron dataset import /tmp/u.zip
  --dest /tmp/u-restore` restores byte-identical WAVs; `uv run pytest` green.

### T3 — Host batch capture (3 h)
- Covers: FR-039, FR-040, FR-042, US-010. Deps: T2. Priority: Must.
- Checklist:
  - [x] Rewrite `record.py` as the `collect --source host` loop: countdown → fixed clip →
        accept/redo/skip
  - [x] Write `{label}_local_{nn}.wav`, 16 kHz/16-bit/mono, next free sequence
  - [x] Validate each clip before accepting; fail naming the device when 16 kHz is unavailable
  - [x] Unit tests with a fake sounddevice stream (no hardware in CI)
- Likely files: `cli/src/ultron/record.py`, `tests/test_record_cli.py`.
- Verify: `uv run ultron collect --label la --count 3 --seconds 1` writes 3 valid clips;
  `uv run pytest tests/test_record_cli.py` green.

### T4 — Device batch capture (4 h)
- Covers: FR-041, FR-045 (capture clause), US-011. Deps: T2, T3. Priority: Must.
- Checklist:
  - [x] `devices/esp32/batch_recorder/batch_recorder.ino`: PDM → USB serial, protocol from
        requirements (READY/CLIP/ACK/DONE/ERR), no SD card
  - [x] `cli/src/ultron/device_record.py`: send `BATCH`, receive PCM, frame WAVs with the shared
        writer, retry once on short/ERR, exit non-zero naming the last good clip
  - [x] Host tests for framing/retry with a fake serial stream
- Likely files: `devices/esp32/batch_recorder/batch_recorder.ino`,
  `cli/src/ultron/device_record.py`, `tests/test_device_record.py`.
- Verify: `uv run ultron collect --label lb --count 3 --seconds 1 --source device` writes 3 valid
  `lb_dev_*.wav` clips on the XIAO; `arduino-cli compile --fqbn esp32:esp32:XIAO_ESP32S3
  devices/esp32/batch_recorder` succeeds.

### T5 — Train in one command (3 h)
- Covers: FR-043, FR-044, FR-045 (data clause), NFR-015, US-012. Deps: T2, T3. Priority: Must.
- Checklist:
  - [x] `ultron train` runs validate → features (shared C MFCC) → train → thresholds
  - [x] Default classes `wake,noise,la,lb`; `--labels` overrides; missing classes fail naming them
  - [x] Remove `--with-synthetic` and the `features`/`train run`/`train sweep` commands
  - [x] Hold-out report only when `dataset/holdout/` exists
- Likely files: `cli/src/ultron/train.py`, `cli/src/ultron/features.py`,
  `model/src/ultron_model/train.py`.
- Verify: `uv run ultron train` writes `build/checkpoint.pt`, `model/thresholds.json`,
  `build/train_report.json`; repeated run with seed 43 reproduces the report hash.

### T6 — Export + library refresh (2 h)
- Covers: FR-046, FR-047, FR-048, NFR-014, US-013. Deps: T5. Priority: Must.
- Checklist:
  - [x] `ultron export` runs ONNX → onnx2tf → int8 → parity → `esp32lib.refresh`
  - [x] Drop float16 and the `export tflite` sub-command
  - [x] Parity < 99% exits 1 with `parity_report.md` written
  - [x] Second export with unchanged inputs does not bump the version
- Likely files: `cli/src/ultron/export.py`, `model/src/ultron_model/export.py`,
  `cli/src/ultron/esp32lib.py`.
- Verify: `uv run ultron export` prints parity ≥ 99% and a version bump; immediate re-run prints
  “unchanged”; `uv run pytest tests/test_export_smoke.py` green.

### T7 — Firmware trim + example sketch (3 h)
- Covers: FR-049, FR-050, NFR-012, NFR-013, US-014. Deps: T6. Priority: Must.
- Checklist:
  - [x] Remove `Options.wakeClipMs`, `commandClipMs`, `selftest` and playback-overlap logic
  - [x] Delete `ultron_selftest.h`, `power_probe/`, `spike_audio/`, `wav_recorder/`
  - [x] Rewrite the example sketch: `begin()`, `poll()`, print event; no relay seam
  - [x] Update host tests `test_esp32_features.py` / `test_esp32_state_machine.py`
- Likely files: `devices/esp32/libraries/UltronVoice/src/*`, `devices/esp32/ultron_voice/*`.
- Verify: `arduino-cli compile --libraries devices/esp32/libraries --fqbn esp32:esp32:XIAO_ESP32S3
  devices/esp32/ultron_voice` succeeds; flashed board prints `EVT WAKE` then `EVT CMD id=la` on
  the US-014 script, with `DBG pred=` window time ≤ 400 ms.

### T8 — Docs + end-to-end (2 h)
- Covers: FR-051, all acceptance criteria. Deps: T2–T7. Priority: Must.
- Checklist:
  - [x] Rewrite `README.md`, `docs/recording.md`, `docs/dataset.md`, `docs/firmware.md`
  - [x] Update `AGENTS.md` (EI/Pi rules become historical; keep secrets/destructive-data rules)
  - [x] Document `arduino-cli compile/upload` and the export → library → flash loop
- Likely files: `README.md`, `docs/*`, `AGENTS.md`.
- Verify: a clean venv follows README: `uv sync` → `collect` → `train` → `export` → documented
  flash → events on the wire, with no undocumented command.
