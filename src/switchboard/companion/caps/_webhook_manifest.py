from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from yarl import URL

from .. import WEBHOOK_ROUTE_LIMIT, webhook_agent

_FILE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,127}")
_SECRET_ENV = re.compile(r"SWB_WEBHOOK_[A-Z0-9_]{1,52}")
_KEY_ENV = re.compile(r"SWB_KEY_[A-Z0-9_]{1,52}")
_MAX_FILE = 32_768
_LOCAL_NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "100.64.0.0/10", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")))
_METADATA_NETWORKS = tuple(map(ipaddress.ip_network, ("100.100.100.200/32", "fd00:ec2::/32")))
_LOCAL_URL = "Use a local webhook address."


@dataclass(frozen=True)
class Webhook:
    name: str
    url: URL
    auth: str
    secret_env: str
    key_env: str


def _check_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, auth: str, url: URL) -> None:
    local = (ip.ipv4_mapped or ip) if isinstance(ip, ipaddress.IPv6Address) else ip
    if any(local in network for network in _METADATA_NETWORKS) or not (
        local.is_loopback or any(local in network for network in _LOCAL_NETWORKS)
    ):
        raise ValueError(_LOCAL_URL)
    if auth == "bearer" and url.scheme == "http" and not local.is_loopback:
        raise ValueError("Use HTTPS for bearer authentication beyond this computer.")


def resolve(webhook: Webhook) -> list[dict[str, Any]]:
    url = webhook.url
    host, port = url.raw_host, url.port
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except OSError:
        raise OSError("Check the webhook hostname.") from None
    resolved = []
    for family, _, proto, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        _check_address(ip, webhook.auth, url)
        resolved.append({"hostname": host, "host": str(ip), "port": port, "family": family, "proto": proto,
                         "flags": socket.AI_NUMERICHOST | socket.AI_NUMERICSERV})
    if not resolved:
        raise ValueError("Check the webhook hostname.")
    return resolved


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Use each webhook manifest field once.")
    return value


def manifest(raw: bytes) -> Webhook:
    if len(raw) > _MAX_FILE:
        raise ValueError("Use a webhook manifest up to 32 KiB.")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.keys() != {"name", "url", "auth", "secret_env", "key_env"}:
        raise ValueError("Use the five webhook manifest fields.")
    name, text, auth, env, key_env = (data[key] for key in ("name", "url", "auth", "secret_env", "key_env"))
    if not webhook_agent(name):
        raise ValueError("Use a valid SwB agent name.")
    if auth not in ("standard-webhooks", "bearer"):
        raise ValueError("Choose Standard Webhooks or bearer authentication.")
    if not isinstance(env, str) or not _SECRET_ENV.fullmatch(env):
        raise ValueError("Use a webhook secret variable with the SWB_WEBHOOK_ prefix.")
    if not isinstance(key_env, str) or not _KEY_ENV.fullmatch(key_env):
        raise ValueError("Use an agent key variable with the SWB_KEY_ prefix.")
    try:
        if not isinstance(text, str) or not 0 < len(text) <= 4096 or not text.isprintable() or any(
            c.isspace() or c in "\\#" for c in text
        ):
            raise ValueError
        url = URL(text)
        host, port = url.raw_host, url.port
        if (url.scheme not in ("http", "https") or not host or "%" in host or url.raw_user is not None
                or url.raw_password is not None or port is None or not 0 < port <= 65535):
            raise ValueError
        ip = ipaddress.ip_address(host) if ":" in host or host.replace(".", "").isdigit() else None
    except (UnicodeError, ValueError):
        raise ValueError("Use an HTTP or HTTPS webhook URL.") from None
    if ip is not None:
        _check_address(ip, auth, url)
    return Webhook(name, url, auth, env, key_env)


def webhooks() -> tuple[dict[str, Webhook], dict[str, str]]:
    try:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        paths = sorted((config / "swb" / "webhook").glob("*.json"))
    except (OSError, RuntimeError):
        return {}, {"config": "Check the webhook manifest directory."}
    result, errors = {}, {}
    for file in paths:
        label = file.name if _FILE_NAME.fullmatch(file.name) else "manifest.json"
        try:
            if len(result) >= WEBHOOK_ROUTE_LIMIT:
                errors["config"] = f"Use up to {WEBHOOK_ROUTE_LIMIT} webhook manifests."
                break
            if not file.is_file():
                raise ValueError("Use a regular JSON file.")
            with file.open("rb") as stream:
                webhook = manifest(stream.read(_MAX_FILE + 1))
            if webhook.name in result:
                raise ValueError("Use each webhook agent name once.")
            result[webhook.name] = webhook
        except (OSError, UnicodeError, RecursionError, json.JSONDecodeError):
            errors[label] = "Check the JSON in this webhook manifest."
        except ValueError as exc:
            errors[label] = str(exc)
    return result, errors
