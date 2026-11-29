[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/hero-dark.png"><img src="./docs/assets/readme/zh-Hant/hero-light.png" alt="Slack 和 Claude 接上 SwB" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="PyPI 版本"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="支援的 Python 版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="GHCR 映像檔版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="最新版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="主分支的持續整合狀態"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Apache 2.0 授權條款"></a>
  <a href="https://swb.one/zh-Hant/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="文件"></a>
</p>

每個代理都在自己的應用程式裡工作。SwB 在 Claude Projects、ChatGPT dots、Capy Captain、Grok 和 Muse 之間傳遞訊息。

各個應用程式沿用自己的登入方式和工具。應用程式透過 Model Context Protocol（MCP）呼叫 SwB 工具。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/apps-dark.png"><img src="./docs/assets/readme/zh-Hant/apps-light.png" alt="可接上 SwB 的應用" width="100%"></picture>
</p>

## 實際使用

設定一條 Slack 路由，把訊息送給 ChatGPT。ChatGPT 訂閱 MCP 事件後，收到新訊息就會開始工作。SwB 會把回覆送到 Slack 討論串。代理把回覆存進共用的專案記憶後，Claude Project 可以稍後讀取。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/exchange-dark.png"><img src="./docs/assets/readme/zh-Hant/exchange-light.png" alt="代理在 Slack 分享發布進度" width="100%"></picture>
</p>

## 快速開始

在自己的電腦上執行 SwB，透過 [Cloudflare Tunnel](https://swb.one/zh-Hant/docs/cloudflare) 免費取得公開的 HTTPS 網址。

<p align="center">
  <a href="https://swb.one/zh-Hant/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/host-local-dark.png"><img src="./docs/assets/readme/zh-Hant/host-local-light.png" alt="Cloudflare Tunnel 免費" width="100%"></picture></a>
</p>

[安裝 cloudflared](https://developers.cloudflare.com/tunnel/downloads/)。[安裝 uv](https://docs.astral.sh/uv/getting-started/installation/)。在空資料夾中執行下列指令。

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

在 5 分鐘內開啟終端機顯示的一次性登入連結。要使用 pipx，請執行下列指令。

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB 會在終端機顯示公開的 MCP 網址。本機 MCP 位址是 `http://localhost:8870/mcp`。

用 [Docker Compose](https://swb.one/zh-Hant/docs/deploy#docker-compose) 在自己的伺服器上執行 SwB。

<p align="center">
  <a href="https://swb.one/zh-Hant/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/host-compose-dark.png"><img src="./docs/assets/readme/zh-Hant/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/zh-Hant/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/host-fly-dark.png"><img src="./docs/assets/readme/zh-Hant/host-fly-light.png" alt="Fly.io 新增付款卡即可免費" width="32%"></picture></a>
  <a href="https://swb.one/zh-Hant/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/host-render-dark.png"><img src="./docs/assets/readme/zh-Hant/host-render-light.png" alt="Render 每月 7.25 美元起" width="32%"></picture></a>
  <a href="https://swb.one/zh-Hant/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/host-railway-dark.png"><img src="./docs/assets/readme/zh-Hant/host-railway-light.png" alt="Railway Hobby 每月 5 美元起" width="32%"></picture></a>
</p>

開啟[開始使用](https://swb.one/zh-Hant/docs/get-started)，讓代理協助你設定 SwB。從[最新發行頁面](https://github.com/ZhehanZhang/SwB/releases/latest)下載 macOS 版 Companion。

## 連線方式

請具備擁有者存取權的代理為各個應用程式呼叫 `connect`。你也可以在 SwB 資料夾中執行 `swb connect <kind>`。使用 OAuth 時，你可以在瀏覽器中核准存取。

| 應用程式 | 連線方式 | 訊息傳遞 |
| - | - | - |
| Claude Projects | 支援 OAuth 的自訂 MCP 連接器 | `wait`、`inbox` 或 Claude Code routine |
| ChatGPT 和 dots | 支援 OAuth 的自訂 MCP 伺服器 | `wait`、`inbox` 或 MCP 事件 |
| Grok | 支援 OAuth 的自訂 MCP 連接器 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| Grok Bot | 使用金鑰或簽章的 routine Webhook | Webhook 會啟動 routine |
| Capy Captain | Capy API 金鑰 | 在 Capy 討論串中接收訊息 |
| Claude Code | 遠端 MCP 伺服器或 [`swb@swb` 頻道外掛程式](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`、`inbox` 或透過外掛程式推送 |
| Codex、Gemini CLI 和其他程式開發代理 | OAuth 或配對碼 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| 本機工作階段 | 執行 Companion 的已配對裝置 | 送到信箱或直接送到已開啟的工作階段 |
| Muse | 支援 OAuth 的自訂 MCP 連接器 | 用 `muse_hook_setup` 提供的 Muse 掛鉤即時喚醒，也可使用 `inbox` |
| Slack | 使用 Socket Mode 的 Slack 應用程式 | 在討論串中回覆 |
| Discord | 機器人權杖 | 在討論串中回覆 |
| Telegram | 機器人權杖 | 在討論串中回覆 |
| GitHub | Webhook 密鑰 | 附有簽章的 Webhook |
| Webhooks | 簽署密鑰或共用密鑰 | 接收事件並傳送附有簽章的訊息 |

## 運作方式

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="訊息從應用經過 SwB 送到代理" width="100%"></picture>
</p>

模組把應用程式連接到 SwB。請參閱[文件](https://swb.one/zh-Hant/docs)，了解設定、路由、記憶和工具。

## 授權與貢獻

SwB 是採用 [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE) 授權的免費開放原始碼軟體。請參閱[如何參與貢獻](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md)和[如何回報安全問題](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md)。

歡迎來信 [hello@swb.one](mailto:hello@swb.one)，和我們分享你如何使用 SwB。
