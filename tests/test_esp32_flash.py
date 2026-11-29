"""Flashing helper tests (no hardware, no subprocess)."""

from __future__ import annotations

import subprocess

import pytest

from ultron import esp32_flash


def test_compile_then_upload(monkeypatch):
    monkeypatch.setattr(esp32_flash.shutil, "which", lambda name: "/usr/bin/arduino-cli")
    calls: list[list[str]] = []

    def run(cmd, check, text):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    esp32_flash.flash_batch_recorder("/dev/cu.test", run=run)
    assert len(calls) == 2
    assert calls[0][1] == "compile"
    assert calls[0][-1].endswith("devices/esp32/batch_recorder")
    assert calls[1][1] == "upload"
    assert calls[1][calls[1].index("--port") + 1] == "/dev/cu.test"


def test_missing_arduino_cli(monkeypatch):
    monkeypatch.setattr(esp32_flash.shutil, "which", lambda name: None)
    with pytest.raises(esp32_flash.FlashError, match="not installed"):
        esp32_flash.flash_batch_recorder("/dev/cu.test")


def test_failed_upload_is_loud(monkeypatch):
    monkeypatch.setattr(esp32_flash.shutil, "which", lambda name: "/usr/bin/arduino-cli")
    calls = {"n": 0}

    def run(cmd, check, text):
        calls["n"] += 1
        if calls["n"] == 2:
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0)

    with pytest.raises(esp32_flash.FlashError, match="arduino-cli failed"):
        esp32_flash.flash_batch_recorder("/dev/cu.test", run=run)


def test_confirm_flash_uses_explicit_choice():
    from ultron.device_record import _confirm_flash

    assert _confirm_flash(True) is True
    assert _confirm_flash(False) is False
