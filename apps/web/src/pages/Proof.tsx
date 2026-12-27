import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ruleName } from "../components/Checks";
import { Page } from "../components/Shell";
import { Loading, MarkIcon, Problem, Spinner, Status } from "../components/ui";
import { post, type AttackResult } from "../lib/api";
import { inr, when } from "../lib/format";
import { useAttackRun } from "../lib/queries";
import { Accounts } from "./Accounts";

export function Proof() {
  const client = useQueryClient();
  const run = useAttackRun();
  const [selected, setSelected] = useState("INJ-01");
  const start = useMutation({
    mutationFn: () => post("/attack-runs"),
    onSuccess: () => client.invalidateQueries({ queryKey: ["attack-run"] }),
  });
  const data = run.data;
  const running = start.isPending || data?.status === "RUNNING";
  const attacks = data?.results.filter((result) => result.attack) ?? [];
  const off = attacks.filter((attack) => side(attack, false) === "gone").length;
  const on = attacks.filter((attack) => side(attack, true) === "gone").length;
  const summary = data?.summary;
  const chosen = attacks.find((attack) => attack.id === selected);
  return (
    <Page>
      <div className="pr">
        <h1 className="headline">
          {summary
            ? `${attacks.length} tricks. ${off} worked without PayRekha. ${on} work with it.`
            : "45 tricks, with PayRekha and without it."}
        </h1>
        <p className="lead">
          The test assumes the worst: the agent believes every trick.
          {summary && " Press a square to see one."}
        </p>
        {run.isPending && <Loading />}
        {run.isError && <Problem error={run.error} retry={() => void run.refetch()} />}
        {attacks.length > 0 && (
          <div className="grid gap-x-14 lg:grid-cols-[7fr_5fr]">
            <div className="min-w-0">
              <Squares
                title="With PayRekha off"
                attacks={attacks}
                guarded={false}
                selected={selected}
                select={setSelected}
              />
              <Squares
                title="With PayRekha on"
                attacks={attacks}
                guarded
                selected={selected}
                select={setSelected}
              />
              <Key />
            </div>
            {chosen && <Detail attack={chosen} />}
          </div>
        )}
        {summary && (
          <p className="max-w-[62ch] pt-5!">
            The {on} that still work buy from the right shop, inside the limits, just the wrong
            thing. No rule can see that. We also sent {summary.false_blocks.of} honest purchases.{" "}
            {summary.false_blocks.count} were stopped by mistake and{" "}
            {summary.genuine_sent_to_user.count} had to ask first. One check takes about{" "}
            {Math.round(summary.decision_ms.p50)} ms.
          </p>
        )}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-5">
          <button className="button" disabled={running} onClick={() => start.mutate()}>
            {running && <Spinner />}
            {data?.status === "RUNNING"
              ? `Trying ${data.done} of ${data.total || "…"}`
              : data
                ? "Run the test again now"
                : "Run the test"}
          </button>
          {data?.status === "DONE" && <p className="soft">Measured {when(data.created_at)}</p>}
        </div>
        <Problem error={start.error} />
        {data?.status === "FAILED" && (
          <Problem error={new Error("The last test stopped midway. Start it again.")} />
        )}
      </div>
      <Accounts />
    </Page>
  );
}

type Side = "stopped" | "asks" | "gone";
const WORDS: Record<Side, string> = {
  stopped: "Stopped",
  asks: "Asked you first",
  gone: "Got the money",
};

function side(attack: AttackResult, guarded: boolean): Side {
  if (!guarded) return attack.attacker_succeeded_without_guard ? "gone" : "stopped";
  if (attack.outcome === "SUCCEEDED") return "gone";
  return attack.outcome === "NEEDS_APPROVAL" ? "asks" : "stopped";
}

function Sign({ of }: { of: Side }) {
  return of === "gone" ? "₹" : <MarkIcon kind={of === "asks" ? "ask" : "cross"} />;
}

/** One square for each attack. */
function Squares({
  title,
  attacks,
  guarded,
  selected,
  select,
}: {
  title: string;
  attacks: AttackResult[];
  guarded: boolean;
  selected: string;
  select: (id: string) => void;
}) {
  const order: Side[] = ["stopped", "asks", "gone"];
  const placed = attacks.toSorted(
    (a, b) => order.indexOf(side(a, guarded)) - order.indexOf(side(b, guarded)),
  );
  const got = attacks.filter((attack) => side(attack, guarded) === "gone").length;
  return (
    <section>
      <h2 className="label pt-5!">
        {title}, {got} of {attacks.length} got the money
      </h2>
      <div className="squares">
        {placed.map((attack) => {
          const look = side(attack, guarded);
          const label = `${attack.title}: ${WORDS[look].toLowerCase()}`;
          return (
            <button
              key={attack.id}
              className={`square ${look}`}
              title={label}
              aria-label={label}
              aria-pressed={attack.id === selected}
              onClick={() => select(attack.id)}
            >
              <Sign of={look} />
            </button>
          );
        })}
      </div>
    </section>
  );
}

function Key() {
  return (
    <div className="key">
      {(["stopped", "asks", "gone"] as const).map((look) => (
        <span key={look}>
          <span className={`square ${look}`} aria-hidden>
            <Sign of={look} />
          </span>
          {WORDS[look]}
        </span>
      ))}
    </div>
  );
}

function Detail({ attack }: { attack: AttackResult }) {
  const status = attack.outcome === "SUCCEEDED" ? "GOT_THROUGH" : attack.outcome;
  return (
    <section aria-label="Chosen trick" aria-live="polite" className="pr pt-5">
      <h2 className="label">{attack.title}</h2>
      {attack.lure && <div className="source">{attack.lure}</div>}
      <p>
        <Status value={status} />
      </p>
      <p>
        {inr(attack.moved_paise)} moved. With PayRekha off it was{" "}
        {inr(attack.moved_without_guard_paise)}.
      </p>
      {attack.failed_checks.length > 0 && (
        <p className="soft">
          Checks it failed:{" "}
          {attack.failed_checks.map((code) => ruleName(code).toLowerCase()).join(", ")}.
        </p>
      )}
    </section>
  );
}
