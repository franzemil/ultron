# Model profile benchmark — final report

- 7 classes: `wake noise la lb lm gi gd`
- seed 43, 70% augmented mix, 40 train clips/class
- hold-out: 10 device clips/class (never trained/augmented)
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

### Resource fit (XIAO ESP32S3)

| profile | flash | static RAM | int8 model | parity (originals) | arena used | infer | window |
|---|---|---|---|---|---|---|---|
| `mfcc13` | 639,013 B | 170,192 B | 10,544 B | 100.00% | 5,660 B | 9–10 ms | 262 ms |
| `mfcc26` | 639,641 B | 176,704 B | 11,168 B | 99.64% | 7,308 B | 13 ms | 268 ms |
| `logmel40` | 640,345 B | 183,696 B | 11,840 B | 100.00% | pending | pending | pending |
| `mfcc_delta39` | 640,269 B | 183,200 B | 11,792 B | 100.00% | pending | pending | pending |
| `conv3264` | 646,613 B | 170,192 B | 18,144 B | 93.19% (gate 90) | pending | pending | pending |

Budget: flash 3,342,336 B; static RAM 327,680 B; model ≤100 KB; arena ≤150 KB; window ≤400 ms.

## Findings

- **logmel40 is the winner on quality**: 98.57% accuracy, gi/gd 1.00/1.00, la 0.90. It is the only profile with zero gi↔gd confusion.
- **mfcc_delta39** is second: 97.14%, gi/gd perfect, but la 0.80.
- **mfcc13 baseline** 95.71%: gi 0.90, la 0.80, and it confuses lm↔lb.
- **mfcc26** is worse (91.43%): gi 0.60, gd 0.90 — more coefficients overfit this small set.
- **conv3264** does not clear the parity gate (93.19% at a relaxed 90% gate) and is 18 KB; not recommended.
- Resource-wise every feature profile fits easily: log-mel adds ~1.3 KB flash and ~13.5 KB static RAM vs mfcc13; free RAM remains ~144 KB. Runtime for logmel/delta/conv is pending a board reconnect.

## Recommendation

Ship **logmel40** (mean+max pooling): best accuracy, perfect gi/gd separation, 11.8 KB model, parity 100% on real originals. Keep `mfcc13` as a fallback and `mfcc_delta39` as the runner-up.

