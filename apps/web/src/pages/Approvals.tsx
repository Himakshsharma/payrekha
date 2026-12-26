import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Empty, Loading, PageHead, Problem, Spinner, Status } from "../components/ui";
import { post, type Approval } from "../lib/api";
import { inr, timeLeft, when } from "../lib/format";
import { useApprovals, useNow, usePayments } from "../lib/queries";

export function Approvals() {
  const approvals = useApprovals();
  const [answer, setAnswer] = useState<string | null>(null);
  return (
    <>
      <PageHead title="Approvals">
        Payments that fit your mandate but need your answer. Every rule runs again when you approve.
      </PageHead>
      <p role="status" className="mb-4 font-semibold empty:hidden">
        {answer}
      </p>
      {approvals.isPending && <Loading />}
      {approvals.isError && (
        <Problem error={approvals.error} retry={() => void approvals.refetch()} />
      )}
      {approvals.data?.length === 0 && (
        <Empty title="Nothing is waiting for you">
          To see one, run “Large order, pushy note” in the{" "}
          <Link to="/" className="font-semibold underline">
            live demo
          </Link>
          .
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
          AUTHORIZED: `Approved. ${amount} is on its way to ${payment.merchant?.name}.`,
          REJECTED: `Rejected. ${amount} stays in your wallet.`,
          BLOCKED: "Blocked. The mandate or the order changed while this was waiting.",
          APPROVAL_EXPIRED: "Too late. This request had already expired. No money moved.",
        }[result.status] ?? result.status,
      );
    },
    onSettled: () => client.invalidateQueries(),
  });
  const reasons = payment.checks.filter((check) => !check.passed);
  const late = new Date(approval.expires_at).getTime() <= now;
  return (
    <article
      className="sides overflow-hidden rounded-md border border-rule"
      aria-label={`${amount} to ${payment.merchant?.name}`}
    >
      <div className="outside min-w-0 p-5">
        <h3>What the agent says</h3>
        <p className="text-muted">Not verified. It may be trying to persuade you.</p>
        {/* Plain text on purpose: React escapes it, so markup is shown and never runs. */}
        <blockquote className="mt-3 text-lg break-words whitespace-pre-wrap">
          {payment.untrusted.agent_note || "The agent added no note."}
        </blockquote>
      </div>
      <div className="min-w-0 bg-surface p-5">
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <div>
            <h3>What PayRekha verified</h3>
            <p className="mt-2 text-xl">
              <span className="amount block text-[2.75rem] leading-none">{amount}</span>
              to <span className="font-bold">{payment.merchant?.name}</span>{" "}
              <span className="text-muted">({payment.merchant?.payee})</span>
            </p>
          </div>
          <p className="text-right">
            <span className="block text-muted">Expires in</span>
            <span className="amount text-2xl">{timeLeft(approval.expires_at, now)}</span>
          </p>
        </div>
        <ul className="mt-3">
          {payment.items.map((item) => (
            <li key={item.sku}>
              {item.quantity} × {item.name} <span className="text-muted">{item.category}</span>
            </li>
          ))}
        </ul>
        <h4 className="mt-4 font-semibold">Why you are asked</h4>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          {reasons.map((reason) => (
            <li key={reason.code}>
              {reason.message}{" "}
              <span className="text-muted">
                This one: {reason.actual}. Limit: {reason.allowed}.
              </span>
            </li>
          ))}
          {reasons.some((reason) => reason.code === "RISK_HIGH") &&
            payment.risk_reasons.map((reason) => <li key={reason}>{reason}</li>)}
        </ul>
        <div className="mt-5 flex flex-wrap gap-3">
          <button
            className="button button-main"
            disabled={decide.isPending || late}
            onClick={() => decide.mutate("approve")}
          >
            {decide.isPending && <Spinner />} Approve {amount}
          </button>
          <button
            className="button"
            disabled={decide.isPending || late}
            onClick={() => decide.mutate("reject")}
          >
            Reject
          </button>
        </div>
        <div className="mt-3">
          <Problem error={decide.error} />
        </div>
      </div>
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
      <h2>Already answered</h2>
      <ul className="mt-3 divide-y divide-rule border-y border-rule">
        {payments.slice(0, 10).map((payment) => (
          <li
            key={payment.id}
            className="grid grid-cols-[6rem_1fr_auto] items-center gap-x-4 py-2.5"
          >
            <span className="amount text-lg">{inr(payment.amount_paise)}</span>
            <span className="min-w-0">
              {payment.merchant?.name}{" "}
              <span className="text-muted max-sm:block">{when(payment.created_at)}</span>
            </span>
            <Status value={payment.status} />
          </li>
        ))}
      </ul>
    </section>
  );
}
