from __future__ import annotations

from importlib import import_module
from pathlib import Path

from ..mcp_config import LocalServer
from ..state import CompanionError
from .base import Capability
from .drop import DropCapability
from .notify import NotifyCapability

CAPABILITIES = ("notify", "drop", "mcp", "hooks", "herdr", "rex", "codex", "opencode", "dsh", "ade", "happy", "muse", "webhook", "imessage")
LOCAL_CAPABILITIES = {
    "hooks": "HooksCapability", "herdr": "HerdrCapability", "rex": "RexCapability", "codex": "CodexCapability",
    "opencode": "OpenCodeCapability", "dsh": "DshCapability", "ade": "AdeCapability", "happy": "HappyCapability",
    "muse": "MuseCapability", "webhook": "WebhookCapability",
}


def registry(enabled: tuple[str, ...], drop_dir: Path, servers: dict[str, LocalServer] | None = None,
             *, memory_sync: bool = True) -> tuple[dict[str, Capability], dict[str, str]]:
    available = {}
    unavailable = {}
    for cap_id in dict.fromkeys(enabled):
        if cap_id == "drop":
            cap = DropCapability(drop_dir)
        elif cap_id == "notify":
            cap = NotifyCapability()
        elif cap_id == "imessage":
            from .imessage import IMessageCapability

            cap = IMessageCapability()
        elif cap_id == "mcp":
            from .mcp import MCPCapability

            cap = MCPCapability(servers or {})
        elif cap_id in LOCAL_CAPABILITIES:
            module = import_module(f".{cap_id}", __name__)
            cap = (module.HooksCapability(memory_sync=memory_sync) if cap_id == "hooks"
                   else getattr(module, LOCAL_CAPABILITIES[cap_id])())
        else:
            raise CompanionError(f"Choose a capability from {', '.join(CAPABILITIES)}.")
        if reason := cap.available():
            unavailable[cap_id] = reason
        else:
            available[cap_id] = cap
    return available, unavailable
