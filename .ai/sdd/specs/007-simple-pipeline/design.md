# Design — 007 Simple Pipeline (v1)

## Executive summary

Keep the proven core and delete everything around it. The proven core is: **shared C MFCC**
(`dsp/mfcc.c`), the **PyTorch KWS model** (`model/`), the **int8 export chain** (`onnx2tf` +
parity), and the **UltronVoice Arduino library** (PDM → features → TFLM → state machine). The new
surface in front of it is three Typer commands:

- `ultron collect` — host or XIAO batch capture, writing dataset clips directly;
- `ultron train` — validate → features → train → thresholds, one process;
- `ultron export` — checkpoint → int8 TFLite → parity → refresh the Arduino library.

The library stops at events. Relays, playback clips, synthetic data, augmentation, VAD, the
companion board, the bench and the Edge Impulse key are removed from the tree (see
[Removed surface](#removed-surface)).

## Requirements mapping

| FR / NFR / US | Design section |
|---|---|
| FR-039, FR-040, FR-042, US-010 | [Host batch capture](#host-batch-capture) |
| FR-041, FR-040, US-011 | [Device batch capture](#device-batch-capture), [protocol](#batch-protocol) |
| FR-043, FR-044, FR-045, US-012 | [Training](#training) |
| FR-046, FR-047, FR-048, US-013 | [Export and library refresh](#export-and-library-refresh) |
| FR-049, FR-050, US-014 | [Library and example](#library-and-example) |
| FR-051 | [Local-only](#local-only) |
| FR-052, NFR-016 | [CLI](#cli) |
| FR-053, FR-054, US-015 | [Dataset zip utility](#dataset-zip-utility) |
| FR-055 | [CLI](#cli), [Library and example](#library-and-example) |
| NFR-012, NFR-013 | [Library and example](#library-and-example) |
| NFR-014 | [Export and library refresh](#export-and-library-refresh) |
| NFR-015 | [Reproducibility](#reproducibility) |

## CLI

```
ultron
├── collect   --label L --count N [--source host|device] [--seconds 2] [--device …] [--out …]
├── train     [--labels wake,noise,la,lb] [--seed 42] [--epochs 300]
├── export    [--checkpoint build/checkpoint.pt] [--features build/features.npz]
├── listen    [--seconds 120] [--port …] [--evt-only] [--raw] [--log FILE]
└── dataset
    ├── export [dataset] [--out dataset_export.zip]
    └── import <zip> [--dest dataset] [--force]
```

Three pipeline commands plus the `listen` device-review utility and the retained
`dataset export/import` utility (the other sub-apps are gone). Shared options resolve to
`dataset/originals`, `build/` and `model/` defaults so the documented recipe needs no flags.

Implementation: `cli/src/ultron/cli.py` holds the Typer app; the heavy imports stay inside the
command bodies (`torch` only in `train`, `onnx2tf`/`tensorflow` only in `export`) so `--help` and
`collect` stay light.

## Data layout

```text
dataset/
  originals/<label>/{label}_{mic}_{nn}.wav   # mic ∈ {local, dev}; 16k/16-bit/mono
  holdout/<label>/*.wav                      # optional
build/
  features.npz  checkpoint.pt  model.onnx  model_int8.tflite  parity_report.md
model/
  registry.json     # phrase catalog (unchanged source of truth)
  thresholds.json   # written by train
```

The tree is the labeling — no manifest. `collect` writes only into `originals/<label>/`; nothing
else can be training input.

## Dataset zip utility

`ultron dataset export|import` (existing `dataset.export_zip`/`import_zip`) is retained as the
data-safety path (FR-053, FR-054):

- `export` walks the dataset root and writes one zip (default `dataset_export.zip`), including
  `originals/` and `holdout/`; `build/` is never included.
- `import` restores the archive under `--dest` (default `dataset/`), skipping existing files unless
  `--force` is given; it never deletes anything.
- Round-trip is byte-identical; `tests/test_dataset_zip.py` stays and covers it.

## Device review
`ultron listen --seconds 120` wraps the stdlib serial reader (`esp32_console.py`) and prints
timestamped lines from the XIAO: `DBG pred=` per window plus `EVT WAKE/CMD/TIMEOUT/ERROR`
(FR-055). `--port` defaults to the first USB serial device; `--evt-only` hides prediction lines,
`--id la` keeps wake/timeout/error plus only that command id, `--raw` drops timestamps and
`--log` also writes the raw lines. A silent port exits non-zero — it is a hung/absent board,
never an empty room.

## Host batch capture

`cli/src/ultron/record.py` is rewritten around one loop (US-010):

1. Resolve the label (argument or interactive pick from `registry.json`).
2. For each of `--count` takes: 2 s countdown → record `--seconds` with `sounddevice`
   (`samplerate=16000`, `channels=1`, `dtype=int16`) → trim/pad to the fixed length → ask
   accept / redo (`r`) / skip (`s`).
3. Write `{label}_local_{nn}.wav` with the stdlib `wave` module; `nn` is the next free sequence.
4. Validate each written clip (rate/width/channels) before accepting it; print progress
   `clip 7/20`.

No Silero VAD, no long-take splitting, no `imageio-ffmpeg` resampling: the sounddevice stream is
requested at 16 kHz and the clip length is fixed. If the device rejects 16 kHz, the command fails
with the device name instead of silently resampling.

## Device batch capture

One sketch (`devices/esp32/batch_recorder/batch_recorder.ino`) and one host driver
(`cli/src/ultron/device_record.py`):

- The sketch owns PDM capture only: `pdm_capture.h` already provides the 16 kHz int16 path used by
  the library.
- The host sends `BATCH <label> <count> <seconds>` and then handshakes per clip (see the protocol
  in requirements).
- The host frames the PCM into WAV with the same writer used by host capture, so both sources are
  byte-compatible (FR-040).
- On a length mismatch or `ERR`, the host discards the partial take, retries once, then exits
  non-zero naming the last good clip (FR-045).
- If the board is running `ultron_voice`, the host prompts to flash `batch_recorder` (compile →
  upload via `arduino-cli`), waits for the reboot and retries once. `--flash/--no-flash` answers
  the prompt up front (`--flash` is what non-interactive runs use).
- USB serial runs at 115200 baud (native USB-CDC ignores the nominal rate;
  32 KB/s of PCM has ample headroom because each take is buffered).

No SD card is used (D-017): it removes the filesystem, the download step and the second source of
truth.

## Training

`cli/src/ultron/train.py` becomes one command that calls existing library code in order:

1. **Validate** — every clip under the selected labels must be 16 kHz/16-bit/mono (existing
   `dataset.validate`); failures abort with the file list.
2. **Features** — `ultron.features.build_archive` walks `originals/` (and optional `holdout/`),
   extracts MFCC with the shared C binding (same `dsp/mfcc.c` vendored into the library), and
   writes `build/features.npz`. Synthetic/augmented inputs no longer exist.
3. **Class set** — `--labels` if given, else `wake,noise,la,lb` (FR-044); it must be a subset of
   the labels present on disk and must include `wake`/`noise`.
4. **Train** — existing `ultron_model.train.run_training`: deterministic split, class weights,
   early stopping, seed 42. Writes `build/checkpoint.pt`, `build/train_report.json` and
   `build/holdout_report.md` (only when a hold-out exists).
5. **Thresholds** — existing sweep writes `model/thresholds.json` for the trained classes only.

No `--with-synthetic`, no `features` command, no `train run/sweep` split. Intermediate artifacts
remain on disk so `export` can fail without retraining.

## Export and library refresh

`cli/src/ultron/export.py` wraps the existing `ultron_model.export.run_export` and then
`ultron.esp32lib.refresh` (both already implemented):

1. PyTorch → ONNX (`opset 17`, batch 1).
2. ONNX → TFLite via `onnx2tf` (TensorFlow build-time only).
3. Full-int8 quantization with training features as the representative dataset.
4. Parity: PyTorch vs int8 argmax on a deterministic sample; **fail below 99%** (FR-046,
   NFR-014). `parity_report.md` is written either way.
5. Refresh the library: render `ultron_config.h` (thresholds + frozen class order + registry
   subset), `model_data.h` (flatbuffer bytes), copy vendored `mfcc.c/h`; bump
   `library.properties` only when files changed (FR-047, FR-048).
6. Print class order, model size, parity and the new library version.

Float16 and the host `ultron infer` test are dropped: one target, one artifact.

## Library and example

`devices/esp32/libraries/UltronVoice` keeps the pipeline (`pdm_capture.h` → `ultron_features*` →
`dsp/mfcc.c` → `ultron_infer*` → `ultron_state_machine*`) and the public `UltronVoice` class.
Changes:

- Remove `Options.wakeClipMs`, `Options.commandClipMs` and the playback-overlap discard logic.
- Remove `Options.selftest` and `ultron_selftest.h`.
- Keep `begin()` / `poll(Event&)` / `stats()` / `console()`; the console prints the event contract
  and one `DBG pred=` line per window.
- The state machine keeps `WAKE_LISTEN → LISTENING → (Command|Timeout) → WAKE_LISTEN`; only the
  playback timing disappears.

The example sketch (`devices/esp32/ultron_voice/ultron_voice.ino`) becomes ~25 lines: `begin()`,
`poll()`, print the event. No pin map, no `onCommand` relay seam, no `outputs.cpp`.

## Device schedule and feedback

The example sketch runs the offline schedule (owner amendment 2026-11-28):

```text
idle → "hey ultron" → play "Escuchando" → 5 s window → CMD → play "Ejecutado" → idle
```

- Clips: `assets/escuchando.wav` (441 ms) and `assets/ejecutado.wav` (468 ms), embedded in
  `devices/esp32/ultron_voice/clips.h` by `scripts/gen_feedback_clips.py`; no runtime TTS.
- Output: MAX98357A on **I2S1** (BCLK GPIO3, LRC GPIO4, DIN GPIO5); the PDM mic keeps I2S0.
- On `Wake`, the sketch plays the clip, then calls `voice.flushCapture()` and
  `voice.restartListeningWindow()`: the device never classifies its own speaker and the full
  5 s window starts at playback end.
- On `Command`, it plays "Ejecutado" and flushes before returning to idle.
- Playback blocks `poll()`, which is why the flush is explicit; the next window needs 2 s of
  fresh audio before the first classification.

## Removed surface

| Area | Removed |
|---|---|
| CLI | `augment`, `synth`, `dataset ingest/validate/dcfix/retag-pi`, `record-long`, `record-split`, `split`, `features`, `clean`, `config`, `esp32 *` sub-app, `infer` |
| Python | `augment.py`, `noise.py`, `synth.py`, `tts.py`, `split.py`, `record_long.py`, `config.py`, `clean.py`, `esp32_bench.py`, `esp32_commands.py`, `esp32_deploy.py`, `esp32_placeholder.py` |
| Firmware | `power_probe/`, `spike_audio/`, `wav_recorder/` (replaced), `ultron_selftest.h`, relay/audio-feedback code |
| Data | `dataset/synthetic/`, `dataset/augmented/` producers; Silero VAD and `imageio-ffmpeg` deps |
| Specs | active 001/002/003/006 (moved to `.ai/sdd/archive/specs/`), `CRITICAL-PATH.md` |

Kept but trimmed: `dataset.py` (validate + registry), `features.py` (archive), `esp32lib.py`,
`esp32_config.py`, `esp32_model.py`, `esp32_console.py` (serial), `logging.py`.

## Reproducibility

Seed 42 is the default everywhere; `train_report.json` records seed, class set, per-label clip
counts, split hash and tool versions. The PR description carries the same counts (NFR-015).
`CHANGELOG.md` remains generated from PRs.

## Local-only

Training and export run locally; the only optional network access is the first `uv sync` fetching
pinned packages. No Edge Impulse key, no cloud upload, no runtime network (FR-051).

## Verification strategy

- **Unit/host**: `pytest` — dataset validation, dataset zip round-trip, features, DSP parity
  (`test_dsp_parity.py`), train smoke, export smoke, ESP32 feature/state-machine host tests.
- **End-to-end on host**: `collect` 20 host clips per label → `train` → `export`; assert the
  library version bumped once and a second export is a no-op.
- **Device**: `arduino-cli compile --fqbn esp32:esp32:XIAO_ESP32S3`, flash, then the US-014
  script (wake + `la` + `lb` + timeout) checking the event lines and NFR-012 window timing.

## Technical decisions

| ID | Decision | Rationale |
|---|---|---|
| TD-014 | Fixed-length clips instead of VAD segmentation | *One recording path, no ML dependency, matches the 2 s inference window.* |
| TD-015 | Host owns WAV framing in device capture | *One WAV writer, identical clips from both sources.* |
| TD-016 | Export is the only library writer | *A flashed board can never disagree with the artifacts (already true today).* |
| TD-017 | Keep int8 only | *Single target; float16 had no consumer after the Pi removal.* |

## Risks

| Risk | Mitigation |
|---|---|
| USB serial framing errors | Byte counts + retry + non-zero exit; no silent truncation |
| Host mic refuses 16 kHz | Fail with the device name; no hidden resampling |
| Over-deletion breaks imports | PR 1 deletes and fixes in the same change; full suite gates the merge |
| Parity gate blocks export on a bad train | Explicit failure and report; retrain is one command |
