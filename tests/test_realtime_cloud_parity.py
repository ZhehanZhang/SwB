import re
from pathlib import Path

from switchboard.blocks.cloud_session import PRESETS

FACTS = (Path(__file__).parents[1] / "site" / "lib" / "app-facts.ts").read_text()
CLOUD = {"devin", "tembo", "factory", "hoplite", "boxes", "multica", "bb", "github-copilot", "paradev"}
EXISTING = {"capy-captain": "task", "amp": "sessionOrCloud", "openclaw": "channel", "cursor": "cloudRun"}


def delivery(app):
    match = re.search(rf"^  '?{re.escape(app)}'?: \['\w+', '(\w+)', '\w+'\],$", FACTS, re.M)
    assert match, app
    return match[1]


def test_cloud_apps_document_their_session_preset():
    assert CLOUD | {"cursor"} == set(PRESETS)
    for app in CLOUD:
        expected = "sessionOrCloud" if app == "github-copilot" else "cloudSession"
        assert delivery(app) == expected, app


def test_antigravity_documents_its_managed_delivery():
    assert delivery("antigravity-cloud") == "cloudSession"


def test_existing_push_apps_keep_their_delivery():
    for app, value in EXISTING.items():
        assert delivery(app) == value
