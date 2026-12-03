# ultron

Spanish voice-actuation **car manager** on a single target, the **Seeed XIAO ESP32S3 Sense**.
Say **"hey ultron"**, then a command (*"enciende luz alta"*, *"enciende luz baja"*).

**v1 is one short loop:**

```text
collect batch audio  →  train  →  export to the UltronVoice Arduino library
```

The library recognizes `wake`, `noise`, `la` and `lb` and emits events. Relays and any other
actuation are application code in your sketch — not part of this repo. PyTorch is the source of
truth; everything runs locally.

## Status

✅ **Spec 007 implemented (all gates approved).** Host tests and both Arduino
sketches are green; on-device batch capture and the flashed event check are the
remaining hardware steps.

## Target CLI

```bash
uv run ultron collect --label la --count 20                    # host mic batch
uv run ultron collect --label lb --count 20 --source device    # XIAO over USB serial
uv run ultron train                                            # 70% augmented mix by default
uv run ultron train --profile logmel40                         # selectable feature/model profile
uv run ultron train --no-augment                               # originals only
uv run ultron train --augment-ratio 0.70                       # explicit mix
uv run ultron benchmark                                        # accuracy/F1/ROC per profile
uv run ultron export                                           # int8 TFLite → UltronVoice library
uv run ultron listen --seconds 120                             # review wake/command on the XIAO

uv run ultron dataset export                                   # zip the recordings
uv run ultron dataset import dataset_export.zip                # restore them
```

Three pipeline commands plus `listen` (device review) and the dataset zip utility. More commands
are added later with the same three steps: `collect` → `train --labels …,<id>` → `export`.

## Layout

```text
cli/                         ultron CLI (collect, train, export, dataset zip)
model/                       PyTorch model + int8 export chain
dsp/                         shared C MFCC (host and device use the same bytes)
devices/esp32/
  libraries/UltronVoice/     the exported Arduino library (flatbuffer + config + MFCC)
  ultron_manager/            XIAO: voice + BLE client, sends commands
  ultron_worker/             SuperMini: relays + BLE, owns state (mapa de relés en docs/firmware.md)
  batch_recorder/            device batch capture sketch
apps/derbie-android/         native Android panel (BLE remote; fake transport for the emulator)
apps/mobile/                 App Inventor panel (design reference + working .aia)
dataset/                     recordings (gitignored)
build/                       checkpoints and TFLite artifacts (gitignored)
```

## Documents

| Artifact | Where |
|---|---|
| Product plan | [.ai/sdd/PLAN.md](.ai/sdd/PLAN.md) |
| Active spec (007) | [.ai/sdd/specs/007-simple-pipeline/](.ai/sdd/specs/007-simple-pipeline/) |
| Spec dashboard | [.ai/sdd/INDEX.md](.ai/sdd/INDEX.md) |
| Archived design (001/002/003/006) | [.ai/sdd/archive/specs/](.ai/sdd/archive/specs/) |
| Simplification proposal | [.ai/sdd/SIMPLIFY-PLAN.md](.ai/sdd/SIMPLIFY-PLAN.md) |

Method: [Spec-Driven Development](https://github.com/felipefontoura/spec-driven-development-book/blob/main/BOOK.en.md).
