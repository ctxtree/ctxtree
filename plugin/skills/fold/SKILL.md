---
name: fold
description: Fold this session before the user clears it, so the fresh session after /clear starts from it with nothing lost. Use when the user asks to fold, to clear without losing anything, to start fresh but keep going, or when a session's window has grown so large that each turn is costly.
allowed-tools: Bash(ctxtree *)
---

Claude Code has no way to shrink a running session's window: a fresh one starts with /clear. A fold makes that clear
lossless.

1. Run `ctxtree fold` and show the user what it prints: what the next session will start with (the user's latest words,
   your last words before them, pins, files edited, the newest stretches of work), and where the whole folded view is.
2. Before that, if the session holds a decision or a lead that must not depend on someone asking for it, pin its node
   (`ctxtree pin <node>`), or write it where the project keeps its notes.
3. Tell the user to type `/clear` in this session. The new session starts from the fold; every turn of this one still
   opens word for word with `ctxtree open <session> <node>`.
