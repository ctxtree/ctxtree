import type { SessionCompactResult, SessionMessage } from 'claude-code'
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
