"""CLI surface tests (spec 007): three pipeline commands + dataset zip."""

from __future__ import annotations

from typer.testing import CliRunner

from ultron.cli import app

runner = CliRunner()


def test_help_exits_zero() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "ultron" in result.output


def test_only_pipeline_commands_are_exposed() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in ("collect", "train", "export", "dataset"):
        assert name in result.output
    for removed in ("synth", "augment", "clean", "esp32"):
        assert removed not in result.output


def test_dataset_subcommands() -> None:
    result = runner.invoke(app, ["dataset", "--help"])
    assert result.exit_code == 0
    assert "export" in result.output
    assert "import" in result.output


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "ultron 0.1.0" in result.output


def test_collect_rejects_unknown_label(tmp_path) -> None:
    result = runner.invoke(
        app, ["collect", "--label", "nope", "--count", "1", "--out", str(tmp_path), "--yes"]
    )
    assert result.exit_code == 2
    assert "Unknown label" in result.output


def test_collect_rejects_unknown_source(tmp_path) -> None:
    result = runner.invoke(
        app,
        ["collect", "--label", "la", "--count", "1", "--source", "tape", "--out", str(tmp_path)],
    )
    assert result.exit_code == 2
    assert "Unknown source" in result.output
