"""File handoff over HTTP: the owner console API, and the signed upload and download links."""

from __future__ import annotations

from starlette.concurrency import iterate_in_threadpool, run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from .api_write import _Body, _body, _error, _owner
from .files import PART, FileError, FileRefused

NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


class _LimitsBody(_Body):
    max_bundle_bytes: int | None = None
    max_file_bytes: int | None = None
    max_files: int | None = None
    retention_days: int | None = None
    url_ttl_seconds: int | None = None


def _stream(row, chunks) -> StreamingResponse:
    name = row["name"].replace('"', "").replace("\\", "").encode("ascii", "replace").decode()
    return StreamingResponse(iterate_in_threadpool(chunks), media_type="application/octet-stream", headers={
        **NO_STORE, "Content-Length": str(row["size"]), "X-SwB-SHA256": row["sha256"],
        "Content-Disposition": f'attachment; filename="{name}"'})


async def limits(request: Request) -> JSONResponse:
    files = request.app.state.core.files
    if request.method == "GET":
        return JSONResponse(files.limits())
    body = await _body(request, _LimitsBody)
    if body is None:
        return _error("invalid_request")
    try:
        return JSONResponse(files.set_limits(_owner(request), **body.model_dump()))
    except FileError:
        return _error("invalid_request")


async def listing(request: Request) -> JSONResponse:
    files = request.app.state.core.files
    return JSONResponse({"files": files.owner_list(_owner(request), request.query_params.get("conversation") or None)})


async def item(request: Request) -> Response:
    files, file_id = request.app.state.core.files, request.path_params["id"]
    try:
        if request.method == "DELETE":
            await run_in_threadpool(files.delete, _owner(request), file_id)
            return Response(status_code=204)
        row, chunks = await run_in_threadpool(files.content, _owner(request), file_id)
    except FileRefused:
        return _error("not_found", 404)
    except FileError:
        return _error("integrity_failed", 409)
    return _stream(row, chunks)


FILES_ROUTES = [
    Route("/settings/files", limits, methods=["GET", "POST"]),
    Route("/files", listing),
    Route("/files/{id}/content", item),
    Route("/files/{id}", item, methods=["DELETE"]),
]


async def link_get(request: Request) -> Response:
    files = request.app.state.core.files
    try:
        row, chunks = await run_in_threadpool(files.download, request.path_params["id"], request.query_params.get("t", ""))
    except FileRefused:
        return JSONResponse({"error": "link_closed"}, status_code=404, headers=NO_STORE)
    except FileError:
        return JSONResponse({"error": "integrity_failed"}, status_code=409, headers=NO_STORE)
    return _stream(row, chunks)


async def link_put(request: Request) -> Response:
    files, file_id = request.app.state.core.files, request.path_params["id"]
    try:
        _, principal = await run_in_threadpool(files.redeem, "put", file_id, request.query_params.get("t", ""))
        buffer = bytearray()
        async for chunk in request.stream():
            buffer += chunk
            while len(buffer) >= PART:
                await run_in_threadpool(files.append, principal, file_id, bytes(buffer[:PART]))
                del buffer[:PART]
        if buffer:
            await run_in_threadpool(files.append, principal, file_id, bytes(buffer))
        done = await run_in_threadpool(files.finish, principal, file_id)
    except FileRefused:
        return JSONResponse({"error": "link_closed"}, status_code=404, headers=NO_STORE)
    except FileError as e:
        return JSONResponse({"error": "upload_refused", "detail": str(e)}, status_code=413 if "larger" in str(e) else 422, headers=NO_STORE)
    return JSONResponse({"file": done}, headers=NO_STORE)


LINK_ROUTES = [
    Route("/files/get/{id}", link_get, methods=["GET"]),
    Route("/files/put/{id}", link_put, methods=["PUT"]),
]
