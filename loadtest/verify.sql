-- Every row must say ok. Run after a load test.
SELECT check_name, CASE WHEN bad = 0 THEN 'ok' ELSE 'BROKEN' END AS result, bad FROM (
  SELECT 'orders paid more than once' AS check_name, count(*) AS bad FROM (
    SELECT 1 FROM payments
    WHERE status IN ('AUTHORIZED','PROCESSING','UNKNOWN','SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED')
    GROUP BY merchant_id, order_id HAVING count(*) > 1) t
  UNION ALL
  SELECT 'payments debited more than once', count(*) FROM (
    SELECT 1 FROM journal_entries WHERE kind = 'PAYMENT_AUTHORIZED'
    GROUP BY payment_id HAVING count(*) > 1) t
  UNION ALL
  SELECT 'journal entries that do not balance', count(*) FROM (
    SELECT entry_id FROM journal_lines GROUP BY entry_id
    HAVING sum(CASE side WHEN 'DEBIT' THEN amount_paise ELSE -amount_paise END) <> 0) t
  UNION ALL
  SELECT 'bank money differs from money owed', count(*) FROM (
    SELECT 1 FROM ledger_accounts
    HAVING sum(CASE kind WHEN 'BANK_SETTLEMENT' THEN balance_paise ELSE -balance_paise END) <> 0) t
  UNION ALL
  SELECT 'mandates over their limit', count(*) FROM mandates
    WHERE reserved_paise + captured_paise > total_limit_paise
  UNION ALL
  SELECT 'accounts whose balance differs from the journal', count(*) FROM (
    SELECT 1 FROM ledger_accounts a LEFT JOIN journal_lines l ON l.account_id = a.id
    GROUP BY a.id, a.kind, a.balance_paise HAVING a.balance_paise <> coalesce(sum(
      CASE WHEN (a.kind = 'BANK_SETTLEMENT') = (l.side = 'DEBIT')
        THEN l.amount_paise ELSE -l.amount_paise END), 0)) t
  UNION ALL
  SELECT 'payments still without a final result', count(*) FROM payments
    WHERE status IN ('AUTHORIZED','PROCESSING','UNKNOWN')
) checks;
