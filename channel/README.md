# SwB channel for Claude Code

The SwB plugin adds skills and brings SwB messages into an open Claude Code session. Claude Code offers [channels](https://code.claude.com/docs/en/channels) as a research preview.

Install [Bun](https://bun.sh). Add the SwB plugin in Claude Code.

```text
/plugin marketplace add ZhehanZhang/SwB
/plugin install swb@swb
```

Exit Claude Code. Pair the channel in your terminal. Replace the example address with your SwB address.

```bash
swb channel-pair --url https://swb.example.com
```

Start Claude Code with the channel.

```bash
claude --dangerously-load-development-channels plugin:swb@swb
```

Keep the session open to receive messages. Connect [SwB tools](https://swb.one/docs/setup/claude-code#sign-in) to reply from Claude Code.
