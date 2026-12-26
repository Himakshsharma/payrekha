import { Check as Tick, CircleHelp, X } from "lucide-react";
import type { Check } from "../lib/api";
import { words } from "../lib/format";

/** A rule code names the failure. When the rule passes, say what is right instead. */
const PASSED: Record<string, string> = {
  MANDATE_INACTIVE: "Mandate is active",
  ORDER_SIGNATURE_INVALID: "Order is signed",
  MERCHANT_NOT_ALLOWED: "Shop is allowed",
  PAYEE_MISMATCH: "Account is the right one",
  CATEGORY_NOT_ALLOWED: "Category is allowed",
  AMOUNT_INVALID: "Amount matches the order",
  PER_PAYMENT_LIMIT: "Within the payment limit",
  BUDGET_EXCEEDED: "Fits the budget",
  INSUFFICIENT_FUNDS: "Wallet has enough",
  ORDER_ALREADY_USED: "Order was not paid before",
  VELOCITY_LIMIT: "Within the hourly count",
  ABOVE_APPROVAL_THRESHOLD: "Below your question amount",
  POSSIBLE_SPLIT: "Not a split payment",
  POSSIBLE_DUPLICATE: "Not a repeat",
  RISK_HIGH: "Looks like your usual spending",
  APPROVAL_STALE: "Approval is still valid",
};

/** Failed rules first with what was asked and what is allowed. Passed rules stay compact. */
export function Checks({ checks }: { checks: Check[] }) {
  const failed = checks.filter((check) => !check.passed);
  const passed = checks.filter((check) => check.passed);
  return (
    <div>
      {failed.length > 0 && (
        <ul className="divide-y divide-rule border-y border-rule">
          {failed.map((check) => (
            <li key={check.code} className="flex gap-3 py-3">
              {check.severity === "BLOCK" ? (
                <X size={20} strokeWidth={3} className="mt-0.5 shrink-0" aria-label="Failed" />
              ) : (
                <CircleHelp
                  size={20}
                  strokeWidth={2.5}
                  className="mt-0.5 shrink-0 text-haldi"
                  aria-label="Needs your answer"
                />
              )}
              <div className="min-w-0">
                <p className="font-semibold">{check.message}</p>
                <p className="text-muted">
                  Asked for <span className="font-semibold break-all text-ink">{check.actual}</span>
                  , allowed{" "}
                  <span className="font-semibold break-words text-ink">{check.allowed}</span>
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <details className="mt-3" open={failed.length === 0}>
        <summary className="py-1 font-semibold">
          {passed.length} of {checks.length} rules passed
        </summary>
        <ul className="mt-1 grid gap-x-6 text-muted sm:grid-cols-2 xl:grid-cols-3">
          {passed.map((check) => (
            <li key={check.code} className="flex items-center gap-2">
              <Tick size={16} strokeWidth={3} className="shrink-0 text-peacock" aria-hidden />
              {PASSED[check.code] ?? words(check.code)}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
