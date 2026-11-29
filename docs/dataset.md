# Dataset — layout, validation and zip persistence

The dataset is a gitignored directory whose **tree is the labeling**:

```text
dataset/
  originals/<label>/{label}_{mic}_{nn}.wav   # mic ∈ {local, dev}; 16 kHz/16-bit/mono
  holdout/<label>/*.wav                      # optional fresh hold-out
```

- `originals/` is the only training input.
- `holdout/` never enters training or the feature archive. When it exists,
  `ultron train` scores it and sweeps thresholds; when it is absent, training
  uses documented default thresholds (0.80 threshold, 0.10 margin).

## Validation

`ultron collect` writes only valid clips; `ultron train` re-validates the whole
tree before extracting features and exits non-zero listing every offender
(wrong sample rate, bit depth, channel count or unreadable file). There is no
separate `dataset validate` command in v1.

## Keep recordings safe

Recordings are the expensive asset, so they can be zipped and restored:

```bash
uv run ultron dataset export                          # → dataset_export.zip
uv run ultron dataset export --out /tmp/u.zip
uv run ultron dataset import dataset_export.zip       # restore into dataset/
uv run ultron dataset import u.zip --dest /tmp/restore --force
```

- `export` walks the whole dataset directory (originals + holdout) and refuses
  to overwrite an existing zip.
- `import` never deletes; it skips existing files unless `--force` is given and
  guards against zip-slip paths.
- Round-trips preserve every WAV byte-for-byte
  (`tests/test_dataset_zip.py`).

## Command registry

`model/registry.json` remains the phrase catalog (wake + 10 commands + noise)
and the source of the `EVT CMD id=…` values. Training selects a subset with
`ultron train --labels …`; the registry is not rewritten per run.
