import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useState, type ChangeEvent } from "react";
import { Empty, Loading, MarkIcon, Problem, Spinner, Status } from "../components/ui";
import {
  get,
  getText,
  post,
  type Health,
  type LedgerEntry,
  type Payment,
  type Reconciliation,
} from "../lib/api";
import { clock, inr, toPaise, when, words } from "../lib/format";
import { useLedger, useMandates, usePayment, usePayments } from "../lib/queries";

const TABS = ["Payments", "Account book", "Bank's copy", "Who did what"] as const;
type Tab = (typeof TABS)[number];

export function Accounts() {
  const [tab, setTab] = useState<Tab>("Payments");
  return (
    <section aria-label="Accounts" className="mt-14">
      <h2 className="heading">Where did the money go?</h2>
      <div className="mt-3 mb-6 flex gap-6 overflow-x-auto" role="group" aria-label="Ledger views">
        {TABS.map((name) => (
          <button
            key={name}
            aria-pressed={tab === name}
            onClick={() => setTab(name)}
            className="min-h-11 border-b-[3px] border-transparent text-lg whitespace-nowrap hover:border-rule aria-pressed:border-blue aria-pressed:text-blue"
          >
            {name}
          </button>
        ))}
      </div>
      <div>
        {tab === "Account book" && <Journal />}
        {tab === "Payments" && <Payments />}
        {tab === "Bank's copy" && <BankFile />}
        {tab === "Who did what" && <Audit />}
      </div>
    </section>
  );
}

const ACCOUNTS: Record<string, string> = {
  USER_WALLET: "Wallet",
  PAYMENT_CLEARING: "On hold",
  BANK_SETTLEMENT: "Bank",
};

function Journal() {
  const ledger = useLedger();
  if (ledger.isPending) return <Loading />;
  if (ledger.isError) return <Problem error={ledger.error} retry={() => void ledger.refetch()} />;
  return (
    <div className="grid gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1fr)_24rem]">
      <section aria-label="Account book" className="pr min-w-0">
        <p>Every rupee is written twice: a debit and a credit.</p>
        <ul className="rows">
          {ledger.data.entries.map((entry) => (
            <Entry key={entry.id} entry={entry} />
          ))}
        </ul>
      </section>
      <HealthPanel balances={ledger.data.balances} />
    </div>
  );
}

const ENTRIES: Record<string, string> = {
  FUNDS_ADDED: "Pretend money added",
  PAYMENT_AUTHORIZED: "Payment allowed",
  PAYMENT_SETTLED: "Payment done",
  PAYMENT_REVERSED: "Payment came back",
  REFUND_SETTLED: "Refund done",
};

function Entry({ entry }: { entry: LedgerEntry }) {
  const account = (side: string) =>
    entry.lines
      .filter((line) => line.side === side)
      .map((line) => ACCOUNTS[line.account])
      .join(", ");
  return (
    <li>
      <span className="money">{inr(entry.lines[0]?.amount_paise ?? 0)}</span>
      <span>
        {ENTRIES[entry.kind]} <span className="soft">{clock(entry.created_at)}</span>
      </span>
      <span>
        Debit {account("DEBIT")}, credit {account("CREDIT")}
      </span>
    </li>
  );
}

function HealthPanel({ balances }: { balances: Record<string, number> }) {
  const health = useQuery({
    queryKey: ["ledger", "health"],
    queryFn: () => get<Health>("/ledger/health"),
  });
  return (
    <aside aria-label="Balances and checks" className="pr">
      <p>
        {inr(balances.USER_WALLET ?? 0)} in the wallet, {inr(balances.PAYMENT_CLEARING ?? 0)} on
        hold.
      </p>
      <h3 className="heading mt-4">
        {health.data ? (health.data.healthy ? "It adds up" : "It does not add up") : "Adding up"}
      </h3>
      {health.isError && <Problem error={health.error} retry={() => void health.refetch()} />}
      <ul className="checks">
        {health.data?.invariants.map((item) => (
          <li key={item.code}>
            <MarkIcon kind={item.ok ? "tick" : "cross"} />
            <span className="wrap">
              {item.title}
              {!item.ok && `: ${item.violations.join(", ")}`}
            </span>
          </li>
        ))}
      </ul>
      <button
        className="button mt-4"
        onClick={() => void health.refetch()}
        disabled={health.isFetching}
      >
        {health.isFetching && <Spinner />} Add it up again
      </button>
    </aside>
  );
}

const BANK_MODES = [
  ["success", "Answers normally"],
  ["decline", "Declines"],
  ["timeout_after_debit", "Takes the money, then goes silent"],
  ["timeout_before_debit", "Goes silent and takes nothing"],
  ["duplicate_webhook", "Sends its answer twice"],
  ["out_of_order_webhook", "Sends updates in the wrong order"],
] as const;

function Payments() {
  const payments = usePayments();
  const [selected, setSelected] = useState<string | null>(null);
  const mode = useMutation({
    mutationFn: (value: string) => post("/demo/bank-mode", { body: { mode: value, count: 1 } }),
  });
  if (payments.isPending) return <Loading />;
  if (payments.isError)
    return <Problem error={payments.error} retry={() => void payments.refetch()} />;
  return (
    <div className="grid gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1fr)_26rem]">
      <section className="min-w-0" aria-label="Payments">
        <label className="pr mb-5 block max-w-sm">
          What the bank does next time
          <select
            className="input mt-1"
            defaultValue="success"
            onChange={(event) => mode.mutate(event.target.value)}
          >
            {BANK_MODES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <Problem error={mode.error} />
        {payments.data.length === 0 ? (
          <Empty title="No payments yet">Send the agent shopping first.</Empty>
        ) : (
          <ul className="divide-y divide-rule border-y border-rule">
            {payments.data.map((payment) => (
              <li key={payment.id}>
                <button
                  className="grid min-h-12 w-full grid-cols-[5.5rem_1fr] items-center gap-x-4 px-2 sm:grid-cols-[6.5rem_1fr_auto] py-1.5 text-left hover:bg-wash aria-pressed:bg-wash"
                  aria-pressed={payment.id === selected}
                  onClick={() => setSelected(payment.id)}
                >
                  <span className="font-semibold">{inr(payment.amount_paise)}</span>
                  <span className="min-w-0">
                    <span className="block truncate">
                      {payment.merchant?.name ?? "Unknown merchant"}
                    </span>
                    <span className="text-[0.9375rem] text-soft">{when(payment.created_at)}</span>
                  </span>
                  <span className="max-sm:col-start-2">
                    <Status value={payment.status} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <PaymentDetail id={selected} />
    </div>
  );
}

function PaymentDetail({ id }: { id: string | null }) {
  const query = usePayment(id);
  if (id === null)
    return <Empty title="Pick a payment">See every step it took, or get the money back.</Empty>;
  if (query.isError) return <Problem error={query.error} />;
  const payment = query.data;
  if (!payment || payment.id !== id) return <Loading />;
  return (
    <section aria-label="Payment detail" className="min-w-0">
      <h3 className="heading">
        {inr(payment.amount_paise)} to {payment.merchant?.name ?? "an unknown merchant"}
      </h3>
      <p className="break-all text-soft">{payment.id}</p>
      <ol className="mt-4 border-l-2 border-ink pl-5">
        {payment.timeline?.map((event) => (
          <li key={event.seq} className="relative pb-4 last:pb-0">
            <span
              className="absolute top-2 -left-[1.625rem] size-2.5 rounded-full bg-ink"
              aria-hidden
            />
            <span className="font-semibold">{words(event.type)}</span>
            <span className="block text-soft">{clock(event.at)}</span>
          </li>
        ))}
      </ol>
      {payment.failure_reason && (
        <p className="mt-4">Reason: {words(payment.failure_reason).toLowerCase()}</p>
      )}
      {(payment.status === "SUCCEEDED" || payment.status === "PARTIALLY_REFUNDED") && (
        <Refund key={payment.id} payment={payment} />
      )}
    </section>
  );
}

function Refund({ payment }: { payment: Payment }) {
  const client = useQueryClient();
  const left = payment.amount_paise - payment.refunded_paise - payment.refund_pending_paise;
  const [amount, setAmount] = useState(String(left / 100));
  const [key, setKey] = useState(() => crypto.randomUUID());
  const refund = useMutation({
    mutationFn: () => {
      const paise = toPaise(amount);
      if (!paise) throw new Error("Write an amount in rupees, for example 100.");
      return post(`/payments/${payment.id}/refunds`, {
        body: { amount_paise: paise },
        headers: { "Idempotency-Key": key },
      });
    },
    onSuccess: () => {
      setKey(crypto.randomUUID()); // a retry after an error keeps the old key on purpose
      return client.invalidateQueries();
    },
  });
  if (left === 0) return <p className="mt-5 text-soft">The refund is being processed.</p>;
  return (
    <form
      className="pr mt-6 border-t border-rule pt-4"
      onSubmit={(event) => {
        event.preventDefault();
        refund.mutate();
      }}
    >
      <label>
        Refund, up to {inr(left)}
        <span className="mt-1 flex gap-3">
          <input
            className="input max-w-36!"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
          <button className="button" disabled={refund.isPending}>
            {refund.isPending && <Spinner />} Refund
          </button>
        </span>
      </label>
      <p className="mt-2 text-soft">
        The money returns to the wallet. The agent’s limit does not go up again.
      </p>
      <div className="mt-2">
        <Problem error={refund.error} />
      </div>
    </form>
  );
}

const CATEGORIES: Record<string, string> = {
  MATCHED: "Both sides agree",
  AMOUNT_MISMATCH: "Different amounts",
  STATUS_MISMATCH: "Different results",
  DUPLICATE_IN_BANK: "Twice in the bank file",
  MISSING_IN_BANK: "Not in the bank file",
  MISSING_IN_LEDGER: "Not in our ledger",
  PENDING_TIMING: "Still in progress",
};

function BankFile() {
  const [planted, setPlanted] = useState(true);
  const compare = useMutation({
    mutationFn: async (file: File | null) => {
      const form = new FormData();
      const content =
        file ??
        new Blob([await getText(`/demo/bank-statement?plant_errors=${planted}`)], {
          type: "text/csv",
        });
      form.append("file", content, "bank.csv");
      const run = await post<{ id: string; already_imported: boolean }>("/reconciliation/runs", {
        form,
      });
      return {
        ...(await get<Reconciliation>(`/reconciliation/runs/${run.id}`)),
        repeated: run.already_imported,
      };
    },
  });
  function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) compare.mutate(file);
    event.target.value = "";
  }
  const result = compare.data;
  return (
    <div className="grid gap-x-14 gap-y-8 lg:grid-cols-[24rem_minmax(0,1fr)]">
      <section>
        <h3 className="heading">Match it with the bank’s copy</h3>
        <p className="mt-1 text-soft">
          Every difference is listed. Nothing is corrected on its own.
        </p>
        <label className="mt-4 flex items-start gap-3">
          <input
            type="checkbox"
            className="mt-1.5 size-4"
            checked={planted}
            onChange={(event) => setPlanted(event.target.checked)}
          />
          Put one mistake of each kind into the bank’s copy
        </label>
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            className="button button-main"
            disabled={compare.isPending}
            onClick={() => compare.mutate(null)}
          >
            {compare.isPending && <Spinner />} Match them
          </button>
          <label className="button has-focus-visible:outline-3 has-focus-visible:outline-blue">
            <Upload size={18} aria-hidden /> Upload a CSV
            <input type="file" accept=".csv,text/csv" className="sr-only" onChange={upload} />
          </label>
        </div>
      </section>
      <section aria-live="polite" className="min-w-0">
        <Problem error={compare.error} />
        {!result && !compare.isError && (
          <Empty title="No file compared yet">
            Make a few payments first, then fetch the bank’s file.
          </Empty>
        )}
        {result && (
          <>
            <h3 className="heading">
              {result.summary.MATCHED ?? 0} agree, {result.exceptions.length} need a look
            </h3>
            {result.repeated && (
              <p className="text-soft">This exact file was imported before. Nothing changed.</p>
            )}
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[36rem] border-collapse">
                <thead>
                  <tr className="border-b-2 border-ink">
                    <th className="py-2 pr-4">Difference</th>
                    <th className="pr-4">Our ledger</th>
                    <th className="pr-4">Bank</th>
                    <th>Reference</th>
                  </tr>
                </thead>
                <tbody>
                  {result.exceptions.map((item) => (
                    <tr key={item.reference} className="border-b border-rule align-top">
                      <td className="py-2 pr-4 font-semibold">{CATEGORIES[item.category]}</td>
                      <Cell amount={item.ledger_amount_paise} status={item.ledger_status} />
                      <Cell amount={item.bank_amount_paise} status={item.bank_status} />
                      <td className="py-2 text-[0.9375rem] break-all text-soft">
                        {item.reference}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}

function Cell({ amount, status }: { amount: number | null; status: string | null }) {
  return (
    <td className="py-2 pr-4">
      {amount === null ? (
        <span className="text-soft">Not there</span>
      ) : (
        <>
          <span className="font-semibold">{inr(amount)}</span>{" "}
          <span className="text-soft">{words(status ?? "").toLowerCase()}</span>
        </>
      )}
    </td>
  );
}

interface AuditEvent {
  seq: number;
  type: string;
  at: string;
  hash: string;
  payload: { amount_paise?: number };
}

function Audit() {
  const mandate = useMandates().data?.[0];
  const events = useQuery({
    queryKey: ["audit", mandate?.id],
    queryFn: () => get<AuditEvent[]>(`/audit/${mandate?.id}`),
    enabled: Boolean(mandate),
  });
  const check = useQuery({
    queryKey: ["audit", mandate?.id, "verify"],
    queryFn: () =>
      get<{ valid: boolean; events: number; first_broken_seq: number | null }>(
        `/audit/${mandate?.id}/verify`,
      ),
    enabled: Boolean(mandate),
  });
  if (!mandate) return <Empty title="No limits yet">Each set of limits has its own history.</Empty>;
  if (events.isPending) return <Loading />;
  if (events.isError) return <Problem error={events.error} retry={() => void events.refetch()} />;
  return (
    <>
      <div className="flex flex-wrap items-center gap-4">
        <h3 className="heading">
          {check.data
            ? check.data.valid
              ? `All ${check.data.events} entries are untouched`
              : `Someone changed entry ${check.data.first_broken_seq}`
            : "Checking every entry"}
        </h3>
        <button className="button" onClick={() => void check.refetch()} disabled={check.isFetching}>
          Check again
        </button>
      </div>
      <p className="mt-2 max-w-prose text-soft">
        Every line carries a fingerprint of the line before it, so an edit shows. That makes
        cheating visible, not impossible.
      </p>
      <ol className="mt-5 divide-y divide-rule border-y border-rule">
        {events.data.toReversed().map((event) => (
          <li
            key={event.seq}
            className="grid grid-cols-[2.5rem_1fr_auto] items-baseline gap-x-4 py-2"
          >
            <span className="text-right text-soft">{event.seq}</span>
            <span>
              <span className="font-semibold">{words(event.type)}</span>{" "}
              {event.payload.amount_paise !== undefined && inr(event.payload.amount_paise)}
              <span className="block font-mono text-sm break-all text-soft">
                {event.hash.slice(0, 32)}
              </span>
            </span>
            <span className="text-soft">{clock(event.at)}</span>
          </li>
        ))}
      </ol>
    </>
  );
}
