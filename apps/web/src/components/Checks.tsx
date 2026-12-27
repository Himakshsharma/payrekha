import type { Check } from "../lib/api";
import { words } from "../lib/format";
import { MarkIcon, type Mark } from "./ui";
import rules from "../rules.json";

const RULES: Record<string, string[] | undefined> = rules;

export function ruleName(code: string): string {
  return RULES[code]?.[0] ?? words(code);
}

/** The words next to a rule. The hosted page uses the same file. */
export function ruleText(check: Check): string {
  const [right, wrong] = RULES[check.code] ?? [words(check.code), check.message];
  if (check.passed) return right ?? "";
  if (check.code === "AMOUNT_INVALID" && check.actual === check.allowed)
    return "The amount comes from a bill that cannot be trusted.";
  return (wrong ?? "").replace("{actual}", check.actual).replace("{allowed}", check.allowed);
}

const kindOf = (check: Check): Mark =>
  check.passed ? "tick" : check.severity === "BLOCK" ? "cross" : "ask";
/** Hard stops first, then questions, then what is fine. */
const rank = (check: Check) => ({ cross: 0, ask: 1, tick: 2 })[kindOf(check)];

/** The few rules that explain the answer. The full list is one click away. */
export function Reasons({ checks }: { checks: Check[] }) {
  const failed = checks.filter((check) => !check.passed).toSorted((a, b) => rank(a) - rank(b));
  if (failed.length === 0) return null;
  return (
    <ul className="checks reasons">
      {failed.slice(0, 3).map((check) => (
        <li key={check.code}>
          <MarkIcon kind={kindOf(check)} />
          <span className="wrap">{ruleText(check)}</span>
        </li>
      ))}
    </ul>
  );
}

export function AllChecks({ checks }: { checks: Check[] }) {
  return (
    <details>
      <summary>See all {checks.length} checks</summary>
      <ul className="checks">
        {checks
          .toSorted((a, b) => rank(a) - rank(b))
          .map((check) => (
            <li key={check.code}>
              <MarkIcon kind={kindOf(check)} />
              <span className="wrap">
                {ruleText(check)}
                <span className="why">{RULES[check.code]?.[2]}</span>
              </span>
            </li>
          ))}
      </ul>
    </details>
  );
}
