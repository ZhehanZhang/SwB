import ast
import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROSE = (
    "docs/prompts", "src/switchboard/prompts", "src/switchboard/guides",
    "guides", "skills", "channel/skills", "integrations",
)
SETUP_MODULES = (
    "src/switchboard/guidance.py", "src/switchboard/blocks/mcp/setup.py", "src/switchboard/blocks/mcp/coding.py",
)
SOURCE_SUFFIXES = {".md", ".mdx", ".txt", ".json", ".ts"}
SENSITIVE = (
    r"(?:\bwhsec_[\w+/=]*|\b(?:webhook|event|signing|sink|swb|bearer|pairing|paired(?: agent)?)"
    r"[\s_-]+(?:signing[\s_-]+)?(?:secret|key)\b)"
)
NEAR = r"[^.!?\n]{0,115}"
TRANSFER = r"\b(?:paste|copy|enter|type)\b"
SET_VALUE = r"\b(?:save|store|set|put|add|configure|export)\b"
HUMAN = r"\b(?:ask (?:me|the (?:owner|person|user|administrator)|them)(?: to)?|have (?:me|them)|you must)\b"
RECEIVER = r"\b(?:in|on|into|at|to)\s+(?:the |its |your )?(?:receiver|callback|webhook endpoint)\b"
ENV = r"\b(?:environment(?: variable)?|secret_env|(?:SWB|WEBHOOK|EVENT)_[A-Z0-9_]*(?:KEY|SECRET))\b"
EVENT = r"\b(?:(?:mcp|swb) events|webhooks?|callbacks?|wakes?|receiv(?:e|ing) (?:swb )?(?:events|notices))\b"
PLAIN_SECRET = rf"(?:{SENSITIVE}|\b(?:key|secret|token)\b)"
PATTERNS = [
    re.compile(pattern, re.I)
    for pattern in (
        rf"{TRANSFER}{NEAR}{SENSITIVE}", rf"{SENSITIVE}{NEAR}{TRANSFER}",
        rf"{HUMAN}{NEAR}{SET_VALUE}{NEAR}{SENSITIVE}",
        rf"{SET_VALUE}{NEAR}{SENSITIVE}{NEAR}{RECEIVER}",
        rf"{EVENT}{NEAR}{SET_VALUE}{NEAR}(?:{PLAIN_SECRET}{NEAR}{ENV}|{ENV})",
        rf"{SET_VALUE}{NEAR}(?:{PLAIN_SECRET}{NEAR}{ENV}|{ENV}){NEAR}{EVENT}",
    )
]
THIRD_PARTY = {
    "github.md": ("github webhook secret", "webhook secret in a private file"),
    "grok-bot.md": ("routine's webhook settings",),
    "src/switchboard/blocks/github/__init__.py": ("github webhook secret",),
    "src/switchboard/blocks/grok_routine/setup.py": ("grok",),
    "src/switchboard/blocks/webhook/__init__.py": ("from the provider", "as the sender shows it"),
}


def strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def python_strings(path: Path, all_literals: bool) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots = [tree] if all_literals else [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and (node.name.startswith("connect") or "_step" in node.name or node.name.startswith("setup"))
    ]
    for root in roots:
        for node in ast.walk(root):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield node.value
            elif isinstance(node, ast.JoinedStr):
                yield "".join(value.value if isinstance(value, ast.Constant) else "<value>" for value in node.values)


def sources(root: Path) -> Iterator[tuple[str, str]]:
    for directory in PROSE:
        for path in sorted((root / directory).rglob("*")):
            rel = path.relative_to(root)
            if path.suffix not in SOURCE_SUFFIXES or {"node_modules", "test", "dist"}.intersection(rel.parts):
                continue
            text = path.read_text(encoding="utf-8")
            for part in strings(json.loads(text)) if path.suffix == ".json" else (text,):
                yield str(rel), part
    for path in sorted((root / "src/switchboard/blocks").rglob("*.py")):
        rel = str(path.relative_to(root))
        for text in python_strings(path, rel in SETUP_MODULES):
            yield rel, text
    for path in set(SETUP_MODULES) - {"src/switchboard/blocks/mcp/setup.py", "src/switchboard/blocks/mcp/coding.py"}:
        for text in python_strings(root / path, True):
            yield path, text


def violations(path: str, text: str) -> Iterator[str]:
    allow = THIRD_PARTY.get(path, THIRD_PARTY.get(Path(path).name, ()))
    for paragraph in re.split(r"\n\s*\n", text):
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(paragraph.split()))
        for index, sentence in enumerate(sentences):
            context = " ".join(sentences[max(0, index - 1):index + 2])
            if any(pattern.search(sentence) for pattern in PATTERNS) and not any(phrase in context.lower() for phrase in allow):
                yield sentence


def test_agent_sources_avoid_manual_secret_handoff():
    matches = {(path, snippet) for path, text in sources(ROOT) for snippet in violations(path, text)}
    assert not matches, "\n".join(f"{path}: {snippet}" for path, snippet in sorted(matches))


@pytest.mark.parametrize("instruction", [
    "Ask the owner to paste the webhook secret at the receiver.",
    "Give the person whsec_fixture and ask them to copy it.",
    "Enter the pairing key in the other app.",
    "Ask the administrator to store the paired agent key as an Agents secret.",
    "Save the signing key in the receiver.",
    "For SwB events, export the key as SWB_EVENT_KEY in the environment.",
    "Store the key in your environment to receive SwB events.",
])
def test_planted_secret_handoff_is_caught(tmp_path, instruction):
    path = tmp_path / "docs/prompts/example.md"
    path.parent.mkdir(parents=True)
    path.write_text(instruction, encoding="utf-8")
    for file in (tmp_path / key for key in SETUP_MODULES):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    assert any(tuple(violations(name, text)) for name, text in sources(tmp_path))


def test_third_party_provider_credential_is_allowed():
    text = "Copy the signing secret from the provider and save it here."
    assert list(violations("src/switchboard/blocks/webhook/__init__.py", text)) == []
    assert list(violations("docs/prompts/example.md", text)) == [text]
