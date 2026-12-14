"""Track the verified requester behind agent messages and deliveries."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Iterable

from .config import DEFAULT_THIRD_PARTY_WINDOW_SECONDS
from .store import Store, dumps
from .trust import FramedText, Hop, acts_for_owner, frame_sender, memory_label

if TYPE_CHECKING:
    from .auth import Principal

AGENT_KINDS = frozenset({"key", "oauth", "connect", "companion", "block", "service", "inbox_key"})
MAX_HOPS = 8


def hop(id: str, label: str, origin: str, trust: str) -> Hop:
    return {"id": memory_label(id)[:180], "label": memory_label(label)[:180],
            "origin": memory_label(origin)[:180], "trust": trust}


def chain_fields(chain: list[Hop]) -> dict[str, Any]:
    return {"requester": chain[0], "chain": chain if len(chain) <= MAX_HOPS else [chain[0], *chain[-(MAX_HOPS - 1):]]}


def third_party(chain: list[Hop]) -> bool:
    return any(not acts_for_owner(actor["trust"]) for actor in chain)


def source_hop(sender: dict[str, Any], trust: str, fallback: str = "") -> Hop:
    platform = sender.get("kind") or sender.get("origin") or sender.get("block") or fallback
    user = sender.get("user") or sender.get("author_id") or sender.get("id") or sender.get("agent") or platform or "unknown"
    label = sender.get("user_name") or sender.get("author") or sender.get("label") or user
    space = sender.get("workspace") or sender.get("space") or ""
    name = sender.get("channel_name")
    channel = f"#{name}" if name else sender.get("channel", "")
    platform = "Slack" if platform == "slack" else "GitHub" if platform == "github" else platform
    location = f"{space}/{channel}" if space and channel else space or channel
    origin = " ".join(filter(None, (platform, location)))
    return hop(str(user), str(label), origin, trust)


def item_chain(data: dict[str, Any]) -> list[Hop]:
    if chain := data.get("chain"):
        return chain
    sender = data.get("from")
    sender = sender if isinstance(sender, dict) else {}
    if chain := sender.get("chain"):
        return chain
    trust = data.get("trust") or sender.get("trust")
    if trust in ("owner", "owner-agent", "known", "external", "agent"):
        display = data.get("display_from") or sender
        return [source_hop(display, trust, data.get("destination", ""))]
    return []


def handle_chain(record: dict[str, Any] | None) -> list[Hop]:
    if record is None:
        return []
    return record["meta"].get("third_party_context") or item_chain(record["meta"])


def frame_delivery(text: str, sender: dict[str, Any], where: str = "") -> tuple[str, str]:
    return frame_sender(text, sender["label"], sender["agent"], where, trust=sender["trust"], requester=sender.get("requester"))


class Provenance:
    def __init__(self, store: Store, window: int = DEFAULT_THIRD_PARTY_WINDOW_SECONDS):
        self.store = store
        self.window = window
        store.x("""CREATE TABLE IF NOT EXISTS provenance_triggers (
            source TEXT NOT NULL, third_party INTEGER NOT NULL, at REAL NOT NULL, chain TEXT NOT NULL,
            PRIMARY KEY (source, third_party))""")

    def third_party_trigger(self, source: str) -> dict[str, Any] | None:
        row = self.store.one("SELECT at, chain FROM provenance_triggers WHERE source = ? AND third_party = 1 AND at > ?",
                             (source, self.store.clock() - self.window))
        return {"source": source, "at": row["at"], **chain_fields(json.loads(row["chain"]))} if row is not None else None

    def delivered(self, source: str, items: Iterable[dict[str, Any]]) -> None:
        latest: dict[bool, list[Hop]] = {}
        external = False
        for item in items:
            if chain := item_chain(item):
                external = third_party(chain)
                latest[external] = chain_fields(chain)["chain"]
        if not latest:
            return
        def save(db: Any) -> None:
            now = self.store.clock()
            for is_external, chain in latest.items():
                db.execute("""INSERT INTO provenance_triggers VALUES (?, ?, ?, ?) ON CONFLICT(source, third_party)
                    DO UPDATE SET at = excluded.at, chain = excluded.chain""", (source, is_external, now, dumps(chain)))
            if external:
                db.execute("DELETE FROM provenance_triggers WHERE source = ? AND third_party = 0", (source,))

        self.store.tx(save)

    def sender(self, principal: Principal, label: str, text: str, *, meta: dict[str, Any] | None = None,
               record: dict[str, Any] | None = None, chat_owner: bool = False) -> dict[str, Any]:
        out = {"kind": "agent", "agent": principal.source, "label": label,
               "auth": principal.kind, "client_id": principal.client_id, "origin": principal.origin}
        fields = meta or {}
        if principal.kind not in AGENT_KINDS:
            who = principal.visibility_who
            owner = principal.kind == "owner_session" or chat_owner
            trust = "owner" if owner and not isinstance(text, FramedText) else "known" if principal.trust == "known" else "external"
            display = fields.get("display_from") or {"kind": principal.kind, "origin": principal.origin,
                       "user": who.id if who else principal.source, "space": who.workspace if who else "", "label": label}
            return {**out, "trust": trust, **chain_fields([source_hop(display, trust)])}

        active = self.third_party_trigger(principal.source)
        chain = handle_chain(record)
        if active is not None:
            chain = active["chain"]
        elif not chain and principal.kind in ("key", "oauth", "connect") and principal.trust in ("known", "external"):
            chain = [hop(principal.source, label, principal.origin, principal.trust)]
        owner_key = principal.kind == "key" and principal.source == "owner" and principal.is_unrestricted_owner
        trust = "agent" if third_party(chain) or isinstance(text, FramedText) else "owner" if owner_key else "owner-agent"
        actor = hop(principal.source, label, principal.origin, trust)
        if not chain:
            if trust == "owner-agent":
                owner = self.store.one("SELECT chain FROM provenance_triggers WHERE source = ? AND third_party = 0", (principal.source,))
                if owner is not None and (root := json.loads(owner["chain"])[0])["trust"] == "owner":
                    chain = [root]
            elif trust == "agent":
                chain = [hop(principal.source, label, principal.origin, "external")]
        return {**out, "trust": trust, **chain_fields([*chain, actor])}
