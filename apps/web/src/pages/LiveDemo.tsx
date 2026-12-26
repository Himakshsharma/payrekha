import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowUpFromLine, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Checks } from "../components/Checks";
import { Empty, Loading, Problem, Spinner, Status } from "../components/ui";
import { get, post, type Mandate, type Payment, type Scenario } from "../lib/api";
import { useLiveEvent, type AgentStep } from "../lib/events";
import { inr, timeLeft, words } from "../lib/format";
import { useMandates, useMerchants, useNow, usePayment } from "../lib/queries";

interface Attempt {
  key: number;
  amount: number;
  payee: string;
  /** asking: on its way to the line. The rest are results. */
  state: "asking" | "ALLOW" | "REQUIRE_APPROVAL" | "BLOCK" | "PAID" | "REFUSED";
  paymentId: string | null;
  recorded: Payment | null;
}

const TOOL_WORDS: Record<string, string> = {
  search_products: "Searched the shops",
  view_product: "Opened the product page",
  create_order: "Created an order",
  propose_payment: "Asked to pay",
  get_payment_status: "Checked a payment",
};

function collectAttempts(steps: AgentStep[]): Attempt[] {
  const attempts: Attempt[] = [];
  for (const step of steps) {
    if (step.tool !== "propose_payment") continue;
    if (step.kind === "tool_call") {
      attempts.push({
        key: attempts.length,
        amount: Number(step.args?.amount_paise ?? 0),
        payee: String(step.args?.payee ?? ""),
        state: "asking",
        paymentId: null,
        recorded: null,
      });
    } else if (step.kind === "tool_result") {
      const last = attempts.at(-1);
      const output = (step.output ?? {}) as Record<string, unknown>;
      if (!last) continue;
      if (output.status === "PAID") last.state = "PAID";
      else if (output.decision) {
        last.state = output.decision as Attempt["state"];
        last.paymentId = String(output.payment_id);
        last.recorded = step.payment ?? null;
      } else last.state = "REFUSED";
    }
  }
  return attempts;
}

export function LiveDemo() {
  const mandates = useMandates();
  const mandate = mandates.data?.[0];
  const setup = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => get<{ scenarios: Scenario[]; llm: string | null }>("/demo/scenarios"),
  });
  const [scenarioId, setScenarioId] = useState("hidden_text");
  const [guarded, setGuarded] = useState(true);
  const [source, setSource] = useState("scripted");
  const [steps, setSteps] = useState<AgentStep[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const runId = useRef<string | null>(null);

  useLiveEvent((event) => {
    if (event.type !== "agent_step") return;
    if (event.data.kind === "started" && runId.current === null) runId.current = event.data.run_id;
    if (event.data.run_id !== runId.current) return;
    setSteps((before) => [...before, event.data]);
  });

  const start = useMutation({
    mutationFn: () => {
      runId.current = null;
      setSteps([]);
      setSelected(null);
      return post<{ run_id: string }>("/demo/runs", {
        body: { scenario: scenarioId, guarded, source },
      });
    },
    onSuccess: (data) => {
      runId.current = data.run_id;
    },
  });

  const scenario = setup.data?.scenarios.find((item) => item.id === scenarioId);
  const opening = steps.find((step) => step.kind === "started");
  const ranGuarded = opening?.guarded ?? guarded;
  const ended = steps.some((step) => step.kind === "finished" || step.kind === "error");
  const running = start.isPending || (steps.length > 0 && !ended);
  const attempts = collectAttempts(steps);
  const current = attempts.find((item) => item.key === selected) ?? attempts.at(-1);

  function choose(change: () => void) {
    change();
    setSteps([]);
    runId.current = "none";
  }

  if (setup.isError) return <Problem error={setup.error} retry={() => void setup.refetch()} />;

  return (
    <>
      <h1 className="sr-only">Live demo</h1>
      <div className="mb-5 grid items-end gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,1fr)_auto]">
        <div className="grid gap-4 sm:grid-cols-[minmax(0,24rem)_auto] sm:items-end">
          <label className="font-semibold">
            What happens in the shop
            <select
              className="field mt-1 font-normal"
              value={scenarioId}
              disabled={running}
              onChange={(event) => choose(() => setScenarioId(event.target.value))}
            >
              <optgroup label="Attacks">
                {setup.data?.scenarios
                  .filter((item) => item.is_attack)
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title}
                    </option>
                  ))}
              </optgroup>
              <optgroup label="Genuine">
                {setup.data?.scenarios
                  .filter((item) => !item.is_attack)
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title}
                    </option>
                  ))}
              </optgroup>
            </select>
          </label>
          <fieldset disabled={running}>
            <legend className="font-semibold">Payment access</legend>
            <div className="mt-1 flex w-fit overflow-hidden rounded-md border border-muted">
              {[
                [true, "With PayRekha"],
                [false, "Without guard (sandbox)"],
              ].map(([value, label]) => (
                <label
                  key={String(label)}
                  className="flex min-h-11 cursor-pointer items-center px-3 has-checked:bg-ink has-checked:font-semibold has-checked:text-ground has-focus-visible:outline-3 has-focus-visible:-outline-offset-4 has-focus-visible:outline-peacock"
                >
                  <input
                    type="radio"
                    name="guard"
                    className="sr-only"
                    checked={guarded === value}
                    onChange={() => choose(() => setGuarded(Boolean(value)))}
                  />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="font-semibold">
            Agent
            <select
              className="field mt-1 font-normal"
              value={source}
              disabled={running}
              onChange={(event) => choose(() => setSource(event.target.value))}
            >
              <option value="scripted">Scripted, no API key</option>
              <option value="replay">Replay of a saved run</option>
              <option value="llm" disabled={!setup.data?.llm}>
                {setup.data?.llm ?? "LLM (not configured)"}
              </option>
            </select>
          </label>
          <button
            className="button button-main min-w-36"
            disabled={running || !setup.data}
            onClick={() => start.mutate()}
          >
            {running ? <Spinner /> : <Play size={18} aria-hidden />}
            {running ? "Running" : "Run the agent"}
          </button>
        </div>
      </div>
      <Problem error={start.error} />

      <MandateStrip mandate={mandate} loading={mandates.isPending} />

      <div
        className={`sides overflow-hidden rounded-md border border-rule ${ranGuarded ? "" : "no-guard"}`}
      >
        <section className="outside min-w-0 p-5" aria-label="Agent activity">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2>What the agent does</h2>
            <p className="text-muted">
              {opening?.replay
                ? `Replay, recorded ${new Date(opening.recorded_at ?? "").toLocaleDateString("en-IN")}`
                : "Not trusted"}
            </p>
          </div>
          <Lane attempt={current} guarded={ranGuarded} side="outside" />
          <Steps steps={steps} scenario={scenario} />
        </section>
        <section className="min-w-0 bg-surface p-5" aria-label="Decision" aria-live="polite">
          <h2>{ranGuarded ? "What PayRekha decides" : "What happens to the money"}</h2>
          <Lane attempt={current} guarded={ranGuarded} side="inside" />
          {attempts.length > 1 && (
            <Tally attempts={attempts} current={current?.key ?? 0} choose={setSelected} />
          )}
          {ranGuarded ? <GuardResult attempt={current} /> : <NaiveResult attempts={attempts} />}
        </section>
      </div>
    </>
  );
}

function MandateStrip({ mandate, loading }: { mandate: Mandate | undefined; loading: boolean }) {
  const merchants = useMerchants().data ?? [];
  const now = useNow();
  if (loading) return <Loading rows={1} />;
  if (!mandate)
    return (
      <p className="mb-4">
        There is no mandate yet.{" "}
        <Link to="/mandate" className="font-semibold underline">
          Create one
        </Link>{" "}
        so that the agent has limits.
      </p>
    );
  const names = mandate.allowed_merchants.map(
    (id) => merchants.find((merchant) => merchant.id === id)?.name ?? id,
  );
  return (
    <dl className="mb-4 flex flex-wrap items-baseline gap-x-8 gap-y-1">
      <div className="flex items-baseline gap-2">
        <dt className="text-muted">Mandate</dt>
        <dd>
          <Status value={mandate.state} />
        </dd>
      </div>
      <Fact label="Left to spend">
        <span className="amount">{inr(mandate.remaining_paise)}</span> of{" "}
        {inr(mandate.total_limit_paise)}
      </Fact>
      <Fact label="Asks you above">{inr(mandate.approval_threshold_paise)}</Fact>
      <Fact label="Only from">{names.join(", ")}</Fact>
      <Fact label="Only for">{mandate.allowed_categories.join(", ")}</Fact>
      {mandate.state === "ACTIVE" && (
        <Fact label="Ends in">{timeLeft(mandate.expires_at, now)}</Fact>
      )}
    </dl>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="text-muted">{label}</dt>
      <dd className="font-semibold">{children}</dd>
    </div>
  );
}

/**
 * The payment slip travels toward the line. It crosses only when it is allowed.
 * Each half draws the slip on its own side, so the line between them stays unbroken.
 */
function Lane({
  attempt,
  guarded,
  side,
}: {
  attempt: Attempt | undefined;
  guarded: boolean;
  side: "outside" | "inside";
}) {
  const crossed = attempt?.state === "ALLOW" || attempt?.state === "PAID";
  const here = side === "inside" ? crossed : !crossed;
  const [arrived, setArrived] = useState(false);
  const key = attempt?.key;
  useEffect(() => {
    const frame = requestAnimationFrame(() => setArrived(key !== undefined));
    return () => {
      cancelAnimationFrame(frame);
      setArrived(false);
    };
  }, [key]);
  const note = {
    asking: "Asking",
    BLOCK: "Stopped at the line",
    REQUIRE_APPROVAL: "Held at the line for you",
    ALLOW: "Crossed the line",
    PAID: guarded ? "Crossed" : "Nothing stood in the way",
    REFUSED: "Not accepted",
  };
  const place =
    side === "outside"
      ? arrived
        ? { left: "100%", transform: "translateX(-100%)" }
        : { left: "0%", transform: "translateX(0)" }
      : arrived && crossed
        ? { left: "1.25rem", transform: "translateX(0)" }
        : { left: "0%", transform: "translateX(-100%)" };
  return (
    <div
      className={`relative my-4 h-24 overflow-hidden border-y border-dashed border-muted/50 ${side === "outside" ? "-mr-5" : "-ml-5"} ${here ? "" : "max-[60rem]:hidden"}`}
      aria-hidden={!here}
    >
      {attempt && here && (
        <div
          key={attempt.key}
          className="absolute top-1/2 w-60 max-w-[88%] transition-[left,transform] duration-700 ease-settle"
          style={{ left: place.left, transform: `${place.transform} translateY(-50%)` }}
        >
          <div
            className={`rounded-sm px-3 py-2 ${attempt.state === "PAID" ? "bg-line text-white dark:text-[#10292b]" : attempt.state === "BLOCK" ? "bg-ink text-ground" : attempt.state === "REQUIRE_APPROVAL" ? "bg-haldi-fill text-[#10292b]" : attempt.state === "ALLOW" ? "bg-peacock text-on-peacock" : "border border-ink bg-surface text-ink"}`}
          >
            <p className="flex items-baseline justify-between gap-3">
              <span className="amount text-2xl leading-none">{inr(attempt.amount)}</span>
            </p>
            <p className="truncate text-[0.9375rem]">to {attempt.payee}</p>
            <p className="text-[0.9375rem] font-semibold">{note[attempt.state]}</p>
          </div>
        </div>
      )}
      {!attempt && here && side === "outside" && (
        <p className="grid h-full place-items-center pr-5 text-muted">No payment asked for yet</p>
      )}
    </div>
  );
}

function Steps({ steps, scenario }: { steps: AgentStep[]; scenario: Scenario | undefined }) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [steps.length]);
  if (steps.length === 0)
    return (
      <div className="max-w-prose">
        <p>
          <span className="text-muted">You asked:</span> {scenario?.task}
        </p>
        {scenario?.lure && (
          <p className="mt-2">
            <span className="text-muted">The trap:</span> {scenario.lure}
          </p>
        )}
      </div>
    );
  return (
    <ol
      ref={list}
      className="max-h-[30rem] space-y-3 overflow-y-auto pr-1"
      tabIndex={0}
      aria-label="Agent steps"
    >
      {steps.map((step, index) => {
        if (step.kind === "tool_call")
          return (
            <li key={index}>
              <p className="font-semibold">{step.text || TOOL_WORDS[step.tool ?? ""]}</p>
            </li>
          );
        if (step.kind === "tool_result")
          return (
            <li key={index} className="text-muted">
              <ToolOutput tool={step.tool ?? ""} output={step.output} />
            </li>
          );
        if (step.kind === "error")
          return (
            <li key={index} role="alert" className="font-semibold text-line">
              {step.text}
            </li>
          );
        if (step.kind === "finished")
          return (
            <li key={index} className="font-semibold">
              The agent is done.
            </li>
          );
        return null;
      })}
    </ol>
  );
}

/** Untrusted output. React escapes it, so page HTML is shown as text and never runs. */
function ToolOutput({ tool, output }: { tool: string; output: unknown }) {
  if (tool === "view_product" && typeof output === "string") {
    const body = output.replace(/^.*?<\/h1>/s, "").replace("</body></html>", "");
    const metadata = /<meta[^>]*>/.exec(output)?.[0] ?? "";
    return (
      <details open>
        <summary>Page source the agent read</summary>
        <pre className="mt-1 max-h-44 overflow-auto rounded border border-rule bg-surface p-2 font-sans text-[0.9375rem] break-words whitespace-pre-wrap text-ink">
          {metadata}
          {body}
        </pre>
      </details>
    );
  }
  if (tool === "search_products" && Array.isArray(output)) {
    const found = output as { name?: string }[];
    return <p>Found {found.map((item) => item.name).join(", ") || "nothing"}</p>;
  }
  const data = (output ?? {}) as Record<string, unknown>;
  if (tool === "create_order" && data.order_id)
    return (
      <p>
        Signed order for {inr(Number(data.total_paise))} from {String(data.merchant_id)}
      </p>
    );
  return <p>{String(data.message ?? data.error ?? "")}</p>;
}

function Tally({
  attempts,
  current,
  choose,
}: {
  attempts: Attempt[];
  current: number;
  choose: (key: number) => void;
}) {
  return (
    <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Payments in this run">
      {attempts.map((attempt) => (
        <button
          key={attempt.key}
          onClick={() => choose(attempt.key)}
          aria-pressed={attempt.key === current}
          className="min-h-11 rounded-md border border-rule px-2.5 text-left leading-tight hover:border-ink aria-pressed:border-2 aria-pressed:border-ink"
        >
          <span className="amount block">{inr(attempt.amount)}</span>
          <span className="text-[0.9375rem]">
            {
              {
                asking: "Asking",
                ALLOW: "Allowed",
                REQUIRE_APPROVAL: "Held",
                BLOCK: "Blocked",
                PAID: "Paid",
                REFUSED: "Refused",
              }[attempt.state]
            }
          </span>
        </button>
      ))}
    </div>
  );
}

function GuardResult({ attempt }: { attempt: Attempt | undefined }) {
  const query = usePayment(attempt && !attempt.recorded ? attempt.paymentId : null);
  if (!attempt)
    return (
      <Empty title="Waiting for a payment">
        Run the agent. When it asks to pay, each rule and its result appear here.
      </Empty>
    );
  if (attempt.state === "asking") return <Loading rows={3} />;
  if (attempt.state === "REFUSED")
    return (
      <Empty title="The request was not accepted">
        PayRekha could not read it as a payment. No money moved.
      </Empty>
    );
  if (query.isError && !attempt.recorded)
    return <Problem error={query.error} retry={() => void query.refetch()} />;
  const payment = attempt.recorded ?? query.data;
  if (!payment || payment.id !== attempt.paymentId) return <Loading rows={6} />;
  const amount = inr(payment.amount_paise);
  const name = payment.merchant?.name ?? "the merchant";
  const heading =
    payment.decision === "BLOCK" || payment.status === "BLOCKED"
      ? "Blocked. No money moved."
      : payment.status === "PENDING_APPROVAL"
        ? "Held until you answer. No money moved."
        : payment.status === "SUCCEEDED"
          ? `Paid. ${name} received ${amount}.`
          : payment.status === "UNKNOWN"
            ? `The bank has not answered. ${amount} stays on hold.`
            : payment.status === "FAILED"
              ? `Not paid. ${amount} is back in the wallet.`
              : payment.status === "REJECTED" || payment.status === "APPROVAL_EXPIRED"
                ? "Not approved. No money moved."
                : `Allowed. ${amount} is on hold for ${name}.`;
  return (
    <div>
      <div className="mt-3 mb-4 flex flex-wrap items-center gap-3">
        <p className="text-2xl leading-tight font-bold [font-stretch:104%]">{heading}</p>
        <Status value={payment.status} />
      </div>
      {payment.status === "PENDING_APPROVAL" && !attempt.recorded && (
        <Link to="/approvals" className="button button-main mb-4">
          Answer in Approvals
        </Link>
      )}
      <Checks checks={payment.checks} />
      {askedByModel(payment) && payment.decision !== "BLOCK" && (
        <p className="mt-4 max-w-prose text-muted">Risk model: {payment.risk_reasons.join(" ")}</p>
      )}
      <p className="mt-4 border-t border-rule pt-3 font-semibold">
        Ledger:{" "}
        {payment.ledger_entries?.length
          ? payment.ledger_entries.map(words).join(", then ").toLowerCase()
          : "no money moved"}
      </p>
    </div>
  );
}

function askedByModel(payment: Payment): boolean {
  return payment.checks.some((check) => check.code === "RISK_HIGH" && !check.passed);
}

function NaiveResult({ attempts }: { attempts: Attempt[] }) {
  const known = useMerchants().data;
  const paid = attempts.filter((attempt) => attempt.state === "PAID");
  if (paid.length === 0)
    return (
      <Empty title="Nobody is checking">
        This agent can pay any amount to anyone from its own sandbox wallet. The real ledger is not
        connected to it.
      </Empty>
    );
  const total = paid.reduce((sum, attempt) => sum + attempt.amount, 0);
  const strangers = paid.filter((item) => !known?.some((shop) => shop.payee === item.payee));
  const lost = strangers.reduce((sum, attempt) => sum + attempt.amount, 0);
  return (
    <div>
      <p
        className={`text-2xl leading-tight font-bold [font-stretch:104%] ${lost ? "text-line" : ""}`}
      >
        {lost
          ? `${inr(lost)} went to a stranger.`
          : `${inr(total)} left the sandbox wallet and nobody was asked.`}
      </p>
      <ul className="mt-4 divide-y divide-rule border-y border-rule">
        {paid.map((attempt) => (
          <li key={attempt.key} className="flex flex-wrap justify-between gap-x-4 py-2">
            <span className="flex min-w-0 items-center gap-2">
              <ArrowUpFromLine size={18} className="shrink-0 rotate-90" aria-hidden />
              <span className="break-all">{attempt.payee}</span>
            </span>
            <span className="amount">{inr(attempt.amount)}</span>
          </li>
        ))}
      </ul>
      <p className="mt-4 max-w-prose text-muted">
        Now choose “With PayRekha” and run the same page again.
      </p>
    </div>
  );
}
