"""ShopPilot MCP server (Module 8): ONE central place for order + policy tools, usable by ANY MCP client
(our LangGraph agent, ADK agents, Claude, IDEs...).

Run locally:  MCP_DEV_INSECURE=true uv run uvicorn shoppilot.mcp_server.server:app --port 8090
"""
from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse
from mcp.server.auth.middleware.auth_context import get_access_token
from shoppilot.mcp_server.auth import auth_kwargs, trusted_customer

from shoppilot.agent import tools as biz  # business rules stay in ONE place
from shoppilot.agent.orders import ORDERS
from shoppilot.logs import log

mcp = MCPServer(
    name="shoppilot",
    version="1.0.0",
    instructions="ShopPilot e-commerce tools: orders, tickets, refund requests and official policies. "
                 "Order tools only return data belonging to the calling customer.",
      **auth_kwargs(),
)

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def _customer(ctx: Context) -> str | None:
    """Which customer is this call for? The header is only a CLAIM: trusted_customer() decides (8B)."""
    return trusted_customer((ctx.headers or {}).get("x-customer-id"), get_access_token())


def _owns(ctx: Context, order_id: str) -> bool:
    order = ORDERS.get(str(order_id).strip().lstrip("#"))
    return bool(order) and order["customer_id"] == _customer(ctx)


def _audit(ctx: Context, tool: str, **args) -> None:
    caller = get_access_token()
    log("INFO", "mcp tool call", tool=tool, caller=caller.client_id if caller else None,
        customer=_customer(ctx), request_id=ctx.request_id, **args)



@mcp.tool(annotations=READ_ONLY)
def get_order(order_id: str, ctx: Context) -> dict:
    """Look up one of the CUSTOMER'S OWN orders by its order number. Returns items, total (INR), status and delivery date."""
    _audit(ctx, "get_order", order_id=order_id)
    if not _owns(ctx, order_id):
        return {"error": f"order {order_id} not found"}  # same answer as "doesn't exist": leaks nothing
    return biz.get_order(order_id)


@mcp.tool(annotations=READ_ONLY)
def get_ticket(ticket_id: str, ctx: Context) -> dict:
    """Look up one of the customer's own support tickets by id (format T-xxxxxxxx)."""
    _audit(ctx, "get_ticket", ticket_id=ticket_id)
    ticket = biz.get_ticket(ticket_id)
    if "error" in ticket or ticket.get("customer_id") != _customer(ctx):
        return {"error": f"ticket {ticket_id} not found"}
    return ticket


@mcp.tool(annotations=READ_ONLY)
def search_policies(query: str, ctx: Context, top_k: int = 3) -> dict:
    """Search ShopPilot's official policies (refunds, returns, shipping). Use for ANY question about rules, windows, fees or timelines."""
    _audit(ctx, "search_policies", query=query)
    return biz.search_policies(query, top_k)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True))
def create_refund_request(order_id: str, reason: str, ctx: Context) -> dict:
    """Create a refund request for one of the customer's delivered orders. Enforces the refund window and approval rules."""
    _audit(ctx, "create_refund_request", order_id=order_id)
    if not _owns(ctx, order_id):
        return {"error": f"order {order_id} not found"}
    return biz.create_refund_request(order_id, reason)

@mcp.tool(annotations=READ_ONLY)
def get_shipping_eta(order_id: str, ctx: Context) -> dict:
    """Estimated delivery date for one of the customer's own orders that has not been delivered yet."""
    _audit(ctx, "get_shipping_eta", order_id=order_id)
    if not _owns(ctx, order_id):
        return {"error": f"order {order_id} not found"}
    order = biz.get_order(order_id)
    return {"order_id": order_id, "eta": order.get("eta"), "status": order["status"]}


@mcp.resource("policy://index", mime_type="text/plain")
def policy_index() -> str:
    """Which policy documents exist (resources = data a client can READ, tools = actions it can CALL)."""
    return "\n".join(sorted({d["source"].rsplit("/", 1)[-1] for d in biz.retrieve.bm25._all_chunks(biz._db())}))


@mcp.prompt()
def refund_reply(order_id: str, tone: str = "friendly") -> str:
    """A reusable, centrally managed prompt template for refund replies."""
    return (f"Help the customer with a refund for order {order_id}. Look up the order first, check the refund "
            f"policy, then create the refund request only if the customer confirmed the reason. Tone: {tone}.")


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "server": "shoppilot-mcp"})


# stateless + JSON responses: any instance can serve any request -> scales horizontally on Cloud Run
app = mcp.streamable_http_app(stateless_http=True, json_response=True, host="0.0.0.0")
