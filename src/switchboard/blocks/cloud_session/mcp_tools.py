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
              description=("Register a cloud route for " + ", ".join(sorted(PRESETS)) + ". "
                           "Factory takes an environment ID as account or a computer ID as mention. "
                           "Copilot takes owner/repo as account. "
                           "Paradev takes an org ID as account, a cloud workspace ID as workspace, and an agent preset as provider or a terminal ID as session. "
                           "bb takes an HTTPS url and a project ID as workspace or a thread ID as session. "
                           "Multica takes an issue as session, a workspace ID as account, an agent ID as mention, and an optional server url. "
                           "Devin takes an org ID as account. boxes.dev takes the automation run endpoint as url. "
                           "Share approval links with the owner."),
              annotations=kit.SEND)
    async def cloud_session_register(ctx: Context, app: str, session: str | None = None, account: str | None = None,
                                     url: str | None = None, project: str | None = None, mention: str | None = None,
                                     workspace: str | None = None, provider: str | None = None) -> dict[str, Any]:
        try:
            return block.register(kit.who(ctx), app=app, session=session, account=account, url=url, project=project,
                                  mention=mention, workspace=workspace, provider=provider)
        except BlockError as exc:
            raise ToolError(str(exc)) from exc
