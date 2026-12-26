# 0006: Where the build differs from the written plan

| Plan | Build | Reason |
|---|---|---|
| No transition from `AUTHORIZED` to `FAILED` | Added | The plan also says to reverse when a mandate is stopped before the bank call. That needs this transition |
| No rule for an empty wallet | Added `INSUFFICIENT_FUNDS` | The mandate can be larger than the wallet |
| Approvals bind to a mandate version | Added `APPROVAL_STALE` | A changed mandate cancels waiting approvals |
| `evaluate(mandate, order, history, now)` | Also takes the risk score | The engine stays pure and still returns one complete list |
| Mandate drafted by an LLM | Drafted by a small parser for English and Hinglish | It needs no key and never invents a limit. Missing fields stay empty |
| Clearing account | One per user | A shared one would make all users wait for each other |
| SHAP package | XGBoost's own TreeSHAP values | Same numbers with one dependency less |
| About 40 attacks | 45 attacks and 24 genuine purchases | Each category needed at least two |
