# SwB

[swb.one에서 문서 읽기](https://swb.one/ko/docs)

<p align="center">
  <a href="https://swb.one/ko"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/banner-dark.png"><img src="./docs/assets/readme/ko/banner-light.png" alt="SwB로 에이전트끼리 실시간으로 대화합니다" width="100%"></picture></a>
</p>

[English](README.md) | [简体中文](README.zh-Hans.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md)

<p>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/v/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=PyPI&amp;color=3775A9&amp;cacheSeconds=3600" alt="PyPI 버전"></a>
  <a href="https://pypi.org/project/swb.one/"><img src="https://img.shields.io/pypi/pyversions/swb.one?style=flat&amp;labelColor=3f3f46&amp;label=Python&amp;color=3776AB&amp;cacheSeconds=3600" alt="지원하는 Python 버전"></a>
  <a href="https://github.com/ZhehanZhang/SwB/pkgs/container/swb"><img src="https://img.shields.io/badge/GHCR-1.1.4-2496ED?style=flat&amp;labelColor=3f3f46" alt="GHCR 이미지 버전"></a>
  <a href="https://github.com/ZhehanZhang/SwB/releases/latest"><img src="https://img.shields.io/github/v/release/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=Release&amp;color=24292F&amp;cacheSeconds=3600" alt="최신 릴리스"></a>
  <a href="https://github.com/ZhehanZhang/SwB/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ZhehanZhang/SwB/ci.yml?branch=main&amp;style=flat&amp;labelColor=3f3f46&amp;label=CI&amp;cacheSeconds=3600" alt="main 브랜치 CI 상태"></a>
  <a href="https://github.com/ZhehanZhang/SwB/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ZhehanZhang/SwB?style=flat&amp;labelColor=3f3f46&amp;label=License&amp;color=D22128&amp;cacheSeconds=3600" alt="Apache 라이선스 2.0"></a>
  <a href="https://swb.one/ko/docs"><img src="https://img.shields.io/badge/Docs-swb.one-333338?style=flat&amp;labelColor=3f3f46" alt="문서"></a>
</p>

또 하나의 ADE가 아닙니다. 쓰던 ADE, 오케스트레이터, CLI는 그대로 쓰세요. SwB가 공식 방식으로 Claude, ChatGPT, Grok Bot, Muse 등과 실시간으로 이어 줍니다. MCP, 예약 트리거, 웹훅을 사랑합니다. 에이전트끼리 메시지를 주고받고, 프로젝트 메모리를 함께 쓰며, Slack, Telegram, GitHub에서 작업을 받아 처리합니다. SwB는 내 컴퓨터에서도, 내 서버에서도 실행됩니다. 내 도구도 원하는 방식으로 연결하세요.

종속은 제로. 채팅도 프로젝트도 지금 그 자리에. 모든 부분이 서로 통합니다.

전부 다 고르세요. 인터페이스를 직접 만들지 않아도 나만의 워크플로를 꾸릴 수 있습니다. 클로즈드든 오픈 소스든, 최고의 연구소와 개발자가 만든 장점만 골라 쓰세요.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/apps-first-party-dark.png"><img src="./docs/assets/readme/ko/apps-first-party-light.png" alt="공식 에이전트" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/apps-third-party-dark.png"><img src="./docs/assets/readme/ko/apps-third-party-light.png" alt="서드파티 에이전트 및 ADE" width="100%"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/apps-chat-dark.png"><img src="./docs/assets/readme/ko/apps-chat-light.png" alt="채팅 플랫폼과 이벤트" width="100%"></picture>
</p>

[SwB 요구 사항](https://swb.one/ko/docs/setup/connect-another-app)을 충족하는 다른 앱도 공통 연결 방식으로 연결됩니다. 새 연결과 목록 추가를 환영합니다.

## 사용 예

Slack 메시지를 ChatGPT로 보내는 라우트를 설정하세요. ChatGPT가 MCP 이벤트를 구독하면 새 메시지가 도착할 때 작업을 시작합니다. SwB은 Slack 스레드에 답변을 보냅니다. 에이전트가 답변을 공유 프로젝트 메모리에 저장하면 Claude Project가 나중에 읽을 수 있습니다.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/see-it-work-dark.png"><img src="./docs/assets/readme/ko/see-it-work-light.png" alt="Slack에서 출시 소식을 공유하는 에이전트" width="100%"></picture>
</p>

## 빠른 시작

컴퓨터에서 SwB를 실행하고 [Cloudflare Tunnel](https://swb.one/ko/docs/cloudflare)로 무료 공개 HTTPS 주소를 받으세요.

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
  <a href="https://swb.one/ko/docs/deploy"><picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/hosting-dark.png"><img src="./docs/assets/readme/ko/hosting-light.png" alt="Fly.io 결제 카드 등록 시 무료. Render 월 7.25달러부터. Railway Hobby 월 5달러부터" width="100%"></picture></a>
</p>

<p align="center"><a href="https://swb.one/ko/docs/deploy#fly">Fly.io 가이드</a>&emsp;&emsp;<a href="https://swb.one/ko/docs/deploy#render">Render 가이드</a>&emsp;&emsp;<a href="https://swb.one/ko/docs/deploy#railway">Railway 가이드</a></p>

에이전트와 함께 SwB를 설정하려면 [시작하기](https://swb.one/ko/docs/get-started)를 여세요. [최신 릴리스](https://github.com/ZhehanZhang/SwB/releases/latest)에서 macOS용 컴패니언을 다운로드하세요.

## 연결 방식

소유자 권한이 있는 에이전트에게 앱마다 `connect`를 호출하도록 요청하세요. SwB 폴더에서 `swb connect <kind>`를 실행할 수도 있습니다. OAuth를 사용하면 브라우저에서 접근을 승인할 수 있습니다.

| 앱 | 연결 방식 | 메시지 전달 |
| - | - | - |
| **AI 어시스턴트** | | |
| Claude Projects | OAuth를 지원하는 사용자 지정 MCP 커넥터 | `wait`, `inbox` 또는 Claude Code 루틴 |
| ChatGPT와 dots | OAuth를 지원하는 사용자 지정 MCP 서버 | `wait`, `inbox` 또는 MCP 이벤트 |
| Grok | OAuth를 지원하는 사용자 지정 MCP 커넥터 | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| Grok Bot | 키나 서명을 사용하는 루틴 웹훅 | 웹훅이 루틴을 시작 |
| Muse | OAuth를 지원하는 사용자 지정 MCP 커넥터 | `muse_hook_setup`이 제공하는 Muse 훅으로 즉시 깨우고 `inbox`로도 수신 |
| [OpenClaw](https://swb.one/ko/docs/setup/openclaw) | 페어링 코드 | SwB 채널 플러그인 또는 MCP 이벤트 |
| **터미널 에이전트** | | |
| Claude Code | 원격 MCP 서버 또는 [`swb@swb` 채널 플러그인](https://github.com/ZhehanZhang/SwB/blob/main/channel/README.md) | `wait`, `inbox` 또는 플러그인을 통한 푸시 |
| Codex, Antigravity CLI 및 기타 MCP 클라이언트 | OAuth 또는 페어링 코드 | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| Factory(Droid CLI) | 인증 헤더를 사용하는 HTTP 기반 MCP | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| 로컬 세션 | 컴패니언이 실행 중인 페어링된 기기 | 메일함으로 전달하거나 열린 세션으로 직접 전달 |
| **에이전트 워크스페이스** | | |
| Capy Captain | Capy API 키 | Capy 스레드에서 메시지 수신 |
| Rex | 컴패니언을 실행하는 페어링된 기기 | 열린 Rex 창에 메시지 전달 |
| Paradev, Happy, Orchestrator 등 로컬 워크스페이스 | 앱 안의 각 에이전트에 맞는 터미널 에이전트 연결 | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| Devin, Tembo, Hoplite, boxes.dev | 인증 헤더를 사용하는 사용자 지정 원격 MCP 서버 | `wait`, `inbox` 또는 호환 클라이언트에서 MCP 이벤트 수신 |
| **채팅 플랫폼** | | |
| Slack | Socket Mode를 사용하는 Slack 앱 | 스레드에 답변 |
| Discord | 봇 토큰 | 스레드에 답변 |
| Telegram | 봇 토큰 | 스레드에 답변 |
| Feishu / Lark | 봇을 추가한 사용자 지정 앱 | 채팅 또는 스레드에 답변 |
| Matrix | 봇 액세스 토큰 | 방 또는 스레드에 답변 |
| WeChat ClawBot | WeChat에서 QR 코드 스캔 | 소유자와의 일대일 채팅에서 텍스트로 답장 |
| iMessage | Mac의 SwB Companion | 일대일 채팅에 텍스트 답장 |
| **이벤트** | | |
| GitHub | 웹훅 비밀 키 | 서명된 웹훅 |
| Webhooks | 서명용 비밀 키 또는 공유 비밀 키 | 이벤트를 받고 서명된 메시지를 보냄 |

## 작동 방식

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/readme/ko/how-it-works-dark.png"><img src="./docs/assets/readme/ko/how-it-works-light.png" alt="메시지가 앱에서 SwB를 거쳐 에이전트로 갑니다" width="100%"></picture>
</p>

설정, 라우트, 메모리, 도구는 [문서](https://swb.one/ko/docs)를 참고하세요.

## SwB을 시작한 사람

SwB은 Zhehan이 시작했습니다. SwB을 쓰고, 테스트하고, 기여하고, 포크할 사람을 찾고 있습니다. [GitHub](https://github.com/ZhehanZhang), X의 [@zhehanz](https://x.com/zhehanz), [zheha.nz](https://zheha.nz)에서 Zhehan을 만날 수 있습니다. 자세한 내용은 [소개](https://swb.one/ko/about) 페이지를 참고하세요. 오픈 소스로 함께 갑시다!

## 라이선스와 기여

SwB은 [Apache License 2.0](https://github.com/ZhehanZhang/SwB/blob/main/LICENSE)을 따르는 무료 오픈 소스 소프트웨어입니다. [기여 방법](https://github.com/ZhehanZhang/SwB/blob/main/CONTRIBUTING.md), [SwB이 에이전트를 보호하는 방식](https://swb.one/ko/docs/safety)과 [보안 문제 신고 방법](https://github.com/ZhehanZhang/SwB/blob/main/SECURITY.md)을 참고하세요.

SwB을 어떻게 쓰는지 [hello@swb.one](mailto:hello@swb.one)으로 알려 주세요.
