import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useState, type ChangeEvent } from "react";
import { Empty, Loading, Problem, Spinner, Status } from "../components/ui";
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

const TABS = ["Account book", "Payments", "Bank's copy", "Who did what"] as const;
type Tab = (typeof TABS)[number];

export function LedgerPage() {
  const [tab, setTab] = useState<Tab>("Account book");
  return (
    <>
      <h1 className="sr-only">Accounts</h1>
      <div className="mb-6 flex gap-6 overflow-x-auto" role="group" aria-label="Ledger views">
        {TABS.map((name) => (
          <button
            key={name}
            aria-pressed={tab === name}
            onClick={() => setTab(name)}
            className="min-h-11 border-b-[3px] border-transparent text-lg whitespace-nowrap hover:border-rule aria-pressed:border-print"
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
    </>
  );
}

const ACCOUNTS: Record<string, string> = {
  USER_WALLET: "Wallet",
  PAYMENT_CLEARING: "Kept aside",
  BANK_SETTLEMENT: "Bank",
};

function Journal() {
  const ledger = useLedger();
  if (ledger.isPending) return <Loading rows={6} />;
  if (ledger.isError) return <Problem error={ledger.error} retry={() => void ledger.refetch()} />;
  return (
    <div className="grid gap-x-14 gap-y-10 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <section aria-label="Account book" className="nb page min-w-0 py-8">
        <div className="book">
          <div className="date head" />
          <div className="debit head">Debit</div>
          <div className="head">Credit</div>
          {ledger.data.entries.map((entry) => (
            <Entry key={entry.id} entry={entry} />
          ))}
        </div>
      </section>
      <HealthPanel balances={ledger.data.balances} />
    </div>
  );
}

const ENTRIES: Record<string, string> = {
  FUNDS_ADDED: "Pocket money",
  PAYMENT_AUTHORIZED: "Allowed",
  PAYMENT_SETTLED: "Paid",
  PAYMENT_REVERSED: "Came back",
  REFUND_SETTLED: "Returned",
};

function Entry({ entry }: { entry: LedgerEntry }) {
  const side = (name: string) =>
    entry.lines
      .filter((line) => line.side === name)
      .map((line) => (
        <div key={line.account} className="line">
          <span>{ACCOUNTS[line.account]}</span>
          <span className="hand">{inr(line.amount_paise)}</span>
        </div>
      ));
  return (
    <>
      <div className="date">
        {clock(entry.created_at)}
        <br />
        {ENTRIES[entry.kind]}
      </div>
      <div className="debit">{side("DEBIT")}</div>
      <div>{side("CREDIT")}</div>
    </>
  );
}

function HealthPanel({ balances }: { balances: Record<string, number> }) {
  const health = useQuery({
    queryKey: ["ledger", "health"],
    queryFn: () => get<Health>("/ledger/health"),
  });
  return (
    <aside aria-label="Balances and checks" className="nb checker">
      <p className="pb-8!">
        <span className="hand">{inr(balances.USER_WALLET ?? 0)}</span> in the wallet,{" "}
        <span className="hand">{inr(balances.PAYMENT_CLEARING ?? 0)}</span> kept aside.
      </p>
      <h2 className="title">
        {health.data ? (health.data.healthy ? "It adds up" : "It does not add up") : "Adding up"}
      </h2>
      {health.isError && <Problem error={health.error} retry={() => void health.refetch()} />}
      <ul className="rules">
        {health.data?.invariants.map((item) => (
          <li key={item.code} className={item.ok ? "" : "wrong"}>
            <span>
              {item.title}
              {!item.ok && <span className="wrap block">{item.violations.join(", ")}</span>}
            </span>
          </li>
        ))}
      </ul>
      <button
        className="button mt-8"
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
  if (payments.isPending) return <Loading rows={6} />;
  if (payments.isError)
    return <Problem error={payments.error} retry={() => void payments.refetch()} />;
  return (
    <div className="grid gap-x-14 gap-y-10 xl:grid-cols-[minmax(0,1fr)_26rem]">
      <section className="min-w-0" aria-label="Payments">
        <label className="mb-5 block max-w-sm">
          What the bank does next time
          <select
            className="field mt-1"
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
          <Empty title="No payments yet">Send the agent shopping to create one.</Empty>
        ) : (
          <ul className="divide-y divide-rule border-y border-rule">
            {payments.data.map((payment) => (
              <li key={payment.id}>
                <button
                  className="grid min-h-12 w-full grid-cols-[6.5rem_1fr_auto] items-center gap-x-4 px-2 py-1.5 text-left hover:bg-print/5 aria-pressed:bg-cutting"
                  aria-pressed={payment.id === selected}
                  onClick={() => setSelected(payment.id)}
                >
                  <span className="font-hand text-xl text-ball">{inr(payment.amount_paise)}</span>
                  <span className="min-w-0">
                    <span className="block truncate">
                      {payment.merchant?.name ?? "Unknown merchant"}
                    </span>
                    <span className="text-[0.9375rem] text-faint">{when(payment.created_at)}</span>
                  </span>
                  <Status value={payment.status} />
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
      <h2 className="heading">
        {inr(payment.amount_paise)} to {payment.merchant?.name ?? "an unknown merchant"}
      </h2>
      <p className="break-all text-faint">{payment.id}</p>
      <ol className="mt-4 border-l-2 border-print pl-5">
        {payment.timeline?.map((event) => (
          <li key={event.seq} className="relative pb-4 last:pb-0">
            <span
              className="absolute top-2 -left-[1.625rem] size-2.5 rounded-full bg-print"
              aria-hidden
            />
            <span className="font-semibold">{words(event.type)}</span>
            <span className="block text-faint">{clock(event.at)}</span>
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
  if (left === 0) return <p className="mt-5 text-faint">The refund is being processed.</p>;
  return (
    <form
      className="mt-6 border-t border-rule pt-4"
      onSubmit={(event) => {
        event.preventDefault();
        refund.mutate();
      }}
    >
      <label>
        Refund, up to {inr(left)}
        <span className="mt-1 flex gap-3">
          <input
            className="field max-w-36"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
          <button className="button" disabled={refund.isPending}>
            {refund.isPending && <Spinner />} Refund
          </button>
        </span>
      </label>
      <p className="mt-2 text-faint">The money returns to the wallet. The mandate stays used.</p>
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
    <div className="grid gap-x-14 gap-y-8 xl:grid-cols-[24rem_minmax(0,1fr)]">
      <section>
        <h2 className="heading">Match it with the bank’s copy</h2>
        <p className="mt-1 text-faint">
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
          <label className="button has-focus-visible:outline-3 has-focus-visible:outline-ball">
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
            <h2 className="heading">
              {result.summary.MATCHED ?? 0} agree, {result.exceptions.length} need a look
            </h2>
            {result.repeated && (
              <p className="text-faint">This exact file was imported before. Nothing changed.</p>
            )}
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[36rem] border-collapse">
                <thead>
                  <tr className="border-b-2 border-print">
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
                      <td className="py-2 text-[0.9375rem] break-all text-faint">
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
        <span className="text-faint">Not there</span>
      ) : (
        <>
          <span className="font-hand text-xl text-ball">{inr(amount)}</span>{" "}
          <span className="text-faint">{words(status ?? "").toLowerCase()}</span>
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
  if (!mandate) return <Empty title="No letter yet">Each letter has its own history.</Empty>;
  if (events.isPending) return <Loading rows={6} />;
  if (events.isError) return <Problem error={events.error} retry={() => void events.refetch()} />;
  return (
    <>
      <div className="flex flex-wrap items-center gap-4">
        <h2 className="heading">
          {check.data
            ? check.data.valid
              ? `All ${check.data.events} entries are untouched`
              : `Someone changed entry ${check.data.first_broken_seq}`
            : "Checking every entry"}
        </h2>
        <button className="button" onClick={() => void check.refetch()} disabled={check.isFetching}>
          Check again
        </button>
      </div>
      <p className="mt-2 max-w-prose text-faint">
        Every line carries a fingerprint of the line before it, so an edit shows. That makes
        cheating visible, not impossible.
      </p>
      <ol className="mt-5 divide-y divide-rule border-y border-rule">
        {events.data.toReversed().map((event) => (
          <li
            key={event.seq}
            className="grid grid-cols-[2.5rem_1fr_auto] items-baseline gap-x-4 py-2"
          >
            <span className="text-right text-faint">{event.seq}</span>
            <span>
              <span className="font-semibold">{words(event.type)}</span>{" "}
              {event.payload.amount_paise !== undefined && inr(event.payload.amount_paise)}
              <span className="block font-mono text-sm break-all text-faint">
                {event.hash.slice(0, 32)}
              </span>
            </span>
            <span className="text-faint">{clock(event.at)}</span>
          </li>
        ))}
      </ol>
    </>
  );
}
