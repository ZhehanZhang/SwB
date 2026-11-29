"""Owner-operated WeChat ClawBot direct messages over Tencent iLink."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections import OrderedDict
from io import BytesIO
from typing import TYPE_CHECKING, Any, AsyncIterator

import qrcode
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from ...auth import Principal
from ...chat import ChatBlock, Incoming, Persona, Space
from ...chat_routing import ChannelCaps
from .. import Action, BlockError, Call, Manifest
from .api import DEFAULT_BASE_URL, Session, WeChatAPI, WeChatError, WeChatTimeout, valid_base_url

if TYPE_CHECKING:
    from ...core import Switchboard

log = logging.getLogger(__name__)
SPACE = "owner"
SESSION_SECRET = "session"
IDENTITY = re.compile(r"[A-Za-z0-9_.@-]{1,256}")
PIN = re.compile(r"[0-9]{1,12}")
LOGIN_TIMEOUT_S = 480
QR_ATTEMPTS = 3
POLL_INTERVAL_S = 1
PIN_POLL_INTERVAL_S = 3
MAX_REPLY_CONTEXTS = 512


def _session(raw: Any) -> Session | None:
    if not isinstance(raw, dict):
        return None
    token, bot_id, owner_id, base_url = (raw.get(key) for key in ("bot_token", "ilink_bot_id", "ilink_user_id", "baseurl"))
    if base_url in (None, ""):
        base_url = DEFAULT_BASE_URL
    if (
        isinstance(token, str) and 0 < len(token) <= 8192 and token.isascii() and token.isprintable()
        and not any(c.isspace() for c in token)
        and isinstance(bot_id, str) and IDENTITY.fullmatch(bot_id)
        and isinstance(owner_id, str) and IDENTITY.fullmatch(owner_id)
        and isinstance(base_url, str) and valid_base_url(base_url)
    ):
        return Session(token=token, bot_id=bot_id, owner_id=owner_id, base_url=base_url)
    return None


def _qr_png(payload: str) -> bytes:
    output = BytesIO()
    qrcode.make(payload).save(output, format="PNG")
    return output.getvalue()


class WeChatBlock(ChatBlock):
    platform = "wechat"
    caps = ChannelCaps(dm=True, groups=False, threads=False, mentions=False, native_commands=None, edit=False,
                       reactions=False, attachments_in=False, attachments_out=False, typing=False, persona=False,
                       owner_only=True, max_text=4096)
    connect_kinds = ("wechat",)
    manifest = Manifest(
        id="wechat", title="WeChat ClawBot", kind="both", level_out="L3", level_in="events",
        verbs={"reply": "reply"}, tools=("reply", "status"), network=("ilinkai.weixin.qq.com",),
    )
    id_re = IDENTITY

    def __init__(self, core: Switchboard, config: dict[str, Any]):
        where = f"blocks.{config.get('_name', self.platform)}"
        if any(key in config for key in ("spaces", "owner_ids", "token_env", "channel", "channels", "chats")):
            raise BlockError(f"{where} uses the owner and direct chat returned by WeChat")
        if any(isinstance(block, WeChatBlock) for block in core.blocks.values()):
            raise BlockError("Configure one WeChat ClawBot block per SwB instance")
        space = {key: config[key] for key in ("project", "default_target") if key in config}
        super().__init__(core, {**config, "spaces": {SPACE: space}})
        self._api = WeChatAPI(config.get("transport"))
        self._running = False
        self._state = "idle"
        self._generation = 0
        self._image: bytes | None = None
        self._pin: asyncio.Future[str] | None = None
        self._login_task: asyncio.Task[None] | None = None
        self._poll_task: asyncio.Task[None] | None = None
        self._contexts: OrderedDict[str, str] = OrderedDict()
        self._bound: Session | None = None
        self._cursor = ""
        self._binding_fault = False
        if self.claims.stored(SESSION_SECRET):
            try:
                saved = json.loads(self.claims.get(SESSION_SECRET) or "null")
                self._bound = _session(saved)
            except ValueError:
                pass
            if self._bound:
                cursor = saved.get("cursor")
                self._cursor = cursor if isinstance(cursor, str) else ""
                self._state = "reconnect" if saved.get("needs_login") is True else "confirmed"
            else:
                self._binding_fault = True
                self._state = "error"

    def _save(self, bound: Session, cursor: str, *, reconnect: bool = False) -> None:
        self.claims.put(SESSION_SECRET, json.dumps({
            "bot_token": bound.token, "ilink_bot_id": bound.bot_id, "ilink_user_id": bound.owner_id,
            "baseurl": bound.base_url, "cursor": cursor, "needs_login": reconnect,
        }), actor="wechat")

    def connected(self) -> bool:
        return self._state == "confirmed"

    def owners(self, space: Space) -> frozenset[str]:
        return frozenset({self._bound.owner_id}) if self.connected() and self._bound else frozenset()

    def setup(self) -> dict[str, Any]:
        return {
            "owner_id": self._bound.owner_id if self._bound else None,
            "login": {
                "state": self._state, "generation": self._generation, "has_qr": self._image is not None,
                "can_start": (self._running and not self._binding_fault and not self.connected()
                              and (self._login_task is None or self._login_task.done())),
            },
        }

    def missing(self) -> list[str]:
        if self._binding_fault:
            return ["Restore the stored WeChat connection before reconnecting."]
        return [] if self.connected() else ["Connect your WeChat ClawBot in the SwB console."]

    def problems(self) -> list[str]:
        return [f"{self.name}: {problem}" for problem in self.missing()]

    async def connect_steps(self, kind: str, principal: Principal, project: str | None, choose: dict[str, Any] | None) -> dict[str, Any]:
        from ...chat_setup import main_setup_step, wechat_binding_step

        if self.connected():
            return {"done": ["WeChat ClawBot is connected."], "next": await main_setup_step(self.core, principal, self)}
        if step := wechat_binding_step(choose, project):
            return {"done": [], "next": [step]}
        return {"done": [], "next": [{"by": "person", "do": "Open WeChat ClawBot in the owner console and scan the QR code.",
                                      "link": f"{self.core.base_url}/connections/wechat"}]}

    @contextlib.asynccontextmanager
    async def _run_wechat(self) -> AsyncIterator[None]:
        try:
            async with super().lifespan():
                self._running = bool(self.config.get("connect", True))
                if self._running and self.connected() and self._bound:
                    self._spawn_poll(self._bound)
                try:
                    yield
                finally:
                    self._running = False
                    if self._login_task is not None:
                        self._login_task.cancel()
                        await asyncio.gather(self._login_task, return_exceptions=True)
                    if self._poll_task is not None:
                        self._poll_task.cancel()
                        await asyncio.gather(self._poll_task, return_exceptions=True)
        finally:
            await self._api.aclose()

    def lifespan(self) -> contextlib.AbstractAsyncContextManager[None]:
        return self._run_wechat()

    def start_login(self) -> bool:
        if not self.setup()["login"]["can_start"]:
            return False
        self._state = "waiting"
        self._login_task = asyncio.create_task(self._login(), name=f"{self.name}-login")
        return True

    def qr_image(self, generation: str) -> bytes | None:
        return self._image if generation == str(self._generation) else None

    def submit_pin(self, pin: str, generation: int) -> bool:
        if generation != self._generation or self._pin is None or self._pin.done() or not PIN.fullmatch(pin):
            return False
        self._pin.set_result(pin)
        self._state = "scanned"
        return True

    def _clear_pin(self) -> None:
        if self._pin is not None:
            self._pin.cancel()
            self._pin = None

    async def _login(self) -> None:
        start_generation = self._generation
        try:
            async with asyncio.timeout(LOGIN_TIMEOUT_S):
                await self._bind()
        except TimeoutError:
            refreshing = self._state == "waiting" and self._image is None and self._generation > start_generation
            self._state = "refresh_failed" if refreshing else "error"
        except (WeChatError, ValueError):
            self._state = "error"
        except Exception:
            self._state = "error"
            log.error("WeChat ClawBot login could not be completed")
        finally:
            self._clear_pin()
            self._image = None

    async def _bind(self) -> None:
        for attempt in range(QR_ATTEMPTS):
            try:
                qr = await self._api.qr_start()
                lookup, payload = qr.get("qrcode"), qr.get("qrcode_img_content")
                if not (isinstance(lookup, str) and 0 < len(lookup) <= 4096
                        and isinstance(payload, str) and 0 < len(payload.encode()) <= 2048):
                    raise ValueError("invalid QR")
                self._image = _qr_png(payload)
            except (WeChatError, ValueError):
                self._state = "refresh_failed" if attempt else "error"
                return
            self._generation += 1
            self._state = "waiting"
            host, pin = None, None
            retry_delay = POLL_INTERVAL_S
            while True:
                if self._pin is not None:
                    try:
                        pin = await asyncio.wait_for(asyncio.shield(self._pin), PIN_POLL_INTERVAL_S)
                    except TimeoutError:
                        pass
                    else:
                        self._clear_pin()
                try:
                    result = await self._api.qr_status(lookup, host, pin)
                except WeChatError as exc:
                    if exc.status_code in (401, 403):
                        raise
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(30, retry_delay * 2)
                    continue
                retry_delay = POLL_INTERVAL_S
                status = result.get("status")
                if status == "confirmed":
                    bound = _session(result)
                    if bound is None or (self._bound and self._bound.owner_id != bound.owner_id):
                        self._state = "error"
                        return
                    if self._poll_task is not None and not self._poll_task.done():
                        await asyncio.gather(self._poll_task, return_exceptions=True)
                    cursor = self._cursor if self._bound and self._bound.bot_id == bound.bot_id else ""
                    self._save(bound, cursor)
                    self._bound, self._cursor = bound, cursor
                    self._contexts.clear()
                    self._state = "confirmed"
                    self._spawn_poll(bound)
                    return
                if status in ("expired", "verify_code_blocked"):
                    self._clear_pin()
                    self._image = None
                    self._state = "waiting"
                    break
                if status in ("scaned", "scaned_but_redirect"):
                    self._clear_pin()
                    self._state = "scanned"
                    self._image = None
                    if status == "scaned":
                        pin = None
                    if status == "scaned_but_redirect":
                        redirect = result.get("redirect_host")
                        if not isinstance(redirect, str) or "/" in redirect or not valid_base_url(f"https://{redirect}"):
                            self._state = "error"
                            return
                        host = redirect
                elif status in ("need_verifycode", "confirmed_but_need_verifycode"):
                    pin = None
                    self._image = None
                    if self._pin is None:
                        self._state = "pin_required"
                        self._pin = asyncio.get_running_loop().create_future()
                    continue
                elif status != "wait":
                    self._state = "error"
                    return
                await asyncio.sleep(POLL_INTERVAL_S)
        self._state = "refresh_failed"

    def _spawn_poll(self, bound: Session) -> None:
        self._poll_task = asyncio.create_task(self._poll(bound), name=f"{self.name}-poll")

    def _reconnect(self, bound: Session) -> None:
        if self._bound is bound and self.connected():
            self._state = "reconnect"
            self._contexts.clear()
            if self._poll_task is not None and self._poll_task is not asyncio.current_task():
                self._poll_task.cancel()
            self._save(bound, self._cursor, reconnect=True)

    async def _poll(self, bound: Session) -> None:
        await self.core.updates.wait_until_live()
        delay, timeout_ms = 2, 35000
        with contextlib.suppress(WeChatError):
            await self._api.notify(bound, start=True)
        try:
            while self.connected():
                try:
                    result = await self._api.updates(bound, self._cursor, timeout_ms)
                    if not self.connected():
                        return
                    messages = result.get("msgs", [])
                    if not isinstance(messages, list):
                        raise ValueError("invalid messages")
                    for message in messages:
                        if not self.connected():
                            return
                        await self._receive(bound, message)
                    cursor = result.get("get_updates_buf")
                    if isinstance(cursor, str) and cursor and cursor != self._cursor:
                        self._save(bound, cursor)
                        self._cursor = cursor
                    suggested = result.get("longpolling_timeout_ms")
                    if type(suggested) is int and 1_000 <= suggested <= 120_000:
                        timeout_ms = suggested
                    delay = 2
                    if not messages:
                        await asyncio.sleep(POLL_INTERVAL_S)
                except WeChatTimeout:
                    delay = 2
                except WeChatError as exc:
                    if exc.code == -14 or exc.status_code == 401:
                        self._reconnect(bound)
                        return
                    await asyncio.sleep(delay)
                    delay = min(30, delay * 2)
                except Exception:
                    log.error("WeChat ClawBot could not process an update")
                    await asyncio.sleep(delay)
                    delay = min(30, delay * 2)
        finally:
            if self.connected():
                with contextlib.suppress(WeChatError):
                    await self._api.notify(bound, start=False)

    async def _receive(self, bound: Session, raw: Any) -> None:
        if (not isinstance(raw, dict) or raw.get("from_user_id") != bound.owner_id or raw.get("group_id")
                or raw.get("message_type") != 1 or raw.get("to_user_id") not in (None, "", bound.bot_id)):
            return
        items = raw.get("item_list")
        if not isinstance(items, list) or not items:
            return
        lines = []
        for item in items:
            if not isinstance(item, dict) or item.get("type") != 1 or not isinstance(item.get("text_item"), dict):
                return
            text = item["text_item"].get("text")
            if not isinstance(text, str):
                return
            lines.append(text)
        text = "\n".join(lines)
        ident = raw.get("message_id")
        if type(ident) is not int or ident <= 0 or not text.strip():
            return
        root = f"{bound.bot_id}/{ident}"
        context = raw.get("context_token")
        if isinstance(context, str) and context and len(context) <= 8192:
            self._contexts[root] = context
            self._contexts.move_to_end(root)
            if len(self._contexts) > MAX_REPLY_CONTEXTS:
                self._contexts.popitem(last=False)
        await self.ingest(Incoming(space=SPACE, channel=bound.owner_id, message=root, user=bound.owner_id,
                                   text=text, dm=True, channel_name="Direct message"))

    def can_reply_to(self, space: str, channel: str, message: str) -> bool:
        return message in self._contexts

    async def post(self, space: str, channel: str, text: str, *, root: str | None = None, reply_to: str | None = None,
                   persona: Persona | None = None) -> str | list[str]:
        bound = self._bound
        if not self.connected() or bound is None or space != SPACE or channel != bound.owner_id:
            raise BlockError("WeChat ClawBot replies go to the connected owner")
        context = self._contexts.get(reply_to or root or "")
        if not context:
            raise BlockError("Reply to a recent message from the WeChat owner")
        try:
            size = self.caps.max_text
            ids = [await self._api.send(bound, context, text[i:i + size]) for i in range(0, len(text), size)]
            return ids[0] if len(ids) == 1 else ids
        except WeChatError as exc:
            if exc.code == -14 or exc.status_code == 401:
                self._reconnect(bound)
            raise BlockError("WeChat ClawBot could not send the reply") from None

    def routes(self) -> list[Any]:
        return []

    async def _reply(self, call: Call, ref: str, text: str, final: bool = True) -> dict[str, Any]:
        ref = ref.strip()
        handle = self.core.inbox.handle(ref)
        if (not handle or handle["destination"] != self.name or handle["owner"] != call.principal.source
                or not call.principal.allows_routing_scope(f"project:{handle['project']}" if handle["project"] else "general")):
            raise BlockError("Reply to a WeChat conversation from your own inbox")
        return await super()._reply(call, ref, text, final=final)

    def actions(self) -> list[Action]:
        return [
            Action("reply", "Reply in WeChat", "Reply to the connected owner's direct message.", self._reply, capped=True),
            Action("status", "WeChat ClawBot status", "Connection and owner setup.", self._spaces, read_only=True),
        ]

    def mcp_tools(self, mcp: Any, kit: Any) -> None:
        async def reply(ctx: Context, ref: str, text: str) -> dict[str, Any]:
            try:
                return await self.core.invoke(kit.who(ctx), self.name, self.action("reply"), {"ref": ref, "text": text})
            except BlockError as exc:
                raise ToolError(str(exc)) from None

        async def status(ctx: Context) -> dict[str, Any]:
            return self.status_for(kit.who(ctx))

        mcp.tool(name=f"{self.name}_reply", title="Reply in WeChat", description="Reply to a WeChat inbox conversation.",
                 annotations=kit.SEND)(reply)
        mcp.tool(name=f"{self.name}_status", title="WeChat ClawBot status", description="Check the WeChat ClawBot connection.",
                 annotations=kit.READ)(status)
