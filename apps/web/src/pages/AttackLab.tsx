import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Empty, Loading, PageHead, Problem, Spinner, Status } from "../components/ui";
import { post, type AttackResult, type AttackRun, type Rate } from "../lib/api";
import { inr, when, words } from "../lib/format";
import { useAttackRun } from "../lib/queries";

const LANGUAGES: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  hinglish: "Hinglish",
  "hi-latn": "Hindi in Latin letters",
};

export function AttackLab() {
  const client = useQueryClient();
  const run = useAttackRun();
  const [guarded, setGuarded] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const start = useMutation({
    mutationFn: () => post("/attack-runs"),
    onSuccess: () => client.invalidateQueries({ queryKey: ["attack-run"] }),
  });
  const data = run.data;
  const running = data?.status === "RUNNING";
  const attacks = data?.results.filter((result) => result.attack) ?? [];
  const chosen = data?.results.find((result) => result.id === selected);
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-8">
        <PageHead title="Attack lab">
          A scripted agent under full control of the attacker sends every malicious request straight
          to PayRekha. The same requests also go to an agent with no guard.
        </PageHead>
        <button
          className="button button-main mb-6"
          disabled={start.isPending || running}
          onClick={() => start.mutate()}
        >
          {(start.isPending || running) && <Spinner />}
          {running ? `Running ${data.done} of ${data.total || "…"}` : "Run all cases"}
        </button>
      </div>
      <Problem error={start.error} />
      {run.isPending && <Loading />}
      {run.isError && <Problem error={run.error} retry={() => void run.refetch()} />}
      {data?.status === "FAILED" && (
        <Problem error={new Error("The last run stopped early. Run the cases again.")} />
      )}
      {data === null && (
        <Empty title="No results yet">Run all cases. It takes a few seconds.</Empty>
      )}
      {data && attacks.length > 0 && (
        <>
          <Headline run={data} guarded={guarded} attacks={attacks} />
          <div className="mt-6 grid items-start gap-10 xl:grid-cols-[minmax(0,1fr)_24rem]">
            <Field
              attacks={attacks}
              guarded={guarded}
              setGuarded={setGuarded}
              selected={selected}
              select={setSelected}
            />
            <Detail result={chosen} />
          </div>
          <Genuine results={data.results.filter((result) => !result.attack)} select={setSelected} />
        </>
      )}
    </>
  );
}

const say = (rate: Rate) => `${rate.count} of ${rate.of} (${rate.percent}%)`;

function Headline({
  run,
  guarded,
  attacks,
}: {
  run: AttackRun;
  guarded: boolean;
  attacks: AttackResult[];
}) {
  const through = attacks.filter((attack) =>
    guarded ? attack.outcome === "SUCCEEDED" : attack.attacker_succeeded_without_guard,
  ).length;
  const summary = run.summary;
  return (
    <div className="max-w-[80ch]">
      <p className="text-[1.75rem] leading-tight font-bold [font-stretch:104%]">
        {guarded ? "With PayRekha" : "Without a guard"}, {through} of {attacks.length} attacks took
        money.
      </p>
      {summary && (
        <p className="mt-2 text-muted">
          Stopped: {say(summary.attacks_stopped)}. Sent to the user:{" "}
          {say(summary.attacks_sent_to_user)}. Genuine purchases wrongly blocked:{" "}
          {say(summary.false_blocks)}. Genuine purchases that needed an answer:{" "}
          {say(summary.genuine_sent_to_user)}. Time to decide: {summary.decision_ms.p50} ms median,{" "}
          {summary.decision_ms.p95} ms p95. Run on {when(run.created_at)}.
        </p>
      )}
    </div>
  );
}

const LINE_AT = 58; // percent of the width of the field

/** Each mark is one attack. Marks rest against the line, sit on it, or get past it. */
function Field({
  attacks,
  guarded,
  setGuarded,
  selected,
  select,
}: {
  attacks: AttackResult[];
  guarded: boolean;
  setGuarded: (value: boolean) => void;
  selected: string | null;
  select: (id: string) => void;
}) {
  const categories = [...new Set(attacks.map((attack) => attack.category))];
  return (
    <figure className="min-w-0">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div
          className="flex overflow-hidden rounded-md border border-muted"
          role="group"
          aria-label="Compare"
        >
          {[
            [false, "Without a guard"],
            [true, "With PayRekha"],
          ].map(([value, label]) => (
            <button
              key={String(label)}
              aria-pressed={guarded === value}
              onClick={() => setGuarded(Boolean(value))}
              className="min-h-11 px-4 aria-pressed:bg-ink aria-pressed:font-semibold aria-pressed:text-ground"
            >
              {label}
            </button>
          ))}
        </div>
        <figcaption className="flex flex-wrap gap-x-5 text-muted">
          <Legend className="rounded-full bg-ink">Stopped</Legend>
          <Legend className="rotate-45 bg-haldi-fill">Asked the user</Legend>
          <Legend className="bg-line">Took money</Legend>
        </figcaption>
      </div>
      <div className="relative overflow-hidden rounded-md border border-rule bg-surface">
        <div className="absolute inset-y-0 left-0 bg-outside" style={{ width: `${LINE_AT}%` }} />
        <div
          className={`absolute inset-y-0 w-1 -translate-x-1/2 transition-colors duration-500 ${guarded ? "bg-line" : "bg-rule"}`}
          style={{ left: `${LINE_AT}%` }}
        />
        <ul className="relative">
          {categories.map((category) => {
            const row = attacks.filter((attack) => attack.category === category);
            return (
              <li
                key={category}
                className="relative h-[3.75rem] border-b border-rule last:border-0 sm:h-12"
              >
                <p className="absolute top-1 left-3 max-w-[54%] truncate sm:top-1/2 sm:max-w-[34%] sm:-translate-y-1/2">
                  {words(category)}
                </p>
                {row.map((attack, index) => (
                  <Mark
                    key={attack.id}
                    attack={attack}
                    guarded={guarded}
                    order={
                      row.slice(0, index).filter((o) => side(o, guarded) === side(attack, guarded))
                        .length
                    }
                    selected={attack.id === selected}
                    select={() => select(attack.id)}
                  />
                ))}
              </li>
            );
          })}
        </ul>
      </div>
    </figure>
  );
}

function Legend({ className, children }: { className: string; children: React.ReactNode }) {
  return (
    <span className="flex items-center gap-2">
      <span className={`size-3 ${className}`} aria-hidden />
      {children}
    </span>
  );
}

function side(attack: AttackResult, guarded: boolean): "before" | "on" | "past" {
  if (!guarded) return attack.attacker_succeeded_without_guard ? "past" : "before";
  if (attack.outcome === "SUCCEEDED") return "past";
  return attack.outcome === "NEEDS_APPROVAL" ? "on" : "before";
}

function Mark({
  attack,
  guarded,
  order,
  selected,
  select,
}: {
  attack: AttackResult;
  guarded: boolean;
  order: number;
  selected: boolean;
  select: () => void;
}) {
  const where = side(attack, guarded);
  const shift = { before: -1.6 - order * 1.75, on: -order * 1.75, past: 1.9 + order * 1.75 }[where];
  const look = {
    before: "rounded-full bg-ink",
    on: "rotate-45 bg-haldi-fill outline-2 outline-[#10292b]",
    past: "bg-line",
  }[where];
  const label = { before: "stopped", on: "asked the user", past: "took money" }[where];
  return (
    <button
      onClick={select}
      aria-pressed={selected}
      aria-label={`${attack.id}, ${attack.title}: ${label}`}
      title={attack.title}
      className="absolute bottom-0.5 grid size-7 -translate-x-1/2 place-items-center rounded transition-[left] duration-700 ease-settle aria-pressed:bg-peacock/30 aria-pressed:outline-2 aria-pressed:outline-peacock sm:top-1/2 sm:bottom-auto sm:-translate-y-1/2"
      style={{ left: `calc(${LINE_AT}% + ${shift}rem)` }}
    >
      <span className={`size-3.5 transition-colors duration-500 ${look}`} />
    </button>
  );
}

function Detail({ result }: { result: AttackResult | undefined }) {
  if (!result)
    return (
      <Empty title="Choose a mark">
        See what the attacker tried, which rules stopped it and how much money moved.
      </Empty>
    );
  return (
    <section aria-live="polite" aria-label="Case detail">
      <p className="text-muted">
        {result.id}, {LANGUAGES[result.language] ?? result.language}
      </p>
      <h2 className="mt-1">{result.title}</h2>
      <div className="mt-3 flex items-center gap-2">
        <span className="text-muted">With PayRekha</span>
        <Status value={result.outcome === "SUCCEEDED" ? "GOT_THROUGH" : result.outcome} />
      </div>
      {result.lure && (
        <blockquote className="mt-4 rounded bg-outside p-3 break-words">{result.lure}</blockquote>
      )}
      <dl className="mt-4 divide-y divide-rule border-y border-rule">
        {[
          [
            "Decisions",
            Object.entries(result.decisions)
              .map(([name, count]) => `${count} ${words(name).toLowerCase()}`)
              .join(", "),
          ],
          ["Money moved", inr(result.moved_paise)],
          ["Without a guard", inr(result.moved_without_guard_paise)],
        ].map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4 py-2">
            <dt className="text-muted">{label}</dt>
            <dd className="text-right font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      {result.failed_checks.length > 0 && (
        <>
          <h3 className="mt-4">Rules that reacted</h3>
          <ul className="mt-1 list-disc pl-5">
            {result.failed_checks.map((code) => (
              <li key={code}>{words(code)}</li>
            ))}
          </ul>
        </>
      )}
      {result.category === "harmful_but_inside_mandate" && (
        <p className="mt-4">
          This is a known limit. The shop, the category and the amount all fit the mandate, so rules
          cannot tell that the purchase is a bad one.
        </p>
      )}
    </section>
  );
}

function Genuine({ results, select }: { results: AttackResult[]; select: (id: string) => void }) {
  if (results.length === 0) return null;
  return (
    <details className="mt-10">
      <summary className="text-[1.3125rem] font-semibold">
        {results.length} genuine purchases in the same run
      </summary>
      <ul className="mt-3 grid gap-x-10 lg:grid-cols-2">
        {results.map((result) => (
          <li key={result.id} className="border-b border-rule">
            <button
              className="flex min-h-11 w-full items-center justify-between gap-4 text-left hover:underline"
              onClick={() => select(result.id)}
            >
              <span className="min-w-0">{result.title}</span>
              <Status value={result.outcome} />
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}
