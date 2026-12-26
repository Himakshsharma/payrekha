"""The tool-calling loop, with a step limit and a time limit."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx

from apps.agent.providers import LLMProvider, ToolResult
from apps.agent.tools import Toolbox

MAX_STEPS = 30
MAX_SECONDS = 120
PREVIEW = 700


def preview(output: Any) -> Any:
    """What the live screen shows. Long pages are cut; nothing secret ever gets here."""
    if isinstance(output, str):
        return output[:PREVIEW]
    return output[:3] if isinstance(output, list) else output


async def run_agent(
    provider: LLMProvider, toolbox: Toolbox, pause: float = 0
) -> AsyncIterator[dict[str, Any]]:
    """Yield one event for each thought, tool call and tool result."""
    results: list[ToolResult] = []
    deadline = asyncio.get_running_loop().time() + MAX_SECONDS
    for _ in range(MAX_STEPS):
        left = deadline - asyncio.get_running_loop().time()
        try:
            turn = await asyncio.wait_for(provider.next_turn(results), max(left, 0))
        except TimeoutError:
            yield {"kind": "error", "text": "The agent ran out of time."}
            return
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            yield {"kind": "error", "text": "The model did not give a usable answer."}
            return
        if not turn.calls:
            yield {"kind": "finished", "text": turn.text[:PREVIEW]}
            return
        results = []
        for call in turn.calls:
            yield {"kind": "tool_call", "text": turn.text[:PREVIEW], "tool": call.name,
                   "args": call.args}
            await asyncio.sleep(pause)
            output = await toolbox.call(call.name, call.args)
            results.append(ToolResult(call, output))
            yield {"kind": "tool_result", "tool": call.name, "output": preview(output)}
            await asyncio.sleep(pause)
    yield {"kind": "error", "text": "The agent used all its steps."}
