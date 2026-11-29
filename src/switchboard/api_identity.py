"""Display identities for recorded console actors."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal, NotRequired, TypedDict

from .agents import PRESETS
from .api_display import display_name
from .targets import SLUG_RE

if TYPE_CHECKING:
    from .core import Switchboard


class Registrant(TypedDict):
    kind: Literal["owner", "delegate", "agent", "person", "service"]
    name: NotRequired[str]
    mark: NotRequired[str]


_SERVICES = {"auto": "SwB", "config": "Config", "startup": "SwB", "system": "SwB"}


def is_owner_source(source: str | None) -> bool:
    return bool(source and (source.partition(":")[0] in ("admin", "owner", "owner_session", "you") or source == "key:owner"))


def registrant(core: Switchboard, source: str | None, *, legacy_delegate: bool = False) -> Registrant | None:
    if not source or source == "-":
        return None
    if is_owner_source(source):
        return {"kind": "owner"}
    kind, sep, actor = source.partition(":")
    if kind in _SERVICES or kind == "service":
        name = display_name(actor) if sep else None
        return {"kind": "service", "name": name or _SERVICES.get(kind, "SwB")}
    if kind == "person":
        name = display_name(actor)
        return {"kind": "person", **({"name": name} if name else {})}
    if sep and kind not in ("agent", "capability", "companion", "connect", "delegate", "inbox_key", "key", "oauth"):
        return None
    name = actor if sep else kind
    delegate = kind in ("capability", "delegate", "key", "oauth") if sep else legacy_delegate
    result: Registrant = {"kind": "agent"}
    if not SLUG_RE.fullmatch(name):
        if label := display_name(name):
            result["name"] = label
        return result

    preset = (core.cfg.agents or {}).get(name) or {}
    mark = str(preset.get("preset") or name)
    known = PRESETS.get(mark)
    if known or (mark == "capy" and mark in core.agents):
        result["mark"] = mark
    if name in core.agents or known:
        if delegate:
            result["kind"] = "delegate"
        label = core.agents.label(name, known.label if known else None)
    elif kind == "oauth" or (delegate and not sep):
        names = core.store.q(
            "SELECT DISTINCT COALESCE(u.name, c.name) AS name FROM oauth_tokens AS t "
            "LEFT JOIN oauth_client_usage AS u ON u.client_id = t.client_id "
            "LEFT JOIN oauth_clients AS c ON c.client_id = t.client_id WHERE t.source = ?",
            (name,),
        )
        label = names[0]["name"] if len(names) == 1 and names[0]["name"] else name
        if label == name and re.fullmatch(r"oauth-[a-f0-9]{12}", name):
            label = None
    else:
        label = name
    if label := display_name(label):
        result["name"] = label
    return result
