"""Device batch protocol tests (spec 007 US-011) — no hardware required."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ultron.device_record import DeviceError, read_batch

SAMPLE_RATE = 16000


class FakeStream:
    """Scripted serial peer: pops lines, serves PCM, records host writes."""

    def __init__(self, lines: list[str], payloads: list[bytes]):
        self.lines = list(lines)
        self.payloads = list(payloads)
        self.writes: list[str] = []

    def write(self, data) -> None:
        self.writes.append(data.decode() if isinstance(data, bytes) else data)

    def readline(self, timeout: float = 5) -> str:
        return self.lines.pop(0)

    def read_exact(self, n: int, timeout: float = 5) -> bytes:
        payload = self.payloads.pop(0)
        assert len(payload) == n, (len(payload), n)
        return payload


def pcm(seconds: float) -> bytes:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype="<i2").tobytes()


def test_read_batch_writes_clips(tmp_path: Path) -> None:
    one = pcm(0.5)
    stream = FakeStream(
        lines=["READY", "CLIP 1 16000", "CLIP 2 16000", "DONE 2"],
        payloads=[one, one],
    )
    written = read_batch(stream, "la", 2, 0.5, tmp_path)
    assert written == 2
    assert stream.writes[0] == "BATCH la 2 0.5\n"
    assert stream.writes[1:] == ["ACK\n", "ACK\n"]
    names = sorted(p.name for p in (tmp_path / "originals/la").glob("*.wav"))
    assert names == ["la_dev_01.wav", "la_dev_02.wav"]


def test_wrong_byte_count_fails_without_writing(tmp_path: Path) -> None:
    stream = FakeStream(lines=["READY", "CLIP 1 10"], payloads=[])
    with pytest.raises(DeviceError, match="expected"):
        read_batch(stream, "lb", 1, 0.5, tmp_path)
    assert "RETRY\n" in stream.writes
    assert not list((tmp_path / "originals/lb").glob("*.wav"))


def test_device_error_aborts(tmp_path: Path) -> None:
    stream = FakeStream(lines=["READY", "ERR MIC_READ"], payloads=[])
    with pytest.raises(DeviceError, match="MIC_READ"):
        read_batch(stream, "wake", 1, 0.5, tmp_path)


def test_handshake_refused(tmp_path: Path) -> None:
    stream = FakeStream(lines=["ERR ARGS"], payloads=[])
    with pytest.raises(DeviceError, match="did not accept BATCH"):
        read_batch(stream, "wake", 1, 0.5, tmp_path)
