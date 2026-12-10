import { Bot, Terminal, UserRound, Webhook } from "lucide-react"
import { useState, type CSSProperties } from "react"
import captainMark from "../../../site/public/marks/captain.webp?no-inline"
import margins from "../../../site/lib/mark-margins.json"
import tones from "../../../site/lib/mark-tones.json"
import agentOfEmpires from "../../../src/switchboard/slack/avatars/agent-of-empires.png?no-inline"
import bb from "../../../src/switchboard/slack/avatars/bb.png?no-inline"
import boxes from "../../../src/switchboard/slack/avatars/boxes.png?no-inline"
import claudeSquad from "../../../src/switchboard/slack/avatars/claude-squad.png?no-inline"
import cmux from "../../../src/switchboard/slack/avatars/cmux.png?no-inline"
import devin from "../../../src/switchboard/slack/avatars/devin.png?no-inline"
import emdash from "../../../src/switchboard/slack/avatars/emdash.png?no-inline"
import factory from "../../../src/switchboard/slack/avatars/factory.png?no-inline"
import happy from "../../../src/switchboard/slack/avatars/happy.png?no-inline"
import herdr from "../../../src/switchboard/slack/avatars/herdr.png?no-inline"
import hoplite from "../../../src/switchboard/slack/avatars/hoplite.png?no-inline"
import maestro from "../../../src/switchboard/slack/avatars/maestro.png?no-inline"
import vibeKanban from "../../../src/switchboard/slack/avatars/vibe-kanban.png?no-inline"
import monocode from "../../../src/switchboard/slack/avatars/monocode.png?no-inline"
import multica from "../../../src/switchboard/slack/avatars/multica.png?no-inline"
import openchamber from "../../../src/switchboard/slack/avatars/openchamber.png?no-inline"
import orchestrator from "../../../src/switchboard/slack/avatars/orchestrator.png?no-inline"
import paradev from "../../../src/switchboard/slack/avatars/paradev.png?no-inline"
import rex from "../../../src/switchboard/slack/avatars/rex.png?no-inline"
import tembo from "../../../src/switchboard/slack/avatars/tembo.png?no-inline"
import traycer from "../../../src/switchboard/slack/avatars/traycer.png?no-inline"
import amp from "../../../src/switchboard/slack/avatars/amp.png?no-inline"
import cline from "../../../src/switchboard/slack/avatars/cline.png?no-inline"
import fx from "../../../src/switchboard/slack/avatars/fx.png?no-inline"
import kiro from "../../../src/switchboard/slack/avatars/kiro.png?no-inline"
import omp from "../../../src/switchboard/slack/avatars/omp.png?no-inline"
import pi from "../../../src/switchboard/slack/avatars/pi.png?no-inline"
import matrix from "../../../src/switchboard/marks/matrix.svg?no-inline"
import capy from "../../../src/switchboard/slack/avatars/capy.png?no-inline"
import chatgpt from "../../../src/switchboard/slack/avatars/chatgpt.png?no-inline"
import claudeCode from "../../../src/switchboard/slack/avatars/claude-code.png?no-inline"
import claude from "../../../src/switchboard/slack/avatars/claude.png?no-inline"
import codex from "../../../src/switchboard/slack/avatars/codex.png?no-inline"
import conductor from "../../../src/switchboard/slack/avatars/conductor.png?no-inline"
import defaultAvatar from "../../../src/switchboard/slack/avatars/default.png?no-inline"
import dots from "../../../src/switchboard/slack/avatars/dots.png?no-inline"
import dsh from "../../../src/switchboard/slack/avatars/dsh.png?no-inline"
import antigravity from "../../../src/switchboard/slack/avatars/antigravity.png?no-inline"
import gemini from "../../../src/switchboard/slack/avatars/gemini.png?no-inline"
import grok from "../../../src/switchboard/slack/avatars/grok.png?no-inline"
import grokBot from "../../../src/switchboard/slack/avatars/grok-bot.png?no-inline"
import muse from "../../../src/switchboard/slack/avatars/muse.png?no-inline"
import openclaw from "../../../src/switchboard/slack/avatars/openclaw.png?no-inline"
import orca from "../../../src/switchboard/slack/avatars/orca.png?no-inline"
import paseo from "../../../src/switchboard/slack/avatars/paseo.png?no-inline"
import swb from "../../../src/switchboard/slack/avatars/swb.png?no-inline"
import discord from "@/assets/discord.svg?no-inline"
import github from "@/assets/github.svg?no-inline"
import githubFull from "@/assets/github.png?no-inline"
import goose from "@/assets/goose.svg?no-inline"
import imessage from "@/assets/imessage.svg?no-inline"
import imessageFull from "@/assets/imessage.png?no-inline"
import lark from "@/assets/lark.svg?no-inline"
import opencode from "@/assets/opencode.svg?no-inline"
import opencodeDark from "@/assets/opencode-dark.svg?no-inline"
import telegram from "@/assets/telegram.svg?no-inline"
import telegramFull from "@/assets/telegram.png?no-inline"
import wechat from "@/assets/wechat.svg?no-inline"
import { agentToolKind } from "@/lib/agent-identity"
import { connectorKind } from "@/lib/connector-kind"
import { cn } from "@/lib/utils"

const images: Record<string, string> = { discord, github, goose, imessage, lark, matrix, telegram, wechat }
const fullBleed: Record<string, string> = { github: githubFull, imessage: imessageFull, telegram: telegramFull }
const tone = (mark?: string) => mark ? (tones as Record<string, { tone?: string }>)[`avatars/${mark}.png`]?.tone : undefined
const ring = (mark?: string) => cn("@mark-tile:outline @mark-tile:-outline-offset-1 @mark-tile:outline-border [.dark_&]:@mark-tile:outline-border-strong",
  tone(mark) === "dark" && "[.dark_&]:@mark-tile:outline-white/28", tone(mark) === "light" && "[:root:not(.dark)_&]:@mark-tile:outline-black/22")
const glyphScale = (mark?: string) => `${((mark && (margins.platform.scale as Record<string, number>)[mark]) || margins.platform.default) * 100}%`
const avatars: Record<string, string> = {
  amp, antigravity, capy, chatgpt, "claude-code": claudeCode, claude, codex, conductor, dots, dsh, gemini, grok, "grok-bot": grokBot,
  cline, fx, kiro, omp, pi,
  muse, "muse-code": muse, openclaw, orca, paseo, swb, "agent-of-empires": agentOfEmpires, bb, boxes, "claude-squad": claudeSquad, cmux, devin, emdash, factory, happy, herdr, hoplite, maestro, "vibe-kanban": vibeKanban, monocode, multica, openchamber, orchestrator, paradev, rex, tembo, traycer,
}
const aliases = [
  ["agent-of-empires", "agent-of-empires"], ["bb", "bb"], ["boxes", "boxes"], ["claude-squad", "claude-squad"], ["cmux", "cmux"], ["devin", "devin"], ["emdash", "emdash"], ["factory", "factory"], ["happy", "happy"], ["herdr", "herdr"], ["hoplite", "hoplite"], ["maestro", "maestro"], ["monocode", "monocode"], ["multica", "multica"], ["openchamber", "openchamber"], ["orchestrator", "orchestrator"], ["paradev", "paradev"], ["rex", "rex"], ["tembo", "tembo"], ["traycer", "traycer"],
  ["grok-bot", "grok-bot"], ["grok-routine", "grok-bot"],
  ["claude-code", "claude-code"], ["claude", "claude"], ["anthropic", "claude"], ["grok", "grok"], ["xai", "grok"],
  ["openai", "chatgpt"], ["chatgpt", "chatgpt"], ["dots", "dots"], ["dot", "dots"], ["capy", "capy"], ["captain", "captain"],
  ["copilot", "github"], ["github", "github"], ["slack", "slack"], ["discord", "discord"], ["telegram", "telegram"], ["wechat", "wechat"], ["imessage", "imessage"],
  ["antigravity", "antigravity"], ["gemini-cli", "antigravity"], ["gemini", "gemini"], ["codex", "codex"], ["muse", "muse"], ["swb", "swb"], ["switchboard", "swb"], ["mcp", "mcp"],
  ["goose", "goose"], ["opencode", "opencode"], ["dsh", "dsh"],
  ["cline", "cline"], ["fx", "fx"], ["kiro", "kiro"], ["omp", "omp"], ["pi", "pi"],
] as const

const avatarPath = /^\/avatars\/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\.(png|jpe?g|gif)(?:\?v=[0-9]{1,20})?$/

function AvatarImage({ src, fallback, captain, className }: { src?: string; fallback?: string; captain: boolean; className?: string }) {
  const [failed, setFailed] = useState(false)
  if (captain && (!src || failed)) return <img alt="" src={captainMark} className="size-full rounded-full object-cover" />
  return <img alt="" src={failed ? fallback : src} onError={() => setFailed(true)}
    className={cn("size-full @mark-tile:rounded-full", captain ? "rounded-full object-cover" : "object-contain", className)} />
}

export function LogoTile({ kind, className, avatarUrl, fallbackLetter }: { kind: string; className?: string; avatarUrl?: string | null; fallbackLetter?: string }) {
  const id = kind.toLowerCase().replaceAll(/[_ ]/g, "-")
  const mark = agentToolKind(id) ?? connectorKind(id)
    ?? aliases.find(([prefix]) => id === prefix || id.startsWith(`${prefix}-`) || id.startsWith(`${prefix}:`))?.[1]
  const captain = mark === "captain" || mark === "capy" && avatarUrl !== undefined
  const bundled = mark && avatars[mark]
  const canonical = bundled ? `/avatars/${mark}.png` : undefined
  const avatar = typeof avatarUrl === "string" && avatarPath.exec(avatarUrl)?.[0] === avatarUrl
    ? avatarUrl : captain ? undefined : canonical
  const image = mark && images[mark]
  const full = mark && fullBleed[mark]
  const art = captain ? !avatar : avatar || full
  return (
    <span aria-hidden className={cn("@container inline-grid size-6 shrink-0", className)}>
      <span className={cn("inline-grid size-full place-items-center overflow-hidden rounded-md border border-border bg-surface text-foreground [.dark_&]:border-border-strong [.dark_&]:bg-surface-sunken @mark-tile:rounded-full",
        art && "@mark-tile:border-0 @mark-tile:bg-transparent [.dark_&]:@mark-tile:bg-transparent",
        !art && "@mark-tile:border-black/22 [.dark_&]:@mark-tile:border-white/28",
        captain && "rounded-full",
        captain && avatar && "border-logo-capy bg-logo-capy text-logo-capy-foreground [.dark_&]:bg-logo-capy")} style={{ "--glyph": glyphScale(mark) } as CSSProperties}>
      {captain || avatar ? <AvatarImage key={avatar} src={avatar} captain={captain}
          fallback={bundled ?? defaultAvatar} className={avatar === canonical ? ring(mark) : undefined} />
        : full ? (
          <>
            <img alt="" src={full} className={cn("hidden size-full rounded-full object-contain @mark-tile:block", ring(mark))} />
            {mark === "github"
              ? <span className="size-3/4 @mark-tile:size-(--glyph) bg-current mask-contain mask-center mask-no-repeat @mark-tile:hidden" style={{ maskImage: `url("${image}")` }} />
              : <img alt="" src={image} className="size-3/4 @mark-tile:size-(--glyph) object-contain @mark-tile:hidden" />}
          </>
        )
        : image && (mark === "goose" || mark === "matrix") ? <span className={cn("size-3/4 @mark-tile:size-(--glyph) bg-foreground mask-contain mask-center mask-no-repeat")} style={{ maskImage: `url("${image}")` }} />
        : mark === "opencode" ? (
          <>
            <img alt="" src={opencode} className="size-3/4 @mark-tile:size-(--glyph) object-contain dark:hidden" />
            <img alt="" src={opencodeDark} className="hidden size-3/4 @mark-tile:size-(--glyph) object-contain dark:block" />
          </>
        )
        : image ? <img alt="" src={image} className={cn("size-3/4 @mark-tile:size-(--glyph) object-contain")} />
        : mark === "slack" ? (
          <svg className="size-3/4 @mark-tile:size-(--glyph)" viewBox="0 0 24 24" fill="var(--logo-slack)">
            <path d="M5 15a2.5 2.5 0 1 1-2.5-2.5H5V15Zm1.25 0a2.5 2.5 0 0 1 5 0v6.25a2.5 2.5 0 1 1-5 0V15ZM9 5a2.5 2.5 0 1 1 2.5-2.5V5H9Zm0 1.25a2.5 2.5 0 0 1 0 5H2.75a2.5 2.5 0 1 1 0-5H9ZM19 9a2.5 2.5 0 1 1 2.5 2.5H19V9Zm-1.25 0a2.5 2.5 0 1 1-5 0V2.75a2.5 2.5 0 1 1 5 0V9ZM15 19a2.5 2.5 0 1 1-2.5 2.5V19H15Zm0-1.25a2.5 2.5 0 1 1 0-5h6.25a2.5 2.5 0 1 1 0 5H15Z" />
          </svg>
        ) : id === "owner" ? <UserRound className="size-3/4 @mark-tile:size-(--glyph)" />
          : mark === "mcp" ? <Terminal className="size-3/4 @mark-tile:size-(--glyph) stroke-logo" />
          : mark === "webhook" ? <Webhook className="size-3/4 @mark-tile:size-(--glyph)" />
          : fallbackLetter && !mark ? <span className="text-caption font-semibold uppercase">{fallbackLetter}</span>
          : <Bot className="size-3/4 @mark-tile:size-(--glyph) stroke-logo" />}
      </span>
    </span>
  )
}

export { LogoTile as Logo }
