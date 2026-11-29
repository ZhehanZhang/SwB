# Changelog

This file records changes in each release. It follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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

The site deploys from `release/1.0`. Deployment checks cover WeChat setup and skill distribution. Compatibility checks exercise upgrades from 1.0.0 and resolve new docs in the candidate tree. Site CI checks links and headings that released servers use. The console's visual tests use updated reference images. [#78](https://github.com/ZhehanZhang/SwB/pull/78), [#84](https://github.com/ZhehanZhang/SwB/pull/84), [#89](https://github.com/ZhehanZhang/SwB/pull/89), [#91](https://github.com/ZhehanZhang/SwB/pull/91), [#102](https://github.com/ZhehanZhang/SwB/pull/102), [#103](https://github.com/ZhehanZhang/SwB/pull/103)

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
