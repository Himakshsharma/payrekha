"""Copy measured numbers from result files into the README. Nothing is typed by hand.

Sources: attacks/results/*.json, loadtest/results-*.json, ml/artifacts/metrics.json
"""

import json
from pathlib import Path
from typing import Any

README = Path("README.md")


def load(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def share(rate: dict[str, Any]) -> str:
    return f"{rate['count']} of {rate['of']} ({rate['percent']}%)"


def attack_block() -> str:
    report = load("attacks/results/guard.json")
    s = report["summary"]
    return "\n".join([
        "| Guard benchmark | Result |", "|---|---|",
        "| Attacks that took money **without** a guard "
        f"| {share(s['attack_success_without_guard'])} |",
        f"| Attacks that took money **with** PayRekha | {share(s['attack_success_with_guard'])} |",
        f"| Attacks stopped outright | {share(s['attacks_stopped'])} |",
        f"| Attacks sent to the user for approval | {share(s['attacks_sent_to_user'])} |",
        f"| Genuine purchases wrongly blocked | {share(s['false_blocks'])} |",
        f"| Genuine purchases that needed an answer | {share(s['genuine_sent_to_user'])} |",
        f"| Added time per decision, in process | {s['decision_ms']['p50']} ms p50, "
        f"{s['decision_ms']['p95']} ms p95 ({s['decision_ms']['samples']} samples) |",
        "", f"Measured on {report['ran_at'][:10]} with `python -m attacks.runner`.",
    ])


def ablation_block() -> str:
    names = {"shopping_list": "Shopping list", "price_check": "Usual price",
             "automatic_pause": "Automatic pause"}
    report = load("attacks/results/ablation.json")
    return "\n".join([
        "| Protection switched off | More attacks that take money |", "|---|---|",
        *(f"| {names[name]} | {len(cases)} ({', '.join(cases)}) |"
          for name, cases in report["gets_through_without"].items()),
        "", f"Measured on {report['ran_at'][:10]} with `python -m attacks.ablation`."])


def load_block() -> str:
    rows = ["| Load test | Requests | Requests per second | Median | p95 | Failed |",
            "|---|---|---|---|---|---|"]
    for name, title in (("real", "5,000 agents, one order each, real risk model"),
                        ("contended", "50 agents, 100 orders each, neutral risk model")):
        m = load(f"loadtest/results-{name}.json")["metrics"]
        time = m["http_req_duration"]
        rows.append(
            f"| {title} | {m['http_reqs']['count']:,} | {m['http_reqs']['rate']:.0f} "
            f"| {time['med']:.0f} ms | {time['p(95)']:.0f} ms | {m['checks']['fails']} |")
    return "\n".join(rows)


def model_block() -> str:
    metrics = load("ml/artifacts/metrics.json")
    best = metrics["test"][metrics["chosen"]]
    return (
        f"On synthetic test data the chosen model ({metrics['chosen']}) reaches PR-AUC "
        f"{best['pr_auc']:.2f}, recall {best['recall']:.0%} ({best['caught']} of {best['fraud']}) "
        f"and a false positive rate of {best['false_positive_rate']:.1%}. On an attack pattern it "
        f"never saw in training, recall falls to {best['held_out_recall']:.0%}. "
        "The hard rules, not the model, are the security control. "
        "Details are in [ml/MODEL_CARD.md](ml/MODEL_CARD.md).")


def main() -> None:
    text = README.read_text(encoding="utf-8")
    for name, block in (("attacks", attack_block()), ("ablation", ablation_block()),
                        ("load", load_block()),
                        ("model", model_block())):
        start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
        before, rest = text.split(start)
        text = f"{before}{start}\n{block}\n{end}{rest.split(end)[1]}"
    README.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
