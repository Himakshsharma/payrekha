import type { Check } from "../lib/api";
import { words } from "../lib/format";
import rules from "../rules.json";

const RULES: Record<string, string[] | undefined> = rules;

export function ruleName(code: string): string {
  return RULES[code]?.[0] ?? words(code);
}

/** What the checker writes next to a rule. The hosted page uses the same wording. */
export function ruleText(check: Check): string {
  const [right, wrong] = RULES[check.code] ?? [words(check.code), check.message];
  if (check.passed) return right ?? "";
  return (wrong ?? "").replace("{actual}", check.actual).replace("{allowed}", check.allowed);
}

/** One line of the checker's list. It opens and says why the rule exists. */
export function Rule({ check, look }: { check: Check; look: string }) {
  return (
    <li className={look}>
      <details>
        <summary className="wrap">{ruleText(check)}</summary>
        <p className="why">{RULES[check.code]?.[2]}</p>
      </details>
    </li>
  );
}

export function Checks({ checks }: { checks: Check[] }) {
  const wrong = checks.filter((check) => !check.passed);
  const right = checks.filter((check) => check.passed);
  return (
    <>
      {wrong.length > 0 && (
        <ul className="rules pb-8!">
          {wrong.map((check) => (
            <Rule
              key={check.code}
              check={check}
              look={check.severity === "BLOCK" ? "wrong" : "asks"}
            />
          ))}
        </ul>
      )}
      <ul className="rules passed">
        {right.map((check) => (
          <Rule key={check.code} check={check} look="small" />
        ))}
      </ul>
      <div className="foot">
        <span className="marks">
          {right.length}/{checks.length}
        </span>
        <span className="faint">rules passed. Open any rule to see why it is there.</span>
      </div>
    </>
  );
}
