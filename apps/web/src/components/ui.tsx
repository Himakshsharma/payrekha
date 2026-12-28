import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { words } from "../lib/format";

export type Mark = "tick" | "cross" | "ask";
type Tone = "paid" | "stop" | "";
const STATUS: Record<string, [Tone, string]> = {
  ACTIVE: ["paid", "On"],
  PAUSED: ["", "Paused"],
  REVOKED: ["stop", "Cancelled"],
  EXPIRED: ["stop", "Ended"],
  BLOCKED: ["stop", "Stopped"],
  STOPPED: ["paid", "Stopped"],
  REJECTED: ["stop", "Declined"],
  APPROVAL_EXPIRED: ["stop", "Nobody answered"],
  PENDING_APPROVAL: ["", "Waiting"],
  NEEDS_APPROVAL: ["", "Asked you first"],
  AUTHORIZED: ["paid", "Allowed"],
  PROCESSING: ["paid", "At the bank"],
  UNKNOWN: ["", "The bank is silent"],
  SUCCEEDED: ["paid", "Paid"],
  FAILED: ["stop", "Failed"],
  PARTIALLY_REFUNDED: ["paid", "Partly refunded"],
  REFUNDED: ["paid", "Refunded"],
  REVERSED: ["paid", "Came back"],
  OPENING: ["paid", "Added"],
  GOT_THROUGH: ["stop", "Got the money"],
};

export function MarkIcon({ kind }: { kind: Mark }) {
  return <span className={`mark ${kind}`} aria-hidden />;
}

/** A word in its own colour, so the colour is never the only signal. */
export function Status({ value }: { value: string }) {
  const [tone, label] = STATUS[value] ?? ["", words(value)];
  return <span className={`status ${tone && `is-${tone}`}`}>{label}</span>;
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
