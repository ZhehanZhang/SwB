# SwB

[在 swb.one 閱讀文件](https://swb.one/zh-Hant/docs)

<p align="center">
  <a href="https://swb.one/zh-Hant"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/banner-dark.png"><img src="./docs/assets/readme/zh-Hant/banner-light.png" alt="代理透過 SwB 即時對話" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="PyPI 版本"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="支援的 Python 版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="GHCR 映像檔版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="最新版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="主分支的持續整合狀態"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Apache 2.0 授權條款"></a>
  <a href="https://swb.one/zh-Hant/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="文件"></a>
</p>

不做又一個ADE。你的 ADE、編排工具和 CLI 照用不誤。SwB 用官方支援的方式，把它們即時接上 Claude、ChatGPT、Grok Bot、Muse 等。我們愛用 MCP、排程觸發和 Webhook。代理之間可以互傳訊息、共用專案記憶，並從 Slack、Telegram 或 GitHub 接手工作。SwB 在你的電腦或你自己的伺服器上執行。你的工具，想怎麼接就怎麼接。

零綁定。對話和專案都留在原處，各個部分互通無礙。

我全都要。不必自己憑感覺刻介面，也能搭出你的工作流程。閉源開源，頂尖實驗室和開發者的好東西都歸你。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/apps-first-party-dark.png"><img src="./docs/assets/readme/zh-Hant/apps-first-party-light.png" alt="官方代理" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/apps-third-party-dark.png"><img src="./docs/assets/readme/zh-Hant/apps-third-party-light.png" alt="第三方代理與 ADE" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/apps-chat-dark.png"><img src="./docs/assets/readme/zh-Hant/apps-chat-light.png" alt="聊天平台和事件來源" width="100%"></picture>
</p>

其他符合 [SwB 要求](https://swb.one/zh-Hant/docs/setup/connect-another-app)的應用程式也可以透過通用連線方式接入。歡迎提交新的連線和收錄。

## 實際使用

設定一條 Slack 路由，把訊息送給 ChatGPT。ChatGPT 訂閱 MCP 事件後，收到新訊息就會開始工作。SwB 會把回覆送到 Slack 討論串。代理把回覆存進共用的專案記憶後，Claude Project 可以稍後讀取。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/see-it-work-dark.png"><img src="./docs/assets/readme/zh-Hant/see-it-work-light.png" alt="代理在 Slack 分享發布進度" width="100%"></picture>
</p>

## 快速開始

在自己的電腦上執行 SwB，透過 [Cloudflare Tunnel](https://swb.one/zh-Hant/docs/cloudflare) 免費取得公開的 HTTPS 網址。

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
  <a href="https://swb.one/zh-Hant/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/hosting-dark.png"><img src="./docs/assets/readme/zh-Hant/hosting-light.png" alt="Fly.io 綁定付款卡即可免費。Render 每月 7.25 美元起。Railway Hobby 方案每月 5 美元起" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/zh-Hant/docs/deploy#fly">Fly.io 指南</a>&emsp;&emsp;<a href="https://swb.one/zh-Hant/docs/deploy#render">Render 指南</a>&emsp;&emsp;<a href="https://swb.one/zh-Hant/docs/deploy#railway">Railway 指南</a></p>

開啟[開始使用](https://swb.one/zh-Hant/docs/get-started)，讓代理協助你設定 SwB。從[最新發行頁面](https://github.com/ZhehanZhang/SwB/releases/latest)下載 macOS 版 Companion。

## 連線方式

請具備擁有者存取權的代理為各個應用程式呼叫 `connect`。你也可以在 SwB 資料夾中執行 `swb connect <kind>`。使用 OAuth 時，你可以在瀏覽器中核准存取。

| 應用程式 | 連線方式 | 訊息傳遞 |
| - | - | - |
| **AI 助理** | | |
| Claude Projects | 支援 OAuth 的自訂 MCP 連接器 | `wait`、`inbox` 或 Claude Code routine |
| ChatGPT 和 dots | 支援 OAuth 的自訂 MCP 伺服器 | `wait`、`inbox` 或 MCP 事件 |
| Grok | 支援 OAuth 的自訂 MCP 連接器 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| Grok Bot | 使用金鑰或簽章的 routine Webhook | Webhook 會啟動 routine |
| Muse | 支援 OAuth 的自訂 MCP 連接器 | 用 `muse_hook_setup` 提供的 Muse 掛鉤即時喚醒，也可使用 `inbox` |
| [OpenClaw](https://swb.one/zh-Hant/docs/setup/openclaw) | 配對碼 | SwB 頻道外掛程式或 MCP 事件 |
| **終端機代理** | | |
| Claude Code | 遠端 MCP 伺服器或 [`swb@swb` 頻道外掛程式](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`、`inbox` 或透過外掛程式推送 |
| Codex、Antigravity CLI 和其他 MCP 用戶端 | OAuth 或配對碼 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| Factory（Droid CLI） | 透過 HTTP 的 MCP，附授權標頭 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| 本機工作階段 | 執行 Companion 的已配對裝置 | 送到信箱或直接送到已開啟的工作階段 |
| **代理工作台** | | |
| Capy Captain | Capy API 金鑰 | 在 Capy 討論串中接收訊息 |
| Rex | 執行 Companion 的已配對裝置 | 把訊息送到開啟的 Rex 窗格 |
| Paradev、Happy、Orchestrator 等本機工作區 | 應用程式中的每個代理使用終端機代理連線 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| Devin、Tembo、Hoplite 和 boxes.dev | 自訂遠端 MCP 伺服器，附授權標頭 | `wait`、`inbox` 或透過相容的用戶端接收 MCP 事件 |
| **聊天平台** | | |
| Slack | 使用 Socket Mode 的 Slack 應用程式 | 在討論串中回覆 |
| Discord | 機器人權杖 | 在討論串中回覆 |
| Telegram | 機器人權杖 | 在討論串中回覆 |
| Feishu / Lark | 附機器人的自建應用程式 | 在聊天或討論串中回覆 |
| Matrix | 機器人存取權杖 | 在聊天室或討論串中回覆 |
| WeChat ClawBot | 用 WeChat 掃描行動條碼 | 在擁有者的一對一聊天中傳送文字回覆 |
| iMessage | Mac 上的 SwB Companion | 在一對一聊天中接收文字回覆 |
| **事件來源** | | |
| GitHub | Webhook 密鑰 | 附有簽章的 Webhook |
| Webhooks | 簽署密鑰或共用密鑰 | 接收事件並傳送附有簽章的訊息 |

## 運作方式

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hant/how-it-works-dark.png"><img src="./docs/assets/readme/zh-Hant/how-it-works-light.png" alt="訊息從應用程式經過 SwB 送到代理" width="100%"></picture>
</p>

請參閱[文件](https://swb.one/zh-Hant/docs)，了解設定、路由、記憶和工具。

## SwB 的發起人

SwB 由 Zhehan 發起。他正在尋找願意使用、測試、參與貢獻或 fork SwB 的夥伴。你可以在 [GitHub](https://github.com/ZhehanZhang)、X 上的 [@zhehanz](https://x.com/zhehanz) 和 [zheha.nz](https://zheha.nz) 找到他。詳見[關於](https://swb.one/zh-Hant/about)。一起開源吧！

## 授權與貢獻

SwB 是採用 [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE) 授權的免費開放原始碼軟體。請參閱[如何參與貢獻](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md)、[如何回報安全問題](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md)，以及[SwB 如何保護你的代理](https://swb.one/zh-Hant/docs/safety)。

歡迎來信 [hello@swb.one](mailto:hello@swb.one)，和我們分享你如何使用 SwB。
