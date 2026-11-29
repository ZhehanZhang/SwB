"""Read and set main agents for channel routing."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from .chat import RETENTION_S
from .chat_routing import ChannelCaps, RoutingStore, resolve_target, use_for
from .modes import PROVIDERS
from .projects import ProjectError

if TYPE_CHECKING:
    from .auth import Principal
    from .blocks import Block
    from .core import Switchboard


class ChatRoutingAdmin:
    def __init__(self, core: Switchboard, principal: Principal, targets: list[dict[str, Any]]):
        self.core = core
        self.principal = principal
        self.owner = principal.is_unrestricted_owner or (
            principal.kind == "owner_session" and principal.trust == "owner"
            and principal.scopes is None and principal.tools is None and principal.targets is None
        )
        self.targets = targets
        self.slugs = core.slug_map(targets)
        self.by_address = {target["address"]: target for target in targets}
        self.choices: dict[str, str] = {}
        for slug, row in self.slugs.items():
            self.choices.setdefault(row["address"], slug)
        for address in self.by_address:
            self.choices.setdefault(address, address)

    @classmethod
    async def load(cls, core: Switchboard, principal: Principal) -> ChatRoutingAdmin:
        return cls(core, principal, await core.targets())

    @staticmethod
    def _selectable(row: dict[str, Any]) -> bool:
        return row["block"] != "project" or bool(row.get("routed_to"))

    def target_choices(self, block: str | None = None) -> list[dict[str, str]]:
        return sorted(
            ({"slug": self.choices[address], "name": row.get("name") or self.choices[address], "kind": row["kind"]}
             for address, row in self.by_address.items() if row["block"] != block and self._selectable(row)),
            key=lambda row: (row["name"].casefold(), row["slug"]),
        )

    @staticmethod
    def _spaces(block: Block) -> Mapping[str, Any]:
        engine = getattr(block, "engine", None)
        return engine.config.workspaces if engine is not None else getattr(block, "spaces", {})

    def _candidates(self, block: Block) -> dict[str, dict[str, Any]]:
        engine = getattr(block, "engine", None)
        if engine is not None:
            aliases = dict(engine.config.target_aliases)
        else:
            aliases = {str(k).lower(): str(v).lower() for k, v in (block.config.get("target_aliases") or {}).items()}
        return {slug: row for slug, row in self.core.slug_map(self.targets, aliases).items() if row["block"] != block.name}

    def _project_allowed(self, project: str | None) -> bool:
        scope = f"project:{project}" if project else "general"
        if not self.principal.allows_routing_scope(scope):
            return False
        if project:
            try:
                row = self.core.projects.get(project)
            except ProjectError:
                return True
            if row.private and not self.principal.allows_private_memory(row.scope):
                return False
        return True

    def _main(self, block: Block, space: str, chat: str, candidates: dict[str, dict[str, Any]],
              default: str | None, project: str | None) -> dict[str, str] | None:
        selected = resolve_target(self.core, block=block.name, space=space, chat=chat, candidates=candidates,
                                  default_target=default, project=project)
        if not selected.target or not selected.level:
            return None
        row = candidates.get(selected.target) or self.by_address.get(selected.target)
        target = self.choices[row["address"]] if row is not None else selected.target
        target_project = (row["id"] if row["block"] == "project" else row.get("project")) if row else None
        if not self.owner and target_project and not self._project_allowed(target_project):
            return None
        return {"target": target, "name": (row.get("name") if row else None) or target, "level": selected.level}

    def _visible(self, block: str, space: str, chat: str, name: str | None, project: str | None,
                 main: dict[str, str] | None) -> bool:
        if self.owner:
            return True
        row = {"block": block, "space": space, "channel": chat, "name": name, "project": project,
               "target": main["target"] if main else None}
        return self._project_allowed(project) and self.core.modes._visible(self.principal, row, self.slugs)

    def _chats(self, block: Block) -> dict[tuple[str, str], tuple[str | None, bool]]:
        name = block.name
        cutoff = self.core.clock() - RETENTION_S
        rows: dict[tuple[str, str], tuple[str | None, bool]] = {}
        provider = block.manifest.id
        if provider in PROVIDERS:
            rows.update({(space, chat): (label, False)
                         for (space, chat), (label, kind, _) in self.core.modes._inventory(name).items()
                         if chat and kind not in ("thread", "topic")})
        events = (
            self.core.store.q("SELECT DISTINCT space, channel AS chat FROM chat_events WHERE block = ? AND at >= ?", (name, cutoff))
            if hasattr(block, "spaces") else []
        )
        mains = self.core.store.q("SELECT space, chat FROM chat_mains WHERE block = ? AND chat <> ''", (name,))
        for row in (*events, *mains):
            space, chat = row["space"], row["chat"]
            dm = block.caps.direct_only or (provider == "slack" and chat.startswith("D")) or (
                provider == "telegram" and chat.isdecimal()) or (
                provider == "discord" and getattr(block.channels.get(chat), "type", None) == 1
            )
            rows.setdefault((space, chat), (None, dm))
        for row in self.core.store.q(
            "SELECT space, chat, name, dm FROM chat_channels AS c WHERE block = ? AND "
            "(at >= ? OR EXISTS (SELECT 1 FROM chat_mains AS m WHERE m.block = c.block AND m.space = c.space AND m.chat = c.chat))",
            (name, cutoff),
        ):
            key = row["space"], row["chat"]
            rows[key] = (row["name"] or rows.get(key, (None, False))[0], bool(row["dm"]))
        return rows

    def _entry(self, block: Block, space_filter: str | None = None, chat_filter: str | None = None) -> dict[str, Any] | None:
        name, caps = block.name, block.caps
        candidates = self._candidates(block)
        known = self._chats(block) if chat_filter != "" else {}
        spaces = []
        for space, cfg in sorted(self._spaces(block).items()):
            if space_filter is not None and space != space_filter:
                continue
            provider = block.manifest.id
            project = cfg.project if hasattr(cfg, "project") else block.projects.get(space)
            project = self.core.modes.project(name, space, "", project) if provider in PROVIDERS else project
            main = self._main(block, space, "", candidates, cfg.default_target, project)
            visible = self._visible(name, space, "", None, project, main)
            chats = []
            for (label, chat), (chat_name, dm) in sorted(known.items()):
                if label != space or (chat_filter is not None and chat != chat_filter):
                    continue
                mode, chat_project, default = "off", project, cfg.default_target
                if provider in PROVIDERS:
                    mode, _, _, configured, chat_project = self.core.modes.policy(name, space, chat, name=chat_name, include_route=False)
                    if provider == "slack" and not dm:
                        default = configured or default
                effective = self._main(block, space, chat, candidates, default, chat_project)
                if self._visible(name, space, chat, chat_name, chat_project, effective):
                    chats.append({"chat": chat, "name": chat_name or chat, "dm": dm, "use": use_for(block, space, chat, dm, mode=mode), "main": effective})
            if (visible or chats) and (chat_filter in (None, "") or chats):
                spaces.append({"space": space, "main": main if visible else None, "chats": chats})
        if not spaces and (not self.owner or space_filter is not None or chat_filter is not None):
            return None
        return {"block": name, "title": block.manifest.title, "caps": {**asdict(caps), "direct_only": caps.direct_only}, "spaces": spaces}

    def status(self, block: str | None = None, space: str | None = None, chat: str | None = None) -> dict[str, Any]:
        return {"blocks": [entry for name, provider in sorted(self.core.blocks.items())
                           if (block is None or block == name) and isinstance(getattr(provider, "caps", None), ChannelCaps)
                           and (entry := self._entry(provider, space, chat)) is not None],
                "targets": self.target_choices() if self.owner else []}

    def set(self, block: str, space: str, chat: str, target: str) -> dict[str, Any]:
        if not self.owner:
            raise PermissionError("Only the owner can set a main agent.")
        provider = self.core.blocks.get(block)
        if not isinstance(getattr(provider, "caps", None), ChannelCaps):
            raise ValueError("Choose a chat block.")
        if space not in self._spaces(provider):
            raise ValueError("Choose a space from chat_main.")
        if len(chat) > 256 or any(c.isspace() or not c.isprintable() for c in chat):
            raise ValueError("Choose a chat ID or leave chat empty for the space.")
        if provider.caps.direct_only:
            chat = ""
        address = ""
        if target:
            row = self.by_address.get(target) or self.slugs.get(target.casefold()) or self._candidates(provider).get(target.casefold())
            if row is None or row["block"] == block or not self._selectable(row):
                raise ValueError("Choose a target from targets.")
            address = row["address"]
        RoutingStore(self.core.store).set_main(block, space, chat, address, self.principal.source)
        self.core.audit.record(origin=self.principal.origin, source=self.principal.source, client=self.principal.client_id,
                               destination=block, action="chat_main_set", outcome="ok", target=f"{space}/{chat}",
                               detail=address or "clear")
        return self._entry(provider)
