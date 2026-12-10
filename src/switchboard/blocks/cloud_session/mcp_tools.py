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
              description=("Register a cloud agent so SwB can start or reach its session. app is one of "
                           + ", ".join(sorted(PRESETS)) + ". session is your existing session or thread ID. "
                           "To start Factory, omit session and use the environment ID as account or the computer ID as mention. "
                           "For GitHub Copilot, use owner/repository as account and omit session. "
                           "For Paradev, use the organization ID as account and the cloud workspace ID as workspace. "
                           "Use a terminal ID as session or an agent preset as provider. "
                           "For bb, use the HTTPS server address as url and a thread ID as session or a project ID as workspace. "
                           "For Multica, use the issue key or ID for session, the workspace ID for account, "
                           "the Multica agent ID for mention, and the server address for url on self-hosted servers. "
                           "Devin also needs account (the organization ID). boxes.dev also needs url (the API automation run endpoint). "
                           "Share any person step with the owner."),
              annotations=kit.SEND)
    async def cloud_session_register(ctx: Context, app: str, session: str | None = None, account: str | None = None,
                                     url: str | None = None, project: str | None = None, mention: str | None = None,
                                     workspace: str | None = None, provider: str | None = None) -> dict[str, Any]:
        try:
            return block.register(kit.who(ctx), app=app, session=session, account=account, url=url, project=project,
                                  mention=mention, workspace=workspace, provider=provider)
        except BlockError as exc:
            raise ToolError(str(exc)) from exc
