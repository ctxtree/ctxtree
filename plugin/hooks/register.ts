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
// And with a size set it folds a session whose cache has lapsed. The next request after that writes the whole window
// to the cache again, so a fold before it costs nothing more and leaves less to write. After a turn's end the module
// waits until the cache has ended (the engine says when, where it knows; an hour where it does not), then asks
// ctxtree.py, which reads the log and says to fold, to wait longer, or to leave the session as it is. A moment after
// a session's start it asks too, for one resumed cold. A timer and not a hook on the prompt: no hook of ctxtree's
// runs as a message is sent, and none reads one.
// To fold then, it runs /compact with words that say why, and answers that compaction as any other: so the
// transcript shows a /compact nobody typed, under the fold's line. A compaction asked for from the timer itself
// ($.session.compact) passes this module's own hook by, and the engine summarizes (tried on 2.1.340); one asked for
// inside a hook does not, which is why a turn's end can ask directly.
//
// On a terminal the fold's row is drawn as one line: its hundreds of lines are for the model to read, and the
// transcript view (ctrl+o) still shows them all.
//
// It hooks only events that older versions know too: one they don't know keeps the whole module from loading there
// (`session.state` and `session.load` are such, on 2.1.327).

type Told = {
  compact?: string
  fold_at?: number
  text?: string
  keep?: string | null
  skip?: string
  fold?: boolean
  wait?: number
}

// How long a cache is taken to live where the engine does not say when it ends (Claude Code before 2.1.340 did not):
// an hour, the longer of the two lifetimes, so that a session is never asked about while its cache may live. ctxtree.py
// then reads the real lifetime from the log.
const CACHE_LIVES = 3600_000
// How long past the cache's end a session is asked about, and the least time between two askings.
const LAPSED = 60_000
// How long after a session's start it is asked about: one resumed with its cache gone folds before its first message.
const STARTED = 3_000
// What /compact is run with when this module folds an idle session. The compaction that comes with these words is
// the one it asked for, whenever it comes; and on screen they say why a /compact that nobody typed is there.
const LAPSED_WORDS = "ctxtree: this session's cache has lapsed, so folding it now costs nothing more"
// What such a compaction is answered with when ctxtree has no fold for it: nothing is compacted. Nobody is there to
// wait for a summary, and making one would read the whole window with no cache.
const NO_FOLD = 'ctxtree has no fold for this session now, so it is left as it is'
// And when a turn ended between the asking and the compaction.
const WENT_ON = 'the session went on before ctxtree could fold it, so it is left as it is'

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

// The wait for the session's cache to lapse: one at a time, begun anew as each turn ends.
let lapse: { cancel: () => void } | undefined
// How many of the conversation's turns have ended, however they ended.
let ended = 0
// How many had ended when this module last asked for a fold in an idle session. That fold's compaction is skipped
// if one has ended since: /compact waits for a turn that began in the same moment, and by then the cache is warm.
let askedAt = -1

function wait($: EngineInterface, ms: number): void {
  lapse?.cancel()
  lapse = $.clock.after(ms, () => void idle($))
}

// The wait is over and no turn's end began another: fold the session if its cache is gone and ctxtree says so.
async function idle($: EngineInterface): Promise<void> {
  lapse = undefined
  const at = ended
  try {
    const cache = (await $.session.usage()).promptCache
    const left = cache?.isWarm && cache.expiresAt !== undefined ? cache.expiresAt - (await $.clock.now()) : 0
    if (left > 0) return wait($, left + LAPSED) // a request since then moved the cache's end
    const told = await tell($, { hook_event_name: 'session.idle' })
    if (ended !== at) return // a turn ended while ctxtree read the log: its end began the wait anew
    if (typeof told.wait === 'number' && told.wait > 0) return wait($, Math.max(told.wait * 1000, LAPSED))
    if (told.fold !== true) return
    askedAt = at
    await $.command.run({ command: 'compact', args: LAPSED_WORDS })
  } catch {
    // this engine runs no command for a module: the session folds at a turn's end alone
  }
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
    const told = await tell($, { hook_event_name: 'session.start' }).catch((): Told => ({}))
    try {
      if (typeof told.fold_at === 'number' && told.fold_at > 0) wait($, STARTED)
    } catch {
      // no timer here: a turn's end waits
    }
    return out
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const out = await next(e)
    if (e.agentId === undefined) ended += 1
    // the main conversation's own turns, ended by an answer: not a subagent's, an interrupt, a refusal or an error
    if (e.agentId !== undefined || e.isAborted || e.reason === 'error' || e.reason === 'refusal') return out
    try {
      // the size as it is set now; 0: this session folds only when a compaction comes
      const told = await tell($, { hook_event_name: 'turn.complete' })
      const foldAt = typeof told.fold_at === 'number' && told.fold_at > 0 ? told.fold_at : 0
      if (foldAt <= 0) {
        lapse?.cancel() // no size set now: nothing folds by itself
        lapse = undefined
        return out
      }
      const here = `${(await $.session.info()).transcriptPath} at ${foldAt}`
      const usage = await $.session.usage()
      const tokens = usage.context.tokens ?? 0
      try {
        // when this turn's cache ends: asked about then, unless another turn ends first (a fold now ends the wait
        // too, further down: what it leaves is not cached)
        const ends = usage.promptCache?.expiresAt
        wait($, (ends === undefined ? CACHE_LIVES : Math.max(0, ends - (await $.clock.now()))) + LAPSED)
      } catch {
        // no timer here: the session folds at a turn's end alone
      }
      if (tokens < foldAt) {
        if (foldedAt === here) foldedAt = ''
        if (endedAt === here) endedAt = ''
      } else if (endedAt === here) {
        // past the size, and a fold could not bring it under: left alone
      } else if (foldedAt === here) {
        endedAt = here // a fold left it past the size: stop here and not fold at every turn
      } else {
        foldedAt = here
        lapse?.cancel()
        lapse = undefined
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
    // a compaction this module asked for in an idle session folds or does nothing: never the engine's summary
    const mine = e.instructions === LAPSED_WORDS
    if (mine && ended !== askedAt) return { skip: WENT_ON }
    const told = await tell($, { hook_event_name: 'session.compact', trigger: e.trigger, handles })
    if (typeof told.skip === 'string') return { skip: told.skip }
    if (typeof told.text !== 'string' || told.text === '') return mine ? { skip: NO_FOLD } : next(e)
    // the newest messages stay as the engine has them, by their handles, from the row ctxtree named
    const from = typeof told.keep === 'string' ? e.messages.findIndex(m => m.handle === told.keep) : -1
    if (typeof told.keep === 'string' && from < 0) return mine ? { skip: NO_FOLD } : next(e)
    return {
      messages: [{ role: 'user', text: told.text, toolUses: [] }, ...(from < 0 ? [] : e.messages.slice(from))],
    }
  }).catch(($, e, next) => (e.instructions === LAPSED_WORDS ? { skip: NO_FOLD } : next(e)))
}
