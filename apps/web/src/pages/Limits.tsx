import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from "recharts";
import { Paused } from "../components/Paused";
import { Box, Columns, Page } from "../components/Shell";
import { Loading, Problem, Spinner, Status } from "../components/ui";
import { get, post, type Limits as Fields, type Mandate, type Payment } from "../lib/api";
import { inr, toPaise, when } from "../lib/format";
import { useMandates, useMerchants, useNow, usePayments } from "../lib/queries";

interface Form {
  purpose: string;
  total: string;
  perPayment: string;
  threshold: string;
  merchants: string[];
  categories: string[];
  list: string;
  perHour: string;
  expires: string;
}

function localInput(iso: string): string {
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

const rupees = (paise: number | null | undefined) =>
  paise === null || paise === undefined ? "" : String(paise / 100);
const tomorrow = () => new Date(Date.now() + 24 * 3600_000).toISOString();

function toForm(fields: Partial<Fields>): Form {
  return {
    purpose: fields.purpose ?? "Shopping",
    total: rupees(fields.total_limit_paise),
    perPayment: rupees(fields.per_payment_limit_paise),
    threshold: rupees(fields.approval_threshold_paise),
    merchants: fields.allowed_merchants ?? [],
    categories: fields.allowed_categories ?? [],
    list: (fields.shopping_list ?? []).join(", "),
    perHour: String(fields.max_payments_per_hour ?? 10),
    expires: localInput(fields.expires_at ?? tomorrow()),
  };
}

export function Limits() {
  const mandates = useMandates();
  const mandate = mandates.data?.[0];
  return (
    <Page>
      <h1 className="headline">How much may the agent spend?</h1>
      <Columns>
        <div>
          {mandates.isPending && <Loading />}
          {mandates.isError && (
            <Problem error={mandates.error} retry={() => void mandates.refetch()} />
          )}
          {mandates.data && <Editor key={`${mandate?.id} ${mandate?.version}`} mandate={mandate} />}
        </div>
        <Box label="What is allowed now" head={mandate ? "Your limits now" : "No limits yet"}>
          {mandate ? <Now mandate={mandate} /> : <p>The agent may not pay for anything.</p>}
        </Box>
      </Columns>
    </Page>
  );
}

function Now({ mandate }: { mandate: Mandate }) {
  const client = useQueryClient();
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
  const share = (paise: number) => `${(100 * paise) / mandate.total_limit_paise}%`;
  const usable = mandate.state === "ACTIVE" || mandate.state === "PAUSED";
  const names = mandate.allowed_merchants.map(
    (id) => shops?.find((shop) => shop.id === id)?.name ?? id,
  );
  return (
    <>
      <Paused mandate={mandate} />
      <p className="amount">{inr(mandate.remaining_paise)}</p>
      <p>left of {inr(mandate.total_limit_paise)}</p>
      <div className="used" aria-hidden>
        <span style={{ width: share(mandate.captured_paise) }} />
        <span className="held" style={{ width: share(mandate.reserved_paise) }} />
      </div>
      <p>
        <Status value={mandate.state} /> until {when(mandate.expires_at)}, at {names.join(" and ")},
        only for {mandate.allowed_categories.join(" and ")}. One payment may be{" "}
        {inr(mandate.per_payment_limit_paise)} at most, and above{" "}
        {inr(mandate.approval_threshold_paise)} the agent has to ask you.
        {mandate.shopping_list.length > 0 &&
          ` It has to ask before it buys anything but ${mandate.shopping_list.join(", ")}.`}
        {mandate.reserved_paise > 0 && ` ${inr(mandate.reserved_paise)} is on hold.`}
      </p>
      {usable && (
        <div className="flex flex-wrap gap-3 pt-4">
          {confirming ? (
            <>
              <button
                className="button"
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
            <>
              <button
                className="button"
                disabled={change.isPending}
                onClick={() => change.mutate(mandate.state === "ACTIVE" ? "pause" : "resume")}
              >
                {mandate.state === "ACTIVE" ? "Pause the agent" : "Resume the agent"}
              </button>
              <button className="button" onClick={() => setConfirming(true)}>
                Cancel its permission
              </button>
            </>
          )}
        </div>
      )}
      <Problem error={change.error} />
      <Spending mandate={mandate} payments={payments} />
    </>
  );
}

const SPENT = new Set([
  "AUTHORIZED",
  "PROCESSING",
  "UNKNOWN",
  "SUCCEEDED",
  "PARTIALLY_REFUNDED",
  "REFUNDED",
]);

function Spending({ mandate, payments }: { mandate: Mandate; payments: Payment[] }) {
  const now = useNow();
  const mine = payments
    .filter((payment) => payment.mandate_id === mandate.id && SPENT.has(payment.status))
    .toReversed();
  if (mine.length === 0) return null;
  const points = [{ at: new Date(mandate.created_at).getTime(), total: 0 }];
  for (const payment of mine)
    points.push({
      at: new Date(payment.created_at).getTime(),
      total: (points.at(-1)?.total ?? 0) + payment.amount_paise / 100,
    });
  points.push({ at: now, total: points.at(-1)?.total ?? 0 });
  const tick = { fill: "var(--soft)", fontSize: 15 };
  return (
    <figure className="pt-9">
      <figcaption>
        Spent so far, in {mine.length} {mine.length === 1 ? "payment" : "payments"}. The line at the
        top is the limit.
      </figcaption>
      <div className="mt-3 h-52" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 12, right: 4, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--blue)" strokeOpacity={0.25} />
            <XAxis
              dataKey="at"
              type="number"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(value: number) =>
                new Date(value).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })
              }
              tickCount={3}
              tick={tick}
              stroke="var(--blue)"
              minTickGap={80}
            />
            <YAxis
              domain={[0, mandate.total_limit_paise / 100]}
              tickFormatter={(value: number) => inr(value * 100)}
              tick={tick}
              axisLine={false}
              tickLine={false}
              width={72}
            />
            <ReferenceLine
              y={mandate.total_limit_paise / 100}
              stroke="var(--blue)"
              strokeWidth={3}
            />
            <Area
              type="stepAfter"
              dataKey="total"
              stroke="var(--blue)"
              strokeWidth={2}
              fill="var(--blue)"
              fillOpacity={0.25}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function Editor({ mandate }: { mandate: Mandate | undefined }) {
  const client = useQueryClient();
  const shops = useMerchants().data ?? [];
  const agents = useQuery({
    queryKey: ["agents"],
    queryFn: () => get<{ id: string; name: string }[]>("/agents"),
  }).data;
  const live = mandate?.state === "ACTIVE" || mandate?.state === "PAUSED";
  // Limits that have ended are a good start, but their end date is not.
  const start = toForm({ ...mandate, ...(!live && { expires_at: tomorrow() }) });
  const [form, setForm] = useState(start);
  const [fresh, setFresh] = useState(!live);
  const set = (change: Partial<Form>) => setForm((before) => ({ ...before, ...change }));
  const categories = [...new Set(shops.flatMap((shop) => shop.categories))];
  const save = useMutation({
    mutationFn: () => {
      const total = toPaise(form.total);
      const perPayment = toPaise(form.perPayment);
      const threshold = toPaise(form.threshold);
      const perHour = Number(form.perHour);
      if (total === null || perPayment === null || threshold === null)
        throw new Error("Write each amount in rupees, for example 2000 or 499.50.");
      if (!form.merchants.length || !form.categories.length)
        throw new Error("Choose at least one shop and one kind of thing.");
      if (!Number.isInteger(perHour) || perHour < 1 || !form.expires)
        throw new Error("Under More settings, fill in the payments in an hour and the end.");
      const body = {
        purpose: form.purpose,
        total_limit_paise: total,
        per_payment_limit_paise: perPayment,
        approval_threshold_paise: threshold,
        allowed_merchants: form.merchants,
        allowed_categories: form.categories,
        max_payments_per_hour: perHour,
        shopping_list: form.list
          .split(",")
          .map((entry) => entry.trim())
          .filter(Boolean),
        expires_at: new Date(form.expires).toISOString(),
      };
      if (live && !fresh) return post(`/mandates/${mandate.id}/versions`, { body });
      return post("/mandates", { body: { ...body, agent_id: agents?.[0]?.id ?? "" } });
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["mandates"] }),
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
  const changed = JSON.stringify(form) !== JSON.stringify(start) || !live;

  return (
    <>
      <form onSubmit={submit} className="grid gap-5">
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
          legend="Only these shops"
          options={shops.map((shop) => [shop.id, shop.name])}
          chosen={form.merchants}
          toggle={(id) => set({ merchants: toggle(form.merchants, id) })}
        />
        <Choices
          legend="Only for these things"
          options={categories.map((category) => [category, category])}
          chosen={form.categories}
          toggle={(id) => set({ categories: toggle(form.categories, id) })}
        />
        <label>
          Shopping list (optional)
          <input
            className="input"
            value={form.list}
            maxLength={500}
            onChange={(event) => set({ list: event.target.value })}
            placeholder="rice, atta, 2 milk"
          />
          <small>The agent asks you before it buys anything else, or more than you wrote.</small>
        </label>
        <details>
          <summary className="min-h-11 py-2 underline underline-offset-4">More settings</summary>
          <div className="grid gap-4 pt-2 sm:grid-cols-2">
            <label>
              Payments in an hour, at most
              <input
                className="input"
                inputMode="numeric"
                value={form.perHour}
                onChange={(event) => set({ perHour: event.target.value })}
              />
            </label>
            <label>
              Ends at
              <input
                className="input"
                type="datetime-local"
                value={form.expires}
                onChange={(event) => set({ expires: event.target.value })}
              />
            </label>
            {live && (
              <label className="flex items-start gap-3 sm:col-span-2">
                <input
                  type="checkbox"
                  className="mt-1.5 size-4"
                  checked={fresh}
                  onChange={(event) => setFresh(event.target.checked)}
                />
                Forget what is already spent and start from zero
              </label>
            )}
          </div>
        </details>
        <Problem error={save.error} />
        <div className="flex flex-wrap gap-3">
          <button
            className="button button-main"
            disabled={save.isPending || !agents || !(changed || fresh)}
          >
            {save.isPending && <Spinner />} Save these limits
          </button>
          {live && changed && (
            <button type="button" className="button" onClick={() => setForm(start)}>
              Undo
            </button>
          )}
        </div>
      </form>
      <Sentence
        found={(fields) =>
          set(
            Object.fromEntries(
              Object.entries(toForm(fields)).filter(([, value]) => value.length > 0),
            ),
          )
        }
      />
    </>
  );
}

const DRAFTED = {
  total_limit_paise: "the total",
  per_payment_limit_paise: "the most in one payment",
  approval_threshold_paise: "when to ask you",
  allowed_merchants: "which shops",
  allowed_categories: "what kind of things",
  expires_at: "how long",
} as const;

/** One sentence fills in the form. What it does not mention stays as it was, and is named. */
function Sentence({ found }: { found: (fields: Partial<Fields>) => void }) {
  const [text, setText] = useState("");
  const draft = useMutation({
    mutationFn: () => post<{ fields: Partial<Fields> }>("/mandates/draft", { body: { text } }),
    onSuccess: (data) => found(data.fields),
  });
  const fields = draft.data?.fields;
  const missing = Object.entries(DRAFTED)
    .filter(([key]) => {
      const value = fields?.[key as keyof typeof DRAFTED];
      return !value || (Array.isArray(value) && value.length === 0);
    })
    .map(([, name]) => name);
  return (
    <form
      className="mt-8 grid gap-3 border-t border-rule pt-5"
      onSubmit={(event) => {
        event.preventDefault();
        draft.mutate();
      }}
    >
      <label>
        Or say it in one sentence, in English or Hinglish
        <input
          className="input"
          value={text}
          maxLength={500}
          onChange={(event) => setText(event.target.value)}
          placeholder="Groceries, max ₹1,000, only QuickBasket, valid today"
        />
      </label>
      <button className="button justify-self-start" disabled={draft.isPending || !text.trim()}>
        {draft.isPending && <Spinner />} Fill in from the sentence
      </button>
      <p role="status" className="empty:hidden">
        {fields &&
          (missing.length > 0
            ? `Your sentence did not say ${missing.join(", ")}. Check that part, then save.`
            : "The form is filled in. Check it, then save.")}
      </p>
      <Problem error={draft.error} />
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
      <span className="relative block">
        <span className="absolute top-1/2 left-3 -translate-y-1/2 text-soft" aria-hidden>
          ₹
        </span>
        <input
          className="input pl-7!"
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
      <div className="mt-1 flex flex-wrap gap-2">
        {options.map(([id, label]) => (
          <label key={id} className="pick">
            <input
              type="checkbox"
              className="sr-only"
              checked={chosen.includes(id)}
              onChange={() => toggle(id)}
            />
            <span className="first-letter:uppercase">{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
