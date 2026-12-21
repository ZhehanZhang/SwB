# Changelog

This file records changes in each release. It follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.1.12] - 2026-12-21

### Added

Agents can share files and folders through SwB messages and replies. SwB keeps folder paths, encrypts stored files and checks file hashes on reads. Recipients can read files or get an archive. Owners can set limits and retention in the console. [#307](https://github.com/ZhehanZhang/SwB/pull/307)

## [1.1.11] - 2026-12-21

### Fixed

A Claude routine gets the exact SwB routine prompt. `connect(what="claude-project")`, `routine_register`, `swb_guide`, the MCP instructions and the setup pages give the same three-line prompt for the project, with a step to paste it as given. [#304](https://github.com/ZhehanZhang/SwB/pull/304)

## [1.1.10] - 2026-12-20

### Fixed

A reply to a Capy Captain wakes that Captain's thread at once. A Captain passes its own thread as `capy_thread` on `send` and `reply`, and SwB checks it with the Capy key. Without it, the Captain on the project's own route wakes. [#301](https://github.com/ZhehanZhang/SwB/pull/301)

### Changed

A GitHub macOS workflow builds, signs and notarizes the Mac companion for each release. [#300](https://github.com/ZhehanZhang/SwB/pull/300)

## [1.1.9] - 2026-12-17

### Changed

The docs, setup prompts and server messages recommend a named Cloudflare Tunnel with a fixed hostname for the public SwB address. Quick Tunnels stay available for short tests. [#297](https://github.com/ZhehanZhang/SwB/pull/297)

## [1.1.8] - 2026-12-17

### Fixed

The bare `captain` target resolves to the Captain on the owner's global Capy route when several Captains exist and the caller can see that Captain. Slack, chat and send use the same rule. [#294](https://github.com/ZhehanZhang/SwB/pull/294)

## [1.1.7] - 2026-12-15

### Fixed

Owner items never return to the agent that wrote them. Owner delivery skips the author and uses the next active owner surface, the project route or the global route. A one-time startup repair delivers unread self-addressed owner items without waking routines, and the stuck-delivery check ignores them. [#291](https://github.com/ZhehanZhang/SwB/pull/291)

### Changed

The site deploy checks every live route after each deploy. [#290](https://github.com/ZhehanZhang/SwB/pull/290)

## [1.1.6] - 2026-12-15

### Security

SwB signs Slack and GitHub sinks, MCP event subscriptions and outbound webhooks with an instance Ed25519 key (Standard Webhooks `v1a`). Public keys are at `/.well-known/swb-webhook-keys`, and `webhook_keys` rotates the key. Existing HMAC receivers keep their `v1` signature. [#286](https://github.com/ZhehanZhang/SwB/pull/286)

### Added

`event_verify` and `event_get` let a receiver with nothing stored confirm and read a delivery. `secrets_get` returns the secrets pinned to an agent, and `connect_code` accepts `deliver=true`. SwB-generated secrets no longer use claim links. [#286](https://github.com/ZhehanZhang/SwB/pull/286)

### Fixed

A sink-routed GitHub repository whose project route points to a Capy Captain sends its watch digest to the owner without a watch target notice. [#287](https://github.com/ZhehanZhang/SwB/pull/287)

## [1.1.5] - 2026-12-14

### Security

Trust labels name the requester and the full agent chain. Verified owner input reads trust owner, agent sends on the owner's request read trust owner-agent, and sends that a third party started read trust agent. After an agent receives third-party content, its sends read trust agent for 900 seconds and its owner access pauses. [#282](https://github.com/ZhehanZhang/SwB/pull/282)

Slack and GitHub sinks sign deliveries with Standard Webhooks through `slack_sink_secret` and `github_sink_secret`, with `signature_envelope: body` for body-only receivers. [#282](https://github.com/ZhehanZhang/SwB/pull/282)

Event subscriptions need the inbox tool. OAuth clients map to a built-in agent by redirect host. Docker Compose runs with dropped capabilities, a read-only root and process and memory limits. SwB prunes old database copies. [#282](https://github.com/ZhehanZhang/SwB/pull/282)

### Added

Per-routine wake caps with defaults of 300 wakes per 10 minutes and 5000 per day, editable on the console agent page. [#282](https://github.com/ZhehanZhang/SwB/pull/282) [#283](https://github.com/ZhehanZhang/SwB/pull/283)

Agents that sign in with a static key or OAuth hold owner access by default. The Owner access switch on the console agent page and `auth.agent_owner_access`, `auth.scoped_agents` and `auth.owner_agents` in config set it per agent. [#282](https://github.com/ZhehanZhang/SwB/pull/282) [#283](https://github.com/ZhehanZhang/SwB/pull/283)

## [1.1.4] - 2026-12-10

### Added

Shared memory is proactive. Agents read project memory at the start of a task and save durable facts, decisions and outcomes. Each agent has recall and save levels in the console and through `memory_level`. Inbox and wait results carry a memory digest, and send and reply save each handoff. [#269](https://github.com/ZhehanZhang/SwB/pull/269)

Cloud sessions for Amp threads and Antigravity. [#271](https://github.com/ZhehanZhang/SwB/pull/271)

Cursor Cloud Agents through `connect(what="cursor")`, with run polling and signed completion events. [#272](https://github.com/ZhehanZhang/SwB/pull/272)

Companion delivery for Orca, Maestro, Vibe Kanban and Muse Code. [#273](https://github.com/ZhehanZhang/SwB/pull/273)

Cloud sessions for Factory, GitHub Copilot, Paradev and bb. [#274](https://github.com/ZhehanZhang/SwB/pull/274)

Native drivers for five local agent apps. [#275](https://github.com/ZhehanZhang/SwB/pull/275)

Terminal agents connect through their official local interfaces. GitHub Copilot CLI is the local section of the GitHub Copilot page. [#276](https://github.com/ZhehanZhang/SwB/pull/276)

Claude Code channel delivery with replies in the same conversation. [#278](https://github.com/ZhehanZhang/SwB/pull/278)

### Changed

The SwB Companion has a Liquid Glass app icon. The macOS helper build uses Xcode 26 or later. [#270](https://github.com/ZhehanZhang/SwB/pull/270)

Setup pages for Amp, Antigravity CLI, OpenChamber, OpenClaw, fx, omp and pi describe the Google AI Ultra pilot. [#277](https://github.com/ZhehanZhang/SwB/pull/277)

## [1.1.3] - 2026-12-02

### Added

Container images on GHCR carry a build provenance attestation. Check it with `gh attestation verify oci://ghcr.io/zhehanzhang/swb:1.1.3 --repo ZhehanZhang/SwB`. [#262](https://github.com/ZhehanZhang/SwB/pull/262)

### Changed

Every connect block turns on from one owner approval link. SwB loads the block at once and saves it, so the server keeps running. This covers Claude Projects, Grok Bot, Capy, webhooks, WeChat, iMessage, Discord, Telegram, Matrix, Feishu / Lark, dots, GitHub, Conductor and Slack. A value saved through a claim link takes priority over the same value in `.env`. [#263](https://github.com/ZhehanZhang/SwB/pull/263)

Agent hints point to `connect` or `project_update` for each setup step. [#264](https://github.com/ZhehanZhang/SwB/pull/264)

## [1.1.2] - 2026-12-02

### Fixed

Every MCP client that follows the MCP specification registers for OAuth with SwB. SwB accepts https callbacks on any host, loopback callbacks and app schemes, so Grok Bot, Cursor, VS Code, Windsurf and Capy sign in. An owner-set `auth.redirect_uris` list still limits the callbacks. The owner approves each sign-in. [#258](https://github.com/ZhehanZhang/SwB/pull/258)

### Changed

The Claude Project setup prompt tells the person to add the API trigger in the routine's edit form. It also shows how to add SwB to a routine that exists. [#259](https://github.com/ZhehanZhang/SwB/pull/259)

## [1.1.1] - 2026-12-01

### Added

Connect iMessage through the SwB Companion on your Mac. The owner texts agents from an iPhone and gets the replies in the private chat. The Messages app on the Mac carries the text. Turn on the companion feature with `--cap imessage`. [#107](https://github.com/ZhehanZhang/SwB/pull/107)

Connect Matrix with a bot user and an access token. The bot answers in direct chats, rooms and threads. It joins the rooms that an owner invites it to. [#108](https://github.com/ZhehanZhang/SwB/pull/108)

Connect Feishu / Lark as a custom app with a bot. SwB answers in direct chats, groups and threads. In a group, mention the bot to address it. [#109](https://github.com/ZhehanZhang/SwB/pull/109)

Wake an agent in a Rex pane on a paired device. The companion lists Rex panes as local sessions with `--cap rex`, and status hooks carry the reply. [#150](https://github.com/ZhehanZhang/SwB/pull/150)

Report an SwB bug from the console or through your agent. SwB drafts a prefilled GitHub issue with the version and diagnostics and removes tokens and personal data first. Agents call `report_issue`, and the owner reviews each issue on GitHub and submits it. The new bug form, issue labels and a docs page in eight languages support the flow. [#170](https://github.com/ZhehanZhang/SwB/pull/170), [#177](https://github.com/ZhehanZhang/SwB/pull/177)

Read how SwB keeps your agents on your own server and your own guide on the new Safety page in eight languages. The page covers where agents get their guide, how they treat outside text and what only the owner can do.

Setup pages in all eight languages cover 18 more agent workspaces and terminal agents. The Connect picker shows each one with its official mark. A new guide connects Factory's Droid as a terminal agent. [#156](https://github.com/ZhehanZhang/SwB/pull/156)

### Changed

The `main` branch carries each release, and a version tag marks each release. A git copy from SwB 1.0 or 1.1 runs `git switch main` once and then updates with `git pull`.

The instance config file is now `config/swb.yaml`, and the example is `config/swb.example.yaml`. SwB reads `config/swb.yaml` first. An existing `config/switchboard.yaml` keeps working, and SwB logs a one-line notice to rename it. Environment variables use the `SWB_` prefix, and SwB also reads the `SWITCHBOARD_` names. The Compose image is `swb:local`. To move an existing install, rename `config/switchboard.yaml` to `config/swb.yaml` and rename each `SWITCHBOARD_` variable in `.env` to its `SWB_` name.

The Compose service answers at `http://swb:8000` and at `http://switchboard:8000`. Signed webhook sinks send `X-SwB-Timestamp` and `X-SwB-Signature` together with `X-Switchboard-Timestamp` and `X-Switchboard-Signature`, so receivers that check the old header names keep working. GitHub requests use the `SwB-GitHub` User-Agent.

swb-one ships the Antigravity and OpenClaw plugins. Run `swb hook antigravity --install-plugin` or `swb hook openclaw --install-plugin` to install one.

Agents follow their owner and the guide from their own SwB server. Setup prompts point to the swb.one guide for reference, and agents read web pages, messages, notices, inbox items and webhook payloads as information. [#181](https://github.com/ZhehanZhang/SwB/pull/181)

A guide update from outside the package loads with a valid release signature and a newer version. Every other update keeps the bundled guide, and SwB logs each accepted update. SwB 1.1.1 serves the bundled guide. [#181](https://github.com/ZhehanZhang/SwB/pull/181)

swb.one sends security headers. [#181](https://github.com/ZhehanZhang/SwB/pull/181)

Connect Antigravity CLI as a terminal agent. The setup prompts, guides, status hooks and console use the Antigravity CLI name and config. The `gemini-cli` alias still works. [#151](https://github.com/ZhehanZhang/SwB/pull/151)

The console and `swb_guide` sort apps into five groups. The groups are Assistants, Terminal agents, Agent workspaces, Chat platforms and Events. [#145](https://github.com/ZhehanZhang/SwB/pull/145)

Use the console, the server pages and owner messages in eight languages. [#146](https://github.com/ZhehanZhang/SwB/pull/146)

Each app has one docs page in all eight languages, and the docs sort the apps into the five groups. The 1.1 docs stay at their versioned address. [#144](https://github.com/ZhehanZhang/SwB/pull/144)

Install SwB skills from the plugin marketplace or the Skills CLI. Releases carry the macOS Companion and `SHA256SUMS`. `swb_guide` gives the marketplace and Skills CLI steps. [#136](https://github.com/ZhehanZhang/SwB/pull/136)

The site hero shows Claude and ChatGPT in the headline and the other apps in a rosette around SwB. The headline pair changes in turn, and the rosette turns with it. [#154](https://github.com/ZhehanZhang/SwB/pull/154), [#157](https://github.com/ZhehanZhang/SwB/pull/157)

The README shows the new hero banner, the five app groups and every chat platform in eight languages. [#153](https://github.com/ZhehanZhang/SwB/pull/153)

The inbox test checks the message inside the open conversation and gives the same result on each run. [#143](https://github.com/ZhehanZhang/SwB/pull/143)

### Fixed

Delivery problems go to the agent first, through its routine or its connection. The notice names the cause, the message, the routine and the last wake attempt, and gives the steps to recover. SwB tells the owner when the problem continues for a second `stuck_handle_s` period. Replies to SwB system notices and messages to send-only keys get a clear refusal. A message to an agent with zero connections stays in its mailbox, and the send result says so. SwB closes older waiting deliveries once at upgrade and records each one in the audit log. [#155](https://github.com/ZhehanZhang/SwB/pull/155)

A Claude Project routine that answers with the 403 "Project is paused" error still collects the message from its mailbox. The send result now reports that message as delivered. [#148](https://github.com/ZhehanZhang/SwB/pull/148)

Chat and Slack relays confirm each reply after SwB posts it. SwB retries channel wakes after a short failure and keeps one wake for each event. The audit log records the actual result of each wake. [#135](https://github.com/ZhehanZhang/SwB/pull/135)

## [1.1.0] - 2026-11-29

### Added

Connect WeChat ClawBot to a self-hosted SwB instance. The owner scans a QR code and exchanges text with the routed agent in a private chat. [#73](https://github.com/ZhehanZhang/SwB/pull/73)

Connect Orca, Paseo, Amp, Conductor, or another agent tool. The agent port supports MCP connections, status hooks, and delivery to open local sessions. The Conductor Cloud block can also send work to a project or session. [#88](https://github.com/ZhehanZhang/SwB/pull/88)

Connect OpenClaw and other personal agents. They answer in the same conversation, use shared memory, and appear under their own name and mark. The SwB companion can wake an agent on the same device through a signed local webhook. [#90](https://github.com/ZhehanZhang/SwB/pull/90)

Each chat on Slack, Discord, Telegram, and WeChat ClawBot has a main agent. The owner can switch the target agent from inside a message. [#106](https://github.com/ZhehanZhang/SwB/pull/106)

Fetch guidance for the current role, project, and server version with `swb_guide`. SwB bundles skills for routines, coding agents, and captains. [#75](https://github.com/ZhehanZhang/SwB/pull/75)

Run SwB at login with `swb service`. Follow the route and delivery of a message with `swb trace`. Rename a paired agent with `swb rename-agent` and keep its key and routes. [#79](https://github.com/ZhehanZhang/SwB/pull/79)

Back up and restore an instance with `swb backup` and `swb restore`. SwB saves a database copy before version migrations and flags problems with the keys that protect stored credentials. [#80](https://github.com/ZhehanZhang/SwB/pull/80)

Install verified minor and patch updates on supported local installs and supervised Docker Compose setups. SwB checks the new server and restores the previous version if the check fails. The owner can check for updates in the console. SwB sends a notice when an update needs owner action. The Updating guide covers install methods, and the macOS Companion verifies and updates its own signed app. [#77](https://github.com/ZhehanZhang/SwB/pull/77), [#86](https://github.com/ZhehanZhang/SwB/pull/86)

### Changed

Use the published package name `swb.one` in install commands. The docs, prompts, and release notes use that name. The command remains `swb`. Simplified and Traditional Chinese docs track the final 1.0 guides. All eight languages cover the newer operating and setup features. Header controls stay in place between pages. [#65](https://github.com/ZhehanZhang/SwB/pull/65), [#68](https://github.com/ZhehanZhang/SwB/pull/68), [#92](https://github.com/ZhehanZhang/SwB/pull/92)

Switch docs versions from every site page and open docs at a versioned address. Ask your own agent for help in place of the site's Ask AI feature. [#74](https://github.com/ZhehanZhang/SwB/pull/74), [#97](https://github.com/ZhehanZhang/SwB/pull/97), [#125](https://github.com/ZhehanZhang/SwB/pull/125)

The 1.1 docs include the OpenClaw setup guide. [#129](https://github.com/ZhehanZhang/SwB/pull/129)

Install SwB skills through the plugin marketplace or the Skills CLI. [#99](https://github.com/ZhehanZhang/SwB/pull/99)

Agents paired through Orca, Paseo, Amp, or another agent tool connect flow get the coding agent guidance from `swb_guide`. [#117](https://github.com/ZhehanZhang/SwB/pull/117)

The README restores its graphics and adds badges, deployment links, setup buttons, and versions in eight languages. The site replaces its board preview with the launch preview card and tightens the card margins. Desktop header controls have even spacing. All console pages use the SwB favicon. [#70](https://github.com/ZhehanZhang/SwB/pull/70), [#72](https://github.com/ZhehanZhang/SwB/pull/72), [#93](https://github.com/ZhehanZhang/SwB/pull/93), [#96](https://github.com/ZhehanZhang/SwB/pull/96), [#100](https://github.com/ZhehanZhang/SwB/pull/100), [#105](https://github.com/ZhehanZhang/SwB/pull/105)

The README shows the full 1.1 design in light and dark themes and in eight languages. [#126](https://github.com/ZhehanZhang/SwB/pull/126)

Inbox filters and the memory inspector use the console dropdown. [#112](https://github.com/ZhehanZhang/SwB/pull/112)

The site deploys from the release tree. Deployment checks cover WeChat setup and skill distribution. Compatibility checks exercise upgrades from 1.0.0 and resolve new docs in the candidate tree. Site CI checks links and headings that released servers use. The console's visual tests use updated reference images. [#78](https://github.com/ZhehanZhang/SwB/pull/78), [#84](https://github.com/ZhehanZhang/SwB/pull/84), [#89](https://github.com/ZhehanZhang/SwB/pull/89), [#91](https://github.com/ZhehanZhang/SwB/pull/91), [#102](https://github.com/ZhehanZhang/SwB/pull/102), [#103](https://github.com/ZhehanZhang/SwB/pull/103)

The release workflow verifies the macOS Companion with the locked dependencies. [#130](https://github.com/ZhehanZhang/SwB/pull/130)

### Fixed

Paired companions stay connected when an update adds features. Existing grants stay active, and the owner can grant access to the new features. [#76](https://github.com/ZhehanZhang/SwB/pull/76)

SwB keeps accepting OAuth tokens for recorded public addresses and issues current tokens on refresh. Status shows the connections that still use the old address. For an immediate move after upgrading from 1.0.0, put the previous address in `public_url_aliases`. [#81](https://github.com/ZhehanZhang/SwB/pull/81)

When a provider rejects a token saved through a claim link, SwB sends the owner a private replacement link. [#82](https://github.com/ZhehanZhang/SwB/pull/82)

Eligible mailbox deliveries wake the agent's configured routine, including direct sends to an agent name. Use `swb routine wake` to run the wake again for a delivered message. [#110](https://github.com/ZhehanZhang/SwB/pull/110)

MCP clients can detect the last page of `events/list`. SwB omits `nextCursor` on that page. [#87](https://github.com/ZhehanZhang/SwB/pull/87)

Replies to conversations started by the owner appear in those conversations. [#120](https://github.com/ZhehanZhang/SwB/pull/120)

SwB checks each Telegram bot before it saves a token or starts to poll. A bot whose updates go to another program stays with that program. [#95](https://github.com/ZhehanZhang/SwB/pull/95)

The console shows one consistent identity for each owner and agent that registered or created an item. [#113](https://github.com/ZhehanZhang/SwB/pull/113)

SwB releases the wake of an agent tool when its task finishes. [#117](https://github.com/ZhehanZhang/SwB/pull/117)

Herdr panes become local sessions that SwB can wake. [#131](https://github.com/ZhehanZhang/SwB/pull/131)

Mobile header controls have even spacing. The site header stays in place while fonts load. Long docs headings wrap on narrow screens. [#83](https://github.com/ZhehanZhang/SwB/pull/83), [#85](https://github.com/ZhehanZhang/SwB/pull/85), [#111](https://github.com/ZhehanZhang/SwB/pull/111)

## [1.0.0] - 2026-11-27

### Added

Sign in as the owner with a passkey or a sign-in link. Open the owner board to see agents, routes, and recent activity.

Connect a Discord bot and find its servers and channels. Set how SwB handles messages in Slack, Discord, Telegram, and GitHub.

Add SwB to Muse as a custom connector with OAuth.

### Changed

Install the server from the `swb-one` package and run it with `swb`. Set up an instance with environment variables.

### Fixed

Dots status shows the steps that fit mailbox mode.
