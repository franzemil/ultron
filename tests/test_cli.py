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
    for name in ("collect", "train", "export", "listen", "dataset"):
        assert name in result.output
    for removed in ("synth", "augment", "clean", "esp32"):
        assert removed not in result.output


def test_dataset_subcommands() -> None:
    result = runner.invoke(app, ["dataset", "--help"])
    assert result.exit_code == 0
    assert "export" in result.output
    assert "import" in result.output
    assert "inspect" in result.output


def test_listen_help() -> None:
    result = runner.invoke(app, ["listen", "--help"])
    assert result.exit_code == 0
    assert "--seconds" in result.output
    assert "--evt-only" in result.output
    assert "--id" in result.output


def test_collect_help_offers_flash() -> None:
    result = runner.invoke(app, ["collect", "--help"])
    assert result.exit_code == 0
    assert "--flash" in result.output
    assert "--source" in result.output


def test_listen_id_filter() -> None:
    from ultron.esp32_console import keep_line

    assert keep_line("EVT WAKE conf=0.94 t_ms=1", "la")
    assert keep_line("EVT CMD id=la conf=0.91 t_ms=1", "la")
    assert not keep_line("EVT CMD id=lb conf=0.91 t_ms=1", "la")
    assert keep_line("DBG pred=wake conf=0.8 t_ms=1", "la")
    assert not keep_line("DBG pred=lb conf=0.8 t_ms=1", "la")
    assert keep_line("anything", "")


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
