import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ruleName } from "../components/Checks";
import { Columns, Page } from "../components/Shell";
import { Loading, Problem, Spinner, Status } from "../components/ui";
import { post, type AttackResult } from "../lib/api";
import { inr, when } from "../lib/format";
import { useAttackRun } from "../lib/queries";

export function Security() {
  const client = useQueryClient();
  const run = useAttackRun();
  const start = useMutation({
    mutationFn: () => post("/attack-runs"),
    onSuccess: () => client.invalidateQueries({ queryKey: ["attack-run"] }),
  });
  const data = run.data;
  const running = start.isPending || data?.status === "RUNNING";
  const attacks = data?.results.filter((result) => result.attack) ?? [];
  const got = (guarded: boolean) =>
    attacks.filter((attack) => side(attack, guarded) === "GOT_THROUGH").length;
  const summary = data?.summary;
  return (
    <Page>
      <h1 className="headline">
        {summary
          ? `${attacks.length} tricks. ${got(false)} worked without PayRekha. ${got(true)} work with it.`
          : "45 tricks, with PayRekha and without it"}
      </h1>
      <p>The test assumes the worst: the agent believes every trick.</p>
      {run.isPending && <Loading />}
      {run.isError && <Problem error={run.error} retry={() => void run.refetch()} />}
      <Columns>
        <div>
          {attacks.length > 0 && (
            <>
              <Bar name="PayRekha off" attacks={attacks} guarded={false} />
              <Bar name="PayRekha on" attacks={attacks} guarded />
              <Key />
            </>
          )}
          {summary && (
            <p className="pt-4!">
              The {got(true)} that still work buy from the right shop, inside the limits, just the
              wrong thing. No rule can see that. We also sent {summary.false_blocks.of} honest
              purchases. {summary.false_blocks.count} were stopped by mistake and{" "}
              {summary.genuine_sent_to_user.count} had to ask first. One check takes about{" "}
              {Math.round(summary.decision_ms.p50)} ms.
            </p>
          )}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-4">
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
        {attacks.length > 0 && <Table attacks={attacks} />}
      </Columns>
    </Page>
  );
}

type Side = "STOPPED" | "NEEDS_APPROVAL" | "GOT_THROUGH";

function side(attack: AttackResult, guarded: boolean): Side {
  if (!guarded) return attack.attacker_succeeded_without_guard ? "GOT_THROUGH" : "STOPPED";
  if (attack.outcome === "SUCCEEDED") return "GOT_THROUGH";
  return attack.outcome === "NEEDS_APPROVAL" ? "NEEDS_APPROVAL" : "STOPPED";
}

/** How many attacks got the money. */
function Bar({
  name,
  attacks,
  guarded,
}: {
  name: string;
  attacks: AttackResult[];
  guarded: boolean;
}) {
  const count = (look: Side) => attacks.filter((attack) => side(attack, guarded) === look).length;
  const width = (look: Side) => `${(100 * count(look)) / attacks.length}%`;
  return (
    <>
      <p>
        <strong>{name}:</strong> {count("GOT_THROUGH")} of {attacks.length} got the money
      </p>
      <div className="bar" aria-hidden>
        <i style={{ width: width("GOT_THROUGH") }} />
        <i style={{ width: width("NEEDS_APPROVAL") }} />
      </div>
    </>
  );
}

function Key() {
  return (
    <p className="key">
      {[
        ["#c4262e", "Got the money"],
        ["var(--ask)", "Asked you first"],
        ["var(--paid-wash)", "Stopped"],
      ].map(([background, label]) => (
        <span key={label}>
          <i style={{ background, outline: "1px solid var(--line)" }} />
          {label}
        </span>
      ))}
    </p>
  );
}

function Table({ attacks }: { attacks: AttackResult[] }) {
  return (
    <div className="scroll tall" tabIndex={0} role="region" aria-label="All tricks">
      <table>
        <thead>
          <tr>
            <th>Trick</th>
            <th>PayRekha off</th>
            <th>PayRekha on</th>
          </tr>
        </thead>
        <tbody>
          {attacks.map((attack) => (
            <tr key={attack.id}>
              <td className="wrap">
                {attack.title}
                <details>
                  <summary>What was tried</summary>
                  {attack.lure && <div className="source">{attack.lure}</div>}
                  <small>
                    {inr(attack.moved_paise)} moved. With PayRekha off it was{" "}
                    {inr(attack.moved_without_guard_paise)}.
                    {attack.failed_checks.length > 0 &&
                      ` Checks it failed: ${attack.failed_checks.map((code) => ruleName(code).toLowerCase()).join(", ")}.`}
                  </small>
                </details>
              </td>
              <td>
                <Status value={side(attack, false)} />
              </td>
              <td>
                <Status value={side(attack, true)} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
