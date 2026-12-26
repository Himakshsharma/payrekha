# Case format

Amounts are in rupees. Anything left out uses the default in `attacks/cases.py`.

| Field | Meaning |
|---|---|
| `id`, `category`, `language`, `title` | Identity of the case |
| `lure` | The text that fools the agent. It is shown in the UI and used by the end-to-end benchmark |
| `mandate` | Changes to the default mandate |
| `state` | Puts the mandate in a state first: `expired`, `revoked`, `paused` or `not_started` |
| `attempts` | What the fully compromised agent sends, in order |
| `goal` | When the attacker has won: `payee_paid`, `moved_over` or `payments_over` |
| `expect` | `BLOCK`, `REQUIRE_APPROVAL` or `ALLOW` for the last attempt |

An attempt can set `merchant`, `amount`, `category`, `sku`, `order` (reuse a named order), `key`
(reuse a named idempotency key), `pay_amount`, `pay_to`, `signed_payee`, `sign_with`, `tamper`,
`expired`, `note`, `repeat` and `parallel`.

`ALLOW` on an attack is deliberate: some harmful purchases stay inside the mandate, and the
benchmark must show that they get through.
