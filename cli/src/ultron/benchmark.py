"""`ultron benchmark` — train one model per profile and score them on the fresh hold-out.

Profiles come from :mod:`ultron_model.profiles` (mfcc13, mfcc26, logmel40,
mfcc_delta39, conv3264). Every model is trained with the same seed, class set
and 70% augmentation mix, then scored on the same ``dataset/holdout`` windows.

Report: accuracy, per-class precision/recall/F1, macro/weighted F1 and
one-vs-rest ROC-AUC, plus the confusion matrix. Written to
``build/benchmark/report.md`` and ``report.json``.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import typer

from ultron.features import build_archive, extract_holdout
from ultron_model import train as t8
from ultron_model.profiles import PROFILES, get_profile

DEFAULT_LABELS = "wake,noise,la,lb,lm,gi,gd"


def _confusion(y_true: np.ndarray, y_pred: np.ndarray, n: int) -> np.ndarray:
    cm = np.zeros((n, n), dtype=int)
    for t, p in zip(y_true, y_pred):
        cm[int(t), int(p)] += 1
    return cm


def _prf(cm: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    tp = np.diag(cm).astype(float)
    fp = cm.sum(axis=0) - tp
    fn = cm.sum(axis=1) - tp
    precision = np.divide(tp, tp + fp, out=np.zeros_like(tp), where=(tp + fp) > 0)
    recall = np.divide(tp, tp + fn, out=np.zeros_like(tp), where=(tp + fn) > 0)
    f1 = np.divide(
        2 * precision * recall,
        precision + recall,
        out=np.zeros_like(tp),
        where=(precision + recall) > 0,
    )
    return precision, recall, f1


def _auc_ovr(y_true: np.ndarray, scores: np.ndarray, n: int) -> tuple[float, list[float | None]]:
    """One-vs-rest ROC-AUC (rank/Mann-Whitney, average ties)."""
    per_class: list[float | None] = []
    aucs = []
    for c in range(n):
        y = (y_true == c).astype(int)
        if y.min() == y.max():
            per_class.append(None)
            continue
        s = scores[:, c]
        order = np.argsort(s, kind="mergesort")
        ranks = np.empty(len(s), dtype=float)
        ranks[order] = np.arange(1, len(s) + 1)
        # average ranks for ties
        _vals, inv, counts = np.unique(s, return_inverse=True, return_counts=True)
        for i, cnt in enumerate(counts):
            if cnt > 1:
                ranks[inv == i] = ranks[inv == i].mean()
        n_pos = int(y.sum())
        n_neg = len(y) - n_pos
        auc = (ranks[y == 1].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
        per_class.append(float(auc))
        aucs.append(auc)
    return (float(np.mean(aucs)) if aucs else 0.0), per_class


def evaluate(probs: np.ndarray, y_true: np.ndarray, classes: list[str]) -> dict:
    n = len(classes)
    y_pred = probs.argmax(axis=1)
    cm = _confusion(y_true, y_pred, n)
    precision, recall, f1 = _prf(cm)
    support = cm.sum(axis=1)
    accuracy = float(np.trace(cm) / cm.sum()) if cm.sum() else 0.0
    macro_f1 = float(np.mean(f1))
    weighted_f1 = float(np.average(f1, weights=support))
    auc_macro, aucs = _auc_ovr(y_true, probs, n)
    return {
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "roc_auc_macro": auc_macro,
        "classes": classes,
        "per_class": {
            cls: {
                "precision": float(precision[i]),
                "recall": float(recall[i]),
                "f1": float(f1[i]),
                "roc_auc": aucs[i],
                "support": int(support[i]),
            }
            for i, cls in enumerate(classes)
        },
        "confusion": cm.tolist(),
    }


def _report_md(results: dict[str, dict], labels: list[str]) -> str:
    lines = [
        "# Model profile benchmark",
        "",
        f"- classes: `{' '.join(labels)}`",
        "- seed: 43, augmentation: 70% augmented / 30% originals",
        "- hold-out: 10 device clips per class, never trained or augmented",
        "",
        "## Summary",
        "",
        "| profile | feature | coeffs | arch | accuracy | macro F1 | weighted F1 | ROC-AUC (OvR) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, r in results.items():
        lines.append(
            f"| `{name}` | {r['feature']} | {r['coeffs']} | {r['arch']} | "
            f"{r['metrics']['accuracy']:.4f} | {r['metrics']['macro_f1']:.4f} | "
            f"{r['metrics']['weighted_f1']:.4f} | {r['metrics']['roc_auc_macro']:.4f} |"
        )
    for name, r in results.items():
        order = r["metrics"]["classes"]
        lines += ["", f"## `{name}`", "", "| class | precision | recall | F1 | ROC-AUC | support |", "|---|---|---|---|---|---|"]
        for cls in order:
            m = r["metrics"]["per_class"][cls]
            auc = "-" if m["roc_auc"] is None else f"{m['roc_auc']:.4f}"
            lines.append(
                f"| {cls} | {m['precision']:.4f} | {m['recall']:.4f} | "
                f"{m['f1']:.4f} | {auc} | {m['support']} |"
            )
        lines += ["", "Confusion (rows=true, cols=pred):", "", "```"]
        lines.append("      " + " ".join(f"{c:>5}" for c in order))
        for cls, row in zip(order, r["metrics"]["confusion"]):
            lines.append(f"{cls:5} " + " ".join(f"{v:5d}" for v in row))
        lines.append("```")
    lines.append("")
    return "\n".join(lines)


def benchmark_command(
    dataset: Path = typer.Option(Path("dataset"), "--dataset", "-d"),
    labels: str = typer.Option(DEFAULT_LABELS, "--labels"),
    profiles: str = typer.Option(",".join(PROFILES), "--profiles"),
    epochs: int = typer.Option(300, "--epochs"),
    out: Path = typer.Option(Path("build/benchmark"), "--out", "-o"),
    registry: Path = typer.Option(Path("model/registry.json"), "--registry"),
) -> None:
    """Train one model per profile and write a metrics report."""
    chosen = [p.strip() for p in profiles.split(",") if p.strip()]
    classes = [c.strip() for c in labels.split(",") if c.strip()]
    out.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}

    for name in chosen:
        try:
            prof = get_profile(name)
        except ValueError as exc:
            typer.secho(f"error: {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(code=2) from exc
        typer.echo(f"== {name} ({prof.feature}, {prof.coeffs} coeffs, {prof.arch})")
        archive = out / f"{name}.npz"
        build_archive(
            dataset,
            archive,
            profile=prof,
            include_augmented=True,
            augmented_ratio=0.70,
        )
        holdout = extract_holdout(dataset, set(classes), profile=prof)
        report, model, ckpt = t8.run_training(
            archive,
            holdout,
            registry,
            seed=43,
            epochs=epochs,
            classes=classes,
            profile=prof.name,
            min_originals=0,
        )
        t8.write_checkpoint(out / f"{name}.pt", ckpt)
        order = list(report["class_order"])
        index = {c: i for i, c in enumerate(order)}
        y_true = np.array([index[str(x)] for x in holdout["labels"]])
        probs = t8.predict_probs(model, holdout["features"])
        metrics = evaluate(probs, y_true, order)
        results[name] = {
            "profile": name,
            "feature": prof.feature,
            "coeffs": prof.coeffs,
            "arch": prof.arch,
            "metrics": metrics,
        }
        typer.echo(
            f"   acc {metrics['accuracy']:.4f}  macroF1 {metrics['macro_f1']:.4f}  "
            f"AUC {metrics['roc_auc_macro']:.4f}"
        )

    (out / "report.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out / "report.md").write_text(_report_md(results, classes), encoding="utf-8")
    typer.secho(f"report: {out / 'report.md'}", fg=typer.colors.GREEN)
