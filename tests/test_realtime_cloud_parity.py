import re
from pathlib import Path

from switchboard.blocks.cloud_session import PRESETS

FACTS = (Path(__file__).parents[1] / "site" / "lib" / "app-facts.ts").read_text()
CLOUD = {"devin": "devin", "tembo": "tembo", "factory": "factory", "hoplite": "hoplite", "boxes": "boxes", "multica": "multica"}
EXISTING = {"capy-captain": "task", "amp": "session", "openclaw": "channel"}


def delivery(app):
    match = re.search(rf"^  '?{re.escape(app)}'?: \['\w+', '(\w+)', '\w+'\],$", FACTS, re.M)
    assert match, app
    return match[1]


def test_cloud_apps_document_their_session_preset():
    for app, preset in CLOUD.items():
        assert preset in PRESETS
        assert delivery(app) == "cloudSession"


def test_managed_apps_document_their_cloud_delivery():
    for app in ("amp-cloud", "antigravity-cloud"):
        assert delivery(app) == "cloudSession"


def test_existing_push_apps_keep_their_delivery():
    for app, value in EXISTING.items():
        assert delivery(app) == value
