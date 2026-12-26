import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { words } from "../lib/format";

type Mark = "tick" | "cross" | "ask" | "ring";
const STATUS: Record<string, [Mark, string]> = {
  ACTIVE: ["tick", "valid"],
  PAUSED: ["ask", "paused"],
  REVOKED: ["cross", "cancelled"],
  EXPIRED: ["cross", "over"],
  BLOCKED: ["cross", "blocked"],
  STOPPED: ["cross", "stopped"],
  REJECTED: ["cross", "you said no"],
  APPROVAL_EXPIRED: ["cross", "nobody answered"],
  PENDING_APPROVAL: ["ask", "ask first"],
  NEEDS_APPROVAL: ["ask", "asked first"],
  AUTHORIZED: ["tick", "allowed"],
  PROCESSING: ["tick", "sent to bank"],
  UNKNOWN: ["ask", "bank is silent"],
  SUCCEEDED: ["tick", "paid"],
  ALLOWED: ["tick", "allowed"],
  FAILED: ["cross", "failed, money is back"],
  PARTIALLY_REFUNDED: ["tick", "partly returned"],
  REFUNDED: ["tick", "returned"],
  GOT_THROUGH: ["ring", "got away"],
  FALSE_BLOCK: ["ring", "wrongly blocked"],
};

export function PenMark({ kind }: { kind: Mark }) {
  return <span className={`mark ${kind} align-[-0.3rem]`} aria-hidden />;
}

/** The checker's remark: a pen mark and a word, so the mark is never the only signal. */
export function Status({ value }: { value: string }) {
  const [mark, label] = STATUS[value] ?? ["ask", words(value).toLowerCase()];
  return (
    <span className="nb inline whitespace-nowrap">
      <span className="pen">
        <PenMark kind={mark} /> {label}
      </span>
    </span>
  );
}

export function Problem({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  const text = error instanceof Error ? error.message : "That did not work.";
  return (
    <div role="alert" className="flex flex-wrap items-center gap-4 py-2">
      <p className="min-w-0 flex-1 font-hand text-xl text-red">
        <PenMark kind="cross" /> {text}
      </p>
      {retry && (
        <button className="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Empty ruled lines, waiting to be written on. */
export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" className="nb page" style={{ height: `${rows * 2}rem` }}>
      <span className="sr-only">Loading</span>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="nb max-w-prose">
      <p className="title">{title}</p>
      <div>{children}</div>
    </div>
  );
}

export function Spinner() {
  return <LoaderCircle size={18} className="animate-spin" aria-hidden />;
}

/** Two printed options, one of them chosen. */
export function Choice<T extends string>({
  legend,
  options,
  value,
  change,
  disabled = false,
}: {
  legend: string;
  options: readonly (readonly [T, string])[];
  value: T;
  change: (value: T) => void;
  disabled?: boolean;
}) {
  return (
    <fieldset disabled={disabled}>
      <legend>{legend}</legend>
      <div className="flex min-h-11 items-center gap-5">
        {options.map(([key, label]) => (
          <label key={key} className="flex min-h-11 cursor-pointer items-center gap-2 text-lg">
            <input
              type="radio"
              name={legend}
              className="size-4"
              checked={value === key}
              onChange={() => change(key)}
            />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
