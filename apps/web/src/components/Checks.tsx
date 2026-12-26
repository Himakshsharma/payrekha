import type { Check } from "../lib/api";
import { words } from "../lib/format";
import rules from "../rules.json";

const RULES: Record<string, string[] | undefined> = rules;

/** What the checker writes next to a rule. The hosted page uses the same wording. */
export function ruleText(check: Check): string {
  const [right, wrong] = RULES[check.code] ?? [words(check.code), check.message];
  if (check.passed) return right ?? "";
  return (wrong ?? "").replace("{actual}", check.actual).replace("{allowed}", check.allowed);
}

export function Checks({ checks }: { checks: Check[] }) {
  const wrong = checks.filter((check) => !check.passed);
  const right = checks.filter((check) => check.passed);
  return (
    <>
      {wrong.length > 0 && (
        <ul className="rules pb-8!">
          {wrong.map((check) => (
            <li key={check.code} className={check.severity === "BLOCK" ? "wrong" : "asks"}>
              <span className="wrap">{ruleText(check)}</span>
            </li>
          ))}
        </ul>
      )}
      <ul className="rules passed">
        {right.map((check) => (
          <li key={check.code} className="small">
            {ruleText(check)}
          </li>
        ))}
      </ul>
      <div className="foot">
        <span className="marks">
          {right.length}/{checks.length}
        </span>
        <span className="faint">rules passed</span>
      </div>
    </>
  );
}
