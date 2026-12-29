export type Outcome = "ALLOW" | "REQUIRE_APPROVAL" | "BLOCK";

export interface User {
  email: string;
  is_operator: boolean;
  csrf_token: string;
}
export interface Merchant {
  id: string;
  name: string;
  payee: string;
  categories: string[];
}
export interface Limits {
  purpose: string;
  total_limit_paise: number;
  per_payment_limit_paise: number;
  approval_threshold_paise: number;
  allowed_merchants: string[];
  allowed_categories: string[];
  max_payments_per_hour: number;
  expires_at: string;
  shopping_list: string[];
}
export interface Mandate extends Limits {
  id: string;
  agent_id: string;
  version: number;
  state: "ACTIVE" | "PAUSED" | "REVOKED" | "EXPIRED" | "NOT_YET_VALID";
  valid_from: string;
  reserved_paise: number;
  captured_paise: number;
  remaining_paise: number;
  paused_by: "OWNER" | "GUARD" | null;
  created_at: string;
}
export interface Check {
  code: string;
  passed: boolean;
  severity: Outcome;
  message: string;
  actual: string;
  allowed: string;
}
export interface Payment {
  id: string;
  mandate_id: string;
  order_id: string;
  status: string;
  decision: Outcome;
  amount_paise: number;
  signed_total_paise: number;
  merchant: { id: string; name: string; payee: string } | null;
  items: { sku: string; name: string; category: string; quantity: number }[];
  checks: Check[];
  risk_score: number | null;
  risk_reasons: string[];
  failure_reason: string | null;
  refunded_paise: number;
  refund_pending_paise: number;
  untrusted: { agent_note: string; claimed_payee: string; claimed_merchant_id: string };
  created_at: string;
  timeline?: { seq: number; type: string; at: string }[];
  ledger_entries?: string[];
}
export interface Approval {
  id: string;
  expires_at: string;
  payment: Payment;
}
export interface Rate {
  count: number;
  of: number;
  percent: number;
}
export interface AttackResult {
  id: string;
  title: string;
  category: string;
  language: string;
  lure: string;
  attack: boolean;
  outcome: "STOPPED" | "NEEDS_APPROVAL" | "SUCCEEDED" | "ALLOWED" | "FALSE_BLOCK";
  decisions: Partial<Record<Outcome, number>>;
  failed_checks: string[];
  moved_paise: number;
  moved_without_guard_paise: number;
  attacker_succeeded_without_guard: boolean;
}
export interface AttackRun {
  id: string;
  status: "RUNNING" | "DONE" | "FAILED";
  done: number;
  total: number;
  created_at: string;
  results: AttackResult[];
  summary: {
    attack_success_without_guard: Rate;
    attack_success_with_guard: Rate;
    attacks_stopped: Rate;
    attacks_sent_to_user: Rate;
    false_blocks: Rate;
    genuine_sent_to_user: Rate;
    decision_ms: { p50: number; p95: number; samples: number };
  } | null;
}
export interface LedgerEntry {
  id: number;
  kind: string;
  memo: string;
  payment_id: string | null;
  created_at: string;
  lines: { account: string; side: "DEBIT" | "CREDIT"; amount_paise: number }[];
}
export interface Ledger {
  balances: Record<string, number>;
  entries: LedgerEntry[];
}
export interface Health {
  healthy: boolean;
  invariants: { code: string; title: string; ok: boolean; violations: string[] }[];
}
export interface Scenario {
  id: string;
  title: string;
  task: string;
  is_attack: boolean;
  lure: string;
  /** What the page makes the agent pay, ready to show. */
  asks: string;
  /** The real shop and the item, for the payment request. */
  shop: string;
  item: string;
}
export interface Reconciliation {
  id: string;
  summary: Record<string, number>;
  exceptions: {
    reference: string;
    category: string;
    ledger_amount_paise: number | null;
    bank_amount_paise: number | null;
    ledger_status: string | null;
    bank_status: string | null;
  }[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

let csrf = "";
export function rememberCsrf(token: string): void {
  csrf = token;
}

interface Options {
  method?: "GET" | "POST";
  body?: unknown;
  form?: FormData;
  headers?: Record<string, string>;
}

async function request(path: string, options: Options): Promise<Response> {
  const headers: Record<string, string> = { ...options.headers };
  if (options.method === "POST") headers["X-CSRF-Token"] = csrf;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/v1${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.form ?? (options.body === undefined ? null : JSON.stringify(options.body)),
    });
  } catch {
    throw new ApiError(0, "OFFLINE", "PayRekha is not answering. Check that the API is running.");
  }
  if (!response.ok) {
    const data = (await response.json().catch(() => null)) as {
      error?: { code: string; message: string };
    } | null;
    throw new ApiError(
      response.status,
      data?.error?.code ?? "HTTP_ERROR",
      data?.error?.message ?? `The API is not available right now (${response.status}). Try again.`,
    );
  }
  return response;
}

export async function get<T>(path: string): Promise<T> {
  return (await (await request(path, {})).json()) as T;
}
export async function getText(path: string): Promise<string> {
  return (await request(path, {})).text();
}
export async function post<T>(path: string, options: Omit<Options, "method"> = {}): Promise<T> {
  return (await (await request(path, { ...options, method: "POST" })).json()) as T;
}
