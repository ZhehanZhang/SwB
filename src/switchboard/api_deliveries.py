"""Webhook payload retention for the owner console."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .api_write import _Body, _body, _error, _owner


class _RetentionBody(_Body):
    body_seconds: int


async def retention(request: Request) -> JSONResponse:
    deliveries = request.app.state.core.deliveries
    if request.method == "POST":
        body = await _body(request, _RetentionBody)
        if body is None:
            return _error("invalid_request")
        try:
            deliveries.set_retention(_owner(request), body.body_seconds)
        except ValueError:
            return _error("invalid_request")
    return JSONResponse({"body_seconds": deliveries.retention()[0]})


DELIVERY_ROUTES = [Route("/settings/deliveries", retention, methods=["GET", "POST"])]
