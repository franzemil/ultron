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
