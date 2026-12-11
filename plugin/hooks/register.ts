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
// module is loaded, so a session that couldn't fold is never compacted for it. The size is asked for as each turn
// ends, not once: a Claude Code runs for days, and a /clear starts a session in it with no start this module hears,
// so a size read at the start never reached a session whose Claude Code began before it was set, and turning the
// fold off did not stop one already running.
//
// On a terminal the fold's row is drawn as one line: its hundreds of lines are for the model to read, and the
// transcript view (ctrl+o) still shows them all.
//
// It hooks only events that older versions know too: one they don't know keeps the whole module from loading there
// (`session.state` and `session.load` are such, on 2.1.327).

type Told = { compact?: string; fold_at?: number; text?: string; keep?: string | null; skip?: string }

// How a fold in place opens (FOLDED in ctxtree.py): the row that begins so is the fold.
const FOLDED = 'ctxtree folded this conversation in place of a compaction summary.'

// The fold as the one line a terminal draws for it: what it folds, read from its own heading, and how big it is.
function line(text: string): string {
  // (a fold made before 0.2.16 calls its stretches of work episodes)
  const counted = /^# Session .* · (\d+) turns? in (\d+) (?:stretch(?:es)? of work|episodes?)$/m.exec(text)
  const turns = counted
    ? `${counted[1]} turn${counted[1] === '1' ? '' : 's'} in ${counted[2]} stretch${counted[2] === '1' ? '' : 'es'} of work, `
    : ''
  const size = text.length < 2000 ? 'under 1k' : `about ${Math.round(text.length / 4000)}k`
  return `${FOLDED.slice(0, -1)}: ${turns}${size} tokens. Nothing is lost (ctrl+o shows the fold).`
}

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
  // The session, and the size, a fold by itself was last asked for at: until a turn there ends under the size again.
  let foldedAt = ''
  // The session, and the size, where such a fold left it past the size: it can't get under it, so no turn's end
  // folds there again. Another session in this Claude Code (a /clear), or another size, starts anew.
  let endedAt = ''

  // ctxtree learns that this module is loaded in the session: `ctxtree status --json` then says a compaction folds.
  on('session.start', async ($, e, next) => {
    const out = await next(e)
    await tell($, { hook_event_name: 'session.start' }).catch((): Told => ({}))
    return out
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const out = await next(e)
    // the main conversation's own turns, ended by an answer: not a subagent's, an interrupt, a refusal or an error
    if (e.agentId !== undefined || e.isAborted || e.reason === 'error' || e.reason === 'refusal') return out
    try {
      // the size as it is set now; 0: this session folds only when a compaction comes
      const told = await tell($, { hook_event_name: 'turn.complete' })
      const foldAt = typeof told.fold_at === 'number' && told.fold_at > 0 ? told.fold_at : 0
      if (foldAt <= 0) return out
      const here = `${(await $.session.info()).transcriptPath} at ${foldAt}`
      const tokens = (await $.session.usage()).context.tokens ?? 0
      if (tokens < foldAt) {
        if (foldedAt === here) foldedAt = ''
        if (endedAt === here) endedAt = ''
      } else if (endedAt === here) {
        // past the size, and a fold could not bring it under: left alone
      } else if (foldedAt === here) {
        endedAt = here // a fold left it past the size: stop here and not fold at every turn
      } else {
        foldedAt = here
        await $.session.compact()
      }
    } catch {
      foldedAt = '' // a headless run can't compact from a hook: passed by, and tried at the next turn's end
    }
    return out
  }).catch(($, e, next) => next(e))

  // The fold's row on a terminal: one line where the engine would print the whole fold, at each fold. Left as it is
  // where the view draws rows in full (ctrl+o, --verbose) and on the other surfaces, which have no ctrl+o to show it.
  on('ui.render', { component: 'UserMessage' }, ($, e, next) => {
    if (e.surface !== 'terminal' || e.props.isExpanded || !e.props.text.startsWith(FOLDED)) return next(e)
    return next({ ...e, props: { ...e.props, text: line(e.props.text) } })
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
