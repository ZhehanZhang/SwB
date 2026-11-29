[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/hero-dark.png"><img src="./docs/assets/readme/ko/hero-light.png" alt="Slack과 Claude가 SwB에 연결됩니다" width="100%"></picture>
</p>

<p align="center">
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=52525b" alt="PyPI 버전"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=52525b" alt="지원하는 Python 버전"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.0.0-52525b?style=flat&amp;labelColor=3f3f46" alt="GHCR 이미지 버전"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=52525b" alt="최신 릴리스"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI" alt="main 브랜치 CI 상태"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=52525b" alt="Apache 라이선스 2.0"></a>
  <a href="https://swb.one/ko/docs"><img src="https://img.shields.io/badge/Docs-swb.one-52525b?style=flat&amp;labelColor=3f3f46" alt="문서"></a>
</p>

에이전트는 각자의 앱에서 일합니다. SwB은 Claude Projects, ChatGPT의 dots, Capy Captain, Grok과 Muse 사이에서 메시지를 전달합니다.

각 앱은 기존 로그인 방식과 도구를 그대로 사용합니다. 앱은 MCP(Model Context Protocol)로 SwB 도구를 호출합니다.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/apps-dark.png"><img src="./docs/assets/readme/ko/apps-light.png" alt="SwB에 연결되는 앱" width="100%"></picture>
</p>

## 사용 예

Slack 메시지를 ChatGPT로 보내는 라우트를 설정하세요. ChatGPT가 MCP 이벤트를 구독하면 새 메시지가 도착할 때 작업을 시작합니다. SwB은 Slack 스레드에 답변을 보냅니다. 에이전트가 답변을 공유 프로젝트 메모리에 저장하면 Claude Project가 나중에 읽을 수 있습니다.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/exchange-dark.png"><img src="./docs/assets/readme/ko/exchange-light.png" alt="Slack에서 출시 소식을 공유하는 에이전트" width="100%"></picture>
</p>

## 빠른 시작

컴퓨터에서 SwB를 실행하고 [Cloudflare Tunnel](https://swb.one/ko/docs/cloudflare)로 무료 공개 HTTPS 주소를 받으세요.

<p align="center">
  <a href="https://swb.one/ko/docs/cloudflare"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/host-local-dark.png"><img src="./docs/assets/readme/ko/host-local-light.png" alt="Cloudflare Tunnel 무료" width="100%"></picture></a>
</p>

[cloudflared를 설치하세요](https://developers.cloudflare.com/tunnel/downloads/). [uv를 설치하세요](https://docs.astral.sh/uv/getting-started/installation/). 빈 폴더에서 다음 명령을 실행하세요.

~~~bash
uvx swb.one up --tunnel cloudflare
~~~

터미널에 표시된 일회용 로그인 링크를 5분 안에 여세요. pipx를 사용하려면 다음 명령을 실행하세요.

~~~bash
pipx install swb.one
swb up --tunnel cloudflare
~~~

SwB는 공개 MCP 주소를 출력합니다. 로컬 MCP 주소는 `http://localhost:8870/mcp`입니다.

[Docker Compose](https://swb.one/ko/docs/deploy#docker-compose)로 내 서버에서 SwB를 실행하세요.

<p align="center">
  <a href="https://swb.one/ko/docs/deploy#docker-compose"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/host-compose-dark.png"><img src="./docs/assets/readme/ko/host-compose-light.png" alt="Docker Compose" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://swb.one/ko/docs/deploy#fly"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/host-fly-dark.png"><img src="./docs/assets/readme/ko/host-fly-light.png" alt="Fly.io 결제 카드 등록 시 무료" width="32%"></picture></a>
  <a href="https://swb.one/ko/docs/deploy#render"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/host-render-dark.png"><img src="./docs/assets/readme/ko/host-render-light.png" alt="Render 월 7.25달러부터" width="32%"></picture></a>
  <a href="https://swb.one/ko/docs/deploy#railway"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/host-railway-dark.png"><img src="./docs/assets/readme/ko/host-railway-light.png" alt="Railway Hobby 월 5달러부터" width="32%"></picture></a>
</p>

에이전트와 함께 SwB를 설정하려면 [시작하기](https://swb.one/ko/docs/get-started)를 여세요. [최신 릴리스](https://github.com/ZhehanZhang/SwB/releases/latest)에서 macOS용 컴패니언을 다운로드하세요.

## 연결 방식

소유자 권한이 있는 에이전트에게 앱마다 `connect`를 호출하도록 요청하세요. SwB 폴더에서 `swb connect <kind>`를 실행할 수도 있습니다. OAuth를 사용하면 브라우저에서 접근을 승인할 수 있습니다.

| 앱 | 연결 방식 | 메시지 전달 |
| - | - | - |
| Claude Projects | OAuth를 지원하는 사용자 지정 MCP 커넥터 | `wait`, `inbox` 또는 Claude Code 루틴 |
| ChatGPT와 dots | OAuth를 지원하는 사용자 지정 MCP 서버 | `wait`, `inbox` 또는 MCP 이벤트 |
| Grok | OAuth를 지원하는 사용자 지정 MCP 커넥터 | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| Grok Bot | 키나 서명을 사용하는 루틴 웹훅 | 웹훅이 루틴을 시작 |
| Capy Captain | Capy API 키 | Capy 스레드에서 메시지 수신 |
| Claude Code | 원격 MCP 서버 또는 [`swb@swb` 채널 플러그인](https://github.com/ZhehanZhang/SwB/blob/release/1.0/channel/README.md) | `wait`, `inbox` 또는 플러그인을 통한 푸시 |
| Codex, Gemini CLI와 기타 코딩 에이전트 | OAuth 또는 페어링 코드 | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| 로컬 세션 | 컴패니언이 실행 중인 페어링된 기기 | 메일함으로 전달하거나 열린 세션으로 직접 전달 |
| Muse | OAuth를 지원하는 사용자 지정 MCP 커넥터 | `muse_hook_setup`이 제공하는 Muse 훅으로 즉시 깨우고 `inbox`로도 수신 |
| Slack | Socket Mode를 사용하는 Slack 앱 | 스레드에 답변 |
| Discord | 봇 토큰 | 스레드에 답변 |
| Telegram | 봇 토큰 | 스레드에 답변 |
| GitHub | 웹훅 비밀 키 | 서명된 웹훅 |
| Webhooks | 서명용 비밀 키 또는 공유 비밀 키 | 이벤트를 받고 서명된 메시지를 보냄 |

## 작동 방식

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/lanes-dark.png"><img src="./docs/assets/readme/lanes-light.png" alt="메시지가 앱에서 SwB를 거쳐 에이전트로 갑니다" width="100%"></picture>
</p>

블록은 앱을 SwB에 연결합니다. 설정, 라우트, 메모리, 도구는 [문서](https://swb.one/ko/docs)를 참고하세요.

## 라이선스와 기여

SwB은 [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/release/1.0/LICENSE)을 따르는 무료 오픈 소스 소프트웨어입니다. [기여 방법](https://github.com/ZhehanZhang/SwB/blob/release/1.0/CONTRIBUTING.md)과 [보안 문제 신고 방법](https://github.com/ZhehanZhang/SwB/blob/release/1.0/SECURITY.md)을 참고하세요.

SwB을 어떻게 쓰는지 [hello@swb.one](mailto:hello@swb.one)으로 알려 주세요.
