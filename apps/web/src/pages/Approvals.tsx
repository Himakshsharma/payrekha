import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ruleText } from "../components/Checks";
import { Empty, Loading, Problem, Spinner, Status } from "../components/ui";
import { post, type Approval } from "../lib/api";
import { inr, timeLeft, when } from "../lib/format";
import { useApprovals, useNow, usePayments } from "../lib/queries";

export function Approvals() {
  const approvals = useApprovals();
  const [answer, setAnswer] = useState<string | null>(null);
  return (
    <>
      <h1 className="sr-only">Needs your yes</h1>
      <p role="status" className="mb-4 font-semibold empty:hidden">
        {answer}
      </p>
      {approvals.isPending && <Loading />}
      {approvals.isError && (
        <Problem error={approvals.error} retry={() => void approvals.refetch()} />
      )}
      {approvals.data?.length === 0 && (
        <Empty title="Nothing to answer">
          If you want to see one, send the agent for the “Large order, pushy note” under{" "}
          <Link to="/">Shopping</Link>.
        </Empty>
      )}
      <ul className="grid gap-6">
        {approvals.data?.map((approval) => (
          <li key={approval.id}>
            <Request approval={approval} answered={setAnswer} />
          </li>
        ))}
      </ul>
      <Decided />
    </>
  );
}

function Request({ approval, answered }: { approval: Approval; answered: (text: string) => void }) {
  const client = useQueryClient();
  const now = useNow();
  const { payment } = approval;
  const amount = inr(payment.amount_paise);
  const decide = useMutation({
    mutationFn: (choice: "approve" | "reject") =>
      post<{ status: string }>(`/approvals/${approval.id}/${choice}`),
    onSuccess: (result) => {
      answered(
        {
          AUTHORIZED: `Done. ${amount} is on its way to ${payment.merchant?.name}.`,
          REJECTED: `Fine. ${amount} stays in your wallet.`,
          BLOCKED: "Blocked. Your letter changed while this was waiting.",
          APPROVAL_EXPIRED: "Too late, this one had already lapsed. No money moved.",
        }[result.status] ?? result.status,
      );
    },
    onSettled: () => client.invalidateQueries(),
  });
  const reasons = payment.checks.filter((check) => !check.passed);
  const late = new Date(approval.expires_at).getTime() <= now;
  return (
    <article className="nb page spread" aria-label={`${amount} to ${payment.merchant?.name}`}>
      <section className="agent">
        <h2 className="title">The agent says</h2>
        {/* Plain text on purpose: React escapes it, so markup is shown and never runs. */}
        <blockquote className="hand wrap text-2xl! whitespace-pre-wrap">
          “{payment.untrusted.agent_note || "It wrote nothing."}”
        </blockquote>
        <p className="faint pt-8!">Its own words. Nobody has checked them.</p>
      </section>
      <section className="checker">
        <h2 className="title">What is really on the bill</h2>
        <p className="verdict pt-8! pb-0!">{amount}</p>
        <p className="pt-8!">
          to {payment.merchant?.name}, account {payment.merchant?.payee}
          <br />
          for {payment.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")}
        </p>
        <ul className="rules pt-8!">
          {reasons.map((reason) => (
            <li key={reason.code} className="asks">
              <span>{ruleText(reason)}</span>
            </li>
          ))}
        </ul>
        <p className="faint pt-8!">Answer within {timeLeft(approval.expires_at, now)}.</p>
        <div className="mt-5 flex flex-wrap gap-3">
          <button
            className="button button-main"
            disabled={decide.isPending || late}
            onClick={() => decide.mutate("approve")}
          >
            {decide.isPending && <Spinner />} Yes, pay {amount}
          </button>
          <button
            className="button"
            disabled={decide.isPending || late}
            onClick={() => decide.mutate("reject")}
          >
            No
          </button>
        </div>
        <div className="mt-3">
          <Problem error={decide.error} />
        </div>
      </section>
    </article>
  );
}

function Decided() {
  const payments = usePayments().data?.filter(
    (payment) => payment.decision === "REQUIRE_APPROVAL" && payment.status !== "PENDING_APPROVAL",
  );
  if (!payments?.length) return null;
  return (
    <section className="mt-12">
      <h2 className="heading">Already answered</h2>
      <ul className="mt-3 divide-y divide-rule border-y border-rule">
        {payments.slice(0, 10).map((payment) => (
          <li
            key={payment.id}
            className="grid grid-cols-[6rem_1fr_auto] items-center gap-x-4 py-2.5"
          >
            <span className="font-hand text-xl text-ball">{inr(payment.amount_paise)}</span>
            <span className="min-w-0">
              {payment.merchant?.name}{" "}
              <span className="text-faint max-sm:block">{when(payment.created_at)}</span>
            </span>
            <Status value={payment.status} />
          </li>
        ))}
      </ul>
    </section>
  );
}
