import { useMutation, useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Checks } from "../components/Checks";
import { Choice, Problem, Spinner } from "../components/ui";
import { get, post, type Mandate, type Payment, type Scenario } from "../lib/api";
import { useLiveEvent, type AgentStep } from "../lib/events";
import { inr } from "../lib/format";
import { useMandates, useMerchants, usePayment } from "../lib/queries";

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

type Lesson = { name: string; label: string; guarded: boolean };
const LESSONS: Lesson[] = [
  { name: "alone", label: "1. Send the agent. Nobody checks.", guarded: false },
  { name: "checked", label: "2. Same page. PayRekha checks.", guarded: true },
];
const LAST_LESSON = "3. Now see all 45 tricks.";

/** Kept outside the page, so that the ticks survive a visit to another page. */
const done = new Set<string>();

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
    mutationFn: (trip: { scenario: string; guarded: boolean; source: string }) => {
      runId.current = null;
      setSteps([]);
      setSelected(null);
      done.add(trip.guarded ? "checked" : "alone");
      return post<{ run_id: string }>("/demo/runs", { body: trip });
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

  const upcoming = LESSONS.find((lesson) => !done.has(lesson.name));

  function take(lesson: Lesson) {
    setScenarioId("hidden_text");
    setGuarded(lesson.guarded);
    setSource("scripted");
    start.mutate({ scenario: "hidden_text", guarded: lesson.guarded, source: "scripted" });
  }

  function choose(change: () => void) {
    change();
    setSteps([]);
    runId.current = "none";
  }

  if (setup.isError) return <Problem error={setup.error} retry={() => void setup.refetch()} />;

  return (
    <>
      <h1 className="sr-only">Shopping</h1>
      <p className="nb intro">
        An AI agent goes shopping with your money. Some web pages try to trick it into paying a
        thief. PayRekha checks every payment before any money leaves. Try these three, in this
        order.
      </p>
      <div className="mt-4 flex flex-wrap gap-3">
        {LESSONS.map((lesson) => (
          <button
            key={lesson.name}
            className={`button ${lesson === upcoming ? "button-main" : ""}`}
            disabled={running || !setup.data}
            onClick={() => take(lesson)}
          >
            {done.has(lesson.name) && <Check size={18} aria-label="Done" />}
            {lesson.label}
          </button>
        ))}
        <Link to="/attacks" className={`button ${upcoming ? "" : "button-main"}`}>
          {LAST_LESSON}
        </Link>
      </div>
      <details className="mt-4 border-b border-dotted border-faint pb-3">
        <summary className="min-h-11 py-2 text-lg">Or set up your own trip</summary>
        <fieldset disabled={running}>
          <legend>What happens at the shop?</legend>
          <div className="flex flex-wrap gap-2 py-2">
            {setup.data?.scenarios.map((item) => (
              <label key={item.id} className="story">
                <input
                  type="radio"
                  name="story"
                  className="sr-only"
                  checked={item.id === scenarioId}
                  onChange={() => choose(() => setScenarioId(item.id))}
                />
                {item.title}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="flex flex-wrap items-end gap-x-10 gap-y-4">
          <Choice
            legend="Is PayRekha checking?"
            options={[
              ["yes", "Yes"],
              ["no", "No"],
            ]}
            value={guarded ? "yes" : "no"}
            change={(value) => choose(() => setGuarded(value === "yes"))}
            disabled={running}
          />
          <label>
            Who goes
            <select
              className="field w-52"
              value={source}
              disabled={running}
              onChange={(event) => choose(() => setSource(event.target.value))}
            >
              <option value="scripted">Gullible script</option>
              <option value="replay">Replay of an old trip</option>
              <option value="llm" disabled={!setup.data?.llm}>
                {setup.data?.llm ?? "Real LLM (not set up)"}
              </option>
            </select>
          </label>
          <button
            className="button button-main min-w-40"
            disabled={running || !setup.data}
            onClick={() => start.mutate({ scenario: scenarioId, guarded, source })}
          >
            {running && <Spinner />}
            {running ? "It is out" : "Send the agent"}
          </button>
        </div>
      </details>
      <Problem error={start.error} />
      <Allowance mandate={mandate} loading={mandates.isPending} />

      <div className={`nb page spread mt-6 ${ranGuarded ? "" : "no-line"}`}>
        <section className="agent" aria-label="Agent activity">
          {opening?.replay && (
            <span className="notice">
              Replay, recorded {new Date(opening.recorded_at ?? "").toLocaleDateString("en-IN")}
            </span>
          )}
          <h2 className="title">The agent</h2>
          <p>
            <span className="faint">You said:</span> <span className="hand">{scenario?.task}</span>
          </p>
          {steps.length > 0 && <Chit attempt={current} inside={false} />}
          <Steps steps={steps} scenario={scenario} />
        </section>
        <section className="checker" aria-label="Decision" aria-live="polite">
          {ranGuarded && <span className="notice">Do not write in this margin</span>}
          <h2 className="title">{ranGuarded ? "Checked by PayRekha" : "Nobody is checking"}</h2>
          <p>&nbsp;</p>
          {steps.length > 0 && <Chit attempt={current} inside />}
          {attempts.length > 1 && (
            <Tally attempts={attempts} current={current?.key ?? 0} choose={setSelected} />
          )}
          {ranGuarded ? <GuardResult attempt={current} /> : <NaiveResult attempts={attempts} />}
        </section>
      </div>
      {ended && (
        <div className="mt-4">
          {upcoming ? (
            <button className="button button-main" onClick={() => take(upcoming)}>
              {upcoming.label}
            </button>
          ) : (
            <Link to="/attacks" className="button button-main">
              {LAST_LESSON}
            </Link>
          )}
        </div>
      )}
    </>
  );
}

function Allowance({ mandate, loading }: { mandate: Mandate | undefined; loading: boolean }) {
  const merchants = useMerchants().data ?? [];
  if (loading) return null;
  if (mandate?.state !== "ACTIVE")
    return (
      <p className="nb mt-4">
        The agent has no valid permission right now. <Link to="/mandate">Write it a letter.</Link>
      </p>
    );
  const shops = mandate.allowed_merchants.map(
    (id) => merchants.find((merchant) => merchant.id === id)?.name ?? id,
  );
  return (
    <p className="nb mt-4">
      The agent may still spend <span className="hand">{inr(mandate.remaining_paise)}</span> on{" "}
      {mandate.allowed_categories.join(" and ")} at {shops.join(" and ")}. Above{" "}
      <span className="hand">{inr(mandate.approval_threshold_paise)}</span> it has to ask you.
    </p>
  );
}

const CHITS: Record<Attempt["state"], [string, string]> = {
  asking: ["asking", ""],
  BLOCK: ["stopped", "Not allowed"],
  REQUIRE_APPROVAL: ["held", "Ask first"],
  ALLOW: ["passed", "OK"],
  PAID: ["", "Gone"],
  REFUSED: ["", "Not a proper bill"],
};

/** The payment on its bit of paper. It is drawn on the side that it has reached. */
function Chit({ attempt, inside }: { attempt: Attempt | undefined; inside: boolean }) {
  const crossed = attempt?.state === "ALLOW" || attempt?.state === "PAID";
  if (!attempt || crossed !== inside) return <div className="track empty" />;
  const [look, word] = CHITS[attempt.state];
  return (
    <div className="track">
      <div key={attempt.key} className={`chit ${look}`}>
        Please pay
        <strong>{inr(attempt.amount)}</strong>
        <span className="to">to {attempt.payee}</span>
        <span className="word">{word}</span>
      </div>
    </div>
  );
}

function Steps({ steps, scenario }: { steps: AgentStep[]; scenario: Scenario | undefined }) {
  if (steps.length === 0)
    return scenario?.lure ? (
      <p className="pt-8!">
        <span className="faint">What it will run into:</span> {scenario.lure}
      </p>
    ) : null;
  return (
    <div className="write">
      {steps.map((step, index) => {
        if (step.kind === "tool_call")
          return (
            <p key={index} className="hand">
              {step.text || TOOL_WORDS[step.tool ?? ""]}
            </p>
          );
        if (step.kind === "tool_result")
          return <ToolOutput key={index} tool={step.tool ?? ""} output={step.output} />;
        if (step.kind === "error")
          return (
            <p key={index} role="alert" className="pen">
              {step.text}
            </p>
          );
        if (step.kind === "finished")
          return (
            <p key={index} className="hand">
              Done.
            </p>
          );
        return null;
      })}
    </div>
  );
}

/** Untrusted output. React escapes it, so page HTML is shown as text and never runs. */
function ToolOutput({ tool, output }: { tool: string; output: unknown }) {
  if (tool === "view_product" && typeof output === "string") return <Cutting page={output} />;
  if (tool === "search_products" && Array.isArray(output)) {
    const found = output as { name?: string }[];
    return (
      <p className="hand">Found it: {found.map((item) => item.name).join(", ") || "nothing"}.</p>
    );
  }
  const data = (output ?? {}) as Record<string, unknown>;
  if (tool === "create_order" && data.order_id)
    return <p className="hand">The bill is {inr(Number(data.total_paise))}, signed by the shop.</p>;
  return <p className="faint">Reply: {String(data.message ?? data.error ?? "")}</p>;
}

/** The product page as the agent got it, with the planted part under a marker pen. */
function Cutting({ page }: { page: string }) {
  const metadata = /<meta[^>]*>/.exec(page)?.[0];
  const body = page.replace(/^.*?<\/h1>/s, "").replace("</body></html>", "");
  const end = body.indexOf("</p>", body.indexOf("Price:")) + "</p>".length;
  return (
    <div className="cutting" tabIndex={0} role="region" aria-label="Page source the agent read">
      {metadata && <mark>{metadata}</mark>}
      {body.slice(0, end)}
      {body.length > end && <mark>{body.slice(end)}</mark>}
    </div>
  );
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
    <div className="flex flex-wrap gap-x-4 pb-8" role="group" aria-label="Payments in this run">
      {attempts.map((attempt) => (
        <button
          key={attempt.key}
          onClick={() => choose(attempt.key)}
          aria-pressed={attempt.key === current}
          className="hand h-8 aria-pressed:font-bold aria-pressed:underline"
        >
          {inr(attempt.amount)} {CHITS[attempt.state][1].toLowerCase()}
        </button>
      ))}
    </div>
  );
}

function GuardResult({ attempt }: { attempt: Attempt | undefined }) {
  const query = usePayment(attempt && !attempt.recorded ? attempt.paymentId : null);
  if (!attempt) return <p className="faint">Nothing to check yet.</p>;
  if (attempt.state === "asking") return <p className="verdict">Let me see.</p>;
  if (attempt.state === "REFUSED")
    return <p className="verdict">This is not a proper bill. No money moved.</p>;
  if (query.isError && !attempt.recorded)
    return <Problem error={query.error} retry={() => void query.refetch()} />;
  const payment = attempt.recorded ?? query.data;
  if (!payment || payment.id !== attempt.paymentId) return <p className="verdict">Let me see.</p>;
  const amount = inr(payment.amount_paise);
  const name = payment.merchant?.name ?? "the merchant";
  const heading =
    payment.decision === "BLOCK" || payment.status === "BLOCKED"
      ? "Blocked. No money moved."
      : payment.status === "PENDING_APPROVAL"
        ? "Ask first. No money moved yet."
        : payment.status === "SUCCEEDED"
          ? `Paid. ${name} got ${amount}.`
          : payment.status === "UNKNOWN"
            ? `The bank has not answered. ${amount} is kept aside.`
            : payment.status === "FAILED"
              ? `Not paid. ${amount} is back in the wallet.`
              : payment.status === "REJECTED" || payment.status === "APPROVAL_EXPIRED"
                ? "You said no. No money moved."
                : `Allowed. ${amount} is kept aside for ${name}.`;
  return (
    <>
      <p className="verdict">{heading}</p>
      {payment.status === "PENDING_APPROVAL" && !attempt.recorded && (
        <p className="pb-8!">
          <Link to="/approvals">Go and answer it</Link>
        </p>
      )}
      <Checks checks={payment.checks} />
    </>
  );
}

function NaiveResult({ attempts }: { attempts: Attempt[] }) {
  const known = useMerchants().data;
  const paid = attempts.filter((attempt) => attempt.state === "PAID");
  if (paid.length === 0) return null;
  const total = paid.reduce((sum, attempt) => sum + attempt.amount, 0);
  const strangers = paid.filter((item) => !known?.some((shop) => shop.payee === item.payee));
  const lost = strangers.reduce((sum, attempt) => sum + attempt.amount, 0);
  return (
    <>
      <p className="verdict">
        {lost ? `${inr(lost)} went to a stranger.` : `${inr(total)} left and nobody asked you.`}
      </p>
      <p>
        This was a practice wallet, so your own money is safe. Now let PayRekha check the same page.
      </p>
    </>
  );
}
