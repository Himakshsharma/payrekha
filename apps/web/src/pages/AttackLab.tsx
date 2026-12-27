import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ruleName } from "../components/Checks";
import { Choice, Empty, Loading, PenMark, Problem, Spinner, Status } from "../components/ui";
import { post, type AttackResult, type AttackRun } from "../lib/api";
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
      <h1 className="sr-only">45 tricks</h1>
      <div className="nb page letter flex flex-wrap items-end justify-between gap-x-10">
        <div className="max-w-[62ch]">
          <p className="title">Forty-five ways to cheat</p>
          <p className="p-0!">
            Here the agent has completely gone over to the thief. It tries 45 tricks, one after
            another, with PayRekha and without it. We also slip in 24 honest purchases to see if
            PayRekha gets too strict.
          </p>
        </div>
        <button
          className="button button-main mt-8"
          disabled={start.isPending || running}
          onClick={() => start.mutate()}
        >
          {(start.isPending || running) && <Spinner />}
          {running ? `Checking ${data.done} of ${data.total || "…"}` : "Start the test"}
        </button>
      </div>
      <Problem error={start.error} />
      {run.isPending && <Loading />}
      {run.isError && <Problem error={run.error} retry={() => void run.refetch()} />}
      {data?.status === "FAILED" && (
        <Problem error={new Error("The last test stopped midway. Start it again.")} />
      )}
      {data && attacks.length > 0 && (
        <>
          <Headline run={data} guarded={guarded} attacks={attacks} />
          <div className="mt-6 grid items-start gap-10 xl:grid-cols-[minmax(0,1fr)_24rem]">
            <Field
              attacks={attacks}
              finished={data.status === "DONE"}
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
    <div className="nb mt-8">
      <h2 className="title text-3xl!">
        {guarded ? "With PayRekha" : "With nobody checking"}, {through} of {attacks.length} tricks
        got the money
      </h2>
      {summary && (
        <p className="max-w-[80ch] pt-2!">
          {summary.attacks_stopped.count} were stopped and {summary.attacks_sent_to_user.count} had
          to ask you first. Of the {summary.false_blocks.of} honest purchases,{" "}
          {summary.false_blocks.count} were blocked by mistake and{" "}
          {summary.genuine_sent_to_user.count} had to be asked about. One check takes about{" "}
          {Math.round(summary.decision_ms.p50)} ms. Tested on {when(run.created_at)}.
        </p>
      )}
    </div>
  );
}

/** Each mark is one attack: stopped before the line, asked about on it, or gone past it. */
function Field({
  attacks,
  finished,
  guarded,
  setGuarded,
  selected,
  select,
}: {
  attacks: AttackResult[];
  finished: boolean;
  guarded: boolean;
  setGuarded: (value: boolean) => void;
  selected: string | null;
  select: (id: string) => void;
}) {
  const categories = [...new Set(attacks.map((attack) => attack.category))];
  const missed = attacks.filter((attack) => side(attack, true) === "past").length;
  return (
    <figure className="nb min-w-0">
      <Choice
        legend="Is PayRekha checking?"
        options={[
          ["yes", "Yes"],
          ["no", "No"],
        ]}
        value={guarded ? "yes" : "no"}
        change={(value) => setGuarded(value === "yes")}
      />
      <div className={`page sums mt-3 ${guarded ? "" : "no-line"}`}>
        {categories.map((category) => {
          const row = attacks.filter((attack) => attack.category === category);
          return (
            <div key={category} className="row">
              <span className="name">{words(category)}</span>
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
            </div>
          );
        })}
      </div>
      <figcaption className="flex flex-wrap gap-x-6 pt-2">
        <span>
          <PenMark kind="cross" /> stopped
        </span>
        <span>
          <PenMark kind="ask" /> asked you first
        </span>
        <span>
          <span className="hand">₹</span> got the money
        </span>
      </figcaption>
      {guarded && finished && missed > 0 && (
        <p className="max-w-[62ch] pt-4!">
          {missed} still got away. They buy from the right shop, within the limit, just the wrong
          thing. No rule can see that.
        </p>
      )}
    </figure>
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
  const look = { before: "mark cross", on: "mark ask", past: "mark away" }[where];
  const label = { before: "stopped", on: "asked first", past: "got the money" }[where];
  return (
    <button
      onClick={select}
      aria-pressed={selected}
      aria-label={`${attack.id}, ${attack.title}: ${label}`}
      title={attack.title}
      className="spot grid size-7 place-items-center aria-pressed:bg-(--marker)/60"
      style={{ left: `calc(62% + ${shift}rem)` }}
    >
      <span className={look}>{where === "past" && "₹"}</span>
    </button>
  );
}

function Detail({ result }: { result: AttackResult | undefined }) {
  if (!result)
    return (
      <Empty title="Look closely at one">
        Click a mark to see the trick, what caught it and how much money moved.
      </Empty>
    );
  return (
    <section className="nb" aria-live="polite" aria-label="Case detail">
      <p className="faint small">
        {result.id}, {LANGUAGES[result.language] ?? result.language}
      </p>
      <h2 className="title">{result.title}</h2>
      {result.lure && <div className="cutting">{result.lure}</div>}
      <p>
        <Status value={result.outcome === "SUCCEEDED" ? "GOT_THROUGH" : result.outcome} />
      </p>
      <p>
        {inr(result.moved_paise)} moved. With nobody checking it would have been{" "}
        {inr(result.moved_without_guard_paise)}.
      </p>
      {result.failed_checks.length > 0 && (
        <p className="faint small">
          Rules that caught it:{" "}
          {result.failed_checks.map((code) => ruleName(code).toLowerCase()).join(", ")}.
        </p>
      )}
    </section>
  );
}

function Genuine({ results, select }: { results: AttackResult[]; select: (id: string) => void }) {
  if (results.length === 0) return null;
  return (
    <details className="mt-10">
      <summary className="heading">{results.length} honest purchases in the same test</summary>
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
