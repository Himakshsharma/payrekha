"""Train, compare and save the risk model. Run: python -m ml.train

Writes ml/artifacts/ and the results table inside ml/MODEL_CARD.md.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import xgboost as xgb
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss

from core.risk.features import FEATURES
from ml.generate import DAYS, HELD_OUT_PATTERN, SEEN_PATTERNS, START, generate

OUT = Path("ml/artifacts")
CARD = Path("ml/MODEL_CARD.md")
SEED = 7
USERS = 5000
COST_MISSED_FRAUD = 25  # one missed fraud hurts as much as 25 unnecessary approvals
COST_EXTRA_APPROVAL = 1
MIN_GAIN = 0.02  # XGBoost must beat the simpler model by this much on validation PR-AUC


def matrix(rows: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    return (np.array([[row[name] for name in FEATURES] for row in rows], dtype=float),
            np.array([row["fraud"] for row in rows]))


def split(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Later time and different users for validation and test. One pattern is held out."""
    cut_a, cut_b = START + timedelta(days=DAYS * 0.6), START + timedelta(days=DAYS * 0.8)
    parts: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": [], "held_out": []}
    for row in rows:
        group = row["user"] % 5
        if row["pattern"] == HELD_OUT_PATTERN:
            parts["held_out"].append(row)
        elif row["at"] < cut_a and group < 3:
            parts["train"].append(row)
        elif cut_a <= row["at"] < cut_b and group == 3:
            parts["val"].append(row)
        elif row["at"] >= cut_b and group == 4:
            parts["test"].append(row)
    return parts


def sigmoid(raw: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(raw, -60, 60)))


def rule_score(x: np.ndarray) -> np.ndarray:
    """The simple rule: a much larger amount than usual, or many payments in ten minutes."""
    column = {name: x[:, i] for i, name in enumerate(FEATURES)}
    return np.maximum(column["amount_ratio"] / 6, column["count_10m"] / 4)


def best_threshold(y: np.ndarray, score: np.ndarray) -> float:
    grid = np.unique(np.quantile(score, np.linspace(0, 1, 800)))
    costs = [COST_MISSED_FRAUD * np.sum((score < t) & (y == 1))
             + COST_EXTRA_APPROVAL * np.sum((score >= t) & (y == 0)) for t in grid]
    return float(grid[int(np.argmin(costs))])


def calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    index = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, bins - 1)
    return float(sum(np.mean(index == b) * abs(p[index == b].mean() - y[index == b].mean())
                     for b in range(bins) if np.any(index == b)))


def report(y: np.ndarray, score: np.ndarray, threshold: float) -> dict[str, float | int]:
    flagged = score >= threshold
    hit = int(np.sum(flagged & (y == 1)))
    return {"pr_auc": round(float(average_precision_score(y, score)), 4),
            "precision": round(hit / max(int(flagged.sum()), 1), 4),
            "recall": round(hit / max(int(y.sum()), 1), 4),
            "false_positive_rate": round(float(np.mean(flagged[y == 0])), 4),
            "caught": hit, "fraud": int(y.sum()), "genuine": int(np.sum(y == 0))}


def main() -> None:
    parts = split(generate(USERS, SEED))
    (x_train, y_train), (x_val, y_val), (x_test, y_test) = (
        matrix(parts[name]) for name in ("train", "val", "test"))
    x_held, _ = matrix(parts["held_out"])

    mean, scale = x_train.mean(0), np.where(x_train.std(0) == 0, 1, x_train.std(0))
    linear = LogisticRegression(max_iter=2000, C=1.0).fit((x_train - mean) / scale, y_train)
    booster = xgb.train(
        {"objective": "binary:logistic", "max_depth": 4, "eta": 0.06, "subsample": 0.8,
         "colsample_bytree": 0.8, "min_child_weight": 5, "lambda": 3, "seed": SEED, "nthread": 2,
         "eval_metric": "aucpr"},
        xgb.DMatrix(x_train, y_train, feature_names=list(FEATURES)), 600,
        evals=[(xgb.DMatrix(x_val, y_val, feature_names=list(FEATURES)), "val")],
        early_stopping_rounds=40, verbose_eval=False)
    booster = booster[: booster.best_iteration + 1]

    raw = {
        "logistic": lambda x: linear.decision_function((x - mean) / scale),
        "xgboost": lambda x: booster.predict(
            xgb.DMatrix(x, feature_names=list(FEATURES)), output_margin=True).astype(float),
    }
    platt = {}
    for name, score in raw.items():
        fit = LogisticRegression(C=1e6).fit(score(x_val).reshape(-1, 1), y_val)
        platt[name] = (float(fit.coef_[0, 0]), float(fit.intercept_[0]))
    scorers = {"rule": rule_score} | {
        name: (lambda x, n=name: sigmoid(platt[n][0] * raw[n](x) + platt[n][1])) for name in raw}

    results: dict[str, Any] = {}
    thresholds = {}
    for name, score in scorers.items():
        thresholds[name] = best_threshold(y_val, score(x_val))
        results[name] = report(y_test, score(x_test), thresholds[name])
        results[name]["val_pr_auc"] = round(float(average_precision_score(y_val, score(x_val))), 4)
        results[name]["held_out_recall"] = round(
            float(np.mean(score(x_held) >= thresholds[name])), 4)
        if name != "rule":
            p = score(x_test)
            results[name]["calibration_error"] = round(calibration_error(y_test, p), 4)
            results[name]["brier"] = round(float(brier_score_loss(y_test, p)), 4)
    gain = results["xgboost"]["val_pr_auc"] - results["logistic"]["val_pr_auc"]
    chosen = "xgboost" if gain >= MIN_GAIN else "logistic"
    by_pattern = {}
    for pattern in SEEN_PATTERNS:
        rows = [row for row in parts["test"] if row["pattern"] == pattern]
        if rows:
            flagged = scorers[chosen](matrix(rows)[0]) >= thresholds[chosen]
            by_pattern[pattern] = {"caught": int(flagged.sum()), "rows": len(rows)}

    OUT.mkdir(parents=True, exist_ok=True)
    booster.save_model(OUT / "model.ubj")
    contributions = np.abs(booster.predict(
        xgb.DMatrix(x_test, feature_names=list(FEATURES)), pred_contribs=True)[:, :-1]).mean(0)
    importance = {n: round(float(v), 4) for n, v in
                  sorted(zip(FEATURES, contributions, strict=True), key=lambda p: -p[1])}
    (OUT / "model.json").write_text(json.dumps({
        "version": f"1.0.0-{chosen}", "kind": chosen, "features": list(FEATURES),
        "threshold": thresholds[chosen], "calibration": platt[chosen],
        "booster_file": "model.ubj",
        "linear": {"mean": mean.tolist(), "scale": scale.tolist(),
                   "weights": linear.coef_[0].tolist(), "bias": float(linear.intercept_[0])},
    }, indent=1), encoding="utf-8")
    metrics = {
        "chosen": chosen, "threshold": round(thresholds[chosen], 4),
        "rows": {name: {"total": len(rows), "fraud": sum(r["fraud"] for r in rows)}
                 for name, rows in parts.items()},
        "test": results, "test_recall_by_pattern": by_pattern,
        "mean_absolute_shap": importance,
    }
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    write_card(metrics)
    print(json.dumps(metrics, indent=2))


def write_card(metrics: dict[str, Any]) -> None:
    head = ("| Model | PR-AUC | Precision | Recall | False positive rate | Calibration error "
            "| Recall on the held-out pattern |\n|---|---|---|---|---|---|---|\n")
    lines = [
        f"| {name} | {r['pr_auc']:.3f} | {r['precision']:.1%} | {r['recall']:.1%} "
        f"({r['caught']} of {r['fraud']}) | {r['false_positive_rate']:.2%} "
        f"| {r.get('calibration_error', 'n/a')} | {r['held_out_recall']:.1%} |"
        for name, r in metrics["test"].items()]
    patterns = "\n".join(f"| {name} | {r['caught']} of {r['rows']} |"
                         for name, r in metrics["test_recall_by_pattern"].items())
    sizes = "\n".join(f"| {name} | {r['total']} | {r['fraud']} |"
                      for name, r in metrics["rows"].items())
    block = (
        f"Chosen model: **{metrics['chosen']}**, threshold {metrics['threshold']}.\n\n"
        f"{head}" + "\n".join(lines)
        + f"\n\n| Attack pattern in the test set | Caught |\n|---|---|\n{patterns}"
        + f"\n\n| Split | Rows | Fraud rows |\n|---|---|---|\n{sizes}\n")
    text = CARD.read_text(encoding="utf-8")
    start, end = "<!-- results:start -->", "<!-- results:end -->"
    before, rest = text.split(start)
    CARD.write_text(f"{before}{start}\n{block}{end}{rest.split(end)[1]}", encoding="utf-8")


if __name__ == "__main__":
    main()
