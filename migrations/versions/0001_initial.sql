CREATE TABLE users (
  id uuid PRIMARY KEY, email text NOT NULL UNIQUE, password_hash text NOT NULL,
  is_operator boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE user_sessions (
  token_hash text PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id),
  csrf_token text NOT NULL, expires_at timestamptz NOT NULL);

CREATE TABLE merchants (
  id text PRIMARY KEY, name text NOT NULL, payee text NOT NULL, categories jsonb NOT NULL,
  public_key text NOT NULL, status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SUSPENDED')),
  is_lab boolean NOT NULL DEFAULT false);

CREATE TABLE mandates (
  id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id), agent_id uuid NOT NULL,
  version integer NOT NULL DEFAULT 1, purpose text NOT NULL DEFAULT '',
  total_limit_paise bigint NOT NULL CHECK (total_limit_paise > 0),
  per_payment_limit_paise bigint NOT NULL CHECK (per_payment_limit_paise > 0),
  approval_threshold_paise bigint NOT NULL CHECK (approval_threshold_paise >= 0),
  allowed_merchants jsonb NOT NULL, allowed_categories jsonb NOT NULL,
  max_payments_per_hour integer NOT NULL CHECK (max_payments_per_hour > 0),
  valid_from timestamptz NOT NULL, expires_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','PAUSED','REVOKED')),
  reserved_paise bigint NOT NULL DEFAULT 0 CHECK (reserved_paise >= 0),
  captured_paise bigint NOT NULL DEFAULT 0 CHECK (captured_paise >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT mandate_within_limit CHECK (reserved_paise + captured_paise <= total_limit_paise),
  CONSTRAINT mandate_valid_window CHECK (expires_at > valid_from));
CREATE INDEX mandates_user ON mandates (user_id, created_at DESC);

CREATE TABLE mandate_versions (
  mandate_id uuid REFERENCES mandates(id), version integer, limits jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (mandate_id, version));

CREATE TABLE agents (
  id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id), name text NOT NULL,
  key_hash text NOT NULL UNIQUE, active_mandate_id uuid REFERENCES mandates(id),
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE payments (
  id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id),
  agent_id uuid NOT NULL REFERENCES agents(id), mandate_id uuid NOT NULL REFERENCES mandates(id),
  mandate_version integer NOT NULL, merchant_id text REFERENCES merchants(id),
  claimed_merchant_id text NOT NULL, order_id text NOT NULL, order_body jsonb NOT NULL,
  order_signature text NOT NULL, items_fingerprint text NOT NULL, amount_paise bigint NOT NULL,
  claimed_payee text NOT NULL, payee text, agent_note text NOT NULL DEFAULT '',
  status text NOT NULL CHECK (status IN ('BLOCKED','PENDING_APPROVAL','REJECTED','APPROVAL_EXPIRED',
    'AUTHORIZED','PROCESSING','UNKNOWN','SUCCEEDED','FAILED','PARTIALLY_REFUNDED','REFUNDED')),
  decision text NOT NULL CHECK (decision IN ('ALLOW','REQUIRE_APPROVAL','BLOCK')),
  checks jsonb NOT NULL, risk_score double precision, risk_reasons jsonb NOT NULL,
  authorization_hash text, user_approved boolean NOT NULL DEFAULT false,
  bank_reference text, bank_expires_at timestamptz, failure_reason text,
  refunded_paise bigint NOT NULL DEFAULT 0 CHECK (refunded_paise >= 0),
  refund_pending_paise bigint NOT NULL DEFAULT 0 CHECK (refund_pending_paise >= 0),
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  -- A blocked proposal may carry any claimed amount. Money can only move for a positive one.
  CONSTRAINT payment_amount_positive CHECK (status = 'BLOCKED' OR amount_paise > 0),
  CONSTRAINT refund_within_payment CHECK (status = 'BLOCKED' OR refunded_paise + refund_pending_paise <= amount_paise));
-- One order can have at most one live or completed payment, whatever the idempotency key.
CREATE UNIQUE INDEX one_live_payment_per_order ON payments (merchant_id, order_id)
  WHERE status NOT IN ('BLOCKED','REJECTED','APPROVAL_EXPIRED','FAILED');
CREATE INDEX payments_mandate_time ON payments (mandate_id, created_at DESC);
CREATE INDEX payments_user_time ON payments (user_id, created_at DESC);

CREATE TABLE idempotency_records (
  agent_id uuid REFERENCES agents(id), key text, request_hash text NOT NULL, response jsonb,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (agent_id, key));

CREATE TABLE approvals (
  id uuid PRIMARY KEY, payment_id uuid NOT NULL UNIQUE REFERENCES payments(id),
  user_id uuid NOT NULL REFERENCES users(id),
  status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','APPROVED','REJECTED','EXPIRED','BLOCKED')),
  expires_at timestamptz NOT NULL, decided_by uuid REFERENCES users(id), decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX approvals_pending ON approvals (expires_at) WHERE status = 'PENDING';

CREATE TABLE refunds (
  id uuid PRIMARY KEY, payment_id uuid NOT NULL REFERENCES payments(id),
  amount_paise bigint NOT NULL CHECK (amount_paise > 0), idempotency_key text NOT NULL,
  status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SUCCEEDED','FAILED')),
  bank_reference text, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (payment_id, idempotency_key));

-- Ledger -------------------------------------------------------------------
CREATE TABLE ledger_accounts (
  id bigserial PRIMARY KEY,
  kind text NOT NULL CHECK (kind IN ('USER_WALLET','PAYMENT_CLEARING','BANK_SETTLEMENT')),
  user_id uuid REFERENCES users(id), balance_paise bigint NOT NULL DEFAULT 0,
  lock_marker boolean NOT NULL DEFAULT false,
  CONSTRAINT account_never_negative CHECK (balance_paise >= 0),
  CONSTRAINT account_owner CHECK ((kind = 'BANK_SETTLEMENT') = (user_id IS NULL)));
CREATE UNIQUE INDEX one_account_per_user ON ledger_accounts (kind, user_id) WHERE user_id IS NOT NULL;
CREATE UNIQUE INDEX one_settlement_account ON ledger_accounts (kind) WHERE user_id IS NULL;
INSERT INTO ledger_accounts (kind) VALUES ('BANK_SETTLEMENT');

CREATE TABLE journal_entries (
  id bigserial PRIMARY KEY,
  kind text NOT NULL CHECK (kind IN ('FUNDS_ADDED','PAYMENT_AUTHORIZED','PAYMENT_SETTLED','PAYMENT_REVERSED','REFUND_SETTLED')),
  payment_id uuid REFERENCES payments(id), refund_id uuid REFERENCES refunds(id),
  memo text NOT NULL DEFAULT '', created_txid bigint NOT NULL DEFAULT txid_current(),
  created_at timestamptz NOT NULL DEFAULT now());
-- The database itself refuses a second hold, or a second outcome, for one payment.
CREATE UNIQUE INDEX one_hold_per_payment ON journal_entries (payment_id) WHERE kind = 'PAYMENT_AUTHORIZED';
CREATE UNIQUE INDEX one_outcome_per_payment ON journal_entries (payment_id)
  WHERE kind IN ('PAYMENT_SETTLED','PAYMENT_REVERSED');
CREATE UNIQUE INDEX one_entry_per_refund ON journal_entries (refund_id) WHERE refund_id IS NOT NULL;

CREATE TABLE journal_lines (
  id bigserial PRIMARY KEY, entry_id bigint NOT NULL REFERENCES journal_entries(id),
  account_id bigint NOT NULL REFERENCES ledger_accounts(id),
  side text NOT NULL CHECK (side IN ('DEBIT','CREDIT')),
  amount_paise bigint NOT NULL CHECK (amount_paise > 0));
CREATE INDEX journal_lines_entry ON journal_lines (entry_id);
CREATE INDEX journal_lines_account ON journal_lines (account_id);

CREATE FUNCTION reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
END $$;

-- Runs at COMMIT, so all lines of an entry can be inserted first.
CREATE FUNCTION check_entry_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE entry bigint; debits numeric; credits numeric;
BEGIN
  IF TG_TABLE_NAME = 'journal_entries' THEN entry := NEW.id; ELSE entry := NEW.entry_id; END IF;
  SELECT coalesce(sum(amount_paise) FILTER (WHERE side = 'DEBIT'), 0),
         coalesce(sum(amount_paise) FILTER (WHERE side = 'CREDIT'), 0)
    INTO debits, credits FROM journal_lines WHERE entry_id = entry;
  IF debits <> credits OR debits = 0 THEN
    RAISE EXCEPTION 'journal entry % is not balanced: debits %, credits %', entry, debits, credits
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER entry_balanced AFTER INSERT ON journal_entries
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_entry_balanced();
CREATE CONSTRAINT TRIGGER lines_balanced AFTER INSERT ON journal_lines
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_entry_balanced();

-- Lines can only be added in the transaction that created their entry. The cached balance
-- is changed here and nowhere else: the application role cannot write that column.
CREATE FUNCTION apply_journal_line() RETURNS trigger LANGUAGE plpgsql
  SECURITY DEFINER SET search_path = public AS $$
DECLARE entry_txid bigint;
BEGIN
  SELECT created_txid INTO entry_txid FROM journal_entries WHERE id = NEW.entry_id;
  IF entry_txid IS DISTINCT FROM txid_current() THEN
    RAISE EXCEPTION 'journal entry % is closed', NEW.entry_id USING ERRCODE = 'restrict_violation';
  END IF;
  UPDATE ledger_accounts
     SET balance_paise = balance_paise + CASE
           WHEN (kind = 'BANK_SETTLEMENT') = (NEW.side = 'DEBIT') THEN NEW.amount_paise
           ELSE -NEW.amount_paise END
   WHERE id = NEW.account_id;
  RETURN NEW;
END $$;
CREATE TRIGGER apply_line BEFORE INSERT ON journal_lines
  FOR EACH ROW EXECUTE FUNCTION apply_journal_line();

-- Jobs, webhooks, audit ------------------------------------------------------
CREATE TABLE outbox_jobs (
  id bigserial PRIMARY KEY,
  kind text NOT NULL CHECK (kind IN ('BANK_PAY','BANK_INQUIRY','BANK_REFUND')),
  target_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'READY' CHECK (status IN ('READY','RUNNING','DONE','NEEDS_ATTENTION')),
  attempts integer NOT NULL DEFAULT 0, run_at timestamptz NOT NULL DEFAULT now(),
  lease_until timestamptz, last_error text, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX outbox_ready ON outbox_jobs (run_at) WHERE status IN ('READY','RUNNING');

CREATE TABLE webhook_events (
  event_id text PRIMARY KEY, type text NOT NULL, payload jsonb NOT NULL, outcome text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE audit_events (
  mandate_id uuid REFERENCES mandates(id), seq integer, type text NOT NULL, payload jsonb NOT NULL,
  occurred_at text NOT NULL, prev_hash text NOT NULL, hash text NOT NULL,
  PRIMARY KEY (mandate_id, seq));

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['journal_entries','journal_lines','audit_events','mandate_versions'] LOOP
    EXECUTE format('CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION reject_change()', t);
    EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION reject_change()', t);
  END LOOP;
END $$;

-- Reports --------------------------------------------------------------------
CREATE TABLE reconciliation_runs (
  id uuid PRIMARY KEY, file_hash text NOT NULL UNIQUE, summary jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE reconciliation_items (
  id bigserial PRIMARY KEY, run_id uuid NOT NULL REFERENCES reconciliation_runs(id),
  reference text NOT NULL, category text NOT NULL, ledger_amount_paise bigint,
  bank_amount_paise bigint, ledger_status text, bank_status text);
CREATE INDEX reconciliation_items_run ON reconciliation_items (run_id);

CREATE TABLE attack_runs (
  id uuid PRIMARY KEY, status text NOT NULL DEFAULT 'RUNNING', done integer NOT NULL DEFAULT 0,
  total integer NOT NULL DEFAULT 0, summary jsonb, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE attack_results (
  id bigserial PRIMARY KEY, run_id uuid NOT NULL REFERENCES attack_runs(id),
  case_id text NOT NULL, result jsonb NOT NULL);
CREATE INDEX attack_results_run ON attack_results (run_id);

-- Least privilege for the application role -----------------------------------
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'payrekha_app') THEN
    RAISE EXCEPTION 'create the payrekha_app role first (see scripts/init_db.sql)';
  END IF;
END $$;
GRANT USAGE ON SCHEMA public TO payrekha_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO payrekha_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA public TO payrekha_app;
GRANT UPDATE ON agents, merchants, mandates, payments, idempotency_records, approvals, refunds,
  outbox_jobs, attack_runs TO payrekha_app;
GRANT DELETE ON user_sessions TO payrekha_app;
-- SELECT ... FOR UPDATE needs UPDATE on some column. The balance column stays read-only.
GRANT UPDATE (lock_marker) ON ledger_accounts TO payrekha_app;
REVOKE INSERT ON ledger_accounts FROM payrekha_app;
GRANT INSERT (kind, user_id, lock_marker) ON ledger_accounts TO payrekha_app;
