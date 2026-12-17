---
name: fold
description: Fold this session before the user clears it, so the fresh session after /clear starts from it with nothing lost. Use when the user asks to fold, to clear without losing anything, to start fresh but keep going, or when a session's window has grown so large that each turn is costly.
allowed-tools: Bash(ctxtree *)
---

A fresh session starts with /clear, and a fold makes that clear lossless.

Every command here is about this session, and with no session named ctxtree takes this one: each says which it
took (`session: <id> (env: ...)`, beside what it prints). If one names another session, or says it could not tell
(`newest`), stop and name this session's id to it (`$CLAUDE_CODE_SESSION_ID`) before you go on.

**First see whether this session can fold in place.** Run `ctxtree status --json`. If it says `"compact": "fold"`,
there is a shorter way, and you tell the user so: they type `/compact`, and this session goes on from its own fold,
with its newest messages whole after it. No `/clear`, no new session, no note to write, and every turn still opens.
Stop there unless they want a fresh session anyway. If it says `"compact": null`, a compaction would summarize, and
`"compact_why"` says what is in the way:

- `"hooks-stale"`: this Claude Code started before ctxtree's hooks last changed and still runs the ones it started
  with. Tell the user the better way first: type `/restart`, once no command or agent is running here (`/tasks`
  shows them: Claude Code refuses to restart over one in the background, or stops it; if you started one that is no
  longer needed, stop it). It runs Claude Code again where it is and keeps this session. On a Claude Code without
  `/restart`: `/exit`, then `claude --resume <this session's id>`, but only where status said `"resumes": true`.
  Either way it is the same session, in a Claude Code that folds in place and whose `/clear` knows what it cleared.
  `"resumes": false` means a resume of this session wouldn't come back as it was (an earlier fold left links it
  can't follow): don't offer `/exit` and `claude --resume` then. If they would rather not restart, or can't, go on
  with the steps below: the fold still carries over.
- `"config-off"`: folding in place is not turned on (`ctxtree compact fold` turns it on; a running session takes it
  up when its next turn ends). Go on with the steps below.
- `"not-ready"`: the plugin's hooks module has not said it is loaded here (a Claude Code too old to run one, or a
  session whose first turn has not ended). Go on with the steps below.

1. If the session holds a decision or a lead that must outlive the note below, pin its node (`ctxtree pin <node>`), or
   write it where the project keeps its notes.

   And if the user said a turn here went the wrong way (they meant something else, or dropped the idea), set it
   aside before you fold, with what is right in their own words:
   `ctxtree aside t12 "what they meant instead"` (a run of turns `t12-t14`, a stretch of work `e3`). The new session
   then gets those words in the wrong turn's place, not the work done for it; nothing is removed, and the turn still
   opens. Only on their word that it was wrong: a turn you merely doubt is carried as it is.
2. Write the note the new session starts from, and fold with it:

   ```
   ctxtree fold --note - <<'EOF'
   NOW: the task and its next step.
   DECISIONS: each decision with its reason, and its node (t12) where you know it.
   RULES: the user's standing instructions for this work, in their words where you can.
   OPEN: leads, asks, and what is waiting on whom.
   EOF
   ```

   You hold the whole session; the new one holds only this note and what ctxtree carries beside it (the user's
   latest words, your last words, commands still running, pins, files edited, the newest stretches of work). At most
   3,000 characters: what it needs to carry on, not a history. Point to notes files rather than copy them. A summary
   written this way helped a fresh agent carry on the work in ctxtree's measurements, where one drafted by rules did
   not.
3. Show the user what `ctxtree fold` prints: what the next session will start with, and where the whole folded view
   is.
4. Tell the user to type `/clear` in this session. The new session starts from the fold; every turn of this one still
   opens word for word with `ctxtree open <session> <node>`.
