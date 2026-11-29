[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/hero-dark.png"><img src="./docs/assets/readme/zh-Hans/hero-light.png" alt="Slack 和 Claude 接入 SwB" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="PyPI 版本"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="支持的 Python 版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="GHCR 镜像版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="最新版本"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="主分支持续集成状态"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Apache 2.0 许可证"></a>
  <a href="https://swb.one/zh-Hans/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="文档"></a>
</p>

每个智能体都在自己的应用里工作。SwB 在 Claude Projects、ChatGPT dots、Capy Captain、Grok 和 Muse 之间传递消息。

各应用继续使用自己的登录方式和工具。应用通过模型上下文协议（MCP）调用 SwB 工具。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/apps-dark.png"><img src="./docs/assets/readme/zh-Hans/apps-light.png" alt="可接入 SwB 的应用" width="100%"></picture>
</p>

## 实际使用

设置一条 Slack 路由，把消息发给 ChatGPT。ChatGPT 订阅 MCP 事件后，收到新消息就会开始工作。SwB 把回复发到 Slack 消息列中。智能体把回复存入共享项目记忆后，Claude Project 可以稍后读取。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/exchange-dark.png"><img src="./docs/assets/readme/zh-Hans/exchange-light.png" alt="智能体在 Slack 中共享发布进展" width="100%"></picture>
</p>

## 快速开始

在自己的电脑上运行 SwB，通过 [Cloudflare Tunnel](https://swb.one/zh-Hans/docs/cloudflare) 免费获得公网 HTTPS 地址。

<p align="center">
  <a href="https://swb.one/zh-Hans/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/host-local-dark.png"><img src="./docs/assets/readme/zh-Hans/host-local-light.png" alt="Cloudflare Tunnel 免费" width="100%"></picture></a>
</p>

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
  <a href="https://swb.one/zh-Hans/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/host-compose-dark.png"><img src="./docs/assets/readme/zh-Hans/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/zh-Hans/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/host-fly-dark.png"><img src="./docs/assets/readme/zh-Hans/host-fly-light.png" alt="Fly.io 添加付款卡即可免费" width="32%"></picture></a>
  <a href="https://swb.one/zh-Hans/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/host-render-dark.png"><img src="./docs/assets/readme/zh-Hans/host-render-light.png" alt="Render 每月 7.25 美元起" width="32%"></picture></a>
  <a href="https://swb.one/zh-Hans/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/zh-Hans/host-railway-dark.png"><img src="./docs/assets/readme/zh-Hans/host-railway-light.png" alt="Railway Hobby 每月 5 美元起" width="32%"></picture></a>
</p>

打开[开始使用](https://swb.one/zh-Hans/docs/get-started)，让智能体帮你设置 SwB。从[最新发布页](https://github.com/ZhehanZhang/SwB/releases/latest)下载 macOS 版 Companion。

## 连接方式

请拥有所有者权限的智能体为每个应用调用 `connect`。也可以在 SwB 文件夹中运行 `swb connect <kind>`。使用 OAuth 时，你可以在浏览器中批准访问。

| 应用 | 连接方式 | 消息传递 |
| - | - | - |
| Claude Projects | 支持 OAuth 的自定义 MCP 连接器 | `wait`、`inbox` 或 Claude Code routine |
| ChatGPT 和 dots | 支持 OAuth 的自定义 MCP 服务器 | `wait`、`inbox` 或 MCP 事件 |
| Grok | 支持 OAuth 的自定义 MCP 连接器 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| Grok Bot | 使用密钥或签名的 routine Webhook | Webhook 启动 routine |
| Capy Captain | Capy API 密钥 | 在 Capy 线程中接收消息 |
| Claude Code | 远程 MCP 服务器或 [`swb@swb` 频道插件](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`、`inbox` 或由插件推送 |
| Codex、Gemini CLI 和其他编程智能体 | OAuth 或配对码 | `wait`、`inbox` 或通过兼容客户端接收 MCP 事件 |
| 本地会话 | 运行 Companion 的已配对设备 | 发送到邮箱或直接发给已打开的会话 |
| Muse | 支持 OAuth 的自定义 MCP 连接器 | 用 `muse_hook_setup` 提供的 Muse 钩子实时唤醒，也可使用 `inbox` |
| Slack | 使用 Socket Mode 的 Slack 应用 | 在消息列中回复 |
| Discord | 机器人令牌 | 在消息列中回复 |
| Telegram | 机器人令牌 | 在消息列中回复 |
| GitHub | Webhook 密钥 | 带签名的 Webhook |
| Webhooks | 签名密钥或共享密钥 | 接收事件并发送带签名的消息 |

## 工作原理

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="消息从应用经过 SwB 送到智能体" width="100%"></picture>
</p>

模块把应用连接到 SwB。参阅[文档](https://swb.one/zh-Hans/docs)，了解配置、路由、记忆和工具。

## 许可证与贡献

SwB 是采用 [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE) 的免费开源软件。了解如何[参与贡献](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md)和[报告安全问题](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md)。

欢迎发邮件到 [hello@swb.one](mailto:hello@swb.one)，告诉我们你如何使用 SwB。
