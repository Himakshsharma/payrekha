# 0009: The public demo runs in one Streamlit container

**Decision.** `streamlit_app.py` is a second, smaller interface for free hosting. When the container
starts, `hosted/runtime.py` starts PostgreSQL, Redis, the shop, the bank, the API and the worker inside
it. The page then talks to the same API as the React app.

**Why.** Streamlit Community Cloud runs one Python app and cannot run Docker Compose. A copy of the
logic without a database would prove nothing about locks, triggers or the outbox.

**Safety.** Only the scripted agent runs, and there is no LLM key. Every visitor gets an own user,
agent key, wallet and mandate. Secrets are new on every start, and the services listen on localhost.

**Cost.** The first visit after a pause takes about half a minute. Data is lost when the container
restarts, which also resets the demo. All services share one process space, so the network separation
of Docker Compose does not exist here. Bank-file comparison and replays are only in the full version.

**Updates.** Streamlit Cloud puts new files over the old ones and keeps Python running. If nobody has the
page open at that moment, the new page meets old modules in memory. `fresh.py` compares the files with what
is loaded, loads changed code again and starts the services again.
