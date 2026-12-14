from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import CLAUDE_CB, OWNER, STATIC_KEY, consent, consent_csrf, eventually, register, sign_in
from switchboard import web
from switchboard.auth import Client, sha, source_for
from switchboard.backup import prune_database_backups
from switchboard.config import INSTANCE_DB, LEGACY_INSTANCE_DB
from test_mcp_events import Receiver, pending, rpc, send, subscribe, subscription


@pytest.mark.parametrize("tools", [("send",), ("send", "inbox")])
async def test_mailbox_events_require_the_inbox_tool(amake, tools):
    core, client = await amake()
    receiver = Receiver()
    receiver.bind(core)
    core.cfg.key_tools["second"] = tools

    response = await subscribe(client)
    listed = (await rpc(client, "events/list"))["result"]["events"]
    if "inbox" not in tools:
        assert response["error"]["code"] == -32024
        assert not listed and not receiver.calls and subscription(core) is None
        return

    assert response["result"]["id"] == subscription(core)["id"]
    assert listed
    await send(core)
    await eventually(lambda: len(receiver.calls) == 2 and not pending(core))
    assert receiver.calls[-1][1]["data"]["mailbox_id"] == "second"


async def test_existing_subscription_rechecks_tools_before_delivery(amake):
    core, client = await amake()
    receiver = Receiver()
    events = receiver.bind(core)
    core.cfg.key_tools["second"] = ("send", "inbox")
    assert "result" in await subscribe(client)

    async def narrow(host, port):
        core.cfg.key_tools["second"] = ("send",)
        return await receiver.resolve(host, port)

    events.resolver = narrow
    await send(core)
    await eventually(lambda: not subscription(core)["active"] and not pending(core))
    assert len(receiver.calls) == 1
    assert (await subscribe(client))["error"]["code"] == -32024
    assert not (await rpc(client, "events/list"))["result"]["events"]


@pytest.mark.parametrize(("redirect", "source"), [
    ("https://claude.ai.example.test/callback", None),
    (CLAUDE_CB, "claude"),
    ("https://app.allowed.example.test/callback", "owner-mapped"),
])
def test_oauth_consent_shows_declared_name_host_and_mailbox(make, redirect, source):
    core, client = make()
    core.cfg.source_names.update({"claude.ai": "claude", "allowed.example.test": "owner-mapped"})
    if source == "claude":
        core.cfg.source_names.pop("claude.ai")
    client_id = register(client, redirect=redirect, client_name="Claude")["client_id"]
    expected = source or f"claude-{sha(client_id)[:12]}"

    page, _ = consent(client, client_id, redirect=redirect)
    assert page.status_code == 200
    assert "<h1>Connect Claude to SwB</h1>" in page.text
    assert "Self-declared name" in page.text
    assert f"Returns to <code>{urlsplit(redirect).hostname}</code>" in page.text
    assert f"Mailbox <code>agent:{expected}</code>" in page.text
    assert ("/avatars/claude.png" in page.text) == (source == "claude")
    tokens = sign_in(client, redirect=redirect, client_id=client_id)
    assert core.auth.verify_bearer(tokens["access_token"]).source == expected


def test_new_oauth_mailbox_avoids_reserved_names_and_preserves_old_grants(make):
    core, client = make()
    redirect = "https://example.test/callback"
    client_id = register(client, redirect=redirect, client_name="Claude")["client_id"]
    old = core.auth._issue(client_id, core.cfg.resource, "claude")
    page, req = consent(client, client_id, redirect=redirect)
    base = f"claude-{sha(client_id)[:12]}"
    assert f"<code>agent:{base}</code>" in page.text
    core.cfg.source_names["other.example.test"] = base

    stale = client.post("/authorize", data={"req": req, "decision": "approve", "csrf": consent_csrf(page)}, headers=OWNER)
    assert stale.status_code == 400
    new = sign_in(client, redirect=redirect, client_id=client_id)
    assert core.auth.verify_bearer(old["access_token"]).source == "claude"
    assert core.auth.verify_bearer(new["access_token"]).source == f"{base}-2"


def test_custom_app_schemes_do_not_establish_a_preset_host():
    redirect = "example-app://claude.ai/callback"
    client = Client("native-test", [redirect], "none", "Claude", "registered")
    assert source_for(redirect, client, {"claude.ai": "claude"}) == f"claude-{sha(client.client_id)[:12]}"


@pytest.mark.parametrize("headers", [{}, {"Authorization": f"Bearer {STATIC_KEY}"}])
def test_console_inbox_requires_owner_session(make, monkeypatch, tmp_path, headers):
    (tmp_path / "index.html").write_text("<h1>Private console</h1>")
    monkeypatch.setattr(web, "APP_DIST", tmp_path)
    _, client = make()
    response = client.get("/inbox", headers=headers, follow_redirects=False)
    assert response.status_code == 303
    redirect = urlsplit(response.headers["location"])
    assert redirect.path == "/login" and parse_qs(redirect.query)["next"] == ["/inbox"]
    assert "Private console" not in response.text
    assert "Private console" in client.get("/inbox", headers=OWNER).text


def _copy(path: Path, prefix: str, days: int, *, seconds_only: bool = False) -> Path:
    date = datetime.now(timezone.utc) - timedelta(days=days)
    stamp = date.strftime("%Y%m%dT%H%M%SZ" if seconds_only else "%Y%m%dT%H%M%S%fZ")
    file = path / f"{prefix}-{stamp}"
    file.touch()
    return file


def test_default_backup_retention_only_prunes_recognized_copies(tmp_path):
    live = tmp_path / INSTANCE_DB
    live.write_text("live")
    auto = tmp_path / "backups/auto"
    auto.mkdir(parents=True)
    automatic = [_copy(auto, f"{INSTANCE_DB}.pre-1.1.0", age) for age in range(10)]
    old_update = _copy(tmp_path, f"{INSTANCE_DB}.pre-update", 50)
    newest_update = _copy(tmp_path, f"{INSTANCE_DB}.pre-update", 40)
    old_migration = _copy(tmp_path, f"{INSTANCE_DB}.pre-migration", 60)
    recent_migration = _copy(tmp_path, f"{INSTANCE_DB}.pre-migration", 15)
    newest_migration = _copy(tmp_path, f"{INSTANCE_DB}.pre-migration", 5)
    old_rename = _copy(tmp_path, f"{LEGACY_INSTANCE_DB}.pre-swb", 60, seconds_only=True)
    newest_rename = _copy(tmp_path, f"{LEGACY_INSTANCE_DB}.pre-swb", 31, seconds_only=True)
    unrelated = _copy(auto, f"{INSTANCE_DB}.pre-manual", 100)
    symlink = auto / f"{INSTANCE_DB}.pre-1.1.0-20000101T000000000000Z"
    symlink.symlink_to(live)
    unrelated_dir = auto / f"{INSTANCE_DB}.pre-1.1.0-20000102T000000000000Z"
    unrelated_dir.mkdir()

    prune_database_backups(live)

    assert set(auto.iterdir()) == {*automatic[:7], unrelated, symlink, unrelated_dir}
    assert live.read_text() == symlink.read_text() == "live"
    assert all(path.exists() for path in (newest_update, recent_migration, newest_migration, newest_rename))
    assert not any(path.exists() for path in (old_update, old_migration, old_rename))


def test_configured_backup_retention_runs_on_startup(make, tmp_path):
    root = tmp_path / "data"
    auto = root / "backups/auto"
    auto.mkdir(mode=0o700, parents=True)
    automatic = [_copy(auto, f"{INSTANCE_DB}.pre-unversioned", age) for age in range(4)]
    newest = _copy(root, f"{INSTANCE_DB}.pre-update", 4)
    older = _copy(root, f"{INSTANCE_DB}.pre-update", 5)
    core, _ = make(config={"backup": {"keep": 2, "max_age_days": 3}})
    assert core.cfg.backup_keep == 2 and core.cfg.backup_max_age_days == 3
    assert set(auto.iterdir()) == set(automatic[:2])
    assert newest.exists() and not older.exists()
