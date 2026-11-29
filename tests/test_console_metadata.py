import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import pytest
from starlette.routing import Route
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, base_config, consent, register
from switchboard import web
from switchboard.claims import Field


class BrowserHead(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.in_head = False
        self.links = []
        self.theme_colors = []
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self.in_head = True
        if not self.in_head:
            return
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") in {"icon", "apple-touch-icon", "manifest"}:
            self.links.append((attrs["rel"], attrs["href"]))
        if tag == "meta" and attrs.get("name") == "theme-color":
            self.theme_colors.append((attrs["media"], attrs["content"]))

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False


def check_browser_head(response, status=200):
    assert response.status_code == status, response.url
    assert response.headers["content-type"].startswith("text/html"), response.url
    assert "manifest-src 'self'" in response.headers["content-security-policy"], response.url
    head = BrowserHead(response.text)
    assert sorted(head.theme_colors) == [
        ("(prefers-color-scheme: dark)", "#09090b"),
        ("(prefers-color-scheme: light)", "#ffffff"),
    ], response.url
    assert [(rel, urlsplit(url).path) for rel, url in head.links] == [
        ("icon", "/assets/favicon.ico"),
        ("icon", "/assets/swb.svg"),
        ("apple-touch-icon", "/assets/apple-touch-icon.png"),
        ("manifest", "/assets/site.webmanifest"),
    ], response.url
    versions = {urlsplit(url).query for _, url in head.links}
    assert len(versions) == 1 and re.fullmatch(r"v=[0-9a-f]{16}", next(iter(versions))), response.url
    assert all(url.startswith("/assets/") for _, url in head.links), response.url
    return [url for _, url in head.links]


@pytest.mark.skipif(not (web.APP_DIST / "index.html").is_file(), reason="requires the production Vite build")
def test_built_spa_routes_include_browser_metadata(make, monkeypatch, tmp_path):
    _, client = make()
    links = check_browser_head(client.get("/login"))
    for path in ("/", "/agents", "/agents/client/setup", "/tokens", "/inbox", "/memory", "/audit", "/settings",
                 "/about", "/connections", "/connections/wechat", "/projects/example"):
        assert check_browser_head(client.get(path, headers=OWNER)) == links
    assert check_browser_head(client.get("/connections/wechat", follow_redirects=True)) == links
    monkeypatch.setattr(web, "APP_DIST", tmp_path / "unbuilt")
    assert check_browser_head(client.get("/login")) == links


@pytest.fixture
def unbuilt_console(make, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "APP_DIST", tmp_path / "unbuilt")
    return make(config=base_config(version=2, blocks={"claude-routine": {}, "discord": {"connect": False}}))


def test_server_rendered_console_pages_include_browser_metadata(unbuilt_console):
    core, client = unbuilt_console
    links = check_browser_head(client.get("/login"))
    core.projects.create(slug="sample", name="Sample")
    routine = core.blocks["claude-routine"]
    registration = routine.register(
        fire="trig_01EXAMPLE", claude_project="Sample", project="sample", project_name=None, description=None,
        create_new=False, name=None, primary=None, actor="test",
    )
    token = core.claims.mint("EXAMPLE_TOKEN", PUBLIC)
    group = core.claims.mint_group("Example", [Field("EXAMPLE_ID", "ID", "id")], PUBLIC)
    chat = core.blocks["discord"].claims.open("bot_token", "test")["link"]
    owner_registration = routine.pending(details=True)[0]["registration"]
    for url in (token, group, chat, registration["link"], f"/routines/claim/owner/{owner_registration}"):
        assert check_browser_head(client.get(urlsplit(url).path, headers=OWNER)) == links

    assert check_browser_head(consent(client, register(client)["client_id"])[0]) == links
    assert check_browser_head(client.get("/authorize?client_id=missing"), 400) == links
    csrf = client.get("/auth/session", headers=OWNER).json()["csrf"]
    headers = {**OWNER, "origin": PUBLIC, "x-csrf-token": csrf}
    assert check_browser_head(client.post("/pairing/code", headers=headers, data={"agent": "codex"})) == links
    assert check_browser_head(client.post("/slack/requests/example/approve", headers=headers), 403) == links
    assert check_browser_head(client.get("/claim/unknown"), 410) == links
    assert check_browser_head(client.get("/", headers=OWNER), 503) == links
    assert check_browser_head(client.get("/missing-page", headers={"accept": "text/html"}), 404) == links

    async def fail(request):
        raise RuntimeError("Expected test error")

    client.app.starlette.routes.insert(0, Route("/failed-page", fail))
    error_client = TestClient(client.app, base_url=PUBLIC, raise_server_exceptions=False)
    assert check_browser_head(error_client.get("/failed-page", headers={"accept": "text/html"}), 500) == links


def test_linked_assets_are_public_with_correct_content_types(unbuilt_console):
    _, client = unbuilt_console
    ico, svg, apple, manifest = check_browser_head(client.get("/login"))
    manifest_response = client.get(manifest)
    assert manifest_response.status_code == 200
    assert manifest_response.headers["content-type"] == "application/manifest+json"
    assert manifest_response.json()["name"] == "SwB"
    icons = {urljoin(manifest, icon["src"]): (icon["sizes"], icon["type"]) for icon in manifest_response.json()["icons"]}
    assert icons[svg] == ("any", "image/svg+xml")
    assert icons[apple] == ("180x180", "image/png")
    large = f"/assets/swb-512.png?{urlsplit(manifest).query}"
    assert icons[large] == ("512x512", "image/png")
    assert set(icons) == {svg, apple, large}
    types = {ico: "image/vnd.microsoft.icon", **{url: media_type for url, (_, media_type) in icons.items()}}
    for url, media_type in types.items():
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.headers["content-type"] == media_type, url
        assert response.content, url
