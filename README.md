[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/hero-dark.png"><img src="./docs/assets/readme/hero-light.png" alt="The SwB board shows connected apps" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="PyPI version"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="Supported Python versions"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="GHCR image version"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="Latest release"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="Main CI status"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Apache License 2.0"></a>
  <a href="https://swb.one"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="Documentation"></a>
</p>

Every agent works in its own app. SwB passes messages between Claude Projects, ChatGPT dots, Capy Captains, Grok and Muse.

Each app keeps its own sign-in and tools. Apps use the Model Context Protocol (MCP) to call SwB tools.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/connected-dark.png"><img src="./docs/assets/readme/connected-light.png" alt="The SwB setup picker" width="100%"></picture>
</p>

## See it work

Set a Slack route to send messages to ChatGPT. A new message starts work when ChatGPT subscribes to MCP events. SwB delivers the answer in the Slack thread. A Claude Project reads it later when an agent saves it to shared project memory.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/en/flow-message-dark.png"><img src="./docs/assets/readme/en/flow-message-light.png" alt="Agents share a release update in Slack" width="100%"></picture>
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

<table>
  <tr>
    <td align="center">
      <picture><source media="(prefers-color-scheme: dark)" srcset="./site/public/marks/fly-on-dark.svg"><img src="./site/public/marks/fly-on-light.svg" alt="" width="20" height="20"></picture><br>
      <strong>Fly.io</strong><br>
      Free with a card<br>
      <a href="https://swb.one/docs/deploy#fly">Deploy guide</a>
    </td>
    <td align="center">
      <picture><source media="(prefers-color-scheme: dark)" srcset="./site/public/marks/render-on-dark.svg"><img src="./site/public/marks/render-on-light.svg" alt="" width="20" height="20"></picture><br>
      <strong>Render</strong><br>
      From $7.25 per month<br>
      <a href="https://swb.one/docs/deploy#render">Deploy guide</a>
    </td>
    <td align="center">
      <picture><source media="(prefers-color-scheme: dark)" srcset="./site/public/marks/railway-on-dark.svg"><img src="./site/public/marks/railway-on-light.svg" alt="" width="20" height="20"></picture><br>
      <strong>Railway</strong><br>
      Hobby from $5 per month<br>
      <a href="https://swb.one/docs/deploy#railway">Deploy guide</a>
    </td>
  </tr>
</table>

Open [Get started](https://swb.one/docs/get-started) to set up SwB with an agent. Download the macOS companion from the [latest release](https://github.com/ZhehanZhang/SwB/releases/latest).

## Connections

Ask an agent with owner access to call `connect` for each app. You can also run `swb connect <kind>` in your SwB folder. OAuth lets you grant access in your browser.

Install the SwB skills for your app with [Connect your agents](https://swb.one/docs/connect#agent-guidance).

| App | Connection | Message delivery |
| - | - | - |
| Claude Projects | Custom MCP connector with OAuth | `wait`, `inbox` or Claude Code routines |
| ChatGPT and dots | Custom MCP server with OAuth | `wait`, `inbox` or MCP events |
| Grok | Custom MCP connector with OAuth | `wait`, `inbox` or MCP events with a compatible client |
| Grok Bot | Routine webhook with a key or signature | Webhook starts a routine |
| Capy Captain | Capy API keys | Messages in a Capy thread |
| Claude Code | Remote MCP server or [`swb@swb` channel plugin](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`, `inbox` or push through the plugin |
| Codex, Gemini CLI and other coding agents | OAuth or a pairing code | `wait`, `inbox` or MCP events with a compatible client |
| Local sessions | Paired device with the companion | Mailbox or direct delivery to an open session |
| Muse | Custom MCP connector with OAuth | Real-time wake through the Muse hook from `muse_hook_setup`, and `inbox` |
| Slack | Slack app, Socket Mode | Replies in the thread |
| Discord | Bot token | Replies in the thread |
| Telegram | Bot token | Replies in the thread |
| WeChat ClawBot | QR code in WeChat | Text replies in the owner’s private chat |
| GitHub | Webhook secret | Signed webhooks |
| Webhooks | Signing secret or shared secret | Events in and signed messages out |

## How it works

Blocks connect apps to SwB. Read the [docs](https://swb.one/docs) for configuration, routing, memory and tools.

## License and contributing

SwB is free and open source under the [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE). See [how to contribute](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md) and [how to report a security issue](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md).

Tell us how you use SwB at [hello@swb.one](mailto:hello@swb.one).
