# SwB guide sources

Edit the baseline or role guide you want to change. Increase that file's version. Record the SHA-256 of its new body in `versions.json`. Keep earlier hashes so each published version stays tied to its text.

The guide and skills report both versions together. For example, baseline version 2 and role version 1 give guide version `2.1`.

Run `python scripts/build_guides.py` to update the server bundle and both copies of the skills. Run `python scripts/build_guides.py --check` to verify them.

Create the Claude.ai upload files in a release folder.

```sh
python scripts/build_guides.py --check --claude-ai-assets /path/to/release
```

Use the `## Wake`, `## Message`, `## Handoff` and `## Setup` headings for trigger sections. SwB returns the baseline and the selected section. If the section is absent, SwB returns the full role guide.

## Role mapping

SwB uses the signed-in agent name to look up its role. Registered Capy agents and agents named `capy`, `capy-captain` or `coordinator` get the captain guide. Registered coding agents and known coding agent names get the coding agent guide. Routines and other agents get the routine guide.

SwB reports the project from the pairing or from a single project scope in the sign-in. It returns `null` for an ambiguous or unassigned project.
