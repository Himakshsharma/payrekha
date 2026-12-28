import type { Ledger, LedgerEntry, Payment } from "./api";

export interface Row {
  key: string;
  at: string;
  title: string;
  item: string;
  amount: number;
  status: string;
  balance: number;
  paymentId: string | null;
}

/** What an entry of the ledger does to the wallet. Settling moves money that is already on hold. */
const EFFECT: Record<string, number> = {
  FUNDS_ADDED: 1,
  PAYMENT_AUTHORIZED: -1,
  PAYMENT_REVERSED: 1,
  REFUND_SETTLED: 1,
};

/** Who asked for the money. For a stopped payment, that is not always the shop. */
function nameOf(payment: Payment | undefined): string {
  if (!payment) return "Payment";
  if (payment.status === "BLOCKED" || !payment.merchant) return payment.untrusted.claimed_payee;
  return payment.merchant.name;
}

function describe(entry: LedgerEntry | null, payment: Payment | undefined): [string, string] {
  const name = nameOf(payment);
  switch (entry?.kind) {
    case "FUNDS_ADDED":
      return ["Pretend money added", "OPENING"];
    case "PAYMENT_REVERSED":
      return [`Back from ${name}`, "REVERSED"];
    case "REFUND_SETTLED":
      return [`Refund from ${name}`, "REFUNDED"];
    default:
      return [name, payment?.status ?? "SUCCEEDED"];
  }
}

/**
 * The bank statement of the wallet, newest first, with the balance after each line. A stopped
 * payment is listed too, but it does not change the balance.
 */
export function statement(payments: Payment[], ledger: Ledger): Row[] {
  const byId = new Map(payments.map((payment) => [payment.id, payment]));
  const paid = new Set(
    ledger.entries
      .filter((entry) => entry.kind === "PAYMENT_AUTHORIZED")
      .map((entry) => entry.payment_id),
  );
  const events: { at: string; entry: LedgerEntry | null; payment: Payment | undefined }[] = [
    ...ledger.entries
      .filter((entry) => entry.kind in EFFECT)
      .map((entry) => ({
        at: entry.created_at,
        entry,
        payment: byId.get(entry.payment_id ?? ""),
      })),
    ...payments
      .filter((payment) => !paid.has(payment.id))
      .map((payment) => ({ at: payment.created_at, entry: null, payment })),
  ];
  let balance = ledger.balances.USER_WALLET ?? 0;
  return events
    .toSorted((a, b) => Date.parse(b.at) - Date.parse(a.at))
    .map(({ at, entry, payment }) => {
      const amount = entry?.lines[0]?.amount_paise ?? payment?.amount_paise ?? 0;
      const [title, status] = describe(entry, payment);
      const row: Row = {
        key: entry ? `entry-${entry.id}` : (payment?.id ?? at),
        at,
        title,
        item: payment?.items.map((item) => `${item.quantity} × ${item.name}`).join(", ") ?? "",
        amount,
        status,
        balance,
        paymentId: payment?.id ?? null,
      };
      balance -= (EFFECT[entry?.kind ?? ""] ?? 0) * amount;
      return row;
    });
}
