"""Owner console routes for agent access limits."""

from __future__ import annotations

import json
import re

from pydantic import Field, StrictBool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .access_store import KINDS, AccessError
from .api_write import _Body, _body, _error, _owner
from .blocks.mcp import MCPBlock
from .connect import AGENT_RE, RESERVED
from .projects import ProjectError

TOOL_RE = re.compile(r"^[a-z0-9_]+$")
TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_./@#+-]{0,199}$")


class _AccessBody(_Body):
    scopes: list[str] | None = Field(default=None, min_length=1, max_length=64)
    tools: list[str] | None = Field(default=None, min_length=1, max_length=256)
    targets: list[str] | None = Field(default=None, min_length=1, max_length=64)
    owner_access: StrictBool = False


def _agent(request: Request) -> str | None:
    agent = request.path_params["agent"]
    return agent if AGENT_RE.fullmatch(agent) and agent not in RESERVED and agent != "owner" else None


def _valid_scope(core, scope: str) -> bool:
    if scope in ("*", "general"):
        return True
    if scope.startswith("agent:"):
        name = scope.removeprefix("agent:")
        return bool(AGENT_RE.fullmatch(name)) and name not in RESERVED
    if scope.startswith("project:"):
        try:
            core.projects.get(scope.removeprefix("project:"))
        except ProjectError:
            return False
        return True
    return False


async def _tool_choices(core) -> list[str]:
    names: set[str] = set()
    for block in core.blocks.values():
        if isinstance(block, MCPBlock) and block.mcp is not None:
            names.update(tool.name for tool in await block.mcp.list_tools())
    return sorted(names)


async def _access_response(core, agent: str) -> JSONResponse:
    grants = core.auth.owner_grants
    allowed, source = grants.access(agent)
    return JSONResponse({**core.access.get(agent), "tool_choices": await _tool_choices(core),
                         "owner_access": allowed, "owner_access_source": source, "owner_access_applies": grants.applies(agent)})


async def access_get(request: Request) -> JSONResponse:
    core = request.app.state.core
    agent = _agent(request)
    if agent is None:
        return _error("invalid_agent")
    return await _access_response(core, agent)


async def access_set(request: Request) -> JSONResponse:
    core = request.app.state.core
    agent = _agent(request)
    if agent is None:
        return _error("invalid_agent")
    body = await _body(request, _AccessBody)
    if body is None:
        return _error("invalid_request")
    values = {kind: getattr(body, kind) for kind in KINDS if kind in body.model_fields_set}
    owner_change = "owner_access" in body.model_fields_set
    if not values and not owner_change:
        return _error("invalid_request")
    if owner_change and core.auth.owner_grants.access(agent)[1] == "config":
        return JSONResponse({"error": "access_from_config", "detail": "owner_access"}, status_code=400)
    checks = {"scopes": lambda s: _valid_scope(core, s), "tools": TOOL_RE.fullmatch, "targets": TARGET_RE.fullmatch}
    for kind, items in values.items():
        if items is not None:
            if not all(checks[kind](item) for item in items):
                return JSONResponse({"error": "invalid_access", "detail": kind}, status_code=400)
            values[kind] = list(dict.fromkeys(items))
    owner = _owner(request)
    if values:
        try:
            core.access.set(agent, values, owner.source)
        except AccessError as exc:
            return JSONResponse({"error": "access_from_config", "detail": str(exc)}, status_code=400)
        core.audit.record(origin=owner.origin, source=owner.source, client=owner.client_id, destination="core", action="agent_access_set",
                          outcome="ok", target=agent, detail=json.dumps(values, sort_keys=True)[:500])
    if owner_change:
        core.auth.owner_grants.set_durable(agent, body.owner_access, owner.source)
    return await _access_response(core, agent)


ROUTES: list[Route] = [
    Route("/agents/{agent}/access", access_get, methods=["GET"]),
    Route("/agents/{agent}/access", access_set, methods=["PUT"]),
]
