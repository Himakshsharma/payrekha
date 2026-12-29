"""The Python client and the MCP server, against the real API."""

import asyncio
import os
import subprocess
import sys

import httpx
import pytest
from mcp import Client

from apps.api.main import create_app
from core.crypto import sign_order
from core.risk.scorer import LowRiskStub
from payrekha import Guard, GuardError
from payrekha.mcp_server import build
from tests.conftest import ROOT, make_world


class Bridge(httpx.BaseTransport):
    """Lets the synchronous client, in its own thread, talk to an app in this event loop."""

    def __init__(self, app, lose_answers: int = 0) -> None:
        self.inner = httpx.ASGITransport(app=app)
        self.loop = asyncio.get_running_loop()
        self.lose_answers = lose_answers

    async def _answer(self, request: httpx.Request) -> httpx.Response:
        sent = httpx.Request(request.method, request.url, headers=request.headers,
                             content=request.content)
        response = await self.inner.handle_async_request(sent)
        return httpx.Response(response.status_code, headers=response.headers,
                              content=await response.aread())

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request.read()
        answer = asyncio.run_coroutine_threadsafe(self._answer(request), self.loop).result(20)
        if self.lose_answers:
            self.lose_answers -= 1
            raise httpx.ReadTimeout("the answer got lost", request=request)
        return answer


@pytest.fixture
async def app(settings, owner_db):
    return create_app(settings, LowRiskStub())


def bill(world, rupees=100, **changes):
    order = world.order(rupees, **changes)
    return {"order": order, "signature": sign_order(world.key, order)}


def guard(app, world, **options):
    return Guard("http://api", world.agent_key, transport=Bridge(app, **options))


async def test_pay_and_wait_for_the_owner(app, db, service):
    world = await make_world(db, approval_threshold_paise=20_000)
    agent = guard(app, world)
    assert (await asyncio.to_thread(agent.limits))["allowed_merchants"] == [world.merchant]
    allowed = await asyncio.to_thread(agent.pay, bill(world))
    assert (allowed.decision, allowed.status, allowed.waiting) == ("ALLOW", "AUTHORIZED", True)

    asked = await asyncio.to_thread(agent.pay, bill(world, 500))
    assert asked.decision == "REQUIRE_APPROVAL"
    still = await asyncio.to_thread(agent.wait, asked, 0.05, 0.02)
    assert still.waiting and still.message == asked.message

    stopped = await asyncio.to_thread(lambda: agent.pay(bill(world), payee="thief@okpay"))
    assert stopped.refused and not stopped.paid
    assert (await asyncio.to_thread(agent.wait, stopped)).status == "BLOCKED"


async def test_a_lost_answer_does_not_pay_twice(app, db):
    world = await make_world(db)
    agent = guard(app, world, lose_answers=2)
    result = await asyncio.to_thread(agent.pay, bill(world))
    assert result.decision == "ALLOW"
    assert await world.wallet() == 1_000_000 - 10_000


async def test_errors_have_a_code(app, db):
    world = await make_world(db)
    world.agent_key = "agk_wrong"
    with pytest.raises(GuardError) as caught:
        await asyncio.to_thread(guard(app, world).limits)
    assert caught.value.code == "BAD_AGENT_KEY"
    world = await make_world(db)
    with pytest.raises(GuardError) as caught:
        await asyncio.to_thread(guard(app, world, lose_answers=9).limits)
    assert caught.value.code == "NOT_REACHABLE"


async def test_an_mcp_agent_can_pay_but_not_change_anything(app, db):
    world = await make_world(db)
    server = build(guard(app, world))
    async with Client(server) as client:
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "my_limits", "pay_bill", "payment_status"}
        limits = await client.call_tool("my_limits", {})
        assert limits.structured_content["remaining_paise"] == 200_000

        paid = (await client.call_tool("pay_bill", {"bill": bill(world)})).structured_content
        assert (paid["state"], paid["status"]) == ("waiting", "AUTHORIZED")
        status = await client.call_tool("payment_status", {"payment_id": paid["payment_id"]})
        assert status.structured_content["status"] == "AUTHORIZED"

        forged = bill(world)
        forged["order"] = forged["order"] | {"payee": "thief@okpay"}
        answer = (await client.call_tool("pay_bill", {"bill": forged})).structured_content
        assert (answer["state"], answer["status"]) == ("refused", "BLOCKED")
        for nonsense in ({}, {"order": 1, "signature": "x"}, {"order": {}, "signature": "x"}):
            answer = await client.call_tool("pay_bill", {"bill": nonsense})
            assert answer.structured_content["state"] == "refused"


def test_the_mcp_server_needs_a_key():
    env = {name: value for name, value in os.environ.items() if name != "PAYREKHA_AGENT_KEY"}
    done = subprocess.run([sys.executable, "-m", "payrekha.mcp_server"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 1 and "PAYREKHA_AGENT_KEY" in done.stderr
