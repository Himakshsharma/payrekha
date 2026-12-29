-- The shopping list, the usual price of an item, and who paused an agent.
ALTER TABLE mandates
  ADD COLUMN shopping_list jsonb NOT NULL DEFAULT '[]',
  ADD COLUMN paused_by text CHECK (paused_by IN ('OWNER','GUARD')),
  ADD COLUMN watched_since timestamptz NOT NULL DEFAULT now();

CREATE TABLE prices_seen (
  id bigserial PRIMARY KEY, merchant_id text NOT NULL REFERENCES merchants(id), sku text NOT NULL,
  unit_price_paise bigint NOT NULL CHECK (unit_price_paise > 0),
  seen_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX prices_seen_item ON prices_seen (merchant_id, sku, id DESC);

GRANT SELECT, INSERT ON prices_seen TO payrekha_app;
GRANT USAGE ON SEQUENCE prices_seen_id_seq TO payrekha_app;
