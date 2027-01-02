# Changelog

Each version's section here is its release notes: the release lane checks that the version being released has a
heading, and posts that section as the GitHub release.

## Unreleased

- **A fold now carries what you typed earlier on, not only its last turns.** A rule you gave once in passing ("don't add test files, Sanne does those") used to drop out of sight after a fold, and nothing told Claude to look for it. Each older message is now a line of its own. The automatic size grows by what you typed, up to 8k tokens (about 700 in a typical session); a size you set yourself stays as it is, and the list takes at most half of it. Where it doesn't all fit, the longest messages are shortened first, then the shortest and the oldest are left out, and the fold tells Claude to read them all before its first change, with the new `ctxtree open typed`: everything you typed, word for word.
- The README now says when Claude Code compacts by itself: near 400k tokens on current models with a 1M window, unless you set another size. It used to say only near the model's limit.
- `ctxtree sweep --yard` no longer counts folders in ctxtree's own state folder as projects. A benchmark's thousand folders there had taken it from 6 seconds to 36.
- A project stays in `ctxtree sweep --yard` while its newest session works in a worktree. Before, it dropped out of the list until that session was back in the project's folder.

## 0.3.20 (2027-01-01)

<!-- covers: #147, #148, #149, #150, 8f69410 -->
- **A correction.** The README said that an agent got 49 of 50 questions right from the folded view and 32 of 50 from resuming the old session, at about a fifth of the cost. That wasn't a fair comparison: the resumed sessions had been given no tools. With the same tools on both sides, ctxtree's fold and Claude Code's own compaction tie at 97 of 100. The README has the new numbers, and `docs/recall-test.md` in the repository says how they were measured.
- A session where you ran `/reload-plugins` after ctxtree changed is no longer called `hooks-stale` or `old-version`. `ctxtree health` says when its plugins were reloaded.
- Where a session still runs older hooks, ctxtree now says to type `/reload-plugins`, which keeps the session and any command running in its background. It used to say `/restart`, which not every Claude Code has.
- More of what ctxtree saves survives a machine that freezes or loses power while it is writing: the archives `ctxtree keep` makes, a fold's note, and what a sweep read. Half-written files left by a stop are removed after a day, from ctxtree's own folders.

## 0.3.19 (2027-01-01)

<!-- covers: #144, #145 -->
- A machine that freezes or loses power while ctxtree is saving no longer leaves the file empty. Pins, settings, session titles, set-aside turns, what a sweep let go and the mark of a fold waiting for its `/clear` are each written beside the old file, then put in its place, so you keep the old one or the new one.
- The settings file is now readable by you only, like ctxtree's other files. One that is a link, kept in a dotfiles folder, stays a link.
- `ctxtree sweep` no longer suggests a release for a change your changelog says needs none: one named in a `<!-- covers: ... -->` comment under Unreleased. The README's sweep section says how to use it.

## 0.3.18 (2026-12-30)

<!-- covers: #141, #142 -->
- Opus 5.6 and Sonnet 5.6 have their own list prices. Before, each was priced as an older model, so a cache read showed at 2.5 times its price for Opus 5.6 and twice for Sonnet 5.6.
- A model ctxtree has no list price for shows no dollar figure. `ctxtree report` names it and says how many of its replies were left out, and `--json` lists them under `unpriced`.
- `ctxtree sweep` lets go of a conversation runwatch's queue started once it has closed its handoff, you typed nothing in it and nothing else is open. Its last lines count them, and `ctxtree resume` still opens each one.

## 0.3.17 (2026-12-27)

<!-- covers: #135, #136, #137, #138 -->
- `ctxtree sweep` now lists a small ended session you typed in when it left something open that no pull request or handoff carries. The line starts with your last words and says how to reopen the session.
- The sweep sees a question that has one short sentence after it. Before, it found a question only at the end of a line.
- The sweep suggests a release only for commits that change what the package ships. Where it can't tell what ships, it counts everything outside `.github/`.
- A session folded in place shows the window its fold left. Before, one folded right at a turn's end could show 0.

## 0.3.16 (2026-12-23)

<!-- covers: #131, #111, #132, ad1c580 -->
- A turn left waiting at a permission prompt now keeps its prompt cache warm for up to 12 hours, instead of 2, while Claude Code is still running the session. The prompt also starts a keeper if none is running. Restart Claude Code after updating to load the new hook.
- The automatic fold of a session whose cache has lapsed now counts the hour from keep-warm's last ping. Before, it counted from the session's own last request, so it could fold a session whose cache was still warm.
- `ctxtree recall` names the agent and the UTC turn start beside each excerpt, and gives a longer session ID where two sessions share a short one.
- Recall leaves out spawned Codex workers, which can carry a copy of their parent's whole conversation. Forks you start yourself still count. MCP `search` still finds workers' output.
- `ctxtree sweep` keeps a handoff on the list once a session has claimed it, but no longer suggests telling that session again. Snoozed handoffs, receipts that ask for nothing and the sweep's own reminders are left out.

## 0.3.15 (2026-12-20)

<!-- covers: #128 -->
- Keep-warm pings now run with all hooks off. Before, a Stop hook in your setup could send a ping back for more, so it made two or three requests and cost that much more. A ping that found the cache lapsed could also be counted as a hit.
- A ping counts as a hit or a miss by its first request alone. `ctxtree warm` reads journal rows written before this version as it always has.
- A keeper that stops because `claude` failed now records claude's own error message in the journal.

## 0.3.14 (2026-12-18)

- Run `ctxtree warm` without arguments to inspect the current status. It no longer starts a two-hour keeper as a side effect of checking status.
- The warm ledger prices each ping from its token counts. A resumed session's running total could inflate the reported cost of a single ping. When the model has no known price, the ledger leaves that cost unknown.

## 0.3.13 (2026-12-17)

- **Keep-warm: an idle session's prompt cache is kept for 2 hours after each turn.** A subscription's cache lives
  an hour after it was last read, and a session left longer writes its whole context to the cache again when it's
  next asked anything. At each turn's end, the plugin now leaves a keeper. After 55 minutes of quiet, it runs a
  throwaway copy of the session that reads the cache and so keeps it another hour:
  `claude -p --resume <id> --fork-session --no-session-persistence --permission-mode plan`. The session itself is
  untouched, and the copy leaves no log. In a live trial, a session kept warm came back after 71 minutes and read
  60,208 tokens of its 60,259 from the cache, while one left alone wrote 39,697 again.
- **`ctxtree warm --hours N`** keeps a session warm for N hours after its last reply, and `--hours 0` stops it.
  **`ctxtree warm --auto <hours|off>`** sets the automatic window, and `CTXTREE_WARM` overrides it. Every ping, and
  why each keeper stopped, goes in `$XDG_STATE_HOME/ctxtree/keepwarm/journal.jsonl`.
- **A keeper never pings a session it can't help:** one on a 5-minute cache (an API key's), one that isn't
  interactive, or one folded since its last reply. It stops at the first ping that finds the cache already lapsed,
  so a miss costs one ping.

## 0.3.12 (2026-12-17)

- **A resume of a folded session brings back the fold.** After a fold in place, Claude Code writes the kept turns'
  rows with links back to rows before the fold, and with the same reply ids as the rows they copy. So
  `claude --resume` of a folded session rebuilt the whole history from before the fold, and the fold itself was
  lost. On one test session, the resume was 59,781 tokens where the live session was 24,988. After each fold,
  ctxtree now puts those values right in the log, swapping each for one of exactly the same length, so the log's
  size stays the same and Claude Code, which only appends to it, isn't disturbed. Each value it overwrites is
  journaled first.
- **`ctxtree mend <id>`: put right a session folded before this release**, so that `claude --resume` brings back
  its fold. `ctxtree mend <id> --undo` puts back every byte it changed.
- **The card doesn't offer `claude --resume` for a session whose fold left those links**, since the resume
  wouldn't come back as it was. It offers a fresh start from the folded view first and, where `ctxtree mend` can
  put every link right, going back after a mend. The advice for a restart says the same: `/restart` keeps the
  session as it is, and without it, start fresh or mend first.

## 0.3.11 (2026-12-16)

- **A first run with no history says where to go, or what ctxtree does.** `ctxtree` in a folder with no sessions
  said only "No Claude Code sessions for this folder yet". It now lists the folders that have Claude Code or Codex
  sessions, newest first, with how many and when each was last used. With no history anywhere, it says what ctxtree
  does and the first step. `ctxtree report` with no use in its window says when the last use was and the `--days`
  that reaches it; `report --json` gains `now` and `last_use`.
- **The README's first screen says Codex sessions are read too**, and that any agent reaches the history through
  `recall` over MCP. It names runwatch once, as an optional session watcher.

## 0.3.10 (2026-12-16)

- **`ctxtree open <node> --find '<regex>'`: only the words around each match in a node.** A node too long to read
  whole (a turn, a big tool output) was opened and piped into grep for the words around a match. In Claude Code,
  `grep` is its own ugrep, which refuses a pattern like `.{0,140}renew.{0,140}` ("exceeds complexity limits"),
  so the agent got an error instead of the words. Now `--find` gives every match under the node, each on one line
  with 200 characters on either side (`--around N`) and the node and part it is in (`t282.5 output, at 2961 of
  3750 characters`). It reaches the tool calls and subagents under a turn or stretch, and the MCP `open` tool
  takes `find` and `around` too. A match already in the text shown for the one before is counted there, so a
  dense pattern can't print one giant line. The fold's opening and the history skill name it.
- **A pattern that isn't a regular expression no longer stops `search`.** `ctxtree search 'renew['` ended in a
  traceback. Now it, `--find`, and the MCP tools say the pattern isn't a regular expression and search for it as
  plain text.

## 0.3.9 (2026-12-15)

- **A handoff sent to another machine is no longer read as this machine's.** Since runwatch names the session a
  handoff went to on another machine (`target_machine`), the sweep read that session's id and state as this machine's.
  It kept every handoff sent away, and claimed 12 of deskblock's handoffs for ctxtree, where a log copied from
  wavecutter shared that session's id. Now `target` and `target_state` count only when no other machine is named.
- **Titles from a model on your own Ollama.** A fold's map labels each stretch of work by its opening words, often
  "go" or "yes". `ctxtree titles` named stretches only through Claude Haiku, so it was rarely run.
  - `--model ollama:<name>`, or `titles = ollama:<name>` in the config, asks a local model on the Ollama server
    `OLLAMA_HOST` names. Nothing goes to Claude, and no tokens are spent.
  - It uses its own ask: start with a verb, and name the PR, version or file the stretch names. On 91 stretches of
    12 sessions, qwen3:8b asked this way named a PR, version or count in 23 titles, against 3 with Haiku's ask and
    31 by Haiku, and invented no number. It asks in batches of 10 stretches, which fit its window.
  - `ctxtree titles --all [--days 1]` names the finished stretches of every recent session, by a local model only.
    The last stretch of a session still going waits, since adding to it would change its name. It passes over
    sessions nobody typed in (a tool's `claude -p` runs) and scratch folders, as the sweep does. A server that isn't
    there stops it with one line.
  - A small model given a stretch with little in it makes a title up: on a day's 341 sessions, qwen3:8b copied the
    ask's first example onto 320 `claude -p` runs. So a stretch with nothing said and no tool call is never asked
    about, by any model, and a local model's title is left out when it copies an example or names a number its
    stretch doesn't hold.
- **The sweep says which projects need one, and which can have one now.** The yard counted loose ends, and
  "22 in framework" didn't say whether a sweep was needed there or safe. Each project now has a verdict.
  - **Due:** a loose end the user or the agent can move that no sweep there has shown yet, or a handoff to another
    session waiting over two days (to nudge it). What a sweep showed and the user left is due again after three
    days. A project whose loose ends all wait on other sessions isn't due.
  - **Wait:** another session is working in the folder, or its own command started there within two hours (a
    lander, an agent), so a sweep could cross its moves. A command running longer (a watcher) doesn't hold it off.
  - `ctxtree sweep --due` lists the sweeps due, safe ones first, and where to run the first. `sweep --yard --json`
    carries each project's `due`, `why`, `safe` and `busy`, for runwatch's bar, page and moves.
  - Scratch folders and folders in the cache folder aren't projects: runwatch's own sessions in ~/.cache/runwatch
    showed every handoff to runwatch a second time.
- **A new session hears what's new at once.** It heard its project's loose ends once a day. Now a loose end that is
  new since they were said or swept is said at the next session start, read from the yard runwatch keeps fresh, so
  the start doesn't sweep. It also names the other projects with a sweep due.

## 0.3.8 (2026-12-15)

- **The sweep names another session live in this folder.** A sweep offered to release again while another session
  in the same folder was already driving that release, and the offer got a one-word yes. Where runwatch shows
  another session running in the folder swept, the sweep now names it under "also live in this folder", with its
  state, how long it has held it, where it runs and its last words, so a move is checked against it before it is
  offered. One the list names already (it left a question, say) isn't named twice. `sweep --json` carries the same
  as `live_here`. The sweep skill says to check a move against such a session, and to ask it when its line doesn't
  settle it.
- **The sweep keeps a handoff runwatch hides from a session here.** runwatch's plain list leaves out every handoff
  it marked sent to another machine, and keeps one off for as long as its file is unchanged, even once a session on
  this machine fits it. The sweep read that list, so such a handoff dropped out of "waiting on others" with no
  reply: on one machine, ctxtree's replies to framework and runwatch, and 18 handoffs in all.
  - The sweep now reads runwatch's whole list (`handoffs --all`) and keeps what is open itself: not done, not
    closed, its file still there, and, if sent away, one that a session here fits. One that went to the machine its
    session is on stays off, as runwatch has it. A runwatch without `--all` is read by its plain list.
  - Such a handoff says so on its line ("runwatch sent it to wavecutter and shows it to no session here"), and is a
    loose end apart from the handoffs runwatch does show to that session.
- **The sweep skill lets go by id.** It cleared by number, and a number means that number in the last sweep shown in
  the folder: another session's sweep had numbered them anew within a minute. It now clears by each loose end's id
  from `ctxtree sweep --json`.

## 0.3.7 (2026-12-14)

- **The sweep says what a cold session left open, and never lets one with anything open go by itself.** A cold
  session was listed as "pick it up folded, or let it go" with no word on what it had left, and one that had ended
  on an answer was let go by itself after a day. On one machine, three of four queue conversations let go that way
  had left something: 987 uncommitted lines in a worktree, 93 in another, and handoffs still open.
  - Before a cold session is listed or let go, the sweep now reads what it left open:
    - uncommitted files in a working tree it edited in or made, a linked worktree it ran in, or one its own
      commit or branch command went to (in a checkout others share, only the files it edited itself), with about
      how many lines;
    - commits main doesn't hold, in any repository it worked in: on a linked worktree's branch, on a branch its
      git commands made or pushed, on one git said its commits went to, on one the log names in a folder that is
      gone since (a worktree removed), or on the branch of a shared checkout it added commits in;
    - a pull request its `gh pr create` opened whose merge main doesn't hold, by the merge's or the squash's subject;
    - a handoff it was started for or read by id, or one addressed to it, that is still open (with runwatch);
    - how it ended: a question no one answered, a turn that never finished, or a last reply that says something is
      left ("Not tested: …", "It is not released yet").
  - Its line names each lead in place of "or let it go", and offers handing them off. One that left nothing says
    "nothing left open", and is let go as before.
  - One with any lead is listed whatever its age, and past the six the list otherwise stops at. Only you let it go.
    `ctxtree sweep clear` says what it left as it goes, and it comes back only if it shows something it didn't show
    then. One let go before this version comes back once if it left more than how it ended.
  - Where a source can't be read, the line says which, and the session isn't let go by itself:
    - git or runwatch doesn't answer, or runwatch answers with something that isn't its list;
    - a pull request's repository has no checkout among what the session touched, or the only one is a same-named
      repository of another owner (a fork has numbers of its own) whose main holds that number;
    - no branch of a repository is plainly its main (origin names none, none has a usual name, and there are several);
    - the log names more branches, folders or commands than the sweep keeps, or a row of it isn't what a row is.
  - Nothing is asked of GitHub: ctxtree still sends nothing anywhere. Main is what your checkout last fetched, so a
    pull request merged on GitHub reads as merged once you fetch, and one merged by rebase never does.
  - In `ctxtree sweep --json` a cold session has `left` (each lead's `kind`, `key`, `what` and where it is: `path`,
    `url` or `handoff`), `unread` (what couldn't be read) and `pick` (the way to pick it up, without the leads).
  - What each log says it touched is kept between sweeps (`left-<project>.json` in ctxtree's state folder), since a
    cold log doesn't change: a sweep of a project with a dozen cold sessions takes about a second.

## 0.3.6 (2026-12-14)

- **A session whose cache has lapsed folds before its next request.** With a size set
  (`ctxtree compact fold --at 200k`), a session folded only as a turn ended past that size. But the dearest request
  is the first one after the prompt cache has lapsed (an hour on a Claude plan, five minutes on an API key): it
  writes the whole window to the cache again. A fold just before it costs nothing more, since the window is written
  again either way, and leaves much less to write.
  - The plugin's hooks module now waits, after each turn's end, until the session's cache has ended and a minute
    more. It then asks ctxtree, which reads the log and says to fold, to wait longer, or to leave the session.
  - It folds a session that holds at least half the size (100k for 200k) and has grown 20k tokens since its last
    fold, and only when its last turn ended on Claude's answer. A session folded since its last request is left.
  - A session resumed cold (`claude --resume` the next day) is folded the same way, three seconds after it starts.
  - On screen it is the fold's line and a `/compact` that nobody typed, with ctxtree's words after it saying why.
    That is how the module asks: a compaction it asks for from a timer itself would get Claude Code's summary (tried
    on 2.1.340), and one run as `/compact` gets the fold. If ctxtree has no fold for it, nothing is compacted.
  - It is a timer in the plugin, not a hook. Nothing runs as you send a message, as before.
  - Measured: replayed over 14 days of the author's sessions, 10.7% less than folding at 200k at a turn's end alone,
    in 178 more folds. Other rules on the same sessions: from any window at all, 12.2% in 312 folds; only once grown
    a quarter of the size, 9.2%.
  - Tried live on Claude Code 2.1.340, in a session resumed cold and in one left idle: two folds, no summary.
  - **A session takes it up once it is restarted** (`/exit`, then `ctxtree resume`): a Claude Code keeps the hooks
    module it started with. Until then it folds at a turn's end as before. `ctxtree health` says which sessions
    hold the older module ("hooks stale").
  - `ctxtree compact fold --at off` turns it off with the size. Tests: 4 added, and 9 for the module.

## 0.3.5 (2026-12-14)

- **`went_on` is `null` where ctxtree can't tell, never `false`.** `ctxtree folds --json` says for each fold waiting
  whether you typed into its session since (`went_on`), so that another tool does not clear a session whose work
  has gone on. It said `false` where it had not looked, or had looked past what you did. A tool should clear only
  on `false`.
  - The session's log could not be read. It now says `null`.
  - The typed message lay more than a megabyte back in the log, and one turn often writes more than that. In 14 days
    of the author's logs 231 turns did; replayed on 116 of them, the old reading said `false` after every one and
    the new one `true`. It now reads back as far as the fold (64 MiB at most, then `null`).
  - What counts as reaching the fold: the first message read is dated at or before it. A row dated so anywhere else
    proves nothing, since a compaction writes rows again under their first dates. Checked on those logs as they
    stood after each row, at each size read: wrong in none of 582,041 readings, where "any row dated before the
    fold" was wrong in 1,722.
  - A command you typed that began a turn (a skill's, such as `/ctxtree:sweep`) now counts as typing. One that no
    reply follows (`/model`, `/compact`) does not. In those logs 20 of 137 commands began a turn, 18 of them the
    fold's own, which is dated before the fold it makes.
  - A message holding a line separator (U+2028, which pasted words can carry) was passed over. It is read now.
- **`ctxtree status --json` carries `went_on` and `pid` too**, in a session's "fold": one call says it for a session.
  Tests: 5 added.

## 0.3.4 (2026-12-13)

- **A long turn after a fold no longer stops a session from folding.** With a size set
  (`ctxtree compact fold --at 200k`), the plugin's hooks module remembers the size it last asked for a fold at, and
  took a second turn's end past it for a fold that could not get under the size: it then never folded that session
  by itself again. But one turn can add that much. On the author's machine a session folded at 337k, its next turn
  alone ended at 214k, and its next thirteen turns ended with no fold, up to 359k. A replay of 14 days of that
  machine's logs puts the cost at 14% more than folding at 200k costs. Now ctxtree.py answers the question, from
  the log: what a fold left is the first request after it, not the next turn's end. And the module is told
  another size at every turn's end (the size set and 1 to 999 tokens more), so what it remembers is never what it
  is told, and never stands in a fold's way. The module's own files are unchanged, so a Claude Code that already
  runs them needs no restart for this: a session that had stopped folding starts again at its next turn's end.
- **A fold asked for that did not come is asked for again.** The module notes the size before it asks Claude Code
  to compact. Where Claude Code returned and had compacted nothing, the next turn's end past that size was taken
  for a fold that could not get under it, and the session never folded by itself again.
- **A size no fold can get under: folds again after growth, not never.** A fold leaves the system prompt, the
  tools, the map and the newest messages, which can be more than a small size (`--at 60k`). ctxtree stopped
  folding such a session by itself, for good. Now it folds again once the session has grown a quarter of the size
  (20k tokens at least) past what the fold left: still not at every turn's end. Replayed over the same 14 days at
  60k: stopping for good cost $4,717, a fold at every turn's end $2,740 in 2,567 folds, this rule $2,218 in 884.
  Tests: 8 added, 1 changed: the size told as a turn ends is now a token or more over the size set, so the test
  that a size set while a session runs reaches it expects 200,001 and 150,002 where it expected 200,000 and
  150,000. The module's memory is in them line for line, since `register.ts` has no tests of its own.

## 0.3.3 (2026-12-13)

- **The restart line says where to see what is running.** 0.3.2 says to type `/restart` "once nothing is running
  there (it stops commands and agents)". Claude Code 2.1.340 does not stop them: with a command running in the
  background it refuses ("Can't restart while work is running in the background. Wait for it to finish or stop it
  in /tasks, then try again"), and the line gave no way to find what that was. On the author's machine it was two
  watchers a day old. Every restart line now names `/tasks`, and says a restart is refused over what runs, or
  stops it (seen on 2.1.346). The fold skill says the same, and to stop what the session itself left running.
  Tests: 1 added, none changed.

## 0.3.2 (2026-12-13)

- **One rule for which session a command means.** Inside a Claude Code session there were two. `fold`, `aside` and
  `erase` took the session they ran in; `status`, `show`, `open`, `search`, `pin`, `unpin`, `level`, `check`,
  `standing`, `export`, `titles` and `keep` took the newest *other* session in the folder. So the fold skill read
  the previous session's status, pinned in the previous session, and then folded the current one; and a turn found
  with `show` could be set aside, or erased, in a different session than the one shown. Now every command that
  shows or changes a session means the session it runs inside, known by the id Claude Code gives its commands, or
  failing that by the Claude Code process (which ctxtree's hooks note).
  - `--previous` asks for the newest other session here. `ctxtree` alone (the card, `/ctxtree:where`) and `resume`
    are about the session to go back to, so inside a session they still mean that one; the card now says "the
    session here before this one" and names the session in the commands it suggests.
  - Inside a session, a command given no session says on stderr which it took and how it knew:
    `session: a85ddcb6 (env: this session, by the id Claude Code gives its commands)`. Outside a session nothing
    changes and nothing is said: the newest session in the folder, as before.
  - A command that would change a session (`fold`, `pin`, `unpin`, `aside`, `erase`) stops if the session it runs
    inside has no log yet. Before, `fold`, `aside` and `erase` then quietly took the newest other session.
  - `ctxtree status` with no session, inside one, now reports that session: before, it left it out.
  - Tests: 7 added, none changed.
- **A Claude Code that began before the hooks changed is told, and `status` says why a session can't fold in
  place.** Claude Code reads a plugin's hooks once, as it starts, and runs for days. On the author's machine 12 of
  15 running Claude Codes had begun before ctxtree's hooks last changed: none of them could fold in place, their
  sessions' `status` said only `"compact": null`, and nothing anywhere said that a restart was all it took.
  - When a session is resumed, cleared or compacted in such a Claude Code, ctxtree says so, with what to type:
    `/restart` (see below). At most once in six hours for a process; never as a session starts in a new one. It
    compares when the Claude Code last started (its process's start, from `/proc`, or `ps` on macOS; not read on
    Windows, where nothing is said) with when the text of the plugin's `hooks.json` or `register.ts` last changed
    on this machine. A plugin installed again unchanged counts as no change.
  - `ctxtree status --json` gains `"compact_why"` beside `"compact": null`: `hooks-stale`, `config-off` or
    `not-ready`. The fold skill reads it, and offers the restart before the longer way.
  - A session that folded in place under one Claude Code and was then taken up by another, where the hooks module
    did not speak, no longer says `"compact": "fold"`: a `/compact` there would have left Claude Code's summary. The
    module's word is now said anew at each turn's end, with its process where Claude Code names it.
  - Nothing is read or written as a message is sent, for an older plugin's call either: an existing test caught
    the first draft doing so, and holds it to that.
  - Tests: 7 added, none changed.
- **A `/clear` always leaves a trail, and a fold goes to its own session's clear.**
  - **A pointer after every `/clear`.** Before, a fresh session was told of the one before it only when that one
    was big and had been written in the last ten minutes (or its process said which it was). Any other clear left
    the new session with nothing: no id, no way to know earlier work was a command away. Now it is always told
    which session came before it and how to open it: about 400 characters for Claude, and nothing on your screen.
    Where the clear can't say which session it cleared, the pointer says so and names the newest other one here.
  - **A mark for each session.** A folder had one fold mark, so a second session folding there overwrote the
    first's. Each session now keeps its own, and each hears of its own.
  - **A fold names the Claude Code it was made in**, so its `/clear` is known to be its own even in a Claude Code
    whose hooks never noted which session it ran (one that began before 0.3.1's hooks). And a fold another Claude
    Code made is never taken: before, any fold under two hours old went to whichever session cleared first.
  - **A receipt** when a fold is taken (`clears.jsonl` in ctxtree's state folder): from which session, into
    which, when, and how the clear was known to be its own.
  - `ctxtree folds --json` gains `went_on` (you typed into the session after it folded) and `pid`.
  - Tests: 5 added. Three existing checks changed, on purpose: each expected a `/clear` to say nothing (on a small
    session, on one long idle, and the clear after a fold was used). Each now asserts the fold is not brought in
    again and that only the pointer is given, with no line to the user.
- **`ctxtree health`: is ctxtree hooked up in each session Claude Code runs here now.** A health check on the
  author's machines had to read ctxtree's state files to tell, and got two of them wrong. Now ctxtree says it.
  - One row for each running session, or each one named: the process and when it began, whether it runs today's
    hooks, when the start hook, the turn-end hook and the hooks module were last seen there, which ctxtree they
    call against the one switched on and the newest on the machine, what is set, what a compaction does there and
    why, and its last fold in place. `--json` for a check to read: `"ok"` and `"problems"` (`hooks-stale`,
    `update-waiting`, `old-version`, `no-module`, `not-running`). As lines, each problem comes with what to type,
    and it exits 1 if there is one.
  - The sessions come from Claude Code's own list of the ones it runs, so a Claude Code that has never run a hook
    of ctxtree's is listed too. `--pid` takes the process from the caller.
  - For it, the plugin's hooks now note that they ran and which ctxtree they called, and the hooks module's word
    that it is loaded is noted where compactions don't fold too: `health` can then say whether turning the fold on
    would hold, before anyone does.
- **A marketplace install that sits on an old version says so.** One of the author's machines ran 0.2.9 for a week
  with 0.3.1 downloaded beside it: no fold in place, and nothing said so.
  - At a session's start, when a newer ctxtree is on the machine and not switched on: what to type
    (`claude plugin update ctxtree@ctxtree`, then `/restart` in each session). At most once a day for the
    machine.
  - When a session is resumed, cleared or compacted in a Claude Code that last started before the update: to
    restart. At most once in six hours for a process, and not on top of the stale-hooks word.
  - Nothing for a checkout linked in as the plugin, or for pip and npm alone: there is nothing to switch on.
  - Tests: 12 added for both, none changed.
- **The restart is one word, and ctxtree knows when it has happened.** Claude Code's `/restart` runs it again in
  the same process and keeps the session: it reads today's hooks and plugins, with no id to copy.
  - Every restart line ctxtree says is `/restart`, once nothing is running there (it stops commands and agents).
    For a Claude Code without it: `/exit`, then `claude --resume <id>`, never `claude -c`, which takes the
    folder's newest conversation.
  - After a `/restart` the system's start time for the process stays where it was. So when a Claude Code read
    its hooks is the later of when its process began and when it last started, which Claude Code's own record of
    the session holds. Tried on 2.1.340: after `/restart` the session, the process and its start time are the
    same, and the record holds the restart's time by the time the start hook runs. A `/clear` leaves it where it
    was, so an old Claude Code is still told from one that isn't.
  - `health` has `"started"` beside `"began"`, and judges `hooks-stale` and `old-version` by it.
  - Tests: 3 added, none changed.

## 0.3.1 (2026-12-13)

- **Erase one exact text, wherever it spread: `ctxtree erase --text`.** `erase` takes a turn's words. But a key
  pasted in one turn doesn't stay there: a command prints it again, a subagent is handed it, another session reads
  the file it sits in, and erasing each of those turns would take all their other words too. `ctxtree erase --text`
  takes the text itself out of every session on the machine and puts `[erased]` where it stood. Every other word
  stays.
  - **The text is never on the command line**, where the shell's history, other programs and a session's log would
    keep it. It is typed or pasted at a prompt that doesn't show it, or piped in; given as an argument, the command
    refuses. At least 8 characters. Without `--yes` it says where the text is (each session, its folder, its turns)
    and changes nothing; at the prompt it then asks you to type `erase` before it writes.
  - **What it rewrites.** Every session's log in every folder: each row where it lies, as long as it was, so nodes
    and line numbers hold and a session still writing is not disturbed. A thinking block that held the text becomes
    `[erased]` whole. A rewritten log keeps the time it had, so an old session doesn't become its folder's newest.
    Then the files Claude Code keeps beside the logs (subagents' logs, tool output, its notes on a project), the
    prompt history and pasted text, each copy overwritten at its own length; ctxtree's own openings, notes, titles,
    archives and index; and runwatch's record of each session that held it (`runwatch forget`).
  - **What it names and leaves.** Other files that hold the text: the rest of `~/.claude` and `~/.claude.json`
    (file backups, your settings), Codex's files, runwatch's, the temporary folder Claude Code writes to, the
    shells' histories. A folder there with more than 20,000 files is read that far and named (on the author's
    machine one held two million, and reading them all took five minutes). Also left, and said: a log that would
    read as other turns or tool calls without the text, and a row that holds it in a field that names the row.
  - **Tried live** on Claude Code 2.1.340, twice: an interactive session with four random markers (one typed, one
    pasted, one printed by a command, one handed to a subagent), each erased by its text, once after the session was
    closed and once while it was open. Every line of the log stayed as long as it was. Afterwards no file written
    that day in Claude Code's folder (its jobs folder aside), ctxtree's, runwatch's or the temporary folder held a
    marker, nor after the open session's next turn. Both sessions resumed and still knew their folder. Not tried
    live: a thinking block that holds the text (the model's thinking quoted no marker) and an archive of a kept
    session; unit tests cover both.
  - It finds exact copies only (not the text encoded, cut short or reworded), a session that is open still holds
    the text in its window until it is cleared, and a key that got out must be changed where it was issued. It says
    all three each time.
  - Tests: 10 added, none changed.
- **A fold stops waiting once its session folds in place.** A session folded for a `/clear` that went on instead,
  and then folded in place (a compaction answered with the fold, or past `fold_at`), was still called "folded and
  waiting": after time away it was told again to `/clear`, for a window by then a few thousand tokens, and
  `ctxtree folds` and `status --json` went on listing it for other tools to show. Found on the author's machine the
  evening 0.3.0 came out: a session folded by hand at 450k tokens was restarted, and folded itself in place to 20k
  as its next turn ended. Such a fold is no longer said (there, or in a new session in the folder) or listed. It is
  kept: a `/clear` in that session still carries it over with its note. A fold made after the fold in place waits
  as before. And since the waiting fold no longer speaks for that session, the tip to fold a window past 700k
  tokens is said there again if it grows that big.

- **A fold more than two hours old was lost at its `/clear`.** A fold is meant to wait up to a week for the
  `/clear` in its own session. ctxtree told whose `/clear` it was from the new session's log, which names the session
  it was cleared from. Claude Code (2.1.340, tried live) runs the start hook before that log exists, and writes it
  with the fresh session's first turn. So the hook could never tell, and it treated every clear as one that "can't
  say": a fold up to two hours old was brought in, and an older one was deleted, with nothing said in the fresh
  session. Two sessions on the author's machine each lost a fold nearly two days old this way on one evening;
  every turn still opened, but the note and the handover were gone. Now:
  - **The process says which session was cleared.** Claude Code gives its hooks its own process id (`CLAUDE_PID`).
    ctxtree notes, at each session start and turn's end, which session that process is running (an id and a time
    in its state folder, `ran-<pid>.json`, kept 30 days); at a `/clear`, the one noted last is the one cleared. Its
    fold comes over in full however old it is (up to the week), and another session's `/clear` in the same folder
    no longer takes a fresh fold that isn't its own.
  - **A fold is never dropped unused.** Where the clear still can't be told (no note yet for that process, or a
    Claude Code that doesn't name its process), an older fold stays waiting and the fresh session is told where it
    is, as a new session in the folder is: "pick up the fold" has Claude read it. It stops waiting once the fresh
    session's log names its session as the one cleared.
  - With no fold waiting, the map of a big session is offered after its `/clear` however long the session had sat
    (it used to be offered only to the newest log in the folder, if written in the last ten minutes), and a session
    a `/clear` starts takes up folding in place at once where the cleared one had it.
  One test changed with this: it expected nothing after a `/clear` that can't say which session it cleared, with an
  older fold waiting. It now expects the fold to be kept and the session told of it.

## 0.3.0 (2026-12-12)

- **The fill is gone, and ctxtree never touches a message you send.** The fill (opt-in, `ctxtree fill on`) searched
  a session's history as each message was sent and added what it found to the message, from a hook that ran on
  every message. With the fill off that hook still ran: it looked at how each message started, so that the tip to
  fold could pass commands by. A hook on everything you send is more than this tool needs, so it is taken out,
  and with it:
  - the plugin's hook on each message (`UserPromptSubmit`). Its hooks now run when a session starts and when a
    turn ends, and ctxtree asks neither for a message;
  - `ctxtree fill on|off` and `ctxtree fill "<message>"`. `ctxtree fill` now says that it was taken out,
    and sets nothing;
  - `ctxtree bench`, which measured what the fill added (it says so too), and the line in `ctxtree report` about
    how often the fill spoke.
- **The history is still a question away.** `ctxtree recall "<the question>"` runs the same search when you or
  Claude ask for it, as a command or as the MCP tool; `search`, `open` and `show` are as they were. The plugin's
  history skill now tells Claude to call `recall` when a message refers to earlier work it can't see.
- **What the hook on each message used to say is said as a turn ends.** That a session's window has passed 700k
  tokens (once a session), and that a session is folded and waiting for its `/clear` (when you go on in it, and
  again after time away). Both are read from the session's log once the turn is over, and both are also said when
  such a session is resumed. So "folded and waiting" now comes after the first reply past the fold; it used to
  come as you sent the message.
- **Upgrading from a version with the fill on: nothing to do.** The first time 0.3.0 runs, `fill = on` and its
  note leave `~/.config/ctxtree/config` (the other settings stay), the fill's count of the times it spoke
  (`~/.local/state/ctxtree/fill.log`) is deleted, and its index of each session (`~/.cache/ctxtree/fill/`) becomes
  recall's (`~/.cache/ctxtree/recall/`), which it also was. `CTXTREE_FILL` is ignored. The questions `bench` kept
  (`~/.local/state/ctxtree/bench/`) are left where they are: nothing reads them now, `erase` deletes an erased
  session's, and the folder can be deleted. A Claude Code that was running before the update may go on calling
  the old hook until it is restarted; ctxtree answers it with nothing, and reads nothing from it.

## 0.2.19 (2026-12-10)

- **The size to fold at reaches a session that is already running.** `ctxtree compact fold --at 200k` has a session
  fold by itself once its window passes that size at a turn's end. The plugin's hooks module read the size once,
  when Claude Code started, and a Claude Code runs for days: `/clear` starts a session in the same one. So a size set
  later never reached it. On the author's machine it had been set for a day, and none of seven running sessions,
  each between 234k and 833k tokens, had folded. Now the module asks for the size as each turn ends:
  - a size set, or changed, while a session runs holds from its next turn's end, also in a session a `/clear` started;
  - turning the fold off (`compact summary`, or `--at off`) stops a session that is already running;
  - a fold that could not bring one session under the size no longer ends the folding for later sessions in the same
    Claude Code;
  - `ctxtree status --json` says `"compact": "fold"` for a session a `/clear` started (it said nothing).
  Tried live on Claude Code 2.1.340: no size when it began and no fold at 82k; the size set while it ran, and the
  next turn's end folded it; a `/clear`, and the new session folded too; the fold turned off, and a turn ending at
  114k left it alone. **A Claude Code that began before 0.2.19 still holds the older module: restart it once**
  (`/exit`, then `ctxtree resume`); `ctxtree compact` says so.
- **`erase` has runwatch forget the session too.** runwatch (an optional session watcher) keeps each turn's last
  reply in its own event log, and an erase of the session's log did not reach it: in 0.2.18's trial the erased words
  were still there. runwatch 1.6.4 has `runwatch forget <session>`, and `ctxtree erase ... --yes` now calls it once
  the log is rewritten. What `erase` prints says that runwatch's record is cleared, or, with an older runwatch, that
  it still holds the words and which command to run. Without runwatch nothing changes.

## 0.2.18 (2026-12-10)

- **`erase` takes the turn's words and nothing else, and follows them where they went.** 0.2.17's erase had been
  tried on a short `claude -p` run. Tried on an interactive session (a paste, a subagent, thinking on, the next
  prompt typed seconds later), it did what it said for the words and got three things wrong. Each is fixed, and each
  is now a test built from that session's log:
  - **It took Claude Code's own record with the turn.** A request's record in the log holds the system prompt and
    the instructions beside the prompt, and 0.2.17 blanked all of it, then blanked the instructions, the machine
    and the model notes themselves as "copies": 108 thousand characters went, where the words of such a turn come
    to 19 thousand. The session still resumed, but none of that was the turn's to take. Now only the turn's words go: a request's
    record loses its copy of the prompt and of the replies and keeps the rest, and Claude Code's notes about itself
    are never rewritten.
  - **It blanked the prompt history's lines for prompts typed within 30 seconds of the erased one** (the next
    prompt, `/exit`). A line now goes when the erased turn is the nearest to it in time, or when it is the turn's
    words exactly, which also catches a prompt typed while the agent worked.
  - **What a subagent handed back after the turn ended stayed**, in the later turn it landed in and in the copy
    Claude Code keeps beside it. That message now goes with the subagent's log, and so do the notice that a subagent
    or a background command of the turn's ended and the file that command printed to. The later turns are named;
    the agent's replies in them are their own to erase.
  A session erased with 0.2.17 keeps what it lost: nothing brings it back. `erase` now also says that it does not
  reach what another tool recorded of the session.

## 0.2.17 (2026-12-09)

- **A wrong turn is set aside, not pruned: `ctxtree aside t12 "what is right instead"`.** A turn can go the wrong
  way: the agent takes a word to mean something else and answers a question nobody asked. The folded view carried
  that work forward like any other, and the fill offered it again to the next question that used the word. Now you
  (or Claude, on your word) set the turn aside, a run of turns (`t12-t14`) or a stretch of work (`e3`), with what is
  right in its place. The map says so; the folded view and what is put back after a compaction give your words
  where the turn was; the fill and `recall` give them to a question that points there, and none of what the turn
  ran; `search` marks each hit inside it. Nothing is removed: `open` has every word, `check` still proves it, and
  `aside --back` undoes it. It is kept by where the turn is in the log, not by its number. `export` gains
  `turns[].aside` (the format stays `ctxtree/2`: a field added). A running session's window still holds the turn
  until it folds: a fold in place then leaves whole only what comes after the last turn set aside. On the author's machine one misread word had five sessions research it on one
  morning, 135 thousand characters in all; of 588 messages typed that week, those five corrections were the only
  ones a search for such words found, so nothing sets a turn aside by itself.
- **`ctxtree erase t12 "why" --yes` takes a turn's words out of the log itself, for good.** For what must not stay
  on disk: a pasted secret, private data. Until now nothing in ctxtree changed a log. Each row that holds the turn's
  words is rewritten in place at its own length with its skeleton kept (ids, times, sizes, the tool a call used, that
  a commit was made), so line numbers and nodes hold, the turns around it are untouched, and a session appending to
  the log is not disturbed; the tree is read back first, and if it would come out another shape nothing is written.
  What Claude Code records about itself inside a turn (its tools, its instructions) stays, or the session could not
  be resumed; of such a row only a quote of the turn goes. With the rows go their copies in the log's other rows
  (the last prompt, queued messages, the record of each request's messages), the turn's subagents' logs, the files
  of tool output too big for a row, Claude Code's prompt history and paste for that prompt, and ctxtree's own index,
  titles, benchmark questions, archive and opening. Tried on Claude Code 2.1.340 with a planted marker: afterwards
  no file on the machine held it, the log was the same size to the byte, and `claude --resume` went on. Without `--yes` it only says what it would do. It names other
  turns that repeat a piece of it, and what it cannot reach: a running session's window, summaries and titles made
  from the words, other sessions' logs, files the turn wrote. `export` marks such a turn with `aside.erased`.
- **The sweep reads what a handoff waits on.** A handoff's header can say what it is held on (`waits: owner <link>`,
  `waits: release <tool> <version>`, or a session; runwatch's convention). Several handoffs to one session that wait
  on one thing are now one loose end ("to sawbuck-public: 4 handoffs, waiting for the release of sawbuck 0.2.18"),
  where each was its own line under "waiting on others". One that waits on you is listed as yours, with what to
  open. Read from runwatch's list where it gives `waits`, else from the file's own header. runwatch 1.5 gives it
  parsed (`{"on": "release", "tool", "version"}` and the like): that reads as the header's line does, the two
  group together, and its label for a link of yours is shown beside it. In `sweep --json` such a loose end has
  `waits` as that line, and a group has `handoffs` and `paths` beside the oldest one's `handoff` and `path`.
- **`ctxtree bench` keeps where a question came from by its place in the log.** A kept question pointed at its
  stretch by turn numbers, and 0.2.15 counts turns anew in a session with messages typed mid-turn or from another
  session. There `bench --reach` checked the kept questions against the wrong stretches and read low: 27 of 40 on the
  author's machine, where the fill reaches 35, as it did before. One of your own questions could also be asked some
  turns away from where you asked it. A question is now kept with the log lines of its stretch too, which do not
  move. One kept before this is read by its numbers as before, and the result says how many are, and that
  `ctxtree bench --new` writes them afresh. The written questions' grades were not affected: only what their
  reach was checked against.

## 0.2.16 (2026-12-09)

- **A compaction can leave the fold, with the newest messages whole after it.** `ctxtree compact fold` turns it on
  (it's off unless you ask; `ctxtree compact summary` turns it off). Then, when Claude Code compacts a session, by
  itself at its limit or on `/compact`, the plugin answers with that session's own folded view in place of a
  summary: the map, then its turns word for word, then the newest messages exactly as they were, tool results and
  all. No model is called (about 55 ms where a summary took 7 to 9 seconds), the session and its log stay the ones
  they were, and every folded turn still opens. ctxtree picks where the kept part begins, since it can read which
  rows of the log are one reply: as many of the newest whole turns as fit in 20k tokens (`kept` in the config), of a
  turn too big its newest part, never a reply cut in two or a tool call without its result, and never more than a
  quarter of what is being compacted. What you typed while those newest messages were being written is carried in
  the fold's own words, because Claude Code keeps such a message apart from the rows it hands back.
- **A session can fold by itself as it grows: `ctxtree compact fold --at 200k`.** Claude Code compacts only near the
  model's limit, and until then every reply reads the whole window again (`ctxtree report` prices it). With a size
  set, when a turn ends with the window past it, the plugin's hooks module asks Claude Code to compact and answers
  with the fold. Only in a session where the module is loaded, so a session that couldn't fold is never compacted for
  it, and Claude Code's own setting for when it compacts is left alone. In a trial at the prompt, a turn ended at 73k
  tokens and the session went on from its fold and its last reply 56 ms later; the next question was answered right.
  It works at a turn's end in a session with a person at the prompt (a `claude -p` run can't compact from a plugin).
  A fold that can't bring a session under the size ends it there. `status --json` has `fold_at` beside `compact`,
  and `report` names the command beside what folding would have cost.
- **On a terminal a fold is one line.** A fold in place is a message of hundreds of lines for a long session, and
  Claude Code printed all of it at each fold. The plugin now draws that row as one line saying what was folded
  ("17 turns in 7 stretches of work, about 8k tokens"); ctrl+o shows the fold whole, and what Claude reads is unchanged. Tried
  at the prompt on 2.1.327 and 2.1.340. The desktop app and the editor extensions draw the row as before.
- **It was tried mid-task.** One task that automatic compactions interrupted twice, three runs each way on Claude
  Haiku: with the fold all three finished with every answer right in 25 to 27 seconds, getting back what they no
  longer held with one `ctxtree search`; with Claude Code's own summary all three were right in 32 to 38 seconds. One
  small task: it shows work carries on across a fold, and little more.
- **Which Claude Code:** the fold in place is the plugin's hooks module (`plugin/hooks/register.ts`). It worked on
  2.1.327, 2.1.333 and 2.1.340. 2.1.310 and older don't load it, say nothing about it, and compact as before, with
  the plugin's note after the compaction as it always was.
- **`ctxtree status --json` has `compact`:** `"fold"` for a session where a compaction will fold (the switch is on
  and the module said it is loaded there), else `null`. For other tools: a "fold it" button can then offer `/compact`
  where it holds, and `/clear` where it doesn't. The fold skill does the same.
- **The tree knows a kept message from a new one.** Claude Code writes the messages a compaction keeps to the log
  again, under new ids. They are the turns and calls they copy: nothing is counted twice, `check` still proves every
  call opens, and the session's window after a fold in place is read as what the fold left until a reply says. One
  thing this changes in old logs: a kept message that had started a turn was counted as a second, empty turn (1
  session in 679 on the author's machine), and is one turn now. FORMAT.md has the rule.
- **Fixed: on Claude Code before 2.1.333 the fold left in a compaction's place was taken for something you said.**
  Those versions don't mark the row as a hook's. The tree now knows its own fold by its words.
- **After a fold in place the plugin's note about the compaction stays quiet:** the fold says it all, and saying
  "this session was just compacted" beside it was wrong twice over.
- **Skipped ahead of time:** when compactions fold, Claude Code is told not to compute a summary in advance, which
  would be a model call for a summary nobody reads.
- **The sweep lets go of a cold session in which nothing hangs.** Every big session whose cache had gone cold was
  listed as yours to decide ("pick it up folded, or let it go"), for two weeks, and again each time it went cold. Most
  had simply ended. Now one whose last turn ended on the agent's answer, with no question in it, is listed for a
  day and then let go by itself, and one a fold is waiting in is let go at once (the fold says so in that session).
  One whose last turn was cut off, whose last prompt got no reply, or whose last words asked you something is listed
  as before. The sweep's last line counts what it let go, and `sweep --json` has `let_go`. And a session that Claude
  Code continued in another (a fork, as when one is sent to the background) is no loose end at all: its thread, and
  its last question, went on there.
- **A note carried over a `/clear` says when the session went on after it.** The note Claude writes as it folds is
  as old as the fold, and the session may work on for hours before its `/clear`. The turns after the fold always
  came over word for word; now the note's heading gives its time and counts them ("3 turns came after it: where
  they differ from the note, they are newer"), so the fresh session doesn't take an old "next" for the current one.
- **`ctxtree keep`: a session past the day Claude Code deletes its log.** Claude Code deletes a session's log 30
  days after it was last written, and its subagents' logs with it; "nothing lost" ended there. `ctxtree keep` puts a
  session's log, its subagents' logs and its big tool outputs into one compressed file of ctxtree's own (7.7 MB in
  1.8 MB for a day's session here), `--all` every session of the folder, `--all --everywhere` every folder's. Once
  its own log is gone, a kept session still opens by its id, and opens the same: `show`, `open`, `search`, `export`,
  `check`, `resume`. `ctxtree keep --list` shows what is kept and whether Claude Code still has each. An unchanged
  session is not written twice; nothing of Claude Code's is touched; only the session's own plain files are ever
  taken out of an archive. Not yet: `search --here` and `recall` don't look in the archive, and nothing keeps
  sessions by itself as their day comes.
- **The files a session's subagents changed are among the files it edited.** The list that a fold, an opening and a
  compaction carry ("Files this session edited ... read them fresh") held only the session's own edits: a
  subagent's are in its own log. They are read from there now, with the time of each edit, and the heading says
  "this session and its subagents". A subagent that no tool call started (a skill run as a fork) is read too, and
  an edit that failed is left out. On the author's machine, in 9 of the 18 recent sessions that used subagents,
  subagents had changed files the session never touched itself: 300 of them.
- **Plainer words, the same ones everywhere.** What ctxtree prints now says one thing one way. Only words changed:
  every command, flag, config key and json key is as it was (`sweep clear`, `sweep mute cooled`, `sweep --yard`,
  `"episodes"`, `"lapses"`).
  - A session whose prompt cache has expired is **cold** (was "cooled", and a "lapse"); one whose cache is live is
    still **warm**. Going back to a cold one is **reopening** it, and its price reads "$4.90 to reopen" (was
    "re-caches"). The status line says "cache cold: $4.90 to reopen".
  - A run of turns on the map is a **stretch of work** (was "episode"); `e3` still opens one. A view's heading reads
    "17 turns in 7 stretches of work".
  - In the sweep, a loose end is **yours** or **the agent's** (was "MINE"), and you **let go** of one (was "cleared",
    and "muted" for a whole kind). `sweep --yard` is headed "every project".
  - Bare `ctxtree` prints a session's **summary** (was its "card").

## 0.2.15 (2026-12-09)

- **Messages typed while Claude works are in the tree, and so are other sessions' messages.** Claude Code keeps a
  message delivered mid-turn outside the conversation's own entries, so ctxtree never saw it: your own words typed
  while Claude was working were missing from the map, from search, and from "your latest words" after a
  compaction or a fold. On the author's machine that was 24 of his messages and 105 from other sessions in two
  weeks. Each now starts a turn. A message from another session starts one too (`who` is `peer`; the map reads
  "from framework: ..."), where it used to be a note on the turn before. What a hook adds for Claude to read is
  kept as a note on its turn, and found by search.
- **Subagents' work is in the tree.** Claude Code keeps each subagent's steps in a log of its own, and the session's
  log holds only the call and the report, so everything a subagent read, ran and found was out of reach. Its calls
  now open under the call that started it (`ctxtree open t21.3.7`, and `t21.3.7.2` for a subagent's own), `search`
  reaches what it wrote and did, `export` holds it, and `check` proves each of its calls opens to exactly what its
  log holds. On the author's machine that is 10,791 tool calls from 180 subagents in two weeks.
- **The export's format is `ctxtree/2`,** because that changes how turns are counted: in a session with such
  messages, the turns after the first of them have new numbers. `ctxtree/1` was 0.2.14 alone. FORMAT.md has the rule.
- **A first step to folding in place of a compaction (off unless you ask).** `ctxtree fold --in-place` prints the
  folded view that can stand in for a compaction's summary: the same session's map and last turns, word for word,
  with how to open the rest. It is for a plugin's compaction hook, prints nothing unless `compact = fold` is in
  `~/.config/ctxtree/config`, and the tree does not take that fold for something you said. The hook itself is not
  in the plugin yet: it is being tried first.
- **A new session hears what's waiting in its project, once a day.** When a project has loose ends that are someone's
  move (a question an agent left you, a cooled session, commits not released, a handoff to read), the first session
  of the day there says how many in one line ("7 loose ends in sawbuck-public are someone's move (1 yours, 6 the
  agent's, on your yes), the oldest from 5 days ago. /ctxtree:sweep clears them in one pass."), and Claude gets the
  list, so "what next?" has an answer. It stays quiet on a day you swept, and for programs' runs. `nudge = off` in
  `~/.config/ctxtree/config` turns it off.
- **The sweep nudges a stalled handoff itself.** When a handoff to another session has stalled and that session is
  running, `/ctxtree:sweep` sends it a message, rather than waiting for you to open it.
- **Other tools can act on the sweep.** Each loose end in `ctxtree sweep --json` names where it comes from: the
  session, the turn an open question was asked in, the handoff and its file. `ctxtree sweep clear <id>` takes a loose
  end's id, which holds between runs where the numbers move, so a dashboard can offer "let it go" as one press.
  `sweep --json` no longer counts as a sweep, so a tool reading it changes nothing you see.
- **`ctxtree report` prices the size you carry.** Every reply reads its whole window again, so a big window costs at
  each one, not only when you come back to it cold. The report now says how big your windows ran, what reading the
  part above 200k tokens again cost, and what folding at 200k would have cost in its place. On the author's week:
  half his replies carried more than 440k tokens; the part above 200k cost about $653 of $2,264, and folding would
  have cost about $46. `--json` gives it under `carry`.
- **`ctxtree report` counts the fill:** how often it spoke, in how many sessions, and how much history it added. It
  says so when the fill is off, or on and silent.

## 0.2.14 (2026-12-08)

- **A fold waits for its own session's `/clear`, overnight too.** It was forgotten after 2 hours, so a fold made
  before bed was gone by morning. Claude Code names the session a `/clear` came from at the top of the new log, so
  the fold now waits for that session's clear, up to a week, and a clear in another session leaves it waiting.
  Until it's picked up, it says so plainly. In the folded session, a message typed instead of `/clear` hears that
  the fold is waiting and what each message re-reads (the first time, and again after time away). A new session in
  the folder hears that a fold is waiting, and Claude is told where it is, so "pick up the fold" works there.
  `ctxtree folds` lists the folds still waiting, and `--json` lets other tools show them (runwatch, a tmux tab);
  `ctxtree status --json` gives a session's own as `"fold"`.

- **`ctxtree export` gives the tree to other tools.** It prints a session as JSON: its episodes, its turns, and in
  each turn the agent's words and tool calls in order, each under the id `ctxtree open` takes, with its line in the
  log. `--full` puts in each tool's output, so nothing is left out. FORMAT.md says how the ids are counted and kept
  stable as a session grows, what each field holds, and how to import ctxtree from Python.
- **`ctxtree show` names the thread a session sits in.** When a session carries on another (picked up with
  `ctxtree resume`, or folded and cleared) or is carried on by one, the folded view says so in one line, oldest
  first, marking this one: "One thread across 4 sessions, oldest first: e956eb01 > 5524df7d > 45d433df (this
  one) > a5456b2d". The opening a resumed or folded session starts from carries the same line.
- **`ctxtree bench` asks your own questions too.** It finds the messages where you asked about earlier work (the
  fill's own cue), and has Claude Sonnet keep the ones that asked for a fact the agent's reply gave, with that
  reply as the known answer. Each is asked again as the session stood when you asked it. They're reported apart
  from the written questions, which are each answerable from one excerpt and tidier than what people ask.
  `ctxtree bench --yours` asks your own questions alone, without writing or asking any others.
- **`ctxtree bench` measures the fold too, and says how sure its numbers are.** Each question is now asked where a
  fold and `/clear` would leave Claude (the fold's inline part, with the fill over the whole session it continues), as
  well as where a compaction would. It reports how much the fill adds in each case, with a standard error, and whether
  that is beyond noise. Claude Sonnet grades the answers, blind and side by side, and 20 of its grades are written to a
  file to check by hand. A session gives 20 questions now, not 10, and each is asked once: another question tells more
  than the same one asked again (`--rounds N` still repeats them). One round of 80 questions on Haiku had varied by
  about 7 from run to run.

## 0.2.13 (2026-12-07)

- **A word when a session is worth folding.** Once a session's window passes 700k tokens, the plugin's prompt hook
  says so once, to you and not to Claude. It gives what each message costs now, since every one re-reads the whole
  window, and what it would cost after `/ctxtree:fold` and `/clear`. On this machine a 952k-token session re-read
  about $0.19 a message, against about $0.01 after a fold. It never speaks in a program's run or on a slash
  command, and `nudge = off` in `~/.config/ctxtree/config` turns it off. A message below the line costs it one
  file-size check.
- **A session folded and cleared carries on the one before it.** After `/ctxtree:fold` and `/clear`, ctxtree reads
  the handover Claude Code keeps at the top of the new session's log, the same way it reads a `ctxtree resume`.
  The fill always searches the session it continues first, even when newer sessions in the folder would have
  pushed it out. The sweep no longer lists a folded or resumed session as a cooled loose end, and no longer lists
  its last question as unanswered: its thread went on in the session that carries it. On this machine, the sweep
  had listed two big sessions (952k and 506k tokens) that had both been folded and carried on.

## 0.2.12 (2026-12-06)

- **The fill shows the right excerpt first more often.** It now orders what it found by BM25: a word the message
  names counts more where it appears often, up to a point, and a long tool output that mentions it once in passing
  counts less than the short reply that answered with it. When the fill speaks is unchanged. With the same
  questions and the same gate, the excerpt that holds the answer was among those shown for 27 of 30 questions on
  `ctxtree bench` (22 before) and 42 of the 50 private questions (31). In answers graded blind, it came out ahead by
  9 of 240 over three rounds, about two standard errors (one round of 80 alone varies by about 7), with as few wrong
  answers. Stemming and phrase matches were tried too and reached no more on real sessions.
- **For contributors, adding an agent:** each agent ctxtree reads is now a `Source` in `ctxtree.py`. It says where
  the agent's logs are, which of them ran in a folder, and how a line of its log reads in Claude Code's shape.
  Claude Code and Codex are the two today. `CONTRIBUTING.md` walks through adding another, along with the tests,
  and how to measure a change to what the fill finds.
- **For contributors, a public test of what the fill reaches:** `tests/project_fixture.py` builds a made-up
  project's long session. It holds 20 facts people ask about later, each beside a look-alike decoy, in about 5,800
  turns and tool calls of routine work that use the same names. `python3 tests/project_fixture.py` shows which of
  its 20 questions the fill reaches. The suite holds the fill to today's 19 (11 before the BM25 order, 8 before
  0.2.11), so a change to the ranking that reaches fewer fails CI, and one that reaches more raises the bar.

## 0.2.11 (2026-12-06)

- **Codex CLI sessions, beside Claude Code's.** A folder's history now includes the Codex sessions that ran in it:
  `search --here`, the fill and the MCP server search both. A question in Claude Code can be answered from a Codex
  session's work. Runs a program started (`codex exec`, like `claude -p`) are found but never used as history. Each
  Codex log's first line is read once and kept. The card, `resume`, `report` and the sweep still keep to Claude
  Code's sessions.
- **`recall`, the fill as a tool:** `ctxtree recall "<question>"` and the MCP server's `recall` give the excerpts a
  question points at, from up to 30 of the folder's sessions in the last 30 days, each naming its session and node.
  It's for agents with no prompt hook (Codex, Cursor, Gemini CLI). Measured on 50 questions after a compaction: with
  one line in the project's AGENTS.md saying when to call it, an agent called it on 47 and answered 27 right, as
  well as the fill put into the prompt (28). Without the line, it called it on 31 and answered 20.
- **`ctxtree init`:** sets ctxtree up for each agent it finds. That's the plugin for Claude Code, the MCP server for
  Codex (`~/.codex/config.toml`) and any other MCP client, and that line for the project's AGENTS.md. It prints what
  to do; `--write` makes the Codex and AGENTS.md changes, once each.
- **`ctxtree bench`: how much the fill helps, on your own sessions.** It writes questions about each session's
  earlier work (Claude Haiku, in its own words, from stretches of the history) and asks them where a compaction
  would leave Claude. Each is answered from the recent turns alone and with the fill, graded blind, and the table is
  printed. It runs through your own claude command and shows what it will send and cost before asking. The questions
  are kept, so a later run compares like with like. `ctxtree bench --reach` checks, free and with no model, how often
  the fill reaches the stretch a question came from: a quick test for a change to how the fill ranks.
- **The fill weighs a word by its share of a big history.** Past 1,500 turns and tool calls, a word counts by how
  much of the history holds it. Before, every word of a big history weighed too little, and the fill went quiet:
  `recall` found nothing across 14,000 nodes. Smaller histories are weighed exactly as before. On the 50 questions:
  26.5 right against 24.5, with the same one wrong answer. The gain was on the biggest history, and the change is
  within the test's noise.

## 0.2.10 (2026-12-05)

- **`ctxtree fold`, and `/ctxtree:fold`:** fold a session before you clear it, so the fresh session after `/clear`
  starts from it with nothing lost. Claude Code can't shrink a running window, so `/clear` is the only fresh start; a
  fold makes it lossless. The new session gets, inline, what the old one stands on (your latest words, Claude's last
  words before them, pins, files edited) and its newest stretches of work, and the whole folded view a read away. Run
  inside a session, it folds that session. A fold is used by one `/clear`, within two hours.
- **What a hook can hold, measured:** 8,927 characters of a hook's context arrived whole; 22,427 were saved to a file
  for Claude to read. The fold keeps its inline part under 9,000.
- **The fold's first real `/clear`, and what it showed:**
  - **The last reply comes over.** When the session went on past your newest words, Claude's last reply rides along
    with what it said before them. It is often the plan for what comes next. In the first real fold, that reply
    ("build it in the new session") was left out.
  - **The whole folded view is written again at the clear,** so it holds the turns after the fold, not only those
    before it.
  - **Your older words over your older one-word replies.** Your three newest messages always come over. Further
    back, a "done" or "go" gives way to a message that says more.
  - **"Changed after this session last edited it" means someone else changed it.** A file the session's own commands
    rewrote (a `git pull`, a checkout, a merge it ran in the background) is no longer flagged. The same goes for the
    block put back after a compaction.
- **The session's own note:** `ctxtree fold --note -` takes a note from the session being folded: now, decisions
  and why, your rules, what's open. After the `/clear` it comes first in what the new session starts with (up to
  3,000 characters, masked). `/ctxtree:fold` now has Claude write it. Measured first: on 30 points in five real
  sessions where the next message was a short "go" or "do all", a model-written note of this kind helped a fresh agent
  do what the full-view agent did (9.75 of 30, against 7.25 without it, over two runs). A note drafted by rules from
  the log didn't help (7.0), so ctxtree doesn't draft one.
- **Commands still running in the background:** what a session started in the background and hasn't heard back
  from is named in what carries over, after a `/clear` or a compaction. Their notices still arrive, in whichever
  session is open then. A notice that lands mid-turn counts as heard, and so does a stopped command.

## 0.2.9 (2026-12-05)

- **The fill leaves programs' runs alone.** A run started by a program (`claude -p`, the SDK) is never given history,
  and its sessions are not searched as earlier work. On the day the fill was turned on, it had added about 4,800
  characters to each of three of runwatch's background runs, mostly excerpts of runwatch's own earlier runs.
- **The sweep doesn't count programs' runs** as questions left hanging or sessions to pick up: no one is there to answer.

## 0.2.8 (2026-12-05)

- **The fill on resume:** a session picked up with `ctxtree resume` always searches the session it came from, not only
  when that one is among the newest few in the folder. On the benchmark, the fill took a resumed session from 2.5 to
  27.5 of 50 questions about the old work (with 5 wrong, against 1 without it: the opening and old excerpts together
  give more to confuse, so open the node an answer rests on).
- **`ctxtree sweep --yard`:** every project with sessions in the last 14 days on one screen, one line each, the
  fullest first: loose ends by whose move, the oldest, and what cooled caches cost there this week. It ends with which
  to sweep first and how. Projects with nothing to sweep fold into one line.
- **Handoffs are matched to a project by session id** where runwatch gives one, so two folders with the same name no
  longer show each other's handoffs.
- **The sweep names a handoff by its first words** (`read "The tmux step is in…"`), so a reply in words can tell
  two handoffs from one sender apart.

## 0.2.7 (2026-12-05)

- **The fill (opt-in):** `ctxtree fill on`, and a message that asks about or refers back to earlier work (a question,
  "before", "last time", "did we", "that bug") gets the history it points at added to it, from what Claude can no
  longer see: the session's turns before its last compaction, and earlier sessions in the folder. At most about 1.5k
  tokens, masked, each excerpt with its node so Claude can open the rest. In a test on 50 questions about older work
  after a compaction: 0 answered right with the recent turns alone, 27 with the fill, 1 wrong, on Claude Haiku and Opus
  5.5 alike. On 569 real messages it would have spoken on 12% of them.
- **`ctxtree fill "<a message>"`** shows what the fill would add to it, and why when it would add nothing.
- **The level and the fill keep each other:** saving one no longer wipes the other from `~/.config/ctxtree/config`.

## 0.2.6 (2026-12-03)

- **`ctxtree sweep`:** a project's loose ends on one screen, to clear in one pass: questions an agent left unanswered
  (a session whose last word is the agent asking you something), big sessions whose cache has cooled with both prices,
  commits since the last version tag, a package with no release path, and handoffs to or from the project (read from
  runwatch, when it is installed). Numbered and grouped by whose move each is: yours, the agent's on your yes, and
  waiting on others. `sweep clear N` marks one done and it stays away until it changes; `sweep mute <kind>` stops showing
  a kind in this project.
- **Replies in words:** each loose end has a short name for what doing it is (`let e956eb01 go`, `release`), and
  the sweep's hint shows a reply in words, so a reply reads on its own: `1 let e956eb01 go, 2 release`.
- **`/ctxtree:sweep`** in the plugin: Claude shows the field, proposes what to clear, takes your one-line answer, does its
  part, tells you yours, and shows the count drop.

## 0.2.5 (2026-12-02)

- **After a compaction, the substance comes back, not only a pointer.** Claude gets one capped block (about 1.5k
  tokens): the user's latest words word for word, what Claude said just before the newest of them (a short "yes all"
  means what it answered), the nodes pinned in the session, and the files the session edited, each marked when it
  changed after the session's edit or is gone. `ctxtree report` showed agents rarely search on their own after a
  compaction; this does not wait for them to.
- **`ctxtree pin <node>`** keeps a node in that block and in every opening; `ctxtree unpin <node>` takes it out.
- **`ctxtree standing`** shows the block as it stands.
- **The opening** carries the pins and the files edited too.

## 0.2.4 (2026-12-02)

- **`ctxtree report` says whether agents look back:** how many times `search`, `open` and `show` ran, in how many
  sessions, how many of the sessions that began from a ctxtree opening looked back at all, and how many compacted
  sessions looked back after the compaction. A command that only mentions them (in a commit message, a heredoc or a
  quoted string) is not counted.

## 0.2.3 (2026-12-02)

Views mask more kinds of secrets.

- **More services, by the shape of their tokens:** Doppler, Tailscale, Vercel, GitLab, Hugging Face, SendGrid, and
  GitHub's server tokens.
- **Values by where they stand, whatever their shape:** after `Bearer`, a password inside an address
  (`postgres://user:...@host`), `api_key=...`, and `"password": "..."` in JSON.
- **The titles file is written for its owner only.** It says what each stretch of work was about.

`ctxtree open` still gives the exact text, as before.

## 0.2.2 (2026-12-02)

Nothing changes in what ctxtree does. This version is about how ctxtree reaches you.

- **Published from GitHub, with no stored token.** A version tag starts a workflow that both registries trust by its
  identity (trusted publishing).
- **Signed.** The npm package carries a provenance statement, and the PyPI files carry attestations, each tying the
  package to the commit and workflow that built it.
- **A person approves each npm version.** The workflow can only stage a version on npm; it is published after the
  owner approves it there.
- **The tests pass however they are started**, `npx` included.

## 0.2.1 (2026-12-01)

ctxtree works on Windows, and CI requires it.

- Logs are read as UTF-8 everywhere, so Windows no longer decodes them in its own encoding.
- Printing a character the console can't show no longer stops ctxtree.
- `resume` starts Claude Code as a child process on Windows, which has no way to hand over directly.
- It looks for `python` or `py` where there is no `python3`, in its hints and in the plugin's launcher.

## 0.2.0 (2026-12-01)

- **The card leads with the cheaper way back**, with the one command for it. `ctxtree <id>` shows any session's card.
- **`ctxtree report`:** how often you went back to a session after its cache had cooled, and what that cost.
- **After a compaction,** Claude is told the dropped turns still open word for word.
- **After `/clear` on a big session,** the fresh session gets the old one's folded map.
- **`ctxtree statusline`:** minutes left on the cache, then both prices.
- **`ctxtree mcp`:** search, open, show and report as an MCP server.
- **`ctxtree titles`:** a few words for each stretch of work, from Claude Haiku. Opt-in, and the only command that
  sends anything anywhere.
- **Codex CLI sessions,** by id.
- **Keys and tokens are masked** in printed views.
- **`resume --upto t21`** starts again from before turn 21.

## 0.1.0 (2026-12-01)

The first release, on PyPI and npm.
