import type { RenderElement, SessionCompactResult, SessionMessage } from 'claude-code'
import { expect, test } from 'claude-code/testing'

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
