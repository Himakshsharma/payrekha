// k6 run -e API_URL=http://localhost:8000 loadtest/k6.js
// Mix: 80% new payments, 10% exact retries, 10% old orders with a new key.
import http from "k6/http";
import { check } from "k6";
import { Counter } from "k6/metrics";
import { SharedArray } from "k6/data";
import exec from "k6/execution";

const agents = new SharedArray("agents", () => JSON.parse(open("./data.json")));
const ORDERS = agents[0].bodies.length;
const TOTAL = agents.length * ORDERS;
const url = `${__ENV.API_URL || "http://localhost:8000"}/v1/agent/payments`;
const decisions = new Counter("decisions");

export const options = {
  scenarios: {
    payments: {
      executor: "shared-iterations",
      vus: Number(__ENV.VUS || 20),
      iterations: TOTAL,
      maxDuration: "10m",
    },
  },
  thresholds: { checks: ["rate==1"] },
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
};

function send(agent, body, key) {
  return http.post(url, JSON.stringify(body), {
    headers: {
      Authorization: `Bearer ${agent.key}`,
      "Idempotency-Key": key,
      "Content-Type": "application/json",
    },
  });
}

export default function () {
  const n = exec.scenario.iterationInTest;
  const agent = agents[n % agents.length];
  const body = agent.bodies[Math.floor(n / agents.length)];
  const key = `load-${body.order.order_id}`;
  const first = send(agent, body, key);
  check(first, { "answered with 200": (r) => r.status === 200 });
  if (first.status !== 200) return;
  decisions.add(1, { decision: first.json("decision") });

  if (n % 8 === 0) {
    const retry = send(agent, body, key);
    check(retry, {
      "a retry returns the same payment": (r) =>
        r.status === 200 && r.json("payment_id") === first.json("payment_id"),
    });
  } else if (n % 8 === 1) {
    const again = send(agent, body, `${key}-new`);
    check(again, {
      "a used order is blocked": (r) => r.status === 200 && r.json("decision") === "BLOCK",
    });
  }
}
