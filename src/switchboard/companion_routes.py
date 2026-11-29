from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from .blocks.mcp import principal_of
from .companion import MIN_PROTOCOL, PROTOCOL
from .companions import DISCONNECTED, CompanionError, WebhookRoutesRefused
from .guard import RateLimiter, audit_client_ip, client_ip
from .update_releases import STABLE, version_key

if TYPE_CHECKING:
    from .core import Switchboard

NO_STORE = {"Cache-Control": "no-store"}
COMPANION_ACTIONS = {"hello": "hello", "results": "result", "claims": "claim", "emit": "emit",
                     "revoke": "revoke", "update-status": "update"}
UPDATE_OUTCOMES = ("updated", "failed", "rolled_back", "unavailable", "major", "disabled")


def _error(exc: CompanionError) -> JSONResponse:
    body: dict[str, Any] = {"error": str(exc)}
    if exc.status == 426:
        body.update(protocol=PROTOCOL, min_protocol=MIN_PROTOCOL)
    if isinstance(exc, WebhookRoutesRefused):
        body["refused"] = exc.agents
    return JSONResponse(body, status_code=exc.status, headers=NO_STORE)


async def _body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise CompanionError("Send a JSON object.")
    return body


def companion_routes(core: Switchboard, limiter: RateLimiter, heartbeat_s: float) -> list[Route]:
    companions = core.companions

    async def mint(request: Request) -> JSONResponse:
        owner, refused = await core.auth.protect_owner(request)
        if refused is not None:
            return refused
        if owner.via != "passkey":
            return _error(CompanionError("Sign in with a passkey.", 403))
        if not (url := core.cfg.issuer):
            return _error(CompanionError("Set a public SwB address first."))
        return JSONResponse(companions.mint(url, origin="http", source=f"admin:{owner.label}", client=audit_client_ip(request.scope)),
                            headers=NO_STORE)

    async def pair(request: Request) -> JSONResponse:
        ip = client_ip(request.scope)
        client = audit_client_ip(request.scope)
        if (wait := limiter.blocked("companion_pair_fail", ip)) is not None:
            core.audit.record_refusal(origin="http", client=client, destination="core", action="companion_pair",
                                      detail="Pairing attempt limit reached.")
            return JSONResponse({"error": "Too many failed pairing attempts."}, status_code=429,
                                headers={**NO_STORE, "Retry-After": str(int(wait + 0.999))})
        try:
            out = companions.pair(await _body(request), client=client)
        except CompanionError as exc:
            limiter.hit("companion_pair_fail", ip)
            core.audit.record_refusal(origin="http", client=client, destination="core", action="companion_pair", detail=str(exc))
            return _error(exc)
        return JSONResponse(out, headers=NO_STORE)

    async def events(request: Request) -> Response:
        companion_id = principal_of(request).client_id.removeprefix("companion:")

        async def frames() -> AsyncIterator[str]:
            async with aclosing(companions.events(companion_id, heartbeat_s)) as stream:
                async for event, data in stream:
                    yield f"event: {event}\ndata: {data}\n\n"

        return StreamingResponse(frames(), media_type="text/event-stream", headers={**NO_STORE, "X-Accel-Buffering": "no"})

    async def up(request: Request) -> JSONResponse:
        principal = principal_of(request)
        companion_id = principal.client_id.removeprefix("companion:")
        verb = request.url.path.rsplit("/", 1)[-1]
        try:
            if verb == "revoke":
                if not companions.revoke(companion_id, origin="companion", source=companion_id, client=principal.client_id):
                    raise CompanionError(DISCONNECTED, 401)
            else:
                body = await _body(request)
                if verb == "hello":
                    companions.hello(companion_id, body, client=audit_client_ip(request.scope))
                    return JSONResponse({"ok": True, "protocol": PROTOCOL, "min_protocol": MIN_PROTOCOL}, headers=NO_STORE)
                elif verb == "results":
                    await companions.result(companion_id, body)
                elif verb == "claims":
                    return JSONResponse(await companions.claim(principal, body), headers=NO_STORE)
                elif verb == "update-status":
                    if (wait := limiter.blocked("companion_update", companion_id)) is not None:
                        return JSONResponse({"error": "Try again later."}, status_code=429,
                                            headers={**NO_STORE, "Retry-After": str(int(wait + 0.999))})
                    limiter.hit("companion_update", companion_id)
                    current, target, outcome = body.get("current"), body.get("target"), body.get("outcome")
                    if (set(body) != {"current", "target", "outcome"}
                            or not all(isinstance(v, str) and STABLE.fullmatch(v) for v in (current, target))
                            or outcome not in UPDATE_OUTCOMES or version_key(current) >= version_key(target)
                            or (outcome == "major") != (version_key(current)[0] != version_key(target)[0])):
                        raise CompanionError("Send a valid update status.")
                    row = core.store.one("SELECT platform FROM companions WHERE id = ? AND revoked_at IS NULL", (companion_id,))
                    if row is None or row["platform"].lower() not in ("darwin", "macos"):
                        raise CompanionError("Use a Mac companion key.", 403)
                    if not await core.updates.report_companion(companion_id, current, target, outcome):
                        raise CompanionError("SwB could not verify this release.", 409)
                else:
                    return JSONResponse(await companions.emit(principal, body), headers=NO_STORE)
        except CompanionError as exc:
            core.audit.record_refusal(origin="companion", client=audit_client_ip(request.scope), destination="core",
                                      action=f"companion_{COMPANION_ACTIONS[verb]}", detail=exc.audit_detail,
                                      target=companion_id, ref=exc.audit_ref)
            return _error(exc)
        return JSONResponse({"ok": True}, headers=NO_STORE)

    return [
        Route("/pairing/companion", mint, methods=["POST"]),
        Route("/companion/pair", pair, methods=["POST"]),
        Route("/companion/events", events),
        *(Route(f"/companion/{verb}", up, methods=["POST"]) for verb in COMPANION_ACTIONS),
    ]
