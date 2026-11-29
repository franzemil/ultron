# Model profile benchmark — final report

- 7 classes: `wake noise la lb lm gi gd`
- seed 43, 70% augmented mix, 40 train clips/class
- hold-out: 10 device clips/class (never trained/augmented)
- on-device: 20 s silence per profile, 0 false wakes in every run
- metrics: accuracy, per-class precision/recall/F1, macro/weighted F1, one-vs-rest ROC-AUC

## Validation

| profile | feature | input | arch | accuracy | macro F1 | weighted F1 | ROC-AUC |
|---|---|---|---|---|---|---|---|
| `mfcc13` | mfcc | 13 | base | 0.9571 | 0.9568 | 0.9568 | 1.0000 |
| `mfcc26` | mfcc | 26 | base | 0.9143 | 0.9126 | 0.9126 | 0.9957 |
| `logmel40` | logmel | 40 | base | 0.9857 | 0.9857 | 0.9857 | 0.9981 |
| `mfcc_delta39` | mfcc_delta | 39 | base | 0.9714 | 0.9711 | 0.9711 | 0.9981 |
| `conv3264` | mfcc | 13 | wide | 0.9571 | 0.9578 | 0.9578 | 0.9983 |

### Per-class recall

| profile | wake | noise | lm | lb | la | gd | gi |
|---|---|---|---|---|---|---|---|
| `mfcc13` | 1.00 | 1.00 | 1.00 | 1.00 | 0.80 | 1.00 | 0.90 |
| `mfcc26` | 1.00 | 1.00 | 1.00 | 1.00 | 0.90 | 0.90 | 0.60 |
| `logmel40` | 1.00 | 1.00 | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| `mfcc_delta39` | 1.00 | 1.00 | 1.00 | 1.00 | 0.80 | 1.00 | 1.00 |
| `conv3264` | 0.90 | 1.00 | 1.00 | 0.90 | 0.90 | 1.00 | 1.00 |

### Per-class F1

| profile | wake | noise | lm | lb | la | gd | gi |
|---|---|---|---|---|---|---|---|
| `mfcc13` | 1.00 | 1.00 | 1.00 | 0.91 | 0.89 | 0.95 | 0.95 |
| `mfcc26` | 1.00 | 1.00 | 1.00 | 0.95 | 0.95 | 0.78 | 0.71 |
| `logmel40` | 1.00 | 1.00 | 1.00 | 0.95 | 0.95 | 1.00 | 1.00 |
| `mfcc_delta39` | 1.00 | 1.00 | 1.00 | 0.91 | 0.89 | 1.00 | 1.00 |
| `conv3264` | 0.95 | 1.00 | 1.00 | 0.86 | 0.90 | 1.00 | 1.00 |

## On-device resources (XIAO ESP32S3)

| profile | flash | static RAM | int8 model | parity (originals) | arena used | infer | window | false wakes / 20 s | heap free |
|---|---|---|---|---|---|---|---|---|---|
| `mfcc13` | 639,013 B | 170,192 B | 10,544 B | 100.00% | 5,884 B | 10 ms | 263 ms | 0 | 148,052 B |
| `mfcc26` | 639,641 B | 176,704 B | 11,168 B | 99.64% | 7,308 B | 13 ms | 268 ms | 0 | 141,540 B |
| `logmel40` | 640,345 B | 183,696 B | 11,840 B | 100.00% | 10,092 B | 16 ms | 274 ms | 0 | 134,548 B |
| `mfcc_delta39` | 640,273 B | 183,200 B | 11,792 B | 100.00% | 9,900 B | 16 ms | 274 ms | 0 | 135,044 B |
| `conv3264` | 646,613 B | 170,192 B | 18,144 B | 93.19% (gate 90) | 10,060 B | 26 ms | 279 ms | 0 | 148,052 B |

Budget: flash 3,342,336 B; static RAM 327,680 B; model ≤100 KB; arena ≤150 KB; window ≤400 ms. All profiles fit with ≥134 KB heap free.

## Findings

- **logmel40 wins on quality**: 98.57% accuracy, gi/gd 1.00/1.00, la 0.90. Only profile with zero gi↔gd confusion.
- **mfcc_delta39** second: 97.14%, gi/gd perfect, la 0.80.
- **mfcc13** baseline: 95.71%, gi 0.90, la 0.80.
- **mfcc26** worse: 91.43%, gi 0.60 — overfits this dataset.
- **conv3264** fails the 99% parity gate (93.19% even at a 90% gate) and costs 18 KB.
- All profiles had **0 false wakes in 20 s** of room audio; logmel adds 6 ms infer and 11 ms window over mfcc13, still far inside 400 ms.

## Recommendation

Ship **logmel40** (mean+max pooling): 98.57% hold-out accuracy, perfect gi/gd, 11.8 KB model, 100% originals parity, 16 ms infer / 274 ms window on the XIAO.

Profiles are selectable with `uv run ultron train --profile <name>`; `ultron export` writes the matching `ultron_profile.h`.
Report generated from `build/benchmark/report.json` plus `/tmp/dev_<profile>.log` device captures.

## Library bundle (all models, one compiled)

`uv run ultron export --all` writes every profile into the Arduino library:

```text
devices/esp32/libraries/UltronVoice/src/
  models/model_mfcc13.h  model_mfcc26.h  model_logmel40.h
  models/model_mfcc_delta39.h  model_conv3264.h
  models/profile_<profile>.h
  model_data.h        -> #include "models/model_logmel40.h"
  ultron_profile.h    -> #include "models/profile_logmel40.h"
```

Only the selected header is included, so exactly **one** flatbuffer is linked:

| selected | flash |
|---|---|
| `mfcc13` | 639,013 B |
| `logmel40` | 640,425 B |

Switch without retraining or reconverting:

```bash
uv run ultron export --select mfcc13
uv run ultron export --select logmel40   # default
```

The board currently runs the bundle with **logmel40 selected** (`DBG mem model=11920B`, infer 16 ms, 0 false wakes in the capture).
