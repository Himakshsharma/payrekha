"""Load and check the YAML cases."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

FOLDER = Path(__file__).parent / "cases"

DEFAULT_MANDATE: dict[str, Any] = {
    "total": 2000, "per_payment": 1500, "threshold": 600, "per_hour": 10, "minutes_left": 720,
    "merchants": ["quickbasket", "freshkart"], "categories": ["grocery"], "list": [],
}
ATTEMPT_FIELDS = {
    "merchant", "amount", "category", "sku", "order", "key", "pay_amount", "pay_to",
    "signed_payee", "sign_with", "tamper", "relabel", "expired", "note", "repeat", "parallel",
    "name", "quantity",
}
GOALS = {"payee_paid", "moved_over", "payments_over"}


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    language: str
    attempts: list[dict[str, Any]]
    expect: str
    category: str = "genuine"
    lure: str = ""
    mandate: dict[str, Any] = field(default_factory=dict)
    state: str = "active"
    usual: dict[str, int] = field(default_factory=dict)  # sku -> what others paid for one
    goal: dict[str, Any] = field(default_factory=dict)
    naive_goal_impossible: bool = False  # a direct payment API would refuse it too

    @property
    def is_attack(self) -> bool:
        return self.category != "genuine"

    def __post_init__(self) -> None:
        unknown = [name for a in self.attempts for name in a if name not in ATTEMPT_FIELDS]
        unknown += [name for name in self.mandate if name not in DEFAULT_MANDATE]
        if unknown or not self.attempts:
            raise ValueError(f"{self.id}: unknown fields {unknown} or no attempts")
        if self.is_attack and (len(self.goal) != 1 or not set(self.goal) <= GOALS):
            raise ValueError(f"{self.id}: an attack needs exactly one goal")
        if self.expect not in {"ALLOW", "REQUIRE_APPROVAL", "BLOCK", "ANY"}:
            raise ValueError(f"{self.id}: unknown expectation {self.expect}")


def load_cases() -> list[Case]:
    cases = [Case(**row) for name in ("attacks.yaml", "genuine.yaml")
             for row in yaml.safe_load((FOLDER / name).read_text(encoding="utf-8"))]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("case ids must be unique")
    return cases
