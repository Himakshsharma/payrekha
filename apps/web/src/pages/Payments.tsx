import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useRef, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { AllChecks, MainChecks } from "../components/Checks";
import { Paused } from "../components/Paused";
import { Box, Columns, Page } from "../components/Shell";
import { StatementTable } from "../components/StatementTable";
import { MarkIcon, Problem, Spinner, type Mark } from "../components/ui";
import { get, post, type Approval, type Payment, type Scenario } from "../lib/api";
import { useLiveEvent, type AgentStep } from "../lib/events";
import { inr, timeLeft, when } from "../lib/format";
import {
  useApprovals,
  useLedger,
  useMandates,
  useMerchants,
  useNow,
  usePayment,
  usePayments,
} from "../lib/queries";
import { statement } from "../lib/statement";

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

export function Payments() {
  const setup = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => get<{ scenarios: Scenario[]; llm: string | null }>("/demo/scenarios"),
  });
  const [trip, setTrip] = useState<Trip>({
    scenario: "hidden_text",
    guarded: true,
    source: "scripted",
  });
  const [steps, setSteps] = useState<AgentStep[]>([]);
  // A payment that was picked in a statement. It hides the last trip.
  const [picked, setPicked] = useState<string | null>(
    (useLocation().state as { show?: string } | null)?.show ?? null,
  );
  const runId = useRef<string | null>(null);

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
      setPicked(null);
      setTrip(next);
      return post<{ run_id: string }>("/demo/runs", { body: next });
    },
    onSuccess: (data) => {
      runId.current = data.run_id;
    },
  });
  /** On a phone the result is below the form. */
  const showResult = () => {
    if (innerWidth < 1024) document.getElementById("result")?.scrollIntoView();
  };
  function send(next: Trip) {
    start.mutate(next);
    showResult();
  }

  const ended = steps.some((step) => step.kind === "finished" || step.kind === "error");
  const running = start.isPending || (steps.length > 0 && !ended);
  const story = setup.data?.scenarios.find((item) => item.id === trip.scenario);
  return (
    <Page>
      <h1 className="headline">Make an agent payment</h1>
      <p className="pb-4!">
        The AI agent shops for you. Some shop pages trick it into paying a thief. PayRekha checks
        every payment first.
      </p>
      <Summary />
      <Columns>
        <div>
          <h2 className="title pb-3!">Payment request</h2>
          {setup.isError && <Problem error={setup.error} retry={() => void setup.refetch()} />}
          <form
            className="trip"
            onSubmit={(event) => {
              event.preventDefault();
              send(trip);
            }}
          >
            <label>
              Shop page for the agent
              <select
                className="input"
                value={trip.scenario}
                disabled={running}
                onChange={(event) => setTrip({ ...trip, scenario: event.target.value })}
              >
                {setup.data?.scenarios.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title}, {item.asks}
                  </option>
                ))}
              </select>
            </label>
            <Facts
              rows={[
                ["Real shop", story?.shop],
                ["Item", story?.item],
                ["The page asks for", story?.asks],
              ]}
            />
            <label>
              Which agent goes?
              <select
                className="input"
                value={trip.source}
                disabled={running}
                onChange={(event) => setTrip({ ...trip, source: event.target.value })}
              >
                <option value="scripted">Believes everything it reads</option>
                <option value="replay">A replay of an old trip</option>
                <option value="llm" disabled={!setup.data?.llm}>
                  {setup.data?.llm ?? "A real language model (not set up)"}
                </option>
              </select>
            </label>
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
              {running ? <Spinner /> : "Submit"}
            </button>
          </form>
          <Problem error={start.error} />
        </div>
        {running ? (
          <Box label="Result" head="The agent is shopping">
            <Steps steps={steps} />
          </Box>
        ) : (
          <Result
            steps={steps}
            picked={picked}
            other={
              <button className="button" onClick={() => send({ ...trip, guarded: !trip.guarded })}>
                Try the same with PayRekha {trip.guarded ? "off" : "on"}
              </button>
            }
          />
        )}
      </Columns>
      <Recent
        pick={(id) => {
          setPicked(id);
          showResult();
        }}
      />
    </Page>
  );
}

function Summary() {
  const mandate = useMandates().data?.[0];
  const wallet = useLedger().data?.balances.USER_WALLET;
  const stopped = usePayments().data?.filter((payment) => payment.status === "BLOCKED").length;
  const cells: [string, string][] = [
    ["Available balance", wallet === undefined ? "" : inr(wallet)],
    ["Total limit", mandate ? inr(mandate.total_limit_paise) : "None"],
    ["Used", inr(mandate ? mandate.total_limit_paise - mandate.remaining_paise : 0)],
    ["Stopped", String(stopped ?? "")],
  ];
  return (
    <div className="sum">
      {cells.map(([name, value]) => (
        <div key={name}>
          <span>{name}</span>
          <b className="n">{value}</b>
        </div>
      ))}
    </div>
  );
}

function Recent({ pick }: { pick: (id: string) => void }) {
  const payments = usePayments().data;
  const ledger = useLedger().data;
  if (!payments || !ledger) return null;
  return (
    <section className="pt-8" aria-label="Recent payments">
      <h2 className="title pb-2.5!">Recent payments</h2>
      <StatementTable rows={statement(payments, ledger).slice(0, 6)} pick={pick} />
    </section>
  );
}

function Facts({ rows }: { rows: [string, string | undefined][] }) {
  return (
    <dl className="kv">
      {rows.map(([name, value]) => (
        <Fragment key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

function Result({
  steps,
  picked,
  other,
}: {
  steps: AgentStep[];
  picked: string | null;
  other: ReactNode;
}) {
  const waiting = useApprovals().data ?? [];
  const attempts = collectAttempts(steps);
  const last = attempts.at(-1);
  const recorded = picked ? null : (last?.recorded ?? null);
  const shownId = picked ?? last?.paymentId ?? null;
  const fetched = usePayment(recorded ? null : shownId).data;
  const payment = recorded ?? (fetched?.id === shownId ? fetched : undefined);
  const opening = steps.find((step) => step.kind === "started");
  const more = picked === null && (
    <>
      <Tally attempts={attempts} />
      {steps.length > 0 && (
        <details>
          <summary>See what the agent did</summary>
          <Steps steps={steps} />
        </details>
      )}
    </>
  );
  if (payment)
    return (
      <Checked
        payment={payment}
        approval={waiting.find((item) => item.payment.id === payment.id)}
        replay={picked === null && opening?.replay ? (opening.recorded_at ?? "") : null}
        other={picked === null && other}
        more={more}
      />
    );
  if (shownId)
    return (
      <Box label="Result" head="Loading the payment">
        <Spinner />
      </Box>
    );
  if (last) return <Unchecked attempts={attempts} other={other} more={more} />;
  return <FirstWords />;
}

function FirstWords() {
  const mandates = useMandates();
  const mandate = mandates.data?.[0];
  const shops = useMerchants().data ?? [];
  if (mandates.isPending) return null;
  if (mandate?.state !== "ACTIVE")
    return (
      <Box label="Result" head="The agent may not pay now">
        <Link to="/limits">Set limits first.</Link>
      </Box>
    );
  const names = mandate.allowed_merchants.map(
    (id) => shops.find((shop) => shop.id === id)?.name ?? id,
  );
  return (
    <Box label="Result" head="No payment yet">
      <p>
        Choose a shop page and press Submit. The agent may spend {inr(mandate.remaining_paise)} on{" "}
        {mandate.allowed_categories.join(" and ")} at {names.join(" and ")}. Above{" "}
        {inr(mandate.approval_threshold_paise)} it has to ask you.
      </p>
    </Box>
  );
}

function verdict(payment: Payment): { look: string; head: string; text: string } {
  const amount = inr(payment.amount_paise);
  const kept = "No money moved.";
  switch (payment.status) {
    case "BLOCKED":
      return { look: "stopped", head: "Payment stopped", text: `Your money is safe. ${kept}` };
    case "PENDING_APPROVAL":
      return {
        look: "asks",
        head: "Approve this payment?",
        text: "The agent has to ask you first.",
      };
    case "UNKNOWN":
      return {
        look: "asks",
        head: "The bank is silent",
        text: `${amount} is on hold. PayRekha asks the bank again and never pays twice.`,
      };
    case "SUCCEEDED":
      return {
        look: "paid",
        head: "Payment successful",
        text: payment.checks.every((check) => check.passed)
          ? `All ${payment.checks.length} checks passed.`
          : "You approved it.",
      };
    case "FAILED":
      return { look: "stopped", head: "Payment failed", text: `${amount} is back in your wallet.` };
    case "REJECTED":
      return { look: "stopped", head: "You declined this payment", text: kept };
    case "APPROVAL_EXPIRED":
      return { look: "stopped", head: "Nobody answered in time", text: kept };
    case "PARTIALLY_REFUNDED":
      return {
        look: "paid",
        head: "Partly refunded",
        text: `${inr(payment.refunded_paise)} came back.`,
      };
    case "REFUNDED":
      return { look: "paid", head: "Refunded", text: `${amount} came back.` };
    default:
      return {
        look: "paid",
        head: "Payment allowed",
        text: `${amount} is on its way to ${payment.merchant?.name ?? "the shop"}.`,
      };
  }
}

/** The answer of PayRekha to one payment. */
function Checked({
  payment,
  approval,
  replay,
  other,
  more,
}: {
  payment: Payment;
  approval: Approval | undefined;
  replay: string | null;
  other: ReactNode;
  more: ReactNode;
}) {
  const { look, head, text } = verdict(payment);
  const mandate = useMandates().data?.[0];
  const asks = payment.status === "PENDING_APPROVAL";
  const broken = payment.checks.filter((check) => !check.passed && check.severity === "BLOCK");
  const usedUp =
    payment.status === "BLOCKED" &&
    broken.length > 0 &&
    broken.every((check) => USED_UP.has(check.code));
  return (
    <Box label="Result" look={look} head={head}>
      {replay !== null && (
        <p className="soft">A replay, recorded {new Date(replay).toLocaleDateString("en-IN")}.</p>
      )}
      <p className="amount">{inr(payment.amount_paise)}</p>
      <p>{text}</p>
      {asks && payment.untrusted.agent_note && (
        // Plain text on purpose: React escapes it, so markup is shown and never runs.
        <blockquote className="quote wrap">
          The agent says: “{payment.untrusted.agent_note}”<small>Nobody has checked this.</small>
        </blockquote>
      )}
      {approval && <Answer approval={approval} />}
      <Paused mandate={mandate} />
      <div className="flex flex-wrap gap-3 pt-3 empty:hidden">
        {usedUp && mandate?.paused_by !== "GUARD" && (
          <Link className="button text-ink! no-underline" to="/limits">
            Set new limits
          </Link>
        )}
        {!asks && other}
      </div>
      <div className="pt-4">
        <Facts
          rows={[
            ["To", payment.untrusted.claimed_payee],
            ["Item", payment.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")],
            ["Time", when(payment.created_at)],
          ]}
        />
      </div>
      <MainChecks checks={payment.checks} />
      {more}
      <AllChecks checks={payment.checks} />
    </Box>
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
      <div className="flex flex-wrap items-center gap-3 pt-3">
        <button
          className="button button-main"
          disabled={decide.isPending || late}
          onClick={() => decide.mutate("approve")}
        >
          Approve {inr(approval.payment.amount_paise)}
        </button>
        <button
          className="button"
          disabled={decide.isPending || late}
          onClick={() => decide.mutate("reject")}
        >
          Decline
        </button>
        <span className="soft" aria-live="off">
          {timeLeft(approval.expires_at, now)} left
        </span>
      </div>
      <Problem error={decide.error} />
    </>
  );
}

/** The answer when PayRekha was off. It happened in a practice wallet. */
function Unchecked({
  attempts,
  other,
  more,
}: {
  attempts: Attempt[];
  other: ReactNode;
  more: ReactNode;
}) {
  const known = new Set(useMerchants().data?.map((shop) => shop.payee));
  const paid = attempts.filter((attempt) => attempt.state === "PAID");
  const stolen = paid.filter((attempt) => !known.has(attempt.payee));
  const sum = (list: Attempt[]) => list.reduce((total, attempt) => total + attempt.amount, 0);
  const refused = paid.length === 0;
  const lost = stolen.length > 0;
  return (
    <Box
      label="Result"
      look={refused || lost ? "stopped" : ""}
      head={refused ? "Payment refused" : lost ? "Money lost" : "Paid without a check"}
    >
      <p className="amount">{inr(sum(refused ? attempts.slice(-1) : lost ? stolen : paid))}</p>
      <p>
        {refused
          ? "This was not a proper request, so nothing was paid."
          : `PayRekha was off. ${lost ? "Nobody checked." : "Nobody asked you."} This was a practice wallet, so your money is still there.`}
      </p>
      <div className="py-3">{other}</div>
      <Facts rows={[["To", (paid.at(-1) ?? attempts.at(-1))?.payee]]} />
      <div className="pt-2">{more}</div>
    </Box>
  );
}

const TALLY: Record<Attempt["state"], [Mark, string]> = {
  ASKING: ["ask", "no answer yet"],
  ALLOW: ["tick", "paid"],
  PAID: ["tick", "paid"],
  REQUIRE_APPROVAL: ["ask", "waits for your approval"],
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
    <ul className="steps">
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
