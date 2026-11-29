import assert from 'node:assert/strict'
import { once } from 'node:events'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { test } from 'node:test'
import install from '../../src/switchboard/companion/amp/swb.ts'

const thread = { id: 'T-example' }

function fakeAPI(t) {
  const handlers = new Map()
  const messages = []
  const query = []
  let dispose
  const fake = { state: 'idle' }
  const api = {
    on: (event, handler) => handlers.set(event, handler),
    onDispose: (handler) => { dispose = handler },
    system: { workspaceRoot: 'file:///private/workspace' },
    helpers: { filePathFromURI: (uri) => new URL(uri).pathname },
    threads: {
      get: (id) => ({
        state: { get: async () => { query.push(id); return fake.state } },
        appendUserMessage: async (message) => { messages.push({ id, message }) },
      }),
    },
  }
  install(api)
  t.after(() => dispose?.())
  return { fake, handlers, messages, query, dispose: () => dispose() }
}

async function fakeSwb(t) {
  const dir = await mkdtemp(join(tmpdir(), 'swb-amp-'))
  const address = join(dir, 'bridge.sock')
  const events = []
  const streams = new Map()
  const connections = new Set()
  const server = createServer((socket) => {
    connections.add(socket)
    socket.on('close', () => connections.delete(socket))
    socket.on('error', () => {})
    const lines = createInterface({ input: socket })
    lines.once('line', (invocation) => {
      const args = JSON.parse(invocation)
      assert.deepEqual(args.slice(0, 2), ['hook', 'amp'])
      if (args[2] === '--wakes') {
        assert.ok(!streams.has(args[3]))
        streams.set(args[3], socket)
        socket.on('close', () => streams.delete(args[3]))
      } else {
        lines.once('line', (event) => events.push(JSON.parse(event)))
      }
    })
  }).listen(address)
  await once(server, 'listening')
  await writeFile(join(dir, 'swb'), `#!${process.execPath}
const socket = require('node:net').createConnection(${JSON.stringify(address)})
socket.on('connect', () => {
  const args = process.argv.slice(2)
  socket.write(JSON.stringify(args) + '\\n')
  if (args[2] === '--wakes') socket.pipe(process.stdout)
  else process.stdin.pipe(socket)
})
`, { mode: 0o700 })
  t.mock.method(process, 'cwd', () => '/private/fallback')
  const previous = process.env.PATH
  process.env.PATH = dir
  t.after(async () => {
    process.env.PATH = previous
    for (const socket of connections) socket.destroy()
    await new Promise((resolve) => server.close(resolve))
    await rm(dir, { recursive: true, force: true })
  })
  return { events, streams }
}

async function eventually(check) {
  for (let i = 0; i < 100 && !check(); i++) await delay(10)
  assert.ok(check(), 'condition did not become true')
}

function assistant(text) {
  return [
    { role: 'assistant', content: [{ type: 'text', text: 'Earlier text' }] },
    { role: 'assistant', content: [{ type: 'thinking', thinking: 'Omit this' }, { type: 'text', text }] },
  ]
}

test('does not register handlers when swb is unavailable', (t) => {
  const previous = process.env.PATH
  t.after(() => { process.env.PATH = previous })
  process.env.PATH = ''
  assert.equal(fakeAPI(t).handlers.size, 0)
})

test('a wake during a turn continues it and only the matching turn replies', async (t) => {
  const { events, streams } = await fakeSwb(t)
  const { handlers, messages } = fakeAPI(t)
  await handlers.get('session.start')({ thread })
  await handlers.get('agent.start')({ thread, id: 1, message: 'Manual turn' })
  await eventually(() => streams.has(thread.id))
  assert.deepEqual(events.map(({ event }) => event), ['start', 'working'])
  assert.ok(events.every((event) => event.session === thread.id && event.dir === '/private/workspace'))
  streams.get(thread.id).write('malformed\n{"text":"From SwB","conversation":"h_example"}\n')
  await delay(100)
  assert.deepEqual(await handlers.get('agent.end')({ thread, id: 1, status: 'done', messages: assistant('Manual answer') }),
    { action: 'continue', userMessage: 'From SwB' })
  await handlers.get('agent.start')({ thread, id: 'second', message: 'From SwB' })
  assert.equal(await handlers.get('agent.end')({ thread, id: 'second', status: 'done', messages: assistant('Final answer') }), undefined)
  assert.equal(streams.size, 1)
  assert.deepEqual(messages, [])
  assert.deepEqual(events.filter(({ event }) => event === 'done').map(({ text, conversation }) => ({ text, conversation })), [
    { text: 'Manual answer', conversation: '' }, { text: 'Final answer', conversation: 'h_example' },
  ])
})

test('appends idle wakes as user messages but does not append while awaiting approval', async (t) => {
  const { events, streams } = await fakeSwb(t)
  const { fake, handlers, messages, query } = fakeAPI(t)
  const other = { id: 'T-other' }
  await handlers.get('session.start')({ thread })
  await handlers.get('session.start')({ thread: other })
  await eventually(() => streams.size === 2)
  streams.get(thread.id).write('{"text":"Idle wake","conversation":"h_idle"}\n')
  await eventually(() => messages.length === 1)
  assert.deepEqual(messages, [{ id: thread.id, message: { type: 'user-message', content: 'Idle wake' } }])
  await handlers.get('agent.start')({ thread, id: 1, message: 'Idle wake' })
  await handlers.get('agent.end')({ thread, id: 1, status: 'done', messages: assistant('Idle answer') })
  assert.equal(events.findLast(({ event }) => event === 'done').conversation, 'h_idle')
  fake.state = 'awaiting-approval'
  streams.get(other.id).write('{"text":"Queued","conversation":"h_queued"}\n')
  await eventually(() => query.includes(other.id))
  assert.equal(messages.length, 1)
  await handlers.get('agent.start')({ thread: other, id: 1, message: 'Manual work' })
  assert.equal(await handlers.get('agent.end')({ thread: other, id: 1, status: 'cancelled', messages: [] }), undefined)
  assert.equal(messages.length, 1)
  fake.state = 'idle'
  await handlers.get('agent.start')({ thread: other, id: 2, message: 'More manual work' })
  assert.deepEqual(await handlers.get('agent.end')({ thread: other, id: 2, status: 'done', messages: [] }),
    { action: 'continue', userMessage: 'Queued' })
})

test('releases only idle wake streams, opens them on new activity, and closes all on disposal', async (t) => {
  const { events, streams } = await fakeSwb(t)
  const { handlers, dispose } = fakeAPI(t)
  const other = { id: 'T-other' }
  const ttl = 1800 * 1000
  t.mock.timers.enable({ apis: ['setTimeout'] })

  await handlers.get('session.start')({ thread })
  await handlers.get('session.start')({ thread: other })
  await eventually(() => streams.size === 2)
  await handlers.get('agent.start')({ thread: other, id: 1, message: 'Manual turn' })
  t.mock.timers.tick(ttl - 1)
  assert.equal(streams.size, 2)
  t.mock.timers.tick(1)
  await eventually(() => !streams.has(thread.id) && events.some(({ session, event }) => session === thread.id && event === 'ended'))
  assert.ok(streams.has(other.id))

  await handlers.get('agent.end')({ thread: other, id: 1, status: 'done', messages: [] })
  await handlers.get('agent.start')({ thread, id: 2, message: 'Returning turn' })
  await eventually(() => streams.size === 2)
  t.mock.timers.tick(ttl)
  await eventually(() => !streams.has(other.id) && events.some(({ session, event }) => session === other.id && event === 'ended'))
  assert.ok(streams.has(thread.id))

  await dispose()
  await eventually(() => streams.size === 0)
  assert.deepEqual(events.filter(({ event }) => event === 'ended').map(({ session }) => session), [
    thread.id, other.id, thread.id,
  ])
})
