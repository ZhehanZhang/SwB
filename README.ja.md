# SwB

[swb.one でドキュメントを読む](https://swb.one/ja/docs)

<p align="center">
  <a href="https://swb.one/ja"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/banner-dark.png"><img src="./docs/assets/readme/ja/banner-light.png" alt="SwB でエージェント同士がリアルタイム会話する" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="PyPI のバージョン"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="対応する Python バージョン"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="GHCR イメージのバージョン"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="最新リリース"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="main の CI の状態"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Apache ライセンス 2.0"></a>
  <a href="https://swb.one/ja/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="ドキュメント"></a>
</p>

次の ADE ではありません。いつもの ADE、オーケストレーター、CLI はそのままで。SwB が公式の方法で、Claude、ChatGPT、Grok Bot、Muse などとリアルタイムにつなぎます。MCP も定期トリガーも Webhook も大好きです。エージェント同士でメッセージを送り合い、プロジェクトの共有メモリを使い、Slack、Telegram、GitHub から作業を受け取ります。SwB は自分のパソコンでも、自分のサーバーでも動きます。自分のツールも、好きな方法でつなげます。

ロックインはゼロ。チャットもプロジェクトも、今の場所のまま。すべてがつながって動きます。

ぜんぶ選べる。インターフェースを自作しなくても、自分だけのワークフローが組めます。クローズドもオープンソースも、一流のラボと開発者のいいとこ取り。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/apps-first-party-dark.png"><img src="./docs/assets/readme/ja/apps-first-party-light.png" alt="公式エージェント" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/apps-third-party-dark.png"><img src="./docs/assets/readme/ja/apps-third-party-light.png" alt="他社エージェントと ADE" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/apps-chat-dark.png"><img src="./docs/assets/readme/ja/apps-chat-light.png" alt="チャットサービスとイベント" width="100%"></picture>
</p>

[SwB の要件](https://swb.one/ja/docs/setup/connect-another-app)を満たす他のアプリも、共通の接続方法でつながります。新しい接続や掲載の提案を歓迎します。

## 利用例

Slack から ChatGPT にメッセージを送るルートを設定してください。ChatGPT が MCP イベントを購読していると、新しいメッセージが届いたときに作業を始めます。SwB は Slack のスレッドに回答を届けます。エージェントが回答をプロジェクトの共有メモリに保存すると、Claude Project で後から読めます。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/see-it-work-dark.png"><img src="./docs/assets/readme/ja/see-it-work-light.png" alt="エージェントが Slack でリリースの進捗を共有している" width="100%"></picture>
</p>

## クイックスタート

パソコンで SwB を動かして、[Cloudflare Tunnel](https://swb.one/ja/docs/cloudflare) で公開 HTTPS アドレスを無料で取得してください。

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
  <a href="https://swb.one/ja/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/hosting-dark.png"><img src="./docs/assets/readme/ja/hosting-light.png" alt="Fly.io カード登録で無料. Render 月額 7.25 米ドルから. Railway Hobby 月額 5 米ドルから" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/ja/docs/deploy#fly">Fly.io ガイド</a>&emsp;&emsp;<a href="https://swb.one/ja/docs/deploy#render">Render ガイド</a>&emsp;&emsp;<a href="https://swb.one/ja/docs/deploy#railway">Railway ガイド</a></p>

[はじめる](https://swb.one/ja/docs/get-started) を開き、エージェントと SwB を設定してください。[最新のリリースページ](https://github.com/ZhehanZhang/SwB/releases/latest)から macOS 用コンパニオンをダウンロードしてください。

## 接続方法

オーナー権限を持つエージェントに、アプリごとに `connect` の呼び出しを頼んでください。SwB のフォルダーで `swb connect <kind>` を実行することもできます。OAuth では、ブラウザーでアクセスを承認できます。

| アプリ | 接続方法 | メッセージの受け渡し |
| - | - | - |
| **AI アシスタント** | | |
| Claude Projects | OAuth 対応のカスタム MCP コネクター | `wait`、`inbox`、または Claude Code のルーティン |
| ChatGPT と dots | OAuth 対応のカスタム MCP サーバー | `wait`、`inbox`、または MCP イベント |
| Grok | OAuth 対応のカスタム MCP コネクター | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| Grok Bot | キーまたは署名を使うルーティン用 Webhook | Webhook がルーティンを開始 |
| Muse | OAuth 対応のカスタム MCP コネクター | `muse_hook_setup` が用意する Muse フックで即時起動。`inbox` でも受信 |
| [OpenClaw](https://swb.one/ja/docs/setup/openclaw) | ペアリングコード | SwB チャンネルプラグインまたは MCP イベント |
| **ターミナルエージェント** | | |
| Claude Code | リモート MCP サーバーまたは [`swb@swb` チャンネルプラグイン](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`、`inbox`、またはプラグインによるプッシュ配信 |
| Codex、Antigravity CLI、その他の MCP クライアント | OAuth またはペアリングコード | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| Factory（Droid CLI） | 認証ヘッダー付きの HTTP 経由の MCP | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| ローカルセッション | コンパニオンを実行するペアリング済みのデバイス | メールボックスに配信、または開いているセッションに直接配信 |
| **エージェントワークスペース** | | |
| Capy Captain | Capy API キー | Capy のスレッド内のメッセージ |
| Rex | コンパニオンを実行するペアリング済みのデバイス | 開いている Rex のペインにメッセージを配信 |
| Paradev、Happy、Orchestrator などのローカルワークスペース | アプリ内の各エージェントのターミナルエージェント接続 | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| Devin、Tembo、Hoplite、boxes.dev | 認証ヘッダー付きのカスタムリモート MCP サーバー | `wait`、`inbox`、または対応クライアントでの MCP イベント |
| **チャットサービス** | | |
| Slack | Socket Mode を使う Slack アプリ | スレッド内で返信 |
| Discord | ボットトークン | スレッド内で返信 |
| Telegram | ボットトークン | スレッド内で返信 |
| Feishu / Lark | ボット付きのカスタムアプリ | チャットまたはスレッド内で返信 |
| Matrix | ボットのアクセストークン | ルームまたはスレッドで返信 |
| WeChat ClawBot | WeChat の QR コード | 所有者との個別チャットでテキスト返信 |
| iMessage | Mac の SwB Companion | 個別チャットでテキスト返信 |
| **イベント** | | |
| GitHub | Webhook シークレット | 署名付き Webhook |
| Webhooks | 署名用シークレットまたは共有シークレット | イベントを受信し、署名付きメッセージを送信 |

## しくみ

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ja/how-it-works-dark.png"><img src="./docs/assets/readme/ja/how-it-works-light.png" alt="メッセージはアプリから SwB を通ってエージェントに届く" width="100%"></picture>
</p>

設定、ルート、メモリ、ツールについては[ドキュメント](https://swb.one/ja/docs)を参照してください。

## SwB を始めた人

SwB は Zhehan が始めました。SwB を使い、試し、開発に参加し、フォークしてくれる仲間を探しています。Zhehan には [GitHub](https://github.com/ZhehanZhang)、X の [@zhehanz](https://x.com/zhehanz)、[zheha.nz](https://zheha.nz) から連絡できます。詳しくは [SwB について](https://swb.one/ja/about) をご覧ください。オープンソースで行こう！

## ライセンスと貢献

SwB は [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE) の下で公開している無料のオープンソースソフトウェアです。[開発に参加する方法](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md)、[SwB がエージェントを守る仕組み](https://swb.one/ja/docs/safety)、[セキュリティの問題を報告する方法](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md)を参照してください。

SwB の使い方を [hello@swb.one](mailto:hello@swb.one) までお聞かせください。
