"""Dataset layout, validation and zip persistence.

The dataset tree *is* the labeling (no manifest):

    dataset/originals/<label>/{label}_{mic}_{nn}.wav   # mic ∈ {local, dev}
    dataset/holdout/<label>/*.wav                      # optional, never trained

Everything written must be 16 kHz / 16-bit / mono. ``validate`` walks the tree and
reports every offender; ``export_zip``/``import_zip`` keep recordings safe across
worktrees and machines.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 16000

# Label slug rule: lowercase ASCII, must start with a letter.
LABEL_RE = re.compile(r"^[a-z][a-z0-9]*$")

# Full registry id set (10 commands + cancel + wake + noise) — the phrase catalog.
REGISTRY_IDS = {"wake", "noise", "lm", "lb", "la", "gd", "gi", "p", "cp", "lpb", "lpa", "a", "cc"}

HOLDOUT = "holdout"

# Registry schema (model/registry.json, versioned).
REGISTRY_SCHEMA = {
    "required": {"version", "language", "wake", "noise", "commands", "cap"},
    "command_fields": {"id", "sigla", "phrase", "behavior", "channels"},
}

ACTION_IDS = {"lm", "lb", "la", "gd", "gi", "p", "lpb", "lpa", "a", "cc"}
CANCEL_ID = "cp"


def _fail(msg: str) -> None:
    """Print an error to stderr and exit non-zero."""
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def _iter_wavs(root) -> list[str]:
    """Every .wav path under <root>, sorted, walking the filesystem tree."""
    out: list[str] = []
    for dirpath, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.lower().endswith(".wav"):
                out.append(os.path.join(dirpath, name))
    return out


def _wav_info(path) -> dict:
    with wave.open(path, "rb") as w:
        return {
            "channels": w.getnchannels(),
            "sampwidth": w.getsampwidth(),
            "framerate": w.getframerate(),
            "nframes": w.getnframes(),
        }


def next_nn(label_dir: Path | str, label: str, mic: str) -> int:
    """Next free two-digit sequence for ``{label}_{mic}_{nn}.wav``."""
    label_dir = Path(label_dir)
    if not label_dir.is_dir():
        return 1
    prefix = f"{label}_{mic}_"
    best = 0
    for name in os.listdir(label_dir):
        if not (name.startswith(prefix) and name.endswith(".wav")):
            continue
        try:
            nn = int(name[len(prefix) : -4])
        except ValueError:
            continue
        best = max(best, nn)
    return best + 1


def write_wav(path: Path | str, samples) -> None:
    """Write int16 mono samples as a 16 kHz WAV (the only supported format)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.tobytes())


def validate(path) -> int:
    """Return 0 if every wav is 16 kHz/16-bit/mono, 1 if any fail, 2 if missing.

    Walks the whole tree (originals + holdout) and lists every failing file.
    """
    if not os.path.isdir(path):
        print(f"error: not a directory: {path}", file=sys.stderr)
        return 2

    failures: list[tuple[str, str]] = []
    wavs = _iter_wavs(path)
    for wav in wavs:
        try:
            info = _wav_info(wav)
        except Exception as exc:  # noqa: BLE001 — report any unreadable file
            failures.append((wav, f"unreadable: {exc}"))
            continue
        if (
            info["framerate"] != SAMPLE_RATE
            or info["sampwidth"] != 2
            or info["channels"] != 1
        ):
            failures.append(
                (wav, f"{info['framerate']}Hz/{info['sampwidth'] * 8}bit/{info['channels']}ch")
            )

    print(f"checked {len(wavs)} wav(s) under {path}")
    for wav, detail in failures:
        print(f"FAIL: {wav} ({detail})")
    if failures:
        print(f"{len(failures)} file(s) failed validation", file=sys.stderr)
        return 1
    print("all wavs valid (16 kHz / 16-bit / mono)")
    return 0


def inspect_wavs(path="dataset") -> int:
    """Print duration/level/verdict for every WAV under <path>.

    Catches the failure this tool exists for: a dead microphone writes a
    constant sample (CONSTANT) or a silent stream (SILENT) that still has the
    right 16 kHz/16-bit/mono format, so format validation alone passes.
    """
    import numpy as np

    if not os.path.isdir(path):
        _fail(f"not a directory: {path}")
    wavs = _iter_wavs(path)
    if not wavs:
        _fail(f"no wav files under {path}")

    print(f"{'file':28} {'sec':>5} {'rms dB':>7} {'peak dB':>7}  verdict")
    bad = 0
    for wav in wavs:
        try:
            info = _wav_info(wav)
            with wave.open(wav, "rb") as w:
                raw = w.readframes(w.getnframes())
            x = np.frombuffer(raw, dtype="<i2").astype(np.float32)
        except Exception as exc:  # noqa: BLE001
            print(f"{os.path.basename(wav):28} {'-':>5} {'-':>7} {'-':>7}  UNREADABLE ({exc})")
            bad += 1
            continue
        seconds = info["nframes"] / info["framerate"] if info["framerate"] else 0.0
        if len(x) == 0:
            rms_db = peak_db = float("nan")
            verdict = "EMPTY"
        else:
            rms = float(np.sqrt(np.mean(x * x)))
            peak = float(np.max(np.abs(x)))
            rms_db = 20 * np.log10(max(rms, 1e-9) / 32768)
            peak_db = 20 * np.log10(max(peak, 1e-9) / 32768)
            if np.all(x == x[0]):
                verdict = "SILENT" if x[0] == 0 else "CONSTANT"
            elif peak < 200:
                verdict = "SILENT"
            else:
                verdict = "OK"
        if verdict != "OK":
            bad += 1
        print(f"{os.path.basename(wav):28} {seconds:5.2f} {rms_db:7.1f} {peak_db:7.1f}  {verdict}")
    print(f"\n{len(wavs) - bad}/{len(wavs)} clip(s) OK")
    return 0 if bad == 0 else 1


def validate_registry(path="model/registry.json"):
    """Validate registry.json against the schema. Returns (ok, errors)."""
    import json

    errors: list[str] = []
    if not os.path.isfile(path):
        return False, [f"registry not found: {path}"]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # noqa: BLE001
        return False, [f"invalid JSON: {exc}"]

    if not isinstance(data, dict):
        return False, ["registry root must be an object"]

    for key in REGISTRY_SCHEMA["required"]:
        if key not in data:
            errors.append(f"missing top-level key: {key}")

    if data.get("version") != 2:
        errors.append("registry version must be 2")
    if data.get("language") != "es":
        errors.append('registry language must be "es"')

    wake = data.get("wake")
    if not isinstance(wake, dict) or wake.get("id") != "wake":
        errors.append('wake entry must have id "wake"')
    noise = data.get("noise")
    if not isinstance(noise, dict) or noise.get("id") != "noise":
        errors.append('noise entry must have id "noise"')

    commands = data.get("commands")
    if not isinstance(commands, list):
        errors.append("commands must be a list")
    else:
        seen: set[str] = set()
        for cmd in commands:
            if not isinstance(cmd, dict):
                errors.append("each command must be an object")
                continue
            for field in REGISTRY_SCHEMA["command_fields"]:
                if field not in cmd:
                    errors.append(f"command missing field: {field}")
            cid = cmd.get("id")
            if cid in ACTION_IDS or cid == CANCEL_ID:
                if cid in seen:
                    errors.append(f"duplicate command id: {cid}")
                seen.add(cid)
            else:
                errors.append(f"unknown command id: {cid!r}")
        if seen - ACTION_IDS != {CANCEL_ID}:
            errors.append(
                f"command ids must be the 10 actions plus cancel ({CANCEL_ID}), "
                f"got {sorted(seen)}"
            )
        missing = ACTION_IDS - seen
        if missing:
            errors.append(f"missing action command ids: {sorted(missing)}")

    cap = data.get("cap")
    if not isinstance(cap, dict):
        errors.append("cap must be an object")
    else:
        if cap.get("actions") != 10:
            errors.append("cap.actions must be 10")
        if cap.get("model_classes") != 13:
            errors.append("cap.model_classes must be 13")

    return (len(errors) == 0), errors


# ---------------------------------------------------------------------------
# dataset export / import (zip) — persist recordings beyond the worktree
# ---------------------------------------------------------------------------
def export_zip(path="dataset", out="dataset_export.zip"):
    """Zip every file under <path> (originals + holdout). Refuses to overwrite.

    Returns (out, file_count).
    """
    import zipfile

    path = os.path.normpath(path)
    if not os.path.isdir(path):
        _fail(f"not a directory: {path}")
    if os.path.isfile(out):
        _fail(f"output already exists: {out} (remove it first)")

    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, _dirs, files in os.walk(path):
            for name in sorted(files):
                full = os.path.join(dirpath, name)
                arc = os.path.relpath(full, os.path.dirname(path) or ".")
                z.write(full, arc)
                count += 1
    print(f"exported {count} file(s) -> {out}")
    return out, count


def import_zip(zip_path, dest="dataset", force=False):
    """Restore a dataset zip into <dest>. Never deletes; skips existing files
    unless ``force`` is set. Returns (dest, imported_count)."""
    import zipfile

    if not os.path.isfile(zip_path):
        _fail(f"zip not found: {zip_path}")

    imported = 0
    overwritten = 0
    with zipfile.ZipFile(zip_path, "r") as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        if not names:
            _fail(f"zip contains no files: {zip_path}")
        # Strip the archive's single common root (e.g. dataset/...) regardless        # of the destination name, so `import --dest dataset` cannot nest it as
        # dataset/dataset/...
        roots = {name.split("/")[0] for name in names}
        strip_root = len(roots) == 1 and all("/" in name for name in names)
        for name in names:
            parts = name.split("/")
            if parts[0] in ("..", ".") or name.startswith("/"):
                continue  # zip-slip guard
            rel = "/".join(parts[1:]) if strip_root else name
            if not rel or rel.startswith(".."):
                continue
            target = os.path.join(dest, rel)
            if os.path.isfile(target):
                if not force:
                    print(f"skip existing: {target} (use --force to overwrite)")
                    continue
                overwritten += 1
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(name) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            imported += 1
    print(f"imported {imported} file(s) into {dest} ({overwritten} overwritten)")
    return dest, imported


if __name__ == "__main__":
    raise SystemExit(validate(sys.argv[1] if len(sys.argv) > 1 else "dataset"))
