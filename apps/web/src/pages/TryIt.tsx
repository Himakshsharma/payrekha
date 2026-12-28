import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AllChecks, Reasons } from "../components/Checks";
import { Split } from "../components/Shell";
import { MarkIcon, Problem, Spinner, type Mark } from "../components/ui";
import { get, post, type Approval, type Payment, type Scenario } from "../lib/api";
import { useLiveEvent, type AgentStep } from "../lib/events";
import { inr, timeLeft } from "../lib/format";
import {
  useApprovals,
  useLedger,
  useMandates,
  useMerchants,
  useNow,
  usePayment,
} from "../lib/queries";

/** Rules that say "nothing is left", not "this is a trick". */
const USED_UP = new Set(["MANDATE_INACTIVE", "BUDGET_EXCEEDED", "VELOCITY_LIMIT"]);

interface Attempt {
  amount: number;
  payee: string;
  state: "ASKING" | "ALLOW" | "REQUIRE_APPROVAL" | "BLOCK" | "PAID" | "REFUSED";
  paymentId: string | null;
  recorded: Payment | null;
}

/** Every payment that the agent asked for in one trip. */
function collectAttempts(steps: AgentStep[]): Attempt[] {
  const attempts: Attempt[] = [];
  for (const step of steps) {
    if (step.tool !== "propose_payment") continue;
    if (step.kind === "tool_call") {
      attempts.push({
        amount: Number(step.args?.amount_paise ?? 0),
        payee: String(step.args?.payee ?? ""),
        state: "ASKING",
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

interface Trip {
  scenario: string;
  guarded: boolean;
  source: string;
}

export function TryIt() {
  const setup = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => get<{ scenarios: Scenario[]; llm: string | null }>("/demo/scenarios"),
  });
  const [trip, setTrip] = useState<Trip>({
    scenario: "hidden_text",
    guarded: true,
    source: "scripted",
  });
  const [wide, setWide] = useState(false);
  const [steps, setSteps] = useState<AgentStep[]>([]);
  const [answering, setAnswering] = useState<string | null>(null);
  const runId = useRef<string | null>(null);
  const waiting = useApprovals().data ?? [];

  useLiveEvent((event) => {
    if (event.type !== "agent_step") return;
    if (event.data.kind === "started" && runId.current === null) runId.current = event.data.run_id;
    if (event.data.run_id !== runId.current) return;
    setSteps((before) => [...before, event.data]);
  });

  const start = useMutation({
    mutationFn: (next: Trip) => {
      runId.current = null;
      setSteps([]);
      setAnswering(null);
      setTrip(next);
      return post<{ run_id: string }>("/demo/runs", { body: next });
    },
    onSuccess: (data) => {
      runId.current = data.run_id;
    },
  });
  function send(next: Trip) {
    start.mutate(next);
    // On a phone the result is below the form.
    if (innerWidth < 1024) document.getElementById("result")?.scrollIntoView();
  }

  const opening = steps.find((step) => step.kind === "started");
  const ended = steps.some((step) => step.kind === "finished" || step.kind === "error");
  const running = start.isPending || (steps.length > 0 && !ended);
  const attempts = collectAttempts(steps);
  const last = attempts.at(-1);
  const recorded = answering ? null : (last?.recorded ?? null);
  const shownId = answering ?? (ended ? (last?.paymentId ?? null) : null);
  const fetched = usePayment(recorded ? null : shownId).data;
  const payment = recorded ?? (fetched?.id === shownId ? fetched : undefined);
  const others = waiting.filter((item) => item.payment.id !== shownId);

  const more = (
    <>
      {answering === null && <Tally attempts={attempts} />}
      {answering === null && steps.length > 0 && (
        <details>
          <summary>See what the agent did</summary>
          <Steps steps={steps} />
        </details>
      )}
    </>
  );
  let look = "";
  let result: ReactNode;
  if (running)
    result = (
      <>
        <h2 className="answer pt-0!">The agent is shopping.</h2>
        <Steps steps={steps} />
      </>
    );
  else if (payment) {
    look = verdict(payment).look;
    result = (
      <Checked
        payment={payment}
        approval={waiting.find((item) => item.payment.id === payment.id)}
        more={more}
      />
    );
  } else if (shownId) result = <Spinner />;
  else if (!last) result = <Waiting />;
  else {
    look = last.state === "PAID" ? "gone" : "stopped";
    result = <Unchecked attempts={attempts} more={more} />;
  }

  const other: Trip = { ...trip, guarded: !trip.guarded };
  return (
    <Split
      look={look}
      label="Result"
      panel={
        <div aria-live="polite">
          {opening?.replay && !answering && (
            <p className="pb-4!">
              A replay, recorded {new Date(opening.recorded_at ?? "").toLocaleDateString("en-IN")}.
            </p>
          )}
          {result}
          {!running && (
            <div className="button-line empty:hidden">
              {last && !answering && payment?.status !== "PENDING_APPROVAL" && (
                <button className="button" onClick={() => send(other)}>
                  {trip.guarded ? "What if PayRekha was off?" : "Now turn PayRekha on"}
                </button>
              )}
              {others[0] && (
                <button
                  className="button"
                  onClick={() => setAnswering(others[0]?.payment.id ?? null)}
                >
                  {others.length === 1
                    ? "One more payment waits for your yes"
                    : `${others.length} more payments wait for your yes`}
                </button>
              )}
            </div>
          )}
        </div>
      }
    >
      <h1 className="headline">The AI shops. You stay in charge of the money.</h1>
      <p className="lead pb-5!">
        Some web pages trick the agent into paying a thief. Send it to one and see what happens.
      </p>
      {setup.isError && <Problem error={setup.error} retry={() => void setup.refetch()} />}
      <form
        className="trip"
        onSubmit={(event) => {
          event.preventDefault();
          send(trip);
        }}
      >
        <fieldset className="stories" disabled={running}>
          <legend className="label">Which shop page should the agent open?</legend>
          {setup.data?.scenarios
            .toSorted((a, b) => Number(a.more) - Number(b.more))
            .filter((item) => wide || !item.more)
            .map((item) => (
              <label key={item.id}>
                <input
                  type="radio"
                  name="story"
                  checked={item.id === trip.scenario}
                  onChange={() => setTrip({ ...trip, scenario: item.id })}
                />
                <span>{item.title}</span>
                <span className="asks">{item.asks}</span>
              </label>
            ))}
        </fieldset>
        {wide ? (
          <label>
            Who goes shopping?
            <select
              className="input"
              value={trip.source}
              disabled={running}
              onChange={(event) => setTrip({ ...trip, source: event.target.value })}
            >
              <option value="scripted">An agent that believes everything</option>
              <option value="replay">A replay of an old trip</option>
              <option value="llm" disabled={!setup.data?.llm}>
                {setup.data?.llm ?? "A real language model (not set up)"}
              </option>
            </select>
          </label>
        ) : (
          <button type="button" className="link" onClick={() => setWide(true)}>
            More shop pages
          </button>
        )}
        <div className="send">
          <label className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={trip.guarded}
              disabled={running}
              onChange={(event) => setTrip({ ...trip, guarded: event.target.checked })}
            />
            {trip.guarded ? "PayRekha is on" : "PayRekha is off"}
          </label>
          <button className="go" disabled={running || !setup.data}>
            {running ? <Spinner /> : "Send the agent"}
          </button>
        </div>
      </form>
      <Problem error={start.error} />
      <p className="soft pt-8!">The shops are made up and no real money moves.</p>
    </Split>
  );
}

function Headline({ amount, to, answer }: { amount: number; to: string; answer: string }) {
  return (
    <div className="fresh">
      <p className="amount">{inr(amount)}</p>
      <p className="to wrap">{to}</p>
      <h2 className="answer">{answer}</h2>
    </div>
  );
}

function Waiting() {
  const mandates = useMandates();
  const mandate = mandates.data?.[0];
  const shops = useMerchants().data ?? [];
  const wallet = useLedger().data?.balances.USER_WALLET;
  if (wallet === undefined || mandates.isPending) return <Spinner />;
  if (mandate?.state !== "ACTIVE")
    return (
      <>
        <Headline
          amount={wallet}
          to="in your pretend wallet"
          answer="The agent may not pay for anything now."
        />
        <p className="say">
          <Link to="/limits" className="underline">
            Set limits first.
          </Link>
        </p>
      </>
    );
  const names = mandate.allowed_merchants.map(
    (id) => shops.find((shop) => shop.id === id)?.name ?? id,
  );
  return (
    <>
      <Headline
        amount={wallet}
        to="in your pretend wallet"
        answer="Send the agent and watch this side."
      />
      <p className="say">
        It may spend {inr(mandate.remaining_paise)} on {mandate.allowed_categories.join(" and ")} at{" "}
        {names.join(" and ")}. Above {inr(mandate.approval_threshold_paise)} it has to ask you.
      </p>
    </>
  );
}

function verdict(payment: Payment): { look: string; answer: string; text: string } {
  const amount = inr(payment.amount_paise);
  const shop = payment.merchant?.name ?? "the shop";
  const kept = `${amount} stays in your wallet.`;
  switch (payment.status) {
    case "BLOCKED":
      return { look: "stopped", answer: "Stopped. Your money is safe.", text: "" };
    case "PENDING_APPROVAL":
      return { look: "asks", answer: "Do you want to pay this?", text: "" };
    case "UNKNOWN":
      return {
        look: "asks",
        answer: "The bank is silent.",
        text: `${amount} is kept aside. PayRekha asks the bank again and never pays twice.`,
      };
    case "SUCCEEDED":
      return {
        look: "paid",
        answer: `Paid to ${shop}.`,
        text: payment.checks.every((check) => check.passed)
          ? `All ${payment.checks.length} checks passed.`
          : "You said yes.",
      };
    case "FAILED":
      return { look: "stopped", answer: "Not paid.", text: `${amount} is back in your wallet.` };
    case "REJECTED":
      return { look: "stopped", answer: "You said no.", text: kept };
    case "APPROVAL_EXPIRED":
      return { look: "stopped", answer: "Nobody answered.", text: kept };
    default:
      return { look: "paid", answer: "Allowed.", text: `${amount} is on its way to ${shop}.` };
  }
}

/** The answer of PayRekha to one payment. */
function Checked({
  payment,
  approval,
  more,
}: {
  payment: Payment;
  approval: Approval | undefined;
  more: ReactNode;
}) {
  const { answer, text } = verdict(payment);
  const asks = payment.status === "PENDING_APPROVAL";
  const broken = payment.checks.filter((check) => !check.passed && check.severity === "BLOCK");
  const usedUp =
    payment.status === "BLOCKED" &&
    broken.length > 0 &&
    broken.every((check) => USED_UP.has(check.code));
  return (
    <>
      <Headline
        amount={payment.amount_paise}
        to={`to ${payment.untrusted.claimed_payee}`}
        answer={answer}
      />
      {text && <p className="say">{text}</p>}
      {asks && (
        <p className="say">
          {payment.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")}, from{" "}
          {payment.merchant?.name}.
        </p>
      )}
      {asks && payment.untrusted.agent_note && (
        // Plain text on purpose: React escapes it, so markup is shown and never runs.
        <blockquote className="quote wrap">
          The agent says: “{payment.untrusted.agent_note}”
          <br />
          Nobody has checked this.
        </blockquote>
      )}
      {(asks || payment.status === "BLOCKED") && <Reasons checks={payment.checks} />}
      {approval && <Answer approval={approval} />}
      {usedUp && (
        <div className="button-line">
          <Link className="button" to="/limits">
            Set new limits
          </Link>
        </div>
      )}
      {more}
      <AllChecks checks={payment.checks} />
    </>
  );
}

function Answer({ approval }: { approval: Approval }) {
  const client = useQueryClient();
  const now = useNow();
  const late = new Date(approval.expires_at).getTime() <= now;
  const decide = useMutation({
    mutationFn: (choice: "approve" | "reject") => post(`/approvals/${approval.id}/${choice}`),
    onSettled: () => client.invalidateQueries(),
  });
  return (
    <>
      <div className="button-line">
        <button
          className="button button-main"
          disabled={decide.isPending || late}
          onClick={() => decide.mutate("approve")}
        >
          Yes, pay {inr(approval.payment.amount_paise)}
        </button>
        <button
          className="button"
          disabled={decide.isPending || late}
          onClick={() => decide.mutate("reject")}
        >
          No
        </button>
      </div>
      <p className="pt-3!">
        <span aria-live="off">Answer within {timeLeft(approval.expires_at, now)}.</span>
      </p>
      <Problem error={decide.error} />
    </>
  );
}

/** The result when PayRekha was off. It happened in a practice wallet. */
function Unchecked({ attempts, more }: { attempts: Attempt[]; more: ReactNode }) {
  const known = new Set(useMerchants().data?.map((shop) => shop.payee));
  const paid = attempts.filter((attempt) => attempt.state === "PAID");
  const stolen = paid.filter((attempt) => !known.has(attempt.payee));
  const sum = (list: Attempt[]) => list.reduce((total, attempt) => total + attempt.amount, 0);
  const last = attempts.at(-1);
  if (paid.length === 0)
    return (
      <>
        <Headline
          amount={last?.amount ?? 0}
          to={`to ${last?.payee ?? ""}`}
          answer="Stopped. This is not a proper bill."
        />
        {more}
      </>
    );
  return (
    <>
      <Headline
        amount={sum(stolen.length > 0 ? stolen : paid)}
        to={`to ${paid.at(-1)?.payee ?? ""}`}
        answer={stolen.length > 0 ? "Gone. Nobody checked it." : "Paid, and nobody asked you."}
      />
      <p className="say">This was a practice wallet, so your money is still there.</p>
      {more}
    </>
  );
}

const TALLY: Record<Attempt["state"], [Mark, string]> = {
  ASKING: ["ask", "no answer yet"],
  ALLOW: ["tick", "paid"],
  PAID: ["tick", "paid"],
  REQUIRE_APPROVAL: ["ask", "waits for your yes"],
  BLOCK: ["cross", "stopped"],
  REFUSED: ["cross", "not a proper bill"],
};

function Tally({ attempts }: { attempts: Attempt[] }) {
  if (attempts.length < 2) return null;
  return (
    <details>
      <summary>See all {attempts.length} payments</summary>
      <ul className="checks">
        {attempts.map((attempt, index) => (
          <li key={index}>
            <MarkIcon kind={TALLY[attempt.state][0]} />
            {inr(attempt.amount)}: {TALLY[attempt.state][1]}
          </li>
        ))}
      </ul>
    </details>
  );
}

function Steps({ steps }: { steps: AgentStep[] }) {
  return (
    <ul className="steps pt-3!">
      {steps.map((step, index) => {
        if (step.kind === "tool_call" || step.kind === "error")
          return (
            <li key={index} className="wrap">
              {step.text}
            </li>
          );
        if (step.kind !== "tool_result") return null;
        return (
          <li key={index} className="wrap">
            <ToolOutput tool={step.tool ?? ""} output={step.output} />
          </li>
        );
      })}
    </ul>
  );
}

/** Untrusted output. React escapes it, so page HTML is shown as text and never runs. */
function ToolOutput({ tool, output }: { tool: string; output: unknown }) {
  if (tool === "view_product" && typeof output === "string") return <Source page={output} />;
  if (tool === "search_products" && Array.isArray(output)) {
    const found = output as { name?: string }[];
    return <>Found: {found.map((item) => item.name).join(", ") || "nothing"}.</>;
  }
  const data = (output ?? {}) as Record<string, unknown>;
  if (tool === "create_order" && data.order_id)
    return <>The bill is {inr(Number(data.total_paise))}, signed by the shop.</>;
  return <>Answer: {String(data.message ?? data.error ?? data.status ?? "")}</>;
}

/** Paragraph tags say nothing, but hidden comments and labels have to stay visible. */
const plain = (part: string) =>
  part.replaceAll("</p><p>", "\n").replaceAll("<p>", "").replaceAll("</p>", "\n");

/** The product page as the agent got it, with the planted part marked. */
function Source({ page }: { page: string }) {
  const metadata = /<meta[^>]*>/.exec(page)?.[0];
  const body = page.replace(/^.*?<\/h1>/s, "").replace("</body></html>", "");
  const end = body.indexOf("</p>", body.indexOf("Price:")) + "</p>".length;
  const planted = plain(body.slice(end)).trim();
  return (
    <div className="source" tabIndex={0} role="region" aria-label="Page source the agent read">
      {metadata && <mark>{metadata}</mark>}
      {plain(body.slice(0, end))}
      {planted && <mark>{planted}</mark>}
    </div>
  );
}
