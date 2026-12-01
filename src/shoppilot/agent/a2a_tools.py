"""Delegate to ANOTHER AGENT over A2A (Module 9B) - discovered from its agent card, used like a tool.

MCP = our agent calls TOOLS (functions). A2A = our agent hands a TASK to another agent, which plans,
calls its own tools and answers. The remote agent may be built with any framework (here: Google ADK).
"""
import asyncio
import re
import uuid

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.types import AgentCard, Message, Part, Role, SendMessageRequest, TaskState
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shoppilot.agent.mcp_tools import _auth_headers  # same identity (Google ID token) for any private service


class DelegateArgs(BaseModel):
    request: str = Field(description="The customer's request as ONE complete, self-contained message: "
                                     "include order numbers, reasons and PIN codes the customer gave.")


async def _fetch_card(url: str) -> AgentCard:
    async with httpx.AsyncClient(headers=_auth_headers(url), timeout=30) as http:
        return await A2ACardResolver(http, url).get_agent_card()


def _result(card: AgentCard, response) -> dict:
    """A2A answers with a Task (state + artifacts) or a plain Message. Flatten both for the model."""
    if response.HasField("task"):
        task = response.task
        text = [p.text for a in task.artifacts for p in a.parts if p.text]
        if not text and task.status.HasField("message"):
            text = [p.text for p in task.status.message.parts if p.text]
        return {"agent": card.name, "state": TaskState.Name(task.status.state), "reply": "\n".join(text)}
    return {"agent": card.name, "state": "MESSAGE", "reply": "\n".join(p.text for p in response.message.parts if p.text)}


async def _send(card: AgentCard, headers: dict, context_id: str, text: str) -> dict:
    async with httpx.AsyncClient(headers=headers, timeout=120) as http:
        client = await create_client(card, client_config=ClientConfig(httpx_client=http, streaming=False))
        message = Message(role=Role.ROLE_USER, parts=[Part(text=text)], message_id=uuid.uuid4().hex,
                          context_id=context_id)  # same context -> the remote agent remembers earlier turns
        try:
            async for response in client.send_message(SendMessageRequest(message=message)):
                return _result(card, response)
        finally:
            await client.close()
    return {"error": f"no response from {card.name}"}


def load_a2a_agent(url: str) -> StructuredTool:
    """DISCOVERY: read the remote agent's card once at startup; its description becomes our tool description."""
    card = asyncio.run(_fetch_card(url))
    name = "ask_" + re.sub(r"[^a-zA-Z0-9_]", "_", card.name)[:50]  # the card is remote DATA: sanitize it

    def call(request: str, config: RunnableConfig) -> dict:
        conf = (config or {}).get("configurable") or {}
        headers = _auth_headers(url)
        if conf.get("customer_id"):
            headers["X-Customer-Id"] = conf["customer_id"]  # from OUR config, never from the model
        context_id = f"support-{conf.get('thread_id', 'default')}"  # one returns conversation per support thread
        try:
            return asyncio.run(_send(card, headers, context_id, request))
        except Exception as e:  # remote agent down/slow: tell the model, don't crash the turn
            return {"error": f"{card.name} unavailable ({type(e).__name__}). Offer a human agent."}

    return StructuredTool.from_function(
        func=call, name=name, args_schema=DelegateArgs,
        description=f"Delegate to another agent: {card.description} It looks up the order and policy itself.")
