# Simplification proposal — the 3-step pipeline

> **Status: approved by the owner on 2026-11-27.** Gate 0 is executed: spec 007 is drafted and
> the old specs are archived. **No implementation code runs until `tasks:approved`.**
> This file records the approved proposal; the spec is the source of truth.

## 1. Owner decisions this plan encodes

| Decision | Value |
|---|---|
| Pipeline | **collect batch audio → train → export to Arduino library** — nothing else in v1 |
| Capture sources | **Host mic batch** (default) **and** device (XIAO) batch mode |
| Class set | **Minimal: `wake`, `noise`, `la`, `lb`** — more commands are added later through the same 3 steps |
| Actuation | **Events only, no relays.** The library emits `Wake / Command / Timeout / Error`; the user writes their own sketch |
| Old specs/code | **Archive specs 001/002/003/006, delete dead code**, write one new spec `007-simple-pipeline` |

Consequence: audio feedback ("Escuchando"/confirmation clips), the 9-channel companion board,
synthetic data, augmentation, VAD splitting, benchmarking, power probing and the EI key are all
out of scope for v1.

## 2. Target product (one sentence)

Say a phrase N times into either mic, run one training command, run one export command, and get
a versioned `UltronVoice` Arduino library whose flatbuffer and thresholds are current — nothing
else to remember.

## 3. Target CLI — three pipeline commands + dataset zip utilities

```text
ultron collect        --label la --count 20 --source host|device [--seconds 2]
ultron train          [--labels wake,noise,la,lb]
ultron export         [--lib devices/esp32/libraries/UltronVoice]

ultron dataset export [dataset] [--out dataset_export.zip]   # keep: recordings survive
ultron dataset import <zip> [--dest dataset] [--force]       # keep: restore recordings
```

The three pipeline commands are the product surface. `dataset export|import` stays as a data
safety utility: recordings are the expensive asset and must survive worktrees/machines.

### `ultron collect`

| Flag | Default | Meaning |
|---|---|---|
| `--label/-l` | prompt | Registry id (`wake`, `noise`, `la`, `lb`, …) |
| `--count/-n` | `20` | Clips to capture in this batch |
| `--source` | `host` | `host` = laptop mic; `device` = XIAO over USB serial |
| `--seconds` | `2` | Clip length (matches the 2 s inference window) |
| `--device` | auto | Host input index/name (host source only) |
| `--out` | `dataset/originals` | Destination root |

Behavior:

- **host**: countdown → record `--seconds` → write `{label}_local_{nn}.wav`; loop until `--count`
  is reached. Enter = accept, `r` = redo, `s` = skip (keep it interactive, no VAD dependency).
- **device**: the host sends `BATCH <label> <count> <seconds>` over serial; the sketch records
  each take and streams 16-bit PCM back; the host writes the WAVs with the same naming scheme.
  A single serial protocol replaces the current SD-card recorder.
- Writes 16 kHz / 16-bit / mono only; `collect` validates on write, so no separate
  `dataset validate` command is needed.

### `ultron train`

- Internal steps (no longer separate commands): validate → **feature extraction with the shared
  C MFCC** (`dsp/mfcc.c`, the bytes the device runs) → PyTorch training → threshold sweep →
  `build/checkpoint.pt` + `model/thresholds.json` + a one-page accuracy report.
- Default labels: `wake,noise,la,lb`. Any label present under `dataset/originals/` can be passed.
- Fresh hold-out stays optional (`dataset/holdout/<label>/`); a missing hold-out does not fail
  training, it just reports train/val accuracy.
- No synthetic rows, no augmentation, no `--with-synthetic`.

### `ultron export`

- Checkpoint → ONNX → **int8 TFLite only** (float16 dropped) → parity check (PyTorch vs int8
  argmax, fail loudly) → **refresh the Arduino library**: `model_data.h`, `ultron_config.h`,
  vendored `mfcc.c/h`, patch/minor version bump.
- One command, one output: `devices/esp32/libraries/UltronVoice` (path overridable with `--lib`).
- The library remains the deployed model in source form; a flashed board can print its version.

## 4. Data layout (unchanged contract)

```text
dataset/
  originals/<label>/{label}_{mic}_{nn}.wav   # mic in {local, dev}; 16k/16-bit/mono
  holdout/<label>/*.wav                      # optional, never trained
build/                                       # checkpoint, features, tflite (gitignored)
```

## 5. Keep / delete map

### Python — `cli/src/ultron/`

| Module | Fate | Why |
|---|---|---|
| `cli.py` | **rewrite** | 3 pipeline commands + `dataset export/import` utility |
| `dataset.py` | **keep, trim** | layout, validate, zip export/import; drop retag-pi and synthetic/holdout rules that no longer apply |
| `features.py` | **keep, trim** | MFCC archive builder is the train step's first half |
| `train.py` | **rewrite thin** | one command calling `ultron_model.train` |
| `export.py` | **rewrite thin** | one command; calls `ultron_model.export` + `esp32lib.refresh` |
| `esp32lib.py` | **keep** | already does the library refresh + versioning |
| `esp32_config.py`, `esp32_model.py` | **keep** | header generators used by the refresh |
| `esp32_console.py` | **keep** | serial reading reused by device batch capture |
| `record.py` | **rewrite** | becomes host batch capture |
| `config.py`, `logging.py`, `clean.py` | **delete** | EI key gone; `clean` is not pipeline |
| `augment.py`, `noise.py`, `synth.py`, `tts.py`, `split.py`, `record_long.py` | **delete** | out of scope |
| `esp32_bench.py`, `esp32_placeholder.py`, `esp32_commands.py`, `esp32_deploy.py` | **delete** | bench/placeholder/spike gone; flashing documented as an `arduino-cli` recipe (see Q2) |

### Python — `model/src/ultron_model/`

| Module | Fate |
|---|---|
| `train.py` | keep; remove synthetic blending + unused sweep knobs |
| `model.py` | keep |
| `export.py` | keep; drop float16 artifact, keep int8 + parity gate |
| `registry.json` | keep as the phrase catalog; `train` defaults to the 4-class subset |
| `thresholds.json` | keep (generated by `train`) |

### Firmware — `devices/esp32/`

| Path | Fate |
|---|---|
| `libraries/UltronVoice/src/{UltronVoice,ultron_features*,ultron_infer*,ultron_state_machine*,mfcc*,pdm_capture}` | **keep** |
| `libraries/UltronVoice/src/ultron_selftest.h` | **delete** |
| `UltronVoice.{h,cpp}` | **trim**: remove `selftest` and `wakeClipMs/commandClipMs`/playback-overlap options |
| `ultron_voice/ultron_voice.ino` | **rewrite** as a ~25-line example: print events, no relay seam |
| `wav_recorder/wav_recorder.ino` | **rewrite** as `batch_recorder` serial-streaming sketch |
| `power_probe/`, `spike_audio/`, `common/` | **delete** |
| `dsp/` | **keep** (shared C MFCC; parity test stays) |

### Tests

- Keep: `test_dsp_parity.py`, `test_dataset.py`, `test_features.py`, `test_train_smoke.py`,
  `test_export_smoke.py`, `test_esp32_features.py`, `test_esp32_state_machine.py`,
  `test_esp32_config.py`.
- Rewrite: `test_cli.py` (3 commands).
- Delete: `test_augment.py`, `test_synth.py`, `test_local_record.py`, `test_record_cli.py`,
  `test_record_long.py`, `test_record_split.py`, `test_split.py`, `test_dataset_zip.py`.

### Docs & governance

- Archive `.ai/sdd/specs/001-can-hear`, `002-can-think`, `003-can-act`, `006-can-act-full`
  → `.ai/sdd/archive/specs/` (history preserved, out of the active dashboard).
- Archive `.ai/sdd/CRITICAL-PATH.md` (it sequences work that no longer exists).
- Rewrite `.ai/sdd/PLAN.md` to the 3-step product; rewrite `.ai/sdd/INDEX.md` with only 007.
- New `.ai/sdd/specs/007-simple-pipeline/{requirements,design,tasks}.md` + `.status`.
- Rewrite `README.md`, `docs/recording.md`, `docs/dataset.md`, `docs/firmware.md`;
  update `AGENTS.md` (mandatory rules 3/4 about Edge Impulse/dataset become historical).
- `CHANGELOG.md` stays generated from PRs — never hand-edited.

## 6. Execution plan (PR-sized, each independently reviewable)

**Gate 0 — spec.** Write spec 007 (requirements/design/tasks) + archive old specs + rewrite
PLAN/INDEX. No code. Owner approves `requirements`, then `design`, then `tasks`.

**PR 1 — CLI collapse.** Rewrite `cli.py` to the 3 pipeline commands plus the
`dataset export/import` utility; delete out-of-scope modules and tests; trim
`dataset.py`/`features.py`; trim deps (`silero-vad`, `imageio-ffmpeg`,
`questionary` only if the label prompt goes). Verify: `uv run ultron --help` shows
`collect`, `train`, `export` and `dataset export/import`; full test suite green.

**PR 2 — batch capture.** Implement host batch (sounddevice, fixed clips, redo/skip) and device
batch (serial protocol + `batch_recorder` sketch). Verify: 4 clips per label on host; same on
XIAO; `dataset validate`-equivalent passes on write.

**PR 3 — train + export wiring.** `ultron train` runs features + training + thresholds in one
call; `ultron export` runs int8 conversion + parity + library refresh. Verify:
`collect → train → export` green on 4 classes; `UltronVoice` version bumps once; repeated run is
idempotent.

**PR 4 — firmware/library trim.** Remove selftest/feedback options, rewrite the example sketch,
delete spikes/probes. Verify: `arduino-cli compile` for the XIAO example; flash; say
"hey ultron" + "enciende luz alta" → `EVT WAKE` / `EVT CMD id=la`; no relay code present.

**PR 5 — docs + end-to-end.** Rewrite docs, update README/AGENTS, run the documented recipe
from a clean venv. Verify: a fresh clone can go from recordings to a flashed library using only
the three commands plus a documented flash step.

## 7. Acceptance criteria for "simplified"

1. `ultron --help` lists only the 3 pipeline commands plus `dataset export/import`
   (and `--version` if kept).
2. No relay, audio-playback, synthetic-data, augmentation, VAD, EI, Pi or bench code remains.
3. A 4-class model trains and exports to `UltronVoice` with a version bump in one run.
4. Both capture sources produce identical-format WAVs under `dataset/originals/<label>/`, and
   `dataset export/import` round-trips them.
5. The XIAO example recognizes wake + `la`/`lb` and prints events; no actuation.
6. Every remaining test passes and the removed modules have no dangling imports.

## 8. Open questions — resolved 2026-11-27

- **Q1 — device batch transport:** raw PCM over USB serial; the host writes the WAVs. (D-017)
- **Q2 — flashing:** no `ultron` command; document `arduino-cli compile/upload`. (D-018)
- **Q3 — hold-out gate:** optional report when `dataset/holdout/` exists. (D-019)
- **Q4 — requirement IDs:** continue the global sequence (v1 starts at FR-039). (D-020)
- **Dataset safety:** `ultron dataset export|import` is retained as the only utility sub-command
  (FR-053, FR-054).
