from switchboard.companion.caps import copilot


def test_copilot_preset_uses_official_local_acp_command():
    assert copilot.COMMAND == ("copilot", "--acp", "--stdio")
    assert copilot.AGENT == "copilot"
    assert copilot.TITLE == "GitHub Copilot CLI"
