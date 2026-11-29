"""Setup steps shared by channel connectors."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .chat_admin import ChatRoutingAdmin

if TYPE_CHECKING:
    from .auth import Principal
    from .blocks import Block
    from .core import Switchboard


async def main_setup_step(core: Switchboard, principal: Principal, block: Block, project: str | None = None,
                          choose: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    if not principal.is_unrestricted_owner:
        return []
    admin = await ChatRoutingAdmin.load(core, principal)
    spaces = admin.status(block.name, chat="")["blocks"]
    if not spaces:
        return []
    credentials = core.mailbox_credentials() - {"owner"}
    targets = admin.target_choices(block.name)
    choices = {target["slug"] for target in targets if target["kind"] != "agent" or target["slug"] in credentials
               or (admin.slugs.get(target["slug"]) or {}).get("id") in credentials}
    return [
        {"by": "you", "do": "Ask the owner which agent answers here. Set it with chat_main_set.", "optional": True,
         "choices": [target for target in targets if target["slug"] in choices or row["main"] and target["slug"] == row["main"]["target"]],
         "main": row["main"],
         "call": {"tool": "chat_main_set", "arguments": {"block": block.name, "space": row["space"], "chat": "", "target": "<chosen target>"}}}
        for row in spaces[0]["spaces"]
        if (choices or row["main"]) and (not row["main"] or row["main"]["level"] != "space")
    ]


def wechat_binding_step(choose: dict[str, Any] | None, project: str | None) -> dict[str, Any] | None:
    existing = (choose or {}).get("existing_binding")
    if existing is False:
        return None
    if existing is True:
        return {"by": "you", "do": "Keep ClawBot connected to that agent. Connect the agent to SwB through its own integration."}
    args = {"what": "wechat", "choose": {"existing_binding": "<true or false>"}}
    if project:
        args["project"] = project
    return {"by": "you",
            "do": "Ask the owner whether another agent tool already uses this ClawBot. Call connect again with their answer.",
            "call": {"tool": "connect", "arguments": args}}
