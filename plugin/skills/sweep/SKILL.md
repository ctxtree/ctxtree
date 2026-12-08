---
name: sweep
description: Walk this project's loose ends with the user and clear them in one pass - questions an agent left unanswered, big sessions whose cache has cooled, commits not released, a package with no release path, handoffs to or from this project. Use when the user asks to sweep, tidy up, see what's lying around or what's left, or at the start of a session when a sweep is due.
allowed-tools: Bash(ctxtree *)
---

A sweep is a short ritual, like raking a yard: see the whole field at once, decide in one reply, clear it, see the
count drop. Keep it to about two minutes. You guide it; the user decides.

1. **The field.** Run `ctxtree sweep` and show its output to the user as it is, in a code block. It is already laid out
   for a quick read: one headline line, then the loose ends numbered and grouped by whose move each is (theirs, yours
   on their yes, waiting on others), each with its age and a proposed play.

2. **Your call, in one line.** Say which you would clear now and why, briefly: usually the ones in "MINE, on your
   yes", and any of theirs that only need a link. Name each by what doing it is, never by its number alone: "1, let
   e956eb01 go, and 2, release". `ctxtree sweep --json` gives each item's `name` for this. Then ask for one reply, in
   words: `all`, `skip`, or which to do, as in `1 let e956eb01 go, 2 release`. If you draft the reply for the user,
   draft it that way too: a reply of bare numbers means nothing to someone who has not just read the list.

3. **Carry out their call,** item by item:
   - **Yours (MINE, on your yes):** do the play. For a release, follow the `release` skill if there is one, else say
     what releasing takes here. For a handoff for this project, read it, act on it or answer it, and mark it done the way
     the tool that sent it says (`runwatch handoff done <id>`, for runwatch).
   - **Theirs (YOURS):** give them exactly what they need to do it: the command, the link, or the session to open.
     Never answer a question for them, and never write a yes for them.
     A cooled session they let go needs nothing done to it: clearing it from the sweep is the whole act.
   - **Waiting on others:** nothing, unless it has stalled; then nudge it. If the session it's for is running on
     this machine (`ListAgents` shows it), send that session a message (`SendMessage`): the handoff's title, its
     path and the ask, in a first line that says what it wants. Then it doesn't wait for the user to open that
     session. If two sessions fit, pick the one whose tmux session is named for the project, and say which you
     picked. If none is running, tell the user which session to open. Don't ask a session to do what was refused here.
   Then record what is done with `ctxtree sweep clear <numbers>` (the numbers from the sweep you showed). Cleared
   items stay away until they change.

4. **The score.** Run `ctxtree sweep` again and say it in one line: how many were cleared, what is left, and when a next
   sweep would be worth it.

When a kind of loose end is never worth acting on in this project (the user skips it twice, or says so), offer
`ctxtree sweep mute <kind>`: the kinds are ask, cooled, release, path, handoff-in and handoff-out. `unmute` brings one
back.

To choose which project to sweep, `ctxtree sweep --yard` lists every project with recent sessions, the fullest
first. Sweep one in its own folder.

Don't sweep in the middle of other work unless the user asks: offer it at a natural pause instead.
