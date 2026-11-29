"""Feature extraction → feature archive (spec 007).

The archive is built from ``dataset/originals/`` with the shared C MFCC. These
tests run on generated fixtures and never touch the real dataset.

Windowing paths:
  2.5 s → 2 windows (0 s, 0.5 s)      3.2 s → 3 windows (0 s, 0.5 s, 1.0 s)
  2.0 s → 1 window (exact fit)        <2 s  → 1 zero-padded window
"""

from __future__ import annotations

import hashlib
import shutil
import wave
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

import ultron.features as features_mod
from ultron.features import FeaturesError, build_archive

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
SAMPLE_RATE = 16000
WINDOW_FRAMES = 100
NUM_COEFFS = 13


def write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.astype("<i2").tobytes())


def tone(seed: int, seconds: float) -> np.ndarray:
    """Deterministic int16 clip (seeded): two sines + noise, full scale."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    sig = (
        0.4 * np.sin(2 * np.pi * (180 + seed * 37) * t)
        + 0.3 * np.sin(2 * np.pi * (900 + seed * 11) * t)
        + 0.2 * rng.standard_normal(t.size)
    )
    return (np.clip(sig, -1.0, 1.0) * 32767).astype(np.int16)


def build_fixture_dataset(root: Path) -> None:
    write_wav(root / "originals/wake/wake_local_01.wav", tone(1, 2.5))  # 2 rows
    write_wav(root / "originals/wake/wake_local_02.wav", tone(2, 0.8))  # 1 padded
    write_wav(root / "originals/noise/noise_local_01.wav", tone(3, 3.2))  # 3 rows
    write_wav(root / "originals/la/la_local_01.wav", tone(4, 2.0))  # 1 exact row
    write_wav(root / "originals/lb/lb_local_01.wav", tone(5, 1.5))  # 1 padded
    # hold-out is structurally excluded (isolation by location)
    write_wav(root / "holdout/lb/lb_local_99.wav", tone(7, 2.2))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    root = tmp_path / "dataset"
    build_fixture_dataset(root)
    return root


def test_features_builds_archive(dataset: Path, tmp_path: Path) -> None:
    out = tmp_path / "build" / "features.npz"
    build_archive(dataset, out)

    with np.load(out) as arch:
        assert set(arch.files) == {"features", "labels", "paths", "split_hash"}
        feats = arch["features"]
        assert feats.dtype == np.float32
        assert feats.shape == (8, WINDOW_FRAMES, NUM_COEFFS)
        assert not np.isnan(feats).any()

        labels = arch["labels"].tolist()
        paths = arch["paths"].tolist()
        assert len(labels) == len(paths) == 8

        for label, path in zip(labels, paths):
            assert label == path.split("/")[1]

        assert all(p.startswith("originals/") for p in paths)
        assert not any("holdout" in p for p in paths)
        assert len(arch["split_hash"].item()) == 64

    assert Counter(labels) == {"wake": 3, "noise": 3, "la": 1, "lb": 1}


def test_windowing_and_padding(dataset: Path, tmp_path: Path) -> None:
    out = tmp_path / "features.npz"
    build_archive(dataset, out)
    with np.load(out) as arch:
        counts = Counter(arch["paths"].tolist())
    assert counts["originals/wake/wake_local_01.wav"] == 2
    assert counts["originals/noise/noise_local_01.wav"] == 3
    assert counts["originals/la/la_local_01.wav"] == 1
    assert counts["originals/wake/wake_local_02.wav"] == 1
    assert counts["originals/lb/lb_local_01.wav"] == 1


def test_rerun_is_byte_identical(dataset: Path, tmp_path: Path) -> None:
    out = tmp_path / "features.npz"
    build_archive(dataset, out)
    first = sha256_file(out)
    build_archive(dataset, out)
    assert sha256_file(out) == first

    out2 = tmp_path / "features_again.npz"
    build_archive(dataset, out2)
    assert sha256_file(out2) == first


def test_split_hash_tracks_the_row_manifest(dataset: Path, tmp_path: Path) -> None:
    out_a = tmp_path / "a.npz"
    out_b = tmp_path / "b.npz"
    build_archive(dataset, out_a)
    build_archive(dataset, out_b)
    with np.load(out_a) as a, np.load(out_b) as b:
        assert a["split_hash"].item() == b["split_hash"].item()

    write_wav(dataset / "originals/lb/lb_local_02.wav", tone(9, 2.1))
    out_c = tmp_path / "c.npz"
    build_archive(dataset, out_c)
    with np.load(out_a) as a, np.load(out_c) as c:
        assert c["split_hash"].item() != a["split_hash"].item()


def test_holdout_never_enters_the_archive(dataset: Path, tmp_path: Path) -> None:
    out = tmp_path / "h.npz"
    build_archive(dataset, out)
    with np.load(out) as arch:
        assert not any("holdout" in p for p in arch["paths"].tolist())


def test_augmented_ratio_caps_the_mix(dataset: Path, tmp_path: Path) -> None:
    for i in range(8):
        write_wav(dataset / f"augmented/la/aug_la_{i:02d}.wav", tone(30 + i, 2.0))
    out = tmp_path / "mix.npz"
    summary = build_archive(dataset, out, include_augmented=True, augmented_ratio=0.70)
    with np.load(out) as arch:
        augmented = [p for p in arch["paths"].tolist() if p.startswith("augmented/")]
    originals = summary["n_rows"] - summary["augmented_rows"]
    assert summary["augmented_rows"] == len(augmented) == 2  # 1 original → 2 augmented ≈ 67%
    assert originals == 8  # the fixture's original windows


def test_augmented_only_when_requested(dataset: Path, tmp_path: Path) -> None:
    write_wav(dataset / "augmented/la/aug_la_dev_01_gain_low.wav", tone(21, 2.0))

    plain = tmp_path / "plain.npz"
    build_archive(dataset, plain)
    with np.load(plain) as arch:
        assert not any(p.startswith("augmented/") for p in arch["paths"].tolist())

    with_aug = tmp_path / "aug.npz"
    build_archive(dataset, with_aug, include_augmented=True)
    with np.load(with_aug) as arch:
        assert any(p.startswith("augmented/") for p in arch["paths"].tolist())


def test_nan_feature_row_fails_loudly(dataset: Path, tmp_path: Path, monkeypatch) -> None:
    class PaddedNaNMfcc:
        def __init__(self, sample_rate: int = SAMPLE_RATE) -> None:
            pass

        def compute(self, frame, ncoeffs: int = 13):
            if not frame.any():  # zero-padded tail of a short clip
                return [float("nan")] * ncoeffs
            return [0.0] * ncoeffs

        def compute_logmel(self, frame):
            if not frame.any():
                return [float("nan")] * 40
            return [0.0] * 40

        def close(self) -> None:
            pass

    monkeypatch.setattr(features_mod, "Mfcc", PaddedNaNMfcc)
    out = tmp_path / "features.npz"
    with pytest.raises(FeaturesError, match="NaN"):
        build_archive(dataset, out)
    assert not out.exists()


def test_corrupt_wav_fails_loudly(dataset: Path, tmp_path: Path) -> None:
    shutil.copy(FIXTURES / "corrupt" / "8bit.wav", dataset / "originals/la/la_bad_01.wav")
    with pytest.raises(FeaturesError, match="16000Hz/16bit/1ch"):
        build_archive(dataset, tmp_path / "features.npz")


def test_unknown_label_dir_fails_loudly(dataset: Path, tmp_path: Path) -> None:
    write_wav(dataset / "originals/unknown_label/x_01.wav", tone(10, 2.0))
    with pytest.raises(FeaturesError, match="unknown label"):
        build_archive(dataset, tmp_path / "features.npz")


def test_unlabeled_clip_at_source_root_fails_loudly(dataset: Path, tmp_path: Path) -> None:
    write_wav(dataset / "originals/stray.wav", tone(12, 2.0))
    with pytest.raises(FeaturesError, match="stray.wav"):
        build_archive(dataset, tmp_path / "features.npz")


def test_empty_dataset_fails_loudly(tmp_path: Path) -> None:
    empty = tmp_path / "dataset"
    empty.mkdir()
    with pytest.raises(FeaturesError, match="no wav clips"):
        build_archive(empty, tmp_path / "features.npz")
