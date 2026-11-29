# Requirements — 007 Simple Pipeline (v1)

> Part of the ultron system. Supersedes the active scope of
> [001-can-hear](../../archive/specs/001-can-hear/), [002-can-think](../../archive/specs/002-can-think/),
> [003-can-act](../../archive/specs/003-can-act/) and [006-can-act-full](../../archive/specs/006-can-act-full/),
> archived 2026-11-27 (owner decision). Those specs remain the historical record; FR/NFR/US/D/Q
> IDs are **global and never renumbered**, so this spec continues the sequence.

## Overview

Ultron v1 is one short loop on a **single target — the Seeed XIAO ESP32S3 Sense**:

```text
collect batch audio  →  train  →  export to an Arduino library
```

The owner records a phrase many times in one session (laptop mic, or the XIAO itself), runs one
training command, and runs one export command that produces the versioned **UltronVoice** Arduino
library. Recordings can be zipped and restored (`ultron dataset export|import`) so the expensive
asset survives worktrees. The library recognizes **`wake` ("hey ultron"), `noise`, `la` ("luz
alta") and `lb` ("luz baja")** and emits events; what the sketch does with an event (relay, light,
anything) is application code and is **not part of this repo**.

Everything else — relays, audio feedback, the companion board, synthetic data, VAD
splitting, benchmarking, Edge Impulse — is deliberately absent. Commands beyond `la`/`lb` are added
later through the exact same three steps.

## Goals

1. One command captures a labeled batch of valid clips from either microphone, with no separate
   validation step.
2. One command trains the 4-class model from those clips and writes the operating point.
3. One command converts to int8 TFLite and refreshes the Arduino library (flatbuffer, thresholds,
   class order, vendored MFCC) with a version bump.
4. The library exposes recognition as events only; a ~25-line example sketch compiles for the XIAO.
5. The CLI surface stays at three pipeline commands, plus `listen` (device console review) and a
   `dataset export/import` utility so recordings survive worktrees and machines.
6. The example sketch runs the offline schedule: wake → "Escuchando" → 5 s window →
   "Ejecutado" → idle.

## Non-Goals

- **No actuation** — no relays, pin maps, behavior contracts or 9-channel companion board
  *(owner decision 2026-11-27: the library emits events; the sketch acts)*.
- **No audio feedback beyond the two fixed clips** — the device schedule plays "Escuchando" after a
  wake and "Ejecutado" after a command; there is no runtime TTS and no other speech.
- **No synthetic data or VAD splitting** — fixed-length batch clips only. Offline augmentation
  is on by default at a 70% augmented / 30% original mix (`--no-augment` disables it).
- **No Edge Impulse, Pi, Orange Pi or cross-target parity** — single target.
- **No host inference CLI, benchmark, power probe or self-test score script.**
- **No automatic flashing** — flashing is a documented `arduino-cli` recipe (D-018).
- **No new commands in v1** — the registry stays the catalog; only the 4 classes are trained.

## Shared context

- Wake phrase is fixed: **"hey ultron"**; commands are Spanish (`model/registry.json`).
- Primary speaker: the owner; primary room: the deployment room.
- Device: **Seeed XIAO ESP32S3 Sense** (PDM mic GPIO42 clk / GPIO41 data).
- PyTorch is the source of truth; the Arduino library is the only deployment artifact.
- Dev host: macOS arm64; Python 3.11+ via `uv`.
- Reproducibility: seed **43**, pinned tool versions, dataset counts in the PR description.

## User Stories

### US-010 — Capture a batch from the host mic
**As a** device owner
**I want to** record the same phrase many times in one sitting from my laptop
**so that** I have training audio without a separate ingest/validate step.

**Acceptance criteria:**
- **AC1:** `ultron collect --label la --count 20` records 20 clips and writes them under
  `dataset/originals/la/` (FR-039).
- **AC2:** Every written clip is 16 kHz / 16-bit / mono and named `{label}_local_{nn}.wav`
  (FR-040).
- **AC3:** Answering `r` re-records the current clip and `s` skips it without breaking the count
  (FR-042).

### US-011 — Capture a batch on the XIAO
**As a** device owner
**I want to** record the batch with the device microphone over USB
**so that** training data matches the mic that will run inference.

**Acceptance criteria:**
- **AC1:** `ultron collect --label lb --count 20 --source device` drives the XIAO and writes 20
  clips under `dataset/originals/lb/` with mic tag `dev` (FR-041).
- **AC2:** The written clips are byte-compatible with host clips: 16 kHz / 16-bit / mono
  (FR-040).
- **AC3:** Disconnecting the device mid-batch exits non-zero naming the last completed clip
  (FR-045).

### US-012 — Train in one command
**As a** device owner
**I want to** run one command after recording
**so that** I get a checkpoint and thresholds without managing intermediates.

**Acceptance criteria:**
- **AC1:** `ultron train` trains `wake`, `noise`, `la`, `lb` from `dataset/originals/` and writes
  `build/checkpoint.pt` + `model/thresholds.json` (FR-043, FR-044).
- **AC2:** Features are extracted with the shared C MFCC (`dsp/mfcc.c`) — the same bytes the
  device runs (FR-043).
- **AC3:** Missing or malformed clips fail the command, naming every offending file or label
  (FR-045).

### US-013 — Export a ready-to-use Arduino library
**As a** device owner
**I want to** run one export command
**so that** the library on disk matches the model I just trained.

**Acceptance criteria:**
- **AC1:** `ultron export` converts the checkpoint to int8 TFLite and FAILS if PyTorch-vs-int8
  argmax agreement is below 99% (FR-046).
- **AC2:** The same command rewrites `model_data.h`, `ultron_config.h` and the vendored MFCC and
  bumps `library.properties` (FR-047).
- **AC3:** Running export twice with no changed inputs does not bump the version a second time
  (FR-048).

### US-014 — Use the library in a sketch
**As a** device owner
**I want to** receive wake/command/timeout events from one `poll()` call
**so that** I can write my own application without touching the voice pipeline.

**Acceptance criteria:**
- **AC1:** Saying "hey ultron" then "enciende luz alta" prints `EVT WAKE` then
  `EVT CMD id=la` (FR-049, FR-050).
- **AC2:** No relay, pin map or actuation code exists in the library or the example sketch
  (FR-049).
- **AC3:** The example sketch compiles for `esp32:esp32:XIAO_ESP32S3` (FR-050).

### US-015 — Move recordings between machines
**As a** device owner
**I want to** zip and restore the dataset
**so that** recorded audio survives worktree cleanup and moves between machines.

**Acceptance criteria:**
- **AC1:** `ultron dataset export` writes one zip containing the dataset tree (FR-053).
- **AC2:** `ultron dataset import <zip>` restores the tree under `--dest`, refusing to overwrite
  existing files unless `--force` is given (FR-054).
- **AC3:** Export → import round-trips every WAV byte-for-byte.

## Functional Requirements (EARS, MoSCoW)

**FR-039 (Must)** — WHEN `ultron collect --source host` runs with `--label` and `--count N`,
THE SYSTEM SHALL record and write exactly N clips for that label under
`dataset/originals/<label>/`.

**FR-040 (Must)** — THE SYSTEM SHALL write every captured clip as 16 kHz / 16-bit / mono PCM WAV
named `{label}_{mic}_{nn}.wav`, where `mic` is `local` (host) or `dev` (XIAO) and `nn` is the next
free two-digit sequence.

**FR-041 (Must)** — WHEN `ultron collect --source device` runs, THE SYSTEM SHALL drive the XIAO
batch sketch over USB serial and write the received PCM as valid clips per FR-040; IF the XIAO
is running the voice sketch, THE SYSTEM SHALL offer to flash `batch_recorder` and retry.

**FR-042 (Should)** — WHILE an interactive host batch is running, THE SYSTEM SHALL accept `r`
(re-record the current clip) and `s` (skip it) without counting the rejected take.

**FR-043 (Must)** — WHEN `ultron train` runs, THE SYSTEM SHALL validate the dataset, extract
MFCC features with the shared C implementation, train the model, and write
`build/checkpoint.pt` and `model/thresholds.json`.

**FR-044 (Must)** — THE SYSTEM SHALL train the class set `wake`, `noise`, `la`, `lb` by default,
and SHALL train exactly the labels passed with `--labels` when that option is given.

**FR-045 (Must)** — IF a capture, dataset or training input is missing or invalid,
THE SYSTEM SHALL exit non-zero and name every offending file or label.

**FR-046 (Must)** — WHEN `ultron export` runs, THE SYSTEM SHALL convert the checkpoint to int8
TFLite and SHALL fail the command when PyTorch-vs-int8 argmax agreement is below 99%.

**FR-047 (Must)** — WHEN int8 conversion succeeds, THE SYSTEM SHALL refresh the UltronVoice
Arduino library (`model_data.h`, `ultron_config.h`, vendored `mfcc.c/h`) and bump
`library.properties` in the same command.

**FR-048 (Must)** — WHEN the export inputs produce byte-identical library files,
THE SYSTEM SHALL NOT bump the library version.

**FR-049 (Must)** — THE SYSTEM SHALL expose recognition through the `UltronVoice` library as
`Wake`, `Command`, `Timeout` and `Error` events, and SHALL NOT drive any output pin.

**FR-050 (Must)** — THE SYSTEM SHALL ship a minimal example sketch that compiles for
`esp32:esp32:XIAO_ESP32S3` and prints the event contract lines.

**FR-051 (Must)** — THE SYSTEM SHALL perform capture processing, training and export locally,
with no network access requirement.

**FR-052 (Should)** — THE SYSTEM SHALL expose exactly three pipeline commands
(`collect`, `train`, `export`) plus the `listen` device-review command, the
`dataset export/import` utility and version/help.

**FR-053 (Must)** — WHEN `ultron dataset export` runs, THE SYSTEM SHALL write one zip archive
containing the dataset tree, so recordings survive worktree cleanup.

**FR-054 (Must)** — WHEN `ultron dataset import <zip>` runs, THE SYSTEM SHALL restore the dataset
tree under `--dest`, refusing to overwrite existing files unless `--force` is given.

**FR-055 (Must)** — WHEN `ultron listen --seconds N` runs, THE SYSTEM SHALL stream the XIAO
console for N seconds and print every `EVT`/`DBG` line, with `--evt-only`, `--id <id>`, `--raw`
and `--log` options for review.

## Contracts

### Batch capture protocol (US-011)

Newline-terminated ASCII, raw PCM payload:

```text
host → device : BATCH <label> <count> <seconds>\n
device → host : READY\n
device → host : CLIP <n> <bytes>\n     followed by <bytes> of int16 little-endian PCM @16 kHz
host → device : ACK\n
device → host : DONE <n>\n
either        : ERR <code>\n
host → device : RETRY\n                (discard the take and record it again)
```

The host owns WAV framing, naming and validation; the device only captures.

### Event contract (US-014)

```text
EVT WAKE conf=<0.00..1.00> t_ms=<int>
EVT CMD id=<registry-id> class=<index> conf=<0.00..1.00> t_ms=<int>
EVT TIMEOUT t_ms=<int>
EVT ERROR code=<TOKEN>
DBG pred=<class> conf=<0.00..1.00> t_ms=<int>
```

## Non-Functional Requirements

**NFR-012 (Latency)** — One inference window on the XIAO SHALL complete in ≤ 400 ms.

**NFR-013 (Memory)** — The int8 model SHALL be ≤ 100 KB and the TFLM arena ≤ 150 KB; the firmware
SHALL fit the XIAO flash budget.

**NFR-014 (Parity)** — PyTorch and the exported int8 TFLite SHALL agree on ≥ 99% of the parity
sample's argmax labels.

**NFR-015 (Reproducibility)** — Training and export SHALL be reproducible from seed 43, the
dataset counts and the pinned tool versions recorded in the PR description.

**NFR-016 (Surface)** — The CLI SHALL expose no pipeline command other than `collect`, `train`
and `export`; `listen` (device review) and `dataset export/import` are the retained utilities.

## Constraints

- Device: XIAO ESP32S3 Sense only; PDM mic; 16 kHz / 16-bit / mono.
- Python 3.11+; `uv` workspace (`cli/`, `model/`); PyTorch for training; ONNX → onnx2tf →
  TensorFlow for conversion (build-time only).
- Arduino library built with `arduino-cli`; no cloud services.
- `dataset/`, `build/` and generated model bytes stay gitignored.

## Decisions

| ID | Decision | Rationale |
|---|---|---|
| D-014 | The CLI is exactly `collect` / `train` / `export` | *The owner asked for the shortest loop that still reaches the device.* |
| D-015 | Default class set is `wake`, `noise`, `la`, `lb` | *Prove the loop with two commands; grow it later through the same steps.* |
| D-016 | The library emits events only; no relays | *Actuation is application code and changes per installation.* |
| D-017 | Device batch streams PCM over USB serial | *No SD-card dependency; the host is already attached during capture.* |
| D-018 | Flashing is a documented `arduino-cli` recipe | *Keeps the CLI at three commands.* |
| D-019 | The fresh hold-out is an optional report | *v1 favors a short loop; the metric is still printed when `dataset/holdout/` exists.* |
| D-020 | Old specs are archived, IDs continue globally | *History stays readable; no numbering collisions.* |
| D-021 | Synthetic data and VAD are removed; offline augmentation defaults to a 70% mix | *Fixed clips from the target mic are the base; `train` multiplies them deterministically unless `--no-augment` is passed.* |

## Implementation FAQ

**Q-016: How are host clips segmented?**
A: **Resolved.** Fixed `--seconds` (default 2 s) per clip with a countdown; no VAD.

**Q-017: How does device capture transport audio?**
A: **Resolved.** Raw PCM over USB serial (D-017); no SD card.

**Q-018: Does v1 ship a flashing command?**
A: **Resolved.** No; a documented `arduino-cli compile/upload` recipe (D-018).

**Q-019: Is the fresh hold-out mandatory?**
A: **Resolved.** No; optional report when `dataset/holdout/` exists (D-019).

**Q-020: Do requirement IDs restart at FR-001?**
A: **Resolved.** No; IDs are global, so v1 starts at FR-039 (D-020).

## Success Metrics

- 20 host clips and 20 device clips per label exist for `la` and `lb`, all valid.
- `ultron train` and `ultron export` complete in one run each; parity ≥ 99%.
- The example sketch compiles, flashes, and prints `EVT WAKE` then `EVT CMD id=la`.
- `ultron --help` lists exactly `collect`, `train`, `export`, `listen` and `dataset export/import`.
- `dataset export` → `dataset import` round-trips every recorded WAV.

## Risks

| Risk | Mitigation |
|---|---|
| Fixed 2 s clips clip long phrases | `--seconds` is adjustable; phrases are ≤ 2 s by registry design |
| Serial PCM drops bytes at high rates | Capture protocol carries byte counts; host validates length and retries the clip |
| Small dataset overfits | Class weights, early stopping, optional hold-out report |
| Library drift from the model | Export always refreshes the library and bumps the version (FR-047) |
| Deleting code breaks imports | PR 1 updates tests and runs the full suite before merge |

## Confirm before building

No implementation before `tasks:approved`. The implementing agent restates FR-039…FR-055,
NFR-012…NFR-016 and US-010…US-015 before starting, and stops if any owner decision above is
reopened.
