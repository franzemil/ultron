"""Feature extraction → feature archive (train step, first half).

Walks ``dataset/originals/<label>/`` and writes ``build/features.npz``: one
compressed NumPy archive holding the whole training set so PyTorch loads it in
one step — a float32 MFCC matrix, each row's label and source path, plus a
split hash so training's seeded split is reproducible.

Archive layout (keys written in this fixed order):

    features   : float32 (N, 100, 13) — one row per 2.0 s analysis window
    labels     : str (N,) — label of the source clip
    paths      : str (N,) — source path relative to the dataset root
    split_hash : str ()  — sha256 over the ordered row manifest

Dataset policy: ``originals/`` is the training set; ``holdout/`` is never
included (structural isolation by location, no flag to leak).

Windowing: 2.0 s windows (32000 samples) hopped by 500 ms (8000 samples).
Clips shorter than one window are zero-padded to a single full window — the
same way the device sees a short phrase inside its sliding window.

DC offset + NaN: features are computed on DC-offset-corrected samples (subtract
the mean, round half-to-even, clip to int16). Any NaN row fails loudly, naming
the file and window — no silent training on corrupt data.

Determinism: clips are visited in sorted order and zip entries carry a fixed
timestamp, so re-running over the same tree is byte-identical.
"""

from __future__ import annotations

import hashlib
import sys
import wave
import zipfile
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Optional

import numpy as np

from ultron.dataset import REGISTRY_IDS

try:  # pytest runs with pythonpath=["."] — the repo root is importable.
    from dsp.mfcc import Mfcc
except ImportError:  # pragma: no cover — only hit via the console script
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from dsp.mfcc import Mfcc

from ultron_model.profiles import DEFAULT_PROFILE, Profile, get_profile

SAMPLE_RATE = 16000
FRAME_LEN = 320                 # 20 ms frame
NUM_COEFFS = 13
WINDOW_FRAMES = 100             # 2.0 s analysis window
WINDOW_LEN = FRAME_LEN * WINDOW_FRAMES   # 32000 samples
HOP_LEN = 8000                  # 500 ms hop

# Dataset subdirectories that can feed the archive.
SOURCES = ("originals",)
AUGMENTED_SOURCE = "augmented"

_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
_ARCHIVE_KEYS = ("features", "labels", "paths", "split_hash")


class FeaturesError(RuntimeError):
    """Loud failure — no silent training on corrupt data."""


@dataclass(frozen=True)
class _Row:
    """One archive row: one analysis window of one source clip."""

    label: str
    path: str  # posix-style, relative to the dataset root
    start: int  # window start sample within the source clip
    features: np.ndarray  # (WINDOW_FRAMES, NUM_COEFFS) float32


def _load_wav(path: Path, rel: str) -> np.ndarray:
    """Read one clip as int16 samples, enforcing 16 kHz/16-bit/mono."""
    try:
        with wave.open(str(path), "rb") as w:
            framerate, sampwidth, channels = (
                w.getframerate(),
                w.getsampwidth(),
                w.getnchannels(),
            )
            if (framerate, sampwidth, channels) != (SAMPLE_RATE, 2, 1):
                raise FeaturesError(
                    f"{rel}: expected 16000Hz/16bit/1ch, "
                    f"got {framerate}Hz/{sampwidth * 8}bit/{channels}ch"
                )
            n_frames = w.getnframes()
            raw = w.readframes(n_frames)
    except wave.Error as exc:
        raise FeaturesError(f"{rel}: unreadable WAV ({exc})") from exc
    if n_frames == 0:
        raise FeaturesError(f"{rel}: empty clip (0 frames)")
    return np.frombuffer(raw, dtype="<i2").astype(np.int32)


def _dc_correct(samples: np.ndarray) -> np.ndarray:
    """Subtract the mean, round half-to-even, clip back to int16."""
    offset = samples.mean()
    return np.clip(np.rint(samples - offset), -32768, 32767).astype(np.int16)


def _window_starts(n_samples: int) -> list[int]:
    """Window start samples: 0, 500 ms, 1.0 s, ... while a full window fits."""
    if n_samples < WINDOW_LEN:
        return [0]
    last = n_samples - WINDOW_LEN
    return list(range(0, last + 1, HOP_LEN))


def _window_features(window: np.ndarray, mfcc: Mfcc, profile: Profile) -> np.ndarray:
    """(WINDOW_FRAMES, profile.coeffs) float32 for one window, via the C binding."""
    base = np.empty((WINDOW_FRAMES, profile.base_coeffs), dtype=np.float32)
    for i in range(WINDOW_FRAMES):
        frame = window[i * FRAME_LEN : (i + 1) * FRAME_LEN]
        if profile.feature == "logmel":
            base[i] = mfcc.compute_logmel(frame)
        else:
            base[i] = mfcc.compute(frame, ncoeffs=profile.base_coeffs)
    if profile.feature != "mfcc_delta":
        return base

    # Delta + delta-delta over the 100-frame window (N=2 regression).
    n = 2
    denom = 2.0 * sum(i * i for i in range(1, n + 1))
    delta = np.zeros_like(base)
    for t in range(WINDOW_FRAMES):
        for d in range(1, n + 1):
            prev = base[max(0, t - d)]
            nxt = base[min(WINDOW_FRAMES - 1, t + d)]
            delta[t] += d * (nxt - prev)
        delta[t] /= denom
    delta2 = np.zeros_like(base)
    for t in range(WINDOW_FRAMES):
        for d in range(1, n + 1):
            prev = delta[max(0, t - d)]
            nxt = delta[min(WINDOW_FRAMES - 1, t + d)]
            delta2[t] += d * (nxt - prev)
        delta2[t] /= denom
    return np.concatenate((base, delta, delta2), axis=1).astype(np.float32)


def collect_clips(
    dataset_root: Path | str = "dataset", *, include_augmented: bool = False
) -> list[tuple[str, Path]]:
    """Deterministic (label, path) list of clips under ``originals/``.

    ``include_augmented`` also reads ``augmented/<label>/`` (opt-in via
    ``ultron train --augment``). The tree is the labeling. Unlabeled clips
    directly under a source or unknown label directories fail loudly.
    """
    root = Path(dataset_root)
    clips: list[tuple[str, Path]] = []
    unknown: list[str] = []
    sources = SOURCES + ((AUGMENTED_SOURCE,) if include_augmented else ())

    for source in sources:
        base = root / source
        if not base.is_dir():
            continue
        stray = sorted(base.glob("*.wav"))
        if stray:
            raise FeaturesError(
                f"unlabeled clip(s) directly under {source}/ (move them into a "
                f"label directory): {', '.join(p.name for p in stray)}"
            )
        for label_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            label = label_dir.name
            if label not in REGISTRY_IDS:
                unknown.append(f"{source}/{label}")
                continue
            for wav in sorted(label_dir.rglob("*.wav")):
                clips.append((label, wav))

    if unknown:
        raise FeaturesError(
            "unknown label dir(s) under the dataset (not in model/registry.json): "
            f"{', '.join(sorted(unknown))}; valid labels: "
            f"{', '.join(sorted(REGISTRY_IDS))}"
        )

    clips.sort(key=lambda item: item[1].relative_to(root).as_posix())
    return clips


def _split_hash(rows: list[_Row]) -> str:
    """sha256 over the ordered row manifest — the split input fingerprint."""
    manifest = "".join(f"{r.label}\t{r.path}\t{r.start}\n" for r in rows)
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()


def save_npz_deterministic(path: Path, arrays: dict[str, np.ndarray]) -> None:
    """Write ``arrays`` as a compressed .npz with byte-reproducible output."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in _ARCHIVE_KEYS:
            buf = BytesIO()
            np.lib.format.write_array(buf, arrays[name], allow_pickle=False)
            info = zipfile.ZipInfo(f"{name}.npy", date_time=_ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, buf.getvalue())


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _clip_rows(
    root: Path, label: str, clip_paths, mfcc: Mfcc, profile: Profile
) -> tuple[list[_Row], list[str]]:
    """Rows for the given clips: DC-corrected profile features + NaN failures."""
    rows: list[_Row] = []
    nan_failures: list[str] = []
    for path in clip_paths:
        rel = path.relative_to(root).as_posix()
        samples = _dc_correct(_load_wav(path, rel))
        for start in _window_starts(len(samples)):
            if len(samples) < WINDOW_LEN:  # short clip: one padded window
                window = np.zeros(WINDOW_LEN, dtype=np.int16)
                window[: len(samples)] = samples
            else:
                window = samples[start : start + WINDOW_LEN]
            feats = _window_features(window, mfcc, profile)
            if np.isnan(feats).any():
                nan_failures.append(f"{rel} @ {start / SAMPLE_RATE:.2f}s")
                continue
            rows.append(_Row(label=label, path=rel, start=start, features=feats))
    return rows, nan_failures


def _nan_error(nan_failures: list[str]) -> FeaturesError:
    shown = nan_failures[:10]
    more = "" if len(nan_failures) <= 10 else f" (+{len(nan_failures) - 10} more)"
    return FeaturesError(
        "NaN feature row(s) — refusing to train on corrupt data: "
        f"{', '.join(shown)}{more}"
    )


def _open_mfcc() -> Mfcc:
    try:
        return Mfcc(SAMPLE_RATE)
    except Exception as exc:  # noqa: BLE001 — surface any build/load failure loudly
        raise FeaturesError(
            f"cannot load the shared C MFCC library (dsp/build/libmfcc.so): {exc}"
        ) from exc


def _cap_augmented(rows: list[_Row], ratio: float) -> list[_Row]:
    """Keep augmented rows to ``ratio`` of the training set, per label.

    Originals are always kept; augmented rows are evenly subsampled so the mix
    is ratio/(1-ratio) augmented:originals within each class (0.70 default).
    """
    if not 0.0 < ratio < 1.0:
        return rows
    by_label: dict[str, list[_Row]] = {}
    for row in rows:
        by_label.setdefault(row.label, []).append(row)

    kept: list[_Row] = []
    for label_rows in by_label.values():
        originals = [r for r in label_rows if not r.path.startswith(f"{AUGMENTED_SOURCE}/")]
        augmented = [r for r in label_rows if r.path.startswith(f"{AUGMENTED_SOURCE}/")]
        if not augmented or not originals:
            kept.extend(label_rows)
            continue
        target = min(len(augmented), int(round(len(originals) * ratio / (1.0 - ratio))))
        if target < len(augmented):
            picks = sorted({int(i) for i in np.linspace(0, len(augmented) - 1, target)})
            augmented = [augmented[i] for i in picks]
        kept.extend(originals)
        kept.extend(augmented)
    kept.sort(key=lambda r: (r.path, r.start))
    return kept


def build_archive(
    dataset_root: Path | str = "dataset",
    out_path: Path | str = "build/features.npz",
    mfcc: Optional[Mfcc] = None,
    *,
    profile: Profile | str = DEFAULT_PROFILE,
    include_augmented: bool = False,
    augmented_ratio: float = 0.70,
) -> dict:
    """Extract features for the whole training set → one deterministic .npz.

    Returns a summary dict (out path, clip/row counts, per-label counts, split
    hash, archive sha256). Raises FeaturesError loudly on format violations,
    unknown labels or NaN rows — and writes nothing in that case.
    """
    root = Path(dataset_root)
    out = Path(out_path)
    prof = get_profile(profile) if isinstance(profile, str) else profile

    clips = collect_clips(root, include_augmented=include_augmented)
    if not clips:
        raise FeaturesError(
            f"no wav clips found under {root}/originals — record first "
            "(`ultron collect --label <id> --count 20`)"
        )

    rows: list[_Row] = []
    nan_failures: list[str] = []
    own_mfcc = mfcc is None
    if own_mfcc:
        mfcc = _open_mfcc()

    try:
        for label, path in clips:
            clip_rows, nan = _clip_rows(root, label, [path], mfcc, prof)
            rows.extend(clip_rows)
            nan_failures.extend(nan)
    finally:
        if own_mfcc and mfcc is not None:
            mfcc.close()

    if nan_failures:
        raise _nan_error(nan_failures)

    if include_augmented:
        rows = _cap_augmented(rows, augmented_ratio)

    arrays = {
        "features": np.stack([r.features for r in rows]).astype(np.float32),
        "labels": np.array([r.label for r in rows], dtype=np.str_),
        "paths": np.array([r.path for r in rows], dtype=np.str_),
        "split_hash": np.array(_split_hash(rows), dtype=np.str_),
    }
    save_npz_deterministic(out, arrays)

    label_clips = Counter(label for label, _ in clips)
    label_rows = Counter(r.label for r in rows)
    return {
        "out": out,
        "n_clips": len(clips),
        "n_rows": len(rows),
        "augmented_rows": sum(1 for r in rows if r.path.startswith(f"{AUGMENTED_SOURCE}/")),
        "clips_per_label": dict(sorted(label_clips.items())),
        "rows_per_label": dict(sorted(label_rows.items())),
        "split_hash": arrays["split_hash"].item(),
        "sha256": _sha256_file(out),
        "bytes": out.stat().st_size,
    }


def extract_holdout(
    dataset_root: Path | str = "dataset",
    labels: Optional[set[str]] = None,
    mfcc: Optional[Mfcc] = None,
    *,
    profile: Profile | str = DEFAULT_PROFILE,
) -> dict:
    """Extract fresh hold-out windows from ``dataset/holdout/<label>/``.

    Optionally restricted to the trained class set. Missing hold-out raises
    FeaturesError — the caller decides whether that is fatal (v1: optional
    report).
    """
    root = Path(dataset_root)
    base = root / "holdout"
    prof = get_profile(profile) if isinstance(profile, str) else profile
    if not base.is_dir():
        raise FeaturesError(f"no fresh hold-out directory: {base}")

    rows: list[_Row] = []
    nan_failures: list[str] = []
    clip_counts: Counter[str] = Counter()
    unknown: list[str] = []
    own_mfcc = mfcc is None
    if own_mfcc:
        mfcc = _open_mfcc()
    try:
        for label_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            label = label_dir.name
            if label not in REGISTRY_IDS:
                unknown.append(f"holdout/{label}")
                continue
            if labels is not None and label not in labels:
                continue
            wavs = sorted(label_dir.rglob("*.wav"))
            if not wavs:
                continue
            clip_counts[label] = len(wavs)
            clip_rows, nan = _clip_rows(root, label, wavs, mfcc, prof)
            rows.extend(clip_rows)
            nan_failures.extend(nan)
    finally:
        if own_mfcc and mfcc is not None:
            mfcc.close()

    if nan_failures:
        raise _nan_error(nan_failures)
    if unknown:
        raise FeaturesError(
            "unknown label dir(s) under holdout/ (not in model/registry.json): "
            f"{', '.join(sorted(unknown))}"
        )
    if not rows:
        raise FeaturesError(f"no hold-out wav clips under {base}/<label>/")

    windows_per_label = Counter(r.label for r in rows)
    return {
        "features": np.stack([r.features for r in rows]).astype(np.float32),
        "labels": np.array([r.label for r in rows], dtype=np.str_),
        "paths": np.array([r.path for r in rows], dtype=np.str_),
        "windows_per_label": dict(sorted(windows_per_label.items())),
        "clips_per_label": dict(sorted(clip_counts.items())),
    }
