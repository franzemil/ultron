"""Offline augmentation tests (opt-in `ultron train --augment`)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from ultron.augment import build_augmented
from ultron.dataset import write_wav


def tone(seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (rng.standard_normal(16000) * 4000).astype(np.int16)


def test_builds_variants_and_is_deterministic(tmp_path: Path) -> None:
    src = tmp_path / "originals" / "la" / "la_dev_01.wav"
    write_wav(src, tone())

    first = build_augmented(tmp_path, seed=42, variants=3)
    assert first == {"clips": 1, "written": 3, "skipped": 0}
    files = sorted((tmp_path / "augmented" / "la").glob("*.wav"))
    assert len(files) == 3
    bytes_first = {p.name: p.read_bytes() for p in files}

    second = build_augmented(tmp_path, seed=42, variants=3)
    assert second == {"clips": 1, "written": 0, "skipped": 3}

    forced = build_augmented(tmp_path, seed=42, variants=3, force=True)
    assert forced["written"] == 3
    assert {p.name: p.read_bytes() for p in files} == bytes_first


def test_variants_keep_the_audio_contract(tmp_path: Path) -> None:
    src = tmp_path / "originals" / "wake" / "wake_dev_01.wav"
    write_wav(src, tone())
    build_augmented(tmp_path, variants=4)
    for wav in (tmp_path / "augmented" / "wake").glob("*.wav"):
        with wave.open(str(wav), "rb") as w:
            assert w.getframerate() == 16000
            assert w.getsampwidth() == 2
            assert w.getnchannels() == 1
            assert w.getnframes() == 16000
