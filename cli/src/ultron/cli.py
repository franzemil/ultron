"""Ultron command-line interface.

v1 is one short loop: ``collect`` batch audio → ``train`` → ``export`` to the
UltronVoice Arduino library. ``dataset export|import`` keeps recordings safe.
"""

from __future__ import annotations

import typer

from .export import export_command
from .logging import logger, setup_logging
from .record import collect_command
from .train import train_command
from .benchmark import benchmark_command

app = typer.Typer(
    name="ultron",
    help="Ultron — voice-actuation car manager (v1: collect → train → export).",
    no_args_is_help=True,
)

dataset = typer.Typer(
    name="dataset",
    help="Dataset zip persistence (export / import recordings).",
)
app.add_typer(dataset, name="dataset")

app.command(name="collect")(collect_command)
app.command(name="train")(train_command)
app.command(name="export")(export_command)
app.command(name="benchmark")(benchmark_command)


@app.command(name="listen")
def listen_command(
    seconds: float = typer.Option(120.0, "--seconds", "-s", help="How long to listen."),
    port: str = typer.Option(
        "", "--port", "-p", help="Serial port (default: first USB serial device)."
    ),
    baud: int = typer.Option(115200, "--baud", help="Nominal baud (USB-CDC ignores it)."),
    evt_only: bool = typer.Option(
        False, "--evt-only", help="Print only EVT lines (hide DBG pred=)."
    ),
    command_id: str = typer.Option(
        "", "--id", "-i", help="One command id to keep (e.g. la)."
    ),
    raw: bool = typer.Option(False, "--raw", help="No timestamps (plain log)."),
    log: str = typer.Option("", "--log", help="Also write the raw lines to this file."),
) -> None:
    """Stream the XIAO console for N seconds — use it to review wake/command."""
    from ultron import esp32_console
    from ultron.device_record import DeviceError, detect_port

    try:
        chosen = port or detect_port()
    except DeviceError as exc:
        typer.secho(f"error: {exc}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc
    argv = [
        "--port", chosen,
        "--baud", str(baud),
        "--seconds", str(seconds),
    ]
    if evt_only:
        argv.append("--evt-only")
    if command_id:
        argv += ["--id", command_id]
    if raw:
        argv.append("--raw")
    if log:
        argv += ["--log", log]
    raise typer.Exit(code=esp32_console.main(argv))


@dataset.command(name="inspect")
def dataset_inspect(
    path: str = typer.Argument("dataset", help="Dataset directory to inspect (default dataset/)."),
) -> None:
    """Report duration/level/verdict per clip; flags CONSTANT or SILENT mics."""
    from ultron.dataset import inspect_wavs

    raise typer.Exit(code=inspect_wavs(path))


@dataset.command(name="export")
def dataset_export(
    path: str = typer.Argument("dataset", help="Dataset directory to zip (default dataset/)."),
    out: str = typer.Option("dataset_export.zip", "--out", "-o", help="Output zip path."),
) -> None:
    """Zip the dataset so recordings survive beyond the worktree."""
    from ultron.dataset import export_zip

    export_zip(path=path, out=out)


@dataset.command(name="import")
def dataset_import(
    zip_path: str = typer.Argument(..., help="Zip produced by 'ultron dataset export'."),
    dest: str = typer.Option("dataset", "--dest", "-d", help="Destination dataset directory."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing files."),
) -> None:
    """Import a dataset zip into <dest> (recordings back into the worktree)."""
    from ultron.dataset import import_zip

    import_zip(zip_path=zip_path, dest=dest, force=force)


@app.command(name="version")
def version() -> None:
    """Show the ultron version."""
    from ultron import __version__

    typer.echo(f"ultron {__version__}")


def main() -> None:
    setup_logging()
    logger.debug("ultron CLI starting")
    app()


if __name__ == "__main__":
    main()
