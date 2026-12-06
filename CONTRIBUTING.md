# Contributing to ctxtree

ctxtree is one Python file, `ctxtree.py`, with no dependencies, for Python 3.8 or newer. It reads coding agents'
session logs on your own machine, folds them into a tree, and opens any part back to the exact text.

## What it holds to

- **Nothing leaves the machine,** except through a command that says so before it sends anything (`titles`,
  `bench`), and then only through the person's own `claude` command.
- **Lossless:** every view opens back to exactly what the log holds. `ctxtree check` proves it for a session.
- **Masked:** anything shaped like a key or token is masked in every view; `open` still gives the exact text.
- **Measured:** a change to what the fill finds comes with a number (below).
- **Plain words** in everything it prints.

## Run the tests

```sh
python3 -m unittest discover -s tests
ruff check .
```

CI runs both, on Linux, macOS and Windows, from Python 3.8 to 3.13.

## Improve what the fill finds

The fill is the part that puts the right history into a prompt (and `recall` gives it to agents as a tool). Three
ways to tell whether a change helps:

- `python3 tests/project_fixture.py`: a made-up project's long session (public, in the repo), with 20 questions.
  It shows which ones the fill reaches. The suite holds the fill to today's count (`ProjectFixture.REACHED`). If
  your change reaches more, raise it in the same pull request.
- `ctxtree bench --reach`: the same check on your own sessions, free, with no model. It needs one `ctxtree bench`
  first to write the questions.
- `ctxtree bench`: your own sessions' questions answered with and without the fill, graded blind, through your own
  `claude` command, for a few cents. Put its table in your pull request.

Judge a change on graded answers, not on reach alone. Shorter excerpts, for one, reach more of the right places and
cut off the answer.

## Add an agent

ctxtree reads Claude Code's and the Codex CLI's sessions. Another agent is one `Source` in `ctxtree.py`, listed in
`SOURCES`:

```python
class Codex(Source):
    name = "codex"                    # what labels and here(agents=...) call it
    def starts(self, first): ...      # is a log whose first line is `first` this agent's?
    def translate(self, e, state): ...  # one line of its log in the shape Claude Code writes, or None to skip it
    def owns(self, path): ...         # is this log path under the agent's folder?
    def in_folder(self, folder): ...  # its sessions' logs that ran in a folder
    def find(self, prefix): ...       # its logs whose session id starts with prefix
    def session_id(self, path): ...
    def by_program(self, path): ...   # did a program start it (codex exec), not a person?
```

The shape Claude Code writes is one JSON object a line: `{"type": "user", "message": {"role": "user", "content":
"..."}}` for a person's message, `{"type": "assistant", "message": {"content": [{"type": "text", ...}, {"type":
"tool_use", "id": ..., "name": ..., "input": {...}}]}}` for the agent, and a `tool_result` block naming the
`tool_use_id` for each result. `from_codex` is a worked translation.

Add a test with a small log in the agent's own format (see the `Codex` and `Agents` tests). It should show that the
turns, tool calls and results read right, that `ctxtree.check` finds nothing missing, that a folder finds its
sessions, and that a run a program started is told apart.

Agents people have asked about, by where their logs are worth checking first: Gemini CLI, OpenCode, GitHub Copilot
CLI, Aider, Cursor's CLI, Qwen Code. If the agent has a prompt hook that can add context (as Claude Code's
`UserPromptSubmit` does), say so in the pull request: the fill can run there too.

## Pull requests

Small and focused, with the tests that show it works. Say what you measured, if your change touches what the fill
finds. Releases are cut by the maintainer, from a version tag.
