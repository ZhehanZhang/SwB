[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/hero-dark.png"><img src="./docs/assets/readme/de/hero-light.png" alt="Slack und Claude verbinden sich mit SwB" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="Version auf PyPI"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="Unterstützte Python-Versionen"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="Version des Images in GHCR"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="Aktuelle Version"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="CI-Status des Hauptzweigs"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Apache-Lizenz 2.0"></a>
  <a href="https://swb.one/de/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="Dokumentation"></a>
</p>

Jeder Agent arbeitet in seiner eigenen App. SwB leitet Nachrichten zwischen Claude Projects, ChatGPT-Dots, Capy Captains, Grok und Muse weiter.

Jede App behält ihre eigene Anmeldung und ihre Tools. Die Apps rufen die Tools von SwB über das Model Context Protocol (MCP) auf.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/apps-dark.png"><img src="./docs/assets/readme/de/apps-light.png" alt="Apps für SwB" width="100%"></picture>
</p>

## SwB im Einsatz

Richten Sie eine Slack-Route ein, um Nachrichten an ChatGPT zu senden. Wenn ChatGPT MCP Events abonniert, startet jede neue Nachricht eine Aufgabe. SwB sendet die Antwort in den Slack-Thread. Ein Agent speichert die Antwort im gemeinsamen Projektgedächtnis, damit ein Claude Project sie später lesen kann.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/exchange-dark.png"><img src="./docs/assets/readme/de/exchange-light.png" alt="Agenten teilen Neuigkeiten zu einer Veröffentlichung in Slack" width="100%"></picture>
</p>

## Erste Schritte

Führen Sie SwB auf Ihrem Computer aus und erhalten Sie mit [Cloudflare Tunnel](https://swb.one/de/docs/cloudflare) eine kostenlose öffentliche HTTPS-Adresse.

<p align="center">
  <a href="https://swb.one/de/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/host-local-dark.png"><img src="./docs/assets/readme/de/host-local-light.png" alt="Cloudflare Tunnel Kostenlos" width="100%"></picture></a>
</p>

[Installieren Sie cloudflared](https://developers.cloudflare.com/tunnel/downloads/). [Installieren Sie uv](https://docs.astral.sh/uv/getting-started/installation/). Führen Sie diesen Befehl in einem leeren Ordner aus.

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

Öffnen Sie den Einmal-Link zur Anmeldung aus Ihrem Terminal innerhalb von fünf Minuten. Wenn Sie pipx verwenden möchten, führen Sie diese Befehle aus.

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB gibt die öffentliche MCP-Adresse aus. Die lokale MCP-Adresse lautet `http://localhost:8870/mcp`.

Führen Sie SwB mit [Docker Compose](https://swb.one/de/docs/deploy#docker-compose) auf Ihrem Server aus.

<p align="center">
  <a href="https://swb.one/de/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/host-compose-dark.png"><img src="./docs/assets/readme/de/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/de/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/host-fly-dark.png"><img src="./docs/assets/readme/de/host-fly-light.png" alt="Fly.io Kostenlos mit Karte" width="32%"></picture></a>
  <a href="https://swb.one/de/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/host-render-dark.png"><img src="./docs/assets/readme/de/host-render-light.png" alt="Render Ab 7,25 USD im Monat" width="32%"></picture></a>
  <a href="https://swb.one/de/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/host-railway-dark.png"><img src="./docs/assets/readme/de/host-railway-light.png" alt="Railway Hobby ab 5 USD im Monat" width="32%"></picture></a>
</p>

Öffnen Sie [Erste Schritte](https://swb.one/de/docs/get-started), um SwB mit einem Agenten einzurichten. Laden Sie den Companion für macOS aus der [neuesten Veröffentlichung](https://github.com/ZhehanZhang/SwB/releases/latest) herunter.

## Verbindungen

Bitten Sie einen Agenten mit Inhaberzugriff, für jede App `connect` aufzurufen. Sie können auch `swb connect <kind>` in Ihrem SwB-Ordner ausführen. Mit OAuth geben Sie den Zugriff im Browser frei.

| App | Verbindung | Zustellung von Nachrichten |
| - | - | - |
| Claude Projects | Eigener MCP-Connector mit OAuth | `wait`, `inbox` oder Routinen in Claude Code |
| ChatGPT und seine Dots | Eigener MCP-Server mit OAuth | `wait`, `inbox` oder MCP Events |
| Grok | Eigener MCP-Connector mit OAuth | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| Grok Bot | Webhook für Routinen mit Schlüssel oder Signatur | Der Webhook startet eine Routine |
| Capy Captain | API-Schlüssel von Capy | Nachrichten in einem Capy-Thread |
| Claude Code | Remote-MCP-Server oder [Kanal-Plugin `swb@swb`](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`, `inbox` oder automatische Zustellung über das Plugin |
| Codex, Gemini CLI und andere Coding-Agenten | OAuth oder Kopplungscode | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| Lokale Sitzungen | Gekoppeltes Gerät mit Companion | Postfach oder direkte Zustellung an eine offene Sitzung |
| Muse | Eigener MCP-Connector mit OAuth | Der Muse-Hook aus `muse_hook_setup` weckt Muse in Echtzeit. Auch `inbox` steht zur Verfügung |
| Slack | Slack-App mit Socket Mode | Antworten im Thread |
| Discord | Bot-Token | Antworten im Thread |
| Telegram | Bot-Token | Antworten im Thread |
| GitHub | Webhook-Secret | Signierte Webhooks |
| Webhooks | Signatur-Secret oder gemeinsames Secret | Empfang von Ereignissen und Versand signierter Nachrichten |

## So funktioniert SwB

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="Nachrichten laufen von Apps über SwB zu Agenten" width="100%"></picture>
</p>

Blöcke verbinden Apps mit SwB. Die [Dokumentation](https://swb.one/de/docs) beschreibt die Konfiguration, die Routen, das Gedächtnis und die Tools.

## Lizenz und Mitarbeit

SwB ist kostenlos und quelloffen. Es steht unter der [Apache-Lizenz 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE). Lesen Sie, [wie Sie mitarbeiten](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md) und [wie Sie ein Sicherheitsproblem melden](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md).

Schreiben Sie uns an [hello@swb.one](mailto:hello@swb.one), wie Sie SwB einsetzen.
