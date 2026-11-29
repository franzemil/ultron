"""Flash the batch recorder sketch (the device half of `ultron collect`).

Used by ``ultron collect --source device`` when the XIAO is running the voice
sketch instead of ``batch_recorder``. Keeping it here means the flashing recipe
has one implementation and the CLI never needs a separate deploy command.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SKETCH = REPO_ROOT / "devices" / "esp32" / "batch_recorder"
LIBRARIES = REPO_ROOT / "devices" / "esp32" / "libraries"
FQBN = "esp32:esp32:XIAO_ESP32S3"


class FlashError(RuntimeError):
    """arduino-cli missing or the compile/upload failed."""


def _cli() -> str:
    path = shutil.which("arduino-cli")
    if path is None:
        raise FlashError(
            "arduino-cli is not installed — install it and the esp32 core, then retry"
        )
    return path


def flash_batch_recorder(port: str, *, run=subprocess.run) -> None:
    """Compile then upload ``batch_recorder`` to ``port``.

    The output is streamed to the terminal: a failed compile or upload must be
    visible, never silently swallowed before the capture retry.
    """
    cli = _cli()
    compile_cmd = [
        cli, "compile",
        "--libraries", str(LIBRARIES),
        "--fqbn", FQBN,
        str(SKETCH),
    ]
    upload_cmd = [
        cli, "upload",
        "--fqbn", FQBN,
        "--port", port,
        str(SKETCH),
    ]
    for cmd in (compile_cmd, upload_cmd):
        try:
            run(cmd, check=True, text=True)
        except subprocess.CalledProcessError as exc:
            raise FlashError(
                f"arduino-cli failed ({' '.join(cmd[:2])} …) — see the output above"
            ) from exc
