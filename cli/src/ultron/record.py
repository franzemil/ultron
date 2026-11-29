"""``ultron collect --source host`` — batch capture from the laptop microphone.

Records ``--count`` fixed-length takes of one phrase in one sitting and writes
them straight into ``dataset/originals/<label>/`` as
``{label}_local_{nn}.wav`` (16 kHz / 16-bit / mono). Each take can be accepted,
redone or skipped, so a bad word never enters the dataset.

This is the host half of batch capture; ``--source device`` drives the XIAO
batch sketch over USB serial (``ultron.device_record``).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
import questionary
import sounddevice as sd
import typer
from rich.console import Console

from ultron.dataset import REGISTRY_IDS, next_nn, write_wav

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2  # 16-bit int16
DTYPE = "int16"

console = Console()


def _registry() -> dict:
    """Load model/registry.json (id -> phrase), empty when absent."""
    path = Path("model/registry.json")
    if not path.is_file():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def phrase_for(code: str, registry: dict) -> str:
    """Display phrase for a label (Spanish), falling back to the id."""
    if code in ("wake", "noise"):
        entry = registry.get(code, {})
    else:
        entry = next((c for c in registry.get("commands", []) if c.get("id") == code), {})
    phrases = entry.get("phrase") or [code]
    return phrases[0] if phrases else code


def pick_label(registry: dict) -> str:
    """Interactive label picker (questionary); exits cleanly on abort."""
    choices = [
        questionary.Choice(title=f"{code:<10} {phrase_for(code, registry)}", value=code)
        for code in sorted(REGISTRY_IDS)
    ]
    selected = questionary.select("Select a label to record:", choices=choices).ask()
    if selected is None:
        console.print("Aborted.")
        raise typer.Exit(code=0)
    return selected


def _pick_device(device: Optional[str]) -> int:
    """Resolve a capture device index; fail fast when none is available."""
    inputs = [d for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]
    if not inputs:
        console.print("[red]No capture device found.[/red]")
        raise typer.Exit(code=2)
    if device is None:
        default = sd.default.device[0]
        return int(default if default is not None and default >= 0 else inputs[0]["index"])
    try:
        return int(device)
    except ValueError:
        for d in inputs:
            if device.lower() in str(d.get("name", "")).lower():
                return int(d["index"])
        console.print(f"[red]Capture device '{device}' not found.[/red]")
        for d in inputs:
            console.print(f"  [{d['index']}] {d['name']}")
        raise typer.Exit(code=2)


def _record_once(seconds: float, device_index: int) -> np.ndarray:
    """Record one fixed-length int16 take."""
    frames = int(SAMPLE_RATE * seconds)
    try:
        recording = sd.rec(
            frames=frames,
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype=DTYPE,
            device=device_index,
        )
        sd.wait()
    except Exception as exc:  # noqa: BLE001 — PortAudio errors are device-level
        console.print(f"[red]Cannot record at 16 kHz on device {device_index}: {exc}[/red]")
        console.print("Pick another input with --device <index|name>.")
        raise typer.Exit(code=2) from exc
    if recording.shape[0] != frames:
        console.print(f"[red]Short recording ({recording.shape[0]}/{frames} samples).[/red]")
        raise typer.Exit(code=1)
    return recording.reshape(-1)


def _ask_action(auto_accept: bool) -> str:
    """Return accept | redo | skip for the take just recorded."""
    if auto_accept or not sys.stdin.isatty():
        return "accept"
    answer = questionary.select(
        "Take recorded:",
        choices=[
            questionary.Choice("accept (Enter)", value="accept"),
            questionary.Choice("redo (r)", value="redo"),
            questionary.Choice("skip (s)", value="skip"),
        ],
    ).ask()
    return answer or "skip"


def collect_host(
    label: str,
    count: int,
    seconds: float,
    device: Optional[str],
    out: Path,
    *,
    countdown: float = 1.0,
    auto_accept: bool = False,
) -> int:
    """Record ``count`` accepted clips for ``label``; returns the number written."""
    if count <= 0:
        console.print("[red]--count must be >= 1.[/red]")
        raise typer.Exit(code=2)
    if seconds <= 0:
        console.print("[red]--seconds must be > 0.[/red]")
        raise typer.Exit(code=2)

    device_index = _pick_device(device)
    label_dir = Path(out) / "originals" / label
    label_dir.mkdir(parents=True, exist_ok=True)
    nn = next_nn(label_dir, label, "local")
    accepted = 0

    console.print(
        f"Recording [bold]{label}[/bold] ×{count} ({seconds:g}s each) → {label_dir}"
    )
    while accepted < count:
        if countdown > 0:
            time.sleep(countdown)
        recording = _record_once(seconds, device_index)
        path = label_dir / f"{label}_local_{nn:02d}.wav"
        write_wav(path, recording)

        action = _ask_action(auto_accept)
        if action == "redo":
            console.print("[yellow]redo[/yellow]")
            continue
        if action == "skip":
            path.unlink(missing_ok=True)
            console.print("[yellow]skip[/yellow]")
            continue

        accepted += 1
        nn += 1
        console.print(f"  [{accepted}/{count}] {path.name}")

    console.print(f"[green]Collected {accepted} clip(s) for {label}.[/green]")
    return accepted


def collect_command(
    label: Optional[str] = typer.Option(
        None, "--label", "-l", help="Label slug (registry id); prompted when omitted."
    ),
    count: int = typer.Option(20, "--count", "-n", min=1, help="Clips to capture."),
    source: str = typer.Option(
        "host", "--source", help="Capture source: host (laptop mic) or device (XIAO)."
    ),
    seconds: float = typer.Option(2.0, "--seconds", "-s", help="Seconds per clip."),
    device: Optional[str] = typer.Option(
        None, "--device", "-d", help="Host input index/name (host) or serial port (device)."
    ),
    out: Path = typer.Option(
        Path("dataset"), "--out", "-o", help="Dataset root (writes originals/<label>/)."
    ),
    countdown: float = typer.Option(
        1.0, "--countdown", help="Seconds before each take (0 disables)."
    ),
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Accept every take without prompting (CI)."
    ),
    flash: Optional[bool] = typer.Option(
        None,
        "--flash/--no-flash",
        help="Flash batch_recorder if the XIAO runs the voice sketch (default: ask).",
    ),
) -> None:
    """Batch-capture training clips from the host mic or the XIAO."""
    registry = _registry()
    if label is None:
        label = pick_label(registry)
    if label not in REGISTRY_IDS:
        console.print(f"[red]Unknown label '{label}'.[/red]")
        console.print(f"Valid codes: {', '.join(sorted(REGISTRY_IDS))}")
        raise typer.Exit(code=2)

    if source == "device":
        from ultron import device_record

        device_record.collect_device(
            label=label,
            count=count,
            seconds=seconds,
            port=device,
            out=out,
            flash=flash,
        )
        return
    if source != "host":
        console.print(f"[red]Unknown source '{source}'; use host or device.[/red]")
        raise typer.Exit(code=2)

    collect_host(
        label=label,
        count=count,
        seconds=seconds,
        device=device,
        out=out,
        countdown=countdown,
        auto_accept=yes,
    )
