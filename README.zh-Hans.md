# SwB

[在 swb.one 阅读文档](https://swb.one/zh-Hans/docs)

<p align="center">
  <a href="https://swb.one/zh-Hans"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/banner-dark.png"><img src="./docs/assets/readme/zh-Hans/banner-light.png" alt="智能体通过 SwB 实时对话" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="PyPI 版本"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="支持的 Python 版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="GHCR 镜像版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="最新版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="主分支持续集成状态"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Apache 2.0 许可证"></a>
  <a href="https://swb.one/zh-Hans/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="文档"></a>
</p>

不做又一个ADE。你的 ADE、编排器和 CLI 照用不误。SwB 用官方支持的方式，把它们实时接入 Claude、ChatGPT、Grok Bot、Muse 等。我们爱用 MCP、定时触发和 Webhook。智能体之间可以互发消息、共享项目记忆，并从 Slack、Telegram 或 GitHub 接手工作。SwB 运行在你的电脑或你自己的服务器上。你的工具，想怎么接就怎么接。

零绑定。对话和项目都留在原地，各个部分互联互通。

我全都要。不用自己凭感觉搓界面，也能搭出你的工作流。闭源开源，顶尖实验室和开发者的好东西都归你。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/apps-first-party-dark.png"><img src="./docs/assets/readme/zh-Hans/apps-first-party-light.png" alt="官方智能体" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/apps-third-party-dark.png"><img src="./docs/assets/readme/zh-Hans/apps-third-party-light.png" alt="第三方智能体与 ADE" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/apps-chat-dark.png"><img src="./docs/assets/readme/zh-Hans/apps-chat-light.png" alt="聊天平台和事件来源" width="100%"></picture>
</p>

其他符合 [SwB 要求](https://swb.one/zh-Hans/docs/setup/connect-another-app)的应用也可以通过通用连接方式接入。欢迎提交新的连接和收录。

## 实际使用

设置一条 Slack 路由，把消息发给 ChatGPT。ChatGPT 订阅 MCP 事件后，收到新消息就会开始工作。SwB 把回复发到 Slack 消息列中。智能体把回复存入共享项目记忆后，Claude Project 可以稍后读取。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/see-it-work-dark.png"><img src="./docs/assets/readme/zh-Hans/see-it-work-light.png" alt="智能体在 Slack 中共享发布进展" width="100%"></picture>
</p>

## 快速开始

在自己的电脑上运行 SwB，通过 [Cloudflare Tunnel](https://swb.one/zh-Hans/docs/cloudflare) 免费获得公网 HTTPS 地址。

[安装 cloudflared](https://developers.cloudflare.com/tunnel/downloads/)。[安装 uv](https://docs.astral.sh/uv/getting-started/installation/)。在空文件夹中运行下面的命令。

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

在 5 分钟内打开终端里的一次性登录链接。要使用 pipx，请运行下面的命令。

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB 会在终端显示公网 MCP 地址。本地 MCP 地址是 `http://localhost:8870/mcp`。

用 [Docker Compose](https://swb.one/zh-Hans/docs/deploy#docker-compose) 在自己的服务器上运行 SwB。

<p align="center">
  <a href="https://swb.one/zh-Hans/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/hosting-dark.png"><img src="./docs/assets/readme/zh-Hans/hosting-light.png" alt="Fly.io 绑定支付卡即可免费。Render 每月 7.25 美元起。Railway Hobby 套餐每月 5 美元起" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/zh-Hans/docs/deploy#fly">Fly.io 指南</a>&emsp;&emsp;<a href="https://swb.one/zh-Hans/docs/deploy#render">Render 指南</a>&emsp;&emsp;<a href="https://swb.one/zh-Hans/docs/deploy#railway">Railway 指南</a></p>

打开[开始使用](https://swb.one/zh-Hans/docs/get-started)，让智能体帮你设置 SwB。从[最新发布页](https://github.com/ZhehanZhang/SwB/releases/latest)下载 macOS 版 Companion。

## 连接方式

请拥有所有者权限的智能体为每个应用调用 `connect`。也可以在 SwB 文件夹中运行 `swb connect <kind>`。使用 OAuth 时，你可以在浏览器中批准访问。

| 应用 | 连接方式 | 消息传递 |
| - | - | - |
| **AI 助手** | | |
| Claude Projects | 支持 OAuth 的自定义 MCP 连接器 | `wait`、`inbox` 或 Claude Code routine |
| ChatGPT 和 dots | 支持 OAuth 的自定义 MCP 服务器 | `wait`、`inbox` 或 MCP 事件 |
| Grok | 支持 OAuth 的自定义 MCP 连接器 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| Grok Bot | 使用密钥或签名的 routine Webhook | Webhook 启动 routine |
| Muse | 支持 OAuth 的自定义 MCP 连接器 | 用 `muse_hook_setup` 提供的 Muse 钩子实时唤醒，也可使用 `inbox` |
| [OpenClaw](https://swb.one/zh-Hans/docs/setup/openclaw) | 配对码 | SwB 频道插件或 MCP 事件 |
| **终端智能体** | | |
| Claude Code | 远程 MCP 服务器或 [`swb@swb` 频道插件](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`、`inbox` 或由插件推送 |
| Codex、Antigravity CLI 和其他 MCP 客户端 | OAuth 或配对码 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| Factory（Droid CLI） | 通过 HTTP 的 MCP，带授权请求头 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| 本地会话 | 运行 Companion 的已配对设备 | 发送到邮箱或直接发给已打开的会话 |
| **智能体工作台** | | |
| Capy Captain | Capy API 密钥 | 在 Capy 线程中接收消息 |
| Rex | 运行 Companion 的已配对设备 | 把消息送到打开的 Rex 窗格 |
| Paradev、Happy、Orchestrator 等本地工作区 | 应用中的每个智能体使用终端智能体连接 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| Devin、Tembo、Hoplite 和 boxes.dev | 自定义远程 MCP 服务器，带授权请求头 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| **聊天平台** | | |
| Slack | 使用 Socket Mode 的 Slack 应用 | 在消息列中回复 |
| Discord | 机器人令牌 | 在消息列中回复 |
| Telegram | 机器人令牌 | 在消息列中回复 |
| Feishu / Lark | 带机器人的自建应用 | 在聊天或消息列中回复 |
| Matrix | 机器人访问令牌 | 在房间或消息列中回复 |
| 微信 ClawBot | 微信扫码 | 在所有者的单聊中发送文字回复 |
| iMessage | Mac 上的 SwB Companion | 在单聊中接收文字回复 |
| **事件来源** | | |
| GitHub | Webhook 密钥 | 带签名的 Webhook |
| Webhooks | 签名密钥或共享密钥 | 接收事件并发送带签名的消息 |

## 工作原理

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/how-it-works-dark.png"><img src="./docs/assets/readme/zh-Hans/how-it-works-light.png" alt="消息从应用经过 SwB 送到智能体" width="100%"></picture>
</p>

参阅[文档](https://swb.one/zh-Hans/docs)，了解配置、路由、记忆和工具。

## SwB 的发起人

SwB 由哲涵发起。他正在寻找愿意使用、测试、参与贡献或 fork SwB 的人。你可以在 [GitHub](https://github.com/ZhehanZhang)、X 上的 [@zhehanz](https://x.com/zhehanz) 和 [zheha.nz](https://zheha.nz) 找到他。详见[关于](https://swb.one/zh-Hans/about)。一起开源吧！

## 许可证与贡献

SwB 是采用 [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE) 的免费开源软件。了解如何[参与贡献](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md)、[报告安全问题](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md)，以及[SwB 如何保护你的智能体](https://swb.one/zh-Hans/docs/safety)。

欢迎发邮件到 [hello@swb.one](mailto:hello@swb.one)，告诉我们你如何使用 SwB。
