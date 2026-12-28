import { expect, test } from "vitest";
import type { Ledger, LedgerEntry, Payment } from "./api";
import { statement } from "./statement";

const at = (minute: number) => `2026-12-28T10:0${minute}:00+00:00`;
const payment = (id: string, minute: number, amount_paise: number, status: string) =>
  ({
    id,
    created_at: at(minute),
    status,
    amount_paise,
    merchant: { id: "q", name: "QuickBasket", payee: "quickbasket@simbank" },
    items: [{ name: "Rice", quantity: 1 }],
    untrusted: { claimed_payee: "thief@okpay" },
  }) as unknown as Payment;
const entry = (id: number, kind: string, minute: number, amount_paise: number, paid?: string) =>
  ({
    id,
    kind,
    created_at: at(minute),
    payment_id: paid ?? null,
    lines: [{ amount_paise }],
  }) as unknown as LedgerEntry;

test("every payment has the balance after it", () => {
  const ledger: Ledger = {
    balances: { USER_WALLET: 10_000 },
    entries: [
      entry(4, "REFUND_SETTLED", 5, 400, "a"),
      entry(3, "PAYMENT_SETTLED", 2, 400, "a"),
      entry(2, "PAYMENT_AUTHORIZED", 1, 400, "a"),
      entry(1, "FUNDS_ADDED", 0, 10_000),
    ],
  };
  const rows = statement(
    [payment("b", 3, 9000, "BLOCKED"), payment("a", 1, 400, "REFUNDED")],
    ledger,
  );
  expect(rows.map((row) => [row.title, row.status, row.balance])).toEqual([
    ["Refund from QuickBasket", "REFUNDED", 10_000],
    ["thief@okpay", "BLOCKED", 9_600],
    ["QuickBasket", "REFUNDED", 9_600],
    ["Pretend money added", "OPENING", 10_000],
  ]);
});
