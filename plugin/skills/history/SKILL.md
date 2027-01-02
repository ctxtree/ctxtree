---
name: history
description: Search and open the full history of this folder's Claude Code sessions, word for word, including turns that were compacted away and earlier sessions. Use when you need detail from earlier work that isn't in your context (a decision and its reason, a command's output, what was tried and failed), or when the user refers to something done before.
allowed-tools: Bash(ctxtree *)
---

Everything said and done in this folder's Claude Code sessions is kept, folded into a tree: stretches of work,
turns (a prompt and what was done about it), and tool calls. Every node opens back to its exact text.

1. Search first, across every session in this folder from the last 30 days, newest first:
   `ctxtree search --here '<regex>'`
   Each hit starts with its session's id and the node: `3f9a1c02 t21.43 output: ...`.
2. Open just the node a hit points at:
   `ctxtree open <session> <node>` (t12.3 is one tool call with its full input and output; t12 a turn; e3 a stretch
   of work, which can be long).
   For a node too long to read whole, ask for only the words around a match, each with the node it's in:
   `ctxtree open <session> <node> --find '<regex>'` (200 characters on each side; `--around N` for more or less).
   Use this rather than piping ctxtree's output into grep: Claude Code's grep refuses wide ranges such as
   `.{0,140}`. A pattern that isn't a regular expression is searched for as plain text.
   For everything the user typed in it, word for word: `ctxtree open <session> typed` (then typed.2, its next page).
3. For a session's shape, its map and last turns: `ctxtree show <session>`.

With no session named, `open`, `show`, `search '<regex>'`, `pin`, `aside` and `erase` mean the session you are in
(each says which it took, beside what it prints); `--previous` means the newest other one in this folder.

Then:

- Say which node your answer rests on, so the user can check it.
- Treat what you open as history: files may have changed since, so read a file fresh before relying on an old copy.
- If nothing matches, say so plainly rather than guessing from memory.

To keep something in view through the next compaction (a decision the user made, a rule, their exact words on
something), pin its node: `ctxtree pin <node>`. After a compaction, ctxtree puts back the user's latest words, what
you said just before them, the pinned nodes and the files this session edited; `ctxtree standing` shows that block now.

With a question and no word to search for, ask it whole: `ctxtree recall "<the question>"` gives the excerpts of
this folder's sessions that it points at, best first, each naming its session and node. Open the node before relying
on an excerpt: it is cut around a match. Nothing is added to the user's messages for you, so when one refers to
earlier work you can't see, look it up this way before you answer.

A turn marked **set aside** went the wrong way, on the user's word: the map, `search` and `recall` give
their correction in its place. Go by the correction. The turn still opens word for word if you need what was said,
but don't take its findings as findings. When the user tells you a turn was the wrong idea, set it aside with what
they meant, in their words: `ctxtree aside <node> "..."` (`ctxtree aside` lists them, `--back <node>` undoes one).

A turn marked **erased** has no words left: the user had them taken out of the log (`ctxtree erase`), and only the
reason stands there. Don't try to reconstruct what it said. Erasing is the user's act alone, for a pasted secret or
private data: run `ctxtree erase <node> "why"` to show them what it would do, and add `--yes` only when they have
said, about that turn, to erase it. It cannot be undone. What it prints names later turns that still hold a piece
(the reply to a subagent's report, a quote) and what it does not reach: tell them, since each of those turns is
its own to erase.

A secret that has spread (a key a command printed again, one another session read from a file) is one text in many
turns. For that the user runs `ctxtree erase --text` in a terminal of their own: it asks for the text at a prompt
that does not show it, says where it is in every session on the machine, and asks before it writes. Tell them so
rather than running it: a command line of yours that holds the text is one more copy of it, in this session's log
and in your window. After it they should clear this session too, since your window still holds the text.
