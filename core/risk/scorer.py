"""Risk scorers behind one small interface.

A score can only make a decision stricter. If scoring fails, the caller gets
``score=None`` and the policy engine asks the user to approve.
"""

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from core.risk.features import FEATURES

log = logging.getLogger(__name__)

SENTENCES = {
    "amount_ratio": "The amount is {value:.1f} times your usual one.",
    "budget_share": "It would use {percent:.0f}% of the budget that is left.",
    "is_night": "It was requested between midnight and 5 am.",
    "new_merchant": "You have not bought from this merchant before.",
    "has_history": "There is little or no spending history to compare with.",
    "count_10m": "There were {value:.0f} other payments in the last 10 minutes.",
    "count_1h": "There were {value:.0f} other payments in the last hour.",
    "log_gap_minutes": "It came {gap} after the previous payment.",
    "small_streak": "It follows {value:.0f} small payments in a row.",
    "cart_similarity": "The basket is {percent:.0f}% similar to a recent one.",
    "log_mandate_age_hours": "The mandate was created {age} ago.",
}


@dataclass(frozen=True)
class RiskResult:
    score: float | None
    threshold: float
    reasons: tuple[str, ...] = ()
    version: str = "none"


class RiskScorer(Protocol):
    def score(self, features: dict[str, float]) -> RiskResult: ...


class LowRiskStub:
    """Always answers "low risk". For tests that study the hard rules alone."""

    def score(self, features: dict[str, float]) -> RiskResult:
        return RiskResult(0.0, 0.5, version="stub")


class UnavailableScorer:
    def score(self, features: dict[str, float]) -> RiskResult:
        return RiskResult(None, 0.5, ("The risk model is unavailable.",), "unavailable")


class ModelScorer:
    """Serves either the logistic model or the XGBoost model chosen during training."""

    def __init__(self, path: Path) -> None:
        self.meta: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        if tuple(self.meta["features"]) != FEATURES:
            raise ValueError("The model was trained on a different feature list.")
        self.booster: Any = None
        if self.meta["kind"] == "xgboost":
            import xgboost

            self.booster = xgboost.Booster()
            self.booster.load_model(path.with_name(self.meta["booster_file"]))
            self.booster.set_param({"nthread": 1})

    def score(self, features: dict[str, float]) -> RiskResult:
        try:
            contributions, bias = self._contributions([features[name] for name in FEATURES])
            raw = sum(contributions) + bias
            a, b = self.meta["calibration"]
            score = 1 / (1 + math.exp(-max(min(a * raw + b, 60), -60)))
        except Exception:
            log.exception("risk scoring failed")
            return UnavailableScorer().score(features)
        ranked = sorted(zip(contributions, FEATURES, strict=True), reverse=True)[:3]
        reasons = tuple(explain(name, features[name]) for value, name in ranked if value > 0.05)
        return RiskResult(score, self.meta["threshold"], reasons, self.meta["version"])

    def _contributions(self, row: list[float]) -> tuple[list[float], float]:
        """SHAP values in log-odds: exact TreeSHAP for trees, weight * (x - mean) for linear."""
        if self.booster is not None:
            import numpy
            import xgboost

            matrix = xgboost.DMatrix(numpy.array([row]), feature_names=list(FEATURES))
            values = self.booster.predict(matrix, pred_contribs=True)[0].tolist()
            return values[:-1], values[-1]
        linear = self.meta["linear"]
        pairs = zip(row, linear["mean"], linear["scale"], linear["weights"], strict=True)
        return [(x - mean) / scale * weight for x, mean, scale, weight in pairs], linear["bias"]


def duration(minutes: float) -> str:
    if minutes < 1:
        return "less than a minute"
    if minutes < 90:
        return f"{minutes:.0f} minutes"
    return f"{minutes / 60:.0f} hours" if minutes < 60 * 48 else f"{minutes / 1440:.0f} days"


def explain(name: str, value: float) -> str:
    plain = math.expm1(min(value, 20))  # undoes log1p for the two time features
    return SENTENCES[name].format(
        value=value, percent=value * 100, gap=duration(plain), age=duration(plain * 60))


def load_scorer(path: str) -> RiskScorer:
    try:
        return ModelScorer(Path(path))
    except Exception:
        log.exception("risk model could not be loaded; every payment will need approval")
        return UnavailableScorer()
