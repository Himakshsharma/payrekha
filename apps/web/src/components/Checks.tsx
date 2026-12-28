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

const MAIN = [
  "PAYEE_MISMATCH",
  "AMOUNT_INVALID",
  "PER_PAYMENT_LIMIT",
  "BUDGET_EXCEEDED",
  "ABOVE_APPROVAL_THRESHOLD",
];
const place = (check: Check) => {
  const at = MAIN.indexOf(check.code);
  return at < 0 ? MAIN.length : at;
};

function Line({ check, why = false }: { check: Check; why?: boolean }) {
  return (
    <li>
      <MarkIcon kind={kindOf(check)} />
      <span className="wrap">
        {ruleName(check.code)}
        {(why || !check.passed) && (
          <small>
            {!check.passed && ruleText(check)} {why && RULES[check.code]?.[2]}
          </small>
        )}
      </span>
    </li>
  );
}

/** The five checks that people ask about, and every other check that failed. */
export function MainChecks({ checks }: { checks: Check[] }) {
  const shown = checks
    .filter((check) => MAIN.includes(check.code) || !check.passed)
    .toSorted((a, b) => place(a) - place(b));
  return (
    <ul className="checks">
      {shown.map((check) => (
        <Line key={check.code} check={check} />
      ))}
      <li>
        <MarkIcon kind="tick" />
        {checks.length - shown.length} other checks passed
      </li>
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
            <Line key={check.code} check={check} why />
          ))}
      </ul>
    </details>
  );
}
