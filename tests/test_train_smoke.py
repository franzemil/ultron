"""Training tests for v1 (spec 007): one command, optional hold-out, seed 42.

Fixtures are generated WAV trees, never the real dataset. The CLI path goes
through the shared C MFCC, so these tests also prove the feature → train →
thresholds chain end to end.
"""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from ultron.cli import app
from ultron.features import build_archive
from ultron_model import train as t8

SAMPLE_RATE = 16000
LABELS = ("wake", "noise", "la", "lb")
SEEDS = {"wake": 1, "noise": 2, "la": 3, "lb": 4, "gd": 5}
N_PER_LABEL = 8
HOLDOUT_PER_LABEL = 3

runner = CliRunner()


def write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.astype("<i2").tobytes())


def tone(seed: int, seconds: float = 0.6) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    sig = (
        0.4 * np.sin(2 * np.pi * (180 + seed * 37) * t)
        + 0.3 * np.sin(2 * np.pi * (900 + seed * 11) * t)
        + 0.2 * rng.standard_normal(t.size)
    )
    return (np.clip(sig, -1.0, 1.0) * 32767).astype(np.int16)


def build_dataset(root: Path, *, holdout: bool = True, extra: str | None = None) -> None:
    for label in LABELS:
        for i in range(N_PER_LABEL):
            write_wav(
                root / f"originals/{label}/{label}_local_{i:02d}.wav", tone(SEEDS[label])
            )
    if extra is not None:
        for i in range(3):
            write_wav(
                root / f"originals/{extra}/{extra}_local_{i:02d}.wav", tone(SEEDS[extra])
            )
    if holdout:
        for label in LABELS:
            for i in range(HOLDOUT_PER_LABEL):
                write_wav(
                    root / f"holdout/{label}/{label}_local_h{i}.wav",
                    tone(SEEDS[label] + 100 + i),
                )


def run_train(dataset: Path, build: Path, *extra: str):
    return runner.invoke(
        app,
        [
            "train",
            "--dataset", str(dataset),
            "--epochs", "2",
            "--out-checkpoint", str(build / "checkpoint.pt"),
            "--archive-out", str(build / "features.npz"),
            "--out-report", str(build / "train_report.json"),
            "--out-holdout-md", str(build / "holdout_report.md"),
            "--thresholds-out", str(build / "thresholds.json"),
            "--sweep-report", str(build / "sweep_report.json"),
            *extra,
        ],
    )


def test_train_end_to_end(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    build_dataset(dataset)
    build = tmp_path / "build"

    result = run_train(dataset, build)
    assert result.exit_code == 0, result.output
    assert (build / "checkpoint.pt").is_file()
    assert (build / "features.npz").is_file()
    assert (build / "train_report.json").is_file()
    assert (build / "holdout_report.md").is_file()

    report = json.loads((build / "train_report.json").read_text())
    assert set(report["class_order"]) == set(LABELS)
    assert report["holdout_fresh"] is not None
    assert report["dataset_counts"]["originals_per_label"] == {
        label: N_PER_LABEL for label in LABELS
    }

    thresholds = json.loads((build / "thresholds.json").read_text())
    assert set(thresholds) == {"wake", "margin_wake", "commands", "window_s"}
    assert set(thresholds["commands"]) == {"la", "lb"}


def test_without_holdout_uses_default_thresholds(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    build_dataset(dataset, holdout=False)
    build = tmp_path / "build"

    result = run_train(dataset, build)
    assert result.exit_code == 0, result.output
    assert not (build / "holdout_report.md").exists()

    report = json.loads((build / "train_report.json").read_text())
    assert report["holdout_fresh"] is None

    thresholds = json.loads((build / "thresholds.json").read_text())
    assert thresholds["wake"] == 0.80
    assert thresholds["margin_wake"] == 0.10
    for gate in thresholds["commands"].values():
        assert gate == {"threshold": 0.80, "margin": 0.10}


def test_missing_trained_label_fails_naming_it(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    build_dataset(dataset, holdout=False)
    build = tmp_path / "build"
    # lb has no clips -> the command must name it, not train a 3-class model.
    import shutil

    shutil.rmtree(dataset / "originals" / "lb")
    result = run_train(dataset, build)
    assert result.exit_code == 1
    assert "lb" in result.output


def test_seed_rerun_is_reproducible(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    build_dataset(dataset)
    reports = []
    for run in (1, 2):
        build = tmp_path / f"build_{run}"
        assert run_train(dataset, build).exit_code == 0
        reports.append((build / "train_report.json").read_text())
    assert reports[0] == reports[1]


def test_classes_filter_drops_unrequested_rows(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    build_dataset(dataset, holdout=False, extra="gd")
    archive = tmp_path / "features.npz"
    summary = build_archive(dataset, archive)
    assert "gd" in summary["clips_per_label"]

    report, _model, checkpoint = t8.run_training(
        archive,
        None,
        "model/registry.json",
        epochs=2,
        classes=list(LABELS),
        min_originals=0,
    )
    assert "gd" not in report["class_order"]
    assert set(checkpoint["classes"]) == set(LABELS)
