---
name: where
description: Where your last session in this folder left off, whether its cache is still warm, and what each way back costs
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/bin/ctxtree")
---

!`"${CLAUDE_PLUGIN_ROOT}/bin/ctxtree"`

Show the user the summary above exactly as it is. If it's empty or shows an error, run `ctxtree` yourself and show that.
Then, in one line each, give the two ways back it names: going straight back to that session (the cheaper way while its
cache is warm), or the resume command the summary names, in a terminal in this folder, to start fresh from its folded history. Don't run
either yourself.
