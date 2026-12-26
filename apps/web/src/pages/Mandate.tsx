import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Empty, Loading, Problem, Spinner, Status } from "../components/ui";
import { get, post, type Limits, type Mandate, type Payment } from "../lib/api";
import { clock, inr, toPaise, when } from "../lib/format";
import { useMandates, useMerchants, useNow, usePayments } from "../lib/queries";

interface Form {
  purpose: string;
  total: string;
  perPayment: string;
  threshold: string;
  merchants: string[];
  categories: string[];
  perHour: string;
  expires: string;
}

function localInput(iso: string): string {
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

const rupees = (paise: number | null | undefined) => (paise ? String(paise / 100) : "");

function toForm(fields: Partial<Limits>): Form {
  return {
    purpose: fields.purpose ?? "",
    total: rupees(fields.total_limit_paise),
    perPayment: rupees(fields.per_payment_limit_paise),
    threshold: rupees(fields.approval_threshold_paise),
    merchants: fields.allowed_merchants ?? [],
    categories: fields.allowed_categories ?? [],
    perHour: String(fields.max_payments_per_hour ?? 5),
    expires: fields.expires_at ? localInput(fields.expires_at) : "",
  };
}

export function MandatePage() {
  const mandates = useMandates();
  const [form, setForm] = useState<Form | null>(null);
  const mandate = mandates.data?.[0];
  const live = mandate?.state === "ACTIVE" || mandate?.state === "PAUSED";
  if (mandates.isPending) return <Loading />;
  if (mandates.isError)
    return <Problem error={mandates.error} retry={() => void mandates.refetch()} />;
  return (
    <>
      <h1 className="sr-only">Permission</h1>
      <div className="grid gap-x-14 gap-y-12 xl:grid-cols-[7fr_5fr]">
        <section aria-label="Current permission" className="min-w-0">
          {mandate ? (
            <Current mandate={mandate} edit={() => setForm(toForm(mandate))} />
          ) : (
            <Empty title="No letter yet">
              Until you sign one, the agent cannot pay for anything.
            </Empty>
          )}
        </section>
        <section aria-label="Write a mandate" className="min-w-0">
          {form ? (
            <Review
              key={JSON.stringify(form)}
              start={form}
              editing={live ? mandate : undefined}
              close={() => setForm(null)}
            />
          ) : (
            <Describe onDraft={(fields) => setForm(toForm(fields))} />
          )}
        </section>
      </div>
    </>
  );
}

function Current({ mandate, edit }: { mandate: Mandate; edit: () => void }) {
  const client = useQueryClient();
  const now = useNow();
  const shops = useMerchants().data;
  const payments = usePayments().data ?? [];
  const [confirming, setConfirming] = useState(false);
  const change = useMutation({
    mutationFn: (action: string) => post(`/mandates/${mandate.id}/${action}`),
    onSuccess: () => {
      setConfirming(false);
      return client.invalidateQueries({ queryKey: ["mandates"] });
    },
  });
  const used = mandate.captured_paise + mandate.reserved_paise;
  const share = (paise: number) => `${(100 * paise) / mandate.total_limit_paise}%`;
  const usable = mandate.state === "ACTIVE" || mandate.state === "PAUSED";
  const names = mandate.allowed_merchants.map(
    (id) => shops?.find((shop) => shop.id === id)?.name ?? id,
  );
  return (
    <>
      <div className="nb page letter">
        <p>Dear agent,</p>
        <p>
          You may spend up to <Blank>{inr(mandate.total_limit_paise)}</Blank> at{" "}
          <Blank>{names.join(" and ")}</Blank>, and only on{" "}
          <Blank>{mandate.allowed_categories.join(" and ")}</Blank>. No single payment may be more
          than <Blank>{inr(mandate.per_payment_limit_paise)}</Blank>, and you may not pay more than{" "}
          <Blank>{mandate.max_payments_per_hour} times</Blank> in an hour.
        </p>
        <p>
          Ask me before you pay anything above{" "}
          <Blank>{inr(mandate.approval_threshold_paise)}</Blank>. This permission ends on{" "}
          <Blank>{when(mandate.expires_at)}</Blank>.
        </p>
        <p className="sign">
          <Status value={mandate.state} />
          <br />
          Signed, <span className="hand">You</span>
        </p>
        <p>
          {inr(mandate.captured_paise)} is spent
          {mandate.reserved_paise > 0 && ` and ${inr(mandate.reserved_paise)} is kept aside`}.{" "}
          {inr(mandate.remaining_paise)} is left.
        </p>
        <div className="used" aria-hidden>
          <span style={{ width: share(mandate.captured_paise) }} />
          <span className="held" style={{ width: share(mandate.reserved_paise) }} />
        </div>
      </div>
      {usable && (
        <div className="mt-6 flex flex-wrap gap-3">
          <button className="button" onClick={edit} disabled={change.isPending}>
            Change the letter
          </button>
          <button
            className="button"
            disabled={change.isPending}
            onClick={() => change.mutate(mandate.state === "ACTIVE" ? "pause" : "resume")}
          >
            {mandate.state === "ACTIVE" ? "Pause" : "Resume"}
          </button>
          {confirming ? (
            <>
              <button
                className="button border-red text-red"
                disabled={change.isPending}
                onClick={() => change.mutate("revoke")}
              >
                Cancel for good
              </button>
              <button className="button" onClick={() => setConfirming(false)}>
                Keep it
              </button>
            </>
          ) : (
            <button className="button" onClick={() => setConfirming(true)}>
              Cancel it
            </button>
          )}
        </div>
      )}
      <div className="mt-4">
        <Problem error={change.error} />
      </div>
      <Spending mandate={mandate} payments={payments} used={used} now={now} />
    </>
  );
}

function Blank({ children }: { children: React.ReactNode }) {
  return <span className="hand">{children}</span>;
}

const SPENT = new Set([
  "AUTHORIZED",
  "PROCESSING",
  "UNKNOWN",
  "SUCCEEDED",
  "PARTIALLY_REFUNDED",
  "REFUNDED",
]);

function Spending({
  mandate,
  payments,
  used,
  now,
}: {
  mandate: Mandate;
  payments: Payment[];
  used: number;
  now: number;
}) {
  const mine = payments
    .filter((payment) => payment.mandate_id === mandate.id && SPENT.has(payment.status))
    .toReversed();
  if (mine.length === 0) return null;
  const points = [{ at: new Date(mandate.created_at).getTime(), total: 0, shop: "" }];
  for (const payment of mine)
    points.push({
      at: new Date(payment.created_at).getTime(),
      total: (points.at(-1)?.total ?? 0) + payment.amount_paise / 100,
      shop: payment.merchant?.name ?? "",
    });
  points.push({ at: now, total: points.at(-1)?.total ?? 0, shop: "" });
  const short = now - (points[0]?.at ?? now) < 15 * 60_000;
  return (
    <figure className="mt-10">
      <figcaption>
        <h2 className="heading">How it went so far</h2>
        <p className="text-faint">
          {mine.length} {mine.length === 1 ? "payment" : "payments"}, {inr(used)} used
        </p>
      </figcaption>
      <div className="mt-3 h-60" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 18, right: 4, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--rule)" />
            <XAxis
              dataKey="at"
              type="number"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(value: number) =>
                new Date(value).toLocaleTimeString("en-IN", {
                  hour: "numeric",
                  minute: "2-digit",
                  ...(short && { second: "2-digit" }),
                })
              }
              tickCount={3}
              tick={{ fill: "var(--faint)", fontSize: 15 }}
              stroke="var(--rule)"
              minTickGap={80}
            />
            <YAxis
              domain={[0, mandate.total_limit_paise / 100]}
              tickFormatter={(value: number) => inr(value * 100)}
              tick={{ fill: "var(--faint)", fontSize: 15 }}
              axisLine={false}
              tickLine={false}
              width={72}
            />
            <Tooltip
              contentStyle={{
                background: "var(--paper)",
                border: "1px solid var(--rule)",
                color: "var(--print)",
              }}
              labelFormatter={(value) => clock(new Date(Number(value)).toISOString())}
              formatter={(value) => [inr(Number(value) * 100), "Used so far"]}
            />
            <ReferenceLine
              y={mandate.total_limit_paise / 100}
              stroke="var(--margin)"
              strokeWidth={3}
            />
            <Area
              type="stepAfter"
              dataKey="total"
              stroke="var(--ball)"
              strokeWidth={2}
              fill="var(--ball)"
              fillOpacity={0.16}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function Describe({ onDraft }: { onDraft: (fields: Partial<Limits>) => void }) {
  const [text, setText] = useState("");
  const draft = useMutation({
    mutationFn: () => post<{ fields: Partial<Limits> }>("/mandates/draft", { body: { text } }),
    onSuccess: (data) => onDraft(data.fields),
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    draft.mutate();
  }
  return (
    <form onSubmit={submit}>
      <h2 className="heading">Write a new letter</h2>
      <label className="mt-3 block">
        <span>Say what the agent may buy. English or Hinglish, both are fine.</span>
        <textarea
          className="field mt-2 min-h-32 text-lg"
          value={text}
          maxLength={500}
          required
          onChange={(event) => setText(event.target.value)}
          placeholder="Groceries, max ₹2,000, only from QuickBasket, valid today"
        />
      </label>
      <div className="mt-3 flex flex-wrap gap-3">
        <button className="button button-main" disabled={draft.isPending || !text.trim()}>
          {draft.isPending && <Spinner />} Fill in the form
        </button>
        <button type="button" className="button" onClick={() => onDraft({})}>
          Fill in by hand
        </button>
      </div>
      <p className="mt-3 max-w-prose text-faint">Nothing changes until you sign it.</p>
      <div className="mt-3">
        <Problem error={draft.error} />
      </div>
    </form>
  );
}

function Review({
  start,
  editing,
  close,
}: {
  start: Form;
  editing: Mandate | undefined;
  close: () => void;
}) {
  const client = useQueryClient();
  const shops = useMerchants().data ?? [];
  const agents = useQuery({
    queryKey: ["agents"],
    queryFn: () => get<{ id: string; name: string }[]>("/agents"),
  }).data;
  const [form, setForm] = useState(start);
  const [replace, setReplace] = useState(!editing);
  const set = (change: Partial<Form>) => setForm((before) => ({ ...before, ...change }));
  const categories = [...new Set(shops.flatMap((shop) => shop.categories))];
  const save = useMutation({
    mutationFn: () => {
      const total = toPaise(form.total);
      const perPayment = toPaise(form.perPayment);
      const threshold = toPaise(form.threshold);
      if (total === null || perPayment === null || threshold === null)
        throw new Error("Enter each amount in rupees, for example 2000 or 499.50.");
      if (!form.merchants.length || !form.categories.length)
        throw new Error("Choose at least one shop and one category.");
      const body = {
        purpose: form.purpose,
        total_limit_paise: total,
        per_payment_limit_paise: perPayment,
        approval_threshold_paise: threshold,
        allowed_merchants: form.merchants,
        allowed_categories: form.categories,
        max_payments_per_hour: Number(form.perHour),
        expires_at: new Date(form.expires).toISOString(),
      };
      if (editing && !replace) return post(`/mandates/${editing.id}/versions`, { body });
      return post("/mandates", { body: { ...body, agent_id: agents?.[0]?.id ?? "" } });
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["mandates"] });
      close();
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

  return (
    <form onSubmit={submit} className="grid gap-5">
      <div>
        <h2 className="heading">Read it once more</h2>
        <p>Only what you sign counts.</p>
      </div>
      <label>
        What it is for
        <input
          className="field mt-1"
          value={form.purpose}
          maxLength={200}
          onChange={(event) => set({ purpose: event.target.value })}
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-3">
        <Rupees label="In total" value={form.total} change={(total) => set({ total })} />
        <Rupees
          label="In one payment"
          value={form.perPayment}
          change={(perPayment) => set({ perPayment })}
        />
        <Rupees
          label="Ask me above"
          value={form.threshold}
          change={(threshold) => set({ threshold })}
        />
      </div>
      <Choices
        legend="Only from these shops"
        options={shops.map((shop) => [shop.id, shop.name])}
        chosen={form.merchants}
        toggle={(id) => set({ merchants: toggle(form.merchants, id) })}
      />
      <Choices
        legend="Only for these categories"
        options={categories.map((category) => [category, category])}
        chosen={form.categories}
        toggle={(id) => set({ categories: toggle(form.categories, id) })}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <label>
          Payments per hour, at most
          <input
            className="field mt-1"
            type="number"
            min={1}
            max={1000}
            required
            value={form.perHour}
            onChange={(event) => set({ perHour: event.target.value })}
          />
        </label>
        <label>
          Ends at
          <input
            className="field mt-1"
            type="datetime-local"
            required
            value={form.expires}
            onChange={(event) => set({ expires: event.target.value })}
          />
        </label>
      </div>
      {editing && (
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            className="mt-1.5 size-4"
            checked={replace}
            onChange={(event) => setReplace(event.target.checked)}
          />
          <span>
            Start a fresh letter.{" "}
            <span className="text-faint">
              Otherwise this becomes version {editing.version + 1}, and what is already spent still
              counts.
            </span>
          </span>
        </label>
      )}
      <Problem error={save.error} />
      <div className="flex flex-wrap gap-3">
        <button className="button button-main" disabled={save.isPending || !agents}>
          {save.isPending && <Spinner />} Sign the letter
        </button>
        <button type="button" className="button" onClick={close}>
          Discard
        </button>
      </div>
    </form>
  );
}

function Rupees({
  label,
  value,
  change,
}: {
  label: string;
  value: string;
  change: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <span className="relative mt-1 block">
        <span className="absolute top-1/2 left-3 -translate-y-1/2 text-faint" aria-hidden>
          ₹
        </span>
        <input
          className="field pl-7"
          inputMode="decimal"
          required
          value={value}
          onChange={(event) => change(event.target.value)}
        />
      </span>
    </label>
  );
}

function Choices({
  legend,
  options,
  chosen,
  toggle,
}: {
  legend: string;
  options: [string, string][];
  chosen: string[];
  toggle: (id: string) => void;
}) {
  return (
    <fieldset>
      <legend>{legend}</legend>
      <div className="mt-1 flex flex-wrap gap-x-5">
        {options.map(([id, label]) => (
          <label key={id} className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              className="size-4"
              checked={chosen.includes(id)}
              onChange={() => toggle(id)}
            />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
