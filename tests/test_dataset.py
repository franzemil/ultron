"""Tests for the dataset contract (spec 007): validation, naming, registry."""

import os
import wave

import numpy as np

from ultron.dataset import (
    LABEL_RE,
    next_nn,
    validate,
    validate_registry,
    write_wav,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
VALID_DIR = os.path.join(FIXTURES, "valid")
CORRUPT_DIR = os.path.join(FIXTURES, "corrupt")


def test_validate_passes_on_valid_fixture():
    assert validate(VALID_DIR) == 0


def test_validate_fails_loudly_on_corrupt_fixture(capsys):
    code = validate(CORRUPT_DIR)
    assert code != 0
    out = capsys.readouterr()
    assert "FAIL:" in out.out or "FAIL:" in out.err
    assert "rate_8k.wav" in out.out or "rate_8k.wav" in out.err
    assert "stereo.wav" in out.out or "stereo.wav" in out.err
    assert "8bit.wav" in out.out or "8bit.wav" in out.err


def test_validate_nonexistent_path():
    assert validate("/nonexistent/path") == 2


def test_write_wav_is_16k_16bit_mono(tmp_path):
    path = tmp_path / "originals" / "la" / "la_local_01.wav"
    write_wav(path, np.zeros(16000, dtype=np.int16))
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == 16000
        assert w.getsampwidth() == 2
        assert w.getnchannels() == 1
        assert w.getnframes() == 16000


def test_next_nn_is_the_next_free_sequence(tmp_path):
    label_dir = tmp_path / "la"
    assert next_nn(label_dir, "la", "local") == 1
    write_wav(label_dir / "la_local_01.wav", np.zeros(10, dtype=np.int16))
    write_wav(label_dir / "la_local_07.wav", np.zeros(10, dtype=np.int16))
    write_wav(label_dir / "la_dev_09.wav", np.zeros(10, dtype=np.int16))
    assert next_nn(label_dir, "la", "local") == 8


def test_label_slug_rule():
    assert LABEL_RE.match("la")
    assert LABEL_RE.match("wake")
    assert not LABEL_RE.match("Bad Label")
    assert not LABEL_RE.match("1la")


def test_inspect_flags_constant_and_silent(tmp_path, capsys):
    from ultron.dataset import inspect_wavs

    write_wav(tmp_path / "constant.wav", np.full(1600, -30935, dtype=np.int16))
    write_wav(tmp_path / "silent.wav", np.zeros(1600, dtype=np.int16))
    write_wav(tmp_path / "tone.wav", (np.sin(np.linspace(0, 40, 1600)) * 8000).astype(np.int16))

    assert inspect_wavs(tmp_path) == 1
    out = capsys.readouterr().out
    assert "CONSTANT" in out
    assert "SILENT" in out
    assert "1/3 clip(s) OK" in out


def test_registry_validates():
    ok, errors = validate_registry("model/registry.json")
    assert ok, errors


def test_registry_rejects_bad(tmp_path):
    bad = tmp_path / "registry.json"
    bad.write_text('{"version": 2, "language": "es"}')
    ok, errors = validate_registry(bad)
    assert not ok
    assert errors
