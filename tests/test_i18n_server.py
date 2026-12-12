import json
import re
from pathlib import Path
from string import Formatter
from urllib.parse import urlsplit

import pytest
from conftest import OWNER, PUBLIC, consent, default_env, register
from starlette.testclient import TestClient

from switchboard import web
from switchboard.app import create_app
from switchboard.config import ConfigError, load_config
from switchboard.core import Switchboard
from switchboard.i18n import (
    DEFAULT_LOCALE, LOCALE_COOKIE, LOCALES, catalog, format_number, negotiate_locale, normalize_locale, owner_locale, plural_category,
)
from switchboard.sessions import SESSION_COOKIE

ROOT = Path(__file__).resolve().parents[1]


def test_locale_metadata_matches_glossary():
    glossary = json.loads((ROOT / "docs/i18n/glossary.json").read_text(encoding="utf-8"))
    metadata = json.loads((ROOT / "src/switchboard/locales/_locales.json").read_text(encoding="utf-8"))
    assert metadata == {key: glossary[key] for key in ("locales", "defaultLocale", "cookie", "names")}


@pytest.mark.parametrize(("tag", "expected"), json.loads((ROOT / "tests/fixtures/locale-tags.json").read_text(encoding="utf-8")))
def test_normalize_locale_matches_console(tag, expected):
    assert normalize_locale(tag) == expected
    assert negotiate_locale(tag, None) == (expected or "en")


@pytest.mark.parametrize("locale", LOCALES)
def test_catalog_structure(locale):
    english = catalog(DEFAULT_LOCALE)
    localized = catalog(locale)
    assert english
    assert list(localized) == sorted(localized)
    assert localized.keys() == english.keys()
    for key, text in localized.items():
        assert re.fullmatch(r"[a-z][a-zA-Z0-9]*(?:\.[a-z][a-zA-Z0-9]*)+", key)
        assert isinstance(text, str)
        expected = {field for _, field, _, _ in Formatter().parse(english[key]) if field is not None}
        assert {field for _, field, _, _ in Formatter().parse(text) if field is not None} == expected, key
        if key.endswith(".one"):
            assert key.removesuffix(".one") + ".other" in localized


UNTRANSLATED = json.loads((ROOT / "tests/i18n_server_untranslated.json").read_text(encoding="utf-8"))


def test_untranslated_allowlist_is_valid():
    english = catalog(DEFAULT_LOCALE)
    for key, entry in UNTRANSLATED.items():
        assert key in english, key
        assert entry["reason"].strip(), key
        assert set(entry.get("locales", [])) <= set(LOCALES) - {DEFAULT_LOCALE}, key


@pytest.mark.parametrize("locale", [locale for locale in LOCALES if locale != DEFAULT_LOCALE])
def test_translations_have_no_leftover_english(locale):
    english = catalog(DEFAULT_LOCALE)
    allowed = {key for key, entry in UNTRANSLATED.items() if locale in entry.get("locales", LOCALES)}
    untranslated = [key for key, text in catalog(locale).items() if text == english[key] and key not in allowed
                    and re.search(r"[A-Za-z]", re.sub(r"\{[^}]+\}", "", text))]
    assert not untranslated, f"{locale}: {', '.join(untranslated)}"


@pytest.mark.parametrize(("query", "cookie", "accept", "expected"), [
    (None, "de", "ja", "de"),
    ("es", "de", "ja", "es"),
    (None, None, "zh-TW", "zh-Hant"),
    (None, None, "ZH-hK, fr;q=0.8", "zh-Hant"),
    (None, None, "zh-Hans-CN", "zh-Hans"),
    (None, None, "zh-SG", "zh-Hans"),
    (None, None, "zh", "zh-Hans"),
    ("xx", "xx", "xx", "en"),
    ("xx", "fr", "ja", "fr"),
    (None, None, "es;q=0.3, fr-CA;q=0.9, de;q=0.6", "fr"),
    (None, None, "es;q=0, fr;q=1.1, ko;q=bogus, ja;q=0.1", "ja"),
    (None, None, "fr;q=0.7, ja;q=0.7", "fr"),
    (None, None, "*", "en"),
])
def test_negotiate_locale(query, cookie, accept, expected):
    assert negotiate_locale(query, cookie, accept) == expected


def test_number_format_and_plural():
    assert format_number(12_345, locale="en") == "12,345"
    assert format_number(12_345, locale="de") == "12.345"
    assert format_number(12_345, locale="fr") == "12\u202f345"
    assert format_number(1234, locale="es") == "1234"
    assert [plural_category(locale, 1) for locale in LOCALES] == [
        "one", "other", "other", "one", "one", "one", "other", "other",
    ]
    assert plural_category("en", 0) == "other"
    assert plural_category("fr", 0) == "one"


@pytest.mark.parametrize("base", ["http://localhost", "https://example.test"])
def test_login_uses_request_locale_and_sets_cookie(tmp_path, monkeypatch, base):
    monkeypatch.setattr(web, "APP_DIST", tmp_path / "empty-app")
    core = Switchboard(data_dir=tmp_path / "data", env={})
    with TestClient(create_app(core), base_url=base) as client:
        response = client.get("/login", headers={"Accept-Language": "ja"})
        assert '<html lang="ja">' in response.text
        assert "set-cookie" not in response.headers
        assert "Accept-Language" in response.headers["vary"]
        response = client.get("/login?lang=zh-TW")
        assert '<html lang="zh-Hant">' in response.text
        cookie = response.headers["set-cookie"]
        assert f"{LOCALE_COOKIE}=zh-Hant" in cookie
        assert "Max-Age=31536000" in cookie
        assert "Path=/" in cookie and "SameSite=lax" in cookie
        assert ("Secure" in cookie) == base.startswith("https")
        assert '<html lang="zh-Hant">' in client.get("/login", headers={"Accept-Language": "ja"}).text
        assert owner_locale(core) == "en"


def test_fallback_login_translates_and_escapes_catalog_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "APP_DIST", tmp_path / "empty-app")
    monkeypatch.setitem(catalog("ja"), "pages.login.askForLink", "<Preview>")
    core = Switchboard(data_dir=tmp_path / "data", env={})
    with TestClient(create_app(core)) as client:
        assert "<h1>&lt;Preview&gt;</h1>" in client.get("/login", headers={"Accept-Language": "ja"}).text
        assert "<h1>Ask your agent for a sign-in link</h1>" in client.get("/login").text


def test_claim_error_translates_html_only(make, monkeypatch):
    core, client = make(env={**default_env(), "SWB_KEY_OWNER": "a" * 48})
    path = urlsplit(core.claims.mint("EXAMPLE_ID", PUBLIC, kind="id")).path
    monkeypatch.setitem(catalog("ja"), "pages.claim.numericId", "Use a numeric {term}")
    response = client.post(path, headers={**OWNER, "Accept-Language": "ja"},
                           data={"csrf": core.auth.csrf("owner@example.test"), "token": "invalid"})
    assert response.status_code == 400
    assert "<h1>Use a numeric ID</h1>" in response.text
    response = client.post(path, headers={"Authorization": "Bearer " + "a" * 48,
                                         "Accept": "application/json", "Accept-Language": "ja"},
                           data={"token": "invalid"})
    assert response.json() == {"error": "claim_input", "message": "Enter a numeric ID"}


def test_authorize_and_claim_escape_localized_placeholders(make):
    core, client = make()
    name = "Fixture <script>fixture</script> & partners"
    escaped = "Fixture &lt;script&gt;fixture&lt;/script&gt; &amp; partners"
    core.cfg.source_names["claude.ai"] = "fixture<script>"
    client_id = register(client, client_name=name)["client_id"]
    headers = {**OWNER, "Accept-Language": "ja"}
    authorization, _ = consent(client, client_id, headers=headers)
    path = urlsplit(core.claims.mint("EXAMPLE_TOKEN", PUBLIC, label=name)).path
    claim = client.get(path, headers=headers)
    for response in (authorization, claim):
        assert response.status_code == 200
        assert '<html lang="ja">' in response.text
        assert escaped in response.text
        assert name not in response.text
    assert "<code>agent:fixture&lt;script&gt;</code>" in authorization.text


def test_owner_locale_write_requires_owner_same_origin_and_csrf(make):
    core, client = make()
    path = "/api/settings/locale"
    assert client.post(path, json={"locale": "ja"}, headers={"Origin": PUBLIC}).status_code == 401
    assert client.post(path, json={"locale": "ja"}, headers={**OWNER, "Origin": PUBLIC}).status_code == 403
    headers = {**OWNER, "X-CSRF-Token": client.get("/auth/session", headers=OWNER).json()["csrf"]}
    assert client.post(path, json={"locale": "ja"}, headers={**headers, "Origin": "https://other.example"}).status_code == 403
    assert client.post(path, json={"locale": "pt-BR"}, headers={**headers, "Origin": PUBLIC}).status_code == 400
    assert owner_locale(core) == "en"
    assert client.post(path, json={"locale": "ja-JP"}, headers={**headers, "Origin": PUBLIC}).status_code == 204
    assert owner_locale(core) == "ja"


def test_get_with_lang_and_cookie_does_not_write_owner_locale(make):
    core, client = make()
    headers = {**OWNER, "Origin": PUBLIC, "X-CSRF-Token": client.get("/auth/session", headers=OWNER).json()["csrf"]}
    assert client.post("/api/settings/locale", json={"locale": "fr"}, headers=headers).status_code == 204
    assert client.get("/healthz?lang=ko", headers=OWNER).status_code == 200
    assert client.cookies.get(LOCALE_COOKIE) == "ko"
    assert client.get("/healthz", headers=OWNER).status_code == 200
    assert owner_locale(core) == "fr"


def test_owner_locale_persists_across_restart(tmp_path):
    env = {"SWB_SETUP_CODE": "a" * 64, "SWB_PUBLIC_URL": "https://example.test"}
    data = tmp_path / "data"
    config = tmp_path / "switchboard.yaml"
    config.write_text("version: 2\n", encoding="utf-8")
    core = Switchboard(config, data, env=env)
    with TestClient(create_app(core), base_url=env["SWB_PUBLIC_URL"]) as client:
        client.cookies.set(LOCALE_COOKIE, "fr")
        client.get("/healthz")
        assert owner_locale(core) == "en"
        response = client.post("/auth/setup", json={"code": env["SWB_SETUP_CODE"]},
                               headers={"Origin": env["SWB_PUBLIC_URL"]})
        assert SESSION_COOKIE in response.cookies
        headers = {"Origin": env["SWB_PUBLIC_URL"], "X-CSRF-Token": client.get("/auth/session").json()["csrf"]}
        assert client.post("/api/settings/locale", json={"locale": "ko"}, headers=headers).status_code == 204
        assert owner_locale(core) == "ko"
    core = Switchboard(config, data, env={})
    with TestClient(create_app(core)):
        assert owner_locale(core) == "ko"
    config.write_text("version: 2\nlocale: de\n", encoding="utf-8")
    core = Switchboard(config, data, env={})
    with TestClient(create_app(core)):
        assert owner_locale(core) == "de"
    config.write_text("version: 2\nlocale: xx\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="supported language code"):
        load_config(config, env={})


def test_update_in_agent_mailbox_uses_english_with_non_english_owner(tmp_path, monkeypatch):
    core = Switchboard(data_dir=tmp_path / "data", env={})
    core.cfg.locale = "ko"
    monkeypatch.setitem(catalog("ko"), "owner.update.subject", "Install {product} {version}")
    with TestClient(create_app(core)):
        core.updates._prompt("1.0.1", "manual")
        pending = core.store.one("SELECT p.data, h.title, h.meta FROM owner_delivery_pending p JOIN handles h USING (handle)")
        delivery, meta = json.loads(pending["data"]), json.loads(pending["meta"])
        assert pending["title"] == delivery["subject"] == catalog("en")["owner.update.subject"].format(product="SwB", version="1.0.1")
        assert meta["display_title_key"] == "server.inbox.title.update"
        assert meta["display_title_args"] == {"product": "SwB", "version": "1.0.1"}
        assert not {"display_title_key", "display_title_args"} & delivery.keys()
