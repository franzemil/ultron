"""Host batch capture tests (spec 007 US-010)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

import ultron.record as record_mod


def _stub_record(monkeypatch, actions: list[str]) -> None:
    """Record silence and serve the given accept/redo/skip answers."""
    monkeypatch.setattr(record_mod, "_pick_device", lambda device: 0)
    monkeypatch.setattr(
        record_mod, "_record_once", lambda seconds, device_index: np.zeros(1600, dtype=np.int16)
    )
    iterator = iter(actions)
    monkeypatch.setattr(record_mod, "_ask_action", lambda auto_accept: next(iterator))


def test_collect_writes_count_clips(tmp_path: Path, monkeypatch) -> None:
    _stub_record(monkeypatch, ["accept", "accept"])
    written = record_mod.collect_host(
        label="la",
        count=2,
        seconds=0.1,
        device=None,
        out=tmp_path,
        countdown=0,
        auto_accept=False,
    )
    assert written == 2
    label_dir = tmp_path / "originals" / "la"
    assert sorted(p.name for p in label_dir.glob("*.wav")) == [
        "la_local_01.wav",
        "la_local_02.wav",
    ]


def test_redo_reuses_the_sequence_and_skip_removes(tmp_path: Path, monkeypatch) -> None:
    _stub_record(monkeypatch, ["redo", "accept", "skip", "accept"])
    written = record_mod.collect_host(
        label="wake",
        count=2,
        seconds=0.1,
        device=None,
        out=tmp_path,
        countdown=0,
        auto_accept=False,
    )
    assert written == 2
    names = sorted(p.name for p in (tmp_path / "originals/wake").glob("*.wav"))
    assert names == ["wake_local_01.wav", "wake_local_02.wav"]
    assert not (tmp_path / "originals/wake/wake_local_03.wav").exists()


def test_next_batch_continues_the_sequence(tmp_path: Path, monkeypatch) -> None:
    _stub_record(monkeypatch, ["accept"])
    record_mod.collect_host(
        label="lb", count=1, seconds=0.1, device=None, out=tmp_path, countdown=0
    )
    _stub_record(monkeypatch, ["accept"])
    record_mod.collect_host(
        label="lb", count=1, seconds=0.1, device=None, out=tmp_path, countdown=0
    )
    names = sorted(p.name for p in (tmp_path / "originals/lb").glob("*.wav"))
    assert names == ["lb_local_01.wav", "lb_local_02.wav"]
