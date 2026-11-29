"""Talk to the MCP server like ANY client would - no LangChain, no agent (Module 8A).

  uv run python -m shoppilot.mcp_server.explore http://localhost:8090/mcp C-7
"""
import asyncio
import sys

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from shoppilot.agent.mcp_tools import _auth_headers


async def main(url: str, customer: str) -> None:
    async with httpx2.AsyncClient(headers={**_auth_headers(url), "X-Customer-Id": customer}, timeout=30) as http:
        async with streamable_http_client(url, http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                print(f"server: {init.server_info.name} v{init.server_info.version}  protocol={init.protocol_version}")
                print(f"instructions: {init.instructions}\n")

                for t in (await session.list_tools()).tools:
                    hint = "read-only" if t.annotations and t.annotations.read_only_hint else "WRITES"
                    print(f"🔧 tool      {t.name:22} [{hint}]  args={list(t.input_schema.get('properties', {}))}")
                for r in (await session.list_resources()).resources:
                    print(f"📄 resource  {r.uri}")
                for p in (await session.list_prompts()).prompts:
                    print(f"💬 prompt    {p.name}  args={[a.name for a in p.arguments or []]}")

                print("\n--- call get_order('48213') as", customer)
                r = await session.call_tool("get_order", {"order_id": "48213"})
                print(r.content[0].text)
                print("\n--- read policy://index")
                print((await session.read_resource("policy://index")).contents[0].text)
                print("\n--- get prompt refund_reply")
                p = await session.get_prompt("refund_reply", {"order_id": "48213"})
                print(p.messages[0].content.text)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8090/mcp",
                     sys.argv[2] if len(sys.argv) > 2 else "C-7"))
