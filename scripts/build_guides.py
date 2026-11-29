"""Build the packaged guides and agent skills."""

import argparse
import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DESCRIPTIONS = {
    "routine": "Follow SwB guidance when a routine wakes or receives a message.",
    "coding-agent": "Read SwB messages, report coding work and save project decisions.",
    "captain": "Coordinate work and handoffs within a SwB project.",
}
DOCS_URL = re.compile(r"https://swb\.one/docs/([a-z0-9/-]+)")
TRIGGERS = {"wake", "message", "handoff", "setup"}


def read_guide(path: Path) -> tuple[int, str]:
    match = re.fullmatch(r"---\nversion: ([1-9][0-9]*)\n---\n(.+)\n", path.read_text(encoding="utf-8"), re.DOTALL)
    if not match:
        raise ValueError(f"{path.name} must start with a positive integer version and contain guide text")
    return int(match[1]), match[2].strip() + "\n"


def trigger_sections(text: str) -> dict[str, str]:
    headings = list(re.finditer(r"^## (.+)$", text, re.MULTILINE))
    sections = {}
    for i, heading in enumerate(headings):
        trigger = heading[1].strip().lower()
        if trigger not in TRIGGERS:
            continue
        if trigger in sections:
            raise ValueError(f"Duplicate guide section: {heading[1]}")
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        sections[trigger] = text[:headings[0].start()] + text[heading.start():end].rstrip() + "\n"
    return sections


def docs_page(version: str, slug: str) -> str:
    docs = ROOT / "docs"
    snapshot = docs / "versions" / version
    path = (snapshot if snapshot.is_dir() else docs) / "en" / f"{slug}.mdx"
    _, metadata, body = path.read_text(encoding="utf-8").split("---\n", 2)
    title = next(line.removeprefix("title: ") for line in metadata.splitlines() if line.startswith("title: "))
    body = re.sub(r"\]\((/docs(?:/|[)#]))", r"](https://swb.one\1", body)
    return f"# {title}\n\n{body.strip()}\n"


def outputs() -> dict[Path, bytes]:
    sys.path.insert(0, str(ROOT / "src"))
    from switchboard.doc_links import rewrite_doc_links

    source = ROOT / "guides"
    sources = {name: read_guide(source / f"{name}.md") for name in ("baseline", *DESCRIPTIONS)}
    hashes = json.loads((source / "versions.json").read_text(encoding="utf-8"))
    for name, (version, text) in sources.items():
        digest = hashlib.sha256(text.encode()).hexdigest()
        history = hashes.get(name, {})
        if version != max(map(int, history), default=0) or history.get(str(version)) != digest:
            raise ValueError(f"{name} version {version} does not match guides/versions.json. "
                             f"Bump its version and record the new SHA-256: {digest}")

    baseline_version, baseline = sources["baseline"]
    guides = {"baseline": {"version": baseline_version, "text": baseline}}
    for role in DESCRIPTIONS:
        version, text = sources[role]
        guides[role] = {"version": f"{baseline_version}.{version}", "text": text, "sections": trigger_sections(text)}

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    swb_version = re.match(r"\d+\.\d+", project["version"])[0]
    pages = sorted({slug for guide in guides.values() for slug in DOCS_URL.findall(guide["text"])})
    bundle = {"guides": guides, "routine_stub": (source / "routine-stub.txt").read_text(encoding="utf-8"),
              "docs_version": swb_version, "docs": {slug: docs_page(swb_version, slug) for slug in pages}}
    files = {ROOT / "src/switchboard/guides/bundle.json": (json.dumps(bundle, ensure_ascii=False, indent=2) + "\n").encode()}
    for role, description in DESCRIPTIONS.items():
        name = f"swb-{role}"
        guide = guides[role]
        version = guide["version"]
        full_text = baseline.rstrip() + "\n\n" + guide["text"]
        text = (
            f"---\nname: {name}\ndescription: {description}\nmetadata:\n"
            f'  swb_version: "{swb_version}"\n  guide_version: "{version}"\n---\n'
            f"This skill is for SwB {swb_version} and guide version {version}.\n"
            "Call `swb_guide` when you connect and on every wake.\n"
            "Prefer its guidance when its guide or docs version differs from this skill.\n\n"
            + rewrite_doc_links(full_text, version=swb_version)
        ).encode()
        files[ROOT / "skills" / name / "SKILL.md"] = text
        files[ROOT / "channel/skills" / name / "SKILL.md"] = text
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check the committed artifacts")
    parser.add_argument("--claude-ai-assets", type=Path, metavar="DIR", help="write skill archives for a GitHub release")
    args = parser.parse_args()
    try:
        files = outputs()
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    stale = [
        str(path.relative_to(ROOT))
        for folder in ("skills", "channel/skills")
        for path in (ROOT / folder).rglob("*")
        if args.check and path.is_file() and path not in files
    ]
    for path, data in files.items():
        if path.is_file() and path.read_bytes() == data:
            continue
        if args.check:
            stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    if stale:
        parser.exit(1, "Guide artifacts differ from the generator. Run python scripts/build_guides.py and remove stale artifacts.\n"
                    + "\n".join(sorted(stale)) + "\n")
    if args.claude_ai_assets:
        args.claude_ai_assets.mkdir(parents=True, exist_ok=True)
        for role in DESCRIPTIONS:
            name = f"swb-{role}"
            member = Path(name, "SKILL.md")
            with ZipFile(args.claude_ai_assets / f"{name}.zip", "w") as archive:
                archive.writestr(ZipInfo(member.as_posix()), files[ROOT / "skills" / member])


if __name__ == "__main__":
    main()
