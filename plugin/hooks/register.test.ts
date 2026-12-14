import type { On, RenderElement, SessionCompactResult, SessionMessage } from 'claude-code'
import { expect, mock, test, type Engine } from 'claude-code/testing'

// The hooks module, with the engine and ctxtree.py both played by the test: `process.run` answers as ctxtree would.
// Run: claude plugin test plugin  (Claude Code's own test kit; CI has no Claude Code, so it runs where one is installed)

const ROWS: SessionMessage[] = [
  { role: 'user', text: 'fix the tray icon', toolUses: [], handle: 'h1' },
  { role: 'assistant', text: 'Fixed.', toolUses: [], handle: 'h2' },
  { role: 'user', text: 'now the dock badge', toolUses: [], handle: 'h3' },
  { role: 'assistant', text: 'On it.', toolUses: [], handle: 'h4' },
]
const summary = (): SessionCompactResult => ({
  messages: [{ role: 'user', text: 'the engine summarized', toolUses: [] }],
})
const ran = (stdout: string, exitCode = 0) => ({
  value: { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false },
})

test('a compaction leaves the fold and the newest messages as the engine has them', async ($, on) => {
  const asked: Record<string, unknown>[] = []
  const argv: string[][] = []
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) => {
    argv.push([...e.argv])
    asked.push(JSON.parse(e.init?.stdin ?? '{}'))
    return ran(JSON.stringify({ text: 'THE FOLD', keep: 'h3', kept: 2 }))
  })
  on('session.compact', summary)

  const out = await $.session.compact({ trigger: 'auto', messages: ROWS })

  expect(out.messages?.map(m => [m.role, m.text, m.handle])).toEqual([
    ['user', 'THE FOLD', undefined],
    ['user', 'now the dock badge', 'h3'],
    ['assistant', 'On it.', 'h4'],
  ])
  expect(asked[0]).toEqual({
    transcript_path: '/logs/abc.jsonl',
    hook_event_name: 'session.compact',
    trigger: 'auto',
    handles: ['h1', 'h2', 'h3', 'h4'],
  })
  expect(argv[0]?.[0]).toBe('python3')
  expect(argv[0]?.[1]?.endsWith('/ctxtree.py')).toBe(true)
  expect(argv[0]?.[2]).toBe('hook')
})

test('with no row to keep, the fold stands alone', async ($, on) => {
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', () => ran(JSON.stringify({ text: 'THE FOLD', keep: null, kept: 0 })))
  on('session.compact', summary)

  const out = await $.session.compact({ trigger: 'manual', messages: ROWS })

  expect(out.messages?.map(m => m.text)).toEqual(['THE FOLD'])
})

test('when ctxtree says nothing, fails, or names a row the engine does not have, the engine compacts', async ($, on) => {
  let answer = ran('')
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', () => answer)
  on('session.compact', summary)

  expect((await $.session.compact({ trigger: 'auto', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
  answer = ran('Traceback', 1)
  expect((await $.session.compact({ trigger: 'auto', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
  answer = ran('not json')
  expect((await $.session.compact({ trigger: 'auto', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
  answer = ran(JSON.stringify({ text: 'THE FOLD', keep: 'gone' }))
  expect((await $.session.compact({ trigger: 'auto', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
})

test('a summary computed ahead of time is skipped when ctxtree folds, and a subagent is left to the engine', async ($, on) => {
  let calls = 0
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', () => {
    calls += 1
    return ran(JSON.stringify({ skip: 'ctxtree folds this conversation' }))
  })
  on('session.compact', summary)

  expect(await $.session.compact({ trigger: 'precompute', messages: ROWS })).toEqual({ skip: 'ctxtree folds this conversation' })
  const sub = await $.session.compact({ trigger: 'auto', agentId: 'a1', messages: ROWS })
  expect(sub.messages?.[0]?.text).toBe('the engine summarized')
  expect(calls).toBe(1) // the subagent's compaction never asked ctxtree
})

test('python3 missing: it tries what Windows has', async ($, on) => {
  const tried: string[] = []
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) => {
    tried.push(e.argv[0] ?? '')
    if (e.argv[0] !== 'py') throw new Error('spawn ENOENT')
    return ran(JSON.stringify({ text: 'THE FOLD', keep: null }))
  })
  on('session.compact', summary)

  const out = await $.session.compact({ trigger: 'manual', messages: ROWS })

  expect(out.messages?.[0]?.text).toBe('THE FOLD')
  expect(tried).toEqual(['python3', 'python', 'py'])
})

test('a session start tells ctxtree the module is loaded there', async ($, on) => {
  const asked: Record<string, unknown>[] = []
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) => {
    asked.push(JSON.parse(e.init?.stdin ?? '{}'))
    return ran('')
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: '/repo', surface: null, isInteractive: false })

  expect(asked).toEqual([{ transcript_path: '/logs/abc.jsonl', hook_event_name: 'session.start' }])
})

// The rolling fold: with a size set, a turn that ends past it asks for a compaction. The size is asked for as each
// turn ends (ctxtree.py answers the start and a turn's end alike).

const TURN = { answer: 'done', durationMs: 5, isAborted: false, turnId: 't1', reason: 'answer' } as const
const sized = (tokens: number) => ({
  value: { startedAt: 0, context: { tokens, window: 1000000 }, rateLimits: {}, cost: { usd: 0 } },
})

test('past the size a turn\'s end folds; under it, in a subagent, or after an interrupt, nothing does', async ($, on) => {
  let tokens = 120000
  let compactions = 0
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) =>
    ran(JSON.parse(e.init?.stdin ?? '{}').hook_event_name !== 'session.compact' ? JSON.stringify({ compact: 'fold', fold_at: 200000 }) : ''),
  )
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => sized(tokens) as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('session.compact', () => {
    compactions += 1
    return summary()
  })

  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  expect(compactions).toBe(0) // 120k: under the size

  tokens = 260000
  await $.turn.complete({ ...TURN, agentId: 'a1' })
  await $.turn.complete({ ...TURN, isAborted: true, reason: 'aborted' })
  await $.turn.complete({ ...TURN, reason: 'error' })
  expect(compactions).toBe(0)

  expect((await $.turn.complete(TURN)).text).toBe('done') // the answer passes through as it was
  expect(compactions).toBe(1)

  tokens = 70000 // the fold brought it under the size: it can fold again when it grows back
  await $.turn.complete(TURN)
  tokens = 230000
  await $.turn.complete(TURN)
  expect(compactions).toBe(2)
})

test('a fold that leaves the session past the size ends the rolling there', async ($, on) => {
  let compactions = 0
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) =>
    ran(JSON.parse(e.init?.stdin ?? '{}').hook_event_name !== 'session.compact' ? JSON.stringify({ compact: 'fold', fold_at: 50000 }) : ''),
  )
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => sized(90000) as never) // never under 50k, whatever is folded
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('session.compact', () => {
    compactions += 1
    return summary()
  })

  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  for (let i = 0; i < 5; i += 1) await $.turn.complete(TURN)

  expect(compactions).toBe(1)
})

test('with no size told, or where a hook cannot compact, a turn ends as it always did', async ($, on) => {
  let compactions = 0
  let size: number | undefined
  let canCompact = true
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) =>
    ran(
      JSON.parse(e.init?.stdin ?? '{}').hook_event_name !== 'session.compact'
        ? JSON.stringify(size === undefined ? { compact: 'fold' } : { compact: 'fold', fold_at: size })
        : '',
    ),
  )
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => sized(400000) as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('session.compact', () => {
    if (!canCompact) throw new Error('not available in a headless (-p / SDK) session yet')
    compactions += 1
    return summary()
  })

  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  expect(compactions).toBe(0) // no size: only when a compaction comes

  size = 200000
  canCompact = false
  await $.session.start({ cwd: '/repo', surface: null, isInteractive: false })
  expect((await $.turn.complete(TURN)).text).toBe('done') // the refusal is passed by
  canCompact = true
  await $.turn.complete(TURN) // and the next turn's end tries again
  expect(compactions).toBe(1)
})

test('the size is asked for as each turn ends: set after the session began, changed, turned off', async ($, on) => {
  // a Claude Code runs for days: asked once at its start, a size set later never reached it (2026-12-10: none of seven)
  let told: Record<string, unknown> | null = { compact: 'fold' } // no size when the session starts
  let tokens = 260000
  let compactions = 0
  const asked: unknown[] = []
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', (_, e) => {
    const event = JSON.parse(e.init?.stdin ?? '{}')
    asked.push(event.hook_event_name)
    return ran(event.hook_event_name === 'session.compact' || told === null ? '' : JSON.stringify(told))
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => sized(tokens) as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('session.compact', () => {
    compactions += 1
    return summary()
  })

  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  expect(compactions).toBe(0) // past 200k, but no size is set
  expect(asked).toEqual(['session.start', 'turn.complete'])

  told = { compact: 'fold', fold_at: 200000 } // set while it runs
  await $.turn.complete(TURN)
  expect(compactions).toBe(1)

  tokens = 150000 // the fold brought it under
  await $.turn.complete(TURN)
  expect(compactions).toBe(1)
  told = { compact: 'fold', fold_at: 100000 } // a smaller size: past it now
  await $.turn.complete(TURN)
  expect(compactions).toBe(2)

  tokens = 400000
  told = null // turned off (`ctxtree compact summary`): ctxtree says nothing, and nothing folds
  await $.turn.complete(TURN)
  told = { compact: 'fold' } // or the size alone taken off
  await $.turn.complete(TURN)
  expect(compactions).toBe(2)
})

test('a fold that left one session past the size does not end the rolling in the next (a /clear)', async ($, on) => {
  let log = '/logs/first.jsonl'
  let compactions = 0
  on('session.info', () => ({ value: { transcriptPath: log } }))
  on('process.run', (_, e) =>
    ran(JSON.parse(e.init?.stdin ?? '{}').hook_event_name !== 'session.compact' ? JSON.stringify({ compact: 'fold', fold_at: 50000 }) : ''),
  )
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => sized(90000) as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('session.compact', () => {
    compactions += 1
    return summary()
  })

  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  for (let i = 0; i < 3; i += 1) await $.turn.complete(TURN)
  expect(compactions).toBe(1) // the first session: folded once, still past the size, left alone

  log = '/logs/second.jsonl' // a /clear: another session in the same Claude Code, with no start this module hears
  for (let i = 0; i < 3; i += 1) await $.turn.complete(TURN)
  expect(compactions).toBe(2) // it folds once too
})

// The fold's row on screen: one line on a terminal, the whole of it wherever a row is drawn in full.
const FOLD = [
  'ctxtree folded this conversation in place of a compaction summary. Nothing of it is lost and nothing was summarized.',
  '',
  '# Session c38b8b73 · ~/repo · Dec 08 17:22 to Dec 08 23:46 · 17 turns in 7 stretches of work',
  '## Map',
  ...Array.from({ length: 300 }, (_, i) => `e${i} · a stretch of work, a hundred characters of it or so, as a map's line usually is, give or take`),
].join('\n')
const row = (text: string, isExpanded = false) =>
  ({ plugin: 'ctxtree', component: 'UserMessage', requestId: 'm1', props: { text, origin: { kind: 'composer' }, isExpanded } }) as const

test('on a terminal the fold is drawn as one line; in full where the view is, and on other surfaces', async ($, on) => {
  // the engine's own drawing of a message row, played by the test: the text it was handed
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return h(Text, null, e.component === 'UserMessage' ? e.props.text : '') as RenderElement
  })
  const drawn = async (target: Parameters<typeof $.ui.mount>[0]) => {
    const ui = await $.ui.mount(target)
    const text = (await ui.find({ type: 'Text' }))?.text
    await ui.unmount()
    return text
  }

  expect(await drawn({ ...row(FOLD), surface: 'terminal' })).toBe(
    'ctxtree folded this conversation in place of a compaction summary: 17 turns in 7 stretches of work, about 8k tokens. ' +
      'Nothing is lost (ctrl+o shows the fold).',
  )
  expect(await drawn({ ...row(FOLD, true), surface: 'terminal' })).toBe(FOLD) // ctrl+o: all of it
  expect(await drawn({ ...row(FOLD), surface: 'desktop' })).toBe(FOLD) // no ctrl+o there to show it
  // a small fold, of one turn, as a ctxtree before 0.2.16 headed it; and one with no heading to count from
  const small = FOLD.split('\n').slice(0, 3).join('\n').replace('17 turns in 7 stretches of work', '1 turns in 1 episodes')
  expect(await drawn({ ...row(small), surface: 'terminal' })).toBe(
    'ctxtree folded this conversation in place of a compaction summary: 1 turn in 1 stretch of work, under 1k tokens. ' +
      'Nothing is lost (ctrl+o shows the fold).',
  )
  expect(await drawn({ ...row(FOLD.split('\n')[0] ?? ''), surface: 'terminal' })).toBe(
    'ctxtree folded this conversation in place of a compaction summary: under 1k tokens. Nothing is lost (ctrl+o shows the fold).',
  )
})

test('any other message is drawn as the engine draws it', async ($, on) => {
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return h(Text, null, e.component === 'UserMessage' ? e.props.text : '') as RenderElement
  })
  const said = 'why did ctxtree folded this conversation in place of a compaction summary. show up?'

  const ui = await $.ui.mount({ ...row(said), surface: 'terminal' })

  expect((await ui.find({ type: 'Text' }))?.text).toBe(said)
  await ui.unmount()
})

// A session whose cache has lapsed: the module waits out the cache's life after a turn's end, then asks ctxtree
// ('session.idle'), which says to fold, to wait longer, or nothing. To fold it runs /compact, and answers that
// compaction as any other: a compaction asked for from a timer itself would pass this module's own hook by (tried on
// 2.1.340: the engine summarized). The clock is the test's: it moves when told.

const HOUR = 3600_000
const MINUTE = 60_000
type Idle = {
  idle: unknown[] // what ctxtree says each time it is asked about the idle session
  ends?: number // when the cache ends by the engine's word; undefined: it does not say
  warm?: boolean
  fold?: string // ctxtree's fold when the compaction asks; undefined: it has none
  size?: number // the size set; 0: none
  refused?: boolean // the engine refuses to run a command
  busy?: boolean // a turn began as the fold was asked for: /compact waits for its end
  reading?: boolean // a turn ended while ctxtree read the log to answer
}
// the engine and ctxtree for a session with a size set, and what was asked, run and summarized
function idleSession($: Engine, on: On, state: Idle) {
  const clock = mock.clock(on)
  const seen = { asked: [] as string[], commands: [] as string[], words: [] as string[], summaries: 0 }
  on('session.info', () => ({ value: { transcriptPath: '/logs/abc.jsonl' } }))
  on('process.run', async (_, e) => {
    const name = String(JSON.parse(e.init?.stdin ?? '{}').hook_event_name)
    seen.asked.push(name)
    if (name === 'session.compact') return ran(state.fold === undefined ? '' : JSON.stringify({ text: state.fold, keep: null, kept: 0 }))
    if (name === 'session.idle' && state.reading) await $.turn.complete(TURN)
    if (name === 'session.idle') return ran(state.idle.length ? JSON.stringify(state.idle.shift()) : '')
    return ran(JSON.stringify(state.size === 0 ? { compact: 'fold' } : { compact: 'fold', fold_at: state.size ?? 200000 }))
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => ({
    value: {
      startedAt: 0,
      context: { tokens: 150000, window: 1000000 },
      rateLimits: {},
      cost: { usd: 0 },
      ...(state.ends === undefined ? {} : { promptCache: { isWarm: state.warm ?? true, expiresAt: state.ends, ttl: '1h' } }),
    },
  }) as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  // /compact as the engine runs it: a compaction of the conversation, which every hook hears
  on('command.run', async (_, e) => {
    if (state.refused) throw new Error('not available here')
    seen.commands.push(e.command)
    if (state.busy) await $.turn.complete(TURN)
    seen.words.push(e.args)
    const out = await $.session.compact({ trigger: 'manual', messages: ROWS, ...(e.args ? { instructions: e.args } : {}) })
    return { text: typeof out.skip === 'string' ? out.skip : 'Compacted' }
  })
  on('session.compact', () => {
    seen.summaries += 1
    return summary()
  })
  return { clock, seen }
}
const idles = (asked: string[]) => asked.filter(name => name === 'session.idle').length

test('a session left until its cache has ended is asked about a minute later, and folds when ctxtree says so', async ($, on) => {
  const state: Idle = { idle: [{ fold: true }], ends: HOUR, fold: 'THE FOLD' }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN) // 150k: under the size, so nothing folds as the turn ends
  expect(seen.asked).toEqual(['turn.complete'])
  await clock.advance(HOUR + MINUTE - 1)
  expect(seen.asked).toEqual(['turn.complete']) // its cache may still live: not asked yet
  state.warm = false
  await clock.advance(1)
  expect(seen.asked).toEqual(['turn.complete', 'session.idle', 'session.compact']) // asked, told to fold, and it folded
  expect(seen.commands).toEqual(['compact'])
  // run with words that say why: on screen, and by them the module knows the compaction for its own
  expect(seen.words).toEqual(["ctxtree: this session's cache has lapsed, so folding it now costs nothing more"])
  expect(seen.summaries).toBe(0) // with ctxtree's fold: the engine summarized nothing
  await clock.advance(10 * HOUR)
  expect(idles(seen.asked)).toBe(1) // once: nothing is asked again until a turn ends
})

test('each turn\'s end begins the wait anew, and a fold at a turn\'s end or the size taken off ends it', async ($, on) => {
  const state: Idle = { idle: [], ends: HOUR }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  await clock.advance(HOUR / 2)
  state.ends = HOUR / 2 + HOUR // a turn in between: its cache ends an hour after it
  await $.turn.complete(TURN)
  await clock.advance(HOUR / 2 + MINUTE)
  expect(idles(seen.asked)).toBe(0) // the first wait was ended by the second turn's end
  state.warm = false
  await clock.advance(HOUR / 2)
  expect(idles(seen.asked)).toBe(1)

  state.warm = true
  state.ends = clock.now() + HOUR
  await $.turn.complete(TURN)
  state.size = 0 // `ctxtree compact fold --at off`: nothing folds by itself
  await $.turn.complete(TURN)
  await clock.advance(3 * HOUR)
  expect(idles(seen.asked)).toBe(1)

  state.size = 100000 // past the size: it folds as the turn ends, and what a fold leaves is not cached
  state.ends = clock.now() + HOUR
  await $.turn.complete(TURN)
  expect(seen.summaries).toBe(1) // (the turn's-end fold, which this test's ctxtree left to the engine)
  await clock.advance(3 * HOUR)
  expect(idles(seen.asked)).toBe(1)
  expect(seen.commands).toEqual([])
})

test('where the engine does not say when the cache ends it waits an hour, and then as long as ctxtree says', async ($, on) => {
  const state: Idle = { idle: [{ wait: 240 }, { wait: 5 }, {}] }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  await clock.advance(HOUR + MINUTE - 1)
  expect(idles(seen.asked)).toBe(0)
  await clock.advance(1)
  expect(idles(seen.asked)).toBe(1) // by the log its cache lives four minutes more (ctxtree read the lifetime there)
  await clock.advance(240000 - 1)
  expect(idles(seen.asked)).toBe(1)
  await clock.advance(1)
  expect(idles(seen.asked)).toBe(2) // five seconds more, it says: never asked again within the minute
  await clock.advance(MINUTE - 1)
  expect(idles(seen.asked)).toBe(2)
  await clock.advance(1)
  expect(idles(seen.asked)).toBe(3) // and now nothing: the session is left as it is
  await clock.advance(10 * HOUR)
  expect(idles(seen.asked)).toBe(3)
  expect(seen.commands).toEqual([])
})

test('a request after the turn\'s end moved the cache\'s end: the engine\'s word is waited out before ctxtree is asked', async ($, on) => {
  const state: Idle = { idle: [{}], ends: HOUR }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  state.ends = HOUR + 20 * MINUTE // something read the cache twenty minutes on
  await clock.advance(HOUR + MINUTE)
  expect(idles(seen.asked)).toBe(0)
  await clock.advance(20 * MINUTE - 1)
  expect(idles(seen.asked)).toBe(0)
  state.warm = false
  await clock.advance(1)
  expect(idles(seen.asked)).toBe(1)
})

test('a compaction asked for in an idle session folds or does nothing: never the engine\'s summary', async ($, on) => {
  const state: Idle = { idle: [{ fold: true }], ends: HOUR, warm: false } // told to fold, then no fold to be had
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  await clock.advance(HOUR + MINUTE)
  expect(seen.asked).toEqual(['turn.complete', 'session.idle', 'session.compact'])
  expect(seen.commands).toEqual(['compact'])
  expect(seen.summaries).toBe(0) // nobody is there to wait for a summary, and it would read the whole window cold

  // any other compaction is the engine's when ctxtree says nothing, as before: a person's own /compact too, with
  // words of their own or none
  expect((await $.session.compact({ trigger: 'manual', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
  expect((await $.session.compact({ trigger: 'manual', messages: ROWS, instructions: 'keep the plan' })).messages?.[0]?.text).toBe(
    'the engine summarized',
  )
  expect((await $.session.compact({ trigger: 'auto', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
  // and the module's own is known by its words whenever it comes, however long the engine held it
  expect(
    await $.session.compact({
      trigger: 'manual',
      messages: ROWS,
      instructions: "ctxtree: this session's cache has lapsed, so folding it now costs nothing more",
    }),
  ).toEqual({ skip: 'ctxtree has no fold for this session now, so it is left as it is' })
})

test('where the engine refuses to run a command, the wait ends quietly and leaves no mark', async ($, on) => {
  const state: Idle = { idle: [{ fold: true }, { fold: true }], ends: HOUR, warm: false, fold: 'THE FOLD', refused: true }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  await clock.advance(HOUR + MINUTE)
  expect(seen.asked).toEqual(['turn.complete', 'session.idle'])
  // and the next compaction, a person's own, is the engine's when ctxtree says nothing: the refusal left no mark
  state.fold = undefined
  expect((await $.session.compact({ trigger: 'manual', messages: ROWS })).messages?.[0]?.text).toBe('the engine summarized')
  state.ends = clock.now() + HOUR // the next turn's end waits again
  await $.turn.complete(TURN)
  await clock.advance(HOUR + MINUTE)
  expect(idles(seen.asked)).toBe(2)
})

test('a moment after a session\'s start it is asked about, for one resumed cold; with no size set nothing waits', async ($, on) => {
  const state: Idle = { idle: [{ fold: true }], fold: 'THE FOLD' }
  const { clock, seen } = idleSession($, on, state)

  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await clock.advance(2999)
  expect(seen.asked).toEqual(['session.start'])
  await clock.advance(1)
  expect(seen.asked).toEqual(['session.start', 'session.idle', 'session.compact'])
  expect(seen.commands).toEqual(['compact'])
  expect(seen.summaries).toBe(0)

  state.size = 0
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await clock.advance(10 * HOUR)
  expect(idles(seen.asked)).toBe(1)
})

test('a turn that began as the fold was asked for is not folded at its end: its cache is warm again', async ($, on) => {
  const state: Idle = { idle: [{ fold: true }, { fold: true }], ends: HOUR, warm: false, fold: 'THE FOLD', busy: true }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  await clock.advance(HOUR + MINUTE)
  // /compact waited for the turn, whose end was heard, and the compaction that then came was let go
  expect(seen.asked).toEqual(['turn.complete', 'session.idle', 'turn.complete'])
  expect(seen.commands).toEqual(['compact'])
  expect(seen.summaries).toBe(0)

  state.busy = false // left again until its cache has ended: it folds
  state.ends = clock.now() + HOUR
  await clock.advance(HOUR + MINUTE)
  expect(seen.asked).toEqual(['turn.complete', 'session.idle', 'turn.complete', 'session.idle', 'session.compact'])
  expect(seen.summaries).toBe(0)
})

test('a turn that ended while ctxtree read the log is not folded: what ctxtree said was of the session before it', async ($, on) => {
  const state: Idle = { idle: [{ fold: true }, { fold: true }], ends: HOUR, warm: false, fold: 'THE FOLD', reading: true }
  const { clock, seen } = idleSession($, on, state)

  await $.turn.complete(TURN)
  await clock.advance(HOUR + MINUTE)
  // told to fold, but a turn had ended by then: no /compact is run, and that turn's end began the wait anew
  expect(seen.asked).toEqual(['turn.complete', 'session.idle', 'turn.complete'])
  expect(seen.commands).toEqual([])

  state.reading = false
  state.ends = clock.now() + HOUR
  await clock.advance(HOUR + MINUTE)
  expect(seen.asked).toEqual(['turn.complete', 'session.idle', 'turn.complete', 'session.idle', 'session.compact'])
  expect(seen.commands).toEqual(['compact'])
  expect(seen.summaries).toBe(0)
})
