"""``ultron collect --source device`` — batch capture from the XIAO over USB.

Speaks a tiny newline protocol to ``devices/esp32/batch_recorder`` and writes
the streamed PCM as ordinary dataset clips (``{label}_dev_{nn}.wav``). The host
owns WAV framing, naming and validation, so host and device captures are
byte-compatible.

Protocol (ASCII lines, then raw int16 little-endian PCM @ 16 kHz)::

    host → device : BATCH <label> <count> <seconds>\\n
    device → host : READY\\n
    device → host : CLIP <n> <bytes>\\n  + <bytes> of PCM
    host → device : ACK\\n
    device → host : DONE <n>\\n
    either         : ERR <code>\\n
    host → device : RETRY\\n            (discard the take, record it again)
"""

from __future__ import annotations

import glob
import os
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
from rich.console import Console

from ultron.dataset import SAMPLE_RATE, next_nn, write_wav

console = Console()

DEFAULT_BAUD = 115200
CLIP_TIMEOUT_S = 15.0


class DeviceError(RuntimeError):
    """Loud device/protocol failure."""


class WrongFirmwareError(DeviceError):
    """The XIAO is running ultron_manager, not batch_recorder."""


class SerialStream:
    """Minimal buffered reader/writer over a raw file descriptor."""

    def __init__(self, fd: int):
        self.fd = fd
        self.buf = b""

    def write(self, data: str | bytes) -> None:
        if isinstance(data, str):
            data = data.encode("ascii")
        os.write(self.fd, data)

    def readline(self, timeout: float = CLIP_TIMEOUT_S) -> str:
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buf:
            if time.monotonic() > deadline:
                raise DeviceError(f"timeout waiting for a device line ({timeout:g}s)")
            chunk = os.read(self.fd, 512)
            if chunk:
                self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("ascii", "replace").strip()

    def read_exact(self, n: int, timeout: float = CLIP_TIMEOUT_S) -> bytes:
        deadline = time.monotonic() + timeout
        while len(self.buf) < n:
            if time.monotonic() > deadline:
                raise DeviceError(f"timeout waiting for {n} PCM bytes (have {len(self.buf)})")
            chunk = os.read(self.fd, min(65536, n - len(self.buf)))
            if chunk:
                self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data


def detect_port() -> str:
    """First USB serial port that looks like an ESP32-S3."""
    patterns = (
        "/dev/cu.usbmodem*",
        "/dev/tty.usbmodem*",
        "/dev/ttyACM*",
        "/dev/ttyUSB*",
    )
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    raise DeviceError(
        "no USB serial port found — plug in the XIAO or pass --device /dev/cu.usbmodem…"
    )


def _parse_clip_header(line: str) -> int:
    parts = line.split()
    if len(parts) != 3 or parts[0] != "CLIP":
        raise DeviceError(f"expected 'CLIP <n> <bytes>', got: {line!r}")
    try:
        return int(parts[2])
    except ValueError as exc:
        raise DeviceError(f"bad byte count in: {line!r}") from exc


def _handshake(stream, label: str, count: int, seconds: float) -> None:
    """Send BATCH until READY; tolerate boot noise and stale lines.

    Two attempts cover the "BATCH was written while the board was still
    booting" case. The voice-firmware verdict requires several console lines,
    so a single leftover line from a previous sketch cannot trigger it.
    """
    voice_lines = 0
    for _attempt in range(2):
        stream.write(f"BATCH {label} {count} {seconds:g}\n")
        seen_voice = 0
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            try:
                line = stream.readline(timeout=max(0.1, deadline - time.monotonic()))
            except DeviceError:
                break
            if line == "READY":
                return
            if line.startswith("ERR"):
                raise DeviceError(f"device did not accept BATCH ({line})")
            if any(
                token in line
                for token in ("WAKE_LISTEN", "LISTENING", "pred=", "EVT WAKE", "EVT CMD")
            ):
                seen_voice += 1
        voice_lines = max(voice_lines, seen_voice)
        time.sleep(0.2)
    if voice_lines >= 3:
        raise WrongFirmwareError(
            "the XIAO is running the ultron_manager sketch, not batch_recorder — "
            "flash devices/esp32/batch_recorder, then retry"
        )
    raise DeviceError("device did not accept BATCH (no READY)")


def read_batch(
    stream,
    label: str,
    count: int,
    seconds: float,
    out: Path,
) -> int:
    """Run the protocol and write ``count`` clips; returns clips written.

    ``stream`` is any object with ``write``, ``readline`` and ``read_exact``
    (real serial or a test double).
    """
    expected = int(SAMPLE_RATE * seconds) * 2  # bytes
    _handshake(stream, label, count, seconds)

    label_dir = Path(out) / "originals" / label
    label_dir.mkdir(parents=True, exist_ok=True)
    nn = next_nn(label_dir, label, "dev")
    written = 0

    while written < count:
        line = stream.readline()
        if line.startswith("ERR"):
            raise DeviceError(f"device error: {line}")
        nbytes = _parse_clip_header(line)
        if nbytes != expected:
            # Ask the device to discard this take and leave the dataset untouched.
            stream.write("RETRY\n")
            raise DeviceError(
                f"take {written + 1} has {nbytes} bytes, expected {expected}; "
                f"already wrote {written} clip(s)"
            )
        data = stream.read_exact(nbytes)
        samples = np.frombuffer(data, dtype="<i2")
        path = label_dir / f"{label}_dev_{nn:02d}.wav"
        write_wav(path, samples)
        stream.write("ACK\n")
        written += 1
        nn += 1
        console.print(f"  [{written}/{count}] {path.name}")

    done = stream.readline()
    if not done.startswith("DONE"):
        raise DeviceError(f"expected DONE, got {done!r}")
    return written


def _confirm_flash(choice: Optional[bool]) -> bool:
    """Decide whether to flash; None asks interactively."""
    if choice is not None:
        return choice
    if not sys.stdin.isatty():
        return False
    import questionary

    return bool(
        questionary.confirm(
            "The XIAO is running ultron_manager, not the recorder. "
            "Flash batch_recorder now?",
            default=True,
        ).ask()
    )


def collect_device(
    label: str,
    count: int,
    seconds: float,
    port: Optional[str],
    out: Path,
    *,
    flash: Optional[bool] = None,
) -> int:
    """Open the port, run the batch and close it; returns clips written.

    If the board is running the voice sketch, ``flash`` decides whether to
    compile/upload ``batch_recorder`` and retry (None = ask interactively).
    """
    from .esp32_console import open_console
    from .esp32_flash import FlashError, flash_batch_recorder

    chosen = port or detect_port()
    written = 0
    last_error: Optional[WrongFirmwareError] = None
    for attempt in range(2):
        try:
            fd = open_console(chosen, DEFAULT_BAUD)
        except OSError as exc:
            raise DeviceError(f"cannot open {chosen}: {exc}") from exc
        try:
            stream = SerialStream(fd)
            if attempt == 0:
                console.print(
                    f"Device batch [bold]{label}[/bold] ×{count} "
                    f"({seconds:g}s each) on {chosen}"
                )
            time.sleep(0.5)  # let USB-CDC / boot-ROM settle before the first write
            written = read_batch(stream, label, count, seconds, out)
            break
        except WrongFirmwareError as exc:
            last_error = exc
        finally:
            os.close(fd)  # release the port before arduino-cli uploads

        if attempt == 1 or not _confirm_flash(flash) or last_error is None:
            raise last_error
        try:
            flash_batch_recorder(chosen)
        except FlashError as exc:
            raise DeviceError(str(exc)) from exc
        console.print("[green]flashed batch_recorder — retrying capture…[/green]")
        time.sleep(1.5)

    console.print(f"[green]Collected {written} clip(s) for {label}.[/green]")
    return written


def main(argv: list[str] | None = None) -> int:
    """Standalone entry point (used by tests and `python -m`)."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seconds", type=float, default=2.0)
    parser.add_argument("--port", default=None)
    parser.add_argument("--out", default="dataset")
    args = parser.parse_args(argv)
    try:
        collect_device(args.label, args.count, args.seconds, args.port, Path(args.out))
    except DeviceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
