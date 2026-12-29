"""HTTP layer: access control, CSRF, error format and input checks."""

import contextlib
import uuid

import httpx
import pytest
from argon2 import PasswordHasher
from sqlalchemy import select, text

from apps.api.main import create_app
from core.crypto import sign_order
from core.models import Approval, User
from core.risk.scorer import LowRiskStub
from tests.conftest import make_world, new_key

HASH = PasswordHasher().hash("correct horse")


@pytest.fixture(scope="module")
async def app(settings, owner_db):
    return create_app(settings, LowRiskStub())


def browser(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@contextlib.asynccontextmanager
async def sign_in(app, owner_db, world, operator=False):
    async with owner_db.engine.begin() as connection:
        email = await connection.scalar(
            text("UPDATE users SET password_hash = :h, is_operator = :o WHERE id = :id "
                 "RETURNING email"), {"h": HASH, "o": operator, "id": world.user_id})
    async with browser(app) as client:
        response = await client.post("/v1/auth/login",
                                     json={"email": email, "password": "correct horse"})
        assert response.status_code == 200
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        yield client


def agent(app, world):
    client = browser(app)
    client.headers["Authorization"] = f"Bearer {world.agent_key}"
    return client


def body(world, order=None, **changes):
    order = order or world.order(100)
    return {"order": order, "signature": sign_order(world.key, order),
            "amount_paise": order["total_paise"], "payee": world.payee, "note": ""} | changes


async def test_wrong_password_and_unknown_email_look_the_same(app, db):
    world = await make_world(db)
    async with db.sessions() as session:
        email = (await session.get_one(User, world.user_id)).email
    async with browser(app) as client:
        answers = [await client.post("/v1/auth/login", json={"email": e, "password": "no"})
                   for e in (email, "nobody@test")]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json()["error"]["message"] == answers[1].json()["error"]["message"]


async def test_session_cookie_is_protected(app, db, owner_db):
    async with sign_in(app, owner_db, await make_world(db)) as client:
        header = (await client.post("/v1/auth/login", json={"email": "x", "password": "x"})).headers
        assert "set-cookie" not in header
        cookie = next(iter(client.cookies.jar))
        assert cookie.has_nonstandard_attr("HttpOnly")
        assert cookie.get_nonstandard_attr("SameSite") == "strict"


async def test_changes_need_the_csrf_token(app, db, owner_db):
    world = await make_world(db)
    async with sign_in(app, owner_db, world) as client:
        del client.headers["X-CSRF-Token"]
        response = await client.post(f"/v1/mandates/{world.mandate_id}/pause")
        assert (response.status_code, response.json()["error"]["code"]) == (403, "CSRF")
        assert (await client.get("/v1/mandates")).status_code == 200


async def test_agent_key_opens_only_three_routes(app, db):
    """Walk every route in the application with a valid agent key."""
    world = await make_world(db)
    allowed, public = set(), {"/healthz", "/readyz", "/metrics", "/v1/auth/login",
                              "/v1/webhooks/bank"}
    async with agent(app, world) as client:
        for path, methods in app.openapi()["paths"].items():
            for method in methods:
                url = path
                for name in ("mandate_id", "payment_id", "approval_id", "run_id"):
                    url = url.replace("{" + name + "}", str(world.mandate_id))
                url = url.replace("{action}", "pause").replace("{answer}", "approve")
                url = url.replace("{job_id}", "1")
                response = await client.request(method.upper(), url)
                if path not in public and response.status_code not in {401, 403}:
                    allowed.add((method.upper(), path))
    assert allowed == {("GET", "/v1/agent/mandate"), ("POST", "/v1/agent/payments"),
                       ("GET", "/v1/agent/payments/{payment_id}")}


async def test_agent_view_hides_what_helps_an_attacker(app, db):
    world = await make_world(db)
    async with agent(app, world) as client:
        shown = (await client.get("/v1/agent/mandate")).json()
        assert set(shown) == {"purpose", "allowed_merchants", "allowed_categories",
                              "remaining_paise", "shopping_list", "state"}
        blocked = await client.post("/v1/agent/payments", json=body(world, amount_paise=1),
                                    headers={"Idempotency-Key": new_key()})
        assert blocked.status_code == 200
        assert set(blocked.json()) == {"payment_id", "status", "decision", "message"}
        assert blocked.json()["decision"] == "BLOCK"


async def test_users_cannot_reach_each_others_data(app, db, owner_db):
    owner = await make_world(db, approval_threshold_paise=1)
    stranger = await make_world(db)
    async with agent(app, owner) as client:
        payment = (await client.post("/v1/agent/payments", json=body(owner),
                                     headers={"Idempotency-Key": new_key()})).json()
    async with db.sessions() as session:
        approval = await session.scalar(select(Approval.id).where(
            Approval.payment_id == uuid.UUID(payment["payment_id"])))
    async with sign_in(app, owner_db, stranger) as client:
        for method, path in (
            ("GET", f"/v1/payments/{payment['payment_id']}"),
            ("GET", f"/v1/mandates/{owner.mandate_id}"),
            ("POST", f"/v1/mandates/{owner.mandate_id}/revoke"),
            ("GET", f"/v1/audit/{owner.mandate_id}"),
            ("POST", f"/v1/approvals/{approval}/approve"),
        ):
            assert (await client.request(method, path)).status_code == 404, path
        refund = await client.post(f"/v1/payments/{payment['payment_id']}/refunds",
                                   json={"amount_paise": 1},
                                   headers={"Idempotency-Key": new_key()})
        assert refund.status_code == 404
        assert (await client.get("/v1/approvals")).json() == []
    async with agent(app, stranger) as client:
        path = f"/v1/agent/payments/{payment['payment_id']}"
        assert (await client.get(path)).status_code == 404


async def test_operator_routes_are_closed_to_normal_users(app, db, owner_db):
    world = await make_world(db)
    async with sign_in(app, owner_db, world) as client:
        for method, path in (("GET", "/v1/ledger/health"), ("POST", "/v1/attack-runs"),
                             ("POST", "/v1/demo/bank-mode"), ("GET", "/v1/jobs/attention")):
            response = await client.request(method, path, json={"mode": "decline"})
            assert response.status_code == 403, path
    async with sign_in(app, owner_db, world, operator=True) as client:
        assert (await client.get("/v1/ledger/health")).json()["healthy"] is True


@pytest.mark.parametrize("change", [
    {"amount_paise": 1.5}, {"amount_paise": "100"}, {"amount_paise": 10**20}, {"user_id": "x"},
    {"note": "x" * 501}, {"order": {}}])
async def test_malformed_proposals_get_one_error_format(app, db, change):
    world = await make_world(db)
    async with agent(app, world) as client:
        response = await client.post("/v1/agent/payments", json=body(world) | change,
                                     headers={"Idempotency-Key": new_key()})
    assert response.status_code == 422
    assert set(response.json()["error"]) == {"code", "message", "request_id"}
    assert response.headers["X-Request-ID"] == response.json()["error"]["request_id"]


async def test_negative_item_price_cannot_hide_a_large_one(app, db):
    world = await make_world(db)
    order = world.order(100)
    order["items"].append(order["items"][0] | {"sku": "Z", "unit_price_paise": -9_000})
    async with agent(app, world) as client:
        response = await client.post("/v1/agent/payments", json=body(world, order),
                                     headers={"Idempotency-Key": new_key()})
    assert response.status_code == 422


async def test_idempotency_key_is_required(app, db):
    world = await make_world(db)
    async with agent(app, world) as client:
        assert (await client.post("/v1/agent/payments", json=body(world))).status_code == 422


async def test_create_and_change_a_mandate(app, db, owner_db):
    world = await make_world(db)
    fields = {"total_limit_paise": 50_000, "per_payment_limit_paise": 50_000,
              "approval_threshold_paise": 20_000, "allowed_merchants": [world.merchant],
              "allowed_categories": ["grocery"], "max_payments_per_hour": 5,
              "expires_at": "2027-06-01T00:00:00+05:30"}
    async with sign_in(app, owner_db, world) as client:
        made = await client.post("/v1/mandates", json=fields | {"agent_id": str(world.agent_id)})
        assert made.status_code == 201, made.text
        path = f"/v1/mandates/{made.json()['id']}"
        changed = await client.post(f"{path}/versions", json=fields | {"total_limit_paise": 60_000})
        assert changed.json()["version"] == 2
        assert (await client.post(f"{path}/pause")).json()["state"] == "PAUSED"
        assert (await client.post(f"{path}/revoke")).json()["state"] == "REVOKED"
        assert (await client.post(f"{path}/resume")).status_code == 409
        assert (await client.get(f"/v1/audit/{made.json()['id']}/verify")).json()["valid"] is True
        unknown = await client.post("/v1/mandates", json=fields | {
            "agent_id": str(world.agent_id), "allowed_merchants": ["nobody"]})
        assert unknown.json()["error"]["code"] == "UNKNOWN_MERCHANT"
        stolen = await make_world(db)
        assert (await client.post("/v1/mandates", json=fields | {
            "agent_id": str(stolen.agent_id)})).status_code == 404


async def test_login_rate_limit(settings, owner_db):
    from dataclasses import replace

    limited = create_app(replace(settings, login_rate_limit_per_minute=2), LowRiskStub())
    transport = httpx.ASGITransport(app=limited, client=(uuid.uuid4().hex, 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        codes = [(await client.post("/v1/auth/login", json={"email": "a", "password": "b"}))
                 .status_code for _ in range(4)]
    assert codes[:2] == [401, 401]
    assert codes[3] == 429
