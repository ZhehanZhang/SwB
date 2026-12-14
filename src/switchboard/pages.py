"""Server-rendered Switchboard pages."""

from __future__ import annotations

import base64
import hashlib
import html
import math
from importlib import resources
from typing import Any
from urllib.parse import urlencode

from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

from . import USER_AGENT
from .i18n import current_locale, format_number, t, t_html
from .slack.avatar_files import agent_avatar_url

_STATIC = resources.files("switchboard") / "static"
_MATRIX_MARK = (resources.files("switchboard") / "marks" / "matrix.svg").read_text(encoding="utf-8").strip()
_FAVICON = _STATIC / "favicon"
_FAVICON_TYPES = {
    "apple-touch-icon.png": "image/png",
    "favicon.ico": "image/vnd.microsoft.icon",
    "site.webmanifest": "application/manifest+json",
    "swb-512.png": "image/png",
    "swb.svg": "image/svg+xml",
}
_FAVICON_FILES = {name: (_FAVICON / name).read_bytes() for name in sorted(_FAVICON_TYPES)}
_FAVICON_VERSION = hashlib.sha256(b"".join(_FAVICON_FILES.values())).hexdigest()[:16]
_BROWSER_META = (_FAVICON / "metadata.html").read_text(encoding="utf-8").strip().replace(
    "%FAVICON_VERSION%", _FAVICON_VERSION,
)
_FAVICON_FILES["site.webmanifest"] = _FAVICON_FILES["site.webmanifest"].replace(
    b"%FAVICON_VERSION%", _FAVICON_VERSION.encode(),
)
_ASSETS = {
    "claim.css": ("text/css; charset=utf-8", (_STATIC / "claim.css").read_bytes()),
    "console-tokens.css": ("text/css; charset=utf-8", (_STATIC / "console-tokens.css").read_bytes()),
    "theme.js": ("text/javascript; charset=utf-8", (_STATIC / "theme.js").read_bytes()),
    "claim-brand.svg": ("image/svg+xml", (_STATIC / "claim-brand.svg").read_bytes()),
    "claim-connectors.svg": ("image/svg+xml", (_STATIC / "claim-connectors.svg").read_bytes()),
    **{name: ("font/woff2", (_STATIC / "fonts" / name).read_bytes())
       for name in ("inter.woff2", "jetbrains-mono.woff2")},
    **{name: (_FAVICON_TYPES[name], content) for name, content in _FAVICON_FILES.items()},
}

CSP = "default-src 'none'; style-src 'self'; script-src 'self'; font-src 'self'; img-src 'self' data:; manifest-src 'self'; form-action 'self' https: http://localhost:* http://127.0.0.1:*; frame-ancestors 'none'; base-uri 'none'"
CLAIM_CSP = CSP.replace("img-src 'self' data:", "img-src 'self'").replace(
    "form-action 'self' https: http://localhost:* http://127.0.0.1:*", "form-action 'self'",
)
CLAIM_BRAND = '<img class="brand" src="/assets/claim-brand.svg" alt="SwB" width="56" height="56">'
CLAIM_CONNECTORS = {
    "slack": ("Slack", "pages.claim.providerToken"),
    "discord": ("Discord", "pages.claim.providerBotToken"),
    "telegram": ("Telegram", "pages.claim.providerBotToken"),
    "matrix": ("Matrix", "pages.claim.providerAccessToken"),
    "github": ("GitHub", "pages.claim.providerCredential"),
    "chatgpt": ("ChatGPT", ""),
    "gemini": ("Gemini", ""),
    "claude": ("Claude", ""),
    "grok": ("Grok", "pages.claim.providerCredential"),
}

LOGIN_TITLE = "Sign in to SwB"
AUTHORIZE_TITLE = "Connect"
PAIRING_TITLE = "Pairing code"
TOKEN_CLAIM_TITLE = "Save a token"
ROUTINE_CLAIM_TITLE = "Claude routine token"


class PageRoute(Route):
    def __init__(self, path: str, endpoint, title: str, *, methods: list[str]):
        super().__init__(path, endpoint, methods=methods)
        self.title = title


def page(title: str, body: str = "", status: int = 200, *, secondary: str = "", mark: str = "",
         main_attrs: str = "", script: str = "", field_assets: bool = False, csp: str = CSP,
         branded_title: bool = False, referrer_policy: str = "same-origin") -> HTMLResponse:
    form_assets = ('<link rel="stylesheet" href="/claim-assets/claim.css">'
                   '<script src="/claim-assets/claim.js" defer></script>') if field_assets else ""
    context = f'<p class="scope">{secondary}</p>' if secondary else ""
    inline_script = f"<script>{script}</script>" if script else ""
    tab_title = title if branded_title or title.endswith(" SwB") else f"{title} | SwB"
    doc = f"""<!doctype html>
<html lang="{current_locale()}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex, nofollow, noarchive, nosnippet, noimageindex">
<meta name="referrer" content="{referrer_policy}">
{_BROWSER_META}
<title>{html.escape(tab_title)}</title>
<script src="/assets/theme.js"></script>
<link rel="stylesheet" href="/assets/console-tokens.css">
<link rel="stylesheet" href="/assets/claim.css">
{form_assets}
</head><body><main{main_attrs}>
<header><div class="marks">{CLAIM_BRAND}{mark}</div><h1>{html.escape(title)}</h1>{context}</header>
{body}</main>{inline_script}</body></html>"""
    return HTMLResponse(doc, status_code=status, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": referrer_policy,
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": csp,
    })


def message_page(title: str, text: str, status: int) -> HTMLResponse:
    return page(title, status=status, secondary=html.escape(text))


def requester_mark(kind: str) -> str:
    avatar = agent_avatar_url(kind) or ("/avatars/capy.png" if kind == "capy" else None)
    connector = kind.lower().replace("_", "-").partition(":")[0].partition("-")[0]
    mark = (f'<img class="persona-mark" src="{avatar}" alt="" width="56" height="56">' if avatar else
            _MATRIX_MARK if connector == "matrix" else
            f'<svg viewBox="0 0 24 24"><use href="/assets/claim-connectors.svg#{connector if connector in CLAIM_CONNECTORS else "agent"}"/></svg>')
    return f'<span class="requester-tile" data-connector="{connector if connector in CLAIM_CONNECTORS else ""}" aria-hidden="true">{mark}</span>'


CONSENT_JS = """
const approve = document.querySelector('button[name="decision"][value="approve"]');
document.addEventListener("keydown", event => {
  if (event.target !== document.body || event.key !== "Enter" || event.defaultPrevented ||
      event.isComposing || event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  approve.form.requestSubmit(approve);
});
"""


def authorize_page(name: str, host: str, account: str, agent: str, req: str, csrf: str,
                   scopes: tuple[str, ...], address: str) -> HTMLResponse:
    returns = t_html("pages.authorize.returnsTo", host=f"<code>{html.escape(host)}</code>")
    signed_in = html.escape(t("pages.authorize.signedInAs", account=account))
    mailbox = t_html("pages.authorize.mailbox", address=f"<code>{html.escape(address)}</code>")
    declared = f'<span>{html.escape(t("pages.authorize.selfDeclaredName"))}</span> ' if name else ""
    secondary = f'{declared}<span>{returns}</span> <span>{signed_in}</span> <span class="mailbox">{mailbox}</span>'
    scope_icon = ('<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="8" cy="15" r="4"/>'
                  '<path d="m11 12 8-8m-3 3 3 3"/></svg>')
    rows = "".join(f"<li>{scope_icon}<code>{html.escape(scope)}</code></li>" for scope in scopes)
    scopes_label = html.escape(t("pages.authorize.requestedScopes"))
    scope_list = f'<ul class="scopes" aria-label="{scopes_label}">{rows}</ul>' if rows else ""
    body = f"""<form method="post">
<input type="hidden" name="req" value="{html.escape(req)}">
<input type="hidden" name="csrf" value="{html.escape(csrf)}">
{scope_list}
<div class="actions consent-actions">
<button type="submit" class="button primary" name="decision" value="approve">{html.escape(t("pages.authorize.approve"))}</button>
<button type="submit" class="button secondary" name="decision" value="deny" formnovalidate>{html.escape(t("pages.authorize.deny"))}</button>
</div>
</form>"""
    return page(t("pages.authorize.connect", name=name or t("pages.authorize.client", protocol="OAuth"), product="SwB"),
                body, secondary=secondary, mark=requester_mark(agent),
                script=CONSENT_JS, csp=script_policy(CONSENT_JS))


PASSKEY_JS = """
async function post(path, body, csrf, signal) {
  const headers = {"Content-Type": "application/json"};
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const response = await fetch(path, {method: "POST", headers, body: JSON.stringify(body), signal});
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error || "Request refused");
  }
  return response.status === 204 ? null : response.json();
}
function decode(value) {
  return Uint8Array.from(atob(value.replaceAll("-", "+").replaceAll("_", "/")), c => c.charCodeAt(0));
}
function encode(value) {
  return btoa(String.fromCharCode(...new Uint8Array(value))).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}
async function passkey(action, csrf) {
  const path = "/auth/passkey/" + action;
  const {publicKey} = await post(path + "/options", {}, csrf, AbortSignal.timeout(15000));
  const register = action === "register";
  const parser = register ? "parseCreationOptionsFromJSON" : "parseRequestOptionsFromJSON";
  let options = publicKey;
  if (PublicKeyCredential[parser]) {
    options = PublicKeyCredential[parser](publicKey);
  } else {
    options.challenge = decode(options.challenge);
    if (register) options.user.id = decode(options.user.id);
    for (const item of (register ? options.excludeCredentials : options.allowCredentials) || []) item.id = decode(item.id);
  }
  const credential = await navigator.credentials[register ? "create" : "get"]({publicKey: options});
  if (!credential) throw new Error("No credential");
  const response = credential.response;
  const fields = register ? ["attestationObject"] : ["authenticatorData", "signature", "userHandle"];
  const result = credential.toJSON ? credential.toJSON() : {
    id: credential.id, rawId: encode(credential.rawId), type: credential.type,
    response: Object.fromEntries(["clientDataJSON", ...fields].map(field => [field, response[field] ? encode(response[field]) : null]))
  };
  await post(path + "/verify", {credential: result, ...(register ? {name: "Passkey"} : {})}, csrf, AbortSignal.timeout(15000));
}
"""

LOGIN_JS = PASSKEY_JS + """
const screen = document.querySelector("main");
const message = document.querySelector("#login-error");
const button = document.querySelector("#passkey-login");
const setup = document.querySelector("#owner-setup");
const fragment = new URLSearchParams(location.hash.slice(1));
const next = () => location.replace(screen.dataset.next);
if (setup) setup.addEventListener("submit", async (event) => {
  event.preventDefault();
  const code = new FormData(setup).get("code");
  setup.reset();
  const submit = setup.querySelector("button");
  submit.disabled = true;
  message.textContent = "";
  try { await post("/auth/setup", {code: code.trim()}); next(); }
  catch { message.textContent = message.dataset.setupFailed; }
  finally { submit.disabled = false; }
});
if (button) button.addEventListener("click", async () => {
  button.disabled = true;
  message.textContent = "";
  try { await passkey("login"); next(); }
  catch { message.textContent = message.dataset.passkeyFailed; }
  finally { button.disabled = false; }
});
if (fragment.has("t")) {
  history.replaceState(null, "", location.pathname + location.search);
  if (button) button.disabled = true;
  post("/auth/link", {token: fragment.get("t")}).then(next).catch((error) => {
    const reasons = {
      link_invalid: message.dataset.linkInvalid,
      link_used: message.dataset.newLink,
      link_expired: message.dataset.newLink
    };
    message.textContent = reasons[error.message] || message.dataset.signInFailed;
    screen.hidden = false;
    if (button) button.disabled = false;
  });
} else if (screen.hidden) {
  next();
}
"""

def script_policy(script: str, *, connect: bool = False) -> str:
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = CSP.replace("script-src 'self'", f"script-src 'self' 'sha256-{digest}'")
    return policy + "; connect-src 'self'" if connect else policy


def login_page(methods: dict[str, Any], next_path: str, error: str | None, *, signed_in: bool = False) -> HTMLResponse:
    link_invalid = html.escape(t("pages.login.linkInvalid"))
    new_link = html.escape(t("pages.login.newLink"))
    passkey_failed = html.escape(t("pages.login.passkeyFailed"))
    sign_in_failed = html.escape(t("pages.login.signInFailed"))
    setup_failed = html.escape(t("pages.login.setupFailed"))
    messages = {"link_invalid": link_invalid, "link_expired": new_link, "link_used": new_link,
                "passkey_failed": passkey_failed, "oidc_failed": sign_in_failed}
    buttons = []
    if methods["passkeys"]:
        buttons.append(f'<button type="button" id="passkey-login" class="button primary">{html.escape(t("pages.login.passkey"))}</button>')
    oidc = methods["oidc"]
    if oidc:
        href = "/auth/oidc/start?" + urlencode({"next": next_path})
        style = "secondary" if buttons else "primary"
        buttons.append(f'<a class="button {style}" href="{html.escape(href)}">{html.escape(t("pages.login.continueWith", provider=oidc["name"]))}</a>')
    actions = f'<div class="actions">{"".join(buttons)}</div>' if buttons else ""
    if methods.get("setup"):
        actions += ('<form id="owner-setup" method="post" action="/auth/setup">'
                    f'<label for="setup-code">{html.escape(t("pages.login.setupCode"))}</label>'
                    '<input id="setup-code" name="code" type="password" autocomplete="one-time-code" '
                    'minlength="44" maxlength="64" required>'
                    f'<div class="actions"><button type="submit" class="button primary">{html.escape(t("pages.login.signIn"))}</button></div></form>')
    title = t("pages.login.title", product="SwB") if actions else t("pages.login.askForLink")
    error_message = (f'<p id="login-error" role="status" data-link-invalid="{link_invalid}" data-new-link="{new_link}" '
                     f'data-passkey-failed="{passkey_failed}" data-sign-in-failed="{sign_in_failed}" '
                     f'data-setup-failed="{setup_failed}">{messages.get(error, "")}</p>')
    return page(title, error_message + actions,
                main_attrs=f' data-next="{html.escape(next_path)}"{" hidden" if signed_in else ""}',
                script=LOGIN_JS, csp=script_policy(LOGIN_JS, connect=True), branded_title=bool(actions))


def connect_code_page(code: dict[str, Any], public_url: str) -> HTMLResponse:
    cmd = f"curl -s -A '{USER_AGENT}' -X POST {public_url}/connect -H 'content-type: application/json' -d '{{\"code\": \"{code['code']}\"}}'"
    project = f'<dt>{html.escape(t("pages.pairing.project"))}</dt><dd>{html.escape(code["project"])}</dd>' if code.get("project") else ""
    body = f"""<dl class="pairing-details">
<dt>{html.escape(t("pages.pairing.agent"))}</dt><dd>{html.escape(code["agent"])}</dd>{project}
<dt>{html.escape(t("pages.pairing.code"))}</dt><dd><code>{html.escape(code["code"])}</code></dd>
<dt>{html.escape(t("pages.pairing.expiresIn"))}</dt><dd>{html.escape(t("pages.pairing.minutes", count=format_number(10)))}</dd>
<dt>{html.escape(t("pages.pairing.redeem"))}</dt><dd><code>{html.escape(cmd)}</code></dd>
</dl>
<div class="actions"><a href="/tokens" class="button secondary">{html.escape(t("pages.pairing.back"))}</a></div>"""
    return page(t("pages.pairing.title"), body)


def claim_message_page(title: str, status: int) -> HTMLResponse:
    return page(title, status=status, csp=CLAIM_CSP)


def claim_page(title: str, scope: str, csrf: str, *, owner_key: bool = False, requester: str = "",
               credential: str | None = None, guide: bool = False, host: str = "", expires_at: float | None = None,
               now: float | None = None, kind: str = "token", typed: bool = False, webhook: bool = False,
               error: str = "") -> HTMLResponse:
    from .claims import FILE_KINDS, Field

    credential = credential or t("pages.claim.token")
    if requester == "Matrix" and credential == t("pages.claim.token"):
        credential = t("pages.claim.accessToken")
    field_assets = kind == "id" or kind in FILE_KINDS
    if kind == "approval":
        field = '<input type="hidden" name="token" value="approve">'
    elif kind == "reveal":
        field = ""
    elif field_assets:
        from .credentials import claim_field

        field = claim_field(Field("token", credential, kind))
    else:
        field = (f'<label for="token">{html.escape(credential)}</label>'
                 '<input id="token" name="token" type="password" required autocomplete="new-password" autocapitalize="none" spellcheck="false">')
    save = html.escape(t("pages.claim.approve") if kind == "approval" else t("pages.claim.reveal") if kind == "reveal" else t("pages.claim.save" if typed else "pages.claim.saveWebhook" if webhook else "pages.claim.saveToken",
                         term="url"))
    key_field = (f'<label for="owner-key">{html.escape(t("pages.claim.ownerKey", product="SwB"))}</label>'
                 '<input id="owner-key" name="owner_key" type="password" required autocomplete="new-password" '
                 'autocapitalize="none" spellcheck="false">') if owner_key else ""
    mark = requester_mark(requester) if requester else ""
    help_link = (f'<a class="guide" href="https://claude.ai/code" rel="noreferrer">{html.escape(t("pages.claim.openGuide", product="Claude Code"))}'
                 '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 5h6v6m0-6-9 9m6-1v6H5V8h6"/></svg></a>') if guide else ""
    expiry = (html.escape(t("pages.claim.expiry", count=format_number(max(1, math.ceil((expires_at - now) / 60)))))
              if expires_at is not None and now is not None else "")
    footer = (f'<footer><span>{html.escape(host)}</span><span>{expiry}</span></footer>'
              if host or expiry else "")
    heading = error or title
    body = f"""<form method="post" autocomplete="off">
<input type="hidden" name="csrf" value="{html.escape(csrf)}">
{key_field}
{field}
{help_link}
<div class="actions">
<button type="submit" class="button primary"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>{save}</button>
</div>
</form>{footer}"""
    return page(heading, body, 400 if error else 200, secondary=html.escape(scope), mark=mark,
                field_assets=field_assets, csp=CLAIM_CSP)


def token_claim_page(name: str, csrf: str, *, kind: str = "token", label: str = "", require_https: bool = False,
                     owner_key: bool = False, host: str = "", expires_at: float | None = None,
                     now: float | None = None, error: str = "", provider: str = "") -> HTMLResponse:
    from .credentials import claim_label

    label = claim_label(label)
    uses_webhook = require_https or kind == "url"
    credential = label or (t("pages.claim.webhookUrl", term="URL") if uses_webhook else t("pages.claim.token"))
    connector = provider or name.partition("_")[0].lower()
    requester, legacy_key = CLAIM_CONNECTORS.get("chatgpt" if connector == "openai" else connector, ("", ""))
    title = label or (t(legacy_key, provider=requester) if legacy_key else
                      t("pages.claim.webhookTitle", term="URL") if uses_webhook else t("pages.claim.title"))
    return claim_page(title, t("pages.claim.forName", name=name), csrf, requester=requester, credential=credential, owner_key=owner_key,
                      host=host, expires_at=expires_at, now=now, kind=kind, typed=bool(label), webhook=uses_webhook, error=error)


def reveal_page(label: str, value: str) -> HTMLResponse:
    from .credentials import claim_label

    return page(claim_label(label) or t("pages.claim.revealTitle"), f"<pre><code>{html.escape(value)}</code></pre>", csp=CLAIM_CSP)


def routine_claim_page(c: dict[str, Any], csrf: str, *, host: str = "", now: float | None = None,
                       error: str = "") -> HTMLResponse:
    scope = t("pages.routine.scopeWithTitle" if c["title"] else "pages.routine.scope",
              project=c["project"], title=c["title"], routine=c["routine_id"])
    requester = c["created_by"].partition(":")[2] or c["created_by"]
    return claim_page(t("pages.routine.title", product="Claude"), scope, csrf, requester=requester, guide=True,
                      host=host, expires_at=c["expires_at"], now=now, error=error)


async def asset(request: Request) -> Response:
    hit = _ASSETS.get(request.path_params["name"])
    if hit is None:
        return Response(status_code=404)
    return Response(hit[1], media_type=hit[0], headers={"Cache-Control": "public, max-age=3600"})


def routes() -> list[Route]:
    return [Route("/assets/{name}", asset, methods=["GET"])]
