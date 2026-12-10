import hashlib
from pathlib import Path

from switchboard.slack.avatar_files import BUNDLED_AVATARS, agent_avatar_url


def test_bundled_avatars_match_manifest_and_public_routes(make):
    _, client = make()
    checksums = dict(
        (name, digest) for digest, name in (
            line.split() for line in (BUNDLED_AVATARS / "SHA256SUMS").read_text().splitlines()
        )
    )
    assert set(checksums) == {
        "amp.png", "antigravity.png", "chatgpt.png", "claude-code.png", "conductor.png", "cursor.png", "dots.png", "grok-bot.png", "claude.png", "codex.png",
        "dsh.png", "gemini.png", "grok.png", "muse.png", "openclaw.png", "orca.png", "paseo.png", "swb.png",
        "agent-of-empires.png", "bb.png", "boxes.png", "claude-squad.png", "cmux.png", "devin.png", "emdash.png", "factory.png",
        "happy.png", "herdr.png", "hoplite.png", "maestro.png", "monocode.png", "multica.png", "openchamber.png", "orchestrator.png",
        "paradev.png", "rex.png", "tembo.png", "traycer.png", "cline.png", "fx.png", "kiro.png", "omp.png", "pi.png",
    }
    assert agent_avatar_url("Muse") == "/avatars/muse.png"
    assert agent_avatar_url("dsh") == "/avatars/dsh.png"
    assert agent_avatar_url("antigravity-cli") == agent_avatar_url("gemini-cli") == "/avatars/antigravity.png"
    assert agent_avatar_url("gemini") == "/avatars/gemini.png"
    for name, digest in checksums.items():
        data = (BUNDLED_AVATARS / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name
        avatar = client.get(f"/avatars/{name}")
        assert avatar.status_code == 200 and avatar.headers["content-type"] == "image/png"
        assert avatar.content == data


def test_agent_tool_avatars_match_site_copies():
    site_avatars = Path(__file__).resolve().parents[1] / "site" / "public" / "avatars"
    assert (site_avatars / "antigravity.png").read_bytes() == (BUNDLED_AVATARS / "antigravity.png").read_bytes()
    for brand in ("Amp", "Conductor", "Cursor", "OpenClaw", "Orca", "Paseo", "Cline", "fx", "Kiro", "omp", "Pi"):
        filename = f"{brand.lower()}.png"
        assert agent_avatar_url(brand) == f"/avatars/{filename}"
        assert agent_avatar_url(f"{brand}_work:session") == f"/avatars/{filename}"
        assert (site_avatars / filename).read_bytes() == (BUNDLED_AVATARS / filename).read_bytes()
    for filename in ("THIRD-PARTY-NOTICES.txt", "OPENCLAW-LICENSE.txt", "ORCA-LICENSE.txt", "PASEO-LICENSE.txt"):
        assert (site_avatars / filename).read_bytes() == (BUNDLED_AVATARS / filename).read_bytes()
