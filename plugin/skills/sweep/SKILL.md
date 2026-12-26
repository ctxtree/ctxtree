---
name: sweep
description: Walk this project's loose ends with the user and let them go in one pass - questions an agent left unanswered, big sessions gone cold, commits not released, a package with no release path, handoffs to or from this project. Use when the user asks to sweep, tidy up, see what's lying around or what's left, or at the start of a session when a sweep is due.
allowed-tools: Bash(ctxtree *)
---

A sweep is a short ritual: see every loose end at once, decide in one reply, let them go, see the count drop. Keep it
to about two minutes. You guide it; the user decides.

1. **The list.** Run `ctxtree sweep` and show its output to the user as it is, in a code block. It is already laid out
   for a quick read: one headline line, then the loose ends numbered and grouped by whose each is (the user's, the
   agent's on the user's yes, waiting on others), each with its age and what to do about it. The list speaks to the
   user: under "YOURS" are theirs, and "THE AGENT'S" is you.

2. **Your call, in one line.** Say which you would do now and why, briefly: usually the ones under "THE AGENT'S, on
   your yes", and any of the user's that only need a link. Name each by what doing it is, never by its number alone:
   "1, let e956eb01 go, and 2, release". `ctxtree sweep --json` gives each loose end's `name` for this. Then ask for
   one reply, in words: `all`, `skip`, or which to do, as in `1 let e956eb01 go, 2 release`. If you draft the reply for
   the user, draft it that way too: a reply of bare numbers means nothing to someone who has not just read the list.
   When the list names a session "also live in this folder", a move may already be that session's: a release it is
   driving, a handoff it is acting on. Check before you call it. Its line gives its state and its last words. If
   those don't settle it, ask the session (`SendMessage`, when `ListAgents` shows it). Say what you found with your
   call.

3. **Carry out their call,** one loose end at a time:
   - **The agent's:** do it. For a release, follow the `release` skill if there is one, else say what releasing takes
     here. For a handoff for this project, read it, act on it or answer it, and mark it done the way the tool that
     sent it says (`runwatch handoff done <id>`, for runwatch).
   - **The user's:** give them exactly what they need to do it: the command, the link, or the session to open.
     Never answer a question for them, and never write a yes for them.
     A cold session's line says what it left open, each on a "left open:" line (uncommitted files in a working
     tree, a branch or a pull request main doesn't hold, a handoff still open, a last reply that says something is
     left), or "nothing left open". Say those lines to the user with your call: never propose letting one go that
     you haven't read them for. With nothing left open, letting it go from the sweep is the whole act. With something
     left open there are three ways on, and the user picks: they pick it up; or you hand off what's open, which is
     one handoff that names each lead and where it is, to the session that should carry it, and only then let the
     session go; or, having seen the leads, they say to let it go as it is. Where the line says something couldn't
     be read, look at it yourself (the working tree, the pull request) and say what you found before anything goes.
     A line that starts "you last said" is a small session the user typed in that ended with something open: the
     same three ways on, and its line has the command that reopens it.
   - For **waiting on others**, leave claimed handoffs and explicit waits alone. In a group, `claimed` in
     `ctxtree sweep --json` lists the handoff IDs a session has taken. If an unclaimed handoff with no wait
     has stalled, tell the session about that handoff alone. If that session is
     running on this machine (`ListAgents` shows it), send it a message (`SendMessage`): the handoff's title, its
     path and the ask, in a first line that says what it wants. Then it doesn't wait for the user to open that
     session. If two sessions fit, pick the one whose tmux session is named for the project, and say which you
     picked. If none is running, tell the user which session to open. Don't ask a session to do what was refused here.
   Then let go of what is done with `ctxtree sweep clear <ids>`, each loose end's `id` from `ctxtree sweep --json`
   (`cooled:…`, `handoff-out:…`). A number means that number in the last sweep shown in this folder, and a sweep
   another session showed since may have numbered them anew: use numbers only straight after showing the sweep
   yourself. What is let go stays away until it changes.

4. **The score.** Run `ctxtree sweep` again and say it in one line: how many were let go, what is left, and when a
   next sweep would be worth it.

When a kind of loose end is never worth acting on in this project (the user skips it twice, or says so), offer to let
the whole kind go: `ctxtree sweep mute <kind>`. The kinds, as the command names them, are ask, cooled (cold sessions),
release, path, handoff-in and handoff-out. `unmute` brings one back.

To choose which project to sweep, `ctxtree sweep --due` lists the sweeps due, those safe now first: a loose end
the user or you can move that no sweep there has shown yet, or a handoff waiting over two days. "wait" means another
session is working in that folder: sweep it once that session stops. `ctxtree sweep --yard` lists every project with
recent sessions, the fullest first. Sweep one in its own folder.

Don't sweep in the middle of other work unless the user asks: offer it at a natural pause instead.
