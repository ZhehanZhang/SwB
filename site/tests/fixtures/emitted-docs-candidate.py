import json
import secrets
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

import switchboard
from starlette.testclient import TestClient

root = Path(__file__).resolve().parents[3]
version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
candidate = "1.1.12"
assert version in {"1.0.0", "1.1.0", "1.1.1", "1.1.2", "1.1.3", "1.1.4", "1.1.5", "1.1.6", "1.1.7", "1.1.8", "1.1.9", "1.1.10", "1.1.11", candidate}, f"Unexpected release source version: {version}"
switchboard.__version__ = candidate

sys.path.insert(0, str(root / "scripts" / "upgrade"))
from contracts import links_in
from driver import Api, initialize_owner, snapshot
from switchboard.app import create_app
from switchboard.auth import Principal
from switchboard.config import RETIRED_BLOCKS, retired_block_warning
from switchboard.core import Switchboard
from switchboard.guidance import guide_bundle, guide_for


def extra_links(api, core):
    bundle = guide_bundle()
    if version != candidate:
        bundle["docs_version"] = "1.1"
    assert bundle["docs_version"] == "1.1", "Regenerate the guides for SwB 1.1"
    yield from links_in(api.request("GET", "/api/update").json())
    for block in RETIRED_BLOCKS:
        yield from links_in(retired_block_warning(block))
    for agent in ("claude-project", "claude-code", "capy-captain"):
        principal = Principal(agent, agent, "key")
        for trigger in ("setup", "wake", "message", "handoff"):
            guide = guide_for(principal, core.agents, core.projects, core.cfg.public_url, trigger, True)
            assert guide["docs"], "The current guide must include its bundled docs"
            yield from links_in(guide)


origin = "http://127.0.0.1"
owner = secrets.token_hex(32)
code = secrets.token_hex(32)
env = {"SWB_KEY_OWNER": owner, "SWB_SETUP_CODE": code, "SWB_PUBLIC_URL": origin}
with TemporaryDirectory(prefix="swb-candidate-docs-") as directory:
    path = Path(directory)
    config = path / "config.yaml"
    config.write_text("{}\n", encoding="utf-8")
    core = Switchboard(config_path=config, data_dir=path / "data", env=env)
    client = TestClient(create_app(core), base_url=origin, follow_redirects=False)
    with Api(origin, origin, owner, client=client) as api:
        initialize_owner(api, code)
        links = set(snapshot(api, {"owner": owner})["docs"])
        links.update(extra_links(api, core))
print(json.dumps(sorted(links)))
