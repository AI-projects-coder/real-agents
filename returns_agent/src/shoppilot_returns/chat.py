"""Terminal chat with the returns agent (Module 9A):  uv run python -m shoppilot_returns.chat C-7"""
import asyncio
import sys
import time

from google.adk.runners import InMemoryRunner
from google.genai import types

from shoppilot_returns.agent import root_agent

APP = "shoppilot-returns"


async def main(customer_id: str) -> None:
    runner = InMemoryRunner(agent=root_agent, app_name=APP)
    # user_id = the customer. Set HERE by the app (after login, in real life) - never by the model.
    session = await runner.session_service.create_session(app_name=APP, user_id=customer_id)
    print(f"returns agent for {customer_id}. Ctrl+D to quit.")
    try:
        while True:
            try:
                text = input("\nyou> ").strip()
            except EOFError:
                break
            if not text:
                continue
            t0 = time.perf_counter()
            message = types.Content(role="user", parts=[types.Part(text=text)])
            async for event in runner.run_async(user_id=customer_id, session_id=session.id, new_message=message):
                for part in (event.content.parts if event.content else []) or []:
                    if part.function_call:
                        print(f"  🔧 {part.function_call.name}({dict(part.function_call.args or {})})")
                    elif part.text and event.is_final_response():
                        print(f"returns> {part.text}")
            print(f"  ⏱  {time.perf_counter() - t0:.1f}s")
    finally:
        await runner.close()  # closes MCP sessions cleanly


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "C-7"))
