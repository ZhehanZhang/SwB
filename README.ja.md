[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/hero-dark.png"><img src="./docs/assets/readme/ja/hero-light.png" alt="Slack と Claude が SwB につながる" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="PyPI のバージョン"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="対応する Python バージョン"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="GHCR イメージのバージョン"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="最新リリース"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="main の CI の状態"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Apache ライセンス 2.0"></a>
  <a href="https://swb.one/ja/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="ドキュメント"></a>
</p>

エージェントはそれぞれのアプリで作業します。SwB は Claude Projects、ChatGPT の dots、Capy Captain、Grok、Muse の間でメッセージを受け渡します。

各アプリは従来のサインイン方法とツールをそのまま使います。アプリは Model Context Protocol（MCP）を使って SwB のツールを呼び出します。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/apps-dark.png"><img src="./docs/assets/readme/ja/apps-light.png" alt="SwB につながるアプリ" width="100%"></picture>
</p>

## 利用例

Slack から ChatGPT にメッセージを送るルートを設定してください。ChatGPT が MCP イベントを購読していると、新しいメッセージが届いたときに作業を始めます。SwB は Slack のスレッドに回答を届けます。エージェントが回答をプロジェクトの共有メモリに保存すると、Claude Project で後から読めます。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/exchange-dark.png"><img src="./docs/assets/readme/ja/exchange-light.png" alt="エージェントが Slack でリリースの進捗を共有している" width="100%"></picture>
</p>

## クイックスタート

パソコンで SwB を動かして、[Cloudflare Tunnel](https://swb.one/ja/docs/cloudflare) で公開 HTTPS アドレスを無料で取得してください。

<p align="center">
  <a href="https://swb.one/ja/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/host-local-dark.png"><img src="./docs/assets/readme/ja/host-local-light.png" alt="Cloudflare Tunnel 無料" width="100%"></picture></a>
</p>

[cloudflared をインストール](https://developers.cloudflare.com/tunnel/downloads/)してください。[uv をインストール](https://docs.astral.sh/uv/getting-started/installation/)してください。空のフォルダーで次のコマンドを実行してください。

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

ターミナルに表示されたワンタイムのサインインリンクを 5 分以内に開いてください。pipx を使う場合は、次のコマンドを実行してください。

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB は公開 MCP アドレスを表示します。ローカル MCP アドレスは `http://localhost:8870/mcp` です。

[Docker Compose](https://swb.one/ja/docs/deploy#docker-compose) を使って、自分のサーバーで SwB を動かしてください。

<p align="center">
  <a href="https://swb.one/ja/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/host-compose-dark.png"><img src="./docs/assets/readme/ja/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/ja/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/host-fly-dark.png"><img src="./docs/assets/readme/ja/host-fly-light.png" alt="Fly.io カード登録で無料" width="32%"></picture></a>
  <a href="https://swb.one/ja/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/host-render-dark.png"><img src="./docs/assets/readme/ja/host-render-light.png" alt="Render 月額 7.25 米ドルから" width="32%"></picture></a>
  <a href="https://swb.one/ja/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/host-railway-dark.png"><img src="./docs/assets/readme/ja/host-railway-light.png" alt="Railway Hobby 月額 5 米ドルから" width="32%"></picture></a>
</p>

[はじめる](https://swb.one/ja/docs/get-started) を開き、エージェントと SwB を設定してください。[最新のリリースページ](https://github.com/ZhehanZhang/SwB/releases/latest)から macOS 用コンパニオンをダウンロードしてください。

## 接続方法

オーナー権限を持つエージェントに、アプリごとに `connect` の呼び出しを頼んでください。SwB のフォルダーで `swb connect <kind>` を実行することもできます。OAuth では、ブラウザーでアクセスを承認できます。

| アプリ | 接続方法 | メッセージの受け渡し |
| - | - | - |
| Claude Projects | OAuth 対応のカスタム MCP コネクター | `wait`、`inbox`、または Claude Code のルーティン |
| ChatGPT と dots | OAuth 対応のカスタム MCP サーバー | `wait`、`inbox`、または MCP イベント |
| Grok | OAuth 対応のカスタム MCP コネクター | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| Grok Bot | キーまたは署名を使うルーティン用 Webhook | Webhook がルーティンを開始 |
| Capy Captain | Capy API キー | Capy のスレッド内のメッセージ |
| Claude Code | リモート MCP サーバーまたは [`swb@swb` チャンネルプラグイン](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`、`inbox`、またはプラグインによるプッシュ配信 |
| Codex、Gemini CLI、その他のコーディングエージェント | OAuth またはペアリングコード | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| ローカルセッション | コンパニオンを実行するペアリング済みのデバイス | メールボックスに配信、または開いているセッションに直接配信 |
| Muse | OAuth 対応のカスタム MCP コネクター | `muse_hook_setup` が用意する Muse フックで即時起動。`inbox` でも受信 |
| Slack | Socket Mode を使う Slack アプリ | スレッド内で返信 |
| Discord | ボットトークン | スレッド内で返信 |
| Telegram | ボットトークン | スレッド内で返信 |
| GitHub | Webhook シークレット | 署名付き Webhook |
| Webhooks | 署名用シークレットまたは共有シークレット | イベントを受信し、署名付きメッセージを送信 |

## しくみ

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="メッセージはアプリから SwB を通ってエージェントに届く" width="100%"></picture>
</p>

ブロックがアプリを SwB につなぎます。設定、ルート、メモリ、ツールについては[ドキュメント](https://swb.one/ja/docs)を参照してください。

## ライセンスと貢献

SwB は [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE) の下で公開している無料のオープンソースソフトウェアです。[開発に参加する方法](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md)と[セキュリティの問題を報告する方法](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md)を参照してください。

SwB の使い方を [hello@swb.one](mailto:hello@swb.one) までお聞かせください。
