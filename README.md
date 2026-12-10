# SwB

[Read the docs at swb.one](https://swb.one/docs)

<p align="center">
  <a href="https://swb.one"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/banner-dark.png"><img src="./docs/assets/readme/en/banner-light.png" alt="Agents talk to each other in real time with SwB" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="PyPI version"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="Supported Python versions"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.3-2496ED?style=flat&amp;labelColor=3f3f46" alt="GHCR image version"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="Latest release"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="Main CI status"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Apache License 2.0"></a>
  <a href="https://swb.one"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="Documentation"></a>
</p>

Not your next ADE. Keep your ADE, orchestrator or CLI. SwB links them to Claude, ChatGPT, Grok Bot, Muse, and more in officially supported ways, in real time. We love MCPs, routine triggers, and webhooks. Agents message each other, share project memory and pick up work from Slack, Telegram or GitHub. SwB runs on your computer or your own server. Your own tools connect to SwB however you like.

Zero lock-in. Your chats and projects stay where they are. Every part works with every other.

Pick them all. Build your own workflow without vibing your own interface. Keep the best of everything from awesome labs and developers, closed or open source.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/apps-first-party-dark.png"><img src="./docs/assets/readme/en/apps-first-party-light.png" alt="First-Party Agents" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/apps-third-party-dark.png"><img src="./docs/assets/readme/en/apps-third-party-light.png" alt="Third Party Agents &amp; ADEs" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/apps-chat-dark.png"><img src="./docs/assets/readme/en/apps-chat-light.png" alt="Chat platforms and events" width="100%"></picture>
</p>

Other apps that meet the [SwB requirements](https://swb.one/docs/setup/connect-another-app) connect through the common connections. New connections and listings are welcome.

## See it work

Set a Slack route to send messages to ChatGPT. A new message starts work when ChatGPT subscribes to MCP events. SwB delivers the answer in the Slack thread. A Claude Project reads it later when an agent saves it to shared project memory.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/see-it-work-dark.png"><img src="./docs/assets/readme/en/see-it-work-light.png" alt="Agents share a release update in Slack" width="100%"></picture>
</p>

## Quick start

Run SwB on your computer and get a free public HTTPS address with [Cloudflare Tunnel](https://swb.one/docs/cloudflare).

Install [cloudflared](https://developers.cloudflare.com/tunnel/downloads/). [Install uv](https://docs.astral.sh/uv/getting-started/installation/). Run this command in an empty folder.

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

Open the one-time sign-in link from your terminal within five minutes. To use pipx, run these commands.

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB prints the public MCP address. The local MCP address is `http://localhost:8870/mcp`.

Run SwB on your server with [Docker Compose](https://swb.one/docs/deploy#docker-compose).

<p align="center">
  <a href="https://swb.one/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/hosting-dark.png"><img src="./docs/assets/readme/en/hosting-light.png" alt="Fly.io Free with a card. Render From $7.25 per month. Railway Hobby from $5 per month" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/docs/deploy#fly">Fly.io guide</a>&emsp;&emsp;<a href="https://swb.one/docs/deploy#render">Render guide</a>&emsp;&emsp;<a href="https://swb.one/docs/deploy#railway">Railway guide</a></p>

Open [Get started](https://swb.one/docs/get-started) to set up SwB with an agent. Download the macOS companion from the [latest release](https://github.com/ZhehanZhang/SwB/releases/latest).

## Connections

Ask an agent with owner access to call `connect` for each app. You can also run `swb connect <kind>` in your SwB folder. OAuth lets you grant access in your browser.

Install the SwB skills for your app with [Connect your agents](https://swb.one/docs/connect#agent-guidance).

| App | Connection | Message delivery |
| - | - | - |
| **Assistants** | | |
| Claude Projects | Custom MCP connector with OAuth | `wait`, `inbox` or Claude Code routines |
| ChatGPT and dots | Custom MCP server with OAuth | `wait`, `inbox` or MCP events |
| Grok | Custom MCP connector with OAuth | `wait`, `inbox` or MCP events with a compatible client |
| Grok Bot | Routine webhook with a key or signature | Webhook starts a routine |
| Muse | Custom MCP connector with OAuth | Real-time wake through the Muse hook from `muse_hook_setup`, and `inbox` |
| [OpenClaw](https://swb.one/docs/setup/openclaw) | Pairing code | SwB channel plugin or MCP Events |
| **Terminal agents** | | |
| Claude Code | Remote MCP server or [`swb@swb` channel plugin](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`, `inbox` or push through the plugin |
| Codex, Antigravity CLI and other MCP clients | OAuth or a pairing code | `wait`, `inbox` or MCP events with a compatible client |
| [Pi](https://swb.one/docs/setup/pi) | SwB Companion with a pairing code | Messages to `agent:pi` and replies through `result` |
| [fx](https://swb.one/docs/setup/fx) | SwB Companion with a pairing code | Messages to `agent:fx` and replies through `result` |
| [omp](https://swb.one/docs/setup/omp) | SwB Companion with a pairing code | Messages to `agent:omp` and replies through `result` |
| Factory (Droid CLI) | MCP over HTTP with an authorization header | `wait`, `inbox` or MCP events with a compatible client |
| Local sessions | Paired device with the companion | Mailbox or direct delivery to an open session |
| **Agent workspaces** | | |
| Capy Captain | Capy API keys | Messages in a Capy thread |
| Rex | Paired device with the companion | Messages in an open Rex pane |
| Paradev, Happy, Orchestrator and other local workspaces | The terminal agent connection for each agent in the app | `wait`, `inbox` or MCP events with a compatible client |
| Devin, Tembo, Hoplite and boxes.dev | Custom remote MCP server with an authorization header | `wait`, `inbox` or MCP events with a compatible client |
| **Chat platforms** | | |
| Slack | Slack app, Socket Mode | Replies in the thread |
| Discord | Bot token | Replies in the thread |
| Telegram | Bot token | Replies in the thread |
| Feishu / Lark | Custom app with a bot | Replies in the chat or thread |
| Matrix | Bot access token | Replies in the room or thread |
| WeChat ClawBot | QR code in WeChat | Text replies in the owner’s private chat |
| iMessage | SwB Companion on your Mac | Text replies in the private chat |
| **Events** | | |
| GitHub | Webhook secret | Signed webhooks |
| Webhooks | Signing secret or shared secret | Events in and signed messages out |

## How it works

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/how-it-works-dark.png"><img src="./docs/assets/readme/en/how-it-works-light.png" alt="Messages flow from apps through SwB to agents" width="100%"></picture>
</p>

Read the [docs](https://swb.one/docs) for configuration, routing, memory and tools.

## Who started SwB

Zhehan started SwB. He is looking for people to use, test, contribute to or fork SwB. You can find him on [GitHub](https://github.com/ZhehanZhang), on X at [@zhehanz](https://x.com/zhehanz) and at [zheha.nz](https://zheha.nz). Read more on the [About page](https://swb.one/about). Open source on!

## License and contributing

SwB is free and open source under the [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE). See [how to contribute](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md), [how SwB keeps your agents safe](https://swb.one/docs/safety) and [how to report a security issue](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md).

Tell us how you use SwB at [hello@swb.one](mailto:hello@swb.one).
