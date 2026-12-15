from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .audit import iso

if TYPE_CHECKING:
    from .core import Switchboard


WAKE_REASONS = frozenset({
    "attempt cancelled", "cancelled in flight", "connect_failed", "credentials_rejected", "credentials_unavailable",
    "daily cap reached", "expired in-flight lease", "http_refused", "provider error", "provider_error",
    "provider refused the wake", "rate_limited", "request_unconfirmed", "wake out of scope",
})

_SELF_ADDRESSED_OWNER_ITEM = """json_extract(h.meta, '$.for_owner') IS 1
    AND (h.owner = h.ref OR h.owner IS json_extract(h.meta, '$.from.agent'))"""
_CANDIDATE = f"""h.destination = 'mailbox' AND h.status = 'delivered' AND h.owner != 'switchboard'
    AND CASE WHEN json_valid(h.meta) AND json_valid(h.state) THEN
    json_extract(h.meta, '$.owner_archived') IS NOT 1
    AND json_extract(h.meta, '$.notice') IS NULL
    AND json_extract(h.state, '$.routine') IS NULL
    AND json_extract(h.state, '$.routine_wake') IS NOT 'fired'
    AND json_extract(h.state, '$.delivery_picked_up') IS NOT 1
    ELSE 0 END
    AND CASE WHEN json_valid(h.meta) THEN NOT ({_SELF_ADDRESSED_OWNER_ITEM}) ELSE 0 END"""
_CANDIDATE_TABLE = "handles h INDEXED BY handles_delivery_unpicked"
_FIRST_ITEM = """JOIN inbox i ON i.id = (
    SELECT id FROM inbox WHERE handle = h.handle AND owner = h.owner
        AND destination = 'mailbox' AND kind != 'context' ORDER BY id LIMIT 1
)"""
_PICKED_UP = """(EXISTS (SELECT 1 FROM inbox_cursors c WHERE c.owner = i.owner
    AND c.handle IN ('*', h.handle) AND c.cursor >= i.id)
    OR EXISTS (SELECT 1 FROM inbox_push_receipts r WHERE r.item_id = i.id))"""


def compact_pickups(core: Switchboard) -> None:
    core.store.n(f"""UPDATE handles SET state = json_set(state, '$.delivery_picked_up', 1)
        WHERE handle IN (SELECT h.handle FROM {_CANDIDATE_TABLE} {_FIRST_ITEM} WHERE {_CANDIDATE} AND {_PICKED_UP})""")


def uncollected_wake_failures(core: Switchboard) -> set[str]:
    rows = core.store.q(f"""SELECT DISTINCT h.owner FROM {_CANDIDATE_TABLE} {_FIRST_ITEM} WHERE {_CANDIDATE}
        AND json_extract(h.state, '$.routine_wake') IN ('failed', 'ambiguous')
        AND COALESCE(json_extract(h.state, '$.routine_wake_reason'), '') NOT IN ('attempt cancelled', 'credentials_rejected')
        AND NOT {_PICKED_UP}""")
    return {row["owner"] for row in rows}


def stuck_handles(core: Switchboard, *, handle: str | None = None) -> list[dict[str, Any]]:
    now = core.clock()
    cutoff = now - core.cfg.stuck_handle_s
    only_handle = " AND h.handle = ?" if handle is not None else ""
    candidates = "handles h" if handle is not None else _CANDIDATE_TABLE
    args = (now, cutoff, cutoff, handle) if handle is not None else (now, cutoff, cutoff)
    rows = core.store.q(f"""
        SELECT h.handle, h.owner AS agent, h.project, CAST(? - i.at AS INTEGER) AS age,
            CASE json_extract(h.state, '$.routine_wake')
                WHEN 'pending' THEN 'wake_pending'
                WHEN 'failed' THEN 'wake_failed'
                WHEN 'ambiguous' THEN 'wake_ambiguous'
                WHEN 'skipped' THEN 'wake_out_of_scope'
                ELSE CASE WHEN json_extract(h.state, '$.inbox_listener_failed') = 1
                    THEN 'inbox_listener_failed' ELSE 'no_pickup' END
            END AS reason
        FROM {candidates} {_FIRST_ITEM}
        WHERE {_CANDIDATE} AND h.created_at <= ? AND i.at <= ? AND NOT {_PICKED_UP}
            AND json_extract(h.state, '$.routine_wake') IS NOT 'queued'
            {only_handle}
        ORDER BY i.at, h.handle
    """, args)
    return [dict(row) for row in rows]


def record_push(core: Switchboard, item_id: int, transport: str, *, digest_count: int | None = None) -> None:
    core.store.x("""INSERT INTO inbox_push_receipts (item_id, transport, at)
        SELECT id, ?, ? FROM inbox WHERE id = ? AND destination = 'mailbox' AND kind != 'context'
            AND (? != 'poll' OR kind != 'watch_digest' OR json_extract(data, '$.count') = ?)
        ON CONFLICT(item_id, transport) DO NOTHING""", (transport, core.clock(), item_id, transport, digest_count))


def push_receipts(core: Switchboard, handle: str) -> list[dict[str, Any]]:
    rows = core.store.q("""SELECT r.transport, r.at FROM inbox_push_receipts r JOIN inbox i ON i.id = r.item_id
        WHERE i.handle = ? ORDER BY r.at, r.transport""", (handle,))
    return [{"transport": row["transport"], "at": iso(row["at"])} for row in rows]

SYSTEM_SOURCE = "switchboard"
_LEGACY_BASELINE = "delivery.legacy_baseline"


def reader_paths(core: Switchboard, agent: str, project: str | None = None) -> list[str]:
    """The ways a mailbox message to agent can reach it: a routine wake or a credential that can read the inbox."""
    if not agent or agent in ("owner", SYSTEM_SOURCE):
        return []
    paths = ["routine"] if core.wake_target(agent, project) else []
    local = next((block for block in core.blocks.values() if block.manifest.id == "local"), None)
    if core.companions._webhook_route(agent) or (local is not None and local.recognizes_agent(agent)):
        paths.append("companion")
    if not core.owner_delivery.can_read(agent, project):
        return paths
    if agent in core.mailbox_credentials():
        paths.append("credential")
    if core.store.one("""SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'mcp_event_subscriptions'""") and core.store.one(
            "SELECT 1 FROM mcp_event_subscriptions WHERE mailbox = ? AND active = 1 AND refresh_before > ?", (agent, core.clock())):
        paths.append("mcp_events")
    return paths


def send_only(core: Switchboard, agent: str) -> bool:
    tools = core.cfg.key_tools.get(agent)
    return tools is not None and "inbox" not in tools and "wait" not in tools and agent in core.mailbox_credentials()


def close_legacy_deliveries(core: Switchboard) -> int:
    """Once per database, close the mailbox deliveries and delivery notices that predate agent-first notices.
    Each one goes to the audit log, and nobody gets a notice."""
    if core.store.one("SELECT 1 FROM settings WHERE key = ?", (_LEGACY_BASELINE,)):
        return 0
    rows = core.store.q(f"SELECT h.handle, h.owner FROM {_CANDIDATE_TABLE} {_FIRST_ITEM} WHERE {_CANDIDATE} AND NOT {_PICKED_UP}")
    notices = "active = 1 AND (key LIKE 'stuck:%' OR key LIKE 'routine-wake:%')"

    def write(db) -> list[str]:
        now = core.clock()
        db.executemany("""UPDATE handles SET state = json_set(state, '$.delivery_picked_up', 1, '$.delivery_closed', 'legacy')
            WHERE handle = ?""", [(row["handle"],) for row in rows])
        keys = [row["key"] for row in db.execute(f"SELECT key FROM owner_notices WHERE {notices}")]
        db.execute(f"UPDATE owner_notices SET active = 0, at = ? WHERE {notices}", (now,))
        db.execute("INSERT INTO settings (key, value, updated_at, updated_by) VALUES (?, ?, ?, 'system')",
                   (_LEGACY_BASELINE, str(len(rows)), now))
        return keys

    for key in core.store.tx(write):
        core.audit.record(origin="system", source=SYSTEM_SOURCE, client="", destination="mailbox", action="owner_notice_closed",
                          outcome="ok", target="owner", detail=f"{key} legacy baseline")
    for row in rows:
        core.audit.record(origin="system", source=SYSTEM_SOURCE, client="", destination="mailbox", action="delivery_closed",
                          outcome="ok", target=row["owner"], ref=row["handle"], detail="legacy baseline")
    return len(rows)


_CAUSES = {
    "no_pickup": "The message waits in the mailbox. The connection of {agent} has yet to read it.",
    "wake_pending": "A routine wake started and is still open.",
    "wake_failed": "The routine wake failed.",
    "wake_ambiguous": "The result of the routine wake is unknown. The routine possibly started.",
    "wake_out_of_scope": "The routine is outside the project scope of the message.",
    "inbox_listener_failed": "The SwB push to the connection of {agent} failed.",
}
_ROUTINE_STEPS = ("Call routine_list. Make sure that the routine {routine} has a valid token.",
                  "To replace the routine, call routine_remove. Then call routine_add with a new token.")
_STEPS = {
    "no_pickup": ("Make sure that each session calls inbox when it starts.",),
    "wake_pending": _ROUTINE_STEPS,
    "wake_failed": _ROUTINE_STEPS,
    "wake_ambiguous": ("Look in the routine history for a run that started at {attempt}.", *_ROUTINE_STEPS),
    "wake_out_of_scope": ("Call routine_list to see the project of each routine.",
                          "Call routine_add to add a routine for the project {project}."),
    "inbox_listener_failed": ("SwB keeps the message until you read it.",),
}
NOTICE_REPLY_STEP = "To tell the owner, send a message to owner."
NOTICE_REPORT_STEP = ("When the problem stays after these steps and looks like an SwB bug, call report_issue with the conversation "
                      "as notice. Give the owner the issue_url from the result.")


def _state(core: Switchboard, row: dict[str, Any]) -> dict[str, str]:
    record = core.inbox.handle(row["handle"]) or {"state": {}}
    state = record["state"]
    wake = core.wake_target(row["agent"], row.get("project"))
    attempt = state.get("routine_wake_at")
    return {"handle": row["handle"], "agent": row["agent"], "project": row.get("project") or "general",
            "routine": state.get("routine_wake_target") or (str(wake) if wake else ""),
            "attempt": iso(attempt) if attempt else "", "result": state.get("routine_wake_reason") or state.get("routine_wake") or ""}


def _facts(fields: dict[str, str]) -> list[str]:
    lines = [f"Handle: {fields['handle']}.", f"Agent: {fields['agent']}.", f"Project: {fields['project']}."]
    if fields["routine"]:
        lines.append(f"Routine: {fields['routine']}.")
    if fields["attempt"]:
        lines.append(f"Last wake attempt: {fields['attempt']}, result {fields['result']}.")
    return lines


def _numbered(steps: list[str]) -> list[str]:
    return [f"{n}. {step}" for n, step in enumerate(steps, 1)]


def delivery_notice_texts(core: Switchboard, reason: str, row: dict[str, Any], *, count: int = 1,
                          age: int | None = None) -> tuple[str, str]:
    """The agent's notice and the owner's notice for one delivery problem, in Simplified Technical English."""
    fields = _state(core, row)
    minutes = max(1, core.cfg.stuck_handle_s // 60)
    cause = _CAUSES.get(reason, "The routine wake ended with {result}.").format(**{**fields, "result": reason})
    waiting = f"{count} mailbox messages for {fields['agent']} wait for pickup." if count > 1 else (
        f"A mailbox message for {fields['agent']} waits for pickup.")
    if age is not None:
        waiting += f" The oldest message waits for {age} seconds."
    if reason in WAKE_REASONS:
        waiting = f"The routine wake for {fields['agent']} ended with {reason}."
        cause = "SwB keeps the message in the mailbox."
    steps = [step.format(**fields) for step in _STEPS.get(reason, _ROUTINE_STEPS if fields["routine"] else ())
             if "{routine}" not in step or fields["routine"]]
    agent_steps = ["Call inbox to read your messages. Each message that you read is then complete.",
                   f"Call message_trace with conversation {fields['handle']} to see the route and each delivery result.",
                   *steps, NOTICE_REPORT_STEP, NOTICE_REPLY_STEP]
    agent_text = "\n".join([waiting, cause, *_facts(fields), "Do these steps:", *_numbered(agent_steps),
                            f"SwB tells the owner if the problem continues for {minutes} minutes."])
    paths = reader_paths(core, fields["agent"], row.get("project"))
    only_sends = not paths and send_only(core, fields["agent"])
    if not paths and reason == "no_pickup":
        cause = f"{fields['agent']} can only send messages." if only_sends else waiting_note(core, fields["agent"])
    told = (f"SwB told {fields['agent']} about the problem. The problem continues after {minutes} minutes." if paths else
            f"{fields['agent']} has zero connections that can read its mailbox.")
    owner_steps = ["Run swb routine stuck to see each waiting message.",
                   f"Run swb trace {fields['handle']} to see the route and each delivery result."]
    owner_steps += (["Run swb routine wake --stuck to wake the routines again."] if fields["routine"] else [])
    if only_sends:
        owner_steps.append(f"To let {fields['agent']} read its mailbox, add inbox to auth.key_tools for {fields['agent']}.")
    elif not paths:
        owner_steps.append(f"Connect {fields['agent']} to SwB at {core.base_url}. SwB then delivers the waiting messages.")
    owner_text = "\n".join([waiting, cause, told, *_facts(fields), "Do these steps:", *_numbered(owner_steps)])
    return agent_text, owner_text


def unroutable_reason(core: Switchboard, agent: str, project: str | None, original: dict[str, Any] | None) -> str | None:
    """Why SwB refuses a mailbox message to agent: a reply to a system notice, or a credential that can only send."""
    if agent == SYSTEM_SOURCE and original is not None and (original["meta"].get("from") or {}).get("kind") == "system":
        return ("This conversation is a SwB system notice. Do the steps in the notice to fix the cause. "
                + NOTICE_REPLY_STEP)
    if send_only(core, agent) and not reader_paths(core, agent, project):
        return f"{agent} can only send messages. It can read zero mailbox messages. {NOTICE_REPLY_STEP}"
    return None


def waiting_note(core: Switchboard, agent: str) -> str:
    return (f"{agent} has zero connections that can read its mailbox. SwB keeps the message and delivers it when "
            f"{agent} connects at {core.base_url}.")
