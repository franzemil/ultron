# Ultron — Product Plan (v1)

Ultron is a Spanish voice-actuation **car manager** on a single target, the **Seeed XIAO ESP32S3
Sense**: say **"hey ultron"**, then a command phrase. v1 deliberately ships only the loop that
turns recordings into a usable Arduino library.

```text
collect batch audio  →  train  →  export to the UltronVoice Arduino library
```

Owner decisions (2026-11-27): the previous milestone design (specs 001/002/003/006 — relays,
audio feedback, companion board, synthetic data, augmentation, bench, Edge Impulse) is archived;
the library emits events only, and actuation is application code outside this repo.

## Active spec

| # | Feature | Spec |
|---|---|---|
| 007 | Simple pipeline — batch capture (host + device), train, export to Arduino library | [`specs/007-simple-pipeline/`](specs/007-simple-pipeline/) |

Feature numbers come from the filesystem: highest prefix in `specs/` + 1. FR/NFR/US/D/Q IDs are
**global** and continue from the archived specs (v1 starts at FR-039, NFR-012, US-010, D-014,
Q-016) — history is never renumbered.

Archived design (historical record only): [`archive/specs/`](archive/specs/) — 001 can hear,
002 can think, 003 can act, 006 can act full, CRITICAL-PATH.

## The product loop

| Step | Command | Result |
|---|---|---|
| 1. Collect | `ultron collect --label la --count 20 [--source host\|device]` | 20 valid 16 kHz/16-bit/mono clips under `dataset/originals/la/` |
| 2. Train | `ultron train [--labels wake,noise,la,lb]` | `build/checkpoint.pt` + `model/thresholds.json` |
| 3. Export | `ultron export` | int8 TFLite + refreshed/versioned `devices/esp32/libraries/UltronVoice` |

Data safety utility: `ultron dataset export` / `ultron dataset import` zip and restore the
recordings. Device review: `ultron listen --seconds 120` streams the XIAO console (wake/command
lines).

## Scope

**In v1**

- Batch capture from the laptop mic and from the XIAO over USB serial.
- A 4-class model: `wake` ("hey ultron"), `noise`, `la` ("luz alta"), `lb` ("luz baja").
- One-command training with the shared C MFCC and optional hold-out report.
- One-command int8 export with a ≥ 99% parity gate and an automatic Arduino library refresh.
- An events-only `UltronVoice` library plus a minimal example sketch.

**Out of v1** (each has a one-line reason)

- Relays / actuation — application code, changes per installation.
- Audio feedback ("Escuchando") — not needed to prove recognition.
- Companion ESP32-S3 SuperMini / 9 channels — no actuation in v1.
- Synthetic data, augmentation, VAD splitting — fixed clips from the target mic are enough.
- Benchmark, power probe, self-test scores — the window timing is measured in the event log.
- Edge Impulse, Orange Pi, cross-target parity — single target.
- A flashing command — documented `arduino-cli` recipe keeps the CLI at three pipeline commands.

## Milestone

| Milestone | Goal | Exit criterion | Spec |
|---|---|---|---|
| **v1 — simple pipeline** | Recordings → model → Arduino library, nothing else | 20 valid clips/label exist for `la`/`lb` from host and device; `train` + `export` green with parity ≥ 99%; the example sketch recognizes wake + `la`/`lb` and prints events; `--help` shows only the 3 pipeline commands + `dataset export/import` | 007 |

## Dependencies

- Hardware: XIAO ESP32S3 Sense (+ USB cable) for device capture and flashing; a laptop mic for
  host capture.
- Host: macOS arm64, Python 3.11+, `uv`, `arduino-cli` with the `esp32` core.
- Export chain: `uv sync --extra export` (onnx2tf + TensorFlow, build-time only).

## Adding commands later

Every new command is the same three steps: `collect --label <id> --count N` → `train --labels
…,<id>` → `export`. No new code path, no new spec milestone; the registry in
`model/registry.json` remains the phrase catalog.
