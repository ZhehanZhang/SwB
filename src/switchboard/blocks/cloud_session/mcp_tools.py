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
                           "Factory uses account for an environment or mention for a computer. "
                           "Copilot uses account for owner/repo. Cursor omits session and accepts a Project ID as account. "
                           "Paradev uses account for org, workspace for cloud workspace, and provider or session for an agent preset or terminal. "
                           "bb uses an HTTPS url and workspace or session for a project or thread. "
                           "Multica uses session for issue, account for workspace, mention for agent, and optional url. "
                           "Devin uses account for org. boxes.dev uses url for its run endpoint. "
                           "Owners can choose the mailbox with agent."),
              annotations=kit.SEND)
    async def cloud_session_register(ctx: Context, app: str, session: str | None = None, account: str | None = None,
                                     url: str | None = None, project: str | None = None, mention: str | None = None,
                                     workspace: str | None = None, provider: str | None = None,
                                     agent: str | None = None) -> dict[str, Any]:
        try:
            return block.register(kit.who(ctx), app=app, session=session, account=account, url=url, project=project,
                                  mention=mention, workspace=workspace, provider=provider, agent=agent)
        except BlockError as exc:
            raise ToolError(str(exc)) from exc
