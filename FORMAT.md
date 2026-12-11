# The ctxtree format

ctxtree reads an agent's session log (Claude Code's, or Codex CLI's) as a tree: stretches of work, the turns in them,
and the tool calls in each turn. Each node has a short id: `e3`, `t12`, `t12.3`. This page says how those ids are
counted, and what `ctxtree export` gives a tool that wants to build on them. The format is `ctxtree/2`.

Everything here is read from the log on your own machine. ctxtree has no service, and an export goes only where you
send it.

## Node ids

| id | what it is |
|---|---|
| `t12` | The 12th turn in the session. |
| `t12.3` | The 3rd tool call in turn 12. |
| `t12.3.7` | The 7th tool call made by the subagent that call `t12.3` started. |
| `e3` | The 3rd episode, a stretch of work: one or more turns in a row. |

**Turns.** A turn starts at each message that sets the agent working:
- one you type (`who` is `you`), whether the agent was idle or working when you sent it,
- a message from another session, or a subagent's report (`peer`), likewise at either time,
- the notice that a background job has finished, when it arrives between turns (`task`),
- a slash command (`command`),
- a message from a program, such as `claude -p` or the SDK (`sdk`).

A session that opens with the agent speaking starts with turn `t1`, whose `who` is `start`. Claude Code keeps a
message delivered while the agent works as an attachment (`queued_command`), not as a user entry. It starts a turn
at the line where it was delivered, and what the agent does next belongs to that turn. A message the log holds
both ways is one turn.

A message is one turn however often the log holds it. When a compaction keeps messages whole, Claude Code can write
them to the log again after it, under new ids and with the times they first had. Such a copy is the turn, the words
or the tool call it copies, and work that follows it belongs to that turn. (Until 0.2.16 a kept message that had
started a turn was counted as a second turn: 1 session in 679 on the author's machine.)

These don't start a turn: tool results, text injected into a turn (skills, hook feedback, and the context a hook
adds; these are the turn's `notes`), compaction summaries, the fold ctxtree's plugin leaves in a compaction's place,
"[Request interrupted" markers, and a background job's notice that arrives mid-turn. A subagent's own entries (`isSidechain`) are left out. Turns are numbered from 1 in
the order of the log.

**Tool calls.** They are numbered from 1 within their turn, in the order the log holds them. A call is counted once,
however often the log repeats it.

**Subagents.** Claude Code keeps each subagent's work in a log of its own, in `<session>/subagents/`, with a meta
file that names the tool call that started it. The session's log holds only that call and the report. A subagent's
tool calls are numbered from 1 under the call that started it, in the order its log holds them: `t12.3.7`. A
subagent can start its own, one level further: `t12.3.7.2`. A fork's log opens with a copy of its parent's history,
and its calls are counted from after the call that forked it. A subagent that no tool call started (a skill run as
a fork from a slash command) has no place in the tree yet; `ctxtree check` counts it and says so.

**Episodes.** The first turn starts episode `e1`. A new episode starts at a turn that:
- comes more than 45 minutes after the turn before it ended,
- comes after a compaction, or
- follows a turn that made a git commit.

**Stability.** A log only grows, and a node keeps its id as it does: new turns and calls get new numbers, and the
last episode can take in more turns. `--upto t29` shows the session as it stood before turn 29, under the same
ids. Within `ctxtree/2` these counting rules don't change. A change to them would make a new format version.

`ctxtree/1` was ctxtree 0.2.14 alone. It left out the messages delivered while the agent works, your own among them,
and counted another session's message as a note on the turn before. In a session with such messages, `ctxtree/2`
numbers the turns after the first of them differently.

**Across sessions,** a node is named by its session and its id together: `ctxtree open a5456b2d t12.3`. A session
can be named by its full id, its first 6 or more characters, or its log's path.

## `ctxtree export`

```sh
ctxtree export [SESSION] [--full] [--upto tN]    # JSON on stdout; --json is accepted too
```

It prints one JSON object. Without `--full`, each tool call's output is left out, and `output_chars` and
`result_line` say where it is. With `--full`, the output is put in, so the export holds every word and every tool
input and output in the log. Nothing in an export is masked. It holds the log's exact text, as `ctxtree open` does,
while `show` and `search` mask what look like keys and tokens. Mask it yourself before you send it on.

Times are Unix seconds (UTC), and any of them can be `null`. Line numbers count the log file's lines from 1.

```json
{
  "format": "ctxtree/2",
  "ctxtree": "0.2.19",
  "session": {
    "id": "a5456b2d-9e81-4186-86b9-0859e32c02fc", "agent": "claude",
    "log": "/home/me/.claude/projects/-home-me-app/a5456b2d-….jsonl", "cwd": "/home/me/app",
    "model": "claude-opus-5-5", "window": 614869, "chars": 2310455,
    "start": 1796650000.1, "end": 1796712487.0,
    "thread": ["e956eb01", "5524df7d", "a5456b2d"], "upto": null
  },
  "episodes": [
    {"node": "e1", "first": "t1", "last": "t3", "start": 1796650000.1, "end": 1796653000.4,
     "title": null, "commits": 1, "edited": ["/home/me/app/src/tray.rs"]}
  ],
  "turns": [
    {"node": "t1", "episode": "e1", "who": "you", "words": "fix the tray icon", "line": 3,
     "start": 1796650000.1, "end": 1796650120.9, "after_compaction": false, "commits": 0,
     "items": [
       {"type": "text", "text": "Looking at the tray code."},
       {"type": "call", "node": "t1.1", "id": "toolu_01…", "name": "Read",
        "input": {"file_path": "/home/me/app/src/tray.rs"}, "line": 5, "result_line": 6,
        "error": false, "output_chars": 2048}
     ],
     "notes": [{"line": 9, "text": "Stop hook feedback: all good"}]}
  ]
}
```

| field | what it holds |
|---|---|
| `format` | `ctxtree/2`. Fields can be added within a version. A field removed or changed in meaning makes a new version. |
| `ctxtree` | The version of ctxtree that wrote the export. |
| `session.id` | The session's id, as its agent gives it. |
| `session.agent` | Which agent wrote the log: `claude` or `codex`. |
| `session.log` | The log file's path. Line numbers point into it. |
| `session.window` | Tokens the context window held at the last reply. |
| `session.chars` | Characters of words, tool inputs, tool outputs and thinking in the log. |
| `session.thread` | The sessions this one sits among, oldest first, each picked up from the one before (`ctxtree resume`, or a fold and `/clear`). Each is given by its id's first 8 characters, this one's included. |
| `session.upto` | The `--upto` turn, if one was given. The export then holds only the turns before it. |
| `episodes[].first`, `.last` | Its first and last turns. |
| `episodes[].title` | A name from `ctxtree titles`, if one was made. |
| `episodes[].edited` | Files changed by Edit, Write, MultiEdit or NotebookEdit calls, in order. |
| `turns[].who` | `you`, `peer`, `task`, `command`, `sdk` or `start` (see Turns, above). |
| `turns[].words` | The message that started the turn, exactly. For `peer`, that includes the tag naming the sender. |
| `turns[].line` | Its line in the log. |
| `turns[].items` | In order, what the agent wrote (`text`) and the tool calls it made (`call`). |
| `items[].input` | The call's input, as the log holds it. |
| `items[].line`, `.result_line` | The lines where the call and its result are. `result_line` is `null` when no result was recorded. |
| `items[].error` | Whether the tool reported an error. |
| `items[].output_chars` | The output's length, or `null` when no result was recorded. |
| `items[].output` | The output, exactly (only with `--full`). |
| `items[].agent` | On a call that started a subagent whose log is kept: its `id`, `kind` (such as `general-purpose` or `fork`), `description`, its `log`, and its own `items` in the same shape. Line numbers inside it count that log's lines. |
| `turns[].notes` | Text injected into the turn, such as skills, hook feedback and the context a hook added, with its line. Context a hook adds before the first turn is on `t1`. |
| `turns[].aside` | `null`, or for a turn set aside as a wrong turn (`ctxtree aside`): `{"why": what is right instead, in the person's words, "at": when, in seconds}`. Its words and items are all still here, unless it has `"erased"` (when, in seconds): then `ctxtree erase` took its words out of the log, and `[erased]` stands where each was. Since 0.2.17. |

## From Python

ctxtree is one file, with no dependencies beyond Python's own library, and it can be imported:

```python
import ctxtree

s = ctxtree.Session(path)            # a log file: Claude Code's or Codex CLI's
tree = ctxtree.export(s, full=False) # the object above
node = s.find("t12.3")               # a Turn, a Call, or an episode's list of Turns; None if there is none
text = ctxtree.open_node(s, "t12.3") # what `ctxtree open` prints
```
