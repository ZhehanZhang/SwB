import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.testclient import TestClient
from switchboard.app import create_app
from switchboard.core import Switchboard

from driver import Api, initialize_owner, snapshot


def main():
    origin = "http://127.0.0.1"
    owner = secrets.token_hex(32)
    code = secrets.token_hex(32)
    env = {"SWB_KEY_OWNER": owner, "SWB_SETUP_CODE": code, "SWB_PUBLIC_URL": origin}
    with TemporaryDirectory(prefix="swb-emitted-docs-") as directory:
        root = Path(directory)
        config = root / "config.yaml"
        config.write_text("{}\n", encoding="utf-8")
        core = Switchboard(config_path=config, data_dir=root / "data", env=env)
        client = TestClient(create_app(core), base_url=origin, follow_redirects=False)
        with Api(origin, origin, owner, client=client) as api:
            initialize_owner(api, code)
            links = snapshot(api, {"owner": owner})["docs"]
    print(json.dumps(links))


if __name__ == "__main__":
    main()
