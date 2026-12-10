import json
import re
from pathlib import Path

import pytest
from test_companion_ade import connected, executable, wake
from test_companion_ade import isolated as isolated

from switchboard.companion.caps import CAPABILITIES
from switchboard.companion.caps._ade_manifest import drivers, expand, manifest
from switchboard.companion.caps.ade import AdeCapability

ROOT = Path(__file__).resolve().parents[1]
DRIVERS = {
    "bb": ("ade", "bb"),
    "maestro": ("ade", "maestro"),
    "orchestrator": ("ade", "orchestrator"),
    "paradev": ("ade", "paradev"),
    "traycer": ("ade", "traycer"),
    "openchamber": ("opencode", None),
    "happy": ("happy", None),
}
FALLBACK = {"monocode"}


def facts() -> dict[str, tuple[str, str, str]]:
    text = (ROOT / "site/lib/app-facts.ts").read_text()
    return {app: (connection, delivery, runs) for app, connection, delivery, runs in re.findall(
        r"^  '?([a-z0-9-]+)'?: \['([A-Za-z]+)', '([A-Za-z]+)', '([a-z]+)'\],$", text, re.M)}


@pytest.mark.parametrize("app", sorted(DRIVERS))
def test_documented_session_delivery_has_a_driver(app):
    capability, preset = DRIVERS[app]
    assert facts()[app][1] == ("cloudSession" if app in {"bb", "paradev"} else "session")
    assert capability in CAPABILITIES
    if preset:
        assert preset in drivers()[0]


@pytest.mark.parametrize("app", sorted(FALLBACK))
def test_fallback_apps_keep_inbox_delivery(app):
    assert facts()[app][1] == "inbox"


def test_conductor_keeps_project_delivery():
    assert facts()["conductor"][1] == "projectOrInbox"
    assert (ROOT / "src/switchboard/blocks/conductor/__init__.py").exists()


def schema(**send):
    return {
        "name": "option-ade",
        "available": {"argv": ["option-cli", "--version"]},
        "list": {"argv": ["option-cli", "ls", "--json"], "sessions": "rows", "id": "tab", "name": "title",
                 "dir": "cwd", "state": "state", "states": {"idle": "idle"}, "bind": {"agent": "owner"}},
        "send": {"argv": ["option-cli", "send", "{agent}", "--tab", "{session}",
                          {"option": "--text", "value": "{text}"}], **send},
    }


def test_option_values_expand_into_one_argument():
    driver = manifest(json.dumps(schema(output="none")).encode())
    assert [expand(arg, {"agent": "a1", "session": "t1", "text": "--x y"}) for arg in driver.send.argv[1:]] == [
        "send", "a1", "--tab", "t1", "--text=--x y"]
    assert driver.bind == (("agent", ("owner",)),)


@pytest.mark.parametrize("change, reason", [
    ({"argv": ["option-cli", "{session}", {"option": "-t", "value": "{text}"}]}, "Invalid argv"),
    ({"argv": ["option-cli", "{session}", {"option": "--text", "value": "a{text}"}]}, "Invalid argv"),
    ({"argv": ["option-cli", "{session}", {"option": "--text", "value": "{text}"}], "output": "none",
      "expect": {"ok": True}}, "JSON output"),
    ({"argv": ["option-cli", "{session}", {"option": "--text", "value": "{text}"}], "output": "yaml"}, "JSON output"),
])
def test_option_and_output_validation(change, reason):
    data = schema()
    data["send"] = change
    with pytest.raises(ValueError, match=reason):
        manifest(json.dumps(data).encode())


@pytest.mark.parametrize("name", ["session", "Agent", "x" * 33])
def test_bound_field_names_are_checked(name):
    data = schema(output="none")
    data["list"]["bind"] = {name: "owner"}
    with pytest.raises(ValueError, match="bound fields"):
        manifest(json.dumps(data).encode())


async def test_bound_fields_reach_send_and_plain_output_counts_as_delivered(isolated):
    root, _ = isolated
    log = root / "sent.json"
    (root / "swb" / "ade").mkdir(mode=0o700, parents=True)
    path = root / "swb" / "ade" / "option.json"
    path.write_text(json.dumps(schema(output="none")))
    path.chmod(0o600)
    executable(root, "option-cli", f'''
import json, sys
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
if args == ["ls", "--json"]:
    print(json.dumps({{"rows": [{{"tab": "t1", "owner": "a1", "title": "One", "cwd": "/w/one", "state": "idle"}},
                               {{"tab": "t2", "owner": "-bad", "title": "Two", "cwd": "/w/two", "state": "idle"}}]}}))
    raise SystemExit(0)
open({str(log)!r}, "w").write(json.dumps(args))
print("sent")
''')
    cap = AdeCapability()
    assert cap.available() is None
    async with connected(cap):
        listed = await cap.invoke("list", {}, None)
        assert [row["session"] for row in listed["sessions"]] == ["t1"]
        assert await cap.invoke("prompt", wake("option-ade", "t1", "--hello"), None) == {"delivered": True}
    assert json.loads(log.read_text()) == ["send", "a1", "--tab", "t1", "--text=--hello"]
