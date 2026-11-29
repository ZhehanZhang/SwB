import type { PluginAPI, ThreadID, ThreadMessageID } from '@ampcode/plugin'
import { spawn, type ChildProcess } from 'node:child_process'
import { accessSync, constants, statSync } from 'node:fs'
import { delimiter, resolve } from 'node:path'
import { createInterface } from 'node:readline'

const WAKE_TTL_S = 1800

type Wake = { text: string; conversation: string }
type Session = {
  child?: ChildProcess
  idleTimer?: ReturnType<typeof setTimeout>
  pending?: Wake
  dispatched?: Wake
  turn?: { id: ThreadMessageID; wake?: Wake }
  ending?: boolean
}

function executable(): string | undefined {
  for (const directory of (process.env.PATH ?? '').split(delimiter)) {
    if (!directory) continue
    try {
      const path = resolve(directory, 'swb')
      accessSync(path, constants.X_OK)
      if (statSync(path).isFile()) return path
    } catch {
      continue
    }
  }
}

export default function (amp: PluginAPI) {
  const swb = executable()
  if (!swb) return
  const command = swb
  const sessions = new Map<ThreadID, Session>()
  let disposed = false
  let directory = ''
  try {
    directory = process.cwd()
    if (amp.system.workspaceRoot) {
      directory = amp.helpers.filePathFromURI(amp.system.workspaceRoot) || directory
    }
  } catch {}

  function report(session: ThreadID, event: string, fields: { text?: string; conversation?: string } = {}) {
    return new Promise<void>((done) => {
      try {
        const child = spawn(command, ['hook', 'amp'], {
          stdio: ['pipe', 'ignore', 'ignore'],
          timeout: 950,
        })
        child.on('error', () => done())
        child.on('close', () => done())
        child.stdin.on('error', () => done())
        child.stdin.end(JSON.stringify({ event, session, dir: directory, ...fields }) + '\n')
      } catch {
        done()
      }
    })
  }

  async function appendIfIdle(id: ThreadID, state: Session, wake: Wake) {
    if (state.turn || state.ending || state.dispatched || disposed) return
    try {
      const thread = amp.threads.get(id)
      if (await thread.state.get() !== 'idle') return
      if (sessions.get(id) !== state || state.pending !== wake ||
          state.turn || state.ending || state.dispatched || disposed) return
      state.pending = undefined
      state.dispatched = wake
      await thread.appendUserMessage({ type: 'user-message', content: wake.text })
    } catch {
      if (state.dispatched === wake) {
        state.dispatched = undefined
        state.pending ??= wake
      }
    }
  }

  function stopSession(id: ThreadID, state: Session) {
    clearTimeout(state.idleTimer)
    sessions.delete(id)
    state.child?.kill()
  }

  function expireWhenIdle(id: ThreadID, state: Session) {
    if (state.turn || state.ending || disposed) return
    clearTimeout(state.idleTimer)
    state.idleTimer = setTimeout(() => {
      stopSession(id, state)
      void report(id, 'ended')
    }, WAKE_TTL_S * 1000)
    state.idleTimer.unref()
  }

  function session(id: ThreadID): Session {
    const state = sessions.get(id) ?? {}
    sessions.set(id, state)
    if (!state.child && !disposed) {
      try {
        const child = spawn(command, ['hook', 'amp', '--wakes', id], {
          stdio: ['ignore', 'pipe', 'ignore'],
        })
        state.child = child
        child.on('error', () => {})
        child.on('close', () => {
          if (state.child === child) state.child = undefined
        })
        const lines = createInterface({ input: child.stdout, crlfDelay: Infinity })
        lines.on('error', () => {})
        lines.on('line', (line) => {
          try {
            const wake: Wake = JSON.parse(line)
            if (disposed || sessions.get(id) !== state || state.child !== child ||
                typeof wake?.text !== 'string' || !wake.text.trim() ||
                typeof wake.conversation !== 'string' || !wake.conversation || state.pending) return
            state.pending = wake
            void appendIfIdle(id, state, wake)
          } catch {}
        })
      } catch {}
    }
    return state
  }

  amp.on('session.start', async ({ thread }) => {
    if (disposed) return
    expireWhenIdle(thread.id, session(thread.id))
    await report(thread.id, 'start')
  })
  amp.on('agent.start', async ({ thread, id, message }) => {
    if (disposed) return {}
    const state = session(thread.id)
    clearTimeout(state.idleTimer)
    state.idleTimer = undefined
    const wake = state.dispatched?.text === message ? state.dispatched : undefined
    if (wake) state.dispatched = undefined
    state.turn = { id, wake }
    await report(thread.id, 'working')
    return {}
  })
  amp.on('agent.end', async ({ thread, id, messages, status }) => {
    if (disposed) return
    const state = sessions.get(thread.id)
    if (!state) return
    const wake = state.turn?.id === id ? state.turn.wake : undefined
    state.ending = true
    state.turn = undefined
    try {
      if (status !== 'done') {
        await report(thread.id, wake ? 'done' : 'idle', { conversation: wake?.conversation })
        return
      }
      const final = messages.findLast((message) => message.role === 'assistant')
      const text = final?.content.filter((block) => block.type === 'text').map((block) => block.text).join('\n')
      await report(thread.id, 'done', { text: text?.slice(0, 12_000), conversation: wake?.conversation ?? '' })
      if (!disposed && state.pending && !state.dispatched) {
        state.dispatched = state.pending
        state.pending = undefined
        return { action: 'continue', userMessage: state.dispatched.text }
      }
    } catch {
      return
    } finally {
      state.ending = false
      expireWhenIdle(thread.id, state)
    }
  })
  amp.onDispose(async () => {
    disposed = true
    await Promise.allSettled([...sessions].map(async ([id, state]) => {
      stopSession(id, state)
      await report(id, 'ended')
    }))
  })
}
