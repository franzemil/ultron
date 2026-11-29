"""``ultron train`` — validate data → features → train → thresholds.

One command, no intermediate CLI steps:

1. every clip under ``dataset/originals/`` is validated (16 kHz/16-bit/mono);
2. MFCC features are extracted with the shared C implementation (the same bytes
   the device runs) into ``build/features.npz``;
3. the requested label set is trained (default ``wake,noise,la,lb``);
4. the checkpoint is written;
5. when ``dataset/holdout/`` exists, the threshold × margin sweep picks the
   operating point; otherwise a documented default is written.

The heavy import (``ultron_model`` → torch) happens inside the command so
``ultron --help`` and ``collect`` stay light.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from ultron.augment import build_augmented
from ultron.dataset import REGISTRY_IDS, validate, validate_registry
from ultron.features import FeaturesError, build_archive, extract_holdout
from ultron_model.profiles import PROFILES, get_profile
DEFAULT_LABELS = "wake,noise,la,lb"
DEFAULT_THRESHOLD = 0.80
DEFAULT_MARGIN = 0.10


def _fail(exc: Exception) -> None:
    typer.secho(f"error: {exc}", err=True, fg=typer.colors.RED)
    raise typer.Exit(code=1)


def _parse_labels(raw: str) -> list[str]:
    labels = [item.strip() for item in raw.split(",") if item.strip()]
    if not labels:
        raise typer.BadParameter("--labels must list at least one label")
    unknown = [label for label in labels if label not in REGISTRY_IDS]
    if unknown:
        raise typer.BadParameter(
            f"unknown label(s): {', '.join(unknown)}; "
            f"valid: {', '.join(sorted(REGISTRY_IDS))}"
        )
    if "wake" not in labels or "noise" not in labels:
        raise typer.BadParameter("--labels must include wake and noise")
    return labels


def train_command(
    dataset: Path = typer.Option(
        Path("dataset"), "--dataset", "-d", help="Dataset root (originals/ + holdout/)."
    ),
    labels: str = typer.Option(
        DEFAULT_LABELS, "--labels", help="Comma-separated class set to train."
    ),
    profile: str = typer.Option(
        "mfcc13",
        "--profile",
        help=f"Feature/model profile: {', '.join(PROFILES)}.",
    ),
    archive_out: Path = typer.Option(
        Path("build/features.npz"), "--archive-out", help="Feature archive output."
    ),
    out_checkpoint: Path = typer.Option(
        Path("build/checkpoint.pt"), "--out-checkpoint", help="Trained checkpoint."
    ),
    out_report: Path = typer.Option(
        Path("build/train_report.json"), "--out-report", help="Deterministic training report."
    ),
    out_holdout_md: Path = typer.Option(
        Path("build/holdout_report.md"), "--out-holdout-md", help="Hold-out report (when present)."
    ),
    thresholds_out: Path = typer.Option(
        Path("model/thresholds.json"), "--thresholds-out", help="Operating point output."
    ),
    sweep_report_out: Path = typer.Option(
        Path("build/sweep_report.json"), "--sweep-report", help="Threshold sweep report."
    ),
    registry: Path = typer.Option(
        Path("model/registry.json"), "--registry", help="Command registry."
    ),
    seed: int = typer.Option(43, "--seed", help="RNG seed (reproducibility)."),
    augment: bool = typer.Option(
        True,
        "--augment/--no-augment",
        help="Generate/use augmented variants (default: on).",
    ),
    augment_variants: int = typer.Option(
        4,
        "--augment-variants",
        min=1,
        max=4,
        help="Variants per clip when augmenting (gain_low/gain_high/noise/shift).",
    ),
    augment_ratio: float = typer.Option(
        0.70,
        "--augment-ratio",
        min=0.0,
        max=0.95,
        help="Share of training windows that come from augmented clips.",
    ),
    epochs: int = typer.Option(300, "--epochs", help="Maximum epochs."),
    batch_size: int = typer.Option(16, "--batch-size", help="Batch size."),
    lr: float = typer.Option(1e-3, "--lr", help="Adam learning rate."),
    patience: int = typer.Option(30, "--patience", help="Early-stop patience."),
    min_originals: int = typer.Option(
        0,
        "--min-originals",
        help="Per-label originals minimum (0 = no minimum, the v1 default).",
    ),
) -> None:
    """Train the v1 model in one command (features + training + thresholds)."""
    from ultron_model import train as t8

    classes = _parse_labels(labels)
    try:
        prof = get_profile(profile)
    except ValueError as exc:
        _fail(exc)

    ok, errors = validate_registry(registry)
    if not ok:
        typer.secho("error: invalid registry:\n  " + "\n  ".join(errors), err=True, fg="red")
        raise typer.Exit(code=2)

    code = validate(dataset)
    if code != 0:
        typer.secho(
            "error: dataset validation failed — fix the files above and re-run.",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    if augment:
        try:
            aug = build_augmented(dataset, seed=seed, variants=augment_variants)
        except (ValueError, OSError) as exc:
            _fail(exc)
        typer.echo(
            f"augment: {aug['clips']} clips → {aug['written']} new variants "
            f"({aug['skipped']} already present)"
        )

    try:
        summary = build_archive(
            dataset_root=dataset,
            out_path=archive_out,
            profile=prof,
            include_augmented=augment,
            augmented_ratio=augment_ratio,
        )
    except FeaturesError as exc:
        _fail(exc)

    typer.echo(
        f"features: {summary['n_clips']} clips → {summary['n_rows']} windows → {archive_out}"
    )
    typer.echo(f"  profile: {prof.name} ({prof.feature}, {prof.coeffs} coeffs, {prof.arch})")
    if augment:
        typer.echo(
            f"  augmented windows: {summary.get('augmented_rows', 0)} "
            f"(target {augment_ratio:.0%} of the mix)"
        )
    typer.echo(f"  split hash: {summary['split_hash']}")
    for label, count in summary["clips_per_label"].items():
        typer.echo(f"  {label}: {count} clips / {summary['rows_per_label'][label]} windows")

    missing = [label for label in classes if label not in summary["clips_per_label"]]
    if missing:
        _fail(
            FeaturesError(
                "no clips recorded for trained label(s): "
                f"{', '.join(missing)} — run `ultron collect --label <id>` first"
            )
        )

    holdout: Optional[dict] = None
    if (dataset / "holdout").is_dir():
        try:
            holdout = extract_holdout(dataset, set(classes), profile=prof)
        except FeaturesError as exc:
            typer.secho(f"warning: hold-out ignored ({exc})", err=True, fg=typer.colors.YELLOW)

    try:
        report, _model, checkpoint = t8.run_training(
            archive_out,
            holdout,
            registry,
            seed=seed,
            epochs=epochs,
            batch_size=batch_size,
            lr=lr,
            patience=patience,
            classes=classes,
            min_originals=min_originals,
            profile=prof.name,
        )
        t8.write_checkpoint(out_checkpoint, checkpoint)
        t8.write_json(out_report, report)
        if holdout is not None:
            t8.write_holdout_report_md(out_holdout_md, report)
    except t8.TrainError as exc:
        _fail(exc)

    trained = list(report["class_order"])
    counts = report["dataset_counts"]
    typer.echo(
        f"train: {len(report['class_order'])} classes [{' '.join(trained)}] "
        f"(seed {report['seed']}, best epoch {report['fit']['best_epoch']}/"
        f"{report['fit']['epochs_run']})"
    )
    typer.echo(f"  originals: {json.dumps(counts['originals_per_label'])}")
    typer.echo(
        "  val (memorization context): "
        f"acc {report['val_memorization_context']['accuracy']:.4f}"
    )

    if holdout is not None:
        thresholds, sweep = t8.run_sweep(checkpoint, holdout)
        t8.write_json(thresholds_out, thresholds)
        t8.write_json(sweep_report_out, sweep)
        fresh = report["holdout_fresh"]
        typer.echo(f"  fresh hold-out: acc {fresh['accuracy']:.4f}")
        for label in trained:
            typer.echo(
                f"    {label}: recall {fresh['recall_per_class'][label]:.4f} "
                f"({fresh['support_per_class'][label]} windows)"
            )
        chosen = sweep["chosen"]
        typer.echo(
            f"  thresholds: {chosen['threshold']:.2f} × margin {chosen['margin']:.2f}"
            f" → {thresholds_out}"
        )
    else:
        t8.write_json(
            thresholds_out,
            t8.thresholds_document(trained, DEFAULT_THRESHOLD, DEFAULT_MARGIN),
        )
        typer.echo(
            f"  no hold-out — default thresholds "
            f"{DEFAULT_THRESHOLD:.2f} × {DEFAULT_MARGIN:.2f} → {thresholds_out}"
        )

    typer.echo(f"  checkpoint: {out_checkpoint}")
    typer.echo(f"  report:     {out_report}")
    typer.echo(f"  versions: torch {report['versions']['torch']}, "
               f"numpy {report['versions']['numpy']}, python {report['versions']['python']}")
