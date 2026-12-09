import type { EngineInterface, Register } from 'claude-code'

// ctxtree's hooks module. Claude Code runs it where it runs plugins' hooks modules (2.1.327 and later did when
// tried; 2.1.310 and older skip it and run the plugin's classic hooks alone). It does one thing: a compaction of the
// main conversation leaves ctxtree's fold of that conversation in place of a summary (a map of the work, then its
// turns word for word), with the newest messages whole after it. No model is called, the session and its log stay
// the ones they were, and every folded node still opens.
//
// ctxtree.py decides all of it (`hook` there, `module_hook`): whether (`ctxtree compact fold`, off unless asked),
// the fold's text, and the row from which the newest messages stay. This module carries the question and hands the
// engine back its own rows. When ctxtree says nothing, or anything fails, the engine compacts as it always did.
//
// With a size set (`ctxtree compact fold --at 200k`) it also folds by itself: when a turn ends with the window past
// that size, it asks the engine to compact, and answers that compaction as any other. Only in a session where this
// module is loaded, so a session that couldn't fold is never compacted for it.
//
// It hooks only events that older versions know too: one they don't know keeps the whole module from loading there
// (`session.state` and `session.load` are such, on 2.1.327).

type Told = { compact?: string; fold_at?: number; text?: string; keep?: string | null; skip?: string }

// Asks ctxtree.py, which is beside the plugin's manifest: python3 where it exists, else what Windows has.
async function tell($: EngineInterface, event: Record<string, unknown>): Promise<Told> {
  const { transcriptPath } = await $.session.info()
  const stdin = JSON.stringify({ transcript_path: transcriptPath, ...event })
  for (const python of [['python3'], ['python'], ['py', '-3']]) {
    let ran
    try {
      ran = await $.process.run([...python, `${$.plugin.root}/ctxtree.py`, 'hook'], { stdin, timeoutMs: 20000 })
    } catch {
      continue // no such program here: try the next
    }
    if (ran.exitCode !== 0) continue
    const said = ran.isStdoutTruncated ? '' : ran.stdout.trim()
    return said === '' ? {} : (JSON.parse(said) as Told)
  }
  return {}
}

export const register: Register = on => {
  // The size, in tokens, past which this session folds by itself when a turn ends; 0: only when a compaction comes.
  let foldAt = 0
  // True from a fold of that kind until a turn ends under the size again.
  let isJustFolded = false

  // ctxtree learns that this module is loaded in the session: `ctxtree status --json` then says a compaction folds.
  // (A session that a /clear starts is told by the plugin's classic start hook, which knows the one it came from.)
  on('session.start', async ($, e, next) => {
    const out = await next(e)
    const told = await tell($, { hook_event_name: 'session.start' }).catch((): Told => ({}))
    foldAt = typeof told.fold_at === 'number' && told.fold_at > 0 ? told.fold_at : 0
    return out
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const out = await next(e)
    // the main conversation's own turns, ended by an answer: not a subagent's, an interrupt, a refusal or an error
    if (foldAt <= 0 || e.agentId !== undefined || e.isAborted || e.reason === 'error' || e.reason === 'refusal') return out
    try {
      const tokens = (await $.session.usage()).context.tokens ?? 0
      if (tokens < foldAt) {
        isJustFolded = false
      } else if (isJustFolded) {
        foldAt = 0 // a fold left it past the size: it can't get under it, so stop here and not fold at every turn
      } else {
        isJustFolded = true
        await $.session.compact()
      }
    } catch {
      isJustFolded = false // a headless run can't compact from a hook: passed by, and tried at the next turn's end
    }
    return out
  }).catch(($, e, next) => next(e))

  on('session.compact', async ($, e, next) => {
    if (e.agentId !== undefined) return next(e) // a subagent's own transcript stays the engine's
    const handles = (e.messages ?? []).map(m => m.handle).filter((h): h is string => typeof h === 'string')
    const told = await tell($, { hook_event_name: 'session.compact', trigger: e.trigger, handles })
    if (typeof told.skip === 'string') return { skip: told.skip }
    if (typeof told.text !== 'string' || told.text === '') return next(e)
    // the newest messages stay as the engine has them, by their handles, from the row ctxtree named
    const from = typeof told.keep === 'string' ? e.messages.findIndex(m => m.handle === told.keep) : -1
    if (typeof told.keep === 'string' && from < 0) return next(e)
    return {
      messages: [{ role: 'user', text: told.text, toolUses: [] }, ...(from < 0 ? [] : e.messages.slice(from))],
    }
  }).catch(($, e, next) => next(e))
}
