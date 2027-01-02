"""NSE & BSE Model Context Protocol (MCP) Streamable HTTP & REST Router."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..nse_bse_mcp import (
    MCP_PROTOCOL_VERSION,
    call_mcp_tool,
    get_mcp_status,
    handle_mcp_rpc,
)

router = APIRouter()


class McpToolInvokeRequest(BaseModel):
    arguments: Dict[str, Any] = Field(default_factory=dict)


@router.get("/api/mcp")
async def mcp_discovery() -> Dict[str, Any]:
    """Streamable HTTP discovery & status for the built-in NSE & BSE MCP server."""
    return await asyncio.to_thread(get_mcp_status)


@router.get("/api/mcp/status")
async def mcp_status() -> Dict[str, Any]:
    return await asyncio.to_thread(get_mcp_status)


@router.post("/api/mcp")
async def mcp_jsonrpc_endpoint(request: Request) -> Response:
    """
    MCP JSON-RPC 2.0 Streamable HTTP endpoint.
    Compatible with Claude Desktop, Cursor, Antigravity, Gemini CLI, and mcp-remote.
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error: invalid JSON"}},
        )

    headers = {"MCP-Protocol-Version": MCP_PROTOCOL_VERSION}

    if isinstance(body, list):
        if not body or len(body) > 20:
            return JSONResponse(
                status_code=400,
                content={"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Batch must contain 1..20 requests"}},
            )
        replies: List[Dict[str, Any]] = []
        for item in body:
            if not isinstance(item, dict):
                replies.append({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
                continue
            out = await asyncio.to_thread(handle_mcp_rpc, item)
            if out is not None:
                replies.append(out)
        if not replies:
            return Response(status_code=202, headers=headers)
        return JSONResponse(content=replies, headers=headers)

    if not isinstance(body, dict):
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request: expected JSON object"}},
        )

    result = await asyncio.to_thread(handle_mcp_rpc, body)
    if result is None:
        return Response(status_code=202, headers=headers)
    return JSONResponse(content=result, headers=headers)


@router.post("/api/mcp/tools/{tool_name}")
async def mcp_invoke_tool(tool_name: str, req: McpToolInvokeRequest) -> Dict[str, Any]:
    """REST convenience endpoint used by the web UI to run any NSE/BSE MCP tool live."""
    try:
        res = await asyncio.to_thread(call_mcp_tool, tool_name, req.arguments)
        return {"ok": True, "tool": tool_name, "data": res}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"MCP tool execution failed: {exc}") from exc
