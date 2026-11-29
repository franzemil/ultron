"""``ultron export`` — checkpoint → int8 TFLite → UltronVoice Arduino library.

One command does the whole artifact handoff:

1. PyTorch → ONNX → int8 TFLite (``onnx2tf`` + TensorFlow, build-time only);
2. parity gate: PyTorch vs int8 argmax must agree on ≥ 99% of the sample;
3. the library is refreshed in place — ``model_data.h`` (flatbuffer),
   ``ultron_config.h`` (thresholds + frozen class order) and the vendored
   ``mfcc.c/h`` — and ``library.properties`` is bumped when anything changed.

Exit codes: ``0`` ok · ``1`` parity failed · ``2`` bad inputs/library error ·
``3`` conversion dependencies missing.
"""

from __future__ import annotations

from pathlib import Path

import typer

from ultron_model.export import (
    ExportDepsError,
    ExportError,
    ParityGateError,
    format_bytes,
    run_export,
)


def export_command(
    checkpoint: Path = typer.Option(
        Path("build/checkpoint.pt"), "--checkpoint", "-c", help="Trained checkpoint."
    ),
    features: Path = typer.Option(
        Path("build/features.npz"), "--features", "-f", help="Feature archive."
    ),
    out: Path = typer.Option(
        Path("build"), "--out", "-o", help="Output directory for TFLite + reports."
    ),
    threshold: float = typer.Option(
        0.99,
        "--threshold",
        "-t",
        min=0.0,
        max=1.0,
        help="Parity gate: PyTorch vs int8 argmax agreement.",
    ),
    max_calibration: int = typer.Option(
        200, "--max-calibration", min=1, help="Representative-dataset sample cap."
    ),
    max_parity: int = typer.Option(
        1000, "--max-parity", min=10, help="Parity-set sample cap (>= 10)."
    ),
) -> None:
    """Export int8 TFLite and refresh/version the UltronVoice library."""
    try:
        result = run_export(
            checkpoint,
            features,
            out,
            threshold=threshold,
            max_calibration=max_calibration,
            max_parity=max_parity,
        )
    except ParityGateError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        typer.secho(f"parity report: {out / 'parity_report.md'}", fg=typer.colors.YELLOW)
        raise typer.Exit(code=1) from exc
    except ExportDepsError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(code=3) from exc
    except ExportError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc

    typer.echo(f"labels (frozen order): {', '.join(result.labels)}")
    typer.echo(
        f"model_int8.tflite {format_bytes(result.int8_bytes):>8}"
        f"   (budget ≤ {format_bytes(100 * 1024)}:"
        f" {'PASS' if result.int8_within_budget else 'OVER BUDGET'})"
    )
    typer.echo(
        f"parity: int8 {result.int8_agreement:.2%} "
        f"(gate ≥ {result.threshold:.2%}) over {result.n_parity} samples"
    )
    typer.secho(f"parity report: {result.report_path}", fg=typer.colors.GREEN)

    from . import esp32lib  # local import: keeps `ultron export --help` light

    try:
        from ultron_model.profiles import profile_from_checkpoint
        from ultron_model.train import load_checkpoint as load_t8_checkpoint

        profile = profile_from_checkpoint(load_t8_checkpoint(checkpoint))
        esp32lib.write_profile(profile)
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"error: cannot write the feature profile: {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc

    typer.secho("refreshing the UltronVoice Arduino library…", fg=typer.colors.CYAN)
    try:
        refreshed = esp32lib.refresh(model=result.int8_path, bump=True)
    except esp32lib.Esp32LibError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED)
        typer.secho(
            "error: the export succeeded but the library refresh failed — the board "
            "would embed stale artifacts. Fix the library before flashing.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=2) from exc

    for line in refreshed.summary_lines():
        typer.echo(line)
    typer.secho(
        f"UltronVoice v{refreshed.version_after} ready — "
        "compile devices/esp32/ultron_voice with arduino-cli",
        fg=typer.colors.GREEN,
    )
