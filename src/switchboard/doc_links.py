import re
import tomllib
from functools import cache
from importlib.resources import files
from ipaddress import IPv6Address
from pathlib import Path
from urllib.parse import quote, urlsplit

import switchboard

_SITE = "https://swb.one"
_LANG = r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*"
_DOCS_LINK = re.compile(
    rf"(?:https://swb\.one)?/(?:(?P<lang>{_LANG})/)?docs(?=[/#?]|$)"
    r"(?:/v?[0-9]+\.[0-9]+(?:\.[0-9]+)?(?=[/#?]|$))?"
)
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.IGNORECASE | re.ASCII)
_URL = re.compile(
    rf"(?<![\w./@%-])(?:[a-z][a-z0-9+.-]*://(?:\[[0-9a-f:.]+\])?|(?<!:)/(?:{_LANG}/)?docs(?![\w-]))"
    r"""(?:[^\s<>()\[\]"'`“”‘’]|\([^\s<>()]*\))*""",
    re.IGNORECASE,
)
_VERSION = re.compile(r"[0-9]+\.[0-9]+")


@cache
def _project_version() -> str:
    try:
        return files("switchboard").joinpath("_project_version.txt").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        with Path(__file__).resolve().parents[2].joinpath("pyproject.toml").open("rb") as project:
            return tomllib.load(project)["project"]["version"]


def docs_version() -> str:
    match = _VERSION.match(switchboard.__version__) or _VERSION.match(_project_version())
    if not match:
        raise ValueError("SwB version must start with major.minor")
    return match[0]


def server_version() -> str:
    return _project_version() if switchboard.__version__ == "unknown" else switchboard.__version__


def _docs_root(version: str, lang: str) -> str:
    return f"{_SITE}{'' if lang == 'en' else f'/{lang}'}/docs/v{version}"


def public_origin(public_url: str | None) -> str | None:
    if not public_url or re.search(r"[\s\x00-\x1f\x7f-\x9f?#%\\]", public_url):
        return None
    try:
        url = urlsplit(public_url)
        host = url.hostname
        if not host or url.username is not None or url.path not in ("", "/"):
            return None
        if url.scheme != "https" and not (url.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")):
            return None
        if not re.fullmatch(r"(?:\[[^\]]+\]|[^:\[\]]+)(?::[0-9]+)?", url.netloc) or url.port == 0:
            return None
        if url.netloc.startswith("["):
            IPv6Address(host)
        else:
            domain = host.encode("idna").decode("ascii").removesuffix(".")
            if len(domain) > 253 or not all(_HOST_LABEL.fullmatch(label) for label in domain.split(".")):
                return None
    except ValueError:
        return None
    return f"{url.scheme}://{url.netloc}"


def doc_link(path: str, public_url: str | None = None, *, lang: str = "en") -> str:
    link = _docs_root(docs_version(), lang)
    if path := path.removeprefix("/"):
        link += path if path.startswith(("?", "#")) else f"/{path}"
    origin = public_origin(public_url)
    separator = "&" if "#" in path else "#"
    return f'{link}{separator}swb={quote(origin, safe="")}' if origin else link


def rewrite_doc_links(text: str, public_url: str | None = None, *, version: str | None = None) -> str:
    origin = public_origin(public_url)
    suffix = f'#swb={quote(origin, safe="")}' if origin else ""
    version = docs_version() if version is None else version

    def rewrite(match: re.Match[str]) -> str:
        url = match[0]
        link = url.rstrip(".,;:!?…。，、；：！？）】」』")
        docs = _DOCS_LINK.match(link)
        if not docs:
            return url
        root = _docs_root(version, docs["lang"] or "en")
        return root + link[docs.end():] + ("" if "#" in link else suffix) + url[len(link):]

    return _URL.sub(rewrite, text)
