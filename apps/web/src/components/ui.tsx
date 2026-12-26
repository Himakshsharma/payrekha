import {
  Check as Tick,
  CircleHelp,
  Clock,
  LoaderCircle,
  RotateCcw,
  ShieldBan,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { ApiError } from "../lib/api";
import { words } from "../lib/format";

type Tone = "good" | "ask" | "stop" | "bad" | "quiet";
const TONES: Record<Tone, string> = {
  good: "bg-peacock text-on-peacock",
  ask: "bg-haldi-fill text-[#10292b]",
  stop: "bg-ink text-ground",
  bad: "bg-line text-white dark:text-[#10292b]",
  quiet: "border border-muted text-ink",
};
const STATUS: Record<string, [Tone, LucideIcon, string]> = {
  ACTIVE: ["good", Tick, "Active"],
  PAUSED: ["ask", Clock, "Paused"],
  REVOKED: ["stop", ShieldBan, "Revoked"],
  EXPIRED: ["stop", Clock, "Expired"],
  BLOCKED: ["stop", ShieldBan, "Blocked"],
  STOPPED: ["stop", ShieldBan, "Stopped"],
  REJECTED: ["stop", ShieldBan, "Rejected"],
  APPROVAL_EXPIRED: ["stop", Clock, "Approval expired"],
  PENDING_APPROVAL: ["ask", CircleHelp, "Needs you"],
  NEEDS_APPROVAL: ["ask", CircleHelp, "Asked the user"],
  AUTHORIZED: ["good", LoaderCircle, "Authorized"],
  PROCESSING: ["good", LoaderCircle, "Sent to bank"],
  UNKNOWN: ["ask", CircleHelp, "Bank has not answered"],
  SUCCEEDED: ["good", Tick, "Paid"],
  ALLOWED: ["good", Tick, "Allowed"],
  FAILED: ["quiet", TriangleAlert, "Failed, money returned"],
  PARTIALLY_REFUNDED: ["quiet", RotateCcw, "Partly refunded"],
  REFUNDED: ["quiet", RotateCcw, "Refunded"],
  GOT_THROUGH: ["bad", TriangleAlert, "Got through"],
  FALSE_BLOCK: ["bad", TriangleAlert, "Wrongly blocked"],
};

/** Status always has an icon and a word, so colour is never the only signal. */
export function Status({ value }: { value: string }) {
  const [tone, Icon, label] = STATUS[value] ?? ["quiet", CircleHelp, words(value)];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[0.9375rem] font-semibold whitespace-nowrap ${TONES[tone]}`}
    >
      <Icon size={15} strokeWidth={2.5} aria-hidden />
      {label}
    </span>
  );
}

export function Problem({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  const text =
    error instanceof ApiError || error instanceof Error ? error.message : "That did not work.";
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-md border border-line p-3"
    >
      <TriangleAlert size={20} className="shrink-0 text-line" aria-hidden />
      <p className="min-w-0 flex-1">{text}</p>
      {retry && (
        <button className="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" className="grid gap-3 py-2">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, index) => (
        <div
          key={index}
          className="h-6 animate-pulse rounded bg-rule/60"
          style={{ width: `${92 - index * 13}%` }}
        />
      ))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="max-w-prose py-6">
      <h3>{title}</h3>
      <div className="mt-1 text-muted">{children}</div>
    </div>
  );
}

export function PageHead({ title, children }: { title: string; children: ReactNode }) {
  return (
    <header className="mb-6 max-w-[68ch]">
      <h1>{title}</h1>
      <p className="mt-1.5 text-muted">{children}</p>
    </header>
  );
}

export function Spinner() {
  return <LoaderCircle size={18} className="animate-spin" aria-hidden />;
}
