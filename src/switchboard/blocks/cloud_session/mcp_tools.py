"""The cloud_session_register tool. Annotations are evaluated eagerly (no __future__ import) for the MCP schema."""

from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from .. import BlockError

if TYPE_CHECKING:
    from . import CloudSessionBlock


def register(block: "CloudSessionBlock", mcp: Any, kit: Any) -> None:
    from . import PRESETS

    @mcp.tool(title="Register your cloud session",
              description=("Call this from a cloud agent (" + ", ".join(p["title"] for p in PRESETS.values()) + ") so SwB posts each "
                           "message into your running session. app is one of " + ", ".join(sorted(PRESETS)) + ". session is your "
                           "session or thread ID. For Multica, use the issue key or ID for session, the workspace ID for account, "
                           "the Multica agent ID for mention, and the server address for url on self-hosted servers. "
                           "Devin also needs account (the organization ID). boxes.dev also needs url (the API automation run endpoint). "
                           "For Cursor, omit session and SwB opens the agent. An optional Cursor Project ID goes in account. "
                           "The owner can set agent to the SwB mailbox name. "
                           "Share any person step with the owner."),
              annotations=kit.SEND)
    async def cloud_session_register(ctx: Context, app: str, session: str | None = None, account: str | None = None,
                                     url: str | None = None, project: str | None = None, mention: str | None = None,
                                     agent: str | None = None) -> dict[str, Any]:
        try:
            return block.register(kit.who(ctx), app=app, session=session, account=account, url=url, project=project, mention=mention,
                                  agent=agent)
        except BlockError as exc:
            raise ToolError(str(exc)) from exc
