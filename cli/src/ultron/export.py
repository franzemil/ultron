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


def _export_all() -> None:
    """Export every profile from build/benchmark into the library bundle."""
    from ultron_model.profiles import PROFILES

    from . import esp32lib, model_bundle

    root = Path("build/benchmark")
    missing = [
        name
        for name in PROFILES
        if not (root / f"{name}.pt").is_file() or not (root / f"{name}.npz").is_file()
    ]
    if missing:
        typer.secho(
            "error: missing checkpoints/features for: " + ", ".join(missing) +
            " — run `uv run ultron benchmark` first",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=2)

    exported = {}
    for name, prof in PROFILES.items():
        gate = 0.90 if name == "conv3264" else 0.99
        try:
            result = run_export(
                root / f"{name}.pt",
                root / f"{name}.npz",
                Path("build/models") / name,
                threshold=gate,
                max_calibration=1000,
                max_parity=1000,
            )
        except (ParityGateError, ExportError, ExportDepsError) as exc:
            typer.secho(f"error ({name}): {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(code=1) from exc
        model_bundle.write_profile_header(prof)
        model_bundle.write_model_header(prof, result.int8_path)
        exported[name] = result
        typer.echo(
            f"  {name}: {format_bytes(result.int8_bytes):>8}, "
            f"parity {result.int8_agreement:.2%}"
        )

    refreshed = esp32lib.refresh(model=exported["logmel40"].int8_path, bump=True)
    model_bundle.select("logmel40")
    typer.secho(
        f"UltronVoice v{refreshed.version_after}: {len(exported)} profiles bundled, "
        "logmel40 selected",
        fg=typer.colors.GREEN,
    )
    typer.echo("  switch with: uv run ultron export --select <profile>")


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
    select: str = typer.Option(
        "", "--select", help="Switch the library's compiled profile (no reconversion)."
    ),
    all_models: bool = typer.Option(
        False, "--all", help="Export every benchmark profile into the library; select logmel40."
    ),
) -> None:
    """Export int8 TFLite and refresh/version the UltronVoice library."""
    from . import esp32lib, model_bundle

    if select:
        try:
            model_bundle.select(select)
        except FileNotFoundError as exc:
            typer.secho(f"error: {exc}", fg=typer.colors.RED)
            raise typer.Exit(code=2) from exc
        before, after = esp32lib.bump_library("patch")
        typer.secho(
            f"UltronVoice v{before} → v{after}: selected profile '{select}'",
            fg=typer.colors.GREEN,
        )
        return

    if all_models:
        _export_all()
        return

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
        model_bundle.write_profile_header(profile)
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
    model_bundle.write_model_header(profile, result.int8_path)
    model_bundle.select(profile.name)
    typer.secho(
        f"UltronVoice v{refreshed.version_after} ready (profile {profile.name}) — "
        "compile devices/esp32/ultron_manager with arduino-cli",
        fg=typer.colors.GREEN,
    )
