import re
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

import switchboard
from conftest import OWNER, STATIC_KEY, base_config, call, payload, rpc
from switchboard import doc_links
from switchboard.doc_links import doc_link, docs_version, rewrite_doc_links

ROOT = Path(__file__).resolve().parents[1]
PLAIN_GUIDE = "https://swb.one/docs/get-started"
GUIDE = "https://swb.one/docs/v8.7/get-started"
ADDRESS = "https://swb.example.com"
SUFFIX = "#swb=https%3A%2F%2Fswb.example.com"


@pytest.fixture(autouse=True)
def server_version(monkeypatch):
    monkeypatch.setattr(switchboard, "__version__", "8.7.6")


@pytest.mark.parametrize(("address", "fragment"), [
    (ADDRESS, "https%3A%2F%2Fswb.example.com"),
    (ADDRESS + "/", "https%3A%2F%2Fswb.example.com"),
    ("https://swb.example.com:8870", "https%3A%2F%2Fswb.example.com%3A8870"),
    ("http://localhost:8870", "http%3A%2F%2Flocalhost%3A8870"),
    ("http://127.0.0.1", "http%3A%2F%2F127.0.0.1"),
    ("http://[::1]:8870", "http%3A%2F%2F%5B%3A%3A1%5D%3A8870"),
    ("https://[2001:db8::1]", "https%3A%2F%2F%5B2001%3Adb8%3A%3A1%5D"),
    ("https://münchen.example", "https%3A%2F%2Fm%C3%BCnchen.example"),
])
def test_doc_link_accepts_valid_origins(address, fragment):
    assert doc_link("get-started", address) == f"{GUIDE}#swb={fragment}"


@pytest.mark.parametrize(("address", "suffix"), [(ADDRESS, f"&{SUFFIX[1:]}"), (None, ""), ("http://example.com", "")])
def test_doc_link_preserves_the_heading_anchor(address, suffix):
    assert doc_link("deploy#fly", address) == f"https://swb.one/docs/v8.7/deploy#fly{suffix}"


@pytest.mark.parametrize("address", [
    None,
    "",
    "http://example.com",
    "https://user:password@example.com",
    "https://@example.com",
    "https://example.com?query=value",
    "https://example.com?",
    "https://example.com#fragment",
    "https://example.com#",
    "https://example.com/setup",
    "https://example.com//",
    "javascript:alert(1)",
    "https:///example.com",
    " https://example.com",
    "https://exam ple.com",
    "https://exam\nple.com",
    "https://exam\x85ple.com",
    "https://example.com\\other.test",
    "https://example..com",
    "https://-example.com",
    "https://example.com:",
    "https://example.com:65536",
    "https://[::1]extra",
    "https://[fe80::1%25en0]",
])
def test_invalid_origins_leave_links_without_an_origin(address):
    assert doc_link("get-started", address) == GUIDE
    assert rewrite_doc_links(f"Read {PLAIN_GUIDE}.", address) == f"Read {GUIDE}."


def test_rewrite_is_idempotent_and_keeps_trailing_punctuation():
    text = f"Read {PLAIN_GUIDE}. ([setup]({PLAIN_GUIDE})), then `{PLAIN_GUIDE}`, or <{PLAIN_GUIDE}>."
    link = GUIDE + SUFFIX
    rewritten = f"Read {link}. ([setup]({link})), then `{link}`, or <{link}>."
    assert rewrite_doc_links(text, ADDRESS) == rewritten
    assert rewrite_doc_links(rewritten, ADDRESS) == rewritten


def test_rewrite_preserves_the_query_in_a_docs_link():
    assert rewrite_doc_links(f"{PLAIN_GUIDE}?agents=(claude).", ADDRESS) == f"{GUIDE}?agents=(claude){SUFFIX}."
    assert rewrite_doc_links(f"Docs:{PLAIN_GUIDE}") == f"Docs:{GUIDE}"


@pytest.mark.parametrize("app", ["orca", "maestro", "vibe-kanban", "muse-code"])
def test_native_ade_setup_links_use_the_current_guide(app):
    current = f"https://swb.one/fr/docs/setup/{app}"
    assert doc_link(f"setup/{app}", ADDRESS, lang="fr") == current + SUFFIX
    assert rewrite_doc_links(f"[Guide](/fr/docs/setup/{app})", ADDRESS) == f"[Guide]({current}{SUFFIX})"
    assert rewrite_doc_links(current, version="1.0") == f"https://swb.one/fr/docs/v1.0/setup/{app}"


@pytest.mark.parametrize("url", [
    f"{GUIDE}#existing",
    f"{GUIDE}#",
    "https://swb.one.evil.test/docs/get-started",
    "https://example.com/de/docs/get-started",
    f"https://example.com/redirect?url={PLAIN_GUIDE}",
    f"https://example.com/redirect?url=({PLAIN_GUIDE})",
    f"https://[2001:db8::1]/redirect?url={PLAIN_GUIDE}",
    "https://swb.one/prompts/setup.md",
    "https://swb.one/docs-tools",
])
def test_rewrite_leaves_existing_fragments_and_other_urls_alone(url):
    assert rewrite_doc_links(f"Read {url}.", ADDRESS) == f"Read {url}."


@pytest.mark.parametrize(("original", "pinned"), [
    ("https://swb.one/docs", "https://swb.one/docs/v8.7"),
    ("https://swb.one/en/docs/get-started", GUIDE),
    (f"{PLAIN_GUIDE}{SUFFIX}", f"{GUIDE}{SUFFIX}"),
    (f"{PLAIN_GUIDE}#get-started&{SUFFIX[1:]}", f"{GUIDE}#get-started&{SUFFIX[1:]}"),
    ("https://swb.one/de/docs/v1.0/get-started", "https://swb.one/de/docs/v8.7/get-started"),
    ("https://swb.one/ja/docs/1.0/get-started", "https://swb.one/ja/docs/v8.7/get-started"),
    ("/zh-Hans/docs/connect#sign-in", "https://swb.one/zh-Hans/docs/v8.7/connect#sign-in"),
])
def test_rewrite_pins_floating_and_other_versions_preserving_locale_and_fragment(original, pinned):
    assert rewrite_doc_links(f"[Guide]({original})") == f"[Guide]({pinned})"


def test_doc_link_can_localize_and_rewrite_can_use_an_explicit_build_version():
    assert doc_link("setup/claude", ADDRESS, lang="zh-Hant") == f"https://swb.one/zh-Hant/docs/v8.7/setup/claude{SUFFIX}"
    assert rewrite_doc_links(PLAIN_GUIDE, version="1.0") == "https://swb.one/docs/v1.0/get-started"


def test_docs_version_uses_major_minor_for_canaries(monkeypatch):
    monkeypatch.setattr(switchboard, "__version__", "2.14.0-canary+abc")
    assert docs_version() == "2.14"


def test_unknown_version_reads_the_packaged_version(monkeypatch, tmp_path):
    monkeypatch.setattr(switchboard, "__version__", "unknown")
    (tmp_path / "_project_version.txt").write_text("3.5.7\n", encoding="utf-8")
    monkeypatch.setattr(doc_links, "files", lambda _: tmp_path)
    doc_links._project_version.cache_clear()
    try:
        assert docs_version() == "3.5"
    finally:
        doc_links._project_version.cache_clear()


def test_unknown_version_reads_pyproject_in_a_source_checkout(monkeypatch):
    monkeypatch.setattr(switchboard, "__version__", "unknown")
    project_version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert docs_version() == ".".join(project_version.split(".")[:2])


def _assert_docs_target(url: str, latest: str) -> None:
    parts = urlsplit(url)
    path = re.fullmatch(r"(?:/(?P<lang>[a-zA-Z-]+))?/docs/v(?P<version>\d+\.\d+)(?:/(?P<slug>.*))?", parts.path)
    assert path, url
    root = ROOT / "docs"
    snapshot = root / "versions" / path["version"]
    if snapshot.is_dir() or path["version"] != latest:
        root = snapshot
    directory = root / (path["lang"] or "en")
    slug = (path["slug"] or "").strip("/").removesuffix(".mdx")
    page = directory / f"{slug}.mdx" if slug else directory / "index.mdx"
    if slug and not page.is_file():
        page = directory / slug / "index.mdx"
    if not page.is_file() and re.fullmatch(r"setup/[^/]+", slug):
        page = ROOT / "docs" / (path["lang"] or "en") / f"{slug}.mdx"
    assert page.is_file(), f"{url} has no page at {page}"
    anchor = unquote(parts.fragment.split("&", 1)[0])
    if anchor and not anchor.startswith("swb="):
        text = re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[`~]*[^\S\n]*$", "",
                      page.read_text(encoding="utf-8"), flags=re.MULTILINE | re.DOTALL)
        headings = re.findall(r"^ {0,3}#{1,6} +(.+?) *#* *$", text, re.MULTILINE)
        ids = []
        for title in headings:
            explicit = re.search(r"\[#([^\]]+)\]$", title)
            ids.append(explicit[1] if explicit else re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-"))
        assert anchor in ids, f"{url} has no heading #{anchor} in {page}"


@pytest.mark.parametrize("reported", ["19.27.3", "current"])
def test_emitted_agent_docs_links_match_server_version_and_resolve(make, monkeypatch, reported):
    versions_source = (ROOT / "site/lib/docs-version.ts").read_text(encoding="utf-8")
    latest = re.search(r"latestDocsVersion\s*=\s*['\"](\d+\.\d+)['\"]", versions_source)[1]
    version = latest if reported == "current" else "19.27"
    monkeypatch.setattr(switchboard, "__version__", f"{latest}.0" if reported == "current" else reported)
    _, client = make(config=base_config(version=2, blocks={"mcp": {}, "muse": {}}, public_url="http://localhost:8000"))
    initialization = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}
    instructions = rpc(client, STATIC_KEY, "initialize", initialization).json()["result"]["instructions"]
    setup = client.get("/api/agents/setup", headers=OWNER).json()
    guidance = payload(call(client, STATIC_KEY, "swb_guide", {"trigger": "setup", "include_docs": True}))
    assert setup["docs_version"] == guidance["docs_version"] == version
    texts = [instructions, guidance["text"], *guidance["docs"].values(), *setup["prompts"].values()]
    for name in setup["prompts"]:
        prompt = rpc(client, STATIC_KEY, "prompts/get", {"name": f"setup-{name}"}).json()["result"]["messages"][0]
        resource = rpc(client, STATIC_KEY, "resources/read", {"uri": f"swb://setup/{name}"}).json()["result"]["contents"][0]
        console = client.get(f"/api/prompts/{name}", headers=OWNER)
        assert console.status_code == 200, name
        assert prompt["content"]["text"] == resource["text"] == setup["prompts"][name] == console.text
    texts.extend([
        payload(call(client, STATIC_KEY, "connect", {"what": "cloudflare"}))["next"][0]["link"],
        payload(call(client, STATIC_KEY, "connect", {"what": "claude"}))["next"][0]["do"],
        *payload(call(client, STATIC_KEY, "switchboard_status", {}))["problems"],
        doc_link("get-started", ADDRESS, lang="zh-Hans"),
    ])
    links = {
        url.rstrip(".,;:!?。，；！？") for text in texts
        for url in re.findall(r"""https://swb\.one(?:/[a-zA-Z-]+)?/docs\b[^\s<>()\[\]"'`]*""", text)
    }
    assert len(links) > 10
    for url in links:
        if live := re.fullmatch(r"/docs/(setup/(?:orca|maestro|vibe-kanban|muse-code))", urlsplit(url).path):
            assert (ROOT / "docs/en" / f"{live[1]}.mdx").is_file()
            continue
        assert re.search(rf"/docs/v{re.escape(version)}(?:[/#?]|$)", url), url
        if reported == "current":
            _assert_docs_target(url, latest)
