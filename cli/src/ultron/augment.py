"""Offline augmentation for the v1 pipeline (opt-in via ``ultron train --augment``).

The device clips are the expensive asset, so ``--augment`` multiplies them with
deterministic, label-preserving variants before training:

    gain_low    -6 dB
    gain_high   +5 dB (clipped)
    noise       white noise at ~20 dB SNR
    shift       ±150 ms time shift, zero-filled

Variants live under ``dataset/augmented/<label>/aug_<stem>_<tag>.wav`` and are
only read when training asks for them; ``originals/`` stays the source of truth
and the fresh hold-out is never augmented.

Same seed + same inputs ⇒ identical bytes (the generator is seeded per clip
name), so a run is reproducible.
"""

from __future__ import annotations

import hashlib
import wave
from pathlib import Path

import numpy as np

from ultron.dataset import SAMPLE_RATE, write_wav

AUGMENTED = "augmented"
VARIANTS = ("gain_low", "gain_high", "noise", "shift")


def _read_int16(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getsampwidth(), w.getnchannels()) != (SAMPLE_RATE, 2, 1):
            raise ValueError(f"{path}: expected 16 kHz/16-bit/mono")
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.int16)


def _variant(samples: np.ndarray, tag: str, rng: np.random.Generator) -> np.ndarray:
    x = samples.astype(np.float32)
    if tag == "gain_low":
        return np.clip(x * 0.5, -32768, 32767).astype(np.int16)
    if tag == "gain_high":
        return np.clip(x * 1.8, -32768, 32767).astype(np.int16)
    if tag == "noise":
        rms = float(np.sqrt(np.mean(x * x))) or 1.0
        noise = rng.normal(0.0, rms / 10.0, size=x.shape)
        return np.clip(x + noise, -32768, 32767).astype(np.int16)
    if tag == "shift":
        amount = int(SAMPLE_RATE * 0.15) * (1 if rng.random() < 0.5 else -1)
        out = np.zeros_like(samples)
        if amount > 0:
            out[amount:] = samples[:-amount]
        elif amount < 0:
            out[:amount] = samples[-amount:]
        else:
            out[:] = samples
        return out
    raise ValueError(f"unknown variant: {tag}")


def build_augmented(
    dataset_root: Path | str = "dataset",
    *,
    seed: int = 42,
    variants: int = len(VARIANTS),
    force: bool = False,
) -> dict:
    """Create augmented clips under ``<dataset>/augmented/<label>/``.

    Returns ``{"clips": n_originals, "written": n_variants, "skipped": n}``.
    Existing variants are skipped unless ``force=True``.
    """
    root = Path(dataset_root)
    originals = root / "originals"
    if not originals.is_dir():
        raise ValueError(f"no originals directory: {originals}")
    tags = VARIANTS[: max(1, min(variants, len(VARIANTS)))]

    written = 0
    skipped = 0
    clips = 0
    for label_dir in sorted(p for p in originals.iterdir() if p.is_dir()):
        label = label_dir.name
        out_dir = root / AUGMENTED / label
        for src in sorted(label_dir.glob("*.wav")):
            clips += 1
            digest = hashlib.sha256(f"{seed}|{src.name}".encode()).digest()
            rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
            samples = _read_int16(src)
            for tag in tags:
                out = out_dir / f"aug_{src.stem}_{tag}.wav"
                if out.exists() and not force:
                    skipped += 1
                    continue
                write_wav(out, _variant(samples, tag, rng))
                written += 1
    return {"clips": clips, "written": written, "skipped": skipped}
