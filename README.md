# ctxtree

Pick up a Claude Code session from a folded, lossless view of its history, instead of paying to take its whole window
in again.

```sh
npx ctxtree report     # nothing to install: what your cold sessions and your big windows cost you last week
```

It reads Claude Code's logs on your own machine and sends nothing anywhere. It reads Codex CLI sessions too, and
any agent reaches the history through `recall` over MCP ([Other agents](#other-agents)). In a small blind test,
an agent found old facts as well after a fold as after Claude Code's own compaction, with 97 of 100 right each.
[Does it work?](#does-it-work) has the numbers, and corrects an earlier claim.

**Why going back costs so much.** Claude Code's prompt cache lasts an hour on a Claude subscription (five minutes on an
API key). Come back to a long session after that, and its whole window is processed again: often hundreds of thousands
of tokens. Most of that window is tool output from long ago; the conversation itself is a small part of it.

**What ctxtree does about it.** It reads the session's log and folds it into a tree: stretches of work, the turns in
them, and one line for each tool call. A new session starts from a short opening message (a map of the work, what you
typed along the way, and the current task word for word) and opens the rest when it needs to. Nothing is summarized
away: every part opens back to the exact text in the log.

## Install

```sh
pipx install ctxtree       # recommended
npx ctxtree                # nothing to install; needs Node, and Python 3.8 or newer (on Windows, use pipx)
```

If you use uv, `uvx ctxtree` runs it without installing it. In Claude Code 2.1.275 or newer, the plugin adds the history skill, `/ctxtree:where` and two hooks (when a session starts, and when a turn ends), and
brings its own copy of ctxtree for Claude:

```
/plugin install ctxtree --marketplace ctxtree/ctxtree
```

No pipx yet? `brew install pipx` on a Mac, `sudo apt install pipx` on Ubuntu or Debian, then `pipx ensurepath`. A plain
`pip install ctxtree` works inside a virtual environment; many systems (Ubuntu 24.04, Homebrew's Python) block it
outside one. Step by step, with pictures: https://ctxtree.com/install/

## Use

In a project folder, type `ctxtree`. It says what your last Claude Code session there was doing, and which way back is
cheaper right now, at list price:

```
api: your last session here (3f9a1c02) was active Nov 30 14:02, 3 hours ago.
The task: "move the billing webhooks to the new queue"

Cheaper now: start fresh from the folded view: about 52k tokens, about $0.42 at list price, with every word still reachable.
  ctxtree resume
Going back instead reopens its whole window cold: 612k tokens, about $4.90 at list price.

  ctxtree show   read the folded view yourself
  ctxtree level   see or change how much it holds (now auto)
```

`ctxtree resume` starts Claude Code there, told to read the folded view first (`--upto t21` starts again from before
turn 21). Every command works on the newest session in the folder you're in, unless you give a session id (or its
first 6 characters); `ctxtree <id>` shows that session's summary. Run inside a Claude Code session (by Claude, or
with `!`), a command that shows or changes a session works on that very session, and says beside its output which
one it took; `--previous` gives the newest other one, which is also what `ctxtree` alone and `resume` are about
there. To see what reopening cold sessions cost you lately, what the
size of your windows costs at every reply, and whether your agents look back at earlier work at all:

```
ctxtree report
```

After a compaction, Claude sees a summary and its recent turns. The history is still there, a question away, for you
and for Claude: what this folder's sessions say about it, from before the compaction and from earlier sessions, in
about 1.5k tokens at most, each excerpt naming the node that opens to the exact words:

```
ctxtree recall "what did we decide about the cache?"
```

Claude runs it, and `search` and `open`, when a question turns on earlier work: the plugin's history skill tells it
how. ctxtree adds nothing to your messages, and nothing of it runs as you send one. (Until 0.3.0 an opt-in switch,
the fill, searched as each message was sent and added what it found. It is gone, and the hook it ran from with it.)
In a test on 50 questions about older work, asked after a compaction, Claude answered none right from what it could
still see, and 27 with the excerpts this search found put in front of it, with one wrong answer.
[Other agents](#other-agents) has what agents did when they called `recall` themselves.

When a session has grown so large that every turn is costly, fold it before you clear it:

```
ctxtree fold     # or /ctxtree:fold in the session; then /clear
```

The fresh session starts with the old one's own note (with `/ctxtree:fold`, Claude writes it: now, decisions and why,
your rules, what's open), what the old one stands on (your latest words, Claude's last words before and after them,
commands still running, pins, files edited) and its newest stretches of work, and the whole folded view a read away.
Nothing is lost: every turn of the old one still opens word for word. The fold waits for `/clear` in that very
session, overnight too (up to a week). Until it's picked up, the folded session says so when you go on in it (as
the turn ends, and when you resume it),
and a new session in the folder says a fold is waiting, so you can tell Claude to pick it up there.
Each session has its own fold: two sessions in one folder can both be folded, and each waits for its own `/clear`.
Which session a `/clear` cleared is told from the Claude Code process that ran it. Where that can't be told (the
process has run no hook of ctxtree's before), the fold made in that same process is the clear's: a fold names the
Claude Code it was made in. Failing that too (a fold made from a terminal, outside any session), one made in the
last two hours is taken for that clear's, and an older one is kept waiting: the fresh session says where it is, and
"pick up the fold" has Claude read it. A fold that another Claude Code made is never taken by this one's `/clear`.
When a fold is taken, a receipt is kept (which session, into which, when, and how the clear was known to be its
own), in `clears.jsonl` in ctxtree's state folder.
And a `/clear` with no fold still leaves a trail: the fresh session is told which session came before it and how to
open it (for a big one just cleared, its folded map), a few lines for Claude and nothing on your screen, so "carry
on with that" always has somewhere to look.
`ctxtree folds` lists the folds still waiting on this machine (`--json` for other tools to show, as `status --json`
does for one session under "fold"). Both say for each whether you typed into the session after it folded, a message
or a command that began a turn (`went_on`: true when the work has moved past the fold, so a tool should not offer to
clear it unasked; `null` when ctxtree can't tell, which is not a no) and the process it was made in (`pid`).
A session that then folds in place (a compaction that leaves the fold, below) has carried itself over: its fold
stops waiting and is no longer said or listed, though a `/clear` there still brings it over, note and all.
Once a session's window passes 700k tokens, the
plugin says so once, as a turn ends, with what each message costs now and after a fold (`nudge = off` in
`~/.config/ctxtree/config` turns that off).

## Other agents

ctxtree reads Codex CLI sessions too, and a folder's history includes both: a question in one agent can be answered
from the other's work. Any agent (Codex, Cursor, Gemini CLI) reaches the history through `recall`, as an MCP tool
or a command:

```
ctxtree init               # what to set up for each agent here; --write makes the Codex and AGENTS.md changes
ctxtree recall "why did we drop the retry queue?"
```

Read the agent name and UTC turn start beside each recall excerpt. A highly relevant answer may have
been corrected later. Use the session ID and node with the MCP `open` tool to check the original words.
When two sessions share an eight-character prefix, the results use a longer ID where needed.
Run the query again if a saved short ID becomes ambiguous.

Recall considers the newest 30 eligible sessions in the project over the last 30 days. It excludes
program runs and Codex subagents, which may inherit an entire conversation. A fork you start yourself
still counts. To find a worker’s output, use MCP `search` with the original project folder and a distinctive
phrase, then `open` the matching session and node. Search includes workers and program runs within the
newest 15 sessions. Both tools tell you when they hit the session limit.

`ctxtree init --write` adds ctxtree's MCP server to Codex's config and one line to the project's AGENTS.md saying
when to call `recall`. That line is what makes it work. In a test on 50 questions after a compaction, agents with
the line called `recall` on 47 and answered 27 right, as well as with the same excerpts put into the prompt for them
(28). Without the line, they called it on 31 and answered 20.

To gather what's lying around in this project and clear it in one pass:

```
ctxtree sweep
```

It finds questions an agent left unanswered, big sessions gone cold, commits that ship something and aren't released,
a package with no release path, and handoffs to or from this project (when a session watcher is installed), numbered and grouped by whose each is: yours,
the agent's on your yes, or waiting on others. With the plugin, `/ctxtree:sweep` has Claude walk it with you: it
proposes what to do, you answer in one line (`all`, `1 3`, `skip`), it does its part and tells you yours.
`ctxtree sweep clear 2 3` lets loose ends 2 and 3 go; they stay away until they change. `ctxtree sweep mute cooled`
lets a whole kind go in this project (cold sessions, there).
Handoffs to one session that wait on one thing (a `waits:` line in their header) are one loose end, and one that
waits on you is listed as yours, with what to open.
A cold session is a loose end while something hangs in it: its last turn was cut off, a prompt got no reply, or the
agent's last words asked you something. One that ended on the agent's answer is listed for a day, while picking it up
folded is worth saying, and is then let go by itself; one a fold is waiting in is let go at once.
That holds only for a session that left nothing open. Before a cold session is listed or let go, the sweep reads
what it left: uncommitted files in a working tree it edited in or made (in a checkout others share, only the files it
edited itself), a branch of its own with commits main doesn't hold in any repository it worked in, a pull request it
opened whose merge main doesn't hold, a handoff it ran or one addressed to it that is still open, and a last reply
that says something is left. Its
line names each ("left open: 1 uncommitted file (987 lines) in …") and offers handing them off in place of letting it
go; one that left nothing says "nothing left open". A session with anything left open is never let go by itself,
whatever its age, and one you let go comes back only if it shows something it didn't show then. All of it is read on
your machine, from the session's log and from git as your checkout last fetched it: nothing is asked of GitHub, so
a pull request merged there reads as merged once you fetch. Where something can't be read (git doesn't answer, or
a session watcher doesn't), the line says what, and the session isn't let go by itself either.
One kind of session goes although its last reply says something is left: a conversation runwatch's queue started for a
handoff, once it has closed that handoff, where you typed nothing and nothing else is open. The queue has it write what
is left as a new handoff. The sweep counts these in its last lines, and `ctxtree resume` still opens each one.
A session too small to matter for its size is listed only when you typed in it, it has ended, and it left something
open that no open pull request or handoff carries. Its line starts with your last words there, says how to reopen it,
and comes before the big cold ones.
A commit your changelog says no reader needs doesn't ask for a release. In a project with a `release.json`, name its
pull request in a hidden comment, `<!-- covers: #12 -->`, under the Unreleased heading of the file `notes` names there.
`ctxtree sweep --yard` shows every project with recent sessions on one screen, the fullest first.
`ctxtree sweep --due` says which of them need a sweep, and which can have one now. A sweep is due when a project has
a loose end you or the agent can move that no sweep there has shown yet, or a handoff to another session that has
waited over two days. What a sweep showed and you left comes back after three days. A project whose loose ends all
wait on other sessions isn't due. A sweep waits while another session works in that folder, so it can't cross that
session's moves. Scratch folders, tools' cache folders and folders in ctxtree's own state folder aren't projects.
With the plugin, a new session hears how many of the project's loose ends can be done now (yours, or the agent's on
your yes), and which other projects have a sweep due. It hears it again a day later, or at once when one is new
since it was said or swept, and not on a day you swept. Claude gets the list, so "what next?" has an answer.
`nudge = off` turns it off, along with the word about folding a big window. A stalled handoff gets a message to its
running session unless it names a wait or Runwatch shows a session has claimed it. Claimed handoffs stay on the list.
In a group, `ctxtree sweep --json` lists their handoff IDs under `claimed`.

The rest, mostly for the agent (inside a session, each means that session; another is named by its id):

```sh
ctxtree search 'webhook'     # where a word or regex appears, in what was said and in tool output
ctxtree open t21.3           # e3 a stretch of work, t21 a turn, t21.3 one tool call with its full input and output
ctxtree open t21.3.7         # a tool call made by the subagent that t21.3 started: its work opens the same way
ctxtree open typed           # everything you typed, word for word (typed.2 is its next page)
ctxtree open t21 --find 'retry'  # only each match in it, with 200 characters around it (--around) and its node
ctxtree search --here 'queue'  # every session in this folder from the last 30 days
ctxtree pin t21               # keep a node in view: put back after every compaction, carried in every opening
ctxtree aside t21 "..."       # set a wrong turn aside, with what is right instead (see below)
ctxtree erase t21 "..." --yes # take its words out of the log for good: a pasted secret, private data (see below)
ctxtree erase --text          # take one exact text (a key) out of every session, wherever it spread (see below)
ctxtree standing             # what a compaction leaves in view: your latest words, the pins, the files edited
ctxtree status --json        # warm or cold, and what each way back costs, read fast from the end of each log
ctxtree health               # is ctxtree hooked up in each session Claude Code runs here now, and what to type if not
ctxtree export              # the session's tree as JSON under its node ids, to build on (--full: tool output too)
ctxtree check --all          # prove nothing is lost: every tool call and result opens to exactly what the log holds, subagents' too
ctxtree mend <id>            # a session folded before 0.3.12: put its log right so `claude --resume` brings back the fold (--undo puts each byte back)
ctxtree keep --all           # keep this folder's sessions past the day Claude Code deletes their logs: they still open by id
ctxtree warm                 # keep-warm's status, which starts nothing: the automatic window, the keepers running now, and the last 7 days' pings, hits, misses and cost (`warm <id>`: one session's; --json for JSON)
ctxtree warm --hours 3       # keep this session's cache warm while it sits idle, 3 hours after its last reply (a throwaway copy reads it each 55 minutes of quiet); the plugin does 2 after every turn, `warm --auto <hours|off>` changes that, and up to 12 while a turn waits at a permission prompt
ctxtree statusline           # for Claude Code's status line: minutes left on the cache, then both prices
ctxtree mcp                  # recall, search, open, show and report as an MCP server, for any MCP client
ctxtree titles               # name each stretch of work in a few words (opt-in: asks Claude Haiku, or a model on your Ollama, see below)
ctxtree titles --all --model ollama:qwen3:8b   # name the finished stretches of every session of the last day, locally
```

To build on ctxtree, see [FORMAT.md](https://github.com/ctxtree/ctxtree/blob/main/FORMAT.md): how the node ids are
counted and kept stable, the fields `export` gives, and how to import it from Python.

With the Claude Code plugin, it also works without a command: after a compaction Claude is told the dropped turns still
open word for word, and after `/clear` on a big session the fresh one is pointed at the folded map of the one you
cleared. Codex CLI sessions work too: give ctxtree a Codex session's id.

**A compaction can leave the fold, not a summary.** It's off unless you ask:

```sh
ctxtree compact fold         # ctxtree compact summary turns it off; ctxtree compact says which it is
```

Then, when Claude Code compacts a session (by itself at its limit, or when you type `/compact`), the plugin answers
with that same session's folded view: the map, what you typed earlier on, its last turns word for word, and after it
the newest messages exactly as they were, tool results and all (up to 20k tokens of them, and never more than a
quarter of what is being compacted; `kept = 30k` in `~/.config/ctxtree/config` changes that). No model is called. The
session and its log stay the ones they were, so there is no `/clear` and no new session, and every folded turn still
opens.

**And a session can fold by itself as it grows.** On current models with a 1M window, Claude Code compacts near 400k
tokens unless you set another size (`/autocompact`), and every reply until then reads the whole window again:

```sh
ctxtree compact fold --at 200k     # --at off: only when a compaction comes
```

When a turn ends with the window past that size, the plugin asks Claude Code to compact and answers with the fold.
It does this only in a session where it can fold, so a session that couldn't is never compacted for it, and when
Claude Code itself compacts is left as it is. In a trial the window went from 73k tokens to its fold and its last
reply in 56 ms. It works in a session with a person at the prompt (a `claude -p` run can't compact from a plugin),
at a turn's end, so one very long turn can still pass the size. If a fold can't bring a session under the size, it
doesn't fold at every turn: it folds again once the session has grown a quarter of the size past what the fold left
(20k tokens at least).

**It also folds a session whose cache has lapsed.** Claude's prompt cache lasts an hour on a Claude plan (five minutes
on an API key). The first request after that writes the whole window to the cache again, at the price of writing, so a
fold just before it costs nothing more and leaves much less to write. With a size set, the plugin waits until a
session's cache has ended and a minute more, then folds it if it holds at least half the size (100k for 200k) and has
grown 20k tokens since its last fold. A session you resume cold is folded the same way, a few seconds after it starts.
It folds only when the last turn ended on Claude's answer, so never in the middle of work, and never a session folded
since its last request. On screen it is the fold's line and a `/compact` that nobody typed, with ctxtree's words after
it saying why: that is how the plugin asks. Replayed over 14 days of the author's own sessions, this came to 10.7%
less than folding at 200k at a turn's end alone. It runs on a timer in the plugin, not on a hook: nothing runs as you
send a message.

The size is read as each turn ends, so setting it, changing it or turning it off reaches a session that is already
running, and one a `/clear` started. Before 0.2.19 it was read once, when Claude Code started, and a Claude Code runs
for days: on the author's machine the size had been set for a day and none of seven running sessions, each over
200k, had folded. A Claude Code that began before 0.2.19 still holds that older module: restart it once (`/exit`,
then `ctxtree resume`).

What you see in a terminal at a fold, of either kind: "Conversation compacted", then one line saying what was folded
("17 turns in 7 stretches of work, about 8k tokens"), then the last messages. The fold itself, hundreds of lines for a long
session, is what Claude reads, and ctrl+o shows it whole. The desktop app and the editor extensions draw it as they
draw any message.

It was tried on one task that automatic compactions interrupted twice (Claude Haiku reading six files in turn, then
asked for a fact from each), three runs each way. With the fold, all three finished with every fact right, in 25 to 27
seconds: each compaction took about 55 ms, and Claude got the facts it no longer held with one `ctxtree search`. With
Claude Code's own summary, all three were right too, in 32 to 38 seconds: each compaction took 7 to 9 seconds. That
is one small task, so it shows that work carries on across a fold, and little more. It needs a Claude Code that runs
plugins' hooks modules: it worked on 2.1.327, 2.1.333 and 2.1.340, and 2.1.310 and older skip it and compact as they
always did. `ctxtree status --json` says `"compact": "fold"` for a session it holds in, and for one it doesn't,
`"compact_why"` says what is in the way: `config-off` (not turned on), `not-ready` (the hooks module has not said it
is loaded there), or `hooks-stale`.

**A Claude Code runs the hooks it last loaded.** It reads a plugin's hooks as it starts, and can run for days. One
that read them before ctxtree's last changed has no fold in place (or an older one), and its `/clear` may not know
which session it cleared. ctxtree says so when a session is resumed, cleared or compacted in such a Claude Code, at
most once in six hours, with what to type: `/reload-plugins`. That loads today's hooks into the same Claude Code and
keeps the session (tried on 2.1.357, where a command running in the background ran on too). If it doesn't load them:
`/exit`, then `claude --resume <id>`, unless a fold there left links a resume can't follow (`status --json` says
`"resumes": false`): a resume of it wouldn't come back as it was, so ctxtree says `ctxtree resume <id>` in its
place, a fresh start from its folded view, and the card does too. `ctxtree status` says it too. It knows by when the
Claude Code last loaded its plugins and when the text of the plugin's `hooks.json` or `register.ts` last changed on
this machine. It loads them as it starts (when its process began, or later by Claude Code's own record, if it was
restarted in place), and at a `/reload-plugins`, which leaves a row in the session's log: ctxtree reads that, and
keeps it past a `/clear`. On Windows ctxtree can't read when a process began, and says nothing.

**Is it hooked up?** `ctxtree health` answers for every session a Claude Code runs on the machine now, or for the
ones you name: which process runs it and when that began, whether it runs today's hooks, when the start hook, the
turn-end hook and the hooks module were last seen there, which ctxtree they call, and what a compaction does there.
Under each session that has something wrong it says what, and what to type. It exits 1 if any has.

```
a85ddcb6  ctxtree           ok      folds in place past 200k
          pid 4140201, began Dec 12 20:49, Claude Code 2.1.340  ·  hooks current  ·  start hook 2 hours ago, turn-end hook just now, module just now  ·  ctxtree 0.3.2
e0301eb9  billing           NOT OK  a compaction summarizes (hooks-stale)
          pid 5865, began Dec 05 06:49, Claude Code 2.1.337  ·  hooks stale  ·  start hook not seen, turn-end hook not seen, module not seen  ·  ctxtree ?
          its Claude Code began before ctxtree's hooks last changed (Dec 12 20:27) and runs the ones it read then: type `/reload-plugins`, which keeps the session (if that doesn't load them: /exit, then `claude --resume e0301eb9-…`)
```

`--json` gives the same as one row a session, for a check or another tool to read in place of ctxtree's state
files: `"ok"`, and `"problems"`, each one of
- `hooks-stale`: its Claude Code read its hooks before they last changed. `/reload-plugins` there.
- `update-waiting`: a newer ctxtree is on the machine and not switched on. `"update"` holds what to type
  (`claude plugin update ctxtree@ctxtree`); then `/reload-plugins` in each session.
- `old-version`: its Claude Code loaded the plugin before it was last updated, and runs the version before.
  `/reload-plugins` there.
- `no-module`: a turn ended there and the hooks module has never spoken in that Claude Code, which runs today's
  hooks: it doesn't run plugins' hooks modules, so a compaction there summarizes.
- `not-running`: you named a session that no Claude Code is known to run.

`compact = fold` not being set is not a problem, it's a choice: `"compact_why"` says `config-off`. The sessions
come from Claude Code's own list of the ones it runs (`~/.claude/sessions`, as 2.1.337 to 2.1.340 keep it), so one
whose Claude Code has never run a hook of ctxtree's is listed too; where that list is missing, from what ctxtree's
hooks noted. `ctxtree health <session> --pid <pid>` takes the process from you, if you know it better. When the
hooks ran and which ctxtree they called is noted from 0.3.2 on: under an older one they read "not seen" and "?",
and the ctxtree they call reads "?" after a `/reload-plugins` until one of them has run.

**A marketplace install that sits on an old version says so.** Claude Code downloads a plugin's new version and
leaves the old one switched on, and a Claude Code that is running keeps the version it loaded. So a machine can sit
on an old ctxtree with nothing to show it (one of the author's ran 0.2.9 for a week, with no fold in place). At a
session's start, when a newer ctxtree is on the machine and not switched on, ctxtree says so with what to type, at
most once a day for the machine: `claude plugin update ctxtree@ctxtree`, then `/reload-plugins` in each session. And
when a session is resumed, cleared or compacted in a Claude Code that loaded the one before, it says to reload it,
at most once in six hours. A checkout linked in as the plugin is not an install, and hears neither.

**Keep a session past the day Claude Code deletes it.** Claude Code deletes a session's log 30 days after it was last
written (`cleanupPeriodDays` in its settings), and its subagents' logs with it. `ctxtree keep` puts the newest session
here, with its subagents' logs and the tool outputs too big for the log, into one compressed file of ctxtree's own
(about a quarter of the size). `ctxtree keep --all` does every session of this folder, and `--all --everywhere` every
folder's. Once its own log is gone, a kept session still opens by its id: `show`, `open`, `search`, `export`, `check`
and `resume` all work on it. `ctxtree keep --list` shows what is kept, and nothing of Claude Code's is touched. One
limit: `search --here` and `recall` look through a folder's own logs, not the archive.

**How much the opening holds** works like Claude Code's effort setting. `auto`, the default, holds the current task
word for word and a map of the rest, about 8k to 24k tokens, and what you typed along the way, up to 8k more. `low`,
`medium`, `high`, `xhigh` and `max` hold about 2k, 8k, 24k, 64k tokens, or every turn; a size such as `30k` works too. `ctxtree level` shows what each would hold for
the session here; `ctxtree level high` saves one.

## Does it work?

Five real sessions were played through again on copies, compacted each time about 200k tokens had built up: 59 times by
Claude Code, and 59 times by ctxtree's fold at the same points. Both sides were then asked the same 50 questions about
earlier work, twice, with the same model and the same tools, and the answers were graded blind.

| | ctxtree's fold | Claude Code's own compaction |
| --- | --- | --- |
| Right answers | 97 of 100 | 97 of 100 |
| Time for one compaction, median | 0.2 seconds | 56 seconds |
| Model calls to compact | none | one each time |

So a fold doesn't make Claude better at finding old facts. It does as well, without the wait or the model call. It's a
small test, and it says nothing about carrying on the work.
[How it was measured](https://github.com/ctxtree/ctxtree/blob/main/docs/recall-test.md) has the rest.

**A correction (January 2027).** This page used to say that an agent got 49 of 50 questions right from the folded view and
32 of 50 from resuming the old session, at about a fifth of the cost. That comparison wasn't fair: the folded side could
search, but the resumed sessions had been given no tools, and the page didn't say so. With the same tools, they tie.

### A wrong turn is set aside, not pruned

Sometimes a turn goes the wrong way: the agent takes a word of yours to mean something else, researches that, and
answers a question you did not ask. Nothing in a log says so, and a folded view would carry that work forward like
any other. Deleting it would break the promise that nothing is lost, and Claude Code's log is not ctxtree's to
change. So you set it aside, with what is right in its place:

```sh
ctxtree aside t21 "lockdown meant our own pause on releases until 3pm, not a GitHub change"
ctxtree aside t21-t23 "..."   # a run of turns; e3 for a whole stretch of work
ctxtree aside                 # what is set aside in this session
ctxtree aside --back t21      # carry it as it was again
```

From then on the map says the turn is set aside, the folded view and the block put back after a compaction give
your words where the turn was, `recall` gives them to a question that points there (and none of what
the turn ran), and `search` marks every hit inside it. `ctxtree open t21` still has every word. It is kept by where
the turn is in the log, so it holds when turns are counted differently later.

### And when the words themselves must go: erase

Setting a turn aside keeps every word on disk. For a pasted secret or private data that is the wrong outcome, so
there is a second act, which cannot be undone:

```sh
ctxtree erase t21 "a password pasted by mistake"         # says what it would do, and changes nothing
ctxtree erase t21 "a password pasted by mistake" --yes   # does it
```

It takes the turn's words out of the log itself. Each row that holds them is rewritten where it is, as long as it
was, with its skeleton kept: its ids, its times and sizes, the tool a call used, that a commit was made. So every
line number and node holds, the turns around it are untouched byte for byte, and a session still appending to the
log is not disturbed. Only the turn's words go: what Claude Code writes into a turn about itself (its tools, its
instructions, the machine, the system prompt in its record of a request) is left as it is. If the tree would come
out another shape without the words, nothing is written. With the rows go the copies ctxtree can reach:

- the log's other rows about the conversation: the last prompt, queued messages, the record of each request's
  messages;
- the turn's subagents' logs, and the files that hold tool output too big for a row;
- what came back from the turn after it ended: a subagent's hand-back, the notice that a subagent or a background
  command of the turn's ended, and the file that command printed to. These land in later turns, which are named;
- Claude Code's prompt history for that prompt, and what was pasted with it;
- ctxtree's own index, titles, archive and opening (and what a version before 0.3.0 kept of the session: the
  fill's index and the bench's questions);
- the record of the session kept by a session watcher, where one is installed (runwatch, optional, keeps each
  turn's last reply). `erase` asks it to forget the session, and says so
  when it could not.

The session can still be resumed afterwards. Tried on Claude Code 2.1.340, on an interactive session with markers
typed, pasted, printed by a command and handed to a subagent, erased both after the session was closed and while it
was still open. Every line of the log stayed as long as it was. Of every file on the machine, a marker was left
only in the one later turn the erase named (the agent's reply to the subagent's report); the session watcher's record of the
session, which had held all four, was clear. The resumed session went on, still knowing what Claude Code had told
it when it began. That trial found what 0.2.17 got wrong (see the changelog).

What it does not reach, and says so each time: what a running session still holds in its window (set the turn aside
too, so a fold drops it), summaries and titles written from the words, other sessions' logs, files the turn wrote,
and what another tool recorded of the session (a hook that keeps what was said). Other turns of the same session
that repeat a line or a key-like token of it are named, each its own to erase. A turn's newest rows are not erased
while the session is still writing them.

**When a secret has spread: one exact text, out of every session.** A key pasted in one turn rarely stays there. A
command prints it again, a subagent is handed it, another session reads the file it sits in. Erasing each of those
turns would take all their other words too. So there is a second way to erase, by the text itself:

```sh
ctxtree erase --text                      # asks for the text at a prompt that does not show it
some-command | ctxtree erase --text       # or takes it on a pipe: says where it is, and changes nothing
some-command | ctxtree erase --text --yes # does it
```

The text is never given on the command line: the shell's history would keep it, other programs could read it while
the command runs, and a session's log would hold it. It must be at least 8 characters. At the prompt, ctxtree says
where the text is (each session, its folder and its turns) and asks you to type `erase` before it writes anything.
Then `[erased]` stands wherever the text stood, and every other word is as it was:

- in every session's log, in every folder: each row that holds it is rewritten where it lies, as long as it was, so
  line numbers and nodes hold and a session still writing to its log is not disturbed. Claude Code's own notes in
  the log lose the text too (a project's instructions, if the key sat in them). A thinking block that held it
  becomes `[erased]` whole, since a thinking block can't be changed in part. A log that would read as other turns
  or tool calls without the text is left, and named;
- in the subagents' logs, the files of tool output beside a log, the prompt history, what was pasted with a prompt,
  and Claude Code's notes on a project: each copy is overwritten where it stands;
- in ctxtree's own files: its openings, notes and titles lose it, its archives of kept sessions are packed again
  without it, and its index of a session is made again from the log;
- in an installed session watcher's record of each session that held it, which `erase` asks to forget.

Other files that hold the text are named and never changed: the rest of `~/.claude` (file backups, shell snapshots,
your settings), another agent's sessions, a session watcher's files, the output of background commands, the shells'
histories. They are another tool's or your own. A folder there with more than 20,000 files is read only that far,
and named. A row that holds the text in a field that names the row (its folder, its branch) keeps it, and is
counted.

Three limits, said each time. Only exact copies are found: not the text encoded, cut short, or reworded. A session
that is open still holds the text in its window and can write it again, so clear or quit it and run the command once
more. And erasing a key does not make it safe: every request that held it sent it to the model's provider, so
change it where it was issued.

Only you know a turn was wrong, so only your word sets one aside: say so and Claude runs the command (the plugin's
skills tell it how). A session already running still holds the turn in its window, since that is Claude Code's to
change. It leaves there at the next fold: a fold in place (`ctxtree compact fold`) never leaves a turn set aside
whole, and a fold and `/clear` starts from the correction.

## What it touches

- **It reads** Claude Code's session logs in `~/.claude/projects` (and Codex's in `~/.codex/sessions`, when you name
  one) and prints. One command changes a log, and only on your word (`--yes`, or `erase` typed at its own prompt):
  `ctxtree erase`. By turn, it takes a turn's words out of the log, its subagents' logs and Claude Code's prompt
  history; by text (`--text`), it takes one text out of every session's log and the files Claude Code keeps beside
  them (above). It sends nothing anywhere, except `ctxtree titles`, which you run yourself: it sends each stretch of
  work's opening words and a few tool calls, masked, to Claude Haiku through your own `claude` command. With
  `--model ollama:<name>` (or `titles = ollama:<name>` in ctxtree's config), it sends them to that model on the Ollama
  server `OLLAMA_HOST` names, this machine's by default, and nothing goes to Claude. `titles --all` names every recent
  session's finished stretches, so it runs only with such a model: it spends no tokens. A fold's map shows a
  stretch's title beside its opening words once there is one.
- **It writes** a few small things:
  - the level and the switches you save (folding compactions, the fold tip), in `~/.config/ctxtree/config`
  - the opening message for `resume` and `/clear`, and the turns you set aside with your words about them, in
    `~/.local/state/ctxtree/`, readable by you only
  - the sessions you keep (`ctxtree keep`), in `~/.local/share/ctxtree/kept/`, readable by you only. An archive holds
    the log itself, so nothing in it is masked. One you open is taken out into `~/.cache/ctxtree/kept/`
  - the sizes of fresh starts, titles if you ask for them, and an index of the history it searches (made when
    `recall` first reads a session), in `~/.cache/ctxtree/`, readable by you only
- **It masks** anything shaped like a key or token in the views it prints or writes; `open` still gives the exact text.
- **It never touches a message you send.** No hook runs as you send a message: ctxtree sees none on its way to
  Claude, and adds nothing to one. The plugin's two hooks run when a session starts and when a turn ends. What you
  typed is in the session's log with the rest of the conversation, and ctxtree reads that log, on your machine, at
  those two moments and when you or Claude ask it to (a fold, a search, `recall`). With a size to fold at set, it
  also reads the end of the log once a session's cache has lapsed, on a timer, to see whether to fold it.
- **Limits:** it knows Claude Code's and Codex CLI's log formats. Prices are list prices for current Claude models.

## License

Apache-2.0
