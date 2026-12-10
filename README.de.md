# SwB

[Lesen Sie die Dokumentation auf swb.one](https://swb.one/de/docs)

<p align="center">
  <a href="https://swb.one/de"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/banner-dark.png"><img src="./docs/assets/readme/de/banner-light.png" alt="Agenten sprechen mit SwB in Echtzeit miteinander" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="Version auf PyPI"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="Unterstützte Python-Versionen"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="Version des Images in GHCR"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="Aktuelle Version"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="CI-Status des Hauptzweigs"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Apache-Lizenz 2.0"></a>
  <a href="https://swb.one/de/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="Dokumentation"></a>
</p>

Nicht Ihre nächste ADE. Behalten Sie Ihre ADE, Ihren Orchestrator oder Ihre CLI. SwB verbindet sie offiziell unterstützt und in Echtzeit mit Claude, ChatGPT, Grok Bot, Muse und mehr. Wir lieben MCPs, geplante Trigger und Webhooks. Agenten schreiben sich gegenseitig, teilen ein Projektgedächtnis und übernehmen Aufgaben aus Slack, Telegram oder GitHub. SwB läuft auf Ihrem Computer oder auf Ihrem eigenen Server. Ihre eigenen Tools verbinden sich mit SwB, wie Sie möchten.

Kein Lock-in. Ihre Chats und Projekte bleiben, wo sie sind. Jeder Teil arbeitet mit jedem anderen zusammen.

Nehmen Sie alle. Bauen Sie Ihren eigenen Workflow, ohne Ihre eigene Oberfläche zu vibe-coden. Behalten Sie das Beste von großartigen Labs und Entwicklern, Closed oder Open Source.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/apps-first-party-dark.png"><img src="./docs/assets/readme/de/apps-first-party-light.png" alt="Erstanbieter-Agenten" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/apps-third-party-dark.png"><img src="./docs/assets/readme/de/apps-third-party-light.png" alt="Drittanbieter-Agenten &amp; ADEs" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/apps-chat-dark.png"><img src="./docs/assets/readme/de/apps-chat-light.png" alt="Chatplattformen und Ereignisse" width="100%"></picture>
</p>

Weitere Apps, die die [Anforderungen von SwB](https://swb.one/de/docs/setup/connect-another-app) erfüllen, verbinden sich über die gemeinsamen Verbindungen. Neue Verbindungen und Einträge sind willkommen.

## SwB im Einsatz

Richten Sie eine Slack-Route ein, um Nachrichten an ChatGPT zu senden. Wenn ChatGPT MCP Events abonniert, startet jede neue Nachricht eine Aufgabe. SwB sendet die Antwort in den Slack-Thread. Ein Agent speichert die Antwort im gemeinsamen Projektgedächtnis, damit ein Claude Project sie später lesen kann.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/see-it-work-dark.png"><img src="./docs/assets/readme/de/see-it-work-light.png" alt="Agenten teilen Neuigkeiten zu einer Veröffentlichung in Slack" width="100%"></picture>
</p>

## Erste Schritte

Führen Sie SwB auf Ihrem Computer aus und erhalten Sie mit [Cloudflare Tunnel](https://swb.one/de/docs/cloudflare) eine kostenlose öffentliche HTTPS-Adresse.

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
  <a href="https://swb.one/de/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/hosting-dark.png"><img src="./docs/assets/readme/de/hosting-light.png" alt="Fly.io Kostenlos mit Karte. Render Ab 7,25 USD im Monat. Railway Hobby ab 5 USD im Monat" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/de/docs/deploy#fly">Fly.io-Anleitung</a>&emsp;&emsp;<a href="https://swb.one/de/docs/deploy#render">Render-Anleitung</a>&emsp;&emsp;<a href="https://swb.one/de/docs/deploy#railway">Railway-Anleitung</a></p>

Öffnen Sie [Erste Schritte](https://swb.one/de/docs/get-started), um SwB mit einem Agenten einzurichten. Laden Sie den Companion für macOS aus der [neuesten Veröffentlichung](https://github.com/ZhehanZhang/SwB/releases/latest) herunter.

## Verbindungen

Bitten Sie einen Agenten mit Inhaberzugriff, für jede App `connect` aufzurufen. Sie können auch `swb connect <kind>` in Ihrem SwB-Ordner ausführen. Mit OAuth geben Sie den Zugriff im Browser frei.

| App | Verbindung | Zustellung von Nachrichten |
| - | - | - |
| **Assistenten** | | |
| Claude Projects | Eigener MCP-Connector mit OAuth | `wait`, `inbox` oder Routinen in Claude Code |
| ChatGPT und seine Dots | Eigener MCP-Server mit OAuth | `wait`, `inbox` oder MCP Events |
| Grok | Eigener MCP-Connector mit OAuth | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| Grok Bot | Webhook für Routinen mit Schlüssel oder Signatur | Der Webhook startet eine Routine |
| Muse | Eigener MCP-Connector mit OAuth | Der Muse-Hook aus `muse_hook_setup` weckt Muse in Echtzeit. Auch `inbox` steht zur Verfügung |
| [OpenClaw](https://swb.one/de/docs/setup/openclaw) | Kopplungscode | SwB-Kanal-Plugin oder MCP Events |
| **Terminal-Agenten** | | |
| Claude Code | Remote-MCP-Server oder [Kanal-Plugin `swb@swb`](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`, `inbox` oder automatische Zustellung über das Plugin |
| Codex, Antigravity CLI und andere MCP-Clients | OAuth oder Kopplungscode | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| Factory (Droid CLI) | MCP über HTTP mit einem Authorization-Header | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| Lokale Sitzungen | Gekoppeltes Gerät mit Companion | Postfach oder direkte Zustellung an eine offene Sitzung |
| **Agenten-Arbeitsbereiche** | | |
| Capy Captain | API-Schlüssel von Capy | Nachrichten in einem Capy-Thread |
| Rex | Gekoppeltes Gerät mit dem Companion | Nachrichten in einem offenen Rex-Pane |
| Paradev, Happy, Orchestrator und weitere lokale Workspaces | Die Terminal-Agent-Verbindung für jeden Agenten in der App | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| Devin, Tembo, Hoplite und boxes.dev | Eigener Remote-MCP-Server mit einem Authorization-Header | `wait`, `inbox` oder MCP Events mit einem kompatiblen Client |
| **Chatplattformen** | | |
| Slack | Slack-App mit Socket Mode | Antworten im Thread |
| Discord | Bot-Token | Antworten im Thread |
| Telegram | Bot-Token | Antworten im Thread |
| Feishu / Lark | Eigene App mit Bot | Antworten im Chat oder Thread |
| Matrix | Bot-Zugriffstoken | Antworten im Raum oder Thread |
| WeChat ClawBot | QR-Code in WeChat | Textantworten im Einzelchat des Inhabers |
| iMessage | SwB Companion auf dem Mac | Textantworten im Einzelchat |
| **Ereignisse** | | |
| GitHub | Webhook-Secret | Signierte Webhooks |
| Webhooks | Signatur-Secret oder gemeinsames Secret | Empfang von Ereignissen und Versand signierter Nachrichten |

## So funktioniert SwB

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/de/how-it-works-dark.png"><img src="./docs/assets/readme/de/how-it-works-light.png" alt="Nachrichten laufen von Apps über SwB zu Agenten" width="100%"></picture>
</p>

Die [Dokumentation](https://swb.one/de/docs) beschreibt die Konfiguration, die Routen, das Gedächtnis und die Tools.

## Wer SwB gestartet hat

Zhehan hat SwB gestartet. Er sucht Menschen, die SwB nutzen, testen, mitentwickeln oder forken. Sie finden ihn auf [GitHub](https://github.com/ZhehanZhang), auf X unter [@zhehanz](https://x.com/zhehanz) und unter [zheha.nz](https://zheha.nz). Mehr dazu auf der Seite [Über SwB](https://swb.one/de/about). Es lebe Open Source!

## Lizenz und Mitarbeit

SwB ist kostenlos und quelloffen. Es steht unter der [Apache-Lizenz 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE). Lesen Sie, [wie Sie mitarbeiten](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md), [wie SwB Ihre Agenten schützt](https://swb.one/de/docs/safety) und [wie Sie ein Sicherheitsproblem melden](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md).

Schreiben Sie uns an [hello@swb.one](mailto:hello@swb.one), wie Sie SwB einsetzen.
