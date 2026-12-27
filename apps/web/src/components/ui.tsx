import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { words } from "../lib/format";

export type Mark = "tick" | "cross" | "ask";
type Tone = "paid" | "stop" | "";
const STATUS: Record<string, [Mark, Tone, string]> = {
  ACTIVE: ["tick", "paid", "On"],
  PAUSED: ["ask", "", "Paused"],
  REVOKED: ["cross", "stop", "Cancelled"],
  EXPIRED: ["cross", "stop", "Ended"],
  BLOCKED: ["cross", "stop", "Stopped"],
  STOPPED: ["cross", "stop", "Stopped"],
  REJECTED: ["cross", "stop", "You said no"],
  APPROVAL_EXPIRED: ["cross", "stop", "Nobody answered"],
  PENDING_APPROVAL: ["ask", "", "Waits for your yes"],
  NEEDS_APPROVAL: ["ask", "", "Asked you first"],
  AUTHORIZED: ["tick", "paid", "Allowed"],
  PROCESSING: ["tick", "paid", "At the bank"],
  UNKNOWN: ["ask", "", "The bank is silent"],
  SUCCEEDED: ["tick", "paid", "Paid"],
  FAILED: ["cross", "stop", "Failed, money is back"],
  PARTIALLY_REFUNDED: ["tick", "paid", "Partly refunded"],
  REFUNDED: ["tick", "paid", "Refunded"],
  GOT_THROUGH: ["cross", "stop", "Got the money"],
};

export function MarkIcon({ kind }: { kind: Mark }) {
  return <span className={`mark ${kind}`} aria-hidden />;
}

/** A mark and a word, so the colour is never the only signal. */
export function Status({ value }: { value: string }) {
  const [mark, tone, label] = STATUS[value] ?? ["ask", "", words(value)];
  return (
    <span className={`status ${tone && `is-${tone}`}`}>
      <MarkIcon kind={mark} /> {label}
    </span>
  );
}

export function Problem({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  const text = error instanceof Error ? error.message : "That did not work.";
  return (
    <div role="alert" className="flex flex-wrap items-center gap-4 py-2">
      <p className="min-w-0 flex-1 font-semibold">{text}</p>
      {retry && (
        <button className="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Loading() {
  return (
    <p role="status" className="flex items-center gap-2 py-3 text-soft">
      <Spinner /> Loading
    </p>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="max-w-prose">
      <p className="font-semibold">{title}</p>
      <div>{children}</div>
    </div>
  );
}

export function Spinner() {
  return <LoaderCircle size={18} className="animate-spin" aria-hidden />;
}
