# 0017: A client and an MCP server

**Problem.** The guard was only used by the demo agent. To connect another one, a developer had to read the API.

**Decision.** `payrekha/client.py` is a small Python client, and `payrekha/mcp_server.py` offers the same three
actions to any agent that speaks the Model Context Protocol: read the limits, ask to pay a bill, and read the
status of a payment.

**Safety.** Both use the agent's own limited key, so they add no new rights. The amount and the account come from
the signed bill unless the caller says otherwise. When a connection is lost, the client repeats the request with
the same idempotency key, so one call cannot pay twice.

**Limits.** The agent has to get a signed bill from the shop. Only shops that sign their orders can be paid.
