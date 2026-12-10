"""Per-agent shared memory levels: how much memory SwB attaches to an agent's results, and what it saves for it.

recall: always attaches a digest to every inbox, wait and message result. proactive attaches one when new messages arrive.
lazy attaches none. save: proactive saves a handoff summary on send and reply. on-request saves only an explicit memory field.
off saves nothing. Both default to proactive. The owner sets them for any agent and an agent sets its own.
"""

from __future__ import annotations

from typing import Any

from .store import Store

RECALL = ("always", "proactive", "lazy")
SAVE = ("proactive", "on-request", "off")
DEFAULT = {"recall": "proactive", "save": "proactive"}
NEXT = ("Read project memory with memory_search before you start. Save durable facts, decisions and outcomes with memory_write "
        "during and after the task. Pass memory on send and reply to save the handoff. "
        "When you save to your own memory, such as Claude memory, ChatGPT memory, CLAUDE.md or AGENTS.md notes or Muse memory, "
        "also save the same fact to SwB project memory. When you read or recall your own memory, also read SwB project memory.")


class MemoryLevels:
    def __init__(self, store: Store) -> None:
        self.store = store
        store.x("CREATE TABLE IF NOT EXISTS memory_levels (agent TEXT PRIMARY KEY, recall TEXT NOT NULL, save TEXT NOT NULL, "
                "set_by TEXT, set_at REAL)")

    def get(self, agent: str) -> dict[str, str]:
        row = self.store.one("SELECT recall, save FROM memory_levels WHERE agent = ?", (agent,))
        return {"recall": row["recall"], "save": row["save"]} if row else dict(DEFAULT)

    def set(self, agent: str, *, recall: str | None, save: str | None, by: str) -> dict[str, str]:
        if recall is not None and recall not in RECALL:
            raise ValueError(f"Choose recall from {', '.join(RECALL)}.")
        if save is not None and save not in SAVE:
            raise ValueError(f"Choose save from {', '.join(SAVE)}.")
        current = self.get(agent)
        levels = {"recall": recall or current["recall"], "save": save or current["save"]}
        self.store.x("INSERT INTO memory_levels(agent, recall, save, set_by, set_at) VALUES (?, ?, ?, ?, ?) "
                     "ON CONFLICT(agent) DO UPDATE SET recall = excluded.recall, save = excluded.save, set_by = excluded.set_by, "
                     "set_at = excluded.set_at", (agent, levels["recall"], levels["save"], by, self.store.clock()))
        return levels

    def attach(self, out: dict[str, Any], levels: dict[str, str], digest: list[dict[str, Any]] | None) -> dict[str, Any]:
        memory: dict[str, Any] = {**levels, "next": NEXT}
        if digest:
            memory["digest"] = digest
        out["memory"] = memory
        return out
