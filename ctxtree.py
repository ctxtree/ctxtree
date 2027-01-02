#!/usr/bin/env python3
"""ctxtree: a folded, lossless view of a Claude Code session, opened on demand.

For you:
  ctxtree                       where your last session here left off, and the cheaper way back
  ctxtree resume [--upto tN]    start a new Claude Code session from the folded view (or from before turn N)
  ctxtree level [L]             how much the folded view holds: see what each level would hold, or save one
  ctxtree sweep                 this project's loose ends, yours and the agent's; `sweep clear 2 3` lets them go
  ctxtree fold                  fold this session for the /clear that follows: it comes over whole, nothing lost
  ctxtree fold --note -         and carry the session's own note over (now, decisions, rules, open), from stdin
  ctxtree compact fold|summary  what a compaction leaves: this session's fold with its newest messages whole, or
                                Claude Code's summary (the default); the plugin answers the compaction
  ctxtree keep [--all] [--list] keep a session past the day Claude Code deletes its log: it still opens by its id
  ctxtree warm [SESSION]        keep-warm's status, which starts nothing: the automatic window and where it comes from,
                                the keepers running now, and the last 7 days' pings, hits, misses and cost (with
                                a session: whether a keeper runs for it, until when, and its pings). --json for JSON
  ctxtree warm --hours H        keep this session's prompt cache warm while it sits idle, H hours after its last
                                reply (0 stops it): a throwaway copy of it reads the cache after each 55 minutes of
                                quiet. The plugin does this after every turn, for 2 hours; `warm --auto H|off` sets
                                how long (CTXTREE_WARM beats it). A turn waiting at a permission prompt is kept warm
                                up to 12 hours. Each ping is journaled in ctxtree's state folder
  ctxtree report [--days N]     how often you reopened a cold Claude Code session and its estimated cost
  ctxtree titles [SESSION]      name each stretch of work in a few words (asks Claude Haiku: opt-in, sends excerpts)

For Claude and other tools:
  ctxtree show [--opening]      the folded view: the map, then recent turns word for word (or the exact opening)
  ctxtree open NODE             e3 a stretch of work, t12 a turn, t12.3 one tool call in full, t12.3.7 one its subagent made,
                                typed all that you typed, word for word (typed.2 its next page)
  ctxtree search PATTERN        where a word or regex appears, in words and tool output alike
  ctxtree export [--full]       the session's tree as JSON under its node ids, for other tools to build on
  ctxtree recall QUESTION       what this folder's sessions (Claude Code's and Codex's) say about a question
  ctxtree init [--write]        set ctxtree up for each agent here (Claude Code, Codex, any MCP client)
  ctxtree standing              what is put back after a compaction: your latest words, the pins, the files edited
  ctxtree pin NODE              keep a node in that block and in every opening (unpin NODE takes it out)
  ctxtree aside NODE WHY        set a wrong turn aside (t12, t12-t14, a stretch e3) with what is right instead: the
                                fold, search and recall give your words in its place, and it still opens
                                word for word; `aside` lists them, `aside --back NODE` takes one back
  ctxtree erase NODE WHY --yes  take a turn's words out of the log itself, for good (a pasted secret, private data):
                                each row keeps its place and its skeleton, and the copies ctxtree can reach go too;
                                without --yes it says what it would do
  ctxtree erase --text [--yes]  take one exact text (a key, a password) out of every session on this machine and
                                of ctxtree's own files, wherever it spread: [erased] stands in its place. The
                                text is typed at a prompt that does not show it, or piped in, never given here
  ctxtree status [--json]       warm or cold, and what each way back costs, read fast
  ctxtree hook                  for the Claude Code plugin's hooks, at a session's start and a turn's end (reads
                                the event's JSON on stdin; no hook runs as you send a message)
  ctxtree statusline            a line for Claude Code's status line: the cache's minutes left, then both prices
  ctxtree mcp                   recall, search, open, show and report as an MCP server on stdio, for any MCP client
  ctxtree check [--all]         prove nothing is lost: every tool call and result opens to exactly what the log holds
  ctxtree mend [--undo]         a session folded in place before 0.3.12: put its log right so that `claude --resume`
                                brings back the fold and not what came before it (in place: the log keeps its size;
                                each byte it changes is journaled first, and --undo puts them back)

Each command works on the newest session in this folder unless you name another: its id, its first 6 or more
characters, or its .jsonl file (`ctxtree <id>` shows that session's summary). Codex CLI sessions work too, named by
their id (from ~/.codex/sessions). Inside a Claude Code session, a command that shows or changes a session works on
that very session (and says on stderr which it took); --previous names the newest other one here, and `ctxtree`
alone and `resume`, which are about the session to go back to, mean that one too. search --here looks through every
session in this folder. show, open, search and resume take --upto tN to see a session as it stood before turn N.

The level works like effort. auto, the default, holds the current task word for word and a map of the rest, between
8k and 24k tokens, and what you typed along the way, up to 8k more. Or pick low, medium, high, xhigh or max (about
2k, 8k, 24k, 64k tokens, or every turn), or a size such as 30k. --level beats CTXTREE_LEVEL, which beats the level saved with `ctxtree level <name>`.
"""
import argparse, contextlib, glob, hashlib, json, math, os, re, shlex, shutil, subprocess, sys, time

__version__ = "0.3.20"
from collections import Counter
from datetime import datetime, timezone

ROOT = os.path.expanduser("~/.claude/projects")
GAP = 45 * 60  # a pause this long starts a new episode
TTL = 3600  # how long a Claude subscription's prompt cache lives with nothing asked (API keys: 5 minutes)
START = 30000  # tokens a new Claude Code session holds before anything is said, roughly (system prompt, tools)
CHARS = 4  # characters a token, roughly
COMMIT = re.compile(r"(^|[\s;&|(])git\s+(-\S+\s+(\S+\s+)?)*commit\b")
HERE = os.path.realpath(__file__)
# Run by npx: ctxtree is on the PATH only until npx exits
NPX = os.environ.get("npm_lifecycle_event") == "npx"
# Run by the Claude Code plugin's launcher, whose folder is on Claude's PATH but not on the person's
PLUGIN_BIN = os.environ.get("CTXTREE_PLUGIN_BIN")


def installed():
    """A ctxtree the person can type: on the PATH, and not the plugin's own launcher"""
    skip = os.path.realpath(PLUGIN_BIN) if PLUGIN_BIN else None
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d and os.path.realpath(d) != skip]
    return shutil.which("ctxtree", path=os.pathsep.join(dirs))


# The command that runs this file: on Windows, python (python3 is often missing there) and the full path (no ~)
FULL = ("python \"%s\"" % HERE) if os.name == "nt" else "python3 " + HERE.replace(os.path.expanduser("~"), "~", 1)
# How an agent runs this: plain ctxtree when it's on its PATH (installed, or the plugin's), else this file in full
ME = "ctxtree" if (PLUGIN_BIN or installed()) and not NPX else FULL
# How a person runs it again
YOU = "npx ctxtree" if NPX else "ctxtree" if installed() else FULL
# The slider's fixed notches: about how many tokens the opening message may hold (max: every turn, tool calls folded)
FIXED = (("low", 2000), ("medium", 8000), ("high", 24000), ("xhigh", 64000), ("max", None))
NAMES = ("auto",) + tuple(n for n, _ in FIXED)
# $ per million tokens, list prices (Nov 2026): written to a one-hour cache (coming back to a cooled window, or starting
# fresh), and read from it (coming back while it's warm)
# List prices, $ per million tokens: input, output, cache read, 5-minute cache write, 1-hour cache write (Dec 2026)
PRICES = {"claude-fable-5-2": (8, 40, 0.20, 10, 16), "claude-fable-5-1": (10, 50, 0.25, 12.5, 20),
          "claude-opus-5-6": (4, 20, 0.20, 5, 8), "claude-opus-5-5": (4, 20, 0.20, 5, 8),
          "claude-opus-5": (5, 25, 0.50, 6.25, 10), "claude-opus-4-8": (5, 25, 0.50, 6.25, 10),
          "claude-sonnet-5-6": (2, 10, 0.10, 2.5, 4), "claude-sonnet-5-5": (2, 10, 0.10, 2.5, 4),
          "claude-sonnet-5": (2, 10, 0.20, 2.5, 4), "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125, 0.20),
          "claude-haiku-4-5": (1, 5, 0.10, 1.25, 2)}
DATED = re.compile(r"-20\d{6}$")  # the date a model's name can end with


def prices(model):
    """A model's list prices, also for a dated name such as claude-haiku-4-5-20251001; None for one it doesn't know. A
    newer model's name can start with an older one's (claude-opus-5-6 with claude-opus-5), and its prices are its own:
    only a date may follow a name that is listed."""
    return PRICES.get(DATED.sub("", model or ""))


class _Rate(dict):
    def __init__(self, i):
        super().__init__()
        self.i = i

    def get(self, model, default=None):
        p = prices(model)
        return p[self.i] if p else default


WRITE, READ = _Rate(4), _Rate(2)  # what re-caching a window costs (an hour's cache), and re-reading it


def text_of(content):
    """The words in a message's content, whether it is a string or a list of blocks"""
    if isinstance(content, str):
        return content
    out = []
    for x in content if isinstance(content, list) else []:
        if isinstance(x, dict) and x.get("type") == "text":
            out.append(x.get("text") or "")
        elif isinstance(x, dict) and x.get("type") == "image":
            out.append("[image]")
    return "\n".join(out)


def when(e):
    try:
        return datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp()
    except (KeyError, AttributeError, ValueError):
        return None


def starter(e):
    """Who a user entry comes from when it starts a turn ('you', 'peer', 'task', 'command', 'sdk'), else None"""
    origin = e.get("origin") if isinstance(e.get("origin"), dict) else {}
    peer = origin.get("kind") == "peer"  # another session's message: the log marks it meta, and it starts work all the same
    if (e.get("isMeta") and not peer) or e.get("isCompactSummary"):
        return None
    if e.get("rowSource") == "hook":  # a row a hook built, such as what a plugin leaves in a compaction's place
        return None
    content = (e.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in content):
        return None
    words = text_of(content)
    # ctxtree's own fold, left in a compaction's place: Claude Code before 2.1.333 doesn't mark the row as a hook's
    if not words.strip() or words.startswith(("[Request interrupted", FOLDED)):
        return None
    if peer:
        return "peer"
    if origin.get("kind") == "task-notification":
        return "task"
    if words.startswith(("<command-", "<local-command")):
        return "command"
    return "sdk" if e.get("promptSource") == "sdk" else "you"


def notice_of(e):
    """The text of a background command's notice that it ended, if this entry is one, else "". It comes as a turn of
    its own, or, when it lands mid-turn, as a queued entry beside the turn."""
    if e.get("type") == "queue-operation" and e.get("operation") == "enqueue":
        text = e.get("content")
    elif isinstance(e.get("attachment"), dict) and e["attachment"].get("type") == "queued_command":
        text = e["attachment"].get("prompt")
    elif e.get("type") == "user" and starter(e) == "task":
        text = text_of((e.get("message") or {}).get("content"))
    else:
        return ""
    return text if isinstance(text, str) and "<task-notification>" in text else ""


def queued(e):
    """A message delivered while the agent was working: (who, its words), 'you' for one the person typed and 'peer' for
    one another session sent, else None. The log keeps these as attachments, never as user entries, so without this
    the person's own words go missing from the tree."""
    a = e.get("attachment") if e.get("type") == "attachment" and isinstance(e.get("attachment"), dict) else {}
    if a.get("type") != "queued_command":
        return None
    origin = a.get("origin") if isinstance(a.get("origin"), dict) else {}
    who = {"human": "you", "peer": "peer"}.get(origin.get("kind"))
    words = a.get("prompt") if isinstance(a.get("prompt"), str) else text_of(a.get("prompt"))
    return (who, words) if who and words.strip() else None


def hook_context(e):
    """The text a hook added to the turn for the agent to read (a plugin's, a tool's), else """""
    a = e.get("attachment") if e.get("type") == "attachment" and isinstance(e.get("attachment"), dict) else {}
    if a.get("type") != "hook_additional_context":
        return ""
    c = a.get("content")
    return "\n".join(x for x in c if isinstance(x, str)) if isinstance(c, list) else c if isinstance(c, str) else ""


class Call:
    def __init__(self, cid, name, args, line, turn, node=None):
        self.id, self.name, self.args, self.line, self.turn = cid, name, args, line, turn
        self.node = node or "%s.%d" % (turn.node, sum(1 for k, _ in turn.items if k == "call") + 1)
        self.result, self.result_line, self.error = None, None, False
        self.log = None       # the subagent's log that holds this call; None: the session's own
        self.up = None        # the call whose subagent made this one; None: the session's own call
        self.has_sub = False  # it started a subagent whose own log is kept (Session.sub reads it)
        self.sub = None       # that subagent's work once read; False once looked for and not found


class Sub:
    """A subagent's work, under the tool call that started it: the words it wrote and the tool calls it made, in order.
    Claude Code keeps a log for each subagent beside the session's own, which holds only the call and its report."""
    def __init__(self, path, meta):
        self.path, self.meta, self.items, self.prompt = path, meta, [], ""
        self.id = os.path.basename(path)[len("agent-"):-len(".jsonl")]

    def calls(self):
        return [x for k, x in self.items if k == "call"]


class Turn:
    def __init__(self, n, who, words, line, t):
        self.n, self.who, self.words, self.line, self.t0, self.t1 = n, who, words, line, t, t
        self.items = []  # in order: ("text", words the agent wrote) or ("call", Call)
        self.notes = []  # text injected into the turn (skills, hook feedback, what hooks add): (line, text)
        self.commits, self.after_compact, self.queued = 0, False, False  # queued: delivered while the agent worked
        self.aside = None  # set aside as a wrong turn: {"why": what is right instead, "at": when} (set_aside)

    @property
    def node(self):
        return "t%d" % self.n

    def calls(self):
        return [x for k, x in self.items if k == "call"]


CODEX = os.path.expanduser("~/.codex/sessions")


def entries(path, state=None):
    """A session log's entries with their line numbers. Another agent's log (Codex CLI's) is translated as it's read,
    one entry for each of its lines, into the shape Claude Code writes, so everything else reads them all; its source
    is told by its first line (Source.starts), and `state` collects what the log says of itself: its id, model and
    window."""
    state = state if state is not None else {}
    source = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            if line_no == 1:
                source = next((x for x in SOURCES if x.starts(e)), None)
            if source is not None:
                e = source.translate(e, state)
                if e is None:
                    continue
            yield line_no, e


def from_codex(e, state):
    kind, p = e.get("type"), e.get("payload") if isinstance(e.get("payload"), dict) else {}
    stamp_ = {"timestamp": e.get("timestamp"), "cwd": state.get("cwd")}
    if kind in ("session_meta", "turn_context"):
        state["id"] = state.get("id") or p.get("id")
        state["cwd"], state["model"] = p.get("cwd") or state.get("cwd"), p.get("model") or state.get("model")
        return None
    if kind == "compacted":
        return {"type": "system", "subtype": "compact_boundary", "timestamp": e.get("timestamp")}
    if kind == "event_msg" and p.get("type") == "user_message":
        return dict(stamp_, type="user", origin={"kind": "human"}, promptSource="typed",
                    message={"role": "user", "content": p.get("message") or ""})
    if kind == "event_msg" and p.get("type") == "token_count":
        last = ((p.get("info") or {}).get("last_token_usage") or {})
        state["window"] = last.get("input_tokens") or state.get("window")  # Codex counts cached input inside it
        return None
    if kind != "response_item":
        return None
    item = p.get("type")
    if item == "agent_message":  # a message from another agent, such as the task a worker was given: not you
        words = p.get("content") if isinstance(p.get("content"), str) else "".join(
            c.get("text") or "" for c in p.get("content") or [] if isinstance(c, dict))
        return dict(stamp_, type="user", promptSource="sdk", message={"role": "user", "content": words})
    reply = lambda content: dict(stamp_, type="assistant", message={
        "id": p.get("id") or p.get("call_id"), "role": "assistant", "model": state.get("model"), "content": content})
    if item == "message" and p.get("role") == "assistant":
        return reply([{"type": "text", "text": "".join(c.get("text") or "" for c in p.get("content") or []
                                                         if isinstance(c, dict))}])
    if item in ("function_call", "custom_tool_call"):
        args = p.get("arguments") if item == "function_call" else {"input": p.get("input")}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"arguments": args}
        return reply([{"type": "tool_use", "id": p.get("call_id"), "name": p.get("name") or item,
                       "input": args if isinstance(args, dict) else {"arguments": args}}])
    if item in ("function_call_output", "custom_tool_call_output"):
        out = p.get("output")
        return dict(stamp_, type="user", message={"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": p.get("call_id"),
             "content": out if isinstance(out, str) else json.dumps(out)}]})
    return None


class Session:
    def __init__(self, path, until=None):
        """`until`: read the log only up to that line (not the line itself), for the part of a session before it"""
        self.path, self.id = path, os.path.basename(path)[:-len(".jsonl")]
        self.turns, self.orphans, self.cwd, self.chars, self.window, self.model = [], 0, None, 0, 0, None
        self.notices = {}  # a background command's notice that it ended: its call's id, or task:<its id> -> when
        self._subs = None  # its subagents' logs, by the tool call that started each: found when first asked for
        calls, seen, compacted, cur = {}, set(), False, None
        said = set()  # the words of the replies read so far: a kept reply mended to an id of its own (fold_mend) has them
        copied = set()  # the ids of kept replies' copies since the last compaction: a row of one with no time is one too
        # A message a compaction keeps whole can be written to the log again after it, under a new id and its old
        # time (a plugin's hook handing rows back does this). `began` and `cut` tell such a copy from a new row.
        began, cut = {}, None  # a turn by its first row's time and words; when the last compaction was
        own = {}  # what another agent's log says of itself
        early = []  # what hooks added before the first turn (a session's start): the first turn's notes
        self.stale_links, after = 0, None  # rows since the last compaction whose parent is before it (stale_links)

        def begin(who, words, line_no, t):
            nonlocal cur, compacted
            cur = Turn(len(self.turns) + 1, who, words, line_no, t)
            cur.after_compact, compacted = compacted, False
            cur.notes, early[:] = list(early), []
            self.turns.append(cur)
            self.chars += len(words)

        for line_no, e in entries(path, own):
            if until is not None and line_no >= until:
                break
            if e.get("isSidechain"):
                continue
            self.cwd = self.cwd or e.get("cwd")
            kind, t = e.get("type"), when(e)
            if kind == "system" and e.get("subtype") == "compact_boundary":
                self.stale_links, after = 0, set()
            if after is not None:
                self.stale_links += stale_link(e, after)
            told = notice_of(e)
            for key in re.findall(r"<tool-use-id>([^<\s]+)</tool-use-id>", told) + \
                    ["task:" + x for x in re.findall(r"<task-id>([^<\s]+)</task-id>", told)]:
                self.notices.setdefault(key, t)
            if kind == "system" and e.get("subtype") == "compact_boundary":
                compacted, cut, copied = True, t, set()
                continue
            if kind == "attachment":
                q, added = queued(e), hook_context(e)
                # the same message kept twice (as an attachment, then as an entry) is one turn
                if q and not (cur and cur.who == q[0] and not cur.items and cur.words.strip() == q[1].strip()):
                    begin(q[0], q[1], line_no, t)
                    cur.queued = True
                elif added.strip():
                    (cur.notes if cur else early).append((line_no, added))
                    self.chars += len(added)
                continue
            if kind not in ("user", "assistant"):
                continue
            message = e.get("message") if isinstance(e.get("message"), dict) else {}
            content = message.get("content")
            if kind == "user":
                who = starter(e)
                if who:
                    words = text_of(content)
                    if cut and (t, words) in began:  # a kept row's copy: the turn it began goes on
                        cur = began[t, words]
                    elif not (cur and cur.queued and cur.who == who and not cur.items and
                              cur.words.strip() == words.strip()):
                        begin(who, words, line_no, t)
                        began[t, words] = cur
                    continue
                if cur and t:
                    cur.t1 = max(cur.t1 or t, t)
                results = [x for x in content if isinstance(x, dict) and x.get("type") == "tool_result"] \
                    if isinstance(content, list) else []
                for x in results:
                    body = text_of(x.get("content"))
                    self.chars += len(body)
                    c = calls.get(x.get("tool_use_id"))
                    if c is None:
                        self.orphans += 1
                        continue
                    if cut and c.result == body and c.result_line:  # a kept row's copy: the result it already has,
                        self.chars -= len(body)                     # counted once, found at its newest line
                        c.result_line = line_no
                        continue
                    c.result, c.result_line, c.error = body, line_no, bool(x.get("is_error"))
                    if c.name == "Bash" and not c.error and COMMIT.search(str(c.args.get("command", ""))):
                        c.turn.commits += 1
                if not results and cur:
                    words = text_of(content)
                    # ctxtree's own fold of this very log, left in a compaction's place, says nothing the log doesn't
                    if words.strip() and not words.startswith(FOLDED):
                        cur.notes.append((line_no, words))
                        self.chars += len(words)
                continue
            if cur is None:  # a session that starts with the agent, as a resumed one can
                begin("start", "", line_no, t)
            if t:
                cur.t1 = max(cur.t1 or t, t)
            usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
            mid = message.get("id") if isinstance(message.get("id"), str) else None
            copy = bool(cut and (t < cut if t else mid in copied))  # a kept reply, written again: its words and calls
            if copy and mid:                                          # are in the tree
                copied.add(mid)
            if copy:  # and its usage says what the window held before the compaction
                usage = {}
            if usage and message.get("model") != "<synthetic>":  # tokens the window held at the last reply
                self.window = sum(usage.get(k) or 0 for k in
                                  ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                self.model = message.get("model") or self.model
            for x in content if isinstance(content, list) else []:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and (x.get("text") or "").strip():
                    key = (message.get("id"), x["text"])
                    if key not in seen and not (copy and x["text"] in said):
                        seen.add(key)
                        said.add(x["text"])
                        cur.items.append(("text", x["text"]))
                        self.chars += len(x["text"])
                elif x.get("type") == "tool_use" and x.get("id") not in calls:
                    args = x.get("input") if isinstance(x.get("input"), dict) else {}
                    c = Call(x.get("id"), x.get("name") or "?", args, line_no, cur)
                    calls[c.id] = c
                    cur.items.append(("call", c))
                    self.chars += len(json.dumps(args, ensure_ascii=False))
                elif x.get("type") == "thinking" and not copy:
                    self.chars += len(x.get("thinking") or "")

        if own.get("id"):  # another agent's log (Codex CLI's): its id, window and model come from its own fields
            self.id, self.window = own["id"], own.get("window") or self.window
            self.model = own.get("model") or self.model
        if calls and os.path.isdir(os.path.join(path[:-len(".jsonl")], "subagents")):
            subs = self.subagents()
            for c in calls.values():
                c.has_sub = c.id in subs
        for row in load_aside(self.id):  # by where a turn begins in the log; the newest word on a turn holds
            for t in self.turns:
                if row["lines"][0] <= t.line < row["lines"][1]:
                    gone = row.get("erased") or (t.aside or {}).get("erased")  # erased stays erased, whatever is said after
                    t.aside = dict({"why": row["why"], "at": row["at"]}, **({"erased": gone} if gone else {}))

    def subagents(self):
        """This session's subagent logs, by the tool call that started each: {tool_use id: (log, its meta file's
        fields)}. Claude Code keeps them in <session>/subagents/, each with a meta file that names the call."""
        if self._subs is None:
            self._subs = {}
            for m in sorted(glob.glob(os.path.join(self.path[:-len(".jsonl")], "subagents", "agent-*.meta.json"))):
                log = m[:-len(".meta.json")] + ".jsonl"
                try:
                    with open(m, encoding="utf-8") as f:
                        meta = json.load(f)
                except (OSError, ValueError):
                    continue
                if isinstance(meta, dict) and os.path.exists(log):  # a fork has no call: kept under its own name
                    self._subs[meta.get("toolUseId") or "none:" + os.path.basename(log)] = (log, meta)
        return self._subs

    def sub(self, call):
        """The subagent a tool call started, read from its own log the first time it's asked for; None if none"""
        if call.sub is None:
            got = self.subagents().get(call.id)
            try:
                call.sub = self.read_sub(call, *got) if got else False
            except OSError:
                call.sub = False
        return call.sub or None

    def read_sub(self, parent, path, meta):
        sub, calls, seen = Sub(path, meta), {}, set()
        above, c = {path}, parent  # the logs this one hangs under: none of them is read again beneath it
        while c is not None:
            above.add(c.log)
            c = c.up
        for line_no, e in entries(path):
            if e.get("type") not in ("user", "assistant"):
                continue
            message = e.get("message") if isinstance(e.get("message"), dict) else {}
            content = message.get("content")
            if e.get("type") == "user":
                results = [x for x in content if isinstance(x, dict) and x.get("type") == "tool_result"] \
                    if isinstance(content, list) else []
                for x in results:
                    c = calls.get(x.get("tool_use_id"))
                    if c is not None:
                        c.result, c.result_line, c.error = text_of(x.get("content")), line_no, bool(x.get("is_error"))
                if not results and not sub.prompt:
                    sub.prompt = text_of(content)  # what it was asked: the call's own input holds it too
                continue
            for x in content if isinstance(content, list) else []:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and (x.get("text") or "").strip():
                    if (message.get("id"), x["text"]) not in seen:
                        seen.add((message.get("id"), x["text"]))
                        sub.items.append(("text", x["text"]))
                elif x.get("type") == "tool_use" and x.get("id") == parent.id:
                    # a fork's log opens with a copy of its parent's history, up to the call that forked it: its own
                    # work is what comes after
                    sub.items, calls, seen = [], {}, set()
                elif x.get("type") == "tool_use" and x.get("id") not in calls:
                    c = Call(x.get("id"), x.get("name") or "?", x.get("input") if isinstance(x.get("input"), dict) else {},
                             line_no, parent.turn, node="%s.%d" % (parent.node, len(calls) + 1))
                    c.log, c.up = path, parent
                    c.has_sub = self.subagents().get(c.id, (None,))[0] not in above | {None}  # it can start its own
                    calls[c.id] = c
                    sub.items.append(("call", c))
        return sub

    def every_call(self):
        """Each tool call in order, a subagent's own right after the call that started it (and theirs after those)"""
        def under(calls):
            for c in calls:
                yield c
                if c.has_sub and self.sub(c):
                    yield from under(self.sub(c).calls())
        for turn in self.turns:
            yield from under(turn.calls())
    def episodes(self):
        """Turns split into stretches of work: a new one after a pause, a compaction or a commit"""
        eps, prev = [], None
        for turn in self.turns:
            if not eps or turn.after_compact or prev.commits or \
                    (turn.t0 and prev.t1 and turn.t0 - prev.t1 > GAP):
                eps.append([])
            eps[-1].append(turn)
            prev = turn
        return eps

    def last_active(self):
        return (self.turns[-1].t1 if self.turns else None) or os.path.getmtime(self.path)

    def find(self, node):
        m = re.fullmatch(r"t(\d+)((?:\.\d+)*)", node)
        if m and 0 < int(m.group(1)) <= len(self.turns):
            x = self.turns[int(m.group(1)) - 1]
            for k in (int(k) for k in m.group(2).split(".")[1:]):  # t12.3: a call; t12.3.7: one its subagent made
                calls = x.calls() if isinstance(x, Turn) else self.sub(x).calls() if self.sub(x) else []
                if not 0 < k <= len(calls):
                    return None
                x = calls[k - 1]
            return x
        m = re.fullmatch(r"e(\d+)", node)
        eps = self.episodes()
        return eps[int(m.group(1)) - 1] if m and 0 < int(m.group(1)) <= len(eps) else None


def short(path, n=60):
    p = str(path or "").replace(os.path.expanduser("~"), "~", 1)
    return p if len(p) <= n else "…" + p[-(n - 1):]


def one_line(s, n=90):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def lines(s):
    return s.count("\n") + (not s.endswith("\n")) if s else 0


def stamp(t, fmt="%b %d %H:%M"):
    return datetime.fromtimestamp(t).strftime(fmt) if t else "?"


def ago(seconds):
    minutes, hours = int(seconds // 60), int(seconds // 3600)
    return "just now" if minutes < 2 else "%d minutes ago" % minutes if minutes < 90 else \
        "%d hours ago" % hours if hours < 36 else "%d days ago" % int(seconds // 86400)


def gist(c):
    """One line for a tool call: what it did and what came back"""
    a = c.args
    if c.name == "Read":
        what = short(a.get("file_path")) + (" from line %s" % a["offset"] if a.get("offset") else "")
    elif c.name == "Edit":
        what = "%s (-%d +%d lines)" % (short(a.get("file_path")), lines(a.get("old_string")), lines(a.get("new_string")))
    elif c.name == "Write":
        what = "%s (%d lines)" % (short(a.get("file_path")), lines(a.get("content")))
    elif c.name == "Bash":
        what = a.get("description") or a.get("command")
    elif c.name in ("Grep", "Glob"):
        what = repr(a.get("pattern")) + (" in " + short(a["path"]) if a.get("path") else "")
    elif c.name in ("Agent", "Task"):
        what = a.get("description")
    else:
        what = a.get("query") or a.get("url") or a.get("skill") or \
            next((v for v in a.values() if isinstance(v, str)), "")
    n = lines(c.result)
    got = "no result" if c.result is None else "error: " + one_line(c.result, 50) if c.error \
        else "ok" if c.name in ("Edit", "Write", "NotebookEdit") else "%d line%s" % (n, "" if n == 1 else "s")
    return "%s %s: %s → %s%s" % (c.node, c.name, one_line(what), got,
                                 " · its subagent's steps: open %s" % c.node if c.has_sub else "")


def heading_words(turn):
    if turn.who == "command":
        m = re.search(r"<command-name>(.*?)</command-name>", turn.words)
        return m.group(1) if m else one_line(re.sub(r"<[^>]+>", " ", turn.words), 80)
    if turn.who == "task":
        m = re.search(r"<summary>(.*?)</summary>", turn.words, re.S)
        return "task notification: " + one_line(m.group(1) if m else re.sub(r"<[^>]+>", " ", turn.words), 100)
    if turn.who == "peer":  # another session's message, or a subagent's report: who sent it, then what it says
        m = re.search(r"<(cross-session-message|agent-message)\b([^>]*)>\s*(.*?)\s*</\1>", turn.words, re.S)
        if not m:
            return turn.words.strip()
        name = re.search(r'from-name="([^"]*)"', m.group(2)) or re.search(r'from="([^"]*)"', m.group(2))
        sender = "a subagent" if m.group(1) == "agent-message" else name.group(1) if name else "another session"
        return "from %s: %s" % (sender, m.group(3))
    return turn.words.strip()


def task_of(turns):
    """The turn that best says what a stretch of work was about: its first prompt of some length, else its first;
    one set aside only when no other is the person's"""
    yours = [t for t in turns if t.who == "you" and not t.aside] or [t for t in turns if t.who == "you"] or turns
    return next((t for t in yours if len(t.words.strip()) >= 25), yours[0])


def aside_words(turn):
    if turn.aside.get("erased"):
        return "erased %s: %s" % (stamp(turn.aside["erased"], "%b %d"), turn.aside["why"])
    return "set aside %s: %s" % (stamp(turn.aside["at"], "%b %d"), turn.aside["why"])


def render_turn(turn, notes=False, whole=False):
    """A turn folded: its words, the agent's, and each tool call on a line. One set aside is its correction and how it
    began, unless `whole` (open): then every word, under the correction."""
    if turn.aside and turn.aside.get("erased") and not whole:
        return "\n".join(["### %s · %s · %s · erased" % (turn.node, turn.who, stamp(turn.t0)), aside_words(turn),
                          "Its words are gone from the log: only its place is kept."])
    if turn.aside and not whole:
        return "\n".join(["### %s · %s · %s · set aside" % (turn.node, turn.who, stamp(turn.t0)), aside_words(turn),
                          'It began: "%s". Not carried here; `open %s` has every word.'
                          % (one_line(heading_words(turn), 160), turn.node)])
    out = ["### %s · %s · %s" % (turn.node, turn.who, stamp(turn.t0))] + ([aside_words(turn)] if turn.aside else []) + \
        [heading_words(turn)]
    for kind, x in turn.items:
        out.append(("agent: " + x.strip()) if kind == "text" else "  " + gist(x))
    if turn.notes and not notes:
        out.append("  (%d injected notes, %d characters: open %s to read them)"
                   % (len(turn.notes), sum(len(t) for _, t in turn.notes), turn.node))
    for line_no, words in turn.notes if notes else []:
        out.append("note (line %d):\n%s" % (line_no, words.strip()))
    return "\n".join(out)


def episode_line(i, turns, title=None):
    files, commits = [], sum(t.commits for t in turns)
    for t in turns:
        for c in t.calls():
            name = os.path.basename(str(c.args.get("file_path") or ""))
            if c.name in ("Edit", "Write") and name and name not in files:
                files.append(name)
    parts = ["e%d" % i, "%s to %s" % (stamp(turns[0].t0), stamp(turns[-1].t1, "%H:%M")),
             "1 turn (%s)" % turns[0].node if len(turns) == 1 else
             "%d turns (%s-%s)" % (len(turns), turns[0].node, turns[-1].node)]
    if files:
        parts.append("edited " + ", ".join(files[:5]) + (" and %d more" % (len(files) - 5) if len(files) > 5 else ""))
    if commits:
        parts.append("%d commit%s" % (commits, "" if commits == 1 else "s"))
    gone = [t for t in turns if t.aside]
    how = "erased" if gone and all(t.aside.get("erased") for t in gone) else "set aside"
    if gone and len(gone) == len(turns):
        parts.append("%s: %s" % (how, one_line(gone[-1].aside["why"], 90)))
    elif gone:
        run = gone[-1].n - gone[0].n + 1 == len(gone)  # one run of turns, or several apart
        parts.append("%s %s" % (gone[0].node if len(gone) == 1 else "%s-%s" % (gone[0].node, gone[-1].node)
                                if run else ", ".join(t.node for t in gone), how))
    if title:  # a name from `ctxtree titles`; the exact words follow it, so the map still quotes the session
        parts.insert(1, title)
    return " · ".join(parts) + ' · "%s"' % one_line(heading_words(task_of(turns)), 100 if not title else 70)


def budget(level, s=None):
    """Tokens for a level (None for max). auto: the current task word for word plus the map, kept within 8k-24k, and
    room for what the user typed along the way, up to TYPED_ROOM more"""
    if level == "auto":
        if s is None or not s.turns:
            return 8000
        task = sum(len(render_turn(t)) + 1 for t in s.episodes()[-1])
        said = sum(len(node) + len(words) + 3 for node, words in typed(s.turns)) // CHARS
        return min(24000, max(8000, 2 * task // CHARS + 1000)) + min(TYPED_ROOM, said)
    for name, tokens in FIXED:
        if level == name:
            return tokens
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kK]?)", str(level or ""))
    if not m:
        raise ValueError("a level is auto, low, medium, high, xhigh or max, or a size such as 30k, not %r" % level)
    return max(1000, int(float(m.group(1)) * (1000 if m.group(2) else 1)))


def config_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "ctxtree", "config")


def config_get(key):
    """One setting from ctxtree's config file (key = value lines), or None"""
    try:
        with open(config_path(), encoding="utf-8") as f:
            for line in f:
                k, _, value = line.partition("=")
                if k.strip() == key and value.strip():
                    return value.strip()
    except OSError:
        pass
    return None


def config_set(key, value, note=""):
    """Change one setting and keep the others (and their notes) as they are"""
    try:
        with open(config_path(), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    kept = [ln for ln in lines if ln.partition("=")[0].strip() != key]
    if note and ("# " + note) not in kept:
        kept.append("# " + note)
    kept.append("%s = %s" % (key, value))
    os.makedirs(os.path.dirname(config_path()), exist_ok=True)
    write_whole(config_path(), "\n".join(kept) + "\n")


def level_in_force(flag=None):
    """The level to use: --level, then CTXTREE_LEVEL, then the saved one, then auto"""
    if flag:
        return flag
    if os.environ.get("CTXTREE_LEVEL"):
        return os.environ["CTXTREE_LEVEL"]
    try:
        with open(config_path(), encoding="utf-8") as f:
            for line in f:
                key, _, value = line.partition("=")
                if key.strip() == "level" and value.strip():
                    return value.strip()
    except OSError:
        pass
    return "auto"


def slider(level, s=None):
    marks = " · ".join("[%s]" % n if n == level else n for n in NAMES) + ("" if level in NAMES else " · [%s]" % level)
    out = [marks, "auto, the default, holds the current task word for word and a map of the rest (8k to 24k tokens), and what "
                  "you typed along the way (up to 8k more). "
                  "The others hold about: low 2k, medium 8k, high 24k, xhigh 64k, max every turn."]
    if s is not None and level == "auto":
        out.append("For the session here, auto comes to about %dk." % (budget("auto", s) // 1000))
    return "\n".join(out)


def levels_table(s, current):
    """What each level's opening would hold for a session"""
    eps = len(s.episodes())
    rows = ["%-8s %8s  %-30s %s" % ("level", "opening", "turns word for word", "stretches of work on the map")]
    for name in NAMES:
        text, n, cut, mapped = prime(s, budget(name, s))
        rows.append("%-8s %7.1fk  %-30s %d of %d" % (
            "[%s]" % name if name == current else name, len(text) / (CHARS * 1000),
            "%d of %d%s" % (n, len(s.turns), ", the oldest cut" if cut else ""), mapped, eps))
    return "\n".join(rows)


def tokens_for(flag, s=None):
    """The level in force and its tokens; a bad level ends the run with the reason"""
    level = level_in_force(flag)
    try:
        return level, budget(level, s)
    except ValueError as e:
        sys.exit(str(e))


def squeeze(text, keep, node):
    """A turn cut to about `keep` characters: two fifths from its start, the rest from its end, and where to open it"""
    head = text[:keep * 2 // 5]
    tail = text[len(text) - (keep - len(head)):]
    return "%s\n(… %d characters left out here: open %s for all of it)\n%s" % (head, len(text) - keep, node, tail)


TYPED_EACH = (300, 1500)  # characters of one message: the least a fold cuts it to, and the most it carries
TYPED_PAGE = 25000  # characters `open <session> typed` prints at a time: Claude Code cuts a command's output at 30,000
TYPED_ROOM = 8000  # tokens an automatic size grows by, at most, for what the user typed: nearly every session's fits whole


def typed(turns):
    """What the user typed in these turns: (node, words on one line), but for commands and turns set aside"""
    return [(t.node, " ".join(t.words.split())) for t in turns if t.who == "you" and not t.aside
            and t.words.strip() and not t.words.lstrip().startswith(("<", "Base directory for this skill"))]


def typed_pages(turns):
    """What the user typed in these turns, word for word, in pages that each fit one command's output"""
    pages = []
    for t in turns:
        if typed([t]):
            text = "%s: %s" % (t.node, t.words.strip())
            if pages and len(pages[-1]) + len(text) < TYPED_PAGE:
                pages[-1] += "\n" + text
            else:
                pages.append(text)
    return pages


def typed_before(turns, room, s=None):
    """What the user typed in these turns, a line each under its node, in at most `room` characters. A rule said once in
    passing holds long after its turn has left the fold, and nothing tells the agent to search for it. Where they don't
    all fit, only the longest lose their middle, all down to one length and no further than they must. If that is not
    enough, a word or two ("yes", "go on") is left out, then the oldest are. A list that isn't whole says so, and (with
    the session, `s`) names the command that reads it whole: which sentence of a long letter is the rule, no cut can tell."""
    yours, (least, most) = typed(turns), TYPED_EACH
    head = ("## What the user typed before those, oldest first\nAn instruction here still holds unless a later one "
            "changes it. `open` a node for what came of it.")
    room -= len(head) + 1

    def listed(some, each):
        return ["%s: %s" % (node, w if len(w) <= each else w[:each * 3 // 5] + " [...] " + w[-(each * 2 // 5):])
                for node, w in some]

    def size(out):
        return sum(len(x) + 1 for x in out)

    def missing(left, cut):
        said = [x for x in ("%d shortened" % cut if cut else "", "%d more, the shortest and the oldest, left out" % left
                            if left else "") if x]
        n = len(typed_pages(s.turns)) if s else 0
        read = (" A rule about how you work can sit in the middle of any of them, and a search for your task's words won't "
                "find it. So before your first change here, read %s, once: `%s open %s typed`%s." % (
                    "every page" if n > 1 else "them whole", ME, s.id[:8],
                    ", then typed.2%s" % (" to typed.%d" % n if n > 2 else "") if n > 1 else "")) if s else ""
        return "This list is not whole (%s).%s" % ("; ".join(said), read)

    out = listed(yours, most)
    if out and size(out) <= room:
        return "\n".join([head] + out)
    room -= len(missing(len(yours), len(yours))) + 1
    out = listed(yours, least)
    if size(out) <= room:
        while least < most:  # the longest length at which they all fit
            each = (least + most + 1) // 2
            least, most = (each, most) if size(listed(yours, each)) <= room else (least, each - 1)
        out = listed(yours, least)
    else:
        out = listed([x for x in yours if len(x[1].split()) > 2 or len(x[1]) > 20], least)  # no spaces in Japanese
        while out and size(out) > room:
            out.pop(0)
    if not out:
        return ""
    return "\n".join([head, missing(len(yours) - len(out), sum(" [...] " in x for x in out))] + out)


def fold(s, tokens):
    """The folded view in about `tokens` tokens: the map (its newest episodes, if it must be cut, in at most half the
    room), what the user typed in the turns that don't fit (in at most half of it), then as many recent turns
    word for word as fit. None: every turn, tool calls still folded to a line.
    Returns (text, turns shown word for word, whether the oldest of them was cut short, episodes on the map)."""
    eps = s.episodes()
    start = s.turns[0].t0 if s.turns else None
    end = s.turns[-1].t1 if s.turns else None
    out = ["# Session %s · %s · %s to %s · %d turn%s in %d stretch%s of work"
           % (s.id[:8], short(s.cwd), stamp(start), stamp(end), len(s.turns), "" if len(s.turns) == 1 else "s",
              len(eps), "" if len(eps) == 1 else "es"),
           "Folded, nothing lost. Open a node with `%s open %s <node>`: e3 is a stretch of work, t12 a turn, t12.3 one "
           "tool call with its full input and output." % (ME, s.id[:8])]
    ids = chain(s)
    if len(ids) > 1:  # one thread across sessions: each picked up the one before it
        out.append("One thread across %d sessions, oldest first: %s. Each carried on the one before it (`%s resume`, or "
                   "a fold and /clear); `%s show <id>` maps any of them."
                   % (len(ids), " > ".join(x + (" (this one)" if x == s.id[:8] else "") for x in ids), ME, ME))
    named = load_titles(s.id)
    lines_ = [episode_line(i, ep, named.get(span(ep))) for i, ep in enumerate(eps, 1)]
    if tokens is None:
        body = ["", "## Map"] + lines_ + ["", "## Every turn"] + [render_turn(t) for t in s.turns]
        return "\n".join(out + body), len(s.turns), False, len(lines_)
    room = tokens * CHARS - len("\n".join(out)) - 80
    mapped, used = [], 0
    for line in reversed(lines_):
        if mapped and used + len(line) + 1 > room / 2:
            break
        mapped.append(line)
        used += len(line) + 1
    older = len(lines_) - len(mapped)
    if older:
        note = "e1 to e%d: %d older stretch%s of work; `show --level max` lists them all" % (
            older, older, "es" if older > 1 else "")
        mapped.append(note)
        used += len(note) + 1
    room -= used

    def newest(room):
        shown, cut = [], False
        for turn in reversed(s.turns):
            text = render_turn(turn)
            if len(text) + 1 <= room:
                shown.append(text)
                room -= len(text) + 1
                continue
            # A turn too big for what's left goes in cut to fit, rather than leave the room unused: its start (the ask)
            # and its end (where it got to). The latest turn always shows, however little room there is.
            if room > 1500 or (not shown and room > 400):
                shown.append(squeeze(text, room - 120, turn.node))
                cut = True
            break
        return shown, cut

    shown, cut = newest(room)
    typed = ""
    if len(shown) < len(s.turns):  # some turns aren't shown at all: what the user typed in them is
        typed = typed_before(s.turns, min(tokens * CHARS // 2, room - 1500), s)  # the latest turn keeps room to show
        shown, cut = newest(room - len(typed) - 2)
        typed = typed_before(s.turns[:len(s.turns) - len(shown)], len(typed), s) if typed else ""
    body = ["", "## Map"] + mapped[::-1] + (["", typed] if typed else [])
    if shown:
        title = "## Every turn" if len(shown) == len(s.turns) and not cut else \
            "## The last %d turn%s, word for word" % (len(shown), "s"[:len(shown) > 1])
        body += ["", title] + shown[::-1]
    return "\n".join(out + body), len(shown), cut, len(lines_) - older


def open_node(s, node):
    m = re.fullmatch(r"typed(?:\.(\d+))?", node)
    if m:  # everything the user typed, a page at a time
        pages, n = typed_pages(s.turns), int(m.group(1) or 1)
        if not 0 < n <= len(pages):
            return None
        return pages[n - 1] + ("\n\n(page %d of %d%s)" % (n, len(pages), "; next: typed.%d" % (n + 1) if n < len(pages)
                                                         else "") if len(pages) > 1 else "")
    x = s.find(node)
    if x is None:
        return None
    if isinstance(x, list):
        return "\n\n".join([episode_line(int(node[1:]), x)] + [render_turn(t, whole=True) for t in x])
    if isinstance(x, Turn):
        return render_turn(x, notes=True, whole=True)
    where = "%s, line %d" % (short(x.log or s.path, 120), x.line) + \
        (", result at line %d" % x.result_line if x.result_line else "")
    out = ["### %s %s (%s)" % (x.node, x.name, where), "input:", json.dumps(x.args, indent=1, ensure_ascii=False),
           "output%s:" % (" (an error)" if x.error else ""), x.result if x.result is not None else "(no result recorded)"]
    sub = s.sub(x) if x.has_sub else None
    if sub:  # the work behind the report, folded like a turn: each of its calls opens the same way
        n = len(sub.calls())
        out += ["", "its subagent (%s, %d tool call%s, %s):" % (sub.meta.get("agentType") or "agent", n,
                                                               "" if n == 1 else "s", short(sub.path, 120))]
        out += [("agent: " + v.strip()) if k == "text" else "  " + gist(v) for k, v in sub.items]
    return "\n".join(out)


FORMAT = "ctxtree/2"  # the export's format: FORMAT.md in the repository says what each field holds


def export(s, full=False, upto=None):
    """The session's tree as plain data, in the format FORMAT.md describes: its episodes, its turns and, in each turn,
    the agent's words and its tool calls in order, each under its node id. Exact, like `open`: nothing is masked. A
    tool's output is left out unless `full` (its size and its line in the log say where it is); `upto` only records
    the turn the caller cut the session before."""
    eps = s.episodes()
    in_ep = {t.node: "e%d" % i for i, ep in enumerate(eps, 1) for t in ep}
    named = load_titles(s.id)

    def edited(turns):
        out = []
        for t in turns:
            for c in t.calls():
                f = c.args.get(EDITS.get(c.name, ""))
                if isinstance(f, str) and f and f not in out:
                    out.append(f)
        return out

    def call(c):
        x = {"type": "call", "node": c.node, "id": c.id, "name": c.name, "input": c.args, "line": c.line,
             "result_line": c.result_line, "error": c.error,
             "output_chars": len(c.result) if c.result is not None else None}
        if full:
            x["output"] = c.result
        sub = s.sub(c) if c.has_sub else None
        if sub:  # its lines are lines of the subagent's own log
            x["agent"] = {"id": sub.id, "kind": sub.meta.get("agentType"), "description": sub.meta.get("description"),
                          "log": sub.path, "items": [{"type": "text", "text": v} if k == "text" else call(v)
                                                     for k, v in sub.items]}
        return x

    return {
        "format": FORMAT, "ctxtree": __version__,
        "session": {"id": s.id, "agent": agent_of(s.path), "log": s.path, "cwd": s.cwd, "model": s.model,
                    "window": s.window, "chars": s.chars, "start": s.turns[0].t0 if s.turns else None,
                    "end": s.turns[-1].t1 if s.turns else None, "thread": chain(s), "upto": upto},
        "episodes": [{"node": "e%d" % i, "first": ep[0].node, "last": ep[-1].node, "start": ep[0].t0,
                      "end": ep[-1].t1, "title": named.get(span(ep)), "commits": sum(t.commits for t in ep),
                      "edited": edited(ep)} for i, ep in enumerate(eps, 1)],
        "turns": [{"node": t.node, "episode": in_ep[t.node], "who": t.who, "words": t.words, "line": t.line,
                   "start": t.t0, "end": t.t1, "after_compaction": t.after_compact, "commits": t.commits,
                   "items": [{"type": "text", "text": x} if k == "text" else call(x) for k, x in t.items],
                   "notes": [{"line": n, "text": w} for n, w in t.notes],
                   "aside": dict(t.aside) if t.aside else None} for t in s.turns],
    }


def pattern_rx(pattern):
    """`pattern` as a regular expression, case-blind, and what to say if it isn't one: then it is searched for as plain
    text, so a stray ( or [ in words being looked for finds those words instead of stopping the search."""
    try:
        return re.compile(pattern, re.I), ""
    except re.error as e:
        return re.compile(re.escape(pattern), re.I), "(%r isn't a regular expression (%s), so it was searched for as " \
            "plain text)" % (pattern, e)


def aside_tag(turn):
    """What every hit in a turn set aside is marked with, so a wrong turn is not read as a finding"""
    return " (erased)" if turn.aside and turn.aside.get("erased") else " (set aside)" if turn.aside else ""


def texts_of(s, x):
    """Every text under a node, in order, as (node, part, tag, text): each turn's words, what the agent wrote, each tool
    call's input and output, what its subagent wrote and did (under that subagent's own calls' nodes), and the notes
    put into the turn. `x` is what Session.find gives: a stretch's turns (or a session's), a turn, or one call."""
    def call(c, tag):
        yield c.node, "input", tag, json.dumps(c.args, ensure_ascii=False)
        yield c.node, "output", tag, c.result
        for kind, y in (s.sub(c).items if c.has_sub and s.sub(c) else []):
            if kind == "text":
                yield c.node, "subagent", tag, y
            else:
                yield from call(y, tag)

    if isinstance(x, Call):
        yield from call(x, aside_tag(x.turn) if isinstance(x.turn, Turn) else "")  # a subagent's call has its turn too
        return
    for turn in x if isinstance(x, list) else [x]:
        tag = aside_tag(turn)
        yield turn.node, turn.who, tag, turn.words
        for kind, y in turn.items:
            if kind == "text":
                yield turn.node, "agent", tag, y
            else:
                yield from call(y, tag)
        for _, words in turn.notes:
            yield turn.node, "note", tag, words


def search(s, pattern, most=50):
    """The first match in each text of the session, with a little around it, each starting with its node and part.
    A pattern that isn't a regular expression is searched for as plain text (pattern_rx says so)."""
    rx, hits = pattern_rx(pattern)[0], []
    for node, part, tag, text in texts_of(s, s.turns):
        m = rx.search(text or "")
        if m:
            hits.append("%s %s%s: %s" % (node, part, tag, one_line(text[max(0, m.start() - 120):m.end() + 120], 300)))
    return hits[:most] + (["… and %d more" % (len(hits) - most)] if len(hits) > most else [])


AROUND = 200  # characters `open --find` shows on each side of a match


def find_in(s, node, pattern, around=AROUND, most=40):
    """Every match under a node, each with `around` characters of its text on either side on one line, starting with
    the node and part it is in (t12.3 output): the words around a match in a node too big to read whole, with no
    pipe into grep. A match inside the text shown for the one before is counted there. None if there is no such
    node."""
    x = s.find(node)
    if x is None:
        return None
    rx, note = pattern_rx(pattern)
    around, places, matches = max(0, around), [], 0
    for at, part, tag, text in texts_of(s, x):
        text, spans = text or "", []
        for m in rx.finditer(text):
            if m.end() == m.start():  # an empty match says nothing
                continue
            if spans and m.end() <= spans[-1][1]:  # already in the text shown around the one before
                spans[-1][2] += 1
            else:  # so no place is longer than a match and `around` on each side, however close they come
                spans.append([max(0, m.start() - around), min(len(text), m.end() + around), 1, m.start()])
        for a, b, n, first in spans:
            matches += n
            places.append("%s %s%s, at %d of %d characters%s: %s%s%s" % (
                at, part, tag, first, len(text), " (%d matches)" % n if n > 1 else "", "…" if a else "",
                " ".join(text[a:b].split()), "…" if b < len(text) else ""))
    if not places:
        return "\n".join(filter(None, [note, "nothing in %s matches %r" % (node, pattern)]))
    head = "%d match%s for %r in %s, %d characters around each:" % (
        matches, "" if matches == 1 else "es", pattern, node, around)
    more = ["… and %d more places: narrow the pattern, or look in one of the nodes above" % (len(places) - most)] \
        if len(places) > most else []
    return "\n".join(filter(None, [note, head])) + "\n" + "\n".join(places[:most] + more)


def prime(s, tokens=8000):
    """The opening message for a new session, in about `tokens` tokens (None: every turn). Returns what fold does."""
    intro = ("You are picking up work from an earlier Claude Code session (%s, in %s). Its whole history is kept. What "
             "follows is a folded view of it: a map of its stretches of work, then its last turns word for word. When "
             "something from the past matters, open the node it came from rather than guess:\n"
             "  %s open %s <node>   (add --find '<regex>' for only the words around each match in it)\n"
             "and search the whole history with:\n  %s search %s '<words or regex>'\n"
             "Files may have changed since, so read them fresh rather than trusting an old copy.\n\n"
             % (s.id[:8], short(s.cwd), ME, s.id[:8], ME, s.id[:8]))
    # the opening's last turns already hold the user's latest words; a resumed session's old commands are long gone
    stands = standing(s, words=False, running=False)
    intro += stands + "\n\n" if stands else ""
    text, *rest = fold(s, None if tokens is None else max(500, tokens - len(intro) // CHARS))
    return (intro + text, *rest)


FOLDED = "ctxtree folded this conversation in place of a compaction summary."  # how the in-place fold opens


def fold_in_place(s, tokens, kept=False, said=()):
    """What stands in for a compaction's summary when the plugin answers the compaction itself: this same session's
    folded view, so the conversation goes on from its own map and last turns, word for word, with nothing summarized
    away. The session and its log stay the ones they were, so every node still opens.

    `kept`: the conversation's newest messages stay after the fold exactly as they were, and `s` is the session up to
    where they begin. `said` is what was said while they were written that is not among them, as (who, when, words):
    a message delivered mid-turn is kept apart from the conversation's own rows, so the fold carries its words."""
    intro = (FOLDED + " Nothing of it is lost and nothing was "
             "summarized: what follows is a map of its stretches of work, then %s word for word, each tool "
             "call folded to one line. %sThe session and its log are the same as before. When something from earlier "
             "matters, open the node it came from rather than guess:\n"
             "  %s open %s <node>   (add --find '<regex>' for only the words around each match in it)\n"
             "and search the whole of it with:\n  %s search %s '<words or regex>'\n"
             "Files may have changed since they were read, so read them fresh. Then carry on from where %s the work.\n\n"
             % ("the turns up to its newest messages" if kept else "its last turns",
                "Its newest messages come after this one exactly as they were, tool results and all: the fold stops "
                "where they begin. " if kept else "", ME, s.id[:8], ME, s.id[:8],
                "those messages leave" if kept else "the last turn leaves"))
    stands = standing(s, words=False)  # the last turns below hold the user's latest words
    intro += stands + "\n\n" if stands else ""
    if said:  # capped as a whole: the log has every word, and search finds them
        each = max(300, 4000 // len(said))
        intro += ("Said while those newest messages were written, and not among them:\n%s\n\n" % "\n".join(
            "- %s, %s: %s" % ({"you": "the user", "peer": "another session"}.get(who, who), stamp(t),
                              words.strip() if len(words.strip()) <= each else
                              words.strip()[:each] + " [... `%s search %s` finds the rest]" % (ME, s.id[:8]))
            for who, t, words in said))
    return masked(intro + fold(s, None if tokens is None else max(500, tokens - len(intro) // CHARS))[0])


KEPT = 20000  # tokens of its newest messages a fold in place leaves whole, tool results and all
KEPT_SHARE = 4  # and never more than this fraction (a quarter) of what is being compacted: a compaction must shrink it


def kept_tokens(rows=()):
    """How much of the conversation's end a fold in place leaves whole: `kept = 30k` in the config, or CTXTREE_KEPT;
    0 leaves the fold alone. At most a quarter of the conversation being compacted (`rows`), so a small one still
    comes out smaller. As many of the newest whole turns as fit; of a turn too big, its newest part."""
    given = os.environ.get("CTXTREE_KEPT") or config_get("kept")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kK]?)", str(given or "").strip())
    most = int(float(m.group(1)) * (1000 if m.group(2) else 1)) if m else KEPT
    return min(most, sum(r["size"] for r in rows) // CHARS // KEPT_SHARE) if rows else most


def block_chars(x):
    """About how much of the window one block of a message takes, in characters (a picture counts as 6,000)"""
    if not isinstance(x, dict):
        return len(x) if isinstance(x, str) else 0
    kind = x.get("type")
    if kind == "text":
        return len(x.get("text") or "")
    if kind == "thinking":
        return len(x.get("thinking") or "")
    if kind == "tool_use":
        return len(json.dumps(x.get("input"), ensure_ascii=False)) + len(x.get("name") or "")
    if kind == "tool_result":
        c = x.get("content")
        return len(c) if isinstance(c, str) else sum(block_chars(y) for y in c) if isinstance(c, list) else 0
    return 6000 if kind in ("image", "document") else len(json.dumps(x, ensure_ascii=False))


def message_rows(path):
    """The conversation's own rows since the log's last compaction, oldest first: the transcript a compaction hook is
    handed. Each is a dict: its line and uuid, the reply it is a block of (`mid`: Claude Code writes a reply as one row
    for each block, tool results between them), its size in characters, the tool calls it makes (`uses`) and answers
    (`results`), whether it starts a turn (`begins`), and whether it is a `copy`: a row the last compaction kept,
    written again after it. Beside them, what was delivered mid-turn since (line, who, when, words): the log keeps
    those apart from the conversation's rows."""
    rows, said, cut = [], [], None
    for line_no, e in entries(path):
        if e.get("isSidechain"):
            continue
        kind, t = e.get("type"), when(e)
        if kind == "system" and e.get("subtype") == "compact_boundary":
            rows, said, cut = [], [], t
            continue
        q = queued(e)
        if q:
            said.append((line_no, q[0], t, q[1]))
        if kind not in ("user", "assistant"):
            continue
        message = e.get("message") if isinstance(e.get("message"), dict) else {}
        content = message.get("content")
        blocks = [x for x in content if isinstance(x, dict)] if isinstance(content, list) else []
        rows.append({
            "line": line_no, "uuid": e.get("uuid"), "kind": kind, "mid": message.get("id") if kind == "assistant" else None,
            "size": len(content) if isinstance(content, str) else sum(block_chars(x) for x in blocks),
            "uses": {x.get("id") for x in blocks if x.get("type") == "tool_use"},
            "results": {x.get("tool_use_id") for x in blocks if x.get("type") == "tool_result"},
            "begins": kind == "user" and bool(starter(e)), "copy": bool(cut and t and t < cut)})
    return rows, said


def kept_from(rows, handles, tokens):
    """Where the part of the conversation that a fold in place leaves whole begins: an index into `rows`
    (message_rows), or None to leave the fold alone. It takes as many of the newest whole turns as fit in `tokens`,
    and when the newest turn alone is too big, the newest part of it that fits. It begins on a row the hook can hand
    back (`handles`: the ids the engine gave it), at a turn's start or a reply's first block, and never parts a reply's
    blocks or a tool call from its result (the API refuses both), nor takes in a copy of an older row, nor a row of a
    turn set aside (`aside`): what stays whole begins after the last of those, and the fold holds its correction."""
    handles, room = set(handles or ()), tokens * CHARS
    if room <= 0:
        return None
    first = {}  # a reply's first row
    for i, r in enumerate(rows):
        if r["mid"]:
            first.setdefault(r["mid"], i)
    floor = max((i + 1 for i, r in enumerate(rows) if r["copy"] or r.get("aside")), default=0)
    size, uses, owed, low = 0, set(), set(), len(rows)  # owed: results in the part whose calls are before it
    turn = part = None
    for i in range(len(rows) - 1, floor - 1, -1):
        r = rows[i]
        size += r["size"]
        if size > room:
            break
        uses |= r["uses"]
        owed = (owed | r["results"]) - uses
        low = min(low, first.get(r["mid"], i))
        if owed or low < i or r["uuid"] not in handles:
            continue
        if r["begins"]:
            turn = i
        elif r["kind"] == "assistant":
            part = i
    return turn if turn is not None else part


def inplace_file(sid):
    return os.path.join(state_dir(), "inplace-%s.json" % str(sid)[:8])


def inplace(sid):
    """What is known of the fold in place in one session: {"ready": when the plugin's hooks module said it is loaded
    there, "folded": when it last folded, "tokens": about what that left; and of the size it folds at by itself
    (fold_told): "told": the size the module was last told, "shift": how many tokens over the size that was,
    "left": the window of the first request after its last fold, "since": 1 from a fold to the next turn's end},
    or {}"""
    try:
        with open(inplace_file(sid), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def inplace_note(sid, **what):
    """Add to what is known of the fold in place in a session. A note that can't be written is let go: it must never
    cost a compaction its fold, or a hook its answer."""
    m = {k: v for k, v in dict(inplace(sid), **what).items() if v is not None}
    try:
        write_whole(inplace_file(sid), json.dumps(m))
    except OSError:
        pass
    return m


# The rows a fold in place keeps, as Claude Code 2.1.340 writes them after the fold's compact_boundary, and what that
# does to a resume. The hooks module hands the engine back its own messages for the turns it keeps (hooks/register.ts,
# session.compact), and the engine writes each again, under a new uuid, with two links still to where it came from:
# a kept tool result's parentUuid (and sourceToolAssistantUUID) names the tool call before the boundary, not the kept
# copy of it; and a kept reply's message.id is its original's. `claude --resume` walks parentUuid back from the newest
# row: on a small log it follows the old link past the boundary and rebuilds the whole conversation from before the
# fold; on one past about 5 MB (where the rows before the boundary aren't read) the walk breaks there, and the fold
# and the kept turns before it are lost. And it merges rows that share a message.id, so a kept reply comes back with
# its original's blocks twice. The live session is not touched by any of it: the engine holds its messages in memory.
# fold_mend puts both right in the log, from the outside, once the fold's rows are written: each such tool result
# is pointed at the kept copy of its call, and each kept reply given an id of its own, the same length.
# It goes once Claude Code writes a fold's kept messages linked to the row before them, with ids of their own.
MEND_FOR = 86400  # seconds: how long after a fold its rows are looked for, at each hook, before it is let go
MEND_ID = re.compile(rb"[A-Za-z0-9_-]+")
MEND_TAIL = 12  # the characters of a kept reply's id made fresh: the rest of it stays
MEND_NEAR = 5  # seconds: a compaction row this close to a fold's hook is that fold's own
MEND_LOCK = 5.0  # seconds a mender waits for another to finish (mend_lock)


def mend_id(mid, salt, taken):
    """An id for a kept reply: as long as its original, the same up to its last 12 characters (or all but its first
    4), and not in `taken` (what was read of the log before the fold's boundary: the rows after it are not looked in,
    since a mend's own earlier writes are there, and 12 characters of a hash meet an id about once in 10^21). The same
    for every row of that reply and every process that works it out (from the boundary's uuid), as long as `taken`
    is; fold_mend takes the one the journal holds first (mend_known). None for an id with fewer than 4 characters to
    make anew: one exactly as long can't be had."""
    keep = max(4, len(mid) - MEND_TAIL)
    if len(mid) - keep < 4:
        return None
    for n in range(100):
        digest = hashlib.sha256(("%s %s %d" % (salt, mid, n)).encode("utf-8")).digest()
        tail = "".join("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"[b % 62] for b in digest)
        fresh = mid[:keep] + tail[:len(mid) - keep]
        if fresh != mid and fresh.encode("ascii") not in taken:
            return fresh
    return None


def mend_patch(line, row, key, old, new, inside=None):
    """Where in a row's line the string value `old` of `key` (in `row`, or in row[inside]) is: (start, end) of its
    bytes, such that writing `new` there leaves the line reading as the row with that one value changed; or None"""
    want = json.loads(json.dumps(row))
    (want[inside] if inside else want)[key] = new
    for m in re.finditer(rb'"%s"\s*:\s*"(%s)"' % (re.escape(key.encode()), re.escape(old.encode())), line):
        a, b = m.span(1)
        try:
            if json.loads(line[:a] + new.encode("ascii") + line[b:]) == want:
                return a, b
        except ValueError:
            continue
    return None


def mend_originals(f, end, ids, oldest):
    """Of the kept replies' ids `ids`, those an assistant row before byte `end` (the fold's boundary) of an open log
    has; and the bytes read for them. Read back from `end`, one row at a time, until each id is found, or until a row
    older than `oldest` (the oldest kept row's time: the originals are newer) that no compaction is between, or a
    compaction older than that: not the rest of the log. Past a compaction, rows older than `oldest` may be what it
    kept (written after it with their old times), and the read goes on: to the log's start only where a fold keeps
    a turn an earlier fold kept too, and that turn's original is not in the log."""
    pos, buf, seen, found, crossed, size = end, b"", 0, set(), False, 1 << 16
    while pos and found != ids:
        step, size = min(size, pos), min(size * 2, 1 << 20)  # they are near: 64 KB first, then more
        pos -= step
        f.seek(pos)
        buf = f.read(step) + buf
        rows = buf.split(b"\n")[:-1]
        whole = rows if not pos else rows[1:]  # the first may begin before what is read
        for k in range(len(whole) - 1 - seen, -1, -1):
            try:
                e = json.loads(whole[k])
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("isSidechain"):
                continue
            t, message = when(e), e.get("message") if isinstance(e.get("message"), dict) else {}
            if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
                if t and t < oldest:
                    return found, buf[len(buf) - sum(len(x) + 1 for x in whole[k:]):]
                crossed = True
            elif e.get("type") == "assistant" and isinstance(message.get("id"), str) and message["id"] in ids:
                found.add(message["id"])
                if found == ids:
                    return found, buf[len(buf) - sum(len(x) + 1 for x in whole[k:]):]
            elif e.get("type") in ("user", "assistant") and t and t < oldest and not crossed:
                return found, buf[len(buf) - sum(len(x) + 1 for x in whole[k:]):]
        seen = len(whole)
    return found, buf


def fold_mend(path, write=True, since=0, upto=None):
    """Put right, in place, the rows after a log's last compact_boundary that a fold in place kept (see above): each
    tool result whose parent is a row before the boundary is pointed at the row after it that holds its tool call,
    and each reply after it whose message.id a reply before it has is given an id of its own. Only the bytes of those
    values change, each for one exactly as long: nothing after them moves, the log's size stays, and Claude Code,
    which only ever appends to it, is not disturbed. Only whole lines are read; each value is read again just before
    it is written, and nothing is written unless all of them are still as they were read, and the journal has them
    (mend_write). One mender at a time, from its read to its write (mend_lock).
    What is read: from the end back to the last boundary (only as far back as `since`: a fold's start hook notes the
    log's size, and its boundary comes after it), then on to the end; and where the fold kept replies, back from the
    boundary as far as their originals (mend_originals). Not the rest of the log. With `upto`, the log is read as if it
    ended there: an earlier fold's rows, the next fold's boundary beginning at `upto`.
    Returns {"links": tool results pointed anew, "ids": rows of kept replies given an id, "left": stale links it could
    not mend, "at": the boundary's time, "offset": where it begins, "read": bytes read, "settled": whether a row Claude
    Code wrote after the fold's kept rows is in the log (they are all there then)}; None where the log holds no
    compaction (none past `since`)."""
    with mend_lock() if write else contextlib.nullcontext(), open(path, "rb") as f:
        cut = last_compaction_at(f, since, upto)
        if cut is None:
            return None
        f.seek(cut)
        data = f.read() if upto is None else f.read(upto - cut)
        data = data[:data.rfind(b"\n") + 1]  # a row still being written is left alone
        if not data:
            return None
        boundary = json.loads(data[:data.index(b"\n")])  # last_compaction_at read it as one
        rows, off = [], cut
        for line in data.split(b"\n")[:-1]:
            try:
                e = json.loads(line)
            except ValueError:
                e = None
            if isinstance(e, dict) and not e.get("isSidechain"):
                rows.append((off, line, e))
            off += len(line) + 1
        salt, b_at = str(boundary.get("uuid") or cut), when(boundary)
        copies = [i for i, (_, _, e) in enumerate(rows) if b_at and (when(e) or b_at) < b_at]
        kept = {m["id"] for i in copies for e in [rows[i][2]] for m in [e.get("message")]
                if e.get("type") == "assistant" and isinstance(m, dict) and isinstance(m.get("id"), str)}
        dup, before = mend_originals(f, cut, kept, min(when(rows[i][2]) for i in copies)) if kept else (set(), b"")
        after = {e["uuid"] for _, _, e in rows if isinstance(e.get("uuid"), str)}
        holds = {}  # tool_use id: the row after the boundary that holds that call
        for _, _, e in rows:
            content = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
            if e.get("type") == "assistant" and isinstance(content, list):
                for x in content:
                    if isinstance(x, dict) and x.get("type") == "tool_use" and isinstance(x.get("id"), str):
                        holds.setdefault(x["id"], e.get("uuid"))
        # One original id, one fresh id: what a mend before this one wrote for a kept reply (one pass may read only its
        # first rows, while Claude Code is still writing them), or else what mend_id works out from the boundary.
        fresh, patches, links, ids, left = mend_known(path, cut, upto, dup) if dup else {}, [], 0, 0, 0
        for off, line, e in rows:
            message = e.get("message") if isinstance(e.get("message"), dict) else {}
            content, parent = message.get("content"), e.get("parentUuid")
            if isinstance(parent, str) and parent not in after:
                uses = [x.get("tool_use_id") for x in content if isinstance(x, dict) and x.get("type") == "tool_result"] \
                    if e.get("type") == "user" and isinstance(content, list) else []
                to = holds.get(uses[0]) if uses and isinstance(uses[0], str) else None
                spans = []
                if isinstance(to, str) and len(to) == len(parent) and to.isascii():
                    spans.append(mend_patch(line, e, "parentUuid", parent, to))
                    if spans[0] and e.get("sourceToolAssistantUUID") == parent:  # read in the line as mended so far
                        a, b = spans[0]
                        spans.append(mend_patch(line[:a] + to.encode("ascii") + line[b:], dict(e, parentUuid=to),
                                                "sourceToolAssistantUUID", parent, to))
                if spans and all(s and s[1] - s[0] == len(to) for s in spans):  # the same bytes long, or none of it
                    patches += [(off + a, line[a:b], to.encode("ascii")) for a, b in spans]
                    links += 1
                else:
                    left += 1
            # Every row of a kept reply after the boundary takes the one id: its copies (rows timed before the
            # boundary), and any newer row of the same reply, which a resume would otherwise read as another one.
            mid = message.get("id")
            if e.get("type") != "assistant" or not isinstance(mid, str) or mid not in dup:
                continue
            if mid not in fresh:
                fresh[mid] = mend_id(mid, salt, before) if MEND_ID.fullmatch(mid.encode("utf-8")) else None
            if fresh[mid]:
                span = mend_patch(line, e, "id", mid, fresh[mid], inside="message")
                if span and span[1] - span[0] == len(fresh[mid]):
                    patches.append((off + span[0], line[span[0]:span[1]], fresh[mid].encode("ascii")))
                    ids += 1
        settled = bool(copies) and any(when(e) and when(e) >= b_at for _, _, e in rows[copies[-1] + 1:])
        out = {"links": links, "ids": ids, "left": left, "at": b_at, "offset": cut, "read": len(data) + len(before),
               "settled": settled}
        if write and patches:
            mend_write(path, patches)
    return out


def mend_journal():
    """Every value ctxtree has written into a Claude Code log (fold_mend, mend_undo), one JSON row each: {"t": when,
    "log": the log, "at": its byte offset there, "old": the bytes it overwrote, "new": the bytes it wrote (both as
    latin-1 text: byte for byte), "undo": true for a mend undone}; and {"t", "log", "at", "void": true} where what was
    written went to a file the log's path no longer named (mend_write). `ctxtree mend --undo` puts the old bytes back."""
    return os.path.join(state_dir(), "mend-journal.jsonl")


def mend_records(path):
    """The journal's rows for one log, in the order written; those it can't read are left out"""
    log, out = os.path.realpath(path), []
    try:
        with open(mend_journal(), encoding="utf-8") as j:
            lines = j.read().splitlines()
    except OSError:
        return out
    needle = json.dumps(log)  # as each row writes it: rows of other logs aren't parsed
    for line in lines:
        if needle not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("log") == log and isinstance(r.get("at"), int) and (r.get("void") or (
                isinstance(r.get("old"), str) and isinstance(r.get("new"), str))):
            out.append(r)
    return out


def mend_known(path, cut, upto, ids):
    """The fresh id a mend wrote for each kept reply's id in `ids` among one fold's rows (from byte `cut` to `upto`, or
    to the end), as the journal has it"""
    out = {}
    for r in mend_records(path):
        if not r.get("undo") and not r.get("void") and cut <= r["at"] < (upto if upto is not None else float("inf")) \
                and r["old"] in ids and len(r["new"]) == len(r["old"]) and MEND_ID.fullmatch(r["new"].encode("utf-8")):
            out.setdefault(r["old"], r["new"])
    return out


def mend_note(rows):
    """Add rows to the journal, on disk before it returns: nothing it could not record is written in a log"""
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)  # no CRLF on Windows
    with os.fdopen(os.open(mend_journal(), flags, 0o600), "ab") as j:
        j.write("".join(json.dumps(r) + "\n" for r in rows).encode("ascii"))
        j.flush()
        os.fsync(j.fileno())


@contextlib.contextmanager
def mend_lock(wait=None):
    """One mender at a time on this machine (a hook's, the one a fold leaves waiting, the command's), from its read of a
    log to its write: a lock on a file in the state folder, which the system lets go however its holder ends. flock
    on Linux and macOS; msvcrt.locking on Windows (a byte of the file, past its end as it is empty). OSError where
    another holds it past `wait` seconds (MEND_LOCK): a mend is quick, and the next hook mends instead."""
    fd, locked = os.open(os.path.join(state_dir(), "mend.lock"), os.O_RDWR | os.O_CREAT, 0o600), False
    try:
        end = time.time() + (MEND_LOCK if wait is None else wait)
        while not locked:
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError:
                if time.time() >= end:
                    raise
                time.sleep(0.05)
        yield
    finally:
        if locked and os.name == "nt":  # let go now, not when Windows gets to it after the close
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)  # and with it flock's lock


def mend_write(path, patches, undo=False):
    """Write each (offset, old bytes, new bytes) of `patches` into a log, in place, once every old one still reads
    there, each new one is as long as its old one, and the journal holds them all, on disk: nothing it could not record
    first is written. The file written is the one the path names, before and after: where the path was moved to
    another file meanwhile, the journal says that what was written is not in the log (ValueError)."""
    if any(len(new) != len(old) for _, old, new in patches):
        raise ValueError("left as it was: a mend of %s would have changed its size" % short(path, 80))
    log = os.path.realpath(path)
    with open(path, "r+b") as f:  # not "a" and not "w": nothing is appended, nothing cut

        def same():
            try:
                return os.path.samestat(os.fstat(f.fileno()), os.stat(path))
            except OSError:
                return False
        for at, old, _ in patches:
            f.seek(at)
            if f.read(len(old)) != old:
                raise ValueError("left as it was: %s changed while it was being read" % short(path, 80))
        if not same():
            raise ValueError("left as it was: %s was replaced while it was being read" % short(path, 80))
        t = round(time.time(), 3)
        mend_note([dict({"t": t, "log": log, "at": at, "old": old.decode("latin-1"), "new": new.decode("latin-1")},
                        **({"undo": True} if undo else {})) for at, old, new in patches])
        for at, _, new in patches:
            f.seek(at)
            f.write(new)
        f.flush()
        if not same():
            mend_note([{"t": t, "log": log, "at": at, "void": True} for at, _, _ in patches])
            raise ValueError("%s was replaced while it was being mended: what was written went to the file it replaced, "
                             "and the journal says so" % short(path, 80))


def mend_undo(path, write=True):
    """Put back, in a log, the bytes each mend overwrote there (the journal's latest record for each place): where
    the bytes it wrote still read, with the same checks as a mend, and journaled the same way. A place that reads as
    it did before the mend already is left; one that reads as neither leaves the whole log as it is (ValueError).
    A place whose write the journal says went to another file is not looked at. Returns how many values are put back."""
    with mend_lock() if write else contextlib.nullcontext():
        last = {}
        for r in mend_records(path):
            if r.get("void"):
                last.pop(r["at"], None)
            elif not r.get("undo"):
                last[r["at"]] = r
        patches = []
        with open(path, "rb") as f:
            for at, r in sorted(last.items()):
                old, new = r["old"].encode("latin-1"), r["new"].encode("latin-1")
                f.seek(at)
                here = f.read(len(new))
                if here == new:
                    patches.append((at, new, old))
                elif here != old:
                    raise ValueError("left as it was: %s holds something else at byte %d than what a mend wrote there "
                                     "or found" % (short(path, 80), at))
        if write and patches:
            mend_write(path, patches, undo=True)
    return len(patches)


MEND_WAIT = 60  # seconds a mender started at a compaction's start hook waits for the fold's rows


def mend_later(path, sid):
    """Start a mender of its own (`mend --wait`) that outlives the hook starting it (detach); where the job it is in
    lets none go, it ends with the hook, and the next hook mends instead. It is told the session whose note it reads,
    not left to work it out from the log's name."""
    return detach([sys.executable, os.path.abspath(__file__), "mend", "--sid", sid, "--wait", str(MEND_WAIT), path])


def detach(cmd, env=None):
    """Start a process of ctxtree's own that outlives the hook starting it. On POSIX, in a session of its own. On
    Windows, a detached process with no console and a process group of its own, and out of the job its parent is in
    where that job lets it go: libuv's, which Claude Code's hooks run in, lets a hook's own children go by themselves;
    one that lets none go (OSError) ends the process with its parent. Its folder is the home folder: on Windows a
    process's folder can't be deleted, and no project's is held by it. env None: the hook's own."""
    how = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
           "cwd": os.path.expanduser("~"), "env": env}
    if os.name != "nt":
        return subprocess.Popen(cmd, start_new_session=True, **how)
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **how)
    except OSError:
        return subprocess.Popen(cmd, creationflags=flags, **how)


# Keep-warm. A subscription's prompt cache lives an hour after it is last read; a session left longer writes its whole
# window to the cache again when it is next asked anything, at the price of a one-hour write (twice that of input).
# A throwaway copy of the session (`claude -p --resume <id> --fork-session --no-session-persistence`), run inside the
# hour, reads the cache (about a fortieth of that) and so keeps it alive another hour; the session itself is untouched.
# The copy runs no hooks (warm_settings): a Stop hook that sends it back makes it ask again, and that ask reads back
# what the first wrote, so a ping that found the cache lapsed read as one that found it warm.
KEEPWARM_ENV = "CTXTREE_KEEPWARM"  # set on a keeper's copy: ctxtree's hooks there do nothing (no keeper of a keeper)
WARM_HOOKS_OFF = {"disableAllHooks": True}  # the copy's settings, on top of its own: hooks aren't in what it sends first
WARM_HOURS = 2.0      # how long after each turn a session is kept warm, unless `warm --auto` or CTXTREE_WARM say
WARM_WAITING = 12 * 3600  # seconds after its request a turn that waits on a tool call is kept warm, where that is longer
# (warm_limit): a permission prompt nobody has answered yet. One ping costs about a seventeenth of writing the whole
# window again (165k tokens on Opus 5.5, 2026-12-21: $0.07 and $1.16), and the turn goes on with that window as soon as
# the prompt is answered; a session that sat 9 hours at one, kept 2, wrote 144k when it went on
WARM_EVERY = 55 * 60  # seconds of quiet before a ping: inside the hour the cache lives
WARM_NAP = 300        # the longest single sleep: the clock is read after each, so a machine that slept is seen
WARM_STALE = 900      # a keeper's mark this long past the wake it gave is taken for one that is gone
WARM_READ = 0.9       # a ping that reads less than this share of the window from the cache found it lapsed already
WARM_ASK = "Automated cache check. Reply with only the word ok and use no tools."
WARM_DROP = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID")  # the session that started
# the keeper says these of itself, and the copy is not that session


def warm_dir():
    d = os.path.join(state_dir(), "keepwarm")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def warm_value(value):
    """Hours from `--auto`, `--hours` or CTXTREE_WARM: a number of hours, or off (0). ValueError for anything else"""
    if str(value).strip().lower() == "off":
        return 0.0
    hours = float(value)
    if not 0 <= hours < float("inf"):
        raise ValueError("hours are a number from 0 up, or off, not %r" % value)
    return hours


def warm_auto_from():
    """warm_auto's hours, and what they come from: "CTXTREE_WARM", "config" (the saved `warm --auto`) or "default"
    (one that can't be read is passed over, as warm_auto passes it over)"""
    for source, value in (("CTXTREE_WARM", os.environ.get("CTXTREE_WARM")), ("config", config_get("keepwarm"))):
        if value:
            try:
                return warm_value(value), source
            except ValueError:
                pass
    return WARM_HOURS, "default"


def warm_auto():
    """Hours each session is kept warm after each turn: CTXTREE_WARM, then the saved `warm --auto`, then 2. 0: off"""
    return warm_auto_from()[0]


def warm_auto_line():
    """The automatic window in a line, with what it comes from (`warm --auto` alone, and the first line of `warm`)"""
    hours, source = warm_auto_from()
    return "Each session is kept warm %s, from %s. Change it with: %s warm --auto <hours|off>" % (
        "for %g hours after each turn" % hours if hours else "by no one: keep-warm is off",
        {"CTXTREE_WARM": "CTXTREE_WARM", "config": short(config_path(), 120)}.get(source, "the default"), YOU)


def warm_own(sid):
    """A session's own hours (`warm <session> --hours`), or None"""
    try:
        with open(os.path.join(warm_dir(), sid + ".json"), encoding="utf-8") as f:
            hours = json.load(f).get("hours")
        if isinstance(hours, (int, float)) and not isinstance(hours, bool) and 0 <= hours < float("inf"):
            return float(hours)
    except (OSError, ValueError, AttributeError):
        pass
    return None


def warm_hours(sid):
    """Hours this session is kept warm after each turn: its own (`warm <session> --hours`), else warm_auto"""
    own = warm_own(sid)
    return warm_auto() if own is None else own


def warm_journal(row):
    """A line for a later report: each ping's reads, writes and cost, and why each keeper stopped"""
    with open(os.path.join(warm_dir(), "journal.jsonl"), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row) + "\n")


def pid_alive(pid):
    """Whether a process runs with this id (on Windows by its exit code: os.kill there would end it)"""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
    except PermissionError:
        return True
    except (OSError, ValueError, OverflowError):
        return False
    return True


def keeper_mark(sid):
    return os.path.join(warm_dir(), sid + ".keeper")


def keeper_seen(sid, now):
    """The id of the keeper running for a session, or None: its mark names a live process, and the wake it gave is
    not long past (a process that took a gone keeper's id doesn't hold the session)"""
    try:
        with open(keeper_mark(sid), encoding="utf-8") as f:
            mark = json.load(f)
        pid, wake = int(mark["pid"]), float(mark["wake"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return pid if now <= wake + WARM_STALE and pid_alive(pid) else None


def keeper_claim(sid, now, pid):
    """Take the session for this keeper (its mark, made new) unless another keeper holds it. A mark whose keeper is
    gone is taken over. Two keepers that start at once and both take it are sorted at their first wake (keeper_mine)."""
    for _ in range(2):
        try:
            fd = os.open(keeper_mark(sid), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            held = keeper_seen(sid, now)
            if held is not None and held != pid:
                return False
            with contextlib.suppress(OSError):
                os.remove(keeper_mark(sid))
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": pid, "wake": now}, f)
        return True
    return False


def keeper_note(sid, pid, wake):
    """The keeper's mark again, with the time it next wakes"""
    tmp = "%s.%d" % (keeper_mark(sid), pid)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"pid": pid, "wake": wake}, f)
        os.replace(tmp, keeper_mark(sid))
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def keeper_mine(sid, pid):
    try:
        with open(keeper_mark(sid), encoding="utf-8") as f:
            return json.load(f).get("pid") == pid
    except (OSError, ValueError, AttributeError):
        return False


def keeper_start(path, sid):
    """Start a keeper for a session (`warm --keeper`), detached from the hook or command starting it, without the
    variables that say which Claude Code session started it: the copy it runs is a run of its own"""
    env = {k: v for k, v in os.environ.items() if k not in WARM_DROP}
    return detach([sys.executable, os.path.abspath(__file__), "warm", "--keeper", "--sid", sid, path], env=env)


def warm_after_turn(event, now):
    """At a turn's end (the Stop hook), and as a turn stops at a permission prompt (the Notification hook, for a session
    whose keeper had stopped before the turn began): a keeper for the session, unless keep-warm is off for it, a program
    runs it, or its keeper runs already (it reads the log again as it wakes, so this turn starts its count over). The
    log is not read here: the keeper does that."""
    path = str(event.get("transcript_path") or "")
    sid = str(event.get("session_id") or os.path.basename(path)[:-len(".jsonl")])
    if not path.endswith(".jsonl") or not re.fullmatch(r"[0-9A-Za-z-]{6,}", sid) or machine_run():
        return None
    if not warm_hours(sid) or warm_never_seen(sid, now) or keeper_seen(sid, now) is not None or not os.path.isfile(path):
        return None
    return keeper_start(path, sid)


WARM_NEVER_FOR = 12 * 3600  # how long the Stop hook takes a keeper's "can't be warmed" at its word


def warm_never_note(sid, why, now):
    """Note that a session can't be warmed, so its turns' ends start no keeper for a while: only for what lasts (an
    API key's cache, a program's run, a folder gone). Not stale links, which the mend after a fold puts right at a
    later hook, nor a log with no reply yet."""
    if not why.startswith(("a 5-minute cache", "not an interactive session", "its folder is gone")):
        return
    with contextlib.suppress(OSError):
        write_whole(os.path.join(warm_dir(), sid + ".never"), json.dumps({"t": round(now), "why": why}))


def warm_never_seen(sid, now):
    try:
        return now - os.path.getmtime(os.path.join(warm_dir(), sid + ".never")) < WARM_NEVER_FOR
    except OSError:
        return False


def warm_let_go(sid):
    """A session /clear left: nobody is in it to come back to, so its keeper leaves as it next wakes (its mark gone)"""
    if sid and re.fullmatch(r"[0-9A-Za-z-]{6,}", str(sid)):
        with contextlib.suppress(OSError):
            os.remove(keeper_mark(str(sid)))


def warm_read(path):
    """What a keeper reads of a session's log: its newest reply's time and window, how long the cache that reply left
    lives, when anything was last said there (a message sent reads the cache too, before its reply is written), its
    model, folder and entrypoint. None where there is no reply since the log's last compaction."""
    last = last_request(path)
    if not last:
        return None
    info = tail(path)
    return {"t": last[0], "active": max(last[0], info["last"] or 0), "window": info["window"] or last[1],
            "life": last[2], "model": info["model"],
            "cwd": info["cwd"], "entrypoint": info["entrypoint"], "waiting": turn_waits(path)}


def turn_waits(path, size=262144):
    """Whether a session's turn waits on a tool call: its newest request asked for one whose result isn't in the log.
    A permission prompt nobody has answered reads so (tried on 2.1.340: the log ends on the call; No or Esc writes its
    result and an interrupt after it), as does a subagent that runs long. A request's calls can be written over several
    rows, with results between them, so every row of the newest request is read."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        end = f.tell()
        f.seek(max(0, end - size))
        chunk = f.read().decode("utf-8", "replace").split("\n")  # not splitlines: a message can hold U+2028
    done, newest = set(), None
    for n, line in enumerate(reversed(chunk[1:] if end > size else chunk)):  # a cut chunk's first line is half a line
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain") or e.get("type") not in ("user", "assistant"):
            continue
        message = e.get("message") if isinstance(e.get("message"), dict) else {}
        content = message.get("content")
        blocks = [x for x in content if isinstance(x, dict)] if isinstance(content, list) else []
        if e.get("type") == "user":
            results = {x.get("tool_use_id") for x in blocks if x.get("type") == "tool_result"}
            if results and not text_of(content).startswith("[Request interrupted"):
                done |= results
                continue
            if ends_on_answer(e) is None:
                continue
            return False  # a prompt or an interrupt: no call waits
        if message.get("model") == "<synthetic>":
            return False
        mid = message.get("id") or ("row", n)
        if newest is not None and mid != newest:
            return False  # the request before it: every call of the newest one has its result
        newest = mid
        if any(x.get("id") not in done for x in blocks if x.get("type") == "tool_use"):
            return True
    return False


def session_held(sid):
    """Whether a Claude Code running now holds this session: its record of the session it runs (sessions/<pid>.json
    beside its projects, which it removes as it exits; tried on 2.1.340) names it, and that process is alive"""
    d = os.path.join(os.path.dirname(ROOT), "sessions")
    try:
        names = [x for x in os.listdir(d) if x.endswith(".json")]
    except OSError:
        return False
    for name in names:
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                r = json.load(f)
            if r.get("sessionId") == sid and pid_alive(int(r["pid"])):
                return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return False


def warm_limit(seen, sid, hours):
    """Seconds after a session's newest request that it is kept warm: its hours, or WARM_WAITING where that is longer and
    the turn waits on a tool call in a Claude Code still running. A session whose Claude Code has gone is left to its
    hours: its log ends on the same call, and nobody may come back to it."""
    if seen.get("waiting") and WARM_WAITING > hours * 3600 and session_held(sid):
        return WARM_WAITING
    return hours * 3600


def warm_pinged(sid, size=65536):
    """When a keeper last pinged this session, by keep-warm's journal (its newest lines), or None. A ping's copy reads
    the session's cache or writes it again, so the cache lives a lifetime past the ping either way, and a fold or a
    status that reads only the session's own log would take it for lapsed an hour early."""
    path = os.path.join(state_dir(), "keepwarm", "journal.jsonl")
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(0, end - size))
            lines = f.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return None
    for line in reversed(lines[1:] if end > size else lines):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("session") != sid or "read" not in r:
            continue
        if isinstance(r.get("t"), (int, float)) and not isinstance(r.get("t"), bool):
            return float(r["t"])
    return None


def warm_never(path, seen):
    """Why a session is not to be pinged at all, or None"""
    if os.environ.get(KEEPWARM_ENV):
        return "inside a keeper's copy"
    if seen["entrypoint"] != "cli":
        return "not an interactive session"
    if seen["life"] == CACHE_SHORT:
        return "a 5-minute cache (an API key's): a ping each 4 minutes would cost more than it saves"
    if not seen["model"]:
        return "no model in its log"
    if not seen["cwd"] or not os.path.isdir(seen["cwd"]):
        return "its folder is gone"
    if stale_links(path) > 0:  # a copy resumed from this log would be warmed on what came before the fold
        return "stale links after a fold"
    return None


def warm_settings():
    """The copy's settings file (WARM_HOOKS_OFF), named by its path: JSON on the command line loses its quotes where
    `claude` is a .cmd file. Written only where it isn't there as it should be, and in one step (keepers run at once)."""
    path = os.path.join(warm_dir(), "ping-settings.json")
    want = json.dumps(WARM_HOOKS_OFF)
    with contextlib.suppress(OSError, ValueError), open(path, encoding="utf-8") as f:
        if f.read() == want:
            return path
    tmp = "%s.%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(want)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    return path


def warm_ping(sid, seen):
    """Run the throwaway copy once: ({read, write, input, output, usd, first}, None), or (None, why it failed). The
    tokens and usd are the whole run's; `first` is what its first request read from the cache, the one that finds the
    session's cache warm or not (a later one, where the model used a tool anyway, reads back what the first wrote)."""
    exe = shutil.which("claude")
    if not exe:
        return None, "claude isn't on the PATH"
    try:
        settings = warm_settings()
    except OSError as e:
        return None, "the copy's settings can't be written: %s" % (str(e)[:200] or type(e).__name__)
    cmd = [exe, "-p", "--resume", sid, "--fork-session", "--no-session-persistence", "--permission-mode", "plan",
           "--settings", settings, "--model", seen["model"], "--output-format", "stream-json", "--verbose", WARM_ASK]
    env = {k: v for k, v in os.environ.items() if k not in WARM_DROP}
    env[KEEPWARM_ENV] = "1"
    try:
        r = subprocess.run(cmd, cwd=seen["cwd"], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "claude failed: %s" % (str(e)[:200] or type(e).__name__)
    said, first, plain = None, None, []
    for line in (r.stdout or "").split("\n"):  # not splitlines: JSON.stringify leaves U+2028, U+2029 and U+0085 raw
        try:
            e = json.loads(line)
        except ValueError:
            plain += [line.strip()] if line.strip() else []
            continue
        if not isinstance(e, dict):
            continue
        m = e.get("message")
        if e.get("type") == "result":
            said = e
        elif first is None and e.get("type") == "assistant" and isinstance(m, dict) and isinstance(m.get("usage"), dict):
            first = m["usage"]
    if r.returncode or said is None or said.get("is_error"):  # said with its own words where it gave a result: the
        told = said and (said.get("result") or said.get("subtype"))  # stream's head is the init line, not the error
        told = str(told) if told else " ".join([r.stderr or ""] + plain)
        return None, "claude failed (exit %s): %s" % (r.returncode, one_line(told, 200))
    num = lambda u, k: u.get(k) if isinstance(u.get(k), int) and not isinstance(u.get(k), bool) else 0
    u = said.get("usage") if isinstance(said.get("usage"), dict) else {}
    got = {"read": num(u, "cache_read_input_tokens"), "write": num(u, "cache_creation_input_tokens"),
           "input": num(u, "input_tokens"), "output": num(u, "output_tokens")}
    got["first"] = num(first, "cache_read_input_tokens") if first is not None else got["read"]
    usd = said.get("total_cost_usd")  # claude's own figure, kept as it said it; warm_ledger prices from the tokens
    got["usd"] = usd if isinstance(usd, (int, float)) and not isinstance(usd, bool) else warm_cost(got, seen["model"])
    return got, None


def warm_cost(r, model):
    """What a ping cost at list price, from its tokens; None for a model ctxtree has no prices for. A resumed run's
    total_cost_usd can carry the whole session's cost over into it: 0.3.13 journaled $339.20 for a ping whose tokens
    cost $0.15."""
    p = prices(model)
    return (r["input"] * p[0] + r["output"] * p[1] + r["read"] * p[2] + r["write"] * p[4]) / 1e6 if p else None


def keep_warm(path, sid, now=time.time, sleep=time.sleep, pid=None):
    """A keeper: one a session, left running by the Stop hook or `warm`. It sleeps until 55 minutes after the later
    of the session's newest reply and its own last ping, reads the log again (a newer reply: the session is in use,
    and the count starts over), and pings: runs the throwaway copy, which reads the cache and so keeps it. Each ping
    is journaled. It stops at the deadline (the session's hours after its newest reply; up to WARM_WAITING while the
    turn waits on a tool call, warm_limit), at a ping that finds the
    cache lapsed already, when claude fails or isn't found, when keep-warm is turned off, and when a /clear leaves
    the session (warm_let_go); it never pings a
    session warm_never rules out. Returns why it stopped."""
    pid = pid or os.getpid()
    if os.environ.get(KEEPWARM_ENV):
        return "inside a keeper's copy"
    if not keeper_claim(sid, now(), pid):
        return "a keeper runs already"
    try:
        why = warm_loop(path, sid, now, sleep, pid)
    finally:
        if keeper_mine(sid, pid):
            with contextlib.suppress(OSError):
                os.remove(keeper_mark(sid))
    if why != "replaced":
        with contextlib.suppress(OSError):
            warm_journal({"t": round(now()), "session": sid, "stopped": why})
    return why


def warm_loop(path, sid, now, sleep, pid):
    """The keeper's passes. The log is read again only where it changed since the last pass (its size and time)."""
    pinged, seen, read = 0.0, None, None
    while True:
        if not keeper_mine(sid, pid):  # another keeper took it, or the session was cleared (warm_let_go)
            return "replaced" if os.path.exists(keeper_mark(sid)) else "let go"
        hours = warm_hours(sid)
        if not hours:
            return "off"
        try:
            st = os.stat(path)
            if (st.st_size, st.st_mtime) != read:
                seen, read = warm_read(path), (st.st_size, st.st_mtime)
                why = warm_never(path, seen) if seen else "no reply to keep"
                if why:
                    warm_never_note(sid, why, now())
                    return why
        except OSError:
            return "its log is gone"
        quiet = max(seen["active"], pinged)
        due = quiet + WARM_EVERY
        if due > seen["t"] + warm_limit(seen, sid, hours):
            return "deadline"
        t = now()
        if t < due:
            keeper_note(sid, pid, due)
            sleep(min(due - t, WARM_NAP))
            continue
        if t >= quiet + seen["life"]:  # woke too late (a machine asleep, a keeper started late): nothing left to keep
            return "lapsed before a ping"
        got, failed = warm_ping(sid, seen)
        pinged = now()
        if failed:
            return failed
        warm_journal(dict(got, t=round(pinged), session=sid, window=seen["window"], model=seen["model"]))
        if got["first"] < WARM_READ * seen["window"]:
            return "lapsed: the ping read %dk of %dk from the cache" % (got["first"] // 1000, seen["window"] // 1000)


WARM_DAYS = 7   # the days of the journal `warm` reads
WARM_EVEN = 20  # keep-warm breaks even at about 1 miss in this many pings (ctxtree-notes, keepwarm-live-2026-12-17)


def warm_ledger(days=WARM_DAYS, sid=None, now=None):
    """The journal read as ctxtree-notes' study/keepwarm-journal.py reads it: the pings of the last `days` (all of
    them where None; one session's where `sid`), each a hit where it read at least WARM_READ of the window from the
    cache and a miss where less, what they cost, and why keepers stopped, counted by the reason up to any colon. What
    a ping read is its first request's (`first`), or the whole run's in a row from before 0.3.15, which has none. A
    ping is priced from its tokens where it has all four and its model has prices (warm_cost), and by its usd where
    not."""
    since = (now or time.time()) - days * 86400 if days is not None else float("-inf")
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
    read = lambda r: num(r["first"]) if "first" in r else num(r.get("read"))

    def cost(r):
        tokens = all(isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool)
                     for k in ("input", "output", "read", "write"))
        c = warm_cost(r, str(r.get("model") or "")) if tokens else None
        return num(r.get("usd")) if c is None else c
    pings, stops = [], {}
    try:
        with open(os.path.join(warm_dir(), "journal.jsonl"), encoding="utf-8", errors="replace") as f:
            rows = f.readlines()
    except OSError:
        rows = []
    for line in rows:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or num(r.get("t")) < since or (sid and r.get("session") != sid):
            continue
        if "stopped" in r:
            why = str(r["stopped"]).split(":")[0]
            stops[why] = stops.get(why, 0) + 1
        elif num(r.get("window")) > 0:
            pings.append(r)
    misses = [r for r in pings if read(r) < WARM_READ * r["window"]]
    usd = lambda rs: round(sum(cost(r) for r in rs), 4)
    return {"days": days, "pings": len(pings), "sessions": len({str(r.get("session")) for r in pings}),
            "hits": len(pings) - len(misses), "misses": len(misses), "usd": usd(pings), "misses_usd": usd(misses),
            "missed": [{"t": num(r.get("t")), "session": str(r.get("session") or ""), "read": read(r),
                        "window": r["window"], "usd": round(cost(r), 4)} for r in misses[:5]],
            "stopped": dict(sorted(stops.items(), key=lambda kv: -kv[1]))}


def warm_ledger_lines(j):
    plural = lambda n, word: "%d %s%s" % (n, word, "" if n == 1 else "s")
    head = "Last %g days" % j["days"] if j["days"] is not None else "In the journal"
    out = ["%s: %s in %s, $%.2f at list price." % (head, plural(j["pings"], "ping"), plural(j["sessions"], "session"),
                                                    j["usd"]) if j["pings"] else "%s: no pings." % head]
    if j["pings"]:
        out.append("  Hits %d, misses %d (%.1f%%), $%.2f of the cost on misses. A hit read %d%% of the window or more."
                   % (j["hits"], j["misses"], 100.0 * j["misses"] / j["pings"], j["misses_usd"], WARM_READ * 100))
        out += ["    missed %s %s: read %dk of %dk, $%.2f" % (stamp(r["t"], "%m-%d %H:%M"), r["session"][:8],
                                                             r["read"] // 1000, r["window"] // 1000, r["usd"])
                for r in j["missed"]]
        out += ["    and %d more" % (j["misses"] - len(j["missed"]))] if j["misses"] > len(j["missed"]) else []
        out.append("  Keep-warm breaks even at about 1 miss in %d pings: a miss writes the whole window again." % WARM_EVEN)
    if j["stopped"]:
        out.append("  Keepers stopped: %s." % ", ".join("%s %d" % kv for kv in j["stopped"].items()))
    return out


def warm_when(t, now):
    left = int(math.ceil((t - now) / 60))
    return "%s (%s)" % (stamp(t), "now" if left <= 0 else "in %dm" % left if left < 90 else
                        "in %dh %02dm" % (left // 60, left % 60))


def warm_keeper(sid, now):
    """The keeper running for a session now, or None: {session, pid, wake, folder, hours, until}. Its log is found
    by its id, for its folder and for when it is kept until (its newest reply, and the session's hours)."""
    pid = keeper_seen(sid, now)
    if pid is None:
        return None
    try:
        with open(keeper_mark(sid), encoding="utf-8") as f:
            wake = float(json.load(f)["wake"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        path = find_session(sid)
        seen = warm_read(path) if path else None
    except (OSError, ValueError):
        seen = None
    hours = warm_hours(sid)
    return {"session": sid, "pid": pid, "wake": wake, "folder": seen["cwd"] if seen else None, "hours": hours,
            "until": seen["t"] + hours * 3600 if seen and hours else None}


def warm_keepers(now):
    """The keepers running now, from their marks (a mark whose keeper is gone is passed over)"""
    found = (warm_keeper(os.path.basename(m)[:-len(".keeper")], now)
             for m in sorted(glob.glob(os.path.join(warm_dir(), "*.keeper"))))
    return [k for k in found if k]


def warm_keeper_when(k, now):
    return "%s, next wakes %s" % ("kept until %s" % stamp(k["until"]) if k["until"] else "kept until ?" if k["hours"]
                                  else "stops as it next wakes", warm_when(k["wake"], now))


def warm_keeper_line(k, now):
    return "%s  %s  %s" % (k["session"][:8], short(k["folder"]) if k["folder"] else "(its log isn't found)",
                           warm_keeper_when(k, now))


def warm_status(now):
    """`ctxtree warm` alone, which starts nothing: the automatic window, the keepers running now, and the journal"""
    hours, source = warm_auto_from()
    return {"auto": {"hours": hours, "from": source, "line": warm_auto_line()}, "keepers": warm_keepers(now),
            "journal": warm_ledger(WARM_DAYS, now=now)}


def warm_status_lines(s, now):
    out = [s["auto"]["line"], ""]
    out.append("Keepers running now: %s" % (len(s["keepers"]) if s["keepers"] else "none."))
    out += ["  " + warm_keeper_line(k, now) for k in s["keepers"]]
    out += [""] + warm_ledger_lines(s["journal"])
    return out + ["", "One session's: %s warm <session>. Keep this one warm: %s warm --hours <hours> (0 stops it)."
                  % (YOU, YOU)]


def warm_session(path, now):
    """`ctxtree warm <session>`, which starts nothing: whether a keeper runs for it, until when, and its pings. A
    note that it can't be warmed (warm_never_note) that no longer holds is let go, as when it is asked to be kept warm:
    the next turn's end looks at it afresh."""
    sid = os.path.basename(path)[:-len(".jsonl")]
    seen = warm_read(path)
    why = warm_never(path, seen) if seen else "it has no reply to keep"
    if not why:
        with contextlib.suppress(OSError):
            os.remove(os.path.join(warm_dir(), sid + ".never"))
    own = warm_own(sid)
    return {"session": sid, "folder": seen["cwd"] if seen else None, "hours": warm_hours(sid),
            "from": "own" if own is not None else warm_auto_from()[1], "keeper": warm_keeper(sid, now), "never": why,
            "cache_until": max(seen["t"], warm_pinged(sid) or 0) + seen["life"] if seen else None,
            "waiting": bool(seen and warm_limit(seen, sid, warm_hours(sid)) > warm_hours(sid) * 3600),
            "journal": warm_ledger(None, sid=sid)}


def warm_session_lines(s, now):
    sid, k = s["session"][:8], s["keeper"]
    out = ["%s%s: %s" % (sid, " in " + short(s["folder"]) if s["folder"] else "", (
        "a keeper runs for it (process %d), %s." % (k["pid"], warm_keeper_when(k, now)))
        if k else "no keeper runs for it now.")]
    out.append("It is kept warm %s, %s." % (
        "for %g hours after each turn" % s["hours"] if s["hours"] else "by no one: keep-warm is off for it",
        "its own (%s warm %s --hours)" % (YOU, sid) if s["from"] == "own" else "as each session is (%s warm --auto)" % YOU))
    if s.get("waiting"):
        out.append("Its turn waits on a tool call, a permission prompt say: it is kept warm up to %d hours after its "
                   "last request, while its Claude Code runs." % (WARM_WAITING // 3600))
    if s["never"]:
        out.append("It can't be kept warm: %s." % s["never"])
    elif s["cache_until"]:
        out.append("Its cache is warm for %d more minutes." % ((s["cache_until"] - now) // 60 + 1) if s["cache_until"] > now
                   else "Its cache went cold %s." % ago(now - s["cache_until"]))
    out += warm_ledger_lines(s["journal"])
    return out + ["Keep it warm with: %s warm %s --hours <hours> (0 stops it)." % (YOU, sid)]


def warm_command(a):
    """`ctxtree warm`: the status, which starts nothing (alone, or with a session: that one's); one session kept
    warm (--hours); the window every session is kept warm for (--auto); or the keeper itself (--keeper, started by
    keeper_start)"""
    if a.keeper:
        keep_warm(a.session, a.sid or os.path.basename(a.session)[:-len(".jsonl")])
        return 0
    if a.auto is not None:
        if a.auto:
            try:
                hours = warm_value(a.auto)
            except ValueError as e:
                sys.exit(str(e))
            config_set("keepwarm", "%g" % hours if hours else "off", "ctxtree: how many hours after each turn a "
                       "session's prompt cache is kept warm (warm --auto), or off.")
        print(warm_auto_line())
        if a.session is None and a.hours is None:
            return 0
    elif a.hours is None:  # no --hours and no --auto: a status, and nothing started
        now = time.time()
        if a.session or a.previous:
            path = the_session(a.session, a.previous)
            if agent_of(path) != "claude":
                sys.exit("`%s warm` keeps Claude Code's sessions warm; this one is %s's." % (YOU, agent_of(path)))
            s = warm_session(path, now)
            print(json.dumps(s) if a.json else "\n".join(warm_session_lines(s, now)))
        else:
            s = warm_status(now)
            print(json.dumps(s) if a.json else "\n".join(warm_status_lines(s, now)))
        return 0
    path = the_session(a.session, a.previous)
    if agent_of(path) != "claude":
        sys.exit("`%s warm` keeps Claude Code's sessions warm; this one is %s's." % (YOU, agent_of(path)))
    sid = os.path.basename(path)[:-len(".jsonl")]
    try:
        hours = WARM_HOURS if a.hours is None else warm_value(a.hours)
    except ValueError as e:
        sys.exit(str(e))
    write_whole(os.path.join(warm_dir(), sid + ".json"), json.dumps({"hours": hours, "set": round(time.time())}))
    with contextlib.suppress(OSError):  # asked for by name: looked at afresh
        os.remove(os.path.join(warm_dir(), sid + ".never"))
    if not hours:
        print("%s is not kept warm now: its keeper stops as it next wakes." % sid[:8])
        return 0
    seen, now = warm_read(path), time.time()
    why = warm_never(path, seen) if seen else "it has no reply to keep"
    if why:
        print("%s can't be kept warm: %s." % (sid[:8], why))
        return 1
    if now >= seen["t"] + seen["life"]:
        print("%s went cold %s, so there is nothing to keep now. After its next turn it is kept warm for %g hours."
              % (sid[:8], ago(now - seen["t"] - seen["life"]), hours))
        return 0
    if keeper_seen(sid, now) is None:
        keeper_start(path, sid)
    p = prices(seen["model"])
    print("Keeping %s warm until %s, %g hours after its last reply: a throwaway copy of it reads its cache after each "
          "55 minutes of quiet%s. Stop it with: %s warm %s --hours 0"
          % (sid[:8], stamp(seen["t"] + hours * 3600), hours, ", about $%.2f a time at list price"
             % (seen["window"] * p[2] / 1e6) if p else "", YOU, sid[:8]))
    return 0


def mend_floor(path, now, was=None):
    """Where a fold's rows will begin in its log, as its hook finds it, and how many compactions the log will hold from
    there once the fold's own boundary is written (mend_due mends each, and waits for that many): the log's end, and
    1. Where Claude Code wrote the boundary before asking (a compaction row in the log's last 64 KB written in the last
    moments, MEND_NEAR), where that row begins. And no later than `was`, an earlier fold's floor still noted (its
    rows not yet all mended): a second fold doesn't hide the first."""
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        floor, folds = size, 1
        at = last_compaction_at(f, max(0, size - (1 << 16)))
        if at is not None:
            f.seek(at)
            t = when(json.loads(f.readline().decode("utf-8", "replace")))  # last_compaction_at read it as a row
            if t and abs(now - t) <= MEND_NEAR:
                floor, folds = at, 0  # it is in the log already: counted with the rest
        if isinstance(was, int) and not isinstance(was, bool) and was < floor:
            floor = was
        upto = size
        while True:
            at = last_compaction_at(f, floor, upto)
            if at is None:
                return floor, folds
            folds, upto = folds + 1, at


def mend_due(event, now):
    """At any of ctxtree's hooks after a fold in place: its kept rows mended (fold_mend) once the log holds them, and
    looked for again at the next hook until a row written after them shows they are all there. A compaction's own
    start hook runs before Claude Code writes the fold's rows, and after a /compact no hook of ctxtree's may run
    again before the session is left (to be resumed): from there a mender of its own waits for them (`mend --wait`).
    Only the log from where the fold noted its rows would begin is read (mend_floor): each fold there is mended, the
    newest first, and they are all there once that many folds are and the newest's rows are."""
    path = str(event.get("transcript_path") or "")
    sid = str(event.get("session_id") or os.path.basename(path)[:-len(".jsonl")])
    note = inplace(sid) if sid else {}
    start, folds, folded = note.get("mend"), note.get("folds"), note.get("folded")
    folds, folded = folds if isinstance(folds, int) else 1, folded if isinstance(folded, (int, float)) else 0
    if not isinstance(start, int) or not os.path.isfile(path):
        return None
    found, upto = [], None
    while True:
        m = fold_mend(path, since=start, upto=upto)
        if m is None:
            break
        found.append(m)
        upto = m["offset"]
    r = found[0] if found else None
    if (r and r["settled"] and len(found) >= folds) or now - folded > MEND_FOR:
        inplace_note(sid, mend=None, folds=None)
    elif event.get("hook_event_name") == "SessionStart" and event.get("source") == "compact":
        mend_later(path, sid)
    return r


def mend_wait(path, seconds, sid=None, now=None):
    """Until a fold's rows are mended (its note says so) or `seconds` are up: mend_due each time the log grows"""
    sid, size, end = sid or os.path.basename(path)[:-len(".jsonl")], -1, (now or time.time()) + seconds
    while time.time() < end and isinstance(inplace(sid).get("mend"), int):
        try:
            grown = os.path.getsize(path)
        except OSError:  # the log is gone
            return
        if grown != size:
            size = grown
            try:
                mend_due({"hook_event_name": "mend", "transcript_path": path, "session_id": sid}, time.time())
            except (OSError, ValueError):  # changed while it was read, or another mender held the lock: again
                size = -1
        time.sleep(0.25)


def module_hook(event, now=None):
    """What the plugin's hooks module is told (hooks/register.ts: Claude Code runs it where it runs plugins' modules;
    the classic hooks, which every version runs, are `hook`). At a session's start, and again as each of its turns
    ends: whether compactions are folded and past what size it folds by itself, as they are set now; and ctxtree
    learns that the module is loaded in that session (`status --json` then says so). Asked again because a Claude
    Code runs for days: a setting made after it began, and a session a /clear started in it, are reached at the next
    turn's end, and turning the fold off stops a session already running. When it asks about a session that nothing
    has been asked of for the life of its cache ("session.idle", with a size set): whether to fold it now, or how
    long its cache lives yet (fold_idle). At a compaction:
    the fold that stands in its place and the row from which the newest messages stay whole, or, of a summary
    computed ahead of time, that none is needed. Nothing when `compact = fold` is not set: the engine then compacts
    as it always did."""
    now, path = now or time.time(), str(event.get("transcript_path") or "")
    sid = str(event.get("session_id") or os.path.basename(path)[:-len(".jsonl")])
    if not sid:
        return None
    if event.get("hook_event_name") in ("session.start", "turn.complete"):
        # said anew each time, with the process where Claude Code names it: a session can be taken up later by a
        # Claude Code where this module is not loaded, and must not go on saying that it folds (folds_in_place).
        # Noted where compactions don't fold too: `ctxtree health` then says whether the module is loaded there,
        # before anyone switches the fold on and finds it is not
        pid, size, more = os.environ.get("CLAUDE_PID") or "", fold_at(), {}
        if size and event.get("hook_event_name") == "turn.complete":
            size, more = fold_told(sid, path, size)
        inplace_note(sid, ready=int(now), pid=int(pid) if pid.isdigit() else None, **more)
        if not fold_compactions():
            return None
        return dict({"compact": "fold"}, **({"fold_at": size} if size else {}))
    if event.get("hook_event_name") == "session.idle":
        # the module waited out the cache's life after a turn's end (or a moment after a session's start, for one
        # resumed cold) and nothing was asked since: with a size set, whether to fold now (fold_idle)
        size = fold_at()
        return fold_idle(path, size, now) if size and os.path.exists(path) else None
    if not fold_compactions():
        return None
    if event.get("trigger") == "precompute":  # a summary made ahead of a compaction that the fold will answer
        return {"skip": "ctxtree folds this conversation in place of a summary, so none is computed ahead of time"}
    if not os.path.exists(path):
        return None
    handles = [h for h in event.get("handles") or () if isinstance(h, str)]
    rows, said = message_rows(path) if handles else ([], [])
    gone = load_aside(sid)
    for r in rows:  # a wrong turn is not left whole in the window: this is where it leaves a running session
        r["aside"] = any(a["lines"][0] <= r["line"] < a["lines"][1] for a in gone)
    at = kept_from(rows, handles, kept_tokens(rows)) if handles else None
    s = Session(path, until=rows[at]["line"]) if at is not None else None
    if s is None or not s.turns:  # nothing comes before what would be kept: fold it all, as with nothing kept
        at, s = None, Session(path)
    if not s.turns:
        return None
    kept = rows[at:] if at is not None else []
    text = fold_in_place(s, budget(level_in_force(), s), kept=bool(kept), said=[
        (who, t, words) for line, who, t, words in said if kept and line >= kept[0]["line"]])
    try:
        floor, folds = mend_floor(path, now, inplace(sid).get("mend")) if kept else (None, None)
    except (OSError, ValueError):  # no mend is worth a fold: the command mends it then (`ctxtree mend`)
        floor, folds = None, None
    inplace_note(sid, folded=int(now), tokens=(len(text) + sum(r["size"] for r in kept)) // CHARS, since=1,
                 mend=floor, folds=folds)  # where its rows will begin: put right once there (fold_mend)
    return {"text": text, "keep": kept[0]["uuid"] if kept else None, "kept": len(kept)}


def last_compaction(path):
    """Of a log's last compaction: (whether the log holds one, when it was, the window of the first request after
    it). The whole log is read. (False, None, None) where it holds none, or can't be read. The time is None where
    the compaction's row has none, and the window None where no reply has come after it yet (left_by_fold)."""
    seen, cut, left = False, None, None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                boundary = '"compact_boundary"' in line
                if not boundary and (cut is None or left is not None or '"usage"' not in line):
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict) or e.get("isSidechain"):
                    continue
                if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
                    seen, cut, left = True, when(e), None
                elif cut is not None and e.get("type") == "assistant" and (when(e) or 0) >= cut:
                    usage = (e.get("message") or {}).get("usage") if isinstance(e.get("message"), dict) else None
                    if isinstance(usage, dict):
                        left = sum(usage.get(k) or 0 for k in
                                   ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")) or None
    except OSError:
        return False, None, None
    return seen, cut, left


def left_by_fold(path):
    """The window of the first request after a log's last compaction: what that compaction left, with the system
    prompt, the tools and the message that came next. None where there is no compaction, or no reply after it yet.
    A reply the compaction kept is written again after it with its old time and its old window: not that one. So
    None too where the compaction's own time can't be read: a kept reply could not be told from a new one."""
    return last_compaction(path)[2]


def stale_link(e, after):
    """Whether a row since a log's last compaction names as its parent (parentUuid) a row other than one read since
    then: one from before the compaction, or none in the log. `after`: the ids of the rows read since the compaction,
    its own row first; this one's is added. Claude Code resumes a session from its newest row by following
    parentUuid back, and a ctxtree fold leaves rows like this (the tool results it kept, written again with their
    call's old row as parent): the walk from one leaves the fold for the history before it, or breaks off where that
    history is not read. Either way the session doesn't come back as it was (2.1.340). Once a fold's kept rows link
    to the row before them, a log has none of these, and the advice to resume comes back by itself."""
    parent = e.get("parentUuid")
    stale = bool(parent) and parent not in after
    if e.get("uuid"):
        after.add(e["uuid"])
    return stale


BOUNDARY = b'"compact_boundary"'  # as a row writes it, not as words quoted inside one (those are \"compact_boundary\")


def last_compaction_at(f, floor=0, ceiling=None):
    """Where a log's last compaction row begins (a byte offset into the open file `f`), read from the end; None where
    it holds none. A subagent's own compaction is not the session's. `floor` and `ceiling`: see last_row_at."""
    return last_row_at(f, BOUNDARY, lambda e: e.get("type") == "system" and e.get("subtype") == "compact_boundary"
                       and not e.get("isSidechain"), floor, ceiling)


def last_row_at(f, mark, is_one, floor=0, ceiling=None):
    """Where the last row of a log that holds `mark` (bytes) and that `is_one` says yes to begins (a byte offset into
    the open file `f`), read from the end; None where it holds none. A row that only quotes the mark is read and passed
    by. `floor`: read back no further than that offset, and None where no such row begins there or after it.
    `ceiling`: read as if the log ended there (where a row begins)."""
    f.seek(0, 2)
    low = max(0, floor - 1)  # the line end before a row that begins at the floor is read too
    pos, buf = f.tell() if ceiling is None else min(ceiling, f.tell()), b""
    while True:
        at = buf.rfind(mark)
        if at >= 0:
            start = buf.rfind(b"\n", 0, at) + 1
            if start or not pos:  # its row begins in what is read
                if pos + start < floor:
                    return None
                f.seek(pos + start)
                try:
                    e = json.loads(f.readline().decode("utf-8", "replace"))
                except ValueError:
                    e = None
                if isinstance(e, dict) and is_one(e):
                    return pos + start
                buf = buf[:start]  # not one: look before it
                continue
        if pos <= low:
            return None
        keep = buf[:at + len(mark)] if at >= 0 else buf[:len(mark) - 1]  # a row, or a mark, cut at the chunk
        step = min(1 << 20, pos - low)
        pos -= step
        f.seek(pos)
        buf = f.read(step) + keep


def stale_links(path):
    """How many rows since a log's last compaction have a stale link (stale_link): where any do, a `claude --resume`
    of the session doesn't bring back what it held, and the way back is a fresh start from its folded view. 0 for a
    log with no compaction, or none since it can't be read. Read from the end, as far back as the last compaction:
    Session counts the same as it reads a whole log (its `stale_links`)."""
    stale, after = 0, set()
    try:
        with open(path, "rb") as f:
            at = last_compaction_at(f)
            if at is None:
                return 0
            f.seek(at)
            for line in f:
                try:
                    e = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if isinstance(e, dict) and not e.get("isSidechain"):
                    stale += stale_link(e, after)
    except OSError:
        return 0
    return stale


def mend_fixes(path):
    """Whether `ctxtree mend` would leave no stale link (stale_link) after a log's last fold, as a mend that writes
    nothing reads it (fold_mend): it has some to point anew, and none it couldn't. A `claude --resume` of the log
    then brings back the fold. False where the log can't be read. On ripcut's 25 logs with stale links (2026-12-17,
    folded before the mend shipped), it said yes for all 25, and a mend of a copy of each left none."""
    try:
        r = fold_mend(path, write=False)
    except (OSError, ValueError, TypeError):
        return False
    return bool(r) and r["links"] > 0 and not r["left"]


FOLD_GROWN = 20000  # tokens: a session folds by itself again only once it has grown this much past its last fold
FOLD_SHIFTS = 999   # the size told is 1 to this many tokens over, another at each turn's end


def fold_told(sid, path, size):
    """The size the hooks module is told to fold at as a turn ends, and what to note of it.

    The module as shipped from 0.2.19 (hooks/register.ts) remembers the size it last asked for a fold at, until a
    turn ends under that size, and reads a second turn's end past it as "the fold could not get under the size": it
    then never folds that session by itself again. But the turn after a fold can itself be long (2026-12-13: a
    session folded at 337k, its next turn alone ended at 214k, and its next thirteen turns ended with no fold, up to
    359k), and a fold it asks for may not come at all. So that question is answered here, where the log is, and the
    module's memory is given nothing to match: the size told is another one at every turn's end, a token more each
    time (FOLD_SHIFTS of them, then round again: at worst one turn's end in that many is passed by). To the module
    another size starts anew.
    What a fold left is the first request after it, not the next turn's end. Where that is already near the size or
    past it (a size smaller than what a session starts with, or a long message straight after the fold), the size
    told is what it left and a quarter of the size more (FOLD_GROWN at least): it folds again once it has grown that
    much, not at every turn's end, and not never. It is read from the log at the first turn's end a note sees (a
    session folded before this, or a note lost), and after each fold: at each turn's end until the log shows it,
    since a turn can end with no reply after the fold yet. Until then the size is told as set, and a size no fold
    gets under folds at each turn's end past it. A compaction ctxtree was not asked about (in a Claude Code where
    the module is not loaded) leaves the last reading.
    Decided here and not in the module because a Claude Code runs the module it started with: this reaches every
    session at its next turn's end, one that had stopped folding too. A module with no memory of its own is not
    harmed by the counting: when the module next changes, its memory can go, and it can say which module it is.
    Not another size after each fold alone (0.3.4 as first written: a token more, then a token less): a module
    that had stopped at the size as set heard that size again after its next fold, and stopped again when that
    turn was long; and a fold asked for that did not come left the same size told, which the module took for a
    fold that could not get under it."""
    note = inplace(sid)
    left, shift = note.get("left"), note.get("shift")
    if note.get("since") or "told" not in note:  # a fold since a turn last ended here, or the note's first turn's end
        left = left_by_fold(path)
    shift = (shift if isinstance(shift, int) else 0) % FOLD_SHIFTS + 1  # (a note is a file: anything can be in it)
    told = max(size, left + max(FOLD_GROWN, size // 4) if isinstance(left, int) else 0) + shift
    again = 1 if note.get("since") and left is None else None  # the fold's first reply is not in the log yet
    return told, {"told": told, "shift": shift, "left": left, "since": again}


CACHE_SHORT = 300   # seconds: how long the cache lives where a request asked for five minutes (TTL: for an hour)
FOLD_LAPSED = 60    # seconds past the end of its cache's life before a session is taken for cold


def last_request(path, size=1 << 20, most=16 << 20):
    """The newest request of a session's own conversation, read from the end of its log: (when its reply was written,
    the window it left: what it carried and its reply, how long its cache lives in seconds). None where the end of
    the log holds none, or none since the log's last compaction: the replies a compaction kept are written again
    after it under their first times, with the window as it was before, and nothing has been asked of what the
    compaction left. The newest by its time for the same reason, not the last in the file. The cache lives as long as
    the newest request that wrote to it asked for, an hour or five minutes: an hour where none says or one asked for
    both, the longer, so that a cache is never taken for lapsed while it may live. Read from the end, four times as
    far back each time (`most` bytes at the most), until a request or a compaction is found."""
    while True:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(0, end - size))
            lines = f.read().decode("utf-8", "replace").split("\n")  # not splitlines: a message can hold U+2028
        cut, cut_seen, newest, life = None, False, None, None
        for line in lines[1:] if end > size else lines:  # the first line of a cut chunk is half a line
            boundary = '"compact_boundary"' in line
            if not boundary and '"usage"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("isSidechain"):
                continue
            if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
                cut, cut_seen, newest, life = when(e), True, None, None
                continue
            message = e.get("message") if isinstance(e.get("message"), dict) else {}
            usage, t = message.get("usage"), when(e)
            if e.get("type") != "assistant" or not isinstance(usage, dict) or t is None \
                    or message.get("model") in (None, "<synthetic>") or (cut_seen and (cut is None or t < cut)):
                continue
            num = lambda k, u=usage: u.get(k) if isinstance(u.get(k), int) else 0
            window = num("input_tokens") + num("cache_read_input_tokens") + num("cache_creation_input_tokens")
            if not window:
                continue
            made = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
            hour, short = made.get("ephemeral_1h_input_tokens") or 0, made.get("ephemeral_5m_input_tokens") or 0
            if newest is None or t >= newest[0]:
                newest = (t, window + num("output_tokens"))
                life = TTL if hour else CACHE_SHORT if short else life
        if newest or cut_seen or end <= size or size >= most:
            return (newest[0], newest[1], life or TTL) if newest else None
        size *= 4


def fold_idle(path, size, now):
    """What the hooks module is told of a session that nothing has been asked of for a while: {"fold": True}, its
    cache has lapsed and it is worth folding now; {"wait": seconds}, by its log its cache lives that long yet, so ask
    again then; None, leave it as it is.

    A session's next request after its cache has lapsed writes its whole window to the cache again, at the price of
    writing. A fold before that request costs nothing more, since the window is written again either way, and the
    request then writes what the fold left. (At a turn's end a fold gives up a warm cache; here there is none to give
    up.) In 14 days of the author's sessions to 2026-12-13, 316 requests woke a session after more than an hour, and
    they were $1,320 of $4,686 at list price.
    It folds from half the size set, and only once the window has grown FOLD_GROWN past what its last fold left: a
    fold leaves the system prompt, the tools, the map and the newest messages, tens of thousands of tokens, so a
    smaller window would gain little, and one that has hardly grown since its last fold nothing. Replayed over the
    14 days to 2026-12-14 at 200k, against folding at a turn's end alone: 10.7% less in 178 folds; from 100k
    whatever the size, the same; grown a quarter of the size, as at a turn's end, 9.2%; from any window at all,
    12.2% in 312 folds, most of which change little. Half the size and not 100k, so that someone who set a larger
    size is not folded far below it.
    Only a session whose last turn ended on the agent's answer: the module's fold is queued until the session is
    idle, so one asked for while a turn waits on a long tool call would come as that turn ends, with its cache warm
    again. A turn that was interrupted reads the same in the log, and is left too.
    Decided here, where the log is: the module only waits, by the engine's own word of when the cache ends where it
    has one, and asks. Nothing is asked of a session folded since its last request: what it holds is that fold, and
    nothing of it is cached. last_request sees that where the end of the log holds the compaction, and the whole
    log is read before a fold is asked for, for where it does not.
    The module asks on a timer, never as a message is sent: no hook of ctxtree's runs then (hook_says)."""
    try:
        last = last_request(path)
    except OSError:
        return None
    if last is None:
        return None
    at, window, life = last
    # a keeper's ping since then kept the cache: it lives from the ping (2026-12-21, one folded 9 minutes after a ping)
    lives = max(at, warm_pinged(os.path.basename(path)[:-len(".jsonl")]) or 0) + life + FOLD_LAPSED - now
    if lives > 0:
        return {"wait": int(lives) + 1}
    if window < size // 2 or not tail(path)["answered"]:
        return None  # small; or its last turn did not end on an answer: one still running, or one interrupted
    # the whole log now, as a fold would read it anyway: the end of it can be nothing but the replies a fold kept,
    # written again after it (megabytes, with tool results in them), and they read as requests of their first times
    compacted, cut, left = last_compaction(path)
    if compacted and (cut is None or at < cut):
        return None  # nothing was asked of it since its last compaction
    return {"fold": True} if window >= (left or 0) + FOLD_GROWN else None


def fold_compactions():
    """Whether the plugin answers compactions with the fold: `compact = fold` in the config, or CTXTREE_COMPACT=fold.
    Off unless asked for: it changes what a compaction leaves the agent with."""
    return (os.environ.get("CTXTREE_COMPACT") or config_get("compact") or "").lower() == "fold"


FOLD_AT_LEAST = 50000  # tokens: no session is asked to fold below this (one starts with tens of thousands)


def fold_at():
    """The size, in tokens, past which a session folds by itself when a turn ends: `fold_at = 200k` in the config, or
    CTXTREE_FOLD_AT. 0 when unset, or when compactions don't fold. The plugin's hooks module does the folding, so it
    happens only in a session where that module is loaded, and when Claude Code itself compacts is left as it is."""
    if not fold_compactions():
        return 0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kKmM]?)", str(os.environ.get("CTXTREE_FOLD_AT") or config_get("fold_at") or "").strip())
    n = int(float(m.group(1)) * {"": 1, "k": 1000, "m": 1000000}[m.group(2).lower()]) if m else 0
    return max(FOLD_AT_LEAST, n) if n > 0 else 0


FOLDED_JUST = 120  # seconds: a compaction's own start hook this soon after a fold in place is that fold's
STANDING = 6000  # characters, about 1.5k tokens: what is put back after a compaction
EDITS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}


def subagent_edits(s):
    """The files a session's subagents changed, and when each last did: {path: time}. Read from the subagents' own
    logs, since the session's log holds only each one's report, and whichever way one was started (a skill run as a
    fork from a slash command has no call in the tree). An edit that failed is left out."""
    out = {}
    for log, _ in s.subagents().values():
        uses = {}
        try:
            for _, e in entries(log):
                content = e["message"].get("content") if isinstance(e.get("message"), dict) else None
                for x in content if isinstance(content, list) else []:
                    if not isinstance(x, dict):
                        continue
                    if x.get("type") == "tool_use" and x.get("name") in EDITS:
                        path = (x.get("input") if isinstance(x.get("input"), dict) else {}).get(EDITS[x["name"]])
                        if isinstance(path, str) and path:
                            uses[x.get("id")] = (path, when(e))
                    elif x.get("type") == "tool_result" and x.get("is_error"):
                        uses.pop(x.get("tool_use_id"), None)
        except OSError:
            continue
        for path, t in uses.values():
            out[path] = max(out.get(path) or 0, t or 0) or None
    return out


def pins_file(sid):
    return os.path.join(state_dir(), "pins-%s.json" % sid[:8])


def load_pins(sid):
    try:
        with open(pins_file(sid), encoding="utf-8") as f:
            pins = json.load(f)
        return [p for p in pins if isinstance(p, str)] if isinstance(pins, list) else []
    except (OSError, ValueError):
        return []


def save_pins(sid, pins):
    write_whole(pins_file(sid), json.dumps(pins))


def aside_file(sid):
    # not through state_dir(): reading a session must not make a folder
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "ctxtree",
                        "aside-%s.json" % sid[:8])


def load_aside(sid):
    """What is set aside in a session, oldest first: [{"lines": [from, before], "why", "at", "node"}]. By log line: a
    log only grows, and a turn's number does not hold when turns come to be counted differently (0.2.15 did that)."""
    try:
        with open(aside_file(sid), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("why"), str) and isinstance(r.get("lines"), list)
            and len(r["lines"]) == 2 and all(isinstance(x, int) for x in r["lines"])] if isinstance(rows, list) else []


def save_aside(sid, rows):
    state_dir()
    if not rows:
        try:
            os.remove(aside_file(sid))
        except OSError:
            pass
        return
    write_whole(aside_file(sid), json.dumps(rows))  # the person's own words about their work: for them only


def aside_key(sid):
    """What changes when a session's set-aside turns do, for whatever keeps its nodes between messages"""
    try:
        st = os.stat(aside_file(sid))
        return "|aside:%d:%d" % (st.st_mtime_ns, st.st_size)
    except OSError:
        return ""


def aside_span(s, node):
    """The turns a node names for setting aside, first and last: a turn (t12), a run of them (t12-t14) or a stretch of
    work (e3). A tool call alone is not set aside: its turn is."""
    m = re.fullmatch(r"t(\d+)(?:-t?(\d+))?", node or "")
    if m:
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if 0 < a <= b <= len(s.turns):
            return s.turns[a - 1], s.turns[b - 1]
    x = s.find(node) if re.fullmatch(r"e\d+", node or "") else None
    if not x:
        raise ValueError("no turn or stretch of work %r in %s: give a turn (t12), a run of turns (t12-t14) or a stretch "
                         "of work (e3)" % (node, s.id[:8]))
    return x[0], x[-1]


def set_aside(s, node, why, now=None):
    """Set a turn, a run of turns or a stretch of work aside as a wrong turn, with what is right instead (`why`, the
    person's own words where they gave them). Nothing is removed: the fold, search and recall then give
    `why` in its place, and `open` still has every word. Returns the first and last turn set aside."""
    why = " ".join(str(why or "").split())
    if not why:
        raise ValueError("say what is right instead: the fold and recall give those words in the wrong turn's place")
    first, last = aside_span(s, node)
    if last.n < len(s.turns):
        before = s.turns[last.n].line       # where the turn after it begins
    else:
        with open(s.path, "rb") as f:        # the session's last turn: where the log ends now
            before = sum(1 for _ in f) + 1
    save_aside(s.id, load_aside(s.id) + [{"lines": [first.line, before], "why": why, "at": int(now or time.time()),
                                          "node": node}])
    return first, last


def take_back(s, node):
    """Carry a turn, a run or a stretch as it was again: how many set-asides that undid"""
    first, last = aside_span(s, node)
    lines = [t.line for t in s.turns[first.n - 1:last.n]]
    rows = load_aside(s.id)
    keep = [r for r in rows if r.get("erased") or not any(r["lines"][0] <= x < r["lines"][1] for x in lines)]
    save_aside(s.id, keep)
    return len(rows) - len(keep)


def aside_command(args, back=None, previous=False):
    """`ctxtree aside [SESSION] [NODE WHY...]` and `--back NODE`: what to print. Inside a Claude Code session it is
    that session's own turns, since the wrong turn is usually one of them."""
    args = list(args)
    session = args.pop(0) if args and not re.fullmatch(r"t\d+(-t?\d+)?|e\d+", args[0]) else None
    s = Session(the_session(session, previous, write="set aside" if args or back else None))
    try:
        if back:
            n = take_back(s, back)
            return ("Taken back: %s in %s is carried as it was." % (back, s.id[:8]) if n else
                    "Nothing was set aside at %s in %s." % (back, s.id[:8]))
        if args:
            first, last = set_aside(s, args[0], " ".join(args[1:]))
            return ("Set aside %s in %s: %s\nThe fold, search and recall now give those words in its place. "
                    "Nothing is removed: `%s open %s %s` still has every word. To take it back: %s aside %s --back %s"
                    % (args[0], s.id[:8], " ".join(" ".join(args[1:]).split()), ME, s.id[:8], first.node, YOU, s.id[:8],
                       args[0]))
    except ValueError as e:
        sys.exit(str(e))
    runs, cur = [], None
    for t in s.turns:  # each run of turns under one correction
        if t.aside and cur and cur[2] == t.aside and cur[1].n == t.n - 1:
            cur[1] = t
        elif t.aside:
            cur = [t, t, t.aside]
            runs.append(cur)
        else:
            cur = None
    if not runs:
        return ("Nothing is set aside in %s. A wrong turn: `%s aside %s t12 \"what is right instead\"` (a run of turns "
                "t12-t14, a stretch of work e3)." % (s.id[:8], YOU, s.id[:8]))
    return "Set aside in %s (each still opens word for word):\n%s" % (s.id[:8], "\n".join(
        "  %s (%s), %s" % (a.node if a is b else "%s-%s" % (a.node, b.node), stamp(a.t0), aside_words(a)) for a, b, _ in runs))


ERASED = "[erased]"
ERASE_EXACT = 8    # characters: a copy this long, found whole in one of the log's own rows about the conversation, goes too
ERASE_WHOLE = 40   # characters: text this long is also looked for inside longer text
ERASE_FRESH = 120  # seconds: a log that changed this recently is still being written
# A row's skeleton: which row it is, where it hangs, when, and how it is read. Never what was said.
ERASE_KEEP = frozenset("""type subtype uuid parentUuid logicalParentUuid leafUuid sessionId session_id timestamp isSidechain
    isMeta isCompactSummary userType version entrypoint cwd gitBranch project kind from senderTaskId promptSource
    rowSource promptId turnPromptId requestId requestRef id role model requestedModel advisorModel effort perTurnEffort
    thinkingDisplay promptCacheRequested serverClassifierRequest renderedRole stop_reason
    stop_sequence usage tool_use_id is_error name caller toolUseID toolUseId parentToolUseID sourceToolUseID
    sourceToolAssistantUUID messageId snapshotMessageId operation commandMode permissionMode level agentId agentType
    apiBlockIndex madeBy turnOrigin turnPosition dataFlowOn sandboxed hash shapeHash requestDigest v""".split())
# Fields that are words through and through, whatever their shape: emptied whole
ERASE_WIPE = frozenset("input toolUseResult snapshot records params wireToolInputs pastedContents backup trackingPath".split())
# Where a row's words are: what was typed, said, run and printed. Their copies are looked for elsewhere. What Claude
# Code noted beside them (a folder, a model, how a permission was given) goes with the row and is looked for nowhere.
ERASE_SAID = ("message", "toolUseResult", "wireToolInputs", "attachment", "rendered", "origin", "lastPrompt", "content",
              "customTitle", "aiTitle", "summary")
# Claude Code's record of how it ran, with no words of the conversation in it: never rewritten
ERASE_OWN = frozenset("""api-request api-request-shape api-request-route mode permission-mode session-owner atis-latch
    tools-used cost-state agent-name derived-from""".split())
# What Claude Code writes into a turn about itself, not about the conversation: its tools, its instructions, the
# machine, the model. Left as they are: a session whose tool list was blanked could not be resumed (the API refused
# it), and none of it is the turn's to take (0.2.17 took the instructions and the system prompt's record with a turn,
# five times as many characters as the turn's own: the trial of 2026-12-09).
ERASE_HARNESS = frozenset("""environment model deferred_tools_record deferred_tools_delta agent_listing_delta
    mcp_instructions_delta skill_listing instructions session_context date credential_org remote_session_change
    command_permissions auto_mode total_tokens_reminder silent_turn_reminder session_cron_carry prompt_snapshot""".split())
ERASE_TAG = re.compile(r"\s*<(command-[a-z-]+|local-command-[a-z-]+|task-notification|cross-session-message|agent-message)\b")


def erased_words(text):
    """What stands where words were. Never longer than they were, since a row is rewritten in place; never empty where
    they weren't; and read the same way: a command, a notice or another session's message keeps its opening tag,
    which is how its turn is told from one the person typed."""
    if not text or text == ERASED or not text.strip("-") or text.startswith("[Request interrupted"):
        return text
    if text.startswith(FOLDED):
        return FOLDED
    m = ERASE_TAG.match(text)
    for out in (["<%s>%s</%s>" % (m.group(1), ERASED, m.group(1)), "<%s>" % m.group(1)] if m else []) + [ERASED]:
        if len(out) <= len(text.encode("utf-8", "replace")):
            return out
    return "-" * len(text)


def erase_harness(e):
    """Whether a row is one of Claude Code's notes about the session itself"""
    return e.get("type") == "attachment" and (
        e.get("attachment") if isinstance(e.get("attachment"), dict) else {}).get("type") in ERASE_HARNESS


def erase_carries(e):
    """Whether a row inside a turn holds the turn's own words: the messages, the last prompt, what was queued, titles,
    what hooks and commands printed. Not Claude Code's record of itself (its tools, its instructions, its requests'
    shapes, its accounts), and not its record of a request's messages: that one holds the system prompt and the
    instructions beside the prompt, so only its copies of the turn's words go (erase_quotes)."""
    kind = e.get("type")
    if kind == "attachment":
        return not erase_harness(e)
    if kind == "system":
        return e.get("subtype") != "compact_boundary"
    return kind in ("user", "assistant", "last-prompt", "queue-operation", "custom-title", "ai-title", "summary")


def erase_quotes(e):
    """Whether a row can hold a copy of another row's words: the rows about the conversation (the last prompt, what
    was queued, titles, a request's record of a message, a row a hook or another session built). Not another turn's
    own words, which are its own to erase, and not Claude Code's record of itself."""
    kind = e.get("type")
    if kind in ("user", "assistant"):
        return bool(e.get("isMeta") or e.get("isCompactSummary") or e.get("rowSource") == "hook")
    if kind == "system":
        return e.get("subtype") != "compact_boundary"
    return kind not in ERASE_OWN and not erase_harness(e)


def erase_strings(v, found):
    if isinstance(v, str):
        if v and erased_words(v) != v:
            found.append(v)
    elif isinstance(v, (dict, list)):
        for x in (v.values() if isinstance(v, dict) else v):
            erase_strings(x, found)


def erase_value(v, found, key=None):
    """A row (or a part of one) with its words gone and its skeleton kept; `found` takes each string that went.
    Numbers and flags stay: they order and time the rows. A tool call keeps its id and its tool's name, and of a
    commit only that it was one, since a commit ends a stretch of work."""
    if key in ERASE_WIPE:
        erase_strings(v, found)
        return {} if isinstance(v, dict) else [] if isinstance(v, list) else "" if isinstance(v, str) else v
    if isinstance(v, dict):
        if v.get("type") == "tool_addition":  # a tool's own definition, in the record of a request: not the turn's words
            return v
        if v.get("type") in ("thinking", "redacted_thinking", "image", "document") and key == "content":
            # a block that can't stay itself with its words gone (a thinking block's signature would no longer be
            # its own; a picture is its data): a block of text in its place, which any reader of the log takes
            erase_strings(v, found)
            return {"type": "text", "text": ERASED}
        if v.get("type") == "tool_use" and isinstance(v.get("input"), dict):
            commit = v.get("name") == "Bash" and COMMIT.search(str(v["input"].get("command", "")))
            stub = {"command": "git commit"} if commit else {}
            if v["input"] != stub:
                erase_strings(v["input"], found)
            return dict({k: (x if k in ERASE_KEEP else erase_value(x, found, k)) for k, x in v.items() if k != "input"},
                        input=stub)
        return {k: (x if k in ERASE_KEEP else erase_value(x, found, k)) for k, x in v.items()}
    if isinstance(v, list):
        return [erase_value(x, found, key) for x in v]
    if isinstance(v, str):
        out = erased_words(v)
        if out != v:
            found.append(v)
        return out
    return v


def erase_copies(v, lost, whole, own=frozenset(), loose=False, within=True):
    """A row outside the turn with its copies of the turn's words gone: (the row, how many it held). A copy is a
    string that is one of them whole (of some length, or any length for a row that names the turn: `loose`), or
    that holds one of its longer texts inside it (`within`). A string Claude Code wrote of itself (`own`) is no copy."""
    if isinstance(v, dict):
        if v.get("type") in ("thinking", "redacted_thinking") and any(isinstance(x, str) and x in lost for x in v.values()):
            return {"type": "text", "text": ERASED}, 1  # as in the turn's own row: without its signature it is no thinking
        out, n = {}, 0
        for k, x in v.items():
            out[k], m = (x, 0) if k in ERASE_KEEP else erase_copies(x, lost, whole, own, loose, within)
            n += m
        return out, n
    if isinstance(v, list):
        got = [erase_copies(x, lost, whole, own, loose, within) for x in v]
        return [x for x, _ in got], sum(m for _, m in got)
    if isinstance(v, str) and v and v not in own:
        if v in lost and (loose or len(v) >= ERASE_EXACT):
            return erased_words(v), 1
        inside = [x for x in whole if len(x) < len(v) and x in v] if within else []
        if inside:
            for x in sorted(inside, key=len, reverse=True):
                v = v.replace(x, ERASED)
            return v, 1
    return v, 0


def erase_pack(row, line):
    """A row as a line of exactly as many bytes as the line it replaces (spaces before its end); None if it is longer"""
    end = b"\r\n" if line.endswith(b"\r\n") else b"\n" if line.endswith(b"\n") else b""
    try:
        body = json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except UnicodeEncodeError:  # half of a pair of characters, kept as the log had it
        body = json.dumps(row, separators=(",", ":")).encode("ascii")
    room = len(line) - len(end) - len(body)
    return body + b" " * room + end if room >= 0 else None


def erase_rows(lines, pick, found, said=None):
    """The lines of a log whose rows `pick` (line number, row) chooses, each with its words gone: {line number: its new
    bytes}, for the rows that change. `found` takes every string that went, `said` the ones that are words
    (ERASE_SAID). Raises ValueError for a row that cannot be rewritten in place."""
    new = {}
    for i, line in enumerate(lines, 1):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or not pick(i, e):
            continue
        mine = []
        x = erase_value(e, mine)
        if x != e:
            new[i] = erase_pack(x, line)
            if new[i] is None:
                raise ValueError("left as it was: the row at line %d cannot be rewritten in place" % i)
            found += mine
            for k in ERASE_SAID if said is not None else ():
                if k in e:
                    erase_value(e[k], said, k)
    return new


def erase_quoted(lines, new, lost, whole, loose):
    """The copies of erased words in a log's other rows (erase_quotes), added to `new`: how many rows held one.
    `loose` (line number, row) says where a copy of any length counts: a row that names the turn, a request's record
    written while it ran. Looked for only where a plain run of one of them shows in the raw line, or `loose` may hold."""
    mine, rows, probes = [], {}, set()
    for i, line in enumerate(lines, 1):
        if b'"attachment"' in line or b'"api-request' in line:  # what Claude Code wrote of itself is no copy
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and (erase_harness(e) or e.get("type") in ERASE_OWN):
                erase_strings({k: x for k, x in e.items() if k not in ERASE_KEEP}, mine)
            rows[i] = e
    own = frozenset(mine)
    lost, whole = lost - own, whole - own  # a folder's path, a model's name: said in the turn too, and no copy of it
    for x in lost:
        if len(x) >= ERASE_EXACT:
            runs = re.findall(r"[A-Za-z0-9 _.,:;/()\[\]=+*@#%&!?<>|~^$'-]{" + str(ERASE_EXACT) + ",}", x)
            if runs:
                probes.add(max(runs, key=len)[:64].encode("ascii"))
    copies = 0
    for i, line in enumerate(lines, 1):
        if i in new or not (any(p in line for p in probes) or b'"leafUuid"' in line or b'"api-request-blob"' in line):
            continue
        try:
            e = rows[i] if i in rows else json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or not erase_quotes(e):
            continue
        # a request's record of the system prompt: a message there is a copy only whole, never by what it holds
        system = e.get("type") == "api-request-blob" and (e.get("message") or {}).get("role") == "system"
        x, n = erase_copies(e, lost, whole, own, loose=loose(i, e), within=not system)
        if n:
            new[i] = erase_pack(x, line)
            if new[i] is None:
                raise ValueError("left as it was: the row at line %d cannot be rewritten in place" % i)
            copies += 1
    return copies


def erase_write(path, lines, new):
    """Write the changed lines where they are: each as long as the one it replaces, so nothing after it moves and a
    session still appending to the log is not disturbed. Nothing is written unless every line is still as it was read."""
    with open(path, "r+b") as f:
        at, where = 0, {}
        for i, line in enumerate(lines, 1):
            if i in new:
                f.seek(at)
                if f.read(len(line)) != line:
                    raise ValueError("left as it was: %s changed while it was being read" % short(path, 80))
                where[i] = at
            at += len(line)
        for i, at in where.items():
            f.seek(at)
            f.write(new[i])


def runwatch_exe():
    """The command of runwatch (an optional session watcher), or None without it"""
    exe = shutil.which("runwatch") or os.path.expanduser("~/.local/bin/runwatch")
    return exe if os.path.isfile(exe) else None


def runwatch_forget(sid):
    """Have runwatch take a session's words out of its own records: it keeps each turn's last reply in its event log,
    which an erase of the session's log does not reach. True when it did, False when it could not (one before 1.6.4
    has no `forget`), None without runwatch."""
    exe = runwatch_exe()
    if not exe:
        return None
    try:
        return subprocess.run([exe, "forget", sid, "--quiet"], capture_output=True, text=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def erase_shape(s):
    """What must not change when words go: the turns, who began each and where, their tool calls, and the stretches
    of work"""
    return ([(t.n, t.who, t.line, t.commits, [(c.name, c.id, c.line) for c in t.calls()]) for t in s.turns],
            [[t.n for t in ep] for ep in s.episodes()])


def erase(s, node, why="", yes=False, now=None):
    """Take a turn's words (a run of turns', a stretch of work's) out of the log itself, on the person's word: a
    pasted secret, private data. Not a fold and not `aside`: this cannot be undone. Each row keeps its place, its
    length and its skeleton (ids, times, sizes, the tool a call used), so every line number and node holds and the
    session reads as it did around it; a row that cannot be rewritten so, or a tree that would come out another
    shape, stops it before anything is written. Only the turn's words go: what Claude Code wrote into the turn about
    itself (its instructions, the machine, the system prompt in its record of a request) stays as it is. With the rows
    go their copies: in the log's own rows about the conversation (the last prompt, queued messages, the requests'
    record of each message), the turn's subagents' logs, what came back from the turn after it ended (a subagent's
    hand-back, the notice that a subagent or a background command of its own ended, what that command printed),
    Claude Code's prompt history and what was pasted with the prompt, and ctxtree's own (recall's index, titles, the
    opening, and the questions a bench older than 0.3.0 kept of the session). Without `yes` nothing is written: it
    returns what it would do.
    Returns the count of each; `later`: the turns that what came back landed in; and `also`: other turns that will
    still hold a piece of it, each its own to erase."""
    import tempfile
    now = int(now or time.time())
    if agent_of(s.path) != "claude":
        raise ValueError("erase knows Claude Code's logs only: this one is another agent's, and is left as it is")
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "ctxtree", "kept")
    if inside(s.path, cache):
        raise ValueError("this session's own log is gone: what opens is ctxtree's archive of it (`%s keep`), which "
                         "erase does not rewrite" % YOU)
    first, last = aside_span(s, node)
    turns = s.turns[first.n - 1:last.n]
    why = " ".join(str(why or "").split()) or next((t.aside["why"] for t in turns if t.aside), "")
    if not why:
        raise ValueError("say why it goes: those words stand in its place")
    with open(s.path, "rb") as f:
        lines = f.readlines()
    start, before = first.line, s.turns[last.n].line if last.n < len(s.turns) else len(lines) + 1
    if last.n == len(s.turns) and time.time() - os.path.getmtime(s.path) < ERASE_FRESH:
        raise ValueError("%s is the newest turn of a session still being written (its log changed in the last %d "
                         "minutes): set it aside now (`%s aside`), and erase it once the turn is over"
                         % (last.node, ERASE_FRESH // 60, YOU))
    # its subagents' logs, and theirs: each one's words, and the file that names what each was for
    subs, ids, logs, metas = s.subagents(), [c.id for t in turns for c in t.calls()], {}, {}
    while ids:
        got = subs.get(ids.pop())
        if not got or got[0] in logs:
            continue
        with open(got[0], "rb") as f:
            logs[got[0]] = [f.readlines(), {}, got[1]]
        for line in logs[got[0]][0]:
            ids += re.findall(r'"type":\s*"tool_use",\s*"id":\s*"([^"]+)"', line.decode("utf-8", "replace"))
    # what came back from the turn after it ended is the turn's too: a subagent's hand-back, and the notice that a
    # subagent or a background command of its own ended. Each is a row of a later turn, or lands beside one.
    agents = {os.path.basename(x)[len("agent-"):-len(".jsonl")] for x in logs}
    calls = [c for t in turns for c in t.calls()]
    marks = ["<tool-use-id>%s</tool-use-id>" % c.id for c in calls] + [
        "<task-id>%s</task-id>" % x for x in agents | {background_id(c) for c in calls} if x]

    def back(e):
        origin = e.get("origin") if isinstance(e.get("origin"), dict) else {}
        if e.get("type") == "user" and origin.get("kind") == "peer" and origin.get("from") in agents:
            return True
        notice = notice_of(e)
        return bool(notice) and any(m in notice for m in marks)
    found, said, uuids, came = [], [], set(), []

    def mine(i, e):
        if start <= i < before and erase_carries(e):
            uuids.add(e.get("uuid"))
            return True
        if not start <= i < before and back(e):
            came.append(i)
            return True
        return False
    new = erase_rows(lines, mine, found, said)
    rows = len(new)
    uuids.discard(None)  # a row with no id of its own names no turn
    for log, got in logs.items():
        got[1] = erase_rows(got[0], lambda i, e: erase_carries(e), found, said)
        meta, told = log[:-len(".jsonl")] + ".meta.json", []
        clean = erase_value(got[2], told)
        if clean != got[2]:
            metas[meta], found, said = clean, found + told, said + told
    lost = set(said)
    whole = {x for x in lost if len(x) >= ERASE_WHOLE}
    later = sorted({t.n for t in s.turns for i in came if t.line <= i < (
        s.turns[t.n].line if t.n < len(s.turns) else len(lines) + 1)})
    # tool output too big for a row is a file beside the log, named for its call or named in the row; and what a
    # background command of the turn's printed is a file in the temporary folder, named where the command began
    beside = os.path.join(s.path[:-len(".jsonl")], "tool-results")
    called = {c.id for c in calls} | {m for theirs, _, _ in logs.values() for line in theirs for m in
                                      re.findall(r'"tool_use_id":\s*"([^"]+)"', line.decode("utf-8", "replace"))}
    outputs = {os.path.join(beside, n) for n in (os.listdir(beside) if os.path.isdir(beside) else [])
               if os.path.splitext(n)[0] in called or any(os.path.join(beside, n) in x for x in lost)}
    for c in calls:
        m = re.match(r"\s*Command running in background with ID: (\w+)\. Output is being written to: "
                     r"(.+?[/\\]tasks[/\\]\1\.output)", c.result or "")  # either separator: Windows writes its own
        if m and os.path.isfile(m.group(2)) and not os.path.islink(m.group(2)) and inside(m.group(2), tempfile.gettempdir()):
            outputs.add(m.group(2))
    # copies in the logs' other rows. A request's record of a message is written as the request is made, the last
    # reply's a turn later: there a copy of any length counts, as it does in a row that names the turn.
    zone = s.turns[last.n + 1].line if last.n + 1 < len(s.turns) else len(lines) + 1
    copies = erase_quoted(lines, new, lost, whole, lambda i, e: e.get("leafUuid") in uuids or (
        e.get("type") == "api-request-blob" and start <= i < zone))
    for got in logs.values():
        erase_quoted(got[0], got[1], lost, whole, lambda i, e: e.get("type") == "api-request-blob")
    # read it back before the log is touched: the same turns, calls and stretches of work, or nothing is written
    with tempfile.TemporaryDirectory() as tmp:
        probe = os.path.join(tmp, os.path.basename(s.path))
        with open(probe, "wb") as f:
            f.writelines(new.get(i, line) for i, line in enumerate(lines, 1))
        after = Session(probe)
    if erase_shape(after) != erase_shape(s):
        raise ValueError("left as it was: without its words, %s would read as other turns or other tool calls. "
                         "Set it aside instead (`%s aside`)." % (node, YOU))
    # other turns that will still hold a piece: a line of it word for word, or a long token of it (a key, an id)
    tokens = sorted({m for x in lost for m in re.findall(r"[A-Za-z0-9_+=.~-]{24,}", x)
                     if re.search(r"\d", m) and re.search(r"[A-Za-z]", m)}, key=len, reverse=True)[:60]
    pieces = {ln.strip() for x in whole for ln in x.split("\n") if len(ln.strip()) >= ERASE_WHOLE}
    also = []
    for t in after.turns:
        if first.n <= t.n <= last.n or not (tokens or pieces):
            continue
        text = "\n".join([t.words or ""] + [x if k == "text" else json.dumps(x.args, ensure_ascii=False) + "\n" + (
            x.result or "") for k, x in t.items] + [w for _, w in t.notes])
        if any(k in text for k in tokens) or any(ln.strip() in pieces for ln in text.split("\n")
                                                  if len(ln) >= ERASE_WHOLE):
            also.append(t.node)
    # Claude Code's prompt history: this session's prompts for these turns, and what was pasted with them. A line is a
    # turn's when that turn is the nearest to begin as it was typed, or when it is the turn's words exactly (a prompt
    # typed while the agent worked waits, and its turn begins later).
    history, hist, hist_new, pastes = os.path.join(os.path.dirname(ROOT), "history.jsonl"), [], {}, []
    began = [(t.t0, first.n <= t.n <= last.n) for t in s.turns if t.who in ("you", "command") and t.t0]
    if any(gone for _, gone in began) and os.path.exists(history):
        with open(history, "rb") as f:
            hist = f.readlines()

        def typed(i, e):
            at, shown = e.get("timestamp"), e.get("display")
            if e.get("sessionId") != s.id or not isinstance(at, (int, float)):
                return False
            t0, gone = min(began, key=lambda x: abs(at / 1000.0 - x[0]))
            if not (gone and abs(at / 1000.0 - t0) <= 30) and not (
                    isinstance(shown, str) and len(shown) >= ERASE_EXACT and shown in lost):
                return False
            for x in (e.get("pastedContents") or {}).values() if isinstance(e.get("pastedContents"), dict) else []:
                if isinstance(x, dict) and re.fullmatch(r"[0-9A-Za-z_-]{6,80}", str(x.get("contentHash") or "")):
                    pastes.append(os.path.join(os.path.dirname(ROOT), "paste-cache", x["contentHash"] + ".txt"))
            return True
        hist_new = erase_rows(hist, typed, found)
    out = {"done": False, "session": s.id, "node": node, "first": first.node, "last": last.node, "why": why, "rows": rows,
           "copies": copies, "subagents": sum(1 for _, n, _ in logs.values() if n), "history": len(hist_new),
           "outputs": len(outputs), "chars": sum(len(x) for x in found), "also": also,
           "later": [s.turns[n - 1].node for n in later], "watched": bool(runwatch_exe()), "runwatch": None}
    if not yes:
        return out
    erase_write(s.path, lines, new)
    for log, (theirs, changed, _) in logs.items():
        erase_write(log, theirs, changed)
    for meta, clean in metas.items():
        write_whole(meta, json.dumps(clean))
    if hist_new:
        erase_write(history, hist, hist_new)
    for gone in list(outputs) + pastes:
        try:
            os.remove(gone)
        except OSError:
            pass
    # ctxtree's own copies: recall's index, the titles, the opening. And what a version before 0.3.0 kept of the
    # session, which nothing reads now: the fill's index, and the questions its bench wrote from the session
    sid = os.path.basename(s.path)[:-len(".jsonl")]
    for gone in (recall_cache(sid), recall_cache(sid, "fill"), os.path.join(state_dir(), "bench", "%s.json" % s.id[:8])):
        try:
            os.remove(gone)
        except OSError:
            pass
    try:
        with open(titles_file(), encoding="utf-8") as f:
            titles = json.load(f)
        if titles.pop(s.id, None) is not None:
            write_whole(titles_file(), json.dumps(titles))
    except (OSError, ValueError, AttributeError):
        pass
    save_aside(s.id, load_aside(s.id) + [{"lines": [start, before], "why": why, "at": now, "node": node, "erased": now}])
    if kept_find(os.path.basename(s.path)[:-len(".jsonl")]):  # ctxtree's own archive of it: made again from what is left
        keep(s.path, now)
    opening = os.path.join(state_dir(), "opening-%s.md" % s.id[:8])
    if os.path.exists(opening):
        fresh = Session(s.path)
        write_opening(fresh, budget(level_in_force(), fresh))
    return dict(out, done=True, runwatch=runwatch_forget(s.id))  # another tool's own record of the session, last


def say_erase(r):
    one = r["first"] if r["first"] == r["last"] else "%s to %s" % (r["first"], r["last"])
    what = "%d row%s of its log" % (r["rows"], "" if r["rows"] == 1 else "s") + "".join(
        ", %d %s" % (r[k], name if r[k] != 1 else single) for k, name, single in (
            ("copies", "copies in the log's other rows", "copy in the log's other rows"),
            ("subagents", "subagents' logs", "subagent's log"),
            ("outputs", "files of tool output", "file of tool output"),
            ("history", "lines of the prompt history", "line of the prompt history")) if r.get(k))
    also = ("\nA piece of it is also in %s, word for word (a line, or a key-like token): each is its own turn to erase."
            % ", ".join(r["also"][:12]) + (" and %d more" % (len(r["also"]) - 12) if len(r["also"]) > 12 else "")
            if r["also"] else "")
    later = r.get("later") or []
    back = ("\nWhat came back from it later goes too, in %s (a subagent's report, the notice that a subagent or a "
            "background command ended): the rest of %s is its own to erase."
            % (" and ".join(filter(None, [", ".join(later[:-1]), later[-1]])), "that turn" if len(later) == 1 else
               "those turns") if later else "")
    watch = ("" if not r.get("watched") else
             "\nrunwatch's own record of the session would be cleared too (`runwatch forget`)." if not r["done"] else
             "\nrunwatch's own record of the session is cleared too (`runwatch forget`): not what it had already sent "
             "off this machine (an alert)." if r.get("runwatch") else
             "\nrunwatch still holds its own record of the session (each turn's last reply): `runwatch forget %s` did "
             "not go through (it needs runwatch 1.6.4 or later). Run it yourself." % r["session"])
    reach = ("\nNot reached: what a running session still holds in its window, summaries and titles made from the "
             "words, other sessions' logs, files the turn wrote, and what another tool recorded of the session (a hook "
             "that keeps what was said).")
    if not r["rows"] and not r["copies"] and not r["chars"]:
        return "Nothing left to erase at %s in %s: its words are already gone.%s" % (r["node"], r["session"][:8], also)
    if r["done"]:
        return ("Erased %s in %s: %s, about %s characters. In their place: %s\nEvery row keeps its place and its "
                "ids, so the session reads as it did around it.%s%s%s%s" % (
                    r["node"], r["session"][:8], what, format(r["chars"], ","), r["why"], back, also, watch, reach))
    return ("This would erase %s (%s) in %s: %s, about %s characters. It cannot be undone: nothing is kept anywhere to "
            "bring the words back.%s%s%s%s\nTo do it: %s erase %s %s \"%s\" --yes" % (
                r["node"], one, r["session"][:8], what, format(r["chars"], ","), back, also, watch, reach, YOU, r["session"][:8],
                r["node"], r["why"]))


def erase_command(args, yes=False, previous=False):
    """`ctxtree erase [SESSION] NODE WHY... [--yes]`: what to print"""
    args = list(args)
    session = args.pop(0) if args and not re.fullmatch(r"t\d+(-t?\d+)?|e\d+", args[0]) else None
    if not args:
        sys.exit("name what goes: a turn (t12), a run of turns (t12-t14) or a stretch of work (e3), then why")
    s = Session(the_session(session, previous, write="erase"))
    try:
        return say_erase(erase(s, args[0], " ".join(args[1:]), yes=yes))
    except ValueError as e:
        sys.exit(str(e))


ERASE_LISTED = 40  # other files that hold the text: this many are named, the rest counted
ERASE_LOOK = 20000  # files read under any one folder of another tool's: past that the folder is named as not read through


def elsewhere_tops():
    """Other places on this machine where a session's words can end up: the rest of Claude Code's own folder (file
    backups, shell snapshots, its settings), another agent's sessions, runwatch's records, the temporary folder
    Claude Code writes commands' output to, and the shells' histories. Erase by text looks in them and names what
    holds the text; they are another tool's or the person's own, and it changes none. Of a folder with a great many
    files it reads only the first ERASE_LOOK, and says so."""
    import tempfile
    claude = os.path.dirname(ROOT)
    return [claude, os.path.dirname(CODEX), os.path.join(os.path.dirname(state_dir()), "runwatch")] + \
        sorted(glob.glob(claude + ".json*")) + sorted(glob.glob(os.path.join(tempfile.gettempdir(), "claude-*"))) + [
            os.path.expanduser(x) for x in ("~/.bash_history", "~/.zsh_history", "~/.local/share/fish/fish_history",
                                            "~/.python_history")]


def text_forms(text):
    """How a text can stand in a file's bytes: as it is, and as JSON writes it inside a string (with the characters
    beyond ASCII kept, or escaped). Longest first; none is shorter than the text."""
    forms = {text.encode("utf-8")} | {json.dumps(text, ensure_ascii=a)[1:-1].encode("utf-8") for a in (False, True)}
    return sorted(forms, key=len, reverse=True)


def plain_files(top, skip=()):
    """Every plain file under a folder (or the file itself), no link followed: a pipe or a socket is never opened.
    `skip`: folders and files not to go into, by their full paths."""
    import stat
    skip = {os.path.normcase(os.path.abspath(x)) for x in skip}
    if not os.path.isdir(top) or os.path.islink(top):
        tops = [("", [], [top])] if os.path.lexists(top) else []
    else:
        tops = os.walk(top)
    for root, dirs, names in tops:
        dirs[:] = sorted(d for d in dirs if os.path.normcase(os.path.abspath(os.path.join(root, d))) not in skip)
        for n in sorted(names):
            path = os.path.join(root, n)
            try:
                if stat.S_ISREG(os.lstat(path).st_mode) and os.path.normcase(os.path.abspath(path)) not in skip:
                    yield path
            except OSError:
                continue


def holds(path, forms):
    """Whether a file's bytes hold any of these, looked for without reading the file whole"""
    import mmap
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_size < min(len(x) for x in forms):
                return False
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                return any(m.find(x) >= 0 for x in forms)
    except (OSError, ValueError):
        return False


def text_in(v, text):
    """Whether a value holds the text in any string of it, a name of a field included"""
    if isinstance(v, dict):
        return any((isinstance(k, str) and text in k) or text_in(x, text) for k, x in v.items())
    if isinstance(v, list):
        return any(text_in(x, text) for x in v)
    return isinstance(v, str) and text in v


def erase_text_value(v, text, n, top=False):
    """A row (or a part of one) with one text gone from every string in it, [erased] in its place; `n` counts. The
    rest of each string stays as it was. A thinking block that held it becomes a block of text, since its signature
    would no longer be its own. Left alone: a signature, and the fields that say which row this is and where it hangs
    (ERASE_KEEP, on the row itself): a text found there stays, and is counted by the caller."""
    if isinstance(v, dict):
        if v.get("type") == "thinking" and any(isinstance(x, str) and text in x for k, x in v.items() if k != "signature"):
            n["strings"] += 1
            n["thinking"] += 1
            return {"type": "text", "text": ERASED}
        out = {}
        for k, x in v.items():
            if (top and k in ERASE_KEEP) or k == "signature":
                out[k] = x
                continue
            if isinstance(k, str) and text in k:
                n["strings"] += 1
                k = k.replace(text, ERASED)
            out[k] = erase_text_value(x, text, n)
        return out
    if isinstance(v, list):
        return [erase_text_value(x, text, n) for x in v]
    if isinstance(v, str) and text in v:
        n["strings"] += 1
        return v.replace(text, ERASED)
    return v


def erase_text_lines(lines, text, forms, probe):
    """A log's lines with one text gone: ({line number: its new bytes}, counts). Each new line is exactly as long as
    the one it replaces (erase_pack), so the log can be rewritten where it lies. `left`: rows that still hold the text
    in a field that names the row; `stuck`: rows that could not be written back in place."""
    new, n = {}, {"rows": 0, "strings": 0, "thinking": 0, "left": 0, "stuck": 0}
    for i, line in enumerate(lines, 1):
        if not (probe in line if probe else any(x in line for x in forms)):
            continue
        try:
            e = json.loads(line)
        except ValueError:
            e = None
        if not isinstance(e, dict):  # a torn line, or no row at all: as bytes, each copy overwritten at its own length
            out = line
            for x in forms:
                out = out.replace(x, ERASED.encode("ascii") + b" " * (len(x) - len(ERASED)))
            if out != line:
                new[i] = out
                n["rows"] += 1
            continue
        x = erase_text_value(e, text, n, top=True)
        if x != e:
            packed = erase_pack(x, line)
            if packed is None:
                n["stuck"] += 1
                continue
            new[i] = packed
            n["rows"] += 1
        if text_in(x, text):
            n["left"] += 1
    return new, n


def erase_text_spans(path, forms, guard=False):
    """Where a text stands in a plain file: [(offset, length)], none overlapping. `guard`, for a JSON file: not where
    it would begin inside an escape (an odd run of backslashes before it), which is other text."""
    import mmap
    spans = []
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            for x in forms:  # the longest first: a shorter form inside a longer one is the same copy
                at = m.find(x)
                while at >= 0:
                    back = 0
                    while guard and at - back > 0 and m[at - back - 1] == 0x5C:
                        back += 1
                    if not back % 2 and not any(a < at + len(x) and at < a + k for a, k in spans):
                        spans.append((at, len(x)))
                    at = m.find(x, at + 1)
    except (OSError, ValueError):
        return []
    return sorted(spans)


def same_time(path, write):
    """Do a write to a file and give it back the time it had, unless it is being written now: a session's log is told
    from its folder's others by which was written last (the newest here, the one a /clear cleared), and a text taken
    out of an old one must not make it the newest."""
    was = os.stat(path)
    write()
    if time.time() - was.st_mtime >= ERASE_FRESH:
        os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))


def erase_text_over(data, spans):
    """Bytes with each span overwritten at its own length: [erased], then spaces"""
    out = bytearray(data)
    for at, k in spans:
        out[at:at + k] = ERASED.encode("ascii") + b" " * (k - len(ERASED))
    return bytes(out)


def erase_text_file(path, forms, yes):
    """One plain file with the text overwritten where it stands, each copy at its own length, so the file keeps its
    size and a program still writing to it is not disturbed. A JSON file must still read as JSON afterwards, or it
    is left. Returns how many copies (0: none, or left as it was)."""
    isjson = path.endswith(".json")
    spans = erase_text_spans(path, forms, guard=isjson)
    if not spans:
        return 0
    try:
        if isjson:
            with open(path, "rb") as f:
                json.loads(erase_text_over(f.read(), spans).decode("utf-8"))
        def put():
            with open(path, "r+b") as f:
                for at, k in spans:
                    f.seek(at)
                    f.write(ERASED.encode("ascii") + b" " * (k - len(ERASED)))
        if yes:
            same_time(path, put)
    except (OSError, ValueError):
        return 0
    return len(spans)


def erase_text_own(path, text, forms, yes):
    """One of ctxtree's own files with the text gone, written anew, since nothing else writes to it: JSON as ctxtree
    writes it, and its plain text (an opening). Any other is overwritten where the text stands (erase_text_file).
    Returns whether it held the text and could lose it."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        fresh = None
        if path.endswith(".json"):
            had = json.loads(data.decode("utf-8"))
            if json.dumps(had).encode("utf-8") == data:
                fresh = json.dumps(erase_text_value(had, text, {"strings": 0, "thinking": 0})).encode("utf-8")
        elif path.endswith((".md", ".txt")):
            fresh = data
            for x in forms:
                fresh = fresh.replace(x, ERASED.encode("ascii"))
        if fresh is None:
            return erase_text_file(path, forms, yes)
        if fresh != data and yes:
            with whole(path) as f:
                f.write(fresh)
        return int(fresh != data)
    except (OSError, ValueError):
        return erase_text_file(path, forms, yes)


def erase_text_archive(archive, text, forms, probe, yes):
    """One of ctxtree's own archives of a session (`keep`) with the text gone from every file in it: how many of its
    files held it. Its logs lose it row by row, as a session's own log does; the rest byte for byte."""
    import io, tarfile
    held, members = 0, []
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for m in tar:
                data = tar.extractfile(m).read() if m.isfile() else None
                if data is not None and any(x in data for x in forms):
                    if m.name.endswith(".jsonl"):
                        lines = data.splitlines(keepends=True)
                        new, _ = erase_text_lines(lines, text, forms, probe)
                        fresh = b"".join(new.get(i, line) for i, line in enumerate(lines, 1))
                    else:
                        fresh = data
                        for x in forms:
                            fresh = fresh.replace(x, ERASED.encode("ascii") + b" " * (len(x) - len(ERASED)))
                    held += fresh != data
                    data = fresh
                members.append((m, data))
        if held and yes:
            with whole(archive) as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
                for m, data in members:
                    tar.addfile(m, io.BytesIO(data) if data is not None else None)
    except (OSError, tarfile.TarError, EOFError, ValueError):
        return 0
    return held


def erase_text(text, yes=False, now=None):
    """Take one exact text out of everything Claude Code and ctxtree keep on this machine, on the person's word: a key
    or a password that got into a session and spread from there. Where `erase` takes a turn's words, this takes one
    text wherever it went, and leaves every other word as it was: [erased] stands in its place. Reached: every
    session's log in every folder, their subagents' logs, the tool output kept beside them and the other files of
    Claude Code's projects folder (its notes on a project), the prompt history, what was pasted, ctxtree's own state,
    cache and archives, and runwatch's record of each session that held it (`runwatch forget`). A log is rewritten
    where it lies, each row as long as it was, so a session still writing to it is not disturbed; a log that would
    read as other turns or tool calls without the text is left, and said. Other files that hold the text (the rest
    of ~/.claude, another agent's logs, the shells' histories) are named and not changed. Without `yes` nothing is
    written: it returns what it would do. Only exact copies are found: not the text encoded, cut or reworded.
    Returns the counts, the sessions and their turns, and what was left."""
    import tempfile
    now = now or time.time()
    if len(text) < ERASE_EXACT or len(text.strip()) < ERASE_EXACT:
        raise ValueError("give at least %d characters: a shorter text stands in too many places to be one secret"
                         % ERASE_EXACT)
    forms = text_forms(text)
    runs = re.findall(r"[A-Za-z0-9 _.,:;()\[\]=+*@#%!?|~^$'-]{6,}", text)
    probe = max(runs, key=len).encode("ascii") if runs else None  # stands the same in a file however it was written
    seek = [probe] if probe else forms
    claude = os.path.dirname(ROOT)
    out = {"done": False, "chars": len(text), "sessions": [], "rows": 0, "thinking": 0, "left": 0, "stuck": [],
           "refused": [], "files": [], "loose": 0, "own": [], "archives": 0, "history": 0, "elsewhere": [], "more": 0,
           "unread": [],
           "running": [], "forgot": None, "watched": bool(runwatch_exe())}
    todo, sessions = [], {}

    def session_of(path):  # the session a file under the projects folder belongs to, as {…}, made once
        rel = os.path.relpath(path, ROOT).split(os.sep)
        if len(rel) < 2:
            return None
        sid = rel[1][:-len(".jsonl")] if len(rel) == 2 and rel[1].endswith(".jsonl") else rel[1] if len(rel) > 2 else None
        if not sid or not (len(rel) == 2 or os.path.exists(os.path.join(ROOT, rel[0], sid + ".jsonl"))):
            return None
        return sessions.setdefault(sid, {"session": sid, "cwd": "", "rows": 0, "nodes": [], "beside": 0})

    def log(path, mine):
        """A log's rows: planned, counted. `mine`: the session it is the own log of, or None"""
        with open(path, "rb") as f:
            lines = f.readlines()
        new, n = erase_text_lines(lines, text, forms, probe)
        out["left"] += n["left"]
        if n["stuck"]:
            out["stuck"].append(path)
        if not new:
            return 0
        if mine is not None:
            try:
                before = Session(path)
                with tempfile.TemporaryDirectory() as tmp:
                    trial = os.path.join(tmp, os.path.basename(path))
                    with open(trial, "wb") as f:
                        f.writelines(new.get(i, line) for i, line in enumerate(lines, 1))
                    after = Session(trial)
                if erase_shape(after) != erase_shape(before):
                    out["refused"].append(path)
                    return 0
                starts = [t.line for t in before.turns]
                mine["cwd"] = before.cwd or ""
                mine["nodes"] = [t.node for k, t in enumerate(before.turns) if any(
                    t.line <= i < (starts[k + 1] if k + 1 < len(starts) else len(lines) + 1) for i in new)]
            except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
                pass  # a log ctxtree cannot read as a session is no session of its own: its rows go all the same
            if now - os.path.getmtime(path) < ERASE_FRESH:
                out["running"].append(mine["session"])
        todo.append((path, lines, new))
        out["rows"] += n["rows"]
        out["thinking"] += n["thinking"]
        return n["rows"]
    # Claude Code's projects folder: every session's log, and all that lies beside them
    for path in plain_files(ROOT):
        if not holds(path, seek):
            continue
        mine = session_of(path)
        if path.endswith(".jsonl"):
            own = mine is not None and os.path.dirname(os.path.dirname(path)) == ROOT
            rows = log(path, mine if own else None)
            if mine is not None and own:
                mine["rows"] += rows
            elif rows:
                if mine is not None:
                    mine["beside"] += 1
                out["files"].append(path)
        elif erase_text_file(path, forms, yes):
            if mine is not None:
                mine["beside"] += 1
            out["files"].append(path)
        elif holds(path, forms):
            out["stuck"].append(path)
    out["sessions"] = sorted((x for x in sessions.values() if x["rows"] or x["beside"]), key=lambda x: x["session"])
    out["loose"] = len(out["files"]) - sum(x["beside"] for x in out["sessions"])  # a project's notes: no session's
    # the prompt history, and what was pasted with a prompt
    history = os.path.join(claude, "history.jsonl")
    if os.path.isfile(history) and holds(history, seek):
        out["history"] = log(history, None)
    for path in plain_files(os.path.join(claude, "paste-cache")):
        if erase_text_file(path, forms, yes):
            out["files"].append(path)
            out["loose"] += 1
    # ctxtree's own: what it noted and wrote stays, without the text; what it only keeps to be quick is made again
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "ctxtree")
    quick = [os.path.join(cache, d) for d in ("recall", "fill", "kept")]
    for top in (state_dir(), cache):
        for path in plain_files(top):
            if not holds(path, forms):
                continue
            if any(inside(path, q) for q in quick):
                if yes:
                    try:
                        os.remove(path)
                    except OSError:
                        out["stuck"].append(path)
                        continue
                out["own"].append(path)
            elif path.endswith(".jsonl"):
                if log(path, None):
                    out["own"].append(path)
            elif erase_text_own(path, text, forms, yes):
                out["own"].append(path)
            else:
                out["stuck"].append(path)
    for archive in sorted(glob.glob(os.path.join(kept_dir(), "*.tar.gz"))):
        if erase_text_archive(archive, text, forms, probe, yes):
            out["archives"] += 1
    if yes:
        for path, lines, new in todo:
            try:
                same_time(path, lambda p=path, was=lines, now_=new: erase_write(p, was, now_))
            except (OSError, ValueError):
                out["stuck"].append(path)
        for x in out["sessions"]:  # ctxtree's index of each: made again from the log as it now is
            for gone in (recall_cache(x["session"]), recall_cache(x["session"], "fill")):
                try:
                    os.remove(gone)
                except OSError:
                    pass
        if out["watched"]:  # another tool's own record of those sessions
            out["forgot"] = [x["session"] for x in out["sessions"] if runwatch_forget(x["session"])]
    # what else holds it, named and left: other tools' files and the person's own are theirs to change
    # A folder of theirs with a great many files (a job's working files, a scratch folder) is read only so far, and
    # named: on the author's machine one held two million, and reading them took five minutes.
    handled, seen = [ROOT, history, os.path.join(claude, "paste-cache"), state_dir(), cache, kept_dir()], set()
    done = {os.path.normcase(os.path.abspath(x)) for x in handled}
    watch = os.path.join(os.path.dirname(state_dir()), "runwatch")
    for top in elsewhere_tops():
        inner = os.path.isdir(top) and not os.path.islink(top)
        try:
            kids = [os.path.join(top, n) for n in sorted(os.listdir(top))] if inner else [top]
        except OSError:
            continue
        for kid in kids:
            if os.path.normcase(os.path.abspath(kid)) in done:
                continue
            for k, path in enumerate(plain_files(kid, skip=handled)):
                if k >= ERASE_LOOK:
                    out["unread"].append(kid)
                    break
                if path in seen or not holds(path, forms):
                    continue
                seen.add(path)
                if not yes and out["watched"] and out["sessions"] and inside(path, watch):
                    continue  # runwatch's record of those sessions: it is asked to forget them, and what is left is named then
                if len(out["elsewhere"]) < ERASE_LISTED:
                    out["elsewhere"].append(path)
                else:
                    out["more"] += 1
    out["found"] = bool(out["rows"] or out["files"] or out["own"] or out["archives"] or out["history"])
    return dict(out, done=bool(yes))


def say_erase_text(r):
    def count(n, one, many):
        return "%s %s" % (format(n, ","), one if n == 1 else many)
    home = os.path.expanduser("~")

    def where(p):
        return short(p, 110) if not p.startswith(home) else "~" + short(p[len(home):], 108)
    parts = []
    if r["sessions"]:
        parts.append("%s in %s:" % (count(sum(x["rows"] for x in r["sessions"]), "row", "rows"),
                                    count(len(r["sessions"]), "session", "sessions")))
        for x in r["sessions"][:30]:
            nodes = ", ".join(x["nodes"][:8]) + (" and %d more turns" % (len(x["nodes"]) - 8) if len(x["nodes"]) > 8 else "")
            parts.append("    %s  %s%s%s" % (x["session"][:8], short(x["cwd"], 50) if x["cwd"] else "",
                                             "  " + nodes if nodes else "",
                                             "  (and %s beside its log)" % count(x["beside"], "file", "files")
                                             if x["beside"] else ""))
        if len(r["sessions"]) > 30:
            parts.append("    and %d more sessions" % (len(r["sessions"]) - 30))
    if r["thinking"]:
        parts.append("  %s held it: each becomes [erased] whole, since a thinking block cannot be changed in part"
                     % count(r["thinking"], "thinking block", "thinking blocks"))
    if r["history"]:
        parts.append("  %s of the prompt history" % count(r["history"], "line", "lines"))
    if r["loose"]:
        parts.append("  %s of Claude Code's (text pasted with a prompt, its notes on a project)"
                     % count(r["loose"], "other file", "other files"))
    if r["own"] or r["archives"]:
        parts.append("  ctxtree's own: %s" % ", ".join(filter(None, [
            count(len(r["own"]), "file", "files") if r["own"] else "",
            count(r["archives"], "archive of a kept session", "archives of kept sessions") if r["archives"] else ""])))
    tail = []
    if r["refused"]:
        tail.append("Left as %s: without that text, %s would read as other turns or other tool calls:\n%s" % (
            "it was" if len(r["refused"]) == 1 else "they were", "this log" if len(r["refused"]) == 1 else "these logs",
            "\n".join("    " + where(p) for p in r["refused"][:10])))
    if r["stuck"]:
        tail.append("Could not be rewritten where %s, and still %s it:\n%s" % (
            "it lies" if len(r["stuck"]) == 1 else "they lie", "holds" if len(r["stuck"]) == 1 else "hold",
            "\n".join("    " + where(p) for p in r["stuck"][:10])))
    if r["left"]:
        tail.append("%s it in a field that names the row itself (its folder, its branch): left, since the log is "
                    "read by those." % count(r["left"], "row still holds", "rows still hold"))
    if r["elsewhere"]:
        tail.append("Also %s it, and %s not changed (another tool's, or your own, to deal with):\n%s%s" % (
            "holds" if len(r["elsewhere"]) + r["more"] == 1 else "hold",
            "is" if len(r["elsewhere"]) + r["more"] == 1 else "are",
            "\n".join("    " + where(p) for p in r["elsewhere"]),
            "\n    and %d more" % r["more"] if r["more"] else ""))
    if r["unread"]:
        tail.append("Not read through, for the many files in %s (more than %s): %s. If the text could be there, look "
                    "for it yourself." % ("it" if len(r["unread"]) == 1 else "each", format(ERASE_LOOK, ","),
                                          ", ".join(where(p) for p in r["unread"][:8])))
    if r["running"]:
        tail.append("Still being written: %s. A session that is open holds the text in its window, and can write it "
                    "again: clear it (/clear) or quit it, then run this once more."
                    % ", ".join(x[:8] for x in r["running"]))
    if os.environ.get("CLAUDECODE"):
        tail.append("This ran inside a Claude Code session: that session read the text to pass it here, and holds "
                    "it in its window until it is cleared.")
    if r["watched"]:
        forgot = r.get("forgot")
        if r["sessions"]:
            tail.append("runwatch's own record of each of those sessions would be cleared too (`runwatch forget`)."
                        if not r["done"] else
                        "runwatch's own record of each of those sessions is cleared too (`runwatch forget`): not what "
                        "it had already sent off this machine (an alert)."
                        if forgot is not None and len(forgot) == len(r["sessions"]) else
                        "runwatch still holds its own record of some of those sessions: `runwatch forget <session>` "
                        "did not go through for each (it needs runwatch 1.6.4 or later). Run it yourself.")
    rotate = ("If it is a key or a password, change it where it was issued. Erasing it here does not make it safe again: "
              "every request that held it sent it to the model's provider, and only exact copies are found, not the "
              "text encoded, cut short or reworded.")
    if not r["found"]:
        return "\n".join(["That text (%s characters) is in none of Claude Code's logs here, nor in ctxtree's own files."
                          % format(r["chars"], ",")] + tail)
    head = ("Erased that text (%s characters, shown nowhere), [erased] in its place:"
            if r["done"] else "This would erase that text (%s characters, shown nowhere), [erased] in its place:"
            ) % format(r["chars"], ",")
    end = ([] if r["done"] else ["It cannot be undone: nothing is kept anywhere to bring the text back. Every other "
                                 "word stays as it was.\nTo do it: %s erase --text --yes (and give the text again)" % YOU])
    return "\n".join([head] + ["  " + p if not p.startswith(" ") else p for p in parts] + tail + [rotate] + end)


def erase_text_command(yes=False):
    """`ctxtree erase --text [--yes]`: what to print. The text is typed or pasted at a prompt that does not show it, or
    comes in on a pipe: never as an argument, which the shell's history keeps, other programs can read while it
    runs, and a session's log would hold. At a prompt, the one run can go on to do it: the text is asked for once."""
    import getpass
    typed = sys.stdin.isatty()
    if typed:
        text = getpass.getpass("The text to erase (it is not shown as you type or paste it): ")
    else:
        try:
            text = sys.stdin.buffer.read().decode("utf-8")
        except UnicodeDecodeError:
            sys.exit("that is not text ctxtree can read (UTF-8)")
        text = text[:-1] if text.endswith("\n") else text  # the line's own end, as echo and a here-document add it
        text = text[:-1] if text.endswith("\r") else text

    def said(r):  # a file's own name could hold it
        return say_erase_text(r).replace(text, "[the text]")
    print("Looking through every session's log and ctxtree's own files, then the other places a session's words can "
          "reach. This can take a minute.", file=sys.stderr)
    try:
        r = erase_text(text, yes=yes)
        print(said(r))
        if typed and not yes and r["found"]:
            if input("Type erase to do it now (anything else leaves everything as it is): ").strip().lower() == "erase":
                print(said(erase_text(text, yes=True)))
    except ValueError as e:
        sys.exit(str(e))
    return 0


NEWEST_WORDS = 3  # the user's newest messages, kept however short; older ones only if they say more than a word or two


def last_said(turns):
    """Claude's last words in these turns, newest first: (the turn, its words), or (None, "")"""
    for t in reversed(turns):
        said = [x for k, x in t.items if k == "text" and x.strip()]
        if said and not t.aside:  # a wrong turn's answer is not quoted back as where things stand
            return t, said[-1].strip()
    return None, ""


def still_running(s):
    """Commands the session started in the background that hadn't reported when its log ends: (turn, call), oldest
    first. Reported means a notice naming the call or its task, or a TaskStop on it."""
    told = set(s.notices)
    for t in s.turns:
        for c in t.calls():
            if c.name == "TaskStop" and isinstance(c.args, dict):
                told.add("task:%s" % (c.args.get("task_id") or c.args.get("shell_id") or ""))
    return [(t, c) for t, c in background(s) if c.id not in told and "task:" + background_id(c) not in told]


def background_id(c):
    """The task id a call that started a background command was given, or "" (a result that only quotes the words,
    such as a search through logs, doesn't count)"""
    m = re.match(r"\s*Command running in background with ID: (\w+)", c.result or "")
    return m.group(1) if m else ""


def background(s):
    """Every call that started a background command: (turn, call)"""
    return [(t, c) for t in s.turns for c in t.calls() if background_id(c)]


def standing(s, words=True, chars=STANDING, running=True):
    """What a session stands on, in one capped block: the user's latest words word for word, the commands still running
    in the background, the nodes pinned in it, and the files it and its subagents changed (and whether they changed
    after). Put back after a compaction, where a summary is all that is left of the rest, and carried in every
    opening. Empty when there is nothing to say."""
    parts, left = [], chars
    if words:
        yours = [t for t in s.turns if t.who == "you" and t.words.strip() and not (t.aside or {}).get("erased")
                 and not t.words.lstrip().startswith(("<", "Base directory for this skill"))]
        picked, used = [], 0
        for i, t in enumerate(reversed(yours[-24:])):
            text = t.words.strip()
            if i >= NEWEST_WORDS and len(text.split()) < 4:
                continue  # an older "done" or "go" says little without what it answered: room for longer words
            text = text if len(text) <= 700 else text[:700] + " [... open %s for the rest]" % t.node
            if picked and (used + len(text) > chars // 2 or len(picked) == 8):
                break
            picked.append("  %s (%s%s): %s" % (t.node, stamp(t.t0) if t.t0 else "?", ", set aside: %s" % one_line(
                t.aside["why"], 200) if t.aside else "", text.replace("\n", "\n    ")))
            used += len(text)
        if picked:
            parts.append("The user's latest words, word for word, newest last:\n" + "\n".join(reversed(picked)))
            # a short reply ("yes all", "go") means what it answers: Claude's last words before it
            before, last = last_said(s.turns[:yours[-1].n - 1])
            if last:
                last = last if len(last) <= 1500 else last[:1500] + " [... open %s for the rest]" % before.node
                parts.append("What Claude said just before the user's newest words (%s):\n  %s" % (
                    before.node, last.replace("\n", "\n  ")))
            # and where it got to after them, when the session went on past them: often the plan for what comes next
            after, last = last_said(s.turns[yours[-1].n - 1:])
            if last:
                last = last if len(last) <= 1500 else last[:1500] + " [... open %s for the rest]" % after.node
                parts.append("What Claude said last, after the user's newest words (%s):\n  %s" % (
                    after.node, last.replace("\n", "\n  ")))
    if running:  # their notices still come, to whatever session is open here then: say what they are about
        bg = ["  %s (%s): %s" % (c.node, stamp(t.t0) if t.t0 else "?", one_line(
            (c.args or {}).get("description") or (c.args or {}).get("command") or c.name, 160))
              for t, c in still_running(s)[-6:]]
        if bg:
            parts.append("Commands it started in the background that hadn't reported yet (their notices may still "
                         "arrive):\n" + "\n".join(bg))
    pinned = []
    for node in load_pins(s.id):
        body = open_node(s, node)
        if body:
            pinned.append("  %s: %s" % (node, (body if len(body) <= 900 else body[:900] + " [... open %s]" % node)
                                         .replace("\n", "\n    ")))
    if pinned:
        parts.append("Pinned in this session (`%s pin <node>` adds one):\n" % ME + "\n".join(pinned))
    changed = {}
    for t in s.turns:
        for c in t.calls():
            path = (c.args or {}).get(EDITS.get(c.name, ""), "") if isinstance(c.args, dict) else ""
            if path and not c.error:
                changed[path] = t.t1 or t.t0
    theirs = subagent_edits(s)  # a subagent's edits are the session's too
    for path, at in theirs.items():
        changed[path] = max(changed.get(path) or 0, at or 0) or None
    files = []
    def inside(p):  # in the session's folder: by the platform's own paths (\ on Windows, and another drive is not)
        if not s.cwd:
            return False
        top = os.path.normcase(os.path.abspath(s.cwd))
        try:
            return os.path.normcase(os.path.commonpath([os.path.abspath(p), top])) == top and os.path.abspath(p) != top
        except ValueError:
            return False
    # its own commands change files too (a git pull or checkout, a sed): a change inside one of its turns that ran a
    # command other than an edit is taken as its own, not someone else's after it; and so is one made while a command
    # it ran in the background was going, from the turn that started it to the notification that it ended
    ran = [(t.t0, t.t1) for t in s.turns if t.t0 and any(c.name not in EDITS for c in t.calls())]
    for t, c in background(s):
        ended = s.notices.get(c.id) or s.notices.get("task:" + background_id(c))
        if t.t0 and ended:
            ran.append((t.t0, ended))

    def its_own(when):
        return any(t0 - 1 <= when <= t1 + 5 for t0, t1 in ran)

    for path, at in sorted(changed.items(), key=lambda kv: (not inside(kv[0]), -(kv[1] or 0)))[:12]:
        shown = os.path.relpath(path, s.cwd) if inside(path) else short(path, 100)
        if not os.path.exists(path):
            files.append("  %s: gone since" % shown)
        elif at and os.path.getmtime(path) > at + 5 and not its_own(os.path.getmtime(path)):
            files.append("  %s: changed after this session last edited it" % shown)
        else:
            files.append("  " + shown)
    if files:
        parts.append("Files this session%s edited, this folder's first, newest first (read them fresh, not from memory):\n"
                     % (" and its subagents" if theirs else "") + "\n".join(files))
    out = []
    for p in parts:
        sep = 2 if out else 0  # the blank line between parts counts too
        if sep + len(p) > left:
            cut = "\n  [... capped: `%s standing` shows all]" % ME
            if left - sep - len(cut) > 0:
                out.append(p[:left - sep - len(cut)] + cut)
            break
        out.append(p)
        left -= sep + len(p)
    return "\n\n".join(out)


def live():
    """The sessions running on this machine now, from runwatch (an optional session watcher): session id -> its row.
    Empty without it."""
    exe = shutil.which("runwatch") or os.path.expanduser("~/.local/bin/runwatch")
    try:
        out = subprocess.run([exe, "ps", "--json", "--here"], capture_output=True, text=True, timeout=8).stdout
        rows = json.loads(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    rows = rows.get("sessions", []) if isinstance(rows, dict) else rows
    return {r["session"]: r for r in rows if isinstance(r, dict) and r.get("session")}


def where_it_runs(row):
    reach = row.get("reach") if isinstance(row.get("reach"), dict) else {}
    if reach.get("kind") == "tmux":
        return "in tmux session %s" % str(reach.get("target") or "?").split(":")[0]
    if reach.get("kind") == "window":
        return "in a terminal of its own"
    return "in the background"


def usd(amount):
    return ", about $%.2f at list price" % amount if amount is not None else ""


def ways_back(s, level, now=None, opening=None):
    """The two ways back to a session, and which is cheaper now: straight back (a re-read while the cache is warm, a
    re-cache of the whole window once it has cooled) or a fresh start from the folded view. "resumes": whether a
    `claude --resume` of it brings back what it held (not where its last fold left stale links: stale_link); the
    prices and "back_first" say nothing of that, since switching to it where it is still open is going back too."""
    now = now or time.time()
    if opening is None:
        opening = len(prime(s, budget(level, s))[0]) // CHARS
    left = TTL - (now - s.last_active())
    write, read = WRITE.get(s.model or ""), READ.get(s.model or "")
    rate = read if left > 0 else write
    fresh = start_tokens(os.path.dirname(s.path)) + opening
    back_usd = s.window * rate / 1e6 if rate else None
    fresh_usd = fresh * write / 1e6 if write else None
    back_first = back_usd < fresh_usd if back_usd is not None and fresh_usd is not None else left > 0
    return {"warm_minutes": int(left // 60 + 1) if left > 0 else 0, "back_usd": back_usd, "fresh": fresh,
            "fresh_usd": fresh_usd, "back_first": back_first, "resumes": not s.stale_links}


def card(s, level, running=None, named=False, before=False):
    """Where you left off, in plain words, and what each way back costs. `running` is live()'s answer; `named` when the
    session was asked for by id, so its commands name it too; `before` when it is read inside another session, which
    it is then the one before."""
    now, last = time.time(), s.last_active()
    eps = s.episodes()
    # the latest stretch of work you spoke in: an agent left running can end on stretches of background notices
    mine = next((ep for ep in reversed(eps) if any(t.who == "you" for t in ep)), eps[-1] if eps else None)
    task = task_of(mine) if mine else None
    me = (lambda verb: "%s %s %s" % (YOU, verb, s.id[:8])) if named else (lambda verb: "%s %s" % (YOU, verb))
    latest = next((t for t in reversed(s.turns) if t.who == "you" and not t.aside), None)
    opening = len(prime(s, budget(level, s))[0]) // CHARS
    out = ["%s: %s (%s) was active %s, %s." % (
        os.path.basename(s.cwd or "?"), "the session here before this one" if before else "your last session here",
        s.id[:8], stamp(last), ago(now - last))]
    if task:
        out.append('The task: "%s"' % one_line(heading_words(task), 150))
    if latest and latest is not task:
        out.append('Last you said: "%s"' % one_line(heading_words(latest), 150))
    row = (running or {}).get(s.id)
    if row:
        state = {"working": "working on it right now", "needs-input": "waiting for you",
                 "done": "done and waiting for your next message"}.get(row.get("state"), row.get("state") or "open")
        out.append("It's still open %s, %s." % (where_it_runs(row), state))
    w = ways_back(s, level, now, opening)
    if not s.window:
        out += ["", "  %s   start a new session from the folded view" % me("resume")]
    elif not row and not w["resumes"]:  # open somewhere, it is fine as it runs: switching to it is going back
        out += ["", "Start fresh from the folded view: about %dk tokens%s, with every word still reachable."
                % (w["fresh"] // 1000, usd(w["fresh_usd"])),
                "  " + me("resume"),
                "Not `claude --resume`: since its last fold, a resume of it wouldn't come back as it was."]
        if mend_fixes(s.path):  # folded before the mend shipped: put right, it resumes as it was
            out += ["Going back instead %s: %dk tokens%s. Put its log right first, and then a resume brings back "
                    "its fold:" % ("reopens its whole window cold" if w["warm_minutes"] <= 0 else "re-reads its window",
                                   s.window // 1000, usd(w["back_usd"])),
                    "  %s mend %s" % (YOU, s.id[:8])]
    elif w["back_first"]:
        out += ["", "Cheaper now: go straight back while its cache is warm, about %d more minutes%s."
                % (w["warm_minutes"], ": about $%.2f to re-read %dk tokens" % (w["back_usd"], s.window // 1000)
                   if w["back_usd"] is not None else ""),
                "  " + ("switch to it %s" % where_it_runs(row) if row else "claude --resume %s" % s.id),
                "Starting fresh from the folded view instead: about %dk tokens%s." % (w["fresh"] // 1000, usd(w["fresh_usd"]))]
    else:
        out += ["", "Cheaper now: start fresh from the folded view: about %dk tokens%s, with every word still reachable."
                % (w["fresh"] // 1000, usd(w["fresh_usd"])),
                "  " + me("resume"),
                "Going back instead %s: %dk tokens%s." % (
                    "reopens its whole window cold" if w["warm_minutes"] <= 0 else "re-reads its window",
                    s.window // 1000, usd(w["back_usd"]))]
    out += ["", "  %s   read the folded view yourself" % me("show"),
            "  %s level   see or change how much it holds (now %s)" % (YOU, level)]
    return "\n".join(out)


def ends_on_answer(e):
    """Of a row near a log's end: True when it is the agent's words with no tool call after them (its turn ended on an
    answer), False when it leaves work or a prompt hanging (a tool call or its result, a prompt, an interrupt, an
    error in a reply's place), None when it says nothing either way (a command's output, a hook's row, thinking)"""
    message = e.get("message") if isinstance(e.get("message"), dict) else {}
    content = message.get("content")
    blocks = [x for x in content if isinstance(x, dict)] if isinstance(content, list) else []
    if e.get("type") == "assistant":
        if message.get("model") == "<synthetic>" or any(x.get("type") == "tool_use" for x in blocks):
            return False
        return True if any(x.get("type") == "text" and (x.get("text") or "").strip() for x in blocks) else None
    if e.get("type") != "user":
        return None
    if any(x.get("type") == "tool_result" for x in blocks) or text_of(content).startswith("[Request interrupted"):
        return False
    return False if starter(e) in ("you", "peer", "task", "sdk") else None


def tail(path, size=262144):
    """The end of a session's log, read fast: when it last worked, its window and model, its folder, the last thing
    a person said, whether its last turn ended on the agent's answer ("answered"), and the session it was continued
    in, if Claude Code says so at its end ("continued": a fork took the conversation on, such as one sent to the
    background, and nothing was said here since). Enough to tell warm from cooled without reading the whole file."""
    info = {"last": None, "window": 0, "model": None, "cwd": None, "said": "", "entrypoint": None, "answered": None,
            "continued": None}
    replied = None  # when the reply the window is read from was written
    with open(path, "rb") as f:
        f.seek(0, 2)
        end = f.tell()
        f.seek(max(0, end - size))
        chunk = f.read().decode("utf-8", "replace").splitlines()
    for line in reversed(chunk[1:] if end > size else chunk):  # the first line of a cut chunk is half a line
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain"):
            continue
        info["cwd"] = info["cwd"] or e.get("cwd")
        info["entrypoint"] = info["entrypoint"] or e.get("entrypoint")  # sdk-cli: a run made by a program (claude -p)
        message = e.get("message") if isinstance(e.get("message"), dict) else {}
        if e.get("type") == "continued-in" and info["last"] is None:  # the log's last word: nothing was said after it
            info["continued"] = str(e.get("continuedInSessionId") or "") or None
        if e.get("type") in ("user", "assistant") and info["last"] is None:
            info["last"] = when(e)
        if info["answered"] is None:  # the newest row that says: the rows are read newest first
            info["answered"] = ends_on_answer(e)
        usage = message.get("usage")
        if e.get("type") == "assistant" and not info["model"] and isinstance(usage, dict) and \
                message.get("model") not in (None, "<synthetic>"):
            info["window"] = sum(usage.get(k) or 0 for k in
                                 ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            info["model"], replied = message["model"], when(e)
        if e.get("type") == "user" and not info["said"] and starter(e) == "you":
            info["said"] = text_of(message.get("content"))
        if not info["said"] and (queued(e) or ("",))[0] == "you":  # typed while the agent worked
            info["said"] = queued(e)[1]
        if info["last"] and info["model"] and info["said"] and info["cwd"]:
            break
    info["last"], info["answered"] = info["last"] or os.path.getmtime(path), bool(info["answered"])
    # After a fold in place the newest replies in the log are the ones it kept, written again: with counts of 0, or by
    # an older Claude Code with what the window held before the fold. Until a reply comes after the fold, the window is
    # what the fold left. The fold's time is in whole seconds, so a reply of that same second is a kept one: the fold is
    # noted before its compaction is done, and no new reply comes that soon.
    folded = inplace(os.path.basename(path))
    if folded.get("folded") and isinstance(folded.get("tokens"), int) and \
            (not info["window"] or int(replied or 0) <= folded["folded"]):
        info["window"] = folded["tokens"]
    return info


def span(turns):
    return "%s-%s" % (turns[0].node, turns[-1].node)


def titles_file():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "ctxtree", "titles.json")


def load_titles(sid):
    try:
        with open(titles_file(), encoding="utf-8") as f:
            return json.load(f).get(sid, {})
    except (OSError, ValueError):
        return {}


TITLES_ASK = ("Each block below is a stretch of work from a coding session. Give each a title of 3 to 6 plain words "
              "that says what was done. Reply with JSON only: an object from the block's name (e1, e2, ...) to its title.")
# A small local model asked the above names a topic ("Release and Versioning"); asked this, it names what was done and
# to what ("Release v0.2.16 after approval"), with no number that isn't in the block: measured on 91 stretches of 12
# sessions against Haiku, 2026-12-15
TITLES_LIKE = ("Merge PR 41 and tag 1.2.0", "Fix the sweep test for moved logs", "Write a brief to runwatch on the bar",
               "Release lane 0.9.0 after approval")
TITLES_UNLIKE = ("Release and Versioning", "Code Review and Analysis")
TITLES_ASK_LOCAL = (
    "Each block below is a stretch of work from a coding session: what the user said, then the agent's tool calls. "
    "Give each a title of 3 to 6 words that says what was done in it: start with a verb, and name the thing it was "
    "done to, with the PR number, version or file the block names. Not a topic, and not the user's words. Like these: "
    + ", ".join('"%s"' % t for t in TITLES_LIKE) + ". Not like these: " + ", ".join('"%s"' % t for t in TITLES_UNLIKE)
    + ". Reply with JSON only: an object from the block's name (e1, e2, ...) to its title.")
TITLES_BATCH = 10  # stretches in one ask of a local model: a session's 57 would outrun its window, and it drops the start


def ollama_ask(name, text, timeout=300):
    """One answer from a model on an Ollama server (OLLAMA_HOST, else this machine's default), shaped like claude -p's
    JSON so make_titles reads both alike. A server that isn't there, or that won't answer (a model it doesn't have),
    is a ConnectionError: so it is for every ask after."""
    import http.client
    import urllib.parse
    host = os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434"
    at = urllib.parse.urlsplit(host if "://" in host else "http://" + host)
    if at.scheme not in ("http", "https") or not at.hostname:
        raise ValueError("OLLAMA_HOST is %r: a server's http:// or https:// address, or host:port" % host)
    body = {"model": name, "prompt": text, "stream": False, "think": False, "format": "json", "keep_alive": "5m",
            "options": {"temperature": 0, "num_ctx": 16384}}
    talk = (http.client.HTTPSConnection if at.scheme == "https" else http.client.HTTPConnection)(
        at.hostname, at.port, timeout=timeout)
    try:
        talk.request("POST", at.path.rstrip("/") + "/api/generate", json.dumps(body), {"Content-Type": "application/json"})
        r = talk.getresponse()
        reply = r.read()
    finally:
        talk.close()
    if r.status != 200:
        raise ConnectionError("it answered %d: %s" % (r.status, one_line(reply.decode("utf-8", "replace"), 160)))
    return json.dumps({"result": json.loads(reply).get("response") or ""})


def titles_model(given=None):
    """The model that names stretches: given, else the `titles` setting, else Haiku through your claude command"""
    model = given or config_get("titles") or "haiku"
    if model != "haiku" and not (model.startswith("ollama:") and len(model) > len("ollama:")):
        sys.exit("titles knows haiku (through your claude command) and ollama:<name> (a model on your Ollama), not %r"
                 % model)
    return model


def make_titles(s, run=None, model=None, finished=False, now=None):
    """Names for a session's stretches of work, a few words each: from Claude (Haiku) through your own claude command,
    in one call for every stretch not yet named; or, with a model "ollama:<name>" (the `titles` setting), from that
    model on your Ollama, TITLES_BATCH stretches a call. Opt-in: it sends each stretch's opening words and a few tool
    calls, masked. `finished`: leave out the last stretch while the session may still add to it (a stretch is named by
    its first and last turn, so one still growing would be named again each time). Returns (the titles, how many were
    new, the calls' usage)."""
    model, now = titles_model(model), now or time.time()
    have = load_titles(s.id)
    eps = s.episodes()
    if finished and eps and now - s.last_active() < GAP:
        eps = eps[:-1]
    todo = [(i, ep) for i, ep in enumerate(eps, 1) if span(ep) not in have]
    if not todo:
        return have, 0, {}
    said_in = {}
    for i, ep in todo:
        said = [one_line(heading_words(t), 200) for t in ep if t.who == "you"][:5]
        calls = [gist(c) for t in ep for c in t.calls()][:8]
        said_in[i] = masked("\n".join(said + calls))[:1500]
    # A stretch with nothing said by you and no tool call (claude -p's own turns, say) has nothing to be named by: a
    # model asked anyway makes a title up (a local one copied the ask's first example onto 320 such, 2026-12-15)
    todo = [(i, ep) for i, ep in todo if said_in[i].strip()]
    if not todo:
        return have, 0, {}
    blocks = ["## e%d\n%s" % (i, said_in[i]) for i, _ in todo]
    local = model.startswith("ollama:")
    if local:
        run = run or (lambda text: ollama_ask(model[len("ollama:"):], text))
        got, usage = {}, {}
        for at in range(0, len(blocks), TITLES_BATCH):
            got.update(titles_read(run(TITLES_ASK_LOCAL + "\n\n" + "\n\n".join(blocks[at:at + TITLES_BATCH])))[0])
        got = {k: v for k, v in got.items() if k[1:].isdigit() and title_holds(str(v), said_in.get(int(k[1:]), ""))}
        return titles_keep(s, todo, got), len([1 for i, _ in todo if got.get("e%d" % i)]), usage
    ask = TITLES_ASK + "\n\n" + "\n\n".join(blocks)
    run = run or (lambda text: subprocess.run(
        # no tools and no MCP servers: with tools off, Claude Code sends every MCP tool's full description instead of
        # loading them on demand (measured here: 247k tokens for a two-word prompt, 4.5k without them)
        ["claude", "-p", "--model", "claude-haiku-5-5", "--no-session-persistence", "--tools", "", "--strict-mcp-config",
         "--mcp-config", '{"mcpServers":{}}', "--output-format", "json"],
        input=text, capture_output=True, text=True, timeout=300, cwd=os.path.expanduser("~")).stdout)
    got, usage = titles_read(run(ask))
    return titles_keep(s, todo, got), len([1 for i, _ in todo if got.get("e%d" % i)]), usage


def title_holds(title, block):
    """A small model's title kept only if it is its own: not an example from the ask, copied, and with no number its
    stretch doesn't hold (a PR, a version: one made up would send you to the wrong one). Left out, the stretch keeps
    its opening words, and is asked about again the next time."""
    if title.strip().lower() in [t.lower() for t in TITLES_LIKE + TITLES_UNLIKE]:
        return False
    return all(n in block for n in re.findall(r"\d+(?:\.\d+)*", title))


def titles_read(out):
    """A model's answer (claude -p's JSON, or ollama_ask's alike): (the titles by block name, its usage)"""
    reply = json.loads(out)
    text = reply.get("result") or ""
    got = json.loads(text[text.index("{"):text.rindex("}") + 1])
    return (got if isinstance(got, dict) else {}), reply.get("usage") or {}


def titles_keep(s, todo, got):
    """The titles got for `todo`, kept beside the session's others: all of the session's, after"""
    new = {span(ep): one_line(str(got["e%d" % i]), 60) for i, ep in todo if got.get("e%d" % i)}
    try:
        with open(titles_file(), encoding="utf-8") as f:
            everything = json.load(f)
    except (OSError, ValueError):
        everything = {}
    everything.setdefault(s.id, {}).update(new)
    os.makedirs(os.path.dirname(titles_file()), mode=0o700, exist_ok=True)
    write_whole(titles_file(), json.dumps(everything))  # titles say what was worked on: for you only
    return everything[s.id]


def titles_all(paths, model, now=None):
    """Names for the finished stretches of every session in `paths` not yet named, by a local model only (so naming
    them all spends no tokens): (sessions named, stretches named, sessions that failed)"""
    named = stretches = 0
    failed = []
    for path in paths:
        try:
            if os.path.getsize(path) <= 2000:
                continue
            s = Session(path)
            if not any(t.who == "you" for t in s.turns) or s.cwd and scratch(s.cwd):
                continue  # a tool's own claude -p runs, and throwaway sessions: what the sweep passes over, too
            _, new, _ = make_titles(s, model=model, finished=True, now=now)
        except ConnectionError:  # no server there, or no such model: so for every session after
            raise
        except (OSError, ValueError, KeyError, TypeError):  # a log gone, a call timed out, an answer not the JSON asked
            failed.append(os.path.basename(path)[:8])  # for: the next one may do
            continue
        named += bool(new)
        stretches += new
    return named, stretches, failed


def cache_file():
    home = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(home, "ctxtree", "openings-v2.json")


def start_tokens(folder):
    """Tokens a new session in this folder holds at its first reply (Claude Code's system prompt and tools, plus what
    start-up hooks add there), the middle of its recent sessions; START when there are fewer than 3 to go by. A first
    reply over 150k is a resumed session, not a fresh start, and is left out."""
    sizes = []
    for path in sorted(glob.glob(os.path.join(folder, "*.jsonl")), key=os.path.getmtime, reverse=True)[:12]:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"usage"' not in line:
                        continue
                    e = json.loads(line)
                    m = e.get("message") if isinstance(e.get("message"), dict) else {}
                    u = m.get("usage")
                    if e.get("type") == "assistant" and not e.get("isSidechain") and isinstance(u, dict) and \
                            m.get("model") != "<synthetic>":
                        size = sum(u.get(k) or 0 for k in
                                   ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                        if 0 < size < 150000:
                            sizes.append(size)
                        break
        except (OSError, ValueError):
            continue
    sizes.sort()
    return sizes[len(sizes) // 2] if len(sizes) >= 3 else START


def opening_tokens(path, level):
    """Tokens a fresh start from this session holds (Claude Code's own start plus the opening). Remembered per file
    size and level, so a session that has stopped changing is read in full once. The file keeps only numbers."""
    key, st = os.path.realpath(path), os.stat(path)
    try:
        with open(cache_file(), encoding="utf-8") as f:
            known = json.load(f)
    except (OSError, ValueError):
        known = {}
    if known.get(key, [])[:3] == [st.st_size, int(st.st_mtime), level]:
        return known[key][3]
    s = Session(path)
    tokens = start_tokens(os.path.dirname(path)) + len(prime(s, budget(level, s))[0]) // CHARS
    known = {k: v for k, v in known.items() if os.path.exists(k)}
    known[key] = [st.st_size, int(st.st_mtime), level, tokens]
    os.makedirs(os.path.dirname(cache_file()), mode=0o700, exist_ok=True)
    with open(cache_file() + ".new", "w", encoding="utf-8") as f:
        json.dump(known, f)
    os.replace(cache_file() + ".new", cache_file())
    return tokens


def status_of(path, level, now=None):
    """Warm or cooled, and what each way back costs at list price, from the end of the log (and, for a cooled
    session, the size of its fresh start)"""
    now, i = now or time.time(), tail(path)
    read, write = READ.get(i["model"] or ""), WRITE.get(i["model"] or "")
    money = lambda tokens, price: round(tokens * price / 1e6, 2) if price else None  # noqa: E731
    out = {"session": os.path.basename(path)[:-len(".jsonl")], "cwd": i["cwd"], "last": int(i["last"]), "ttl": TTL,
           "window": i["window"], "model": i["model"], "said": one_line(i["said"], 200),
           "warm_usd": money(i["window"], read), "cold_usd": money(i["window"], write),
           "fresh_tokens": None, "fresh_usd": None,
           "fold": next(iter(folds_waiting(now, went=True, session=os.path.basename(path)[:-len(".jsonl")])), None),
           # "fold": a compaction of this session (/compact) leaves its fold, not a summary: `compact = fold` is set
           # and the plugin's hooks module said it is loaded there. None: a compaction summarizes, as Claude Code's
           # do, and "compact_why" says what is in the way (folds_in_place)
           "compact": None, "compact_why": None,
           # "resumes": whether a `claude --resume` of it brings back what it held: not where its last fold left
           # stale links (stale_links), and then the way back is a fresh start from its folded view
           "resumes": not stale_links(path)}
    folds, out["compact_why"] = folds_in_place(out["session"], now)
    out["compact"] = "fold" if folds else None
    # and the size past which it folds by itself at a turn's end there (None: only when a compaction comes)
    out["fold_at"] = (fold_at() or None) if out["compact"] else None
    if i["last"] + TTL <= now and i["window"] >= 20000:
        try:
            out["fresh_tokens"] = opening_tokens(path, level)
            out["fresh_usd"] = money(out["fresh_tokens"], write)
        except (OSError, ValueError):
            pass
    return out


def hook(event, now=None):
    """What the plugin's hooks say, if anything (hook_says), and beside it, in a Claude Code that began before
    ctxtree's hooks last changed, a word about that (stale_word); and under a marketplace install older than the
    newest on the machine, a word about that (old_word). When the hooks last changed is noted at each call. As a turn
    ends, and as one stops at a permission prompt, a keeper for the session's cache (warm_after_turn); nothing else
    then. In a keeper's throwaway copy, nothing at all."""
    if os.environ.get(KEEPWARM_ENV):
        return None
    now = now or time.time()
    if event.get("hook_event_name") == "Notification":  # a permission prompt (hooks.json's matcher): the turn waits
        try:
            warm_after_turn(event, now)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        return None
    out = hook_says(event, now)
    if event.get("hook_event_name") == "Stop":
        try:
            warm_after_turn(event, now)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    if event.get("hook_event_name") == "UserPromptSubmit":
        return out  # an older plugin's call as a message is sent: nothing is read, written or said there
    try:
        hooks_changed(now)
        out = with_word(out, stale_word(event, now))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    try:
        return with_word(out, old_word(event, now))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return out


def process_began(pid):
    """When a process started, in seconds since the epoch; None if it is not running, or where that can't be read
    (Linux's /proc, else `ps`, which macOS has; not on Windows)"""
    pid = str(pid)
    if not pid.isdigit() or os.name == "nt":
        return None
    try:
        with open("/proc/%s/stat" % pid, encoding="utf-8", errors="replace") as f:
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])  # starttime, in clock ticks since the system came up
        with open("/proc/stat", encoding="utf-8") as f:
            up = next(int(line.split()[1]) for line in f if line.startswith("btime "))
        return up + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration, AttributeError):
        pass
    if os.path.isdir("/proc/self") or not shutil.which("ps"):
        return None
    try:
        said = subprocess.run(["ps", "-o", "etime=", "-p", pid], capture_output=True, text=True, timeout=3).stdout
        m = re.fullmatch(r"(?:(?:(\d+)-)?(\d+):)?(\d+):(\d+)", said.strip())  # [[days-]hours:]minutes:seconds
        if m:
            d, h, mi, sec = (int(x or 0) for x in m.groups())
            return time.time() - (((d * 24 + h) * 60 + mi) * 60 + sec)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return None


def hooks_changed(now=None):
    """When the plugin's hooks last changed on this machine, or None where no plugin is found: the events Claude Code
    calls it at (hooks/hooks.json) and its hooks module (hooks/register.ts). A Claude Code reads both as it starts, or
    at a `/reload-plugins`, and runs for days: one that read them before this time still runs those. Told by the files'
    text, not their dates: a plugin installed again unchanged, or a checkout and back, changed nothing. The time is
    the files' own date when their text was first seen to differ, kept in ctxtree's state, so a command run outside
    a hook (which is not told where the plugin is) answers from what the hooks last saw. The newest is kept: an older
    copy of the plugin, still called by a Claude Code that began under it, does not take the time back. What the
    date can't show: on the first look at a plugin whose files were all written at once (a fresh clone), a Claude
    Code that began before that is taken for an old one, though its hooks may be these."""
    now, keep = now or time.time(), os.path.join(state_dir(), "hooks.json")
    try:
        with open(keep, encoding="utf-8") as f:
            seen = json.load(f)
        seen = seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        seen = {}
    at = seen.get("at") if isinstance(seen.get("at"), (int, float)) else None
    beside = os.path.dirname(os.path.abspath(__file__))
    root = next((r for r in (os.environ.get("CLAUDE_PLUGIN_ROOT"), seen.get("root"), beside, os.path.join(beside, "plugin"))
                 if r and os.path.exists(os.path.join(str(r), "hooks", "hooks.json"))), None)
    if not root:
        return at
    text, newest = hashlib.sha256(), 0
    for name in ("hooks.json", "register.ts"):
        try:
            with open(os.path.join(root, "hooks", name), "rb") as f:
                text.update(f.read().replace(b"\r\n", b"\n") + b"\0")
            newest = max(newest, os.path.getmtime(os.path.join(root, "hooks", name)))
        except OSError:
            text.update(b"\0")
    sig = text.hexdigest()[:16]
    if at is not None and (sig == seen.get("sig") or newest <= at):
        return at
    at = min(now, newest) if newest else now
    try:
        write_whole(keep, json.dumps({"sig": sig, "at": at, "root": str(root)}))
    except OSError:
        pass
    return at


def claude_record(pid):
    """Claude Code's own record of the session a process runs (sessions/<pid>.json beside its projects), or {}"""
    try:
        with open(os.path.join(os.path.dirname(ROOT), "sessions", "%d.json" % int(pid)), encoding="utf-8") as f:
            r = json.load(f)
        return r if int(r["pid"]) == int(pid) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def claude_started(pid):
    """When the Claude Code in a process last started, by its own record of the session it runs (claude_record:
    "startedAt"), or None where it keeps none. Later than the process where Claude Code was run again in it: its
    `/restart` does that, and this becomes the restart's time (tried on 2.1.340; on 2.1.357 a logged-in session had the
    command, and one in a throwaway home did not). A /clear and a `/reload-plugins` leave it where it was."""
    try:
        at = float(claude_record(pid)["startedAt"]) / 1000
        return at if at > 0 else None
    except (ValueError, KeyError, TypeError):
        return None


RELOADED = b"<local-command-stdout>Reloaded: "  # how the row a `/reload-plugins` leaves in a session's log reads


def reloaded_in(path, since):
    """When `/reload-plugins` last loaded the plugins again in a session, by the row Claude Code writes in its log for
    it ("Reloaded: 5 plugins · 14 skills · ...": a local command's output, so on 2.1.357, and in a log of December
    2026); None where that was before `since`, or never. A row that quotes one (a log read by a tool) is not one."""
    try:
        with open(path, "rb") as f:
            at = last_row_at(f, RELOADED, lambda e: e.get("type") == "system" and e.get("subtype") == "local_command"
                             and str(e.get("content")).startswith(RELOADED.decode()) and not e.get("isSidechain"))
            if at is None:
                return None
            f.seek(at)
            t = when(json.loads(f.readline().decode("utf-8", "replace")))
        return t if t is not None and t >= since else None
    except (OSError, ValueError):
        return None


def reloaded(pid, started, sid=None, now=None):
    """When the Claude Code in a process, which last started at `started`, loaded its plugins again since by
    `/reload-plugins`; None where it did not, or where that changes nothing: it started after ctxtree's hooks last
    changed and after the plugin was last updated, so no log is read for it. A reload keeps the process, the session
    and Claude Code's record of both, and runs no hook of its own that tells (tried on 2.1.357: a plugin from a
    marketplace has its module's session.start run again, one linked in does not). What it leaves is a row in the
    log of the session it was typed in (reloaded_in). `sid`: that session, where the caller knows it; else the one
    noted for the process (ran), else the one Claude Code's record names. Only rows since the process took the session
    up count, as an earlier one may be another Claude Code's. And a reload in a session it ran before, as before a
    /clear, was noted as it went on to the next (ran: "reloaded")."""
    if started >= max(hooks_changed(now) or 0, plugin_installs()["updated"] or 0):
        return None
    note = ran_note(pid)
    sid = str(sid or note.get("session") or claude_record(pid).get("sessionId") or "")
    path = find_session(sid) if sid else None
    since = max(started, (note.get("at") or 0) if note.get("session") == sid else 0)
    at = max(note.get("reloaded") or 0, (reloaded_in(path, since) if path else None) or 0)
    return at if at >= started else None


def hooks_loaded(pid, now=None):
    """When the Claude Code in a process read its plugins' hooks: as it started, which is when the process began
    (process_began) or, if it was restarted in place since, when it was (claude_started), the later of the two, as a
    record older than the process is an earlier one's, left under the same number; or since, when they were loaded
    again (reloaded). None where the process is not running, or the system can't say when it began."""
    began = process_began(pid)
    if began is None:
        return None
    started = max(began, claude_started(pid) or 0)
    return max(started, reloaded(pid, started, now=now) or 0)


def hooks_stale(pid, now=None):
    """Whether a Claude Code read its hooks before ctxtree's last changed: it runs the ones it read then"""
    loaded, changed = hooks_loaded(pid, now), hooks_changed(now)
    return loaded is not None and changed is not None and loaded < changed


def restart_line(sid, path=None):
    """What to type to have a session run today's hooks and plugins: `/reload-plugins`, which loads them into the
    Claude Code that runs it and keeps the session and what runs in its background (tried on 2.1.357, with a plugin
    linked in and one from a marketplace). And where that doesn't load them, leaving and resuming the session by its
    whole id (never `claude -c`: that takes the folder's newest conversation, which may be another). Where a resume of
    the session wouldn't bring it back as it was (its log, `path`, found by id if not given, has stale links since its
    last fold: stale_links), not that: a fresh start from its folded view in its place. Never `/restart`: not every
    Claude Code has it (2.1.357 ran it in a logged-in session and answered "Unknown command" in a throwaway home), and
    one that has it refuses while a command runs in the background, or stops that."""
    path = path or find_session(sid)
    without = "/exit, then `claude --resume %s`" % sid
    if path and os.path.exists(path) and stale_links(path):
        without = ("/exit, then `%s resume %s` to start fresh from its folded view (a `claude --resume` of it "
                   "wouldn't come back as it was%s)" % (YOU, sid[:8], ", until `%s mend %s` puts its log right" % (
                       YOU, sid[:8]) if mend_fixes(path) else ""))
    return "type `/reload-plugins`, which keeps the session (if that doesn't load them: %s)" % without


def process_of(sid):
    """The Claude Code process that runs a session now, as far as can be told: the one this command runs in, if it is
    that session's; else the one ctxtree's hooks noted for it last (ran) that is still running. Its pid, or None."""
    me, pid = os.environ.get("CLAUDE_CODE_SESSION_ID") or "", os.environ.get("CLAUDE_PID") or ""
    if pid.isdigit() and me and me == sid:
        return int(pid)
    at, found = 0, None
    for f in glob.glob(os.path.join(state_dir(), "ran-*.json")):
        pid = os.path.basename(f)[len("ran-"):-len(".json")]
        note = ran_note(pid)
        noted = note.get("at") if isinstance(note.get("at"), (int, float)) else 0
        if pid.isdigit() and note.get("session") == sid and noted > at:
            began = process_began(pid)
            if began is not None and began <= noted + 60:  # still running, and no later process given the same number
                at, found = noted, int(pid)
    return found


READY_SLACK = 120  # seconds between the hooks module's word at a session's start and the start hook's note of it


def module_spoke(sid, pid):
    """When the plugin's hooks module last said it is loaded in a session, as far as that still holds for the process
    that runs it now (`pid`, None where that isn't known: its last word then stands); None if it has not, or said
    so in another process, or before the session started again in this one"""
    mark = inplace(sid)
    ready = mark.get("ready")
    if ready and pid is not None and mark.get("pid"):
        if pid != mark["pid"]:
            ready = None  # it runs in another process than the one the module spoke in
    elif ready and pid is not None and ready < (ran_note(pid).get("at") or 0) - READY_SLACK:
        ready = None  # the session started again in this process after the module last spoke, and it said nothing
    return ready or None


def folds_in_place(sid, now=None, pid=None):
    """Whether a compaction of a session leaves its fold, and what is in the way if not: (True, None), or (False,
    why). "config-off": `compact = fold` is not set. "hooks-stale": its Claude Code read its hooks before ctxtree's
    last changed, so the hooks module that folds is not the one it runs, or not loaded at all: `/reload-plugins` loads
    it (restart_line). "not-ready": the module has not said it is loaded there (a Claude Code that runs no hooks
    modules, or a session that has not started under one). The module says so at a session's start and at each turn's end, with
    its process where Claude Code names it. So a session taken up since by another Claude Code, where the module did
    not speak, no longer says that it folds: a /compact there would leave Claude Code's summary. Only on what is
    known: where the process that runs a session can't be told (no note of it, or a system that can't say which
    processes run), the module's last word stands. `pid`: the process that runs it, where the caller knows."""
    if not fold_compactions():
        return False, "config-off"
    pid = process_of(sid) if pid is None else pid
    if module_spoke(sid, pid):
        return True, None
    return False, "hooks-stale" if pid is not None and hooks_stale(pid, now) else "not-ready"


def plugins_dir():
    """Where Claude Code's plugin manager keeps what it installed: beside its projects (~/.claude/plugins)"""
    return os.path.join(os.path.dirname(ROOT), "plugins")


A_VERSION = re.compile(r"\d+(?:\.\d+){1,3}")


def version_key(v):
    """A version's numbers, to tell the later of two: 0.3.10 is after 0.3.9"""
    return tuple(int(n) for n in re.findall(r"\d+", str(v))[:4])


def plugin_installs():
    """ctxtree as Claude Code's plugin manager holds it on this machine, where it was installed from a marketplace:
    {"name": "ctxtree@<marketplace>", "installed": the version switched on (installed_plugins.json; the newest, if
    it is switched on in more than one scope), "newest": the newest of that, those downloaded (the plugin cache)
    and the one the marketplace's clone lists, "updated": when the one switched on last changed}. All None where
    there is no such install (a checkout linked in as a plugin, pip or npm alone) or the list can't be read: nothing
    is claimed. A Claude Code runs the version it loaded, so one that did before "updated" still runs the one before;
    and a newer one on the machine is not run until `claude plugin update` switches it on (and then only by a
    Claude Code that loads its plugins after)."""
    none = {"name": None, "installed": None, "newest": None, "updated": None}
    try:
        with open(os.path.join(plugins_dir(), "installed_plugins.json"), encoding="utf-8") as f:
            listed = json.load(f)["plugins"]
        name = next(k for k in listed if k.split("@")[0] == "ctxtree")
        rows = listed[name] if isinstance(listed[name], list) else [listed[name]]
        row = max((r for r in rows if isinstance(r, dict) and A_VERSION.fullmatch(str(r.get("version") or ""))),
                  key=lambda r: version_key(r["version"]))
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AttributeError):
        return none
    market, found = name.partition("@")[2], [row["version"]]
    for d in glob.glob(os.path.join(glob.escape(os.path.join(plugins_dir(), "cache", market, "ctxtree")), "*")):
        if A_VERSION.fullmatch(os.path.basename(d)) and os.path.isdir(d):
            found.append(os.path.basename(d))
    try:
        with open(os.path.join(plugins_dir(), "marketplaces", market, ".claude-plugin", "marketplace.json"),
                  encoding="utf-8") as f:
            found += [str(x["version"]) for x in json.load(f)["plugins"] if isinstance(x, dict)
                      and x.get("name") == "ctxtree" and A_VERSION.fullmatch(str(x.get("version") or ""))]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    updated = when({"timestamp": row.get("lastUpdated")})
    return {"name": name, "installed": row["version"], "newest": max(found, key=version_key),
            "updated": int(updated) if updated else None}


LISTED_SLACK = 120  # seconds a process may have begun after Claude Code's own list says its session did


def processes_known():
    """Whether this system says which processes run and when each began (process_began): Linux and macOS do, and
    Windows is not read"""
    return os.name != "nt"


def live_sessions():
    """The Claude Code sessions running on this machine now, by process: {pid: {"session", "cwd", "claude": Claude
    Code's version, "began": when the process did}}. From Claude Code's own list of them (sessions/<pid>.json beside
    its projects, as 2.1.337 to 2.1.340 keep it: no documented file, so it is read for these few things and nothing
    rests on it alone), each checked to be a process still running and not a later one given the same number; and
    from the notes ctxtree's hooks keep of the session a process runs (ran), for one that list doesn't hold. Where
    the system can't say when a process began (Windows), Claude Code's list is taken at its word."""
    out = {}
    for f in glob.glob(os.path.join(glob.escape(os.path.join(os.path.dirname(ROOT), "sessions")), "*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                r = json.load(fh)
            pid, sid, started = int(r["pid"]), str(r["sessionId"]), float(r.get("startedAt") or 0) / 1000
        except (OSError, ValueError, KeyError, TypeError):
            continue
        began = process_began(pid) if processes_known() else (started or None)  # there, the list is all there is
        if processes_known() and (began is None or (started and began > started + LISTED_SLACK)):
            continue  # not running any more, or the number is a later process's
        out[pid] = {"session": sid, "cwd": r["cwd"] if isinstance(r.get("cwd"), str) else None,
                    "claude": r["version"] if isinstance(r.get("version"), str) else None, "began": began}
    for f in glob.glob(os.path.join(state_dir(), "ran-*.json")):
        pid = os.path.basename(f)[len("ran-"):-len(".json")]
        note = ran_note(pid)
        if not pid.isdigit() or int(pid) in out or not note.get("session"):
            continue
        began = process_began(pid)
        if began is not None and began <= (note.get("at") or 0) + 60:  # still running, and the same process
            out[int(pid)] = {"session": str(note["session"]), "cwd": None, "claude": None, "began": began}
    return out


def health(sessions=(), pid=None, now=None):
    """Whether ctxtree is hooked up in the sessions Claude Code runs on this machine now (live_sessions), or in those
    named (by id, or 6 or more characters of its start); one row each, for a check to read in place of ctxtree's
    state files. `pid`, with one session named: the Claude Code process that runs it, where the caller knows it
    (a process no hook of ctxtree's has spoken in is not known here otherwise, unless Claude Code lists it). A row:

    "session", "cwd", "window" (tokens, None with no log yet), "pid" (None: no Claude Code is known to run it),
    "began" (when that process did), "started" (when Claude Code last started in it, by its own record: later than
    "began" where it was restarted in place, which keeps the process), "reloaded" (when `/reload-plugins` last loaded
    its plugins again; looked for only where it started before ctxtree last changed: reloaded), "claude" (Claude
    Code's version, where it lists it);
    "hooks": "current" or "stale" (it last read its hooks before ctxtree's last changed, "hooks_changed", and runs
    the ones it read then: hooks_loaded), None where either time isn't known;
    "start_hook", "stop_hook": when the plugin's start hook and turn-end hook last ran for it in that process;
    "module": when the hooks module last said it is loaded there (None: it has not, in this process). Each is noted
    by ctxtree 0.3.2 and later: an older one's hooks leave them None;
    "runs": the ctxtree those hooks call (None after a reload until one has run), "version": the one answering now,
    "installed", "newest", "update" (what to type when a newer one is on the machine and not switched on): plugin_installs;
    "config": what is set ("compact", "fold_at"); "compact", "compact_why", "fold_at": as `status --json` gives them;
    "folded", "folded_tokens": its last fold in place and about what that left;
    "problems": what is wrong, each fixed by what `ctxtree health` says beside it, and "ok": none.
      "not-running"     no Claude Code is known to run it (asked for by name)
      "hooks-stale"     see "hooks": `/reload-plugins`, or /exit, then `claude --resume <id>` (restart_line)
      "update-waiting"  a newer ctxtree is on the machine and not switched on: "update", then
                        `/reload-plugins` in each session
      "old-version"     its Claude Code runs an older ctxtree than the one switched on (by what its hooks say they
                        are, else because it last loaded its plugins before "updated"): as "hooks-stale"
      "no-module"       a turn ended there (the turn-end hook ran) and the hooks module has never spoken in that
                        process, which runs today's hooks and version: it does not run plugins' hooks modules
    `compact = fold` not being set is no problem: it is a choice, and "compact_why" says "config-off"."""
    now = now or time.time()
    live, changed, installs = live_sessions(), hooks_changed(now), plugin_installs()
    behind = bool(installs["installed"]) and version_key(installs["installed"]) < version_key(installs["newest"])
    asked = []
    for name in sessions:
        path = find_session(name)
        sid = os.path.basename(path)[:-len(".jsonl")] if path else \
            next((v["session"] for v in live.values() if len(name) >= 6 and v["session"].startswith(name)), None)
        if not sid:
            sys.exit("No single session matches %r; give 6 or more characters of its id, or its path" % name)
        of = [p for p, v in live.items() if v["session"] == sid]
        asked.append((sid, pid if pid is not None and len(sessions) == 1 else
                      max(of, key=lambda p: live[p]["began"] or 0) if of else None))
    rows = []
    for sid, pid in asked if sessions else sorted(((v["session"], p) for p, v in live.items()),
                                                    key=lambda x: -(live[x[1]]["began"] or 0)):
        info, path = live.get(pid) or {}, find_session(sid)
        last = tail(path) if path else {}
        began = info["began"] if info.get("session") == sid else process_began(pid) if pid is not None else None
        started = claude_started(pid) if pid is not None else None
        loaded = max((x for x in (began, started) if x), default=None)  # when it read its hooks (hooks_loaded)
        again = reloaded(pid, loaded, sid, now) if loaded is not None else None
        loaded = max(loaded, again) if again else loaded
        note = ran_note(pid) if pid is not None else {}
        note = note if note.get("session") == sid else {}
        mark = inplace(sid)
        module = module_spoke(sid, pid) if pid is not None else None
        # what was heard from its hooks before a reload says nothing of the ones it loaded then
        runs = note.get("v") if max(note.get("start") or 0, note.get("stop") or 0) >= (again or 0) else None
        hooks = None if loaded is None or changed is None else "stale" if loaded < changed else "current"
        folds, why = folds_in_place(sid, now, pid)
        problems = ["not-running"] if pid is None else []
        if hooks == "stale":
            problems.append("hooks-stale")
        if behind:
            problems.append("update-waiting")
        if pid is not None and installs["installed"] and (
                version_key(runs) < version_key(installs["installed"]) if runs else
                loaded is not None and installs["updated"] is not None and loaded < installs["updated"]):
            problems.append("old-version")
        # loaded is for as long as the process runs: once the module has spoken there, a turn it stayed quiet at
        # (one interrupted, or ended by an error) is no sign that it is gone
        if pid is not None and note.get("stop") and note["stop"] >= (again or 0) and not module \
                and "hooks-stale" not in problems and "old-version" not in problems:
            problems.append("no-module")
        rows.append({
            "session": sid, "cwd": info.get("cwd") or last.get("cwd") or None, "window": last.get("window"),
            "pid": pid, "began": int(began) if began else None, "started": int(started) if started else None,
            "reloaded": int(again) if again else None, "claude": info.get("claude"),
            "hooks": hooks, "hooks_changed": int(changed) if changed else None,
            "start_hook": note.get("start"), "stop_hook": note.get("stop"), "module": module,
            "runs": runs, "version": __version__, "installed": installs["installed"], "newest": installs["newest"],
            "update": "claude plugin update %s" % installs["name"] if behind else None,
            "config": {"compact": "fold" if fold_compactions() else None, "fold_at": fold_at() or None},
            "compact": "fold" if folds else None, "compact_why": why, "fold_at": (fold_at() or None) if folds else None,
            "folded": mark.get("folded"), "folded_tokens": mark.get("tokens"),
            "problems": problems, "ok": not problems})
    return rows


def health_said(r, now=None):
    """One session's health as `ctxtree health` prints it: what a compaction does there, a line of what is known of
    its Claude Code and of ctxtree's hooks in it, then a line for each thing wrong, with what to type"""
    now = now or time.time()
    again = restart_line(r["session"]) if {"hooks-stale", "old-version"} & set(r["problems"]) else ""
    restarted = bool(r["began"]) and (r["started"] or 0) > r["began"] + LISTED_SLACK  # in place, since it began

    def seen(t):
        return ago(now - t) if t else "not seen"

    lines = ["%s  %-16s  %-6s  %s" % (
        r["session"][:8], os.path.basename(r["cwd"] or "?")[:16], "ok" if r["ok"] else "NOT OK",
        "folds in place%s" % (" past %dk" % (r["fold_at"] // 1000) if r["fold_at"] else "") if r["compact"]
        else "a compaction summarizes (%s)" % r["compact_why"])]
    if r["pid"] is not None:
        lines.append("          pid %d, began %s%s%s  ·  hooks %s  ·  start hook %s, turn-end hook %s, module %s  ·  ctxtree %s" % (
            r["pid"], stamp(r["began"]),
            (", restarted %s" % stamp(r["started"]) if restarted else "")
            + (", plugins reloaded %s" % stamp(r["reloaded"]) if r["reloaded"] else ""),
            ", Claude Code %s" % r["claude"] if r["claude"] else "", r["hooks"] or "?",
            seen(r["start_hook"]), seen(r["stop_hook"]), seen(r["module"]), r["runs"] or "?"))
    for what in r["problems"]:
        lines.append("          " + {
            "not-running": "no Claude Code is known to run it now",
            "hooks-stale": "its Claude Code %s before ctxtree's hooks last changed (%s) and runs the ones it "
                           "read then: %s" % ("last reloaded its plugins" if r["reloaded"] else "last started"
                                              if restarted else "began", stamp(r["hooks_changed"]), again),
            "update-waiting": "ctxtree %s is on this machine and not switched on (%s is): `%s`, then "
                              "`/reload-plugins` in each session" % (r["newest"], r["installed"], r["update"]),
            "old-version": "its Claude Code runs %s, the version it loaded (%s is switched on): %s"
                           % ("ctxtree %s" % r["runs"] if r["runs"] else "an older ctxtree", r["installed"], again),
            "no-module": "a turn ended there and the plugin's hooks module has not spoken: this Claude Code%s does "
                         "not run it, so a compaction there summarizes" % (" (%s)" % r["claude"] if r["claude"] else ""),
        }[what])
    return "\n".join(lines)


STALE_AGAIN = 6 * 3600  # seconds: an old Claude Code hears that it is one at most this often


def stale_word(event, now):
    """In a Claude Code that read its hooks before ctxtree's last changed, said when a session is resumed or cleared in
    it, or compacted: it still runs the hooks it read then, and what to type to run today's. Those are the moments
    where it shows (no fold in place, a /clear that can't tell what it cleared).
    At most every STALE_AGAIN for a process. None where the process isn't known, or read its hooks since."""
    pid, sid = os.environ.get("CLAUDE_PID") or "", str(event.get("session_id") or "")
    if event.get("hook_event_name") != "SessionStart" or event.get("source") not in ("resume", "clear", "compact") \
            or not pid.isdigit() or not sid:
        return None
    began, changed = process_began(pid), hooks_changed(now)  # asked once: `ps` gives another fraction each time
    if began is None or changed is None:
        return None
    started = max(began, claude_started(pid) or 0)
    again = reloaded(pid, started, sid, now)
    if (again or started) >= changed:
        return None
    note = ran_note(pid)
    if now - (note.get("told") or 0) < STALE_AGAIN:
        return None
    began = "%s %s" % ("last reloaded its plugins" if again else "began" if started == began else "last started",
                       stamp(again or started))
    write_whole(os.path.join(state_dir(), "ran-%s.json" % pid), json.dumps(dict(note, told=int(now))))
    lost = "it can't fold in place, and a /clear" if fold_compactions() else "a /clear"
    again = restart_line(sid, event.get("transcript_path"))
    return {"systemMessage": "ctxtree: this Claude Code %s, before ctxtree's hooks last changed (%s), and still "
                             "runs the hooks it read then: %s here may not carry a fold over. To run today's, %s."
                             % (began, stamp(changed), lost, again),
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
                "This Claude Code process %s, before ctxtree's hooks last changed (%s), and runs the hooks it "
                "read then: %s in it may not carry a fold over (`ctxtree status --json` gives \"compact_why\": "
                "\"hooks-stale\"). If the user asks to fold, compact or clear this session, tell them first to "
                "%s: it is the same session after, with today's hooks."
                % (began, stamp(changed), lost, again))}}


OLD_AGAIN = 86400  # seconds: a machine hears that a newer ctxtree waits to be switched on at most this often


def old_word(event, now):
    """Under a marketplace install, said at a session's start when the ctxtree this Claude Code runs is older than
    the newest on the machine (plugin_installs): nothing else says so, and a machine has sat a week on an old one.
    A newer one that is not switched on: what to type to switch it on, at any start, for the machine at most every
    OLD_AGAIN. One that is switched on, in a Claude Code that loaded the one before: to reload it, when a session
    is resumed, cleared or compacted there, for the process at most every STALE_AGAIN (and not on top of stale_word's
    own word to reload). None for a ctxtree that is no marketplace install (a checkout linked in: nothing to update)."""
    pid, sid = os.environ.get("CLAUDE_PID") or "", str(event.get("session_id") or "")
    root, kept = os.environ.get("CLAUDE_PLUGIN_ROOT") or "", os.path.realpath(plugins_dir())
    if event.get("hook_event_name") != "SessionStart" or not sid or not root:
        return None
    try:
        if os.path.commonpath([os.path.realpath(root), kept]) != kept:
            return None
    except ValueError:  # on another drive
        return None
    installs = plugin_installs()
    if not installs["installed"] or version_key(__version__) >= version_key(installs["newest"]):
        return None
    if version_key(installs["installed"]) < version_key(installs["newest"]):
        keep = os.path.join(state_dir(), "update.json")
        try:
            with open(keep, encoding="utf-8") as f:
                told = json.load(f)
            told = told if isinstance(told, dict) else {}
        except (OSError, ValueError):
            told = {}
        if told.get("newest") == installs["newest"] and now - (told.get("told") or 0) < OLD_AGAIN:
            return None
        write_whole(keep, json.dumps({"newest": installs["newest"], "told": int(now)}))
        update, again = "claude plugin update %s" % installs["name"], restart_line(sid, event.get("transcript_path"))
        return {"systemMessage": "ctxtree: ctxtree %s is on this machine and not switched on: this session runs %s. "
                                 "`%s` switches it on, for each Claude Code that starts or reloads its plugins after: here, %s."
                                 % (installs["newest"], __version__, update, again),
                "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
                    "This session runs ctxtree %s, and %s is on this machine, not switched on. If the user asks about "
                    "ctxtree, folding or compaction, tell them first: `%s` in a terminal switches it on, and then %s."
                    % (__version__, installs["newest"], update, again))}}
    note = ran_note(pid) if pid.isdigit() else {}
    if event.get("source") not in ("resume", "clear", "compact") or not pid.isdigit() \
            or now - (note.get("told") or 0) < STALE_AGAIN:
        return None
    write_whole(os.path.join(state_dir(), "ran-%s.json" % pid), json.dumps(dict(note, told=int(now))))
    again = restart_line(sid, event.get("transcript_path"))  # its log is read only where it is said
    return {"systemMessage": "ctxtree: this Claude Code runs ctxtree %s, the version it loaded, and %s is "
                             "switched on since. To run it, %s." % (__version__, installs["installed"], again),
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
                "This Claude Code process runs ctxtree %s, the version it loaded; %s is switched on since. If the "
                "user asks to fold, compact or clear this session, tell them first to %s: it is the same session "
                "after, with the newer ctxtree." % (__version__, installs["installed"], again))}}


def with_word(out, word):
    """A hook's answer with a second word beside it: both lines to the user, and both notes to Claude where they fit
    in what a hook's context can hold inline (else the first alone: it may be a fold, and must arrive whole)"""
    if not word:
        return out
    if not out:
        return word
    out = dict(out)
    out["systemMessage"] = "\n".join(x for x in (out.get("systemMessage"), word.get("systemMessage")) if x)
    said = (out.get("hookSpecificOutput") or {}).get("additionalContext") or ""
    more = word["hookSpecificOutput"]["additionalContext"]
    if len(said) + len(more) + 2 <= FOLD_INLINE:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart",
                                     "additionalContext": "\n\n".join(x for x in (said, more) if x)}
    return out


def hook_says(event, now=None):
    """What the plugin's hooks say, if anything. At a session's start. Resuming a big session whose cache has cooled:
    a word to you about the cheaper way back. Starting a new session where the last one has cooled: a note for Claude
    that the earlier work is kept and how to search it. After a compaction: that every compacted turn still opens.
    After /clear on a big session: its folded map, for Claude to read if the work carries on. And as a turn ends: a
    word to you about folding, when the session has grown very big or is folded and waiting for its /clear.
    Otherwise nothing. No hook runs as a message is sent: ctxtree reads none on its way, and adds nothing to one."""
    now = now or time.time()
    if event.get("hook_event_name") in ("SessionStart", "Stop", "session.start", "turn.complete", "session.idle"):
        try:  # a fold's kept rows, once the log holds them
            mend_due(event, now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    if event.get("hook_event_name") in ("session.start", "turn.complete", "session.idle", "session.compact"):  # from the hooks module
        return module_hook(event, now)
    if event.get("hook_event_name") == "UserPromptSubmit":
        # a plugin older than 0.3.0, or a session that began under one, still calls as each message is sent. There is
        # no hook there now: the message is not read, and nothing is added to it or said about it
        return None
    try:  # which session this Claude Code ran until now: at a /clear, the one it cleared
        was = ran(str(event.get("session_id") or ""), now, event.get("hook_event_name") == "SessionStart"
                  and event.get("source") != "compact")
    except (OSError, ValueError, TypeError):
        was = None
    try:
        hook_seen(event, now)
    except (OSError, ValueError, TypeError):
        pass
    if event.get("hook_event_name") == "Stop":
        try:
            return fold_tip(event, now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
    if event.get("source") == "resume":
        try:  # resumed where it was folded: the fold is the cheaper way on, and comes first
            waiting = fold_waiting(event, now)
        except (OSError, ValueError, KeyError, TypeError):
            waiting = None
        if waiting:
            return waiting
        tokens, path = event.get("context_tokens") or 0, event.get("transcript_path") or ""
        if event.get("prompt_cache_likely_expired") and tokens >= 100000 and os.path.exists(path):
            fresh, usd = opening_tokens(path, level_in_force()), event.get("estimated_cache_write_usd")
            return {"systemMessage": "This session is cold: %dk tokens%s to reopen. To start fresh from its folded "
                                     "history instead (about %dk tokens, every word still reachable), quit and run: "
                                     "%s resume %s" % (tokens // 1000, ", about $%.2f" % usd if usd else "",
                                                       fresh // 1000, YOU, os.path.basename(path)[:8])}
        try:
            return fold_nudge(event, now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
    if event.get("source") == "compact":
        sid = (event.get("session_id") or os.path.basename(event.get("transcript_path") or "")[:-len(".jsonl")])[:8]
        if not sid:
            return None
        if now - (inplace(sid).get("folded") or 0) < FOLDED_JUST:  # the fold stands there, and says all of this itself
            return None
        note = ("This session was just compacted, but nothing before it is lost: every turn and tool call is kept word "
                "for word. When a detail matters (a decision and its reason, an error, a number), find it with "
                "`%s search %s '<regex>'` and open the node a hit names with `%s open %s <node>` rather than trusting "
                "the summary; `%s show %s` maps the session." % (ME, sid, ME, sid, ME, sid))
        path = event.get("transcript_path") or ""
        try:  # what a summary tends to lose, put back word for word
            stands = masked(standing(Session(path))) if os.path.exists(path) else ""
        except (OSError, ValueError, KeyError, TypeError):
            stands = ""
        if stands:
            note += "\n\nWhat this session stands on, put back by ctxtree:\n\n" + stands
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": note}}
    if event.get("source") == "clear":
        # the hooks module hears no start after a /clear: the session it starts runs in the same Claude Code, so
        # the module is loaded in it if it was in the one cleared. Which one that was: the new log says, where it is
        # written by now; else the process does
        cleared, sid = cleared_from(event.get("transcript_path") or "") or was, str(event.get("session_id") or "")
        if cleared and sid and folds_in_place(cleared, now)[0]:
            inplace_note(sid, ready=int(now), pid=inplace(cleared).get("pid"))
        warm_let_go(cleared)
        return after_clear(event, now, cleared)
    if event.get("source") != "startup":
        return None
    try:
        waiting = fold_waiting(event, now)
    except (OSError, ValueError, KeyError, TypeError):
        waiting = None
    if waiting:
        return waiting
    try:  # once a day: this project's loose ends that are someone's move
        out = sweep_nudge(event, now) or {}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        out = {}
    folder = os.path.join(ROOT, folder_key(os.path.abspath(event.get("cwd") or os.getcwd())))
    others = sorted((p for p in glob.glob(os.path.join(folder, "*.jsonl")) if os.path.getsize(p) > 2000 and
                     os.path.basename(p)[:-len(".jsonl")] != event.get("session_id")), key=os.path.getmtime)
    i = tail(others[-1]) if others else None
    age = now - i["last"] if i else 0
    if i and TTL < age <= 14 * 86400 and i["window"] >= 100000:
        note = ("Earlier work in this folder is kept in full and can be searched. The last session here (%s, %s) ended "
                "on: \"%s\". When the user refers to earlier work, find it with `%s search --here '<regex>'`, then open "
                "the node a hit names with `%s open <session> <node>`; `%s show <session>` maps a session."
                % (os.path.basename(others[-1])[:8], ago(age), one_line(i["said"], 160), ME, ME, ME))
        told = out.get("hookSpecificOutput", {}).get("additionalContext")
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart",
                                     "additionalContext": note + ("\n\n" + told if told else "")}
    return out or None


SWEEP_NUDGE = 86400  # a new session hears its project's loose ends again after this (and not after a sweep there);
#                      one new since they were said or swept, it hears at once
SWEEP_AGAIN = 3 * 86400  # moves a sweep showed and the user left there: due again after this
SWEEP_STALL = 2 * 86400  # a wait on another session this old, not shown in a sweep yet, makes a sweep due: to nudge it
YARD_FRESH = 900  # a yard this recent answers a session's start (runwatch reads one every five minutes)
BUSY_RUNNING = 7200  # a stopped session's own command running this long or less: it may be mid-move there


def sweep_nudge(event, now, **given):
    """At a new session's start, its project's loose ends that are someone's move: a line for the person and the list
    for Claude, so "what next" has an answer. Said again a day after they were last said, not on a day it was swept;
    and at once when one is new since they were said or swept, which a recent yard tells without sweeping here (one
    runwatch reads every five minutes). `given` passes root, handoffs and running on to the sweep, and a yard (for
    tests)."""
    if (os.environ.get("CTXTREE_NUDGE") or config_get("nudge") or "on").lower() == "off" or machine_run():
        return None
    folder = os.path.abspath(event.get("cwd") or os.getcwd())
    y = given.pop("yard") if "yard" in given else yard_seen(now)
    row = next((p for p in (y or {}).get("projects", []) if same_place(p.get("folder"), folder)), None)
    st = sweep_state(folder)
    last = max([st.get("nudged") or 0] + [x.get("at") or 0 for x in st["runs"] if isinstance(x, dict)])
    new = set((row or {}).get("new") or []) - set(st.get("said") or [])
    if not new and now - last < SWEEP_NUDGE:
        return None
    r = sweep(folder, now=now, quick=True, **given)
    st = sweep_state(folder)  # read again: the sweep doesn't write it, but another session may have
    d = sweep_due(r, st)
    st["nudged"], st["said"] = int(now), [x["id"] for x in r["leaves"]]
    save_sweep(folder, st)
    moves = [x for x in r["leaves"] if x["who"] in ("you", "me")]
    stalled = [x for x in r["leaves"] if x["who"] == "waiting" and x["at"] and now - x["at"] > SWEEP_STALL]
    if not moves and not stalled:
        return None
    yours, mine = len([x for x in moves if x["who"] == "you"]), len([x for x in moves if x["who"] == "me"])
    oldest = min((x["at"] for x in moves if x["at"]), default=None)
    parts = (["%d yours" % yours] if yours else []) + (["%d the agent's, on your yes" % mine] if mine else [])
    waits = "%d handoff%s to another session waited over %d days" % (
        len(stalled), "" if len(stalled) == 1 else "s", SWEEP_STALL // 86400) if stalled else ""
    line = "ctxtree: %d loose end%s in %s can be done now (%s)%s" % (
        len(moves), "" if len(moves) == 1 else "s", r["project"], ", ".join(parts),
        ", the oldest from %s" % ago(now - oldest) if oldest else "") if moves else "ctxtree: in %s, %s" % (r["project"], waits)
    if moves and waits:
        line += "; %s" % waits
    if d["busy"]:
        line += ". %s here: sweep once %s" % (" and ".join(d["busy"]), "it stops" if len(d["busy"]) == 1 else "they stop")
    line += ". /ctxtree:sweep goes through them in one pass."
    elsewhere = [p["project"] for p in due_first((y or {}).get("projects", [])) if not same_place(p["folder"], folder)]
    if elsewhere:
        line += " Sweeps due elsewhere: %s (%s sweep --due)." % (
            ", ".join(elsewhere[:3]) + (" +%d" % (len(elsewhere) - 3) if len(elsewhere) > 3 else ""), YOU)
    note = ("ctxtree's sweep found loose ends in this project (said to the user at this session's start). If the user "
            "asks what's next, or the session has no other work yet, offer to go through them with the sweep skill:\n" +
            "\n".join("- %s: %s (to do: %s)" % ({"you": "the user's", "me": "the agent's, on the user's yes",
                                                "waiting": "waiting on another session"}[x["who"]], x["what"], x["play"])
                      for x in (moves + stalled)[:8]))
    return {"systemMessage": line, "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": note}}


FOLD_INLINE = 9000  # characters a hook's context can hold inline: 8,927 arrived whole, 22,427 was saved to a file
FOLD_HOURS = 2     # when the /clear can't say which session it cleared, a fold older than this is not brought in whole
FOLD_DAYS = 7      # a fold waits this long for its own session's /clear: overnight, a weekend


def fold_file(cwd, sid=None):
    """Where the mark of a fold waiting in a folder is kept: the folder's newest. With `sid`, where an earlier one of
    another session is set beside it, when a second session folds there: each session keeps its own."""
    base = os.path.join(state_dir(), "fold-%s" % folder_key(os.path.abspath(cwd or os.getcwd()))[-80:])
    return base + (".%s.json" % str(sid)[:8] if sid else ".json")


def fold_marks(cwd):
    """Every fold waiting in a folder, newest first: each session's own mark, with the file it is kept in ("file")"""
    main, out = fold_file(cwd), []
    for f in [main] + glob.glob(glob.escape(main[:-len(".json")]) + ".*.json"):
        try:
            with open(f, encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and m.get("session"):
            out.append(dict(m, file=f))
    return sorted(out, key=lambda m: -(m.get("at") or 0))


def fold_mark_of(cwd, sid):
    """The mark of one session's fold waiting in a folder, or None"""
    return next((m for m in fold_marks(cwd) if sid and str(m["session"])[:8] == str(sid)[:8]), None)


def fold_save(mark):
    """Write a mark back where it is kept"""
    write_whole(mark["file"], json.dumps({k: v for k, v in mark.items() if k != "file"}))


def fold_receipts():
    """What became of each fold whose mark was dropped, oldest first: {"from": the folded session, "to": the session
    its /clear started, "at": when, "folded": when it was folded, "by": how the clear was known to be its own}.
    "session": the clear named the session it cleared, or its process had noted it. "process": the fold was made in
    the same Claude Code process. "recent": no telling, and it was the folder's newest, made in the last hours.
    "log": the new session's log named it, once written."""
    try:
        with open(os.path.join(state_dir(), "clears.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return []


def fold_taken(mark, to, now, by):
    """A fold's /clear has come: a receipt of it is written, then its mark goes (one fold, one clear)"""
    try:
        rows = fold_receipts()[-499:] + [{"from": str(mark.get("session") or ""), "to": str(to or ""), "at": int(now),
                                          "folded": int(mark.get("at") or 0), "by": by}]
        write_whole(os.path.join(state_dir(), "clears.jsonl"), "".join(json.dumps(r) + "\n" for r in rows))
    except (OSError, ValueError, TypeError):
        pass
    try:
        os.remove(mark["file"])
    except (OSError, KeyError):
        pass


FOLD_NUDGE = 700000  # tokens: a window past this hears once that a fold and /clear carry it over for far less
FOLD_NUDGE_LOG = 1000000  # bytes: a log smaller than this can't hold such a window, and is passed with one stat


def fold_tip(event, now):
    """A word to the user about folding, as a turn ends: the session has grown very big, or it is folded and waiting
    for its /clear and went on instead. Read from the session's log and ctxtree's own marks: nothing is asked of the
    event but which session's turn ended, and in which folder."""
    fold_spent(event)
    out = fold_nudge(event, now) or {}
    out.update(fold_waiting(event, now) or {})  # a fold not picked up comes first
    return out or None


def fold_spent(event):
    """A fold is spent once a session's log names the folded session as the one it was cleared from: its /clear has
    happened, whether the start hook could tell then (and brought it in whole) or not (and only said where it was).
    Looked at as that session's turns end, when its log is written; the mark goes, so nothing lists the fold as
    still waiting for a /clear."""
    sid = str(event.get("session_id") or "")
    marks = [m for m in fold_marks(event.get("cwd")) if sid and str(m["session"])[:8] != sid[:8]]
    came = cleared_from(str(event.get("transcript_path") or "")) if marks else None
    mark = next((m for m in marks if came and came[:8] == str(m["session"])[:8]), None)
    if not mark:
        return False
    fold_taken(mark, sid, time.time(), "log")
    return True


def fold_nudge(event, now):
    """Once a session's window passes FOLD_NUDGE, a word to the user, once a session: every message re-reads the whole
    window, and /ctxtree:fold then /clear carries it over into a fresh session for a fraction of that. Said as a turn
    ends, or as the session is resumed, from the size of its log and the tokens its last reply counted. Not in a
    session that is folded and waiting for its /clear: that is said in its place (until it folds in place, when the
    fold waits no longer and this is said again if the window grows that big). Off with `nudge = off` in ctxtree's
    config (or CTXTREE_NUDGE=off), and never in a program's run."""
    path, sid = str(event.get("transcript_path") or ""), str(event.get("session_id") or "")
    if (os.environ.get("CTXTREE_NUDGE") or config_get("nudge") or "on").lower() == "off" or machine_run() or not sid \
            or not os.path.exists(path) or os.path.getsize(path) < FOLD_NUDGE_LOG:
        return None
    mark = os.path.join(state_dir(), "nudged.json")
    try:
        with open(mark, encoding="utf-8") as f:
            told = json.load(f)
    except (OSError, ValueError):
        told = {}
    told = told if isinstance(told, dict) else {}
    folded = fold_mark_of(event.get("cwd"), sid) or {}
    if sid in told or (str(folded.get("session") or "")[:8] == sid[:8] and not went_on_in_place(folded)
                       and now - folded.get("at", 0) <= FOLD_DAYS * 86400):
        return None
    i = tail(path)
    if i["window"] < FOLD_NUDGE:
        return None
    told = {k: t for k, t in told.items() if isinstance(t, (int, float)) and t >= now - 30 * 86400}
    told[sid] = int(now)
    write_whole(mark, json.dumps(told))
    fresh, read = start_tokens(os.path.dirname(path)) + FOLD_INLINE // CHARS, READ.get(i["model"] or "")

    def usd(tokens):
        return " (about $%.2f at list price)" % (tokens * read / 1e6) if read else ""
    return {"systemMessage": "ctxtree: this session's window is %dk tokens, and every message re-reads it%s. "
                             "/ctxtree:fold, then /clear, carries it all over into a fresh session of about %dk "
                             "tokens%s, with every turn still reachable word for word."
                             % (i["window"] // 1000, usd(i["window"]), fresh // 1000, usd(fresh))}


FOLD_NOTE = 3000  # characters of the session's own note, if it wrote one as it folded


def fold_note(note):
    """The session's own note, masked and capped, or "" """
    note = masked((note or "").strip())
    return note if len(note) <= FOLD_NOTE else note[:FOLD_NOTE - 80].rstrip() + \
        "\n[... cut at %d characters: the whole note is in the fold command, in its log]" % FOLD_NOTE


def fold_block(s, opening, chars=FOLD_INLINE, note=None, at=None):
    """What a fold puts straight into the session after /clear, within what a hook can hold inline: the session's own
    note if it wrote one as it folded, what it stands on (the user's latest words, Claude's last words before and
    after them, commands still running, pins, files edited), the newest stretches of work, and where the whole folded
    view is. `at`: when it folded. The session may have gone on after that, and the note is as old as the fold: turns
    that began after it are counted beside the note, so the session that reads it knows which is newer."""
    head = ("This session continues session %s%s, folded by ctxtree when the user cleared it. Nothing of it is lost: "
            "the whole folded view, a map and its last turns word for word, is in %s; read it before going on with "
            "that work if what is below is not enough. Open any node word for word with `%s open %s <node>`.\n\n"
            % (s.id[:8], " (%s)" % short(s.cwd) if s.cwd else "", opening, ME, s.id[:8]))
    note = fold_note(note)
    later = len([t for t in s.turns if (t.t0 or 0) > at]) if note and at else 0
    aged = (" on %s (now, decisions, rules, open). %d turn%s came after it: where %s from the note, %s newer.\n"
            % (stamp(at), later, "" if later == 1 else "s", "it differs" if later == 1 else "they differ",
               "it is" if later == 1 else "they are")) if later else " (now, decisions, rules, open):\n"
    mine = "Its own note, written by Claude as it folded%s%s\n\n" % (aged, note) if note else ""
    eps = s.episodes()
    recent = ["Its newest stretches of work:"] + [episode_line(i, ep)[:200] for i, ep in
                                                 list(enumerate(eps, 1))[-6:]]
    tail_ = "\n\n" + "\n".join(recent) if eps else ""
    stands = masked(standing(s, chars=max(1000, chars - len(head) - len(mine) - len(tail_) - 50)))
    return (head + mine + stands + tail_)[:chars]


def fold_mark(cwd):
    """The fold waiting for a /clear in this folder, or None"""
    try:
        with open(fold_file(cwd), encoding="utf-8") as f:
            mark = json.load(f)
        return mark if isinstance(mark, dict) else None
    except (OSError, ValueError):
        return None


def went_on_in_place(mark):
    """Whether a session folded for a /clear has folded in place since: it went on from its own fold, so the big
    window the fold was made to leave behind is gone, and the fold has stopped waiting. Nothing more is said of it,
    in that session, in a new one or to other tools. It is kept all the same: a /clear there still carries it over,
    note and all."""
    folded, at = inplace(str(mark.get("session") or "")).get("folded"), mark.get("at")
    return isinstance(folded, (int, float)) and isinstance(at, (int, float)) and folded > at


def folds_waiting(now=None, went=False, session=None):
    """Every fold on this machine still waiting for its /clear, newest first, for other tools to show (runwatch,
    deskblock, a tmux tab): its session, folder, when it was folded, where the whole view is and the note's NOW line.
    `ctxtree folds --json` prints it; `ctxtree status --json` gives a session's own as "fold" (`session`: only that
    one's). Not one whose session has folded in place since: it went on from its own fold, and waits for nothing.
    `went`: say too whether a person typed into the session after it folded ("went_on": the work has gone past the
    fold, and a tool should not offer to clear it unasked; None where that can't be told, which is not a no: went_on),
    and the Claude Code process the fold was made in ("pid")."""
    now, out = now or time.time(), []
    for f in glob.glob(os.path.join(state_dir(), "fold-*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(m, dict) or (session and str(m.get("session") or "") != session) \
                or now - m.get("at", 0) > FOLD_DAYS * 86400 or not os.path.exists(m.get("path", "")) \
                or went_on_in_place(m):
            continue
        note = fold_note(m.get("note"))
        out.append({"session": str(m.get("session") or ""), "cwd": m.get("cwd") or tail(m["path"])["cwd"],
                    "folded_at": int(m["at"]), "opening": m.get("opening", ""), "told": m.get("told"),
                    "now": next((ln[4:].strip() for ln in note.splitlines() if ln.startswith("NOW:")), "")})
        if went:
            out[-1].update(went_on=went_on(m["path"], m["at"]), pid=m.get("pid"))
    return sorted(out, key=lambda x: -x["folded_at"])


def cleared_from(path, size=16384):
    """The session a /clear started this one from, as Claude Code names it at the top of the new log (a derived-from
    line, via clear): its id, or None"""
    try:
        with open(path, "rb") as f:
            head = f.read(size).decode("utf-8", "replace")
    except (OSError, TypeError):
        return None
    for line in head.splitlines()[:40]:
        if '"derived-from"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        for x in e.get("sessions") or [] if isinstance(e, dict) else []:
            if isinstance(x, dict) and x.get("via") == "clear" and x.get("id"):
                return str(x["id"])
    return None


RAN_DAYS = 30  # a note of which session a Claude Code process ran is kept this long after it was last made


def ran(sid, now, begins=False):
    """The session this Claude Code ran before the one a hook now speaks for, or None; and `sid` is noted as the one
    it runs now. Claude Code gives its hooks its own process id (CLAUDE_PID), and a process runs one session at a
    time: so at the start hook of a /clear, the session noted for it last is the one just cleared. That is the only
    way to know there: the new session's log, which names the cleared one (cleared_from), is not written until its
    first turn is (Claude Code 2.1.340). None for the first hook of a process, when it ran `sid` already, and
    without CLAUDE_PID. `begins`: the process takes the session up now, so what its log holds is from before."""
    pid = os.environ.get("CLAUDE_PID") or ""
    if not pid.isdigit() or not sid:
        return None
    note, kept = os.path.join(state_dir(), "ran-%s.json" % pid), ran_note(pid)
    was = str(kept.get("session") or "")
    if was == sid:
        return None
    # a `/reload-plugins` is told by the log of the session it was typed in, which this process now leaves: kept with the
    # process. Or, where that reload is what loaded ctxtree, by this one's: its first hook there runs mid-session
    started = max(process_began(pid) or 0, claude_started(pid) or 0)
    again = reloaded(pid, started, was or sid, now) if started and (was or not begins) else None
    kept = dict(kept, reloaded=again)
    try:
        with os.fdopen(os.open(note + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(dict({"session": sid, "at": int(now)}, **{k: kept[k] for k in ("told", "reloaded") if kept.get(k)}), f)
        os.replace(note + ".new", note)
        for old in glob.glob(os.path.join(state_dir(), "ran-*.json")):  # processes long gone
            if now - os.path.getmtime(old) > RAN_DAYS * 86400:
                os.remove(old)
        cut_off_gone(now)  # here, as a session starts: a look at each of ctxtree's folders is too much for every run
    except OSError:
        pass
    return was or None


def hook_seen(event, now):
    """Noted of this Claude Code process as one of the plugin's classic hooks runs in it: that it ran ("start": at a
    session's start; "stop": as a turn ended) and the ctxtree it called ("v"). `ctxtree health` reads it: a process
    whose hooks are an older plugin's notes none of it. Beside what `ran` keeps, for the session it runs now. Neither
    waits for the disk (`whole`): this is written at every turn's end, and a machine that stops ends the process the
    note is of."""
    pid, sid = os.environ.get("CLAUDE_PID") or "", str(event.get("session_id") or "")
    kind = {"SessionStart": "start", "Stop": "stop"}.get(event.get("hook_event_name"))
    note = ran_note(pid) if pid.isdigit() else {}
    if not kind or not sid or note.get("session") != sid:
        return
    keep = os.path.join(state_dir(), "ran-%s.json" % pid)
    with os.fdopen(os.open(keep + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(dict(note, **{kind: int(now), "v": __version__}), f)
    os.replace(keep + ".new", keep)


FOLD_AGAIN = 1800  # seconds: in the folded session, a message after this long away hears again that the fold waits


def typed_back(path, since, size=1 << 20, commands=False):
    """What typed_since finds in the last `size` bytes of a log, and whether those rows reach back to `since` (or to
    the log's start). Where they don't, none found means not looked, not none typed. They reach back when the first
    message among them is dated at or before `since`. A row dated so anywhere else proves nothing: after a compaction
    Claude Code writes rows again under their first dates (its summary, attachments, the messages it keeps, and those
    in one run, oldest first: so a first message that old has every later one after it). `commands`: a command the
    person typed counts too, when a reply followed it (a skill's turn, not /model or /compact)."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        end = f.tell()
        f.seek(max(0, end - size))
        lines = f.read().decode("utf-8", "replace").split("\n")  # not splitlines: a message can hold U+2028
    found, before, reached, asked = None, None, None if end > size else True, None
    for line in lines[1:] if end > size else lines:  # the first line of a cut chunk is half a line
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain") or when(e) is None:
            continue
        if reached is None and e.get("type") in ("user", "assistant") and not (e.get("isCompactSummary") or e.get("isMeta")):
            reached = when(e) <= since
        who = starter(e) if e.get("type") == "user" else None
        if when(e) > since and (who == "you" or (queued(e) or ("",))[0] == "you"):
            found = (when(e), before)
        if who:  # a turn begins: by a command typed after `since`, it counts once a reply follows
            asked = (when(e), before) if commands and who == "command" and when(e) > since else None
        elif asked and e.get("type") == "assistant":
            found, asked = asked, None
        before = when(e)
    return found, bool(reached)


def typed_since(path, since, size=1 << 20):
    """The newest message a person typed into a session after `since`, from the rows at the end of its log: (when it
    was typed, when the row before it was written), or None when there is none. A command's turn is not one (/compact,
    the fold run again), nor a message from a program, a task or another session."""
    return typed_back(path, since, size)[0]


def went_on(path, since, size=1 << 20, most=64 << 20):
    """Whether a person typed into a session after `since` (a message, or a command that began a turn): True, False,
    or None where that can't be told. Its log can't be read, or more than `most` bytes of it were written since and
    none of them holds a typed message. The log is read from its end, four times as far back each time, until the
    rows reach `since`: one turn often writes more than a megabyte, and "no one typed" must never mean "not looked"."""
    try:
        while True:
            found, reached = typed_back(path, since, size, commands=True)
            if found or reached:
                return bool(found)
            if size >= most:
                return None
            size *= 4
    except (OSError, ValueError, TypeError):
        return None


def fold_waiting(event, now):
    """A fold not picked up, said plainly. In the folded session, when it goes on in place of the /clear: as it is
    resumed, and as a turn ends that a message typed after the fold began (the first time, and again after time
    away). That is read from the log's rows and their times once the turn is over, never from a message as it is
    sent. In a new session in its folder: once, with where the fold is, so Claude can pick it up if the user carries
    on that work; and so too in a session a /clear started, when the fold is an older one and the clear could not
    say whether it was its session's (after_clear). None otherwise, and none anywhere once the folded session has
    folded in place: it went on from its own fold, its window is small again, and a /clear would save nothing more."""
    sid = str(event.get("session_id") or "")
    marks = [m for m in fold_marks(event.get("cwd")) if now - m.get("at", 0) <= FOLD_DAYS * 86400
             and os.path.exists(m.get("path", "")) and not went_on_in_place(m)]
    # this session's own fold, if it has one waiting; else the newest of another session here
    mark = next((m for m in marks if sid and sid[:8] == str(m["session"])[:8]), marks[0] if marks else None)
    if not mark:
        return None
    folded = str(mark.get("session") or "")
    when_ = "%s, %s" % (time.strftime("%H:%M", time.localtime(mark["at"])), ago(now - mark["at"]))
    ended = event.get("hook_event_name") == "Stop"
    if sid and sid[:8] == folded[:8] and (ended or event.get("source") == "resume"):
        if ended:
            typed = typed_since(mark["path"], mark["at"])
            if not typed:  # the turn that folded it, or a command's: the person has typed nothing here since the fold
                return None
            at, before = typed
            told = mark.get("told") or 0
            if told and (at <= told or at - max(told, before or 0) < FOLD_AGAIN):
                return None  # said already, and they have not been away since
        last = tail(mark["path"])
        mark["told"] = int(now)
        fold_save(mark)
        read = READ.get(last["model"] or "")
        cost = " (about $%.2f at list price)" % (last["window"] * read / 1e6) if read and last["window"] else ""
        return {"systemMessage": "ctxtree: THIS SESSION IS FOLDED AND WAITING (folded %s). Type /clear to carry it over "
                                 "into a fresh session. Every message here re-reads its %dk tokens%s; anything said "
                                 "here after the fold comes over too." % (when_, last["window"] // 1000, cost)}
    if event.get("source") in ("startup", "clear") and sid[:8] != folded[:8] and mark.get("told_new") != sid:
        mark["told_new"] = sid
        fold_save(mark)
        note = fold_note(mark.get("note"))
        now_line = next((ln for ln in note.splitlines() if ln.startswith("NOW:")), "")
        cleared = event.get("source") == "clear"  # and it may have been that very session's /clear
        return {"systemMessage": "ctxtree: A FOLDED SESSION IS WAITING HERE: %s, folded %s%s" % (folded[:8], when_, (
                    ". This /clear could not say which session it cleared, so the fold is not brought in whole: say "
                    "\"pick up the fold\" and Claude reads it." if cleared else
                    ", was never picked up. Say \"pick up the fold\" and Claude reads it, or /clear in that session.")),
                "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
                    "Session %s in this folder was folded %s, to be carried on after a /clear%s. "
                    "If the user wants to carry on that work (they may say \"pick up the fold\"), read %s first: its "
                    "note, its last turns and a map of the rest, with how to open any part word for word. Otherwise "
                    "leave it.%s" % (folded[:8], when_, (
                        ". A /clear has just started this session, and could not say whether that was the session "
                        "it cleared" if cleared else ", and was never picked up"),
                        mark.get("opening", ""), "\n\n" + now_line if now_line else ""))}}
    return None


def fold_for_clear(s, cwd=None, now=None, note=None):
    """Fold a session for the /clear that follows: its opening written, and a mark that the next /clear here carries
    it over in full (inline what fits, the rest a read away), with the session's own note if it wrote one. Returns
    (the opening's path, the inline block)."""
    now = now or time.time()
    opening = write_opening(s, budget(level_in_force(), s))
    gone = []
    for m in fold_marks(cwd):  # one mark for each session: this one's earlier fold goes, another's is set beside
        done = str(m["session"])[:8] == s.id[:8] or now - (m.get("at") or 0) > FOLD_DAYS * 86400
        if m["file"] != fold_file(cwd):
            gone += [m["file"]] if done else []  # once the new mark is kept: a stop before that leaves the earlier fold
        elif not done:
            with contextlib.suppress(OSError):
                os.replace(m["file"], fold_file(cwd, m["session"]))
    # the Claude Code process the fold is made in, where it is run inside one: its /clear is then known to be this
    # fold's own, even by a Claude Code whose hooks could not note which session it ran
    pid = os.environ.get("CLAUDE_PID") or ""
    write_whole(fold_file(cwd), json.dumps(dict(
        {"session": s.id, "path": s.path, "opening": opening, "at": now, "note": fold_note(note),
         "cwd": os.path.abspath(cwd or s.cwd or os.getcwd())}, **({"pid": int(pid)} if pid.isdigit() else {}))))
    for f in gone:
        with contextlib.suppress(OSError):
            os.remove(f)
    return opening, fold_block(s, opening, note=note)


def after_clear(event, now, cleared=None):
    """After /clear: a session folded with `ctxtree fold` comes over in full (inline what a hook can hold, the rest a
    read away). Otherwise, if the session just cleared here was big, its folded map, ready for the fresh session to
    read if the next message carries on that work. And otherwise a pointer to the session before this one: a /clear
    always leaves the new session knowing where the earlier work is. Nothing is read unless it's needed. `cleared`:
    the session that was cleared, where the hook could tell (hook).

    Which fold is this clear's: the cleared session's own, however long it waited (up to FOLD_DAYS). Where the clear
    can't say which session it cleared: one made in this same Claude Code process (the fold names its process), else
    the folder's newest if it names no process and is under FOLD_HOURS old. A fold another process made is never
    taken: it goes on waiting for its own session's /clear, and the fresh session is told where it is."""
    sid, pid = str(event.get("session_id") or ""), os.environ.get("CLAUDE_PID") or ""
    marks = []
    for m in fold_marks(event.get("cwd")):
        if now - m.get("at", 0) > FOLD_DAYS * 86400:
            try:
                os.remove(m["file"])  # it waited its week
            except OSError:
                pass
        elif str(m["session"])[:8] != sid[:8]:
            marks.append(m)
    mark, by = None, None
    if cleared:
        mark, by = next((m for m in marks if str(m["session"])[:8] == cleared[:8]), None), "session"
    else:
        mark, by = next((m for m in marks if pid.isdigit() and m.get("pid") == int(pid)), None), "process"
        if not mark:
            mark, by = next((m for m in marks[:1] if not m.get("pid") and now - m.get("at", 0) <= FOLD_HOURS * 3600),
                            None), "recent"
    if mark:
        fold_taken(mark, sid, now, by)  # one fold, one clear
        if os.path.exists(mark.get("path", "")):
            s = Session(mark["path"])
            try:  # written again: the session went on after the fold (its last turns, the reply that sent the user here)
                opening = write_opening(s, budget(level_in_force(), s))
            except OSError:
                opening = mark.get("opening", "")
            return {"systemMessage": "ctxtree: folded %s into this session: carry on." % s.id[:8],
                    "hookSpecificOutput": {"hookEventName": "SessionStart",
                                           "additionalContext": fold_block(s, opening, note=mark.get("note"),
                                                                           at=mark.get("at"))}}
    elif marks and cleared is None:
        # a fold is waiting here, and no telling whether this clear was its session's: it is not brought in whole,
        # and not thrown away either. It goes on waiting, and the fresh session is told where it is.
        try:
            s = Session(marks[0]["path"])
            write_opening(s, budget(level_in_force(), s))  # with what the session did after it folded
        except (OSError, ValueError, KeyError, TypeError):
            pass
        told = fold_waiting(event, now)
        if told:
            return told
    found = [p for p in here(event.get("cwd")) if os.path.basename(p)[:-len(".jsonl")] != event.get("session_id")]
    if cleared:  # the hook could tell which session it was: that one, however long it had sat
        found = [p for p in found if os.path.basename(p)[:-len(".jsonl")] == cleared]
    if not found:
        return None
    i, before = tail(found[0]), os.path.basename(found[0])[:-len(".jsonl")][:8]
    # the map, if it was big: the one cleared, or (no telling) the newest here if it was written just now
    if i["window"] >= 100000 and (cleared or now - i["last"] <= 600):
        s = Session(found[0])
        path = write_opening(s, budget(level_in_force(), s))
        task = task_of(next((ep for ep in reversed(s.episodes()) if any(t.who == "you" for t in ep)), s.turns))
        note = ("The user just ran /clear on session %s here (%dk tokens; its task: \"%s\"). If their next message "
                "carries on that work, read %s first: a folded, lossless map of it, with how to open any part word for "
                "word. If they are starting something new, ignore it."
                % (s.id[:8], i["window"] // 1000, one_line(heading_words(task), 120), path))
        return {"systemMessage": "ctxtree: the folded map of the session you cleared is ready, if you carry on with it.",
                "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": note}}
    # else a pointer, for Claude alone: where the work before this session is
    which = "The user just ran /clear on session %s here" % before if cleared else (
        "The user just ran /clear here, and it could not say which session it cleared. The newest other session in "
        "this folder is %s" % before)
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
        "%s (last active %s, %dk tokens). Every turn of it is kept word for word: `%s show %s` maps it, and `%s open "
        "%s <node>` opens any part. If the user's next message carries on earlier work, look there before you answer; "
        "if they are starting something new, ignore this."
        % (which, stamp(i["last"]), i["window"] // 1000, ME, before, ME, before))}}


SECRETS = re.compile("|".join([
    r"sk-ant-[A-Za-z0-9_\-]{20,}", r"\bsk-(?:proj-)?[A-Za-z0-9]{20,}", r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    r"\bgithub_pat_[A-Za-z0-9_]{40,}", r"\bAKIA[0-9A-Z]{16}\b", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}",
    r"\b[rs]k_live_[A-Za-z0-9]{20,}", r"\bAIza[0-9A-Za-z_\-]{35}\b", r"\bnpm_[A-Za-z0-9]{36}\b",
    r"\bpypi-[A-Za-z0-9_\-]{50,}", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
    # more services' own shapes: GitLab, Hugging Face, Doppler, Tailscale, SendGrid, Vercel, and GitHub's server tokens
    r"\bglpat-[A-Za-z0-9_\-]{20,}", r"\bhf_[A-Za-z0-9]{30,}", r"\bdp\.[a-z]{2,5}\.[A-Za-z0-9]{40,}",
    r"\btskey-[a-z]+-[A-Za-z0-9\-]{20,}", r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}",
    r"\bvc[a-z]_[A-Za-z0-9]{24,}", r"\bghs_[A-Za-z0-9]{30,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
    # by where it stands, whatever its shape: after Bearer, as the password in an address, as a named value
    r"(?i:(?<=bearer ))[A-Za-z0-9._~+/=\-]{20,}", r"(?<=://)[^\s/:@'\"]+:[^\s/@'\"]{6,}(?=@)",
    r"(?i:(?<=password=)|(?<=secret=)|(?<=token=)|(?<=api_key=)|(?<=apikey=))[^\s'\"&]{8,}",
    r"(?i:(?<=\"password\": \")|(?<=\"secret\": \")|(?<=\"token\": \")|(?<=\"api_key\": \"))[^\"\s]{8,}"]))


def masked(text):
    """A view with anything shaped like a key, token or private key masked. open still gives the exact text."""
    return SECRETS.sub("[masked: open its node for the exact text]", text)


def write_opening(s, tokens):
    """The opening message, in a file only you can read (it can be bigger than a command line holds)"""
    path = os.path.join(state_dir(), "opening-%s.md" % s.id[:8])
    write_whole(path, masked(prime(s, tokens)[0]))
    return path


def state_dir():
    d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "ctxtree")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


@contextlib.contextmanager
def whole(path):
    """A file to write bytes to that takes the place of `path`, for its owner only, once all of it is written. It is
    written beside the file, put on disk, then renamed over it, so a machine that stops in between leaves the old file
    or the new one. Opened in place, a file is empty until the new words reach the disk, and a freeze leaves it so:
    pins, a fold's note, what a sweep let go; renamed without being put on disk first, it can be left so too. A link
    is written through, not replaced (settings kept in a dotfiles folder)."""
    path = os.path.realpath(path)
    new = "%s.%d.new" % (path, os.getpid())
    try:
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            yield f
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, path)
    finally:  # gone by now, unless the write failed
        with contextlib.suppress(OSError):
            os.remove(new)


def write_whole(path, text):
    """Put `text` in a file in place of what it held, whole or not at all (`whole`)"""
    data = text.encode("utf-8")
    with whole(path) as f:
        f.write(data)


CUT_OFF = 86400  # seconds: a write not done after this long was cut off


def cut_off_gone(now):
    """Remove what a write the machine stopped partway left beside its file (`.new`; an archive's was `.part` up to
    0.3.19). Nothing reads one. Looked for in ctxtree's own folders, none of them made for it, and beside the settings
    file, where only the name `whole` gives is taken: the folder a linked one is kept in is the person's."""
    state = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "ctxtree")
    data = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "ctxtree", "kept")
    settings = os.path.realpath(config_path())
    looks = [(d, r".+\.(new|part)") for d in (state, os.path.join(state, "keepwarm"), os.path.dirname(titles_file()), data)]
    for d, named in looks + [(os.path.dirname(settings), re.escape(os.path.basename(settings)) + r"\.\d+\.new")]:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for path in (os.path.join(d, n) for n in names if re.fullmatch(named, n)):
            with contextlib.suppress(OSError):
                if os.path.isfile(path) and now - os.path.getmtime(path) > CUT_OFF:
                    os.remove(path)


def resume(s, tokens, dry=False, upto=None, level=None):
    """Start Claude Code in the session's folder, told to read the folded view first. The view goes in a private file
    (it can be bigger than a command line holds)."""
    path = write_opening(s, tokens)
    ask = ("Read %s first, all of it: it is a folded view of an earlier session in this folder (%s), whose work you are "
           "picking up%s. Then say in two lines where it left off, and wait for my next message."
           % (path, s.id[:8], " from before turn %s" % upto if upto else ""))
    folder = s.cwd if s.cwd and os.path.isdir(s.cwd) else os.getcwd()
    if dry:
        print("cd %s && claude %s" % (shlex.quote(folder), shlex.quote(ask)))
        return 0
    if not shutil.which("claude"):
        sys.exit("claude isn't on your PATH. The opening is in %s" % path)
    w = ways_back(s, level or "auto", opening=len(open(path, encoding="utf-8").read()) // CHARS)
    if s.window and w["fresh_usd"] is not None and w["back_usd"] is not None:
        print("Starting fresh: about %dk tokens, $%.2f at list price, against $%.2f to go back%s." % (
            w["fresh"] // 1000, w["fresh_usd"], w["back_usd"],
            " (it's still warm, so going back was the cheaper way)" if w["back_first"] and w["resumes"] else ""))
    os.chdir(folder)
    if os.name == "nt":  # Windows has no exec: run Claude Code as a child, and end when it ends
        sys.exit(subprocess.call([shutil.which("claude"), ask]))
    os.execvp("claude", ["claude", ask])


def log_calls(path, own=True, after=None):
    """What a log itself holds: ({its tool calls' ids}, {a call's id: (its result's line, the result's text)}).
    own: the session's own entries only, as in its main log, where a subagent's entries can sit too. after: the call
    that started this subagent; a fork's log copies its parent's history up to that call, which is not its work."""
    uses, results = set(), {}
    for line_no, e in entries(path):
        if (own and e.get("isSidechain")) or e.get("type") not in ("user", "assistant"):
            continue
        content = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
        for x in content if isinstance(content, list) else []:
            if isinstance(x, dict) and x.get("type") == "tool_use" and x.get("id") == after:
                uses, results = set(), {}
            elif isinstance(x, dict) and x.get("type") == "tool_use":
                uses.add(x.get("id"))
            elif isinstance(x, dict) and x.get("type") == "tool_result" and x.get("tool_use_id") != after:
                results[x.get("tool_use_id")] = (line_no, text_of(x.get("content")))
    return uses, results


def check(s):
    """Every tool call and every tool result in the file opens, and opens to exactly the text the file holds. The same
    for each subagent's log beside it: its calls open under the call that started it."""
    uses, results = log_calls(s.path)
    calls = {c.id: c for t in s.turns for c in t.calls()}
    missing = uses - set(calls)
    unopened = [k for k in results if k not in calls]
    wrong = [k for k, (line_no, body) in results.items() if k in calls and
             (calls[k].result != body or calls[k].result_line != line_no)]
    held = {}  # a subagent's log -> the calls the tree holds from it
    for c in s.every_call():
        if c.has_sub and s.sub(c):
            held[s.sub(c).path] = {x.id: x for x in s.sub(c).calls()}
    agent_calls = agent_lost = unlinked = 0
    for starter, (path, _) in s.subagents().items():
        try:
            its, got = log_calls(path, own=False, after=starter)
        except OSError:
            continue
        agent_calls += len(its)
        have = held.get(path)
        if have is None:  # no call in the tree started it (a fork, or a call the log no longer holds)
            unlinked += 1
            continue
        agent_lost += len(its - set(have)) + sum(1 for k, (line_no, body) in got.items() if k not in have or
                                                 have[k].result != body or have[k].result_line != line_no)
    return {"calls": len(uses), "results": len(results), "missing_calls": len(missing),
            "unopened_results": len(unopened), "wrong_results": len(wrong), "agents": len(s.subagents()),
            "agent_calls": agent_calls, "agent_lost": agent_lost, "agents_unlinked": unlinked}


def folder_key(path):
    """The name Claude Code gives a folder's sessions directory: every character but letters and digits becomes -"""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


class Source:
    """One agent's sessions, for ctxtree to read: where its logs are, which of them ran in a folder, and how a line of
    its log reads in the shape Claude Code writes. To add an agent, write one and list it in SOURCES; CONTRIBUTING.md
    walks through it, with Codex as the example."""
    name = ""  # a short name: what `agents` and the labels call it

    def starts(self, first):
        """Whether a log whose first line is `first` (parsed) is this agent's, to be translated as it's read"""
        return False

    def translate(self, e, state):
        """One line of its log as Claude Code writes it (a dict), or None to skip it. `state` lasts across a log's
        lines: set state["id"], state["model"] and state["window"] where the log says them."""
        return e

    def owns(self, path):
        """Whether a log is this agent's, by where it is"""
        return False

    def in_folder(self, folder):
        """Its sessions' logs that ran in `folder`"""
        return []

    def find(self, prefix):
        """Its logs whose session id starts with `prefix` (6 or more characters)"""
        return []

    def session_id(self, path):
        return os.path.basename(path)[:-len(".jsonl")]

    def by_program(self, path):
        """Whether a program started the session (`claude -p`, `codex exec`), not a person at a prompt"""
        return False


def inside(path, top):
    """Whether a path is under a folder, by the platform's own paths (another drive on Windows is not)"""
    try:
        top = os.path.normcase(os.path.abspath(top))
        return os.path.normcase(os.path.commonpath([os.path.abspath(path), top])) == top
    except ValueError:
        return False


class ClaudeCode(Source):
    """Claude Code's sessions: ~/.claude/projects/<the folder, every character but letters and digits a ->/<id>.jsonl"""
    name = "claude"

    def owns(self, path):
        return inside(path, ROOT)

    def in_folder(self, folder):
        me = os.environ.get("CLAUDE_CODE_SESSION_ID")  # the session this runs inside: what it sees already
        return [p for p in glob.glob(os.path.join(ROOT, folder_key(folder), "*.jsonl"))
                if os.path.basename(p)[:-len(".jsonl")] != me]

    def find(self, prefix):
        return glob.glob(os.path.join(ROOT, "*", glob.escape(prefix) + "*.jsonl"))

    def by_program(self, path):
        return machine_run(tail(path)["entrypoint"] or "")


class Codex(Source):
    """The Codex CLI's sessions: ~/.codex/sessions/<year>/<month>/<day>/rollout-<time>-<id>.jsonl, filed by date. The
    folder each ran in is on its first line (session_meta), read once and kept (codex_index)."""
    name = "codex"

    def starts(self, first):
        return isinstance(first.get("payload"), dict) and first.get("type") in ("session_meta", "turn_context")

    def translate(self, e, state):
        return from_codex(e, state)

    def owns(self, path):
        return inside(path, CODEX)

    def in_folder(self, folder):
        return [p for p, m in codex_index().items() if same_folder(m.get("cwd"), folder)]

    def find(self, prefix):  # by the id at the end of its file's name
        return glob.glob(os.path.join(CODEX, "**", "*" + glob.escape(prefix) + "*.jsonl"), recursive=True)

    def meta(self, path):
        return codex_index().get(path) or codex_meta(path) or {}

    def session_id(self, path):
        return self.meta(path).get("id") or Source.session_id(self, path)

    def by_program(self, path):
        return bool(self.meta(path).get("machine"))


SOURCES = [ClaudeCode(), Codex()]  # Claude Code's first: a log no other source starts is read as Claude Code's
AGENTS = tuple(x.name for x in SOURCES)


def source_of(path):
    """The agent whose log this is, by where it is: Claude Code's unless another source's folder holds it"""
    return next((x for x in SOURCES[1:] if x.owns(path)), SOURCES[0])


def codex_meta(path):
    """A Codex CLI log's folder, id, and whether a program ran it (`codex exec`), from its first line; None if that
    line isn't a session's start (yet)"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            e = json.loads(f.readline())
    except (OSError, ValueError):
        return None
    p = e.get("payload") if isinstance(e, dict) and e.get("type") == "session_meta" else None
    if not isinstance(p, dict):
        return None
    # A spawned thread can contain its parent's full history. A person can also fork a session,
    # so use the recorded source, never the presence of forked_from_id, to tell workers apart.
    source = p.get("source")
    worker = source == "subagent" or (isinstance(source, dict) and "subagent" in source)
    return {"cwd": p.get("cwd"), "id": p.get("id"),
            "machine": worker or source == "exec" or p.get("originator") == "codex_exec"}


def history_stat(path):
    """A log can be rewritten in place or replaced under the same name, even with the same length."""
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino]


def cache_history(path, data):
    """Publish a complete private cache in one rename. Concurrent readers can always rebuild from the log."""
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def codex_index(include_pending=False):
    """Index each log by its first line. Recheck the project and origin when the underlying file changes."""
    keep = os.path.join(state_dir(), "codex-index.json")
    try:
        with open(keep, encoding="utf-8") as f:
            known = json.load(f)
        known = known if isinstance(known, dict) else {}
    except (OSError, ValueError):
        known = {}
    found = {}
    for p in glob.iglob(os.path.join(CODEX, "**", "*.jsonl"), recursive=True):
        try:
            key = ["origin-v2", *history_stat(p)]  # older indexes counted spawned threads as interactive
        except OSError:
            continue
        old = known.get(p)
        if isinstance(old, dict) and old.get("_file") == key:
            found[p] = old
        else:
            meta = codex_meta(p)
            found[p] = dict(meta, _file=key) if meta else None
    if found != known:
        with contextlib.suppress(OSError):
            cache_history(keep, found)
    # An empty rollout still matches open's filename lookup, even before it has a readable header.
    return found if include_pending else {p: m for p, m in found.items() if m}


def same_folder(a, b):
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def here(cwd=None, agents=("claude",)):
    """This folder's sessions, newest first, leaving out empty ones and the Claude Code session this runs inside.
    Claude Code's alone by default; with agents=AGENTS, every source's that ran in the same folder."""
    folder = os.path.abspath(cwd or os.getcwd())
    found = [p for x in SOURCES if x.name in agents for p in x.in_folder(folder)]

    def usable(p):
        if not os.path.exists(p):
            return False
        if os.path.getsize(p) > 2000:
            return True
        # History may be one brief exchange. Keep the old threshold for Claude Code's resume and hook paths.
        return "codex" in agents and any(e.get("type") == "user" and starter(e) for _, e in entries(p))

    return sorted(filter(usable, found), key=os.path.getmtime, reverse=True)


def elsewhere(cwd=None, n=5):
    """For a folder with no sessions yet: the other folders this machine's newest sessions ran in, Claude Code's and
    Codex's, up to `n`, newest first, each {"folder", "claude", "codex", "last"}: how many sessions of each (empty ones
    and programs' Codex runs left out, as `here` and recall do), and when the newest was written. Claude Code's are
    read as the sweep reads every project, a folder looked up only for the newest projects; Codex's from its index."""
    me = os.path.abspath(cwd or os.getcwd())
    projects = {}  # a Claude Code project's directory -> its sessions, newest first
    for p in reversed(recent_paths(None)):
        if os.path.getsize(p) > 2000:
            projects.setdefault(os.path.dirname(p), []).append(p)
    projects.pop(os.path.join(ROOT, folder_key(me)), None)
    rows = {}
    for p, m in codex_index().items():
        if m.get("machine") or not m.get("cwd") or same_folder(m["cwd"], me) or scratch(m["cwd"]) \
                or not os.path.exists(p) or os.path.getsize(p) <= 2000:
            continue
        folder = os.path.abspath(m["cwd"])
        r = rows.setdefault(os.path.normcase(folder), {"folder": folder, "claude": 0, "codex": 0, "last": 0})
        r["codex"] += 1
        r["last"] = max(r["last"], os.path.getmtime(p))
    for r in rows.values():  # a Codex folder's Claude Code sessions, by the name Claude Code files them under
        paths = projects.pop(os.path.join(ROOT, folder_key(r["folder"])), [])
        r["claude"], r["last"] = len(paths), max([r["last"]] + [os.path.getmtime(p) for p in paths[:1]])
    found = 0
    for where, paths in sorted(projects.items(), key=lambda x: -os.path.getmtime(x[1][0])):
        if found == n:  # the rest are older than these n
            break
        folder = project_folder(where, paths)
        if folder and not scratch(folder) and os.path.normcase(os.path.abspath(folder)) not in rows:
            rows[os.path.normcase(os.path.abspath(folder))] = {"folder": folder, "claude": len(paths), "codex": 0,
                                                               "last": os.path.getmtime(paths[0])}
            found += 1
    return sorted(rows.values(), key=lambda r: -r["last"])[:n]


def first_run(cwd=None, now=None):
    """What `ctxtree` says in a folder with no Claude Code sessions: where this machine's sessions are, or, with none
    anywhere, what ctxtree does and the first step"""
    now, cwd = now or time.time(), os.path.abspath(cwd or os.getcwd())
    mine, rows = here(cwd, ("codex",)), elsewhere(cwd)
    out = ["No Claude Code sessions for this folder yet."]
    codex_here = "This folder has %d Codex session%s: %s recall \"<a question>\" finds what was said or run in %s." % (
        len(mine), "" if len(mine) == 1 else "s", YOU, "it" if len(mine) == 1 else "them")
    if mine and not rows:
        out.append(codex_here)
    if rows:
        out[0] += " Your newest sessions are in these folders:"
        width = max(len(short(r["folder"], 50)) for r in rows)
        for r in rows:
            n = r["claude"] + r["codex"]
            many = "%d session%s" % (n, "" if n == 1 else "s")
            if not r["claude"]:
                many = "%d Codex session%s" % (n, "" if n == 1 else "s")
            elif r["codex"]:
                many += ", %d of them Codex's" % r["codex"]
            out.append("  %-*s  %s, last used %s" % (width, short(r["folder"], 50), many, ago(now - r["last"])))
        if mine:
            out.append(codex_here)
        if any(r["codex"] for r in rows):
            out.append("Run %s in one of those folders: where Claude Code ran, it says where the last session left "
                       "off, and %s recall \"<a question>\" finds what either agent said or ran there." % (YOU, YOU))
        else:
            out.append("Run %s in one of those folders: it says where the last Claude Code session there left off, "
                       "and the cheaper way back." % YOU)
    elif not mine:
        out = ["No Claude Code sessions for this folder yet, and no Claude Code or Codex sessions on this machine at all.",
               "ctxtree reads their logs here and sends nothing anywhere. It folds a Claude Code session into a map "
               "that opens back to the exact words, to pick it up from instead of its whole window or a compaction's "
               "summary.",
               "%s recall \"<a question>\" finds anything said or run in either agent's sessions, and any agent can "
               "call recall over MCP (%s init says how to set that up)." % (YOU, YOU),
               "First step: use Claude Code or Codex in this folder, then run %s here again.%s" % (
                   YOU, "" if YOU == "ctxtree" else " To keep it installed: pipx install ctxtree")]
    return "\n".join(out)


def agent_of(path):
    """Which agent wrote a session's log: its source's name ("claude", "codex")"""
    return source_of(path).name


def sid_of(path):
    """A session's id from its log's path, without reading it whole"""
    return source_of(path).session_id(path)


def run_by_program(path):
    """A session a program started (`claude -p`, the SDK, `codex exec`), not a person at a prompt"""
    return source_of(path).by_program(path)


def newest_here(cwd=None):
    found = here(cwd)
    if not found:
        sys.exit("No Claude Code sessions for this folder. Run it in a project folder, or name a session.")
    return found[0]


def find_session(arg):
    """A session's log by id, id prefix (6 or more characters) or path; None when not exactly one matches. A session
    whose own log is gone is found in ctxtree's archive, if it was kept (`ctxtree keep`)."""
    if arg.endswith(".jsonl") and os.path.exists(arg):
        return arg
    found = []
    for x in SOURCES if len(arg) >= 6 else []:  # Claude Code's first, then each other agent's
        found = x.find(arg)
        if found:
            break
    if not found and len(arg) >= 6:
        kept = kept_find(arg)
        if len(kept) == 1:
            try:
                return kept_open(kept[0])
            except (OSError, ValueError, EOFError):
                return None
    return found[0] if len(found) == 1 else None


CLEANUP_DAYS = 30  # how long Claude Code keeps a session's log after it was last written, unless told otherwise
SETTINGS = os.path.expanduser("~/.claude/settings.json")


def cleanup_days():
    """How many days Claude Code keeps a session's log (`cleanupPeriodDays` in its settings; 30 when unset)"""
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            days = json.load(f).get("cleanupPeriodDays")
        return days if isinstance(days, (int, float)) and not isinstance(days, bool) and days >= 0 else CLEANUP_DAYS
    except (OSError, ValueError, AttributeError):
        return CLEANUP_DAYS


def kept_dir():
    d = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "ctxtree", "kept")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def kept_meta(archive):
    """What an archive says of the session it holds (its first member), or None if it isn't one of ctxtree's"""
    import tarfile
    try:
        with tarfile.open(archive, "r:gz") as tar:
            first = tar.next()
            if first is None or first.name != "meta.json" or not first.isfile():
                return None
            meta = json.load(tar.extractfile(first))
        return meta if isinstance(meta, dict) else None
    except (OSError, tarfile.TarError, ValueError, EOFError):
        return None


def keep(path, now=None):
    """Keep a session past the day Claude Code deletes its log: the log, and the folder beside it that holds its
    subagents' logs and the tool outputs too big for the log, in one compressed file of ctxtree's own. Nothing of
    Claude Code's is touched. Every command still opens the session by its id once its own log is gone (find_session).
    Returns (what the archive says of it, whether it was written now: an archive of the same files is left alone)."""
    import io, tarfile
    now, name = now or time.time(), os.path.basename(path)[:-len(".jsonl")]
    beside = path[:-len(".jsonl")]
    files = [(path, name + ".jsonl")]
    for root, _, names in os.walk(beside):
        for n in sorted(names):
            full = os.path.join(root, n)
            if os.path.isfile(full) and not os.path.islink(full):
                files.append((full, "/".join([name] + os.path.relpath(full, beside).split(os.sep))))
    size, newest = sum(os.path.getsize(f) for f, _ in files), int(max(os.path.getmtime(f) for f, _ in files))
    archive = os.path.join(kept_dir(), name + ".tar.gz")
    had = kept_meta(archive) if os.path.exists(archive) else None
    if had and had.get("bytes") == size and had.get("newest") == newest:
        return had, False
    s = Session(path)
    said = next((t.words for t in s.turns if t.who == "you" and t.words.strip()), "")
    meta = {"session": s.id, "name": name, "agent": agent_of(path), "cwd": s.cwd, "path": path, "kept": int(now),
            "bytes": size, "newest": newest, "files": len(files), "turns": len(s.turns),
            "start": s.turns[0].t0 if s.turns else None, "end": s.turns[-1].t1 if s.turns else None,
            "said": one_line(masked(said), 160)}
    with whole(archive) as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:  # it can become the only copy
        body = json.dumps(meta).encode("utf-8")
        info = tarfile.TarInfo("meta.json")
        info.size, info.mtime = len(body), int(now)
        tar.addfile(info, io.BytesIO(body))
        for full, arc in files:
            tar.add(full, arcname=arc, recursive=False)
    return dict(meta, archive=archive, packed=os.path.getsize(archive)), True


def kept_find(prefix):
    """ctxtree's archives of sessions whose id starts with `prefix`"""
    return sorted(glob.glob(os.path.join(kept_dir(), glob.escape(prefix) + "*.tar.gz")))


def kept_open(archive):
    """A kept session, taken out of its archive into ctxtree's cache (once, and again when the archive is newer): the
    path of its log, with its subagents' logs and big tool outputs beside it as Claude Code had them. Only plain files
    under the session's own name are taken out, whatever the archive holds."""
    import tarfile
    name = os.path.basename(archive)[:-len(".tar.gz")]
    out = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "ctxtree", "kept")
    os.makedirs(out, mode=0o700, exist_ok=True)
    log, stamp = os.path.join(out, name + ".jsonl"), os.path.join(out, name + ".kept")
    made = str(os.path.getmtime(archive))
    try:
        with open(stamp, encoding="utf-8") as f:
            if f.read() == made and os.path.exists(log):
                return log
    except OSError:
        pass
    try:
        tar = tarfile.open(archive, "r:gz")
    except tarfile.TarError as ex:  # not an archive at all
        raise ValueError(str(ex)) from ex
    with tar:
        for m in tar:
            parts = m.name.split("/")
            if not m.isfile() or parts[0] not in (name + ".jsonl", name) or (parts[0] == name) == (len(parts) == 1) \
                    or any(x in ("", ".", "..") or os.sep in x or (os.altsep or os.sep) in x for x in parts):
                continue
            dest = os.path.join(out, *parts)
            os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
            with tar.extractfile(m) as src, \
                    os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.utime(dest, (m.mtime, m.mtime))
    if not os.path.exists(log):
        raise ValueError("no session log in %s" % archive)
    with open(stamp, "w", encoding="utf-8") as f:
        f.write(made)
    return log


def kept_list():
    """Every session in ctxtree's archive, newest first: what each archive says of it, its size packed, and whether
    Claude Code's own log of it is still there"""
    out = []
    for a in glob.glob(os.path.join(kept_dir(), "*.tar.gz")):
        meta = kept_meta(a)
        if meta:
            out.append(dict(meta, archive=a, packed=os.path.getsize(a), live=os.path.exists(str(meta.get("path") or ""))))
    return sorted(out, key=lambda m: -(m.get("end") or m.get("kept") or 0))


def megabytes(n):
    return "%.1f MB" % (n / 1e6) if n < 1e8 else "%.0f MB" % (n / 1e6) if n < 1e9 else "%.1f GB" % (n / 1e9)


def locate(arg):
    if not arg:
        return newest_here()
    path = find_session(arg)
    if not path:
        sys.exit("No single session matches %r; give 6 or more characters of its id, or its path" % arg)
    return path


def ran_note(pid):
    """What is noted of one Claude Code process (ran): {"session": the one it runs, "at": since when}, or {}"""
    try:
        with open(os.path.join(state_dir(), "ran-%s.json" % pid), encoding="utf-8") as f:
            note = json.load(f)
        return note if isinstance(note, dict) else {}
    except (OSError, ValueError):
        return {}


def within_claude_code():
    """Whether this command runs inside a Claude Code session: it was given the session's id, or the process's"""
    return bool(os.environ.get("CLAUDE_CODE_SESSION_ID") or (os.environ.get("CLAUDE_PID") or "").isdigit())


def this_session():
    """The session a command runs inside: (its log, how that is known), or (None, None). Claude Code gives a command
    its session's id (CLAUDE_CODE_SESSION_ID): "env". Without that, its own process id (CLAUDE_PID), and the session
    ctxtree's hooks last noted for that process (ran): "pid"."""
    me = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    if me:
        path = find_session(me)
        return (path, "env") if path else (None, None)
    pid = os.environ.get("CLAUDE_PID") or ""
    noted = str(ran_note(pid).get("session") or "") if pid.isdigit() else ""
    path = find_session(noted) if noted else None
    return (path, "pid") if path else (None, None)


HOW = {"env": "this session, by the id Claude Code gives its commands",
       "pid": "this session, by the Claude Code process it runs in",
       "previous": "the newest session here other than this one"}


def note_session(path, how, why=None):
    """Inside a Claude Code session, which session a command took when none was named, said beside what it prints
    (on stderr): whoever reads the output sees whose it is. Outside one there is nothing to mix up, and nothing said."""
    if within_claude_code():
        print("session: %s (%s: %s)" % (sid_of(path)[:8], how, why or HOW[how]), file=sys.stderr)


def the_session(named=None, previous=False, write=None, none_ok=False):
    """The log of the session a command means: one rule for every command that shows or changes a session. The one
    named. Else, inside a Claude Code session, that session (this_session); `previous` asks for the newest other one
    here, which is also what the card and `resume` are about. Else the newest in this folder. `write`: what the
    command would change, in a few words: a session whose own log can't be found yet is then never swapped for
    another, and the command stops. `none_ok`: None where there is no session at all, in place of stopping."""
    if named:
        return locate(named)
    if not previous:
        path, how = this_session()
        if path:
            note_session(path, how)
            return path
    me, found = os.environ.get("CLAUDE_CODE_SESSION_ID") or "", here()
    if me and write and not previous:
        sys.exit("This session (%s) has no log yet, so there is nothing of it to %s. Name a session, or give "
                 "--previous for the newest other one here." % (me[:8], write))
    if not found:
        if none_ok:
            return None
        sys.exit("No other Claude Code session in this folder." if within_claude_code() else
                 "No Claude Code sessions for this folder. Run it in a project folder, or name a session.")
    note_session(found[0], "previous" if previous else "newest", None if previous else (
        "this session, %s, has no log yet" % me[:8] if me else
        "which session this runs inside could not be told, so the newest in this folder"))
    return found[0]


def recent_paths(days, project=None):
    """Claude Code's session logs in every project, oldest first: those written in the last `days`, or all of them
    (days None)"""
    since = time.time() - days * 86400 if days is not None else 0
    return sorted((p for p in glob.glob(os.path.join(ROOT, "*", "*.jsonl"))
                   if os.path.getmtime(p) >= since and (not project or project in os.path.dirname(p))),
                  key=os.path.getmtime)


def main(argv):
    try:
        fill_gone()
    except OSError:
        pass
    if argv[:1] in (["fill"], ["bench"]):  # taken out in 0.3.0: said to whoever still types one, or has it in a script
        print("The fill was taken out in ctxtree 0.3.0, and the bench that measured it: nothing is added to a message, "
              "and nothing of ctxtree's runs as you send one. The history a question points at is a command away, for "
              "you and for Claude: %s recall \"<the question>\"." % YOU)
        return 0 if argv in (["fill"], ["fill", "off"]) else 1
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    head, rest = __doc__.split("\n\n", 1)
    ap = argparse.ArgumentParser(prog="ctxtree", description=head, epilog=rest,
                                 formatter_class=argparse.RawDescriptionHelpFormatter, usage="ctxtree [COMMAND] [SESSION]")
    ap.add_argument("--version", action="version", version="ctxtree " + __version__)
    sub = ap.add_subparsers(dest="verb", metavar="COMMAND")
    upto = argparse.ArgumentParser(add_help=False)
    upto.add_argument("--upto", help="see the session only as it stood before this turn, such as t29")
    lv = argparse.ArgumentParser(add_help=False)
    lv.add_argument("--level", help="auto, low, medium, high, xhigh, max, or a size such as 30k (tokens)")
    prev = argparse.ArgumentParser(add_help=False)
    prev.add_argument("--previous", action="store_true", help="inside a Claude Code session: the newest session in "
                      "this folder other than that one (with no session named, a command means that one)")
    for verb, parents in (("card", [upto, lv, prev]), ("show", [upto, lv, prev]), ("prime", [upto, lv, prev]),
                          ("levels", [upto, prev])):
        p = sub.add_parser(verb, parents=parents)
        p.add_argument("session", nargs="?")
        if verb == "show":
            p.add_argument("--opening", action="store_true", help="the exact opening message a new session gets")
    p = sub.add_parser("resume", parents=[lv, upto, prev])
    p.add_argument("session", nargs="?")
    p.add_argument("--dry-run", action="store_true", help="write the opening and print the command, but don't start")
    p = sub.add_parser("open", parents=[upto, prev])
    p.add_argument("args", nargs="+", metavar="[SESSION] NODE")
    p.add_argument("--find", metavar="PATTERN", help="only every match in the node, each with the text around it and "
                   "the node it's in: a word or regular expression, case-blind")
    p.add_argument("--around", type=int, default=AROUND, metavar="N",
                   help="with --find, how many characters to show on each side of a match (default %d)" % AROUND)
    p = sub.add_parser("export", parents=[upto, prev], help="the session's tree as JSON, for other tools (FORMAT.md)")
    p.add_argument("session", nargs="?")
    p.add_argument("--json", action="store_true", help="the only form there is; accepted so scripts can say so")
    p.add_argument("--full", action="store_true", help="put each tool call's output in too")
    sub.add_parser("pin", parents=[prev]).add_argument("args", nargs="+", metavar="[SESSION] NODE")
    sub.add_parser("unpin", parents=[prev]).add_argument("args", nargs="+", metavar="[SESSION] NODE")
    p = sub.add_parser("aside", parents=[prev], help="set a wrong turn aside, with what is right instead; alone, list them")
    p.add_argument("args", nargs="*", metavar="[SESSION] [NODE WHY]")
    p.add_argument("--back", metavar="NODE", help="carry it as it was again")
    p = sub.add_parser("erase", parents=[prev], help="take a turn's words out of the log itself, for good")
    p.add_argument("args", nargs="*", metavar="[SESSION] NODE WHY")
    p.add_argument("--yes", action="store_true", help="do it: without this it only says what it would do")
    p.add_argument("--text", action="store_true", help="one exact text (a key, a password) out of every session on "
                   "this machine: typed at a prompt that does not show it, or piped in, never given here")
    sub.add_parser("standing", parents=[prev]).add_argument("session", nargs="?")
    p = sub.add_parser("search", parents=[upto, prev])
    p.add_argument("args", nargs="+", metavar="[SESSION] PATTERN")
    p.add_argument("--here", action="store_true", help="every session in this folder from the last 30 days")
    sub.add_parser("level").add_argument("name", nargs="?")
    p = sub.add_parser("status", parents=[lv, prev])
    p.add_argument("session", nargs="*")
    p.add_argument("--json", action="store_true")
    sub.add_parser("hook")
    p = sub.add_parser("sessions")
    p.add_argument("--days", type=float, default=7)
    p.add_argument("--project")
    p.add_argument("--min", type=float, default=1.0, help="leave out sessions under this many million characters")
    p = sub.add_parser("titles", parents=[prev])
    p.add_argument("session", nargs="?")
    p.add_argument("--model", help="haiku (through your claude command), or ollama:<name> for a model on your Ollama "
                                    "(OLLAMA_HOST); else the `titles` setting, else haiku")
    p.add_argument("--all", action="store_true", help="every session of the last --days, finished stretches only; "
                                                      "with a local model only")
    p.add_argument("--days", type=float, default=1)
    sub.add_parser("statusline")
    sub.add_parser("mcp")
    sub.add_parser("init").add_argument("--write", action="store_true")
    p = sub.add_parser("recall")
    p.add_argument("question", nargs="+")
    p.add_argument("--days", type=int, default=30)
    p = sub.add_parser("folds", help="folds still waiting for their /clear, on this machine")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("health", help="whether ctxtree is hooked up in each session Claude Code runs here now")
    p.add_argument("session", nargs="*", help="these sessions, not every one running")
    p.add_argument("--pid", type=int, help="with one session: the Claude Code process that runs it, if you know it")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("--days", type=float, default=7)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("compact")
    p.add_argument("what", nargs="?", choices=("fold", "summary"))
    p.add_argument("--at", metavar="SIZE", help="with fold: fold by itself once a session's window passes this at a "
                   "turn's end, such as 200k (off: only when a compaction comes)")
    p = sub.add_parser("fold", parents=[prev])
    p.add_argument("session", nargs="?")
    p.add_argument("--note", metavar="FILE", help="the session's own note to carry over (now, decisions, rules, open), "
                   "from a file, or - for stdin")
    p.add_argument("--in-place", action="store_true", help="print the fold that stands in for a compaction's summary "
                   "(for the plugin's compaction hook; exit 3 and nothing unless `compact = fold` is set)")
    p = sub.add_parser("keep", parents=[prev])
    p.add_argument("session", nargs="?")
    p.add_argument("--all", action="store_true", help="every session of this folder")
    p.add_argument("--everywhere", action="store_true", help="with --all: every folder's sessions on this machine")
    p.add_argument("--list", action="store_true", help="what is kept")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("sweep")
    p.add_argument("args", nargs="*", metavar="[clear N... | mute KIND | unmute KIND]")
    p.add_argument("--days", type=float, default=14)
    p.add_argument("--json", action="store_true")
    p.add_argument("--yard", action="store_true", help="every project with recent sessions, one line each")
    p.add_argument("--due", action="store_true", help="the sweeps due across every project, safe now first")
    p = sub.add_parser("mend", parents=[prev])
    p.add_argument("session", nargs="*")
    p.add_argument("--wait", type=float, help=argparse.SUPPRESS)  # the hooks': wait for a fold's rows (mend_wait)
    p.add_argument("--sid", help=argparse.SUPPRESS)  # the session whose note that waiter reads
    p.add_argument("--undo", action="store_true", help="put back what mends wrote in the log (from the journal)")
    p = sub.add_parser("warm", parents=[prev], help="keep-warm's status, which starts nothing; or, with --hours, keep a "
                       "session's prompt cache warm while it sits idle")
    p.add_argument("session", nargs="?", help="that session's status (with --hours: keep it warm)")
    p.add_argument("--hours", help="keep the session warm this long after its last reply (0 or off stops it); without "
                   "--hours or --auto, warm only shows the status")
    p.add_argument("--json", action="store_true", help="the status as JSON")
    p.add_argument("--auto", nargs="?", const="", metavar="HOURS|off",
                   help="how long every session is kept warm after each turn (default 2), or off; alone, says which")
    p.add_argument("--keeper", action="store_true", help=argparse.SUPPRESS)  # the keeper itself (keep_warm)
    p.add_argument("--sid", help=argparse.SUPPRESS)
    p = sub.add_parser("check", parents=[prev])
    p.add_argument("session", nargs="*")
    p.add_argument("--all", action="store_true")
    p.add_argument("--days", type=float, default=7)
    if argv and not argv[0].startswith("-") and argv[0] not in sub.choices:
        argv = ["card"] + list(argv)  # ctxtree <session>: that session's card
    a = ap.parse_args(argv)

    if a.verb == "hook":
        try:
            out = hook(json.loads(sys.stdin.read() or "{}"))
        except Exception:  # noqa: BLE001 - a hook must never get in the way of a session starting
            out = None
        if out:
            print(json.dumps(out))
        return 0
    if a.verb == "warm":
        return warm_command(a)
    if a.verb == "keep":
        days = cleanup_days()
        if a.list:
            rows = kept_list()
            if a.json:
                print(json.dumps(rows))
            elif not rows:
                print("Nothing is kept yet. `%s keep` keeps this folder's newest session; `%s keep --all` all of them." % (YOU, YOU))
            for m in rows if not a.json else []:
                print("%s  %s  %s to %s  %d turns  %s kept in %s  %s%s" % (
                    str(m.get("name"))[:8], short(m.get("cwd") or "?", 40), stamp(m.get("start")), stamp(m.get("end")),
                    m.get("turns") or 0, megabytes(m.get("bytes") or 0), megabytes(m["packed"]),
                    "Claude Code still has its log" if m["live"] else "its own log is gone: it opens from here",
                    ("\n          " + m["said"]) if m.get("said") else ""))
            return 0
        if a.all:
            paths = [p for p in glob.glob(os.path.join(ROOT, "*", "*.jsonl")) if os.path.getsize(p) > 2000] \
                if a.everywhere else here(agents=("claude",))
        else:
            paths = [the_session(a.session, a.previous)]
            if agent_of(paths[0]) != "claude":  # an archive is found again by a Claude Code session's id
                sys.exit("`%s keep` keeps Claude Code's sessions, whose logs Claude Code deletes; this one is %s's."
                         % (YOU, agent_of(paths[0])))
        done = [keep(p) for p in sorted(paths, key=os.path.getmtime)]
        cut_off_gone(time.time())
        fresh = [m for m, made in done if made]
        if a.json:
            print(json.dumps([dict(m, written=made) for m, made in done]))
            return 0
        if not done:
            print("No sessions here to keep.")
            return 0
        if len(done) == 1:
            m, made = done[0]
            print("%s %s (%s, %s to %s, %d turns): %s%s." % (
                "Kept" if made else "Already kept, and unchanged since:", str(m.get("name"))[:8], short(m.get("cwd") or "?", 40),
                stamp(m.get("start")), stamp(m.get("end")), m.get("turns") or 0, megabytes(m.get("bytes") or 0),
                " in %s, at %s" % (megabytes(m["packed"]), short(m["archive"], 100)) if made else ""))
        else:
            print("Kept %d session%s%s: %s in %s, in %s." % (
                len(fresh), "s"[:len(fresh) != 1], " (%d more were kept already and are unchanged)" % (len(done) - len(fresh))
                if len(done) > len(fresh) else "", megabytes(sum(m.get("bytes") or 0 for m in fresh)),
                megabytes(sum(m["packed"] for m in fresh)), short(kept_dir(), 100)))
        print("Claude Code deletes a session's log %s after it was last written (cleanupPeriodDays). What is kept "
              "stays, and still opens by its id: `%s show <id>`, `open`, `search`, `resume`. `%s keep --list` shows it."
              % ("%g days" % days if days else "as soon as it ends", YOU, YOU))
        return 0
    if a.verb == "folds":
        rows = folds_waiting(went=True)
        if a.json:
            print(json.dumps(rows))
        elif not rows:
            print("No fold is waiting for a /clear.")
        for r in rows if not a.json else []:
            print("%s  %s  folded %s, waiting for /clear in it%s" % (r["session"][:8], short(r["cwd"] or "?"),
                  ago(time.time() - r["folded_at"]), ("\n          NOW: " + one_line(r["now"], 110)) if r["now"] else ""))
        return 0
    if a.verb == "health":
        if a.pid is not None and len(a.session) != 1:
            sys.exit("--pid goes with one session: the Claude Code process that runs it")
        rows = health(a.session, pid=a.pid)
        if a.json:  # the answer is in what is printed: a check reads "ok" and "problems"
            print(json.dumps(rows))
            return 0
        if not rows:
            print("No Claude Code session is running on this machine that ctxtree can see.")
        for r in rows:
            print(health_said(r))
        return 0 if all(r["ok"] for r in rows) else 1
    if a.verb == "status":
        level = level_in_force(a.level)
        paths = [p for p in map(find_session, a.session) if p] if a.session else \
            [p for p in [the_session(previous=a.previous, none_ok=True)] if p]
        rows = [status_of(p, level) for p in paths]
        if not rows and not a.json:
            print("No %sClaude Code session in this folder to say anything about." % ("other " if a.previous else ""))
        if a.json:
            print(json.dumps(rows))
        for r, p in zip(rows, paths) if not a.json else []:
            left = r["last"] + r["ttl"] - time.time()
            print("%s  %-16s  %s  window %dk%s" % (
                r["session"][:8], os.path.basename(r["cwd"] or "?")[:16],
                "warm %dm" % (left // 60 + 1) if left > 0 else "went cold %s" % ago(-left),
                r["window"] // 1000, "  $%.2f to reopen, $%.2f fresh" % (r["cold_usd"], r["fresh_usd"])
                if left <= 0 and r["cold_usd"] is not None and r["fresh_usd"] is not None else ""))
            if r["compact_why"] == "hooks-stale":
                print("          its Claude Code read its hooks before ctxtree's last changed, so it can't fold in "
                      "place: %s" % restart_line(r["session"], p))
        return 0
    if a.verb == "search" and a.here:
        print("\n".join(filter(None, [pattern_rx(a.args[-1])[1], search_here(os.getcwd(), a.args[-1])])))
        return 0
    if a.verb == "mcp":
        mcp(sys.stdin, sys.stdout)
        return 0
    if a.verb == "init":
        print(init(os.getcwd(), a.write))
        return 0
    if a.verb == "recall":
        print(recall(os.getcwd(), " ".join(a.question), a.days))
        return 0
    if a.verb == "sessions":
        level = level_in_force()
        print("Opening at level %s. words: every turn folded, as a share of the whole history." % level)
        print("%-8s  %-16s  %-12s  %5s  %8s  %7s  %7s  %7s" %
              ("session", "folder", "last", "turns", "history", "words", "window", "opening"))
        shown = 0
        for path in recent_paths(a.days, a.project):
            s = Session(path)
            if s.chars < a.min * 1e6 or not s.turns:
                continue
            print("%-8s  %-16s  %-12s  %5d  %7.1fM  %6.1f%%  %6dk  %6.1fk" % (
                s.id[:8], os.path.basename(s.cwd or "?")[:16], stamp(os.path.getmtime(path)), len(s.turns),
                s.chars / 1e6, 100 * len(fold(s, None)[0]) / s.chars, s.window / 1e3,
                len(prime(s, tokens_for(level, s)[1])[0]) / (CHARS * 1000)))
            shown += 1
        if not shown:
            print("(none yet: no session in the last %d days has a history over %gM characters)" % (a.days, a.min))
        return 0
    if a.verb == "level":
        if a.name:
            try:
                budget(a.name)
            except ValueError as e:
                sys.exit(str(e))
            config_set("level", a.name, "ctxtree: how much the opening message holds. auto, low, medium, high, xhigh, "
                                        "max or a size such as 30k.")
            print(slider(a.name))
            print("Saved in %s. --level or CTXTREE_LEVEL still win for one run." % short(config_path(), 120))
        else:
            level = level_in_force()
            source = "CTXTREE_LEVEL" if os.environ.get("CTXTREE_LEVEL") else \
                short(config_path(), 120) if os.path.exists(config_path()) else "the default"
            found = the_session(none_ok=True)
            s = Session(found) if found else None
            print(slider(level, s))
            if s is not None:
                print("\nWhat each would hold for the session here (%s):\n%s" % (s.id[:8], levels_table(s, level)))
            print("\nFrom %s. Change it with: %s level <%s|30k>" % (source, YOU, "|".join(NAMES)))
        return 0
    if a.verb == "statusline":
        try:
            print(statusline(json.loads(sys.stdin.read() or "{}")))
        except Exception:  # noqa: BLE001 - a status line must never show an error
            print("")
        return 0
    if a.verb == "report":
        r = report(a.days)
        print(json.dumps(r) if a.json else say_report(r))
        if not a.json and not r["spend_usd"] and not r.get("last_use"):
            print('Using Codex CLI? From a project folder, search your local history with %s recall "your question".'
                  % YOU)
        return 0
    if a.verb == "aside":
        print(masked(aside_command(a.args, a.back, a.previous)))
        return 0
    if a.verb == "erase":
        if a.text:
            if a.args:
                sys.exit("the text is never given on the command line (the shell keeps it, and so would a session's "
                         "log): run `%s erase --text` and type or paste it at the prompt, or pipe it in" % YOU)
            return erase_text_command(a.yes)
        print(masked(erase_command(a.args, a.yes, a.previous)))
        return 0
    if a.verb == "fold":
        if a.in_place and not fold_compactions():  # asked at every compaction: say no before reading the log
            return 3
        # run inside a session, it folds that very session
        path = the_session(a.session, a.previous, write=None if a.in_place else "fold", none_ok=a.in_place)
        if path is None:
            return 3
        s = Session(path)
        if a.in_place:  # asked by the plugin as a compaction starts: the text only, nothing marked
            if not s.turns:
                return 3
            print(fold_in_place(s, budget(level_in_force(), s)))
            return 0
        note = None
        if a.note:
            note = sys.stdin.read() if a.note == "-" else open(a.note, encoding="utf-8").read()
        opening, block = fold_for_clear(s, s.cwd or os.getcwd(), note=note)  # the folder the /clear hook will be told
        print("Folded %s (%d turns, %dk tokens). After /clear in it, the new session starts with what follows (%d "
              "characters, what a hook can hold), and the whole folded view is a read away: %s\n" % (
                  s.id[:8], len(s.turns), s.window // 1000, len(block), short(opening, 120)))
        print(block)
        print("\nNow type /clear in that session. The fold waits for it, overnight too (up to %d days); until then, "
              "this folder's sessions say a fold is waiting." % FOLD_DAYS)
        return 0
    if a.verb == "compact":
        if a.what:
            config_set("compact", a.what, "ctxtree: compact = fold answers a compaction with the session's own fold, its "
                                          "newest messages whole after it, in place of a summary (the plugin's hooks module).")
        if a.at:
            if a.what != "fold" or not re.fullmatch(r"off|\d+(\.\d+)?[kKmM]?", a.at):
                sys.exit("--at goes with fold, and takes a size in tokens such as 200k, or off: %s compact fold --at 200k" % YOU)
            config_set("fold_at", a.at, "ctxtree: fold_at = 200k folds a session by itself once its window passes that "
                                        "size at a turn's end (with compact = fold; the plugin's hooks module).")
        on = fold_compactions()
        print("A compaction leaves %s%s." % (
            "the session's fold, its newest messages whole after it: no summary, no model call, every turn still opens"
            if on else "Claude Code's summary, as it always did, and Claude is told the dropped turns still open",
            " (CTXTREE_COMPACT)" if os.environ.get("CTXTREE_COMPACT") else ""))
        if a.what == "fold" or (on and not a.what):
            print("It works where Claude Code runs the plugin's hooks module (it did on 2.1.327 and later; older ones "
                  "compact as before), and a session already running takes it up when its next turn ends. A Claude Code "
                  "that began before ctxtree 0.2.19 holds the module that read this once, at its start: restart it once "
                  "(/exit, then `%s resume`). `%s status --json` says \"compact\": \"fold\" for a session it holds in. "
                  "%s compact summary turns it off." % (YOU, YOU, YOU))
            at = fold_at()
            print("A session also folds by itself once its window passes %dk tokens at the end of a turn%s. One left "
                  "until its cache has lapsed folds too, from %dk: its next request would write the whole window to "
                  "the cache again, so the fold costs nothing more. It shows as a /compact nobody typed, and says "
                  "why. `%s compact fold --at off` leaves both to when a compaction comes." % (
                      at // 1000, " (CTXTREE_FOLD_AT)" if os.environ.get("CTXTREE_FOLD_AT") else "", at // 2000, YOU)
                  if at else "It folds when a compaction comes: Claude Code's own at its limit, or /compact. To have a "
                  "session fold by itself as it grows: `%s compact fold --at 200k` (its window, in tokens, at a turn's "
                  "end)." % YOU)
        elif not a.what:
            print("%s compact fold changes that." % YOU)
        return 0
    if a.verb == "sweep":
        if a.args:
            if a.args[0] not in ("clear", "mute", "unmute") or len(a.args) < 2:
                sys.exit("sweep takes: clear N..., mute KIND or unmute KIND")
            print(sweep_act(os.getcwd(), a.args[0], a.args[1:]))
            return 0
        if a.yard or a.due:
            y = sweep_yard(days=a.days)
            if a.due and a.json:
                y = dict(y, projects=[p for p in y["projects"] if p.get("due")])
            print(json.dumps(y) if a.json else say_due(y) if a.due else say_yard(y))
            return 0
        r = sweep(days=a.days)
        if not a.json:  # a tool reading the field is not the person sweeping: `clear 2` keeps meaning the 2 they saw
            remember_sweep(r)
        print(json.dumps(r) if a.json else say_sweep(r))
        return 0
    if a.verb == "mend":
        if a.wait is not None:
            mend_wait(a.session[0], a.wait, a.sid)
            return 0
        bad = 0
        for path in [locate(x) for x in a.session] or [the_session(previous=a.previous)]:
            try:
                r = mend_undo(path) if a.undo else fold_mend(path)
            except (OSError, ValueError) as ex:
                r, bad = None, bad + 1
                print("%s  %s" % (short(path, 60), ex))
                continue
            if a.undo:
                sid = os.path.basename(path)[:-len(".jsonl")]
                if r and isinstance(inplace(sid).get("mend"), int):
                    inplace_note(sid, mend=None, folds=None)  # no hook mends it again
                print("%s  %s" % (sid[:8], "%d value%s put back as %s before %s mended" % (
                    r, "" if r == 1 else "s", "it was" if r == 1 else "they were", "it was" if r == 1 else "they were")
                    if r else "nothing to put back: the journal has no mend of this log in force"))
                continue
            print("%s  %s" % (os.path.basename(path)[:8], "no compaction: nothing to mend" if r is None else
                              "fold of %s: %d tool result%s linked to the kept call, %d kept repl%s given an id of "
                              "%s own%s" % (stamp(r["at"]), r["links"], "" if r["links"] == 1 else "s", r["ids"],
                                            "y" if r["ids"] == 1 else "ies", "its" if r["ids"] == 1 else "their",
                                            "; %d link%s left (no kept call to point at)" % (
                                                r["left"], "" if r["left"] == 1 else "s") if r["left"] else "")))
        return 1 if bad else 0
    if a.verb == "check":
        paths = recent_paths(a.days) if a.all else [locate(x) for x in a.session] or [the_session(previous=a.previous)]
        bad = 0
        for path in paths:
            s = Session(path)
            r = check(s)
            lost = r["missing_calls"] + r["unopened_results"] + r["wrong_results"] + r["agent_lost"]
            bad += lost > 0
            if lost or not a.all:
                print("%s  %d calls, %d results: %d calls missing, %d results that don't open, %d that open wrong%s"
                      % (s.id[:8], r["calls"], r["results"], r["missing_calls"],
                         r["unopened_results"], r["wrong_results"], "" if not r["agents"] else
                         "; %d subagent%s with %d calls: %d that don't open or open wrong%s" % (
                             r["agents"], "" if r["agents"] == 1 else "s", r["agent_calls"], r["agent_lost"],
                             ", %d not started by a call here" % r["agents_unlinked"] if r["agents_unlinked"] else "")))
        print("%d of %d sessions lossless" % (len(paths) - bad, len(paths)))
        return 1 if bad else 0

    rest = None
    if a.verb == "titles" and a.all:
        model = titles_model(a.model)
        if not model.startswith("ollama:"):
            sys.exit("titles --all names every session's stretches, so it runs only with a local model, which spends no "
                     "tokens: --model ollama:<name>, or `titles = ollama:<name>` in %s" % config_path())
        try:
            named, stretches, failed = titles_all(recent_paths(a.days), model)
        except ConnectionError as e:
            sys.exit("titles --all: %s didn't answer at %s (%s)" % (model, os.environ.get("OLLAMA_HOST") or
                                                                  "127.0.0.1:11434", e))
        print("Named %d stretch%s of work in %d session%s, by %s%s." % (
            stretches, "" if stretches == 1 else "es", named, "" if named == 1 else "s", model,
            "; %d failed (%s)" % (len(failed), ", ".join(failed[:6])) if failed else ""))
        return 0
    if a.verb in ("open", "search", "pin", "unpin"):
        if len(a.args) > 2:
            sys.exit("give at most a session and a %s" % ("pattern" if a.verb == "search" else "node"))
        session, rest = (a.args[0], a.args[1]) if len(a.args) == 2 else (None, a.args[0])
    else:
        session = getattr(a, "session", None)
    if a.verb in (None, "card") and session is None and not here():
        # The card has nothing to say yet; that isn't an error (and /ctxtree:where would fail on one)
        print(first_run())
        return 0
    # the card and resume are about the session to go back to: inside a session, the one before it. Every other
    # command here shows or changes a session, and inside one means that one
    back = a.verb in (None, "card", "resume")
    inside = session is None and within_claude_code()
    s = Session(the_session(session, back or getattr(a, "previous", False),
                            write={"pin": "pin in", "unpin": "unpin in"}.get(a.verb)))
    if getattr(a, "upto", None):
        m = re.fullmatch(r"t(\d+)", a.upto)
        if not m:
            sys.exit("--upto takes a turn, such as t29")
        s.turns = s.turns[:int(m.group(1)) - 1]
    if a.verb in (None, "card"):
        print(card(s, level_in_force(getattr(a, "level", None)), live(), named=session is not None or inside,
                   before=inside))
    elif a.verb == "resume":
        return resume(s, tokens_for(a.level, s)[1], a.dry_run, a.upto, level_in_force(a.level))
    elif a.verb == "export":
        print(json.dumps(export(s, full=a.full, upto=a.upto), ensure_ascii=False))
    elif a.verb == "show" and not a.opening:
        print(masked(fold(s, tokens_for(a.level, s)[1])[0]))
    elif a.verb in ("show", "prime"):
        print(masked(prime(s, tokens_for(a.level, s)[1])[0]))
    elif a.verb == "levels":
        print(levels_table(s, level_in_force()))
        if not a.upto:
            print("Its window held %dk tokens at the last reply: what reopening it cold reads in again."
                  % (s.window // 1000))
    elif a.verb == "search":
        note = pattern_rx(rest)[1]
        print("\n".join(filter(None, [note, masked("\n".join(search(s, rest))) or "nothing matches"])))
    elif a.verb in ("pin", "unpin"):
        if s.find(rest) is None:
            sys.exit("no node %r: try e1 (a stretch of work), t1 (a turn) or t1.1 (a tool call)" % rest)
        pins = [p for p in load_pins(s.id) if p != rest] + ([rest] if a.verb == "pin" else [])
        save_pins(s.id, pins)
        if a.verb == "pin":
            print("Pinned %s in %s: it is put back after every compaction and carried in every opening." % (rest, s.id[:8]))
        print("Pinned now: %s" % (", ".join(pins) or "nothing"))
    elif a.verb == "standing":
        print(masked(standing(s, chars=10 ** 9)) or "Nothing yet: no words of yours, no pins, no files edited.")
    elif a.verb == "titles":
        model = titles_model(a.model)
        if not model.startswith("ollama:") and not shutil.which("claude"):
            sys.exit("titles asks Claude through your claude command, and it isn't on your PATH")
        titles, new, usage = make_titles(s, model=model)
        print("Named %d stretch%s of work (%d named in all)%s." % (
            new, "" if new == 1 else "es", len(titles), ", with %dk tokens in and %d out on Haiku" % (
                (usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)
                 + usage.get("cache_read_input_tokens", 0)) // 1000, usage.get("output_tokens", 0)) if usage else ""))
        for i, ep in enumerate(s.episodes(), 1):
            print(episode_line(i, ep, titles.get(span(ep))))
    else:
        out = find_in(s, rest, a.find, a.around) if a.find is not None else open_node(s, rest)
        if out is None:
            sys.exit("no node %r: try e1 (a stretch of work), t1 (a turn) or t1.1 (a tool call)" % rest)
        print(out)
    return 0


def statusline(info, now=None):
    """One line for Claude Code's status line, from the JSON it passes: how long the cache stays warm, and near the end
    what each way back will cost. Reads nothing while there's time left, since a status line runs often."""
    now = now or time.time()
    cache = info.get("prompt_cache") if isinstance(info.get("prompt_cache"), dict) else {}
    expires, tokens = cache.get("expires_at"), cache.get("recache_tokens_if_cold")
    if not expires or not tokens:
        return ""
    left = expires - now
    if left > 600:
        return "cache warm %dm" % (left // 60)
    model = info.get("model")
    model = model.get("id") if isinstance(model, dict) else model
    write, path = WRITE.get(model), info.get("transcript_path") or ""
    back = "$%.2f" % (tokens * write / 1e6) if write else "%dk tokens" % (tokens // 1000)
    fresh = ""
    if write and os.path.exists(path):
        f = start_tokens(os.path.dirname(path)) + opening_tokens(path, level_in_force())
        fresh = ", /clear starts fresh for $%.2f" % (f * write / 1e6)
    if left > 0:
        return "cache goes cold in %dm: then %s to reopen%s" % (left // 60 + 1, back, fresh)
    return "cache cold: %s to reopen%s" % (back, fresh)


def history_refs(paths, index=None):
    """Each log, its id and the reference to give open. Codex sessions started close together can share the first
    eight characters. Open looks across all folders (Claude Code first), even at logs this search left out."""
    names = None
    claude = Counter(os.path.basename(p)[:8] for p in glob.iglob(os.path.join(ROOT, "*", "*.jsonl")))
    for path in paths:
        if agent_of(path) != "codex":
            sid = sid_of(path)
            yield path, sid, sid if claude[sid[:8]] > 1 else sid[:8]
            continue
        if names is None:  # one snapshot per search, shared by all hits
            if index is None:
                index = codex_index(include_pending=True)
            names = {p: os.path.basename(p) for p in index}
        sid = (index.get(path) or {}).get("id") or sid_of(path)
        prefix = sid[:8]
        # Codex.find matches anywhere in a rollout's name, including the end of another id.
        shared = prefix in claude or any(prefix in name for p, name in names.items() if p != path)
        yield path, sid, sid if shared else prefix


def history_scope(count, total):
    return "Only the newest %d of %d eligible sessions included.\n" % (count, total) if count < total else ""


def search_here(cwd, pattern, days=30):
    """Every session in a folder from the last `days` (Claude Code's and the Codex CLI's), newest first, searched;
    each hit names its session and node"""
    recent = [p for p in here(cwd, AGENTS) if os.path.getmtime(p) > time.time() - days * 86400]
    paths = recent[:15]
    hits = []
    for path, _, ref in history_refs(paths):
        hits += ["%s %s" % (ref, h) for h in search(Session(path), pattern, most=20)
                 if not h.startswith("…")]
    result = "\n".join(hits[:60]) + ("\n… and %d more" % (len(hits) - 60) if len(hits) > 60 else "")
    return history_scope(len(paths), len(recent)) + masked(result or "nothing matches")


AGENTS_LINE = ("When asked about earlier work in this project that you can't see (a decision and its reason, what "
               "failed and why, a number, a file or a name), call ctxtree's recall tool with the question, or run "
               "`ctxtree recall \"<the question>\"`, before answering; open a node it names for the exact words.")


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def init(cwd, write=False):
    """Set ctxtree up for each agent found on this machine, and for the project in `cwd`: what to do, or (with write)
    what was done. Only Codex's config and the project's AGENTS.md are ever written, and only with write."""
    server = ["ctxtree", "mcp"] if shutil.which("ctxtree") else ["uvx", "ctxtree", "mcp"] if shutil.which("uvx") \
        else ["npx", "-y", "ctxtree", "mcp"]
    out = []
    if shutil.which("claude") or os.path.isdir(os.path.dirname(ROOT)):
        out.append("Claude Code: the plugin brings the fold, the skills and the hooks (a session carried over a /clear "
                   "or a compaction, with its history a search away):\n  /plugin install ctxtree --marketplace "
                   "ctxtree/ctxtree")
    codex_home = os.path.dirname(CODEX)
    if shutil.which("codex") or os.path.isdir(codex_home):
        config = os.path.join(codex_home, "config.toml")
        block = '[mcp_servers.ctxtree]\ncommand = "%s"\nargs = %s\n' % (server[0], json.dumps(server[1:]))
        if "[mcp_servers.ctxtree]" in read_text(config):
            out.append("Codex: ctxtree's MCP server is in %s already." % short(config))
        elif write:
            os.makedirs(codex_home, exist_ok=True)
            with open(config, "a", encoding="utf-8") as f:
                f.write(("\n" if read_text(config).strip() else "") + block)
            out.append("Codex: added ctxtree's MCP server (recall, search, open) to %s." % short(config))
        else:
            out.append("Codex: add ctxtree's MCP server (recall, search, open) to %s:\n  %s"
                       % (short(config), block.strip().replace("\n", "\n  ")))
    out.append("Any other MCP client (Cursor, Gemini CLI, Claude Desktop...): a stdio server, run as `%s`."
               % " ".join(server))
    rules = os.path.join(cwd, "AGENTS.md")
    if AGENTS_LINE in read_text(rules):
        out.append("This project's AGENTS.md says when to call recall already.")
    elif write:
        with open(rules, "a", encoding="utf-8") as f:
            f.write(("\n" if read_text(rules).strip() else "") + AGENTS_LINE + "\n")
        out.append("Added to this project's AGENTS.md, which Codex and others read: when to call recall.")
    else:
        out.append("This project's AGENTS.md (Codex and others read it), a line saying when to call recall:\n  "
                   + AGENTS_LINE)
    if not write:
        out.append("`%s init --write` makes the Codex and AGENTS.md changes; nothing else is written." % YOU)
    return "\n\n".join(out)


RECALL_SESSIONS = 30  # up to this many sessions, newest first: a tool call can wait a moment


def recall(cwd, question, days=30, now=None):
    """The history a question points at, from a folder's sessions of every agent in the last `days` (not the ones a
    program ran): the best-matching excerpts, each naming its session and node. For any agent, through the MCP tool
    or `ctxtree recall`."""
    now = now or time.time()
    recent = [p for p in here(cwd, AGENTS) if os.path.getmtime(p) >= now - days * 86400]
    # Reuse the same Codex index to exclude programs and label the remaining sessions.
    index = codex_index(include_pending=True) if any(agent_of(p) == "codex" for p in recent) else {}
    eligible = [p for p in recent if not (index[p].get("machine") if index.get(p) else run_by_program(p))]
    paths = eligible[:RECALL_SESSIONS]
    scope = history_scope(len(paths), len(eligible))
    sources = {}
    blocks, _ = recall_from(session_nodes(paths, index, sources), question, sources=sources)
    if not blocks:
        return scope + ("Nothing in this folder's sessions matched well enough (%d searched in the last %d days). "
                        "The search tool takes a word or a regular expression." % (len(paths), days))
    codex = sum(agent_of(p) == "codex" for p in paths)
    header = ("From %d session%s in %s%s, the last %d days, ranked by relevance. "
              "Open the session and node to check the original words and any later corrections."
              % (len(paths), "s"[:len(paths) != 1], short(os.path.abspath(cwd)),
                 " (%d of them Codex's)" % codex if codex else "", days))
    return scope + masked(header + "\n\n" + "\n\n".join(blocks))


MCP_TOOLS = [
    {"name": "recall", "description": "What earlier work in this project says about a question: the best-matching "
     "excerpts from the folder's past sessions (Claude Code's and the Codex CLI's, the last 30 days), each starting "
     "with its session and node. For Codex worker threads or program runs use search. "
     "Call it before answering about earlier work you can't see: a decision and its "
     "reason, what failed and why, a number, a file or a name. Open a node with the open tool for the exact words.",
     "inputSchema": {"type": "object", "required": ["question"], "properties": {
         "question": {"type": "string", "description": "the question, in plain words"},
         "folder": {"type": "string", "description": "the project folder; the server's own folder if left out"}}}},
    {"name": "search", "description": "Search a folder's sessions (Claude Code's and the Codex CLI's) from the last 30 "
     "days, word for word, "
     "including turns that were compacted away. Each hit starts with its session's id and node; open a node with the "
     "open tool.", "inputSchema": {"type": "object", "required": ["pattern"], "properties": {
         "pattern": {"type": "string", "description": "a word or regular expression"},
         "folder": {"type": "string", "description": "the project folder; the server's own folder if left out"}}}},
    {"name": "open", "description": "One part of a session, word for word: e3 a stretch of work, t12 a turn, t12.3 one tool "
     "call with its full input and output. With find, only every match in it, each with the text around it and the "
     "node it's in, for a node too big to read whole.", "inputSchema": {
         "type": "object", "required": ["session", "node"], "properties": {
         "session": {"type": "string", "description": "a session id, or its first 6 or more characters"},
         "node": {"type": "string", "description": "e3, t12 or t12.3; typed for all the user typed, typed.2 its next page"},
         "find": {"type": "string", "description": "a word or regular expression, case-blind"},
         "around": {"type": "integer", "description": "with find, characters shown on each side (default 200)"}}}},
    {"name": "show", "description": "A session folded: a map of its work, then its last turns word for word. The newest "
     "session in the folder if no session is given.", "inputSchema": {"type": "object", "properties": {
         "session": {"type": "string"}, "folder": {"type": "string"},
         "opening": {"type": "boolean", "description": "the exact opening message a new session would get"}}}},
    {"name": "report", "description": "How often cold sessions were reopened lately, and what "
     "that cost at list price.", "inputSchema": {"type": "object", "properties": {"days": {"type": "number"}}}},
]


def session_id(value):
    """A session as an MCP client names it: an id or its start, never a path, so a client can't point it at other files"""
    value = str(value or "")
    if not re.fullmatch(r"[0-9A-Za-z-]{6,64}", value):
        raise ValueError("give a session id, or its first 6 or more characters")
    return value


def mcp_call(name, args):
    if name == "recall":
        return recall(args.get("folder") or os.getcwd(), str(args.get("question") or ""))
    if name == "search":
        return "\n".join(filter(None, [pattern_rx(args["pattern"])[1],
                                        search_here(args.get("folder") or os.getcwd(), args["pattern"])]))
    if name == "open":
        s = Session(locate(session_id(args["session"])))
        out = find_in(s, args["node"], str(args["find"]), int(args.get("around") or AROUND)) \
            if args.get("find") is not None else open_node(s, args["node"])
        if out is None:
            raise ValueError("no node %r: try e1 (a stretch of work), t1 (a turn) or t1.1 (a tool call)" % args["node"])
        return out
    if name == "show":
        found = [locate(session_id(args["session"]))] if args.get("session") else here(args.get("folder"), AGENTS)
        if not found:
            raise ValueError("no sessions for that folder")
        s = Session(found[0])
        tokens = budget(level_in_force(), s)
        return masked(prime(s, tokens)[0] if args.get("opening") else fold(s, tokens)[0])
    if name == "report":
        return say_report(report(float(args.get("days") or 7)))
    raise ValueError("no tool %r" % name)


def mcp(stdin, stdout):
    """ctxtree as an MCP server on stdio: recall, search, open, show and report. A tool that fails answers with an error; the
    server keeps going."""
    for line in stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict) or msg.get("id") is None:
            continue  # a notification: nothing to answer
        method, params = msg.get("method"), msg.get("params") or {}
        if method == "initialize":
            result = {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "ctxtree", "version": __version__}}
        elif method == "tools/list":
            result = {"tools": MCP_TOOLS}
        elif method == "tools/call":
            try:
                text, failed = mcp_call(params.get("name"), params.get("arguments") or {}), False
            except (SystemExit, ValueError, KeyError, OSError, re.error) as e:
                text, failed = str(e) or type(e).__name__, True
            result = {"content": [{"type": "text", "text": text}], "isError": failed}
        elif method == "ping":
            result = {}
        else:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"],
                                     "error": {"code": -32601, "message": "no method %s" % method}}) + "\n")
            stdout.flush()
            continue
        stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}) + "\n")
        stdout.flush()


LOOK_VERBS = ("search", "open", "show")
OPENING = "folded view of an earlier session"  # the first words resume gives Claude Code
HEREDOC = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?)([^\n]*)\n.*?\n\s*\2[ \t]*(?=\n|$)", re.S)


def lookups_in(command):
    """The ctxtree search, open and show a shell command runs; not those it only mentions, in a heredoc, a quoted
    string, a commit message or an echo"""
    text = HEREDOC.sub(lambda m: m.group(3), command)
    text = re.sub(r"'[^']*'", "''", text)
    text = re.sub(r'"[^"$`]*"', '""', text)  # a double-quoted string with no $( in it runs nothing
    found = []
    for part in re.split(r"\$\(|`|&&|\|\||[;|&\n()]", text):
        words = part.split()
        while words and (re.match(r"[A-Za-z_]\w*=", words[0]) or words[0] in ("time", "exec", "command", "nohup", "env")):
            words.pop(0)
        if not words:
            continue
        first, rest = os.path.basename(words[0].strip('"')), words[1:]
        if re.fullmatch(r"python[0-9.]*|py", first):
            rest = rest[1:] if rest[:1] == ["-3"] else rest
            if not rest or os.path.basename(rest[0].strip('"')) != "ctxtree.py":
                continue
            rest = rest[1:]
        elif first in ("npx", "uvx", "bunx", "pipx"):
            if first == "pipx":
                if rest[:1] != ["run"]:
                    continue
                rest = rest[1:]
            while rest and rest[0].startswith("-"):
                if rest.pop(0) in ("--spec", "--package", "-p", "--from") and rest:
                    rest.pop(0)
            if not rest or not re.fullmatch(r"ctxtree(?:[@=][\w.\-=]*)?", rest[0]):
                continue
            rest = rest[1:]
        elif first not in ("ctxtree", "ctxtree.py"):
            continue
        if rest and rest[0] in LOOK_VERBS:
            found.append(rest[0])
    return found


def lookups_of(name, args):
    """The ctxtree lookups one tool call makes: from the shell, or through ctxtree's MCP server"""
    if name == "Bash":
        return lookups_in(str((args or {}).get("command") or ""))
    if name.startswith("mcp__") and "ctxtree" in name:
        verb = name.rsplit("__", 1)[-1]
        return [verb] if verb in LOOK_VERBS else []
    return []


CARRY = 200000  # tokens: what a window holds above this is counted as carried (a fold starts one over far below it)
CARRY_FRESH = 50000  # tokens a session starts from after a fold, about: its start, the map and the last turns


def report(days=7, root=None, now=None, only=None):
    """Every time a session was picked up after its cache had cooled, over the last `days`: how often, what re-caching
    cost against reading a warm cache, and the share of all usage that was, at list price. A cache lapsed when a reply
    came after the cache's life (an hour if the last write asked for one, else 5 minutes) and read much less from it
    than the reply before had left there."""
    now, root = now or time.time(), root or ROOT
    since = now - days * 86400
    spend, lapses = 0.0, []
    unpriced = Counter()  # replies by a model it has no list prices for, by model: in none of the sums below
    # the size carried: every reply reads its whole window again, so the part above CARRY is paid for at each one
    carry = {"over": CARRY, "replies": 0, "above": 0, "usd": 0.0, "fold_usd": 0.0, "sizes": []}
    # whether agents look back: ctxtree search, open and show run per session, and when
    look = {"sessions": 0, "looked": 0, "lookups": 0, "by": dict.fromkeys(LOOK_VERBS, 0), "from_opening": 0,
            "from_opening_looked": 0, "compacted": 0, "compacted_looked": 0}
    newest = None  # the last use at all, said when the window has none
    for path in glob.glob(os.path.join(only, "*.jsonl") if only else os.path.join(root, "*", "*.jsonl")):  # only: one folder's
        newest = max(newest or 0, os.path.getmtime(path))
        if os.path.getmtime(path) < since:
            continue
        replies, order, folder, after_compact = {}, [], None, False
        active, opened, compacted, looked, looked_after = False, False, False, 0, 0
        cut = None  # when the last compaction was: a reply it kept is written again after it, with its old time
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"assistant"' not in line and '"compact_boundary"' not in line and OPENING not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict) or e.get("isSidechain"):
                    continue
                if isinstance(e.get("cwd"), str) and not folder:
                    folder = os.path.basename(e["cwd"].rstrip("/"))
                if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
                    after_compact = compacted = True
                    cut = when(e)
                    continue
                m = e.get("message") if isinstance(e.get("message"), dict) else {}
                if e.get("type") == "user":  # a message typed to Claude, not a tool's output that quotes the words
                    opened = opened or (isinstance(m.get("content"), str) and OPENING in m["content"])
                    continue
                if e.get("type") != "assistant":
                    continue
                t = when(e)
                if t is not None and t >= since:
                    active = True
                    for c in m.get("content") if isinstance(m.get("content"), list) and not (cut and t < cut) else []:
                        if isinstance(c, dict) and c.get("type") == "tool_use":
                            for verb in lookups_of(str(c.get("name") or ""), c.get("input")):
                                look["by"][verb] += 1
                                looked += 1
                                looked_after += compacted
                mid = m.get("id") or e.get("uuid")
                if mid not in replies:
                    replies[mid] = {"t": when(e), "usage": {}, "model": None, "compacted": after_compact}
                    after_compact = False
                    order.append(mid)
                if isinstance(m.get("usage"), dict):
                    replies[mid]["usage"] = m["usage"]
                replies[mid]["model"] = m.get("model") or replies[mid]["model"]
        last = None
        for mid in order:
            r = replies[mid]
            u, t, p = r["usage"], r["t"], prices(r["model"])
            if not u or t is None:
                continue
            num = lambda k, u=u: u.get(k) if isinstance(u.get(k), (int, float)) else 0
            made = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
            write, read = num("cache_creation_input_tokens"), num("cache_read_input_tokens")
            hour = min(write, made.get("ephemeral_1h_input_tokens") or 0)
            size = num("input_tokens") + read + write
            if not p:  # a model it has no prices for: said as that, never counted at another's prices or as nothing
                if size or num("output_tokens"):
                    if t >= since:
                        unpriced[one_line(str(r["model"] or "a model with no name"), 60)] += 1
                    last = {"t": t, "size": size, "hour": hour > 0 if write else (last["hour"] if last else False)}
                continue
            if t >= since:
                spend += (num("input_tokens") * p[0] + num("output_tokens") * p[1] + read * p[2]
                          + (write - hour) * p[3] + hour * p[4]) / 1e6
                if size:
                    carry["replies"] += 1
                    carry["sizes"].append(size)
                if size > CARRY:
                    carry["above"] += 1
                    carry["usd"] += (size - CARRY) * (read / size) * p[2] / 1e6  # the read share of the part above
                    # what folding at CARRY would have cost in its place: a fresh start for each CARRY - CARRY_FRESH
                    # tokens the window grew by while above it
                    grew = min(size - last["size"], size - CARRY) if last and size > last["size"] else 0
                    carry["fold_usd"] += grew / (CARRY - CARRY_FRESH) * CARRY_FRESH * p[4] / 1e6
            if last and t >= since and not r["compacted"]:
                gone = last["size"] - read
                if t - last["t"] > (3600 if last["hour"] else 300) and gone >= 2000 and gone * 20 > last["size"]:
                    lapses.append({"folder": folder or "?", "t": t, "tokens": gone,
                                   "usd": gone * ((p[4] if last["hour"] else p[3]) - p[2]) / 1e6})
            last = {"t": t, "size": size, "hour": hour > 0 if write else (last["hour"] if last else False)}
        if active:
            look["sessions"] += 1
            look["looked"] += looked > 0
            look["lookups"] += looked
            look["from_opening"] += opened
            look["from_opening_looked"] += opened and looked > 0
            look["compacted"] += compacted
            look["compacted_looked"] += looked_after > 0
    lapses.sort(key=lambda x: -x["usd"])
    sizes = sorted(carry.pop("sizes"))
    carry["median"] = sizes[len(sizes) // 2] if sizes else 0
    return {"days": days, "spend_usd": spend, "lapses": len(lapses), "lapse_usd": sum(x["usd"] for x in lapses),
            "biggest": lapses[:3], "carry": carry, "looking": look, "now": now, "last_use": newest,
            "unpriced": dict(unpriced)}


def say_unpriced(r):
    """What the report leaves out: the replies by models it has no list prices for; "" where there are none"""
    rows = sorted((r.get("unpriced") or {}).items(), key=lambda x: (-x[1], x[0]))
    return "Not counted, as ctxtree has no list price for %s: %s." % (
        "it" if len(rows) == 1 else "them",
        ", ".join("%s (%s repl%s)" % (m, format(n, ","), "y" if n == 1 else "ies") for m, n in rows)) if rows else ""


def say_report(r):
    if not r["spend_usd"] and say_unpriced(r):
        return "Nothing to price in the last %g days. %s" % (r["days"], say_unpriced(r))
    if not r["spend_usd"]:
        last, now = r.get("last_use"), r.get("now") or time.time()
        if not last:
            return ("%s report shows how often you went back to a cold Claude Code session and what that cost, but "
                    "there is no Claude Code use on this machine yet: use Claude Code for a while, then run it again."
                    % YOU)
        said = "No Claude Code use in the last %g days to report on." % r["days"]
        if last >= now - r["days"] * 86400:
            return said
        return said + " The last was %s, %s: %s report --days %d reaches it." % (
            stamp(last), ago(now - last), YOU, (now - last) // 86400 + 1)
    share = 100 * r["lapse_usd"] / r["spend_usd"]
    out = ["Last %g days, at list price (on a Claude plan, this is usage against your limits, not a bill):" % r["days"],
           "  Claude Code used about $%s of tokens." % format(round(r["spend_usd"]), ","),
           "  %d time%s, you went back to a cold session. Reopening %s cost about $%s"
           " more than a warm cache would have: %.0f%% of the total." % (
               r["lapses"], "" if r["lapses"] == 1 else "s", "it" if r["lapses"] == 1 else "those",
               format(round(r["lapse_usd"]), ","), share)]
    if say_unpriced(r):
        out.insert(2, "  " + say_unpriced(r))
    if r["biggest"]:
        out.append("  The biggest:")
        out += ["    %-18s %5dk tokens   about %-8s %s" % (x["folder"][:18], x["tokens"] // 1000, "$%.2f" % x["usd"],
                                                         stamp(x["t"])) for x in r["biggest"]]
        out += ["", "Next time, type ctxtree in the folder first: it says when starting fresh from the folded view is "
                    "the cheaper way."]
    c = r.get("carry") or {}
    if c.get("usd", 0) >= 1 and c.get("replies"):
        k = c["over"] // 1000
        out += ["", "The size you carry: every reply reads its whole window again. Half of yours carried more than %dk "
                    "tokens, and %.0f%% more than %dk." % (c["median"] // 1000, 100 * c["above"] / c["replies"], k),
                "  Reading the part above %dk again cost about $%s: %.0f%% of the total. Folding each session at %dk "
                "(`%s fold`, then /clear) would have cost about $%s in fresh starts in its place." % (
                    k, format(round(c["usd"]), ","), 100 * c["usd"] / r["spend_usd"], k, YOU,
                    format(round(c["fold_usd"]), ",")),
                "  A session can fold by itself at that size, with no /clear: `%s compact fold --at %dk`%s." % (
                    YOU, k, " (it is on, at %dk)" % (fold_at() // 1000) if fold_at() else "")]
    lk = r.get("looking") or {}
    if lk.get("sessions"):
        plural = lambda n, word: "%d %s%s" % (n, word, "" if n == 1 else "s")
        out += ["", "Looking back: agents ran ctxtree search, open or show %s, in %d of %s." % (
            plural(lk["lookups"], "time"), lk["looked"], plural(lk["sessions"], "session"))]
        more = []
        if lk["from_opening"]:
            more.append("Of %s that began from a ctxtree opening, %d looked back." % (
                plural(lk["from_opening"], "session"), lk["from_opening_looked"]))
        if lk["compacted"]:
            more.append("Of %d compacted, %d looked back after the compaction." % (lk["compacted"], lk["compacted_looked"]))
        if more:
            out.append("  " + " ".join(more))
    return "\n".join(out)


# Recall's search: the history a question points at, from a folder's sessions, as excerpts that each name their node.
# Until 0.3.0 the same search also ran as each message was sent, and added what it found to the message (the fill,
# opt-in). That is gone: nothing of ctxtree's runs as a message is sent, and the search runs when it is asked for
# (`ctxtree recall`, the MCP tool). Measured on 2026-12-05, with what it finds put before the question: after a
# compaction, 0 of 50 questions about older work answered right with the recent turns alone, 27 with it, 1 wrong, on
# Haiku and on Opus 5.5 alike.
RECALL_CHARS = 6000  # about 1.5k tokens
RECALL_MIN = 0.3     # and the best match must weigh this much: not only common words
RECALL_NODES = 1500  # how much history the weights were set on; in more, a word counts by its share of the nodes
RECALL_K1, RECALL_B = 1.2, 0.75  # BM25's, for the order: how fast a word's count saturates, how much length counts
RECALL_STOP = set("""about above after again against also another answer asked because been before being between both
cannot could did does doing done each every from have having here into itself just like made make many more most much
must never only other over said same should since some still such than that their them then there these they this those
through under until very want were what when where which while whom whose will with within without would your yours
session agent user owner tell know the and for how was did why who are not but its can has had use get got one two new
out all any our you see way kept mean meant put set yes now let lets okay sure please thanks can't don't""".split())


def recall_terms(text):
    """The words a message points with: quoted phrases, file and code names, acronyms, numbers, and every other word of
    three letters or more; how rare each is in the history sets its weight"""
    found = re.findall(r'"([^"]{3,60})"|`([^`]{2,60})`', text)
    out = [a or b for a, b in found]
    out += re.findall(r"[\w./-]*[./_][\w./-]+|\b[A-Za-z]+\d[\w.]*|\b\d[\d.,]*\s?(?:%|ms|s|k|kb|mb|gb|tokens)?\b", text)
    out += re.findall(r"\b[A-Z][A-Za-z0-9]*[A-Z0-9][a-z0-9]*\b", text)
    out += [re.sub(r"'s$", "", w) for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", text) if w.lower() not in RECALL_STOP]
    seen, keep = set(), []
    for t in out:
        t = t.strip(" .,;:")
        if len(t) >= 3 and t.lower() not in seen and t.lower() not in RECALL_STOP:
            seen.add(t.lower())
            keep.append(t)
    return keep[:14]


def recall_nodes(turns, label=""):
    """Every turn and tool call as (node, its text), the text cut to what an excerpt can come from"""
    out = []
    for t in turns:
        if t.aside and t.aside.get("erased"):
            out.append((label + t.node, aside_words(t)))
            continue
        if t.aside:  # the correction in its place, still found by the words the turn began with; none of what it ran
            out.append((label + t.node, "%s It began: %s" % (aside_words(t), (t.words or "").strip()[:300])))
            continue
        out.append((label + t.node, ((t.words or "") + "\n" + "\n".join(x for k, x in t.items if k == "text"))[:8000]))
        for c in t.calls():
            out.append((label + c.node, (json.dumps(c.args, ensure_ascii=False)[:2000] + "\n" + (c.result or "")[:6000])))
    return out


def recall_cache(name, folder="recall"):
    """Where a session's nodes are kept for the search ("fill": where versions before 0.3.0 kept them)"""
    home = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(home, "ctxtree", folder, name + ".json")


def fill_gone():
    """What the fill left on this machine, tidied the first time a ctxtree without it runs here (0.3.0 took the fill
    out). Its index of each session was recall's too, and becomes recall's by name; the count it kept of the times it
    spoke (fill.log) goes; and `fill = on` leaves the config with its note, so that file doesn't say something is on
    that no longer exists. Each only where it is found: three looks, otherwise."""
    old, new = os.path.dirname(recall_cache("x", "fill")), os.path.dirname(recall_cache("x"))
    if os.path.isdir(old):
        try:
            os.rename(old, new)  # refused when recall's own folder is there and holds anything
        except OSError:
            shutil.rmtree(old, ignore_errors=True)
    log = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "ctxtree", "fill.log")
    try:
        os.remove(log)
    except OSError:
        pass
    try:
        with open(config_path(), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    kept = [ln for ln in lines if ln.partition("=")[0].strip() != "fill" and not ln.startswith("# ctxtree: fill = on ")]
    if len(kept) != len(lines):
        write_whole(config_path(), "\n".join(kept) + "\n" if kept else "")


def cached_nodes(path, key, build):
    """A session's nodes, kept between calls while `key` holds (the log grows by appending)"""
    p = recall_cache(os.path.basename(path)[:-len(".jsonl")])
    try:
        with open(p, encoding="utf-8") as f:
            got = json.load(f)
        if got.get("key") == key:
            return [tuple(n) for n in got["nodes"]]
    except (OSError, ValueError, AttributeError):
        pass
    nodes = build()
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    cache_history(p, {"key": key, "nodes": nodes})
    return nodes


# a session that carries on another says so in its first lines: `ctxtree resume` in its first message, a fold in the
# words the SessionStart hook added at the /clear (Claude Code keeps them in the new session's log)
CAME_FROM = re.compile(r"folded view of an earlier session in this folder \(([0-9a-f]{8})\)"
                       r"|This session continues session ([0-9a-f]{8})\b")


def came_from(path, size=65536):
    """The session this one carries on, picked up with `ctxtree resume` or folded into it at a /clear: the first 8 of
    its id, or None"""
    try:
        with open(path, "rb") as f:
            head = f.read(size).decode("utf-8", "replace")
    except (OSError, TypeError):
        return None
    m = CAME_FROM.search(head)
    return (m.group(1) or m.group(2)) if m else None


def chain(s, most=12):
    """The sessions this one sits among, oldest first, each carried on into the next (`ctxtree resume`, or a fold and
    /clear): their ids' first 8, this one's included; [this one] alone when it carries on none and none carries it on"""
    me = s.id[:8]
    back, path, seen = [], s.path, {me}
    while len(back) < most:
        sid = came_from(path)
        if not sid or sid in seen:
            break
        seen.add(sid)
        back.append(sid)
        path = find_session(sid)
        if not path:
            break
    # the ones that carry it on are in its folder, and newer than it: only their first lines are read
    since = os.path.getmtime(s.path) - 3600 if os.path.exists(s.path) else 0
    heads = {os.path.basename(p)[:8]: came_from(p) for p in glob.glob(os.path.join(os.path.dirname(s.path), "*.jsonl"))
             if p != s.path and os.path.getmtime(p) >= since}
    ahead, at = [], me
    while len(ahead) < most:
        nxt = sorted(k for k, v in heads.items() if v == at and k not in seen)
        if not nxt:
            break
        at = nxt[0]
        seen.add(at)
        ahead.append(at)
    return list(reversed(back)) + [me] + ahead


def history_rows(path):
    """Keep the original turn start with its text, independently of the session's current short ID."""
    turns = Session(path).turns
    starts = {t.node: t.t0 for t in turns}
    return [(node, text, starts[node.partition(".")[0]]) for node, text in recall_nodes(turns)]


def session_nodes(paths, index=None, sources=None):
    """Label cached turns and calls with references that resolve against the current set of logs."""
    nodes = []
    for p, sid, ref in history_refs(paths, index):
        key = ["turns-v2", history_stat(p), aside_key(sid)]
        rows = cached_nodes(p, key, lambda p=p: history_rows(p))
        agent = "Codex" if agent_of(p) == "codex" else "Claude Code"
        for node, text, started in rows:
            label = ref + " " + node
            nodes.append((label, text))
            if sources is not None:
                sources[label] = agent, started
    return nodes


def recall_from(nodes, text, chars=RECALL_CHARS, least=RECALL_MIN, sources=None):
    """The excerpts a question points at, best first, each around its first match: (the blocks, the best score).
    Whether any is given: the best node's words, each weighed by how rare it is, against `least` (set on real messages).
    What it shows first: BM25, where a word found often counts more, up to a point, and a long node counts less."""
    terms = recall_terms(text)
    if not terms or not nodes:
        return [], 0
    low = [x.lower() for _, x in nodes]
    keys = [t.lower() for t in terms]
    df = {k: sum(1 for x in low if k in x) for k in keys}
    # a word in 375 of 14,000 nodes is as telling as one in 40 of 1,500: without this, every word of a big history
    # weighs too little and the search went quiet there (or ranked by the commonest words)
    scale = RECALL_NODES / max(len(nodes), RECALL_NODES)
    weight = {k: 1.0 / (1 + df[k] * scale) ** 0.5 for k in keys if df[k]}
    # the order (Dec 2026): today's weights summed showed a long tool output that held a rare word once above the short
    # reply that answered with it. BM25 (k1 1.2, b 0.75, as published) reached 19 of the public fixture's 20 questions
    # (against 11), 27 of 30 on the bench ctxtree had then (22) and 42 of the private 50 (31); graded answers, +9 of 240 over three
    # rounds (about two standard errors; a round alone varies by about 7 of 80), wrong answers level. Stemming and
    # phrase bonuses reached no more on real sessions
    n, avg = len(nodes), sum(len(x) for x in low) / len(nodes) or 1
    idf = {k: math.log(1 + (n - df[k] + 0.5) / (df[k] + 0.5)) for k in weight}
    scored, best = [], 0
    for (node, x), lx in zip(nodes, low):
        hit = [k for k in weight if k in lx]
        if hit:
            best = max(best, sum(weight[k] for k in hit))
            norm = RECALL_K1 * (1 - RECALL_B + RECALL_B * len(lx) / avg)
            score = sum(idf[k] * lx.count(k) * (RECALL_K1 + 1) / (lx.count(k) + norm) for k in hit)
            scored.append((score, len(hit), node, x, hit))
    if best < least:
        return [], best
    scored.sort(key=lambda r: (-r[0], -r[1]))
    out, used = [], 0
    for _score, _, node, x, hit in scored:
        at = x.lower().find(hit[0])
        block = "[%s] ...%s..." % (node, re.sub(r"\s+", " ", masked(x[max(0, at - 500):at + 700])).strip())
        if sources and node in sources:
            agent, started = sources[node]
            date = datetime.fromtimestamp(started, timezone.utc) if started is not None else None
            block += " · " + agent + (" · turn started %s UTC" % date.strftime("%Y-%m-%d %H:%M:%S")
                                       if date else " · turn time unknown")
        if used + len(block) > chars:
            break
        out.append(block)
        used += len(block)
    return out, best


def machine_run(entrypoint=None):
    """A Claude Code run started by a program (`claude -p`, the SDK: entrypoint sdk-...), not a person at a prompt"""
    return str(entrypoint if entrypoint is not None else os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")).startswith("sdk")


# The sweep: a project's loose ends, gathered from its sessions and the tools beside them, grouped by whose move each is,
# for the user to clear in one pass with the agent's help. What is cleared or muted stays so, until it changes.
ASKS = re.compile(r"(\?\s*$|\bsay (?:the word|go\b|\")|\btell me (?:when|which|if|whether)\b|\bwant me to\b|\bshall i\b"
                  r"|\bdo you want\b|\byour call\b|\bwhich do you (?:prefer|want)\b|\bon your (?:word|yes)\b)", re.I | re.M)
# A question with one short sentence after it, to the end of its line ("Only when you ask? Until you say, it waits.").
# Not one the agent answers itself ("Is it only for the Comet? No."). Measured on 14 days of turn ends, 2026-12-25:
# a longer tail also matched questions quoted or already settled, and any "?" matched links.
ASKS_THEN = re.compile(r"\?[*_)]*[ \t]+(?!(?:yes|no|because)\b)(?=[A-Z*_])(?:[^?.!\n]|[.!](?=\S)){1,80}[.!][*_)]*[ \t]*$",
                       re.M | re.I)
WHO = (("you", "YOURS"), ("me", "THE AGENT'S, on your yes"), ("waiting", "WAITING ON OTHERS"))
KINDS = ("ask", "cooled", "release", "path", "handoff-in", "handoff-out")
LET_GO = 86400  # seconds: a cooled session whose last turn ended on the agent's answer is a loose end this long


def last_reply(path, size=262144):
    """The agent's last words in a session and when, if no one spoke after them: else (None, None). Read from the end
    of the log, fast."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        end = f.tell()
        f.seek(max(0, end - size))
        lines = f.read().decode("utf-8", "replace").splitlines()
    said, at = None, None
    for line in lines[1:] if end > size else lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain"):
            continue
        m = e.get("message") if isinstance(e.get("message"), dict) else {}
        if e.get("type") == "assistant":
            texts = [c.get("text") or "" for c in m.get("content") or [] if isinstance(c, dict) and c.get("type") == "text"]
            if texts and texts[-1].strip():
                said, at = texts[-1].strip(), when(e)
        elif (e.get("type") == "user" and starter(e) in ("you", "command")) or (queued(e) or ("",))[0] == "you":
            said = None  # someone answered
    return said, at if said else None


def last_ask(path, size=262144):
    """The question a session's last words from the agent ended on, if no one answered it: (the question, when), else
    None."""
    said, at = last_reply(path, size)
    if not said:
        return None
    if ASKS.search(said[-600:]):
        asking = [ln for ln in said.splitlines() if ASKS.search(ln)] or [said.splitlines()[-1]]
    else:  # in the last paragraph alone: further up, what follows a question has usually settled it
        asking = [ln for ln in re.split(r"\n\s*\n", said)[-1].splitlines() if ASKS_THEN.search(ln)]
        if not asking:
            return None
    return re.sub(r"[*_`#>]+", "", asking[-1]).strip(), at


def asked_in(path, ask):
    """The node of the turn whose words from the agent hold a question, the newest such (`ctxtree open <id> <node>`)"""
    try:
        s = Session(path)
    except OSError:
        return None
    return next((t.node for t in reversed(s.turns) if any(k == "text" and ask in re.sub(r"[*_`#>]+", "", x)
                                                          for k, x in t.items)), None)


def ships_test(top, tracked):
    """A test for a repository's path: whether a release would carry a change to it. Read from what the repository says
    of itself, since release.json's own "ships" command can be a whole build. Where package.json's `files` list can't
    answer for the sources (none given, a listed file that is built rather than kept in git, another language's
    package beside it, a GitHub Action or Gemini extension, which people take from the repository itself), everything
    counts but .github/: it errs toward suggesting a release."""
    import fnmatch

    def load(*name):
        try:
            with open(os.path.join(top, *name), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def tidy(x):
        return re.sub(r"^(\./|/)+", "", x).rstrip("/")

    def under(path, entry):
        return path == entry or path.startswith(entry + "/") or bool(re.search(r"[*?\[]", entry)) and (
            fnmatch.fnmatchcase(path, entry) or fnmatch.fnmatchcase(path, entry + "/*"))

    def anything(path):
        return not path.startswith(".github/")
    pkg = load("package.json")
    files = pkg.get("files")
    if pkg.get("private") or not isinstance(files, list) or not files or not tracked or any(
            os.path.exists(os.path.join(top, x)) for x in ("Cargo.toml", "go.mod", "setup.py", "setup.cfg",
                                                      "action.yml", "action.yaml", "gemini-extension.json")):
        return anything
    bins = pkg.get("bin")
    entries = files + (list(bins.values()) if isinstance(bins, dict) else [bins]) + [pkg.get("main")]
    entries = [tidy(x) for x in entries if isinstance(x, str) and not x.startswith("!")]
    if not all(x not in ("", ".") and any(under(f, x) for f in tracked) for x in entries):
        return anything
    plugins = load(".claude-plugin", "marketplace.json").get("plugins")
    for x in plugins if isinstance(plugins, list) else []:  # people get a plugin's own files with its next version
        source = x.get("source") if isinstance(x, dict) else None
        if isinstance(source, str):
            if tidy(source) in ("", "."):
                return anything
            entries.append(tidy(source))
    python = os.path.exists(os.path.join(top, "pyproject.toml"))

    def ships(path):
        if "/" not in path and re.match(r"(package\.json$|readme|licen[cs]e)", path, re.I):  # npm packs these always
            return True
        if python and anything(path) and (path == "pyproject.toml" or path.endswith(".py")
                                          and not re.search(r"(^|/)tests?/", path)):
            return True
        return any(under(path, e) for e in entries)
    return ships


def covered_since(top, tag, git):
    """The commits since `tag` that the project's notes say no reader needs: their change is named under the Unreleased
    heading of the notes file (release.json's `notes`), in a hidden comment that starts with "covers:", such as
    <!-- covers: #12, ad1c580 -->. A name is what the release lane takes for one: a pull request's number, or 7 or more
    hex digits of a commit on the branch itself. What can't be read covers nothing: it errs toward suggesting a release."""
    try:
        with open(os.path.join(top, "release.json"), encoding="utf-8") as f:
            notes = json.load(f).get("notes")
        with open(os.path.join(top, notes), encoding="utf-8") as f:
            text = f.read()
    except (OSError, ValueError, AttributeError, TypeError):
        return set()
    comment = re.compile(r"<!--(.*?)-->", re.S)
    lines = comment.sub("\0", text).split("\n")  # so a comment's own lines are never taken for a heading
    start = next((i for i, x in enumerate(lines) if re.match(r"#{1,6}\s+\[?unreleased\b", x, re.I)), None)
    if start is None:
        return set()
    level = len(re.match("#+", lines[start])[0])
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"#{1,%d}\s" % level, lines[i])), len(lines))
    first = "\n".join(lines[:start]).count("\0")
    here = comment.findall(text)[first:first + "\n".join(lines[start:end]).count("\0")]
    named = " ".join(x for x in here if x.strip().startswith("covers:"))
    pulls = set(re.findall(r"(?<![\w&])#(\d+)", named))
    ids = tuple(re.findall(r"\b[0-9a-f]{7,40}\b", named, re.A))
    covered = set()
    for line in (git("log", "--first-parent", "--format=%H %s", tag + "..HEAD") or "").splitlines() if named else []:
        sha, _, subject = line.partition(" ")
        pull = re.match(r"Merge pull request #(\d+)\b", subject) or re.search(r"\(#(\d+)\)\s*$", subject)
        if pull and pull[1] in pulls or sha.startswith(ids):  # and with a merge, each commit it brought in
            covered.update((git("rev-list", "%s^1..%s" % (sha, sha)) or "").split())
    return covered


def release_state(folder):
    """A repository's release: its last version tag, the commits since that a release would carry (not merges, not those
    that touch only files that don't ship, and not those the notes say no reader needs), whether it publishes a package,
    and whether it has a release path (a release.json, which the release lane reads). `at` is the newest such commit's
    place since the tag with the covered ones counted, so it grows with each new one, where their number can come back
    to what it was. None outside a repository."""
    def git(*a):
        try:
            p = subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=20)
            return p.stdout.strip() if p.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    top = git("rev-parse", "--show-toplevel")
    if not top:
        return None
    top = os.path.normpath(top)
    tag = git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*")
    since, at = [], 0
    log = git("-c", "core.quotepath=off", "log", "--topo-order", "--no-merges", "--no-renames", "--name-only",
              "--format=%x01%H %s", "%s..HEAD" % tag) if tag else None  # in the order they landed, the newest first
    if log:
        ships = ships_test(top, (git("-c", "core.quotepath=off", "ls-files", "--full-name", top) or "").splitlines())
        carried = []
        for commit in log.split("\x01")[1:]:
            subject, *files = commit.split("\n")
            files = [f for f in files if f]
            if not files or any(ships(f) for f in files):  # an empty commit was made to say something: it counts
                carried.append(subject.partition(" "))
        covered = covered_since(top, tag, git) if carried else set()
        since = [subject for sha, _, subject in carried if sha not in covered]
        at = next((len(carried) - i for i, c in enumerate(carried) if c[0] not in covered), 0)
    publishes = False
    try:
        with open(os.path.join(top, "package.json"), encoding="utf-8") as f:
            publishes = not json.load(f).get("private")
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(os.path.join(top, "pyproject.toml"), encoding="utf-8") as f:
            publishes = publishes or "[project]" in f.read()
    except OSError:
        pass
    return {"top": top, "tag": tag, "since": since, "at": at, "publishes": publishes,
            "path": os.path.exists(os.path.join(top, "release.json"))}


class Unread(list):
    """An empty answer that means it couldn't be read, not that there are none"""


def target_here(h):
    """Whether runwatch's `target` (and `target_state`) for a handoff is a session on this machine. For one it sent to
    another machine, runwatch names the session there and that machine as `target_machine`: a log here can share its
    id (one copied from that machine), and the sweep claimed deskblock's handoffs for ctxtree by it, Dec 2026."""
    return not h.get("target_machine")


def handoff_claimed(h, running):
    """Runwatch gives the current taker in `taken`. `primed` says only that a hook pointed it out.
    Without one matching recipient, check the taker against the current local session list."""
    sid, fits, target = h.get("taken"), h.get("fits"), h.get("target")
    if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,96}", sid):
        return False
    if not target_here(h) or h.get("sent") or h.get("remote"):
        return False
    if fits is not None and (type(fits) is not int or fits < 1):
        return False
    if target is not None and not isinstance(target, str):
        return False
    if sid == target and h.get("target_state") in ("ended", "no such session here"):
        return False
    return (fits == 1 and sid == target) or sid in running


def sweep_pointer(h, path, lines):
    """A sweep reminder is a pointer to the work. Counting it as work keeps the reminder alive forever."""
    sid = h.get("to")
    if not isinstance(sid, str) or h.get("target") != sid or not re.fullmatch(
            r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", sid):
        return False
    match = re.fullmatch(r"note-([A-Za-z0-9.-]{1,100})-loose-ends-[0-9]{4}-[0-9]{2}-[0-9]{2}\.md",
                         os.path.basename(path))
    if not match or len(lines) != 9:
        return False
    project = match[1]
    return (lines[:6] == ["---", f"handoff: {sid}", "from: framework", f"asks: {sid}",
                          f"done-when: ctxtree sweep shows none of the agent's moves left in {project}", "---"]
            and re.fullmatch(r"# [1-9][0-9]* of your moves wait in " + re.escape(project)
                             + r" \(the oldest [0-9]+ days\): run /ctxtree:sweep and clear what's yours", lines[6])
            and not lines[7]
            and bool(re.fullmatch(r"Sent by chew's flow, once a day at most, so the owner need not kick each session "
                                  r'himself \(his words, [0-9]{4}-[0-9]{2}-[0-9]{2}: "[^"]{1,80}"\)\.', lines[8])))


def handoff_information(h):
    """Verified receipts and sweep reminders stay in Runwatch without creating another sweep.
    Older, unreadable or changed records still count. Never read a pipe or follow a file link."""
    path, digest = h.get("path"), h.get("hash")
    if not isinstance(path, str) or not os.path.isabs(path) or not isinstance(digest, str) or not re.fullmatch(
            r"[a-f0-9]{12}", digest) or h.get("waits"):
        return False
    import stat
    try:
        size = 512 * 1024
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > size:
            return False
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return False
            data = f.read(size + 1)
        if len(data) > size or hashlib.sha256(data).hexdigest()[:12] != digest:
            return False
        lines = data[:4096].decode("utf-8").splitlines()
    except (OSError, ValueError):
        return False
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return False
    if len(data) <= 4096 and sweep_pointer(h, path, lines):
        return True
    header = [line.strip().lower() for line in lines[1:lines.index("---", 1)]]
    asks = [line.partition(":")[2].strip() for line in header if line.partition(":")[0].strip() == "asks"]
    return asks == ["none"] and any(line.startswith("handoff:") for line in header) and not any(
        line.startswith(("done-when:", "waits:")) for line in header)


def handoffs_now():
    """The open handoffs runwatch (an optional session watcher) knows on this machine; empty without it. Read from
    its whole list (`--all`), keeping requests still open and awake with a file present: its plain list is
    that, less every handoff it marked sent to another machine. Most of those went where their session is, and stay
    off. But it keeps one so marked off the list here for as long as its file is unchanged, even once a session on
    this machine fits it, and the sweep lost those from "waiting on others" with no reply (ctxtree's replies to
    framework and runwatch, Dec 2026): so one sent away is kept when runwatch says a session here fits it. A runwatch
    that won't give `--all` is read by its plain list. Where runwatch is here and didn't answer with a list (it
    failed, timed out, or said something else), the empty list is an Unread: then no one can say that no handoff is
    open."""

    def fits_here(h):
        try:
            fits = int(h.get("fits") or 0)
        except (TypeError, ValueError):
            fits = 0
        return fits > 0 or target_here(h) and str(h.get("target_state") or "") not in ("", "no such session here")
    exe = shutil.which("runwatch") or os.path.expanduser("~/.local/bin/runwatch")
    if not os.path.exists(exe):
        return []
    for whole in (True, False):
        try:
            ran = subprocess.run([exe, "handoffs", "--json"] + (["--all"] if whole else []), capture_output=True,
                                 text=True, timeout=8)
            out = json.loads(ran.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        rows = out.get("handoffs") if isinstance(out, dict) else out
        if ran.returncode or not isinstance(rows, list):
            continue
        return [h for h in rows if isinstance(h, dict) and str(h.get("state") or "") not in ("done", "snoozed")
                and not h.get("snoozed") and not h.get("closed") and h.get("there") is not False
                and (not h.get("sent") or fits_here(h)) and not handoff_information(h)]
    return Unread()


def waits_on(h):
    """What a handoff says it is held on, in its header's `waits:` line: "owner <link>", "release <tool> <version>", or
    a session. From runwatch where it gives it, else from the file's own header; "" when it names nothing. runwatch
    gives it parsed ({"on": "owner", "link", "label"}, {"on": "release", "tool", "version"}, {"on": "session", "name"}):
    that is the same wait, so it reads as the header's line would and the two group together."""
    said = h.get("waits")
    if isinstance(said, dict):
        on = str(said.get("on") or "").strip()
        rest = {"owner": ("link",), "release": ("tool", "version"), "session": ("name",)}.get(on.lower(), ())
        said = " ".join([on] * (on.lower() != "session") + [str(said[k]).strip() for k in rest if said.get(k)])
    said = str(said or "").strip()
    if said or not h.get("path"):
        return said
    try:
        with open(str(h["path"]), encoding="utf-8", errors="replace") as f:
            head = f.read(4096)
    except OSError:
        return ""
    if not head.startswith("---"):
        return ""
    for line in head.split("\n---", 1)[0].splitlines()[1:]:
        if line.lower().startswith("waits:"):
            return line.split(":", 1)[1].strip()
    return ""


def first_words(title, n=5):
    """A title's first few words, to tell two items of one kind apart in a reply"""
    words = re.sub(r"[*_`\"]+", "", title).split()
    return " ".join(words[:n]).rstrip(":,;.") + ("…" if len(words) > n else "")


def sweep_file(folder):
    return os.path.join(state_dir(), "sweep-%s.json" % folder_key(folder)[-80:])


def sweep_state(folder):
    try:
        with open(sweep_file(folder), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    for k, empty in (("cleared", {}), ("muted", []), ("shown", {}), ("runs", [])):
        st.setdefault(k, empty)
    return st


def save_sweep(folder, st):
    write_whole(sweep_file(folder), json.dumps(st))


# What a cold session left open. All of it is read on this machine: the session's own log, git in the working trees
# it touched, and runwatch's handoffs where runwatch is installed. Nothing is asked of GitHub.
# a git command that makes or pushes a branch or a worktree, whatever flags stand before the one that says so
MADE = re.compile(r"\bgit\b[^\n;&|]*?\b(?:worktree\s+add|checkout\b[^\n;&|]*?\s(?:-[bB]|--orphan)"
                  r"|switch\b[^\n;&|]*?\s(?:-[cC]|--create|--force-create|--orphan)|branch|push)\b")
ADDS = re.compile(r"\bgit\b[^\n;&|]*?\b(?:commit|cherry-pick|revert|merge|rebase|am)\b")  # a command that adds commits
ADDED = re.compile(r"(?m)^\[([^\s\]]+) (?:\(root-commit\) )?[0-9a-f]{7,40}\] ")  # git's word for one: [branch sha] subject
PR_MADE = re.compile(r"\bgh\s+pr\s+create\b")
PR_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
# GitHub's own subjects: a merge's, which names the owner of the branch it came from, and a squash's
PR_MERGED = re.compile(r"^Merge pull request #(\d+)(?: from ([^/\s]+)/)?|\(#(\d+)\)$")
RAN = re.compile(r"\bhandoff\s+(?:show|done)\s+([0-9a-f]{6,40})\b")
# a command that closes a handoff: runwatch, or a variable that holds it, run at a command's start
CLOSED = re.compile(r"""(?m)(?:^|[;&|({])\s*(?:timeout\s+\S+\s+)?["']?(?:[\w.~/-]*\brunwatch|\$\{?\w+\}?)["']?\s+"""
                    r"""handoff\s+done\s+([0-9a-f]{6,40})\b""")
ROW_CWD = re.compile(rb'"cwd":\s*"((?:[^"\\]|\\.)*)"')
WENT = re.compile(r"""(?:\bcd|\bgit\s+-C)\s+(?:"((?:~?/|[A-Za-z]:[\\/])[^"\n]*)"|'((?:~?/|[A-Za-z]:[\\/])[^'\n]*)'"""
                  r"""|((?:~?/|[A-Za-z]:[\\/])[^\s"';&|()<>]*))""")  # where a command went: cd <folder>, git -C <folder>
ROW_BRANCH = re.compile(rb'"gitBranch":\s*"((?:[^"\\]|\\.)*)"')
MAINS = ("main", "master", "trunk", "develop", "development", "dev")  # a default branch's name, where origin names none
# a line of a last reply that names something not done: a label of its own ("Left undone:", "**Not checked:**"), or
# the words in a sentence
LEFT = re.compile(
    r"^[\s>*_#-]*(?:left undone|not done|still open|still to do|still yours|still waiting|what(?:'s| is) left|"
    r"left to do|remaining|not finished|unfinished|not checked|not verified|not tested|untested|not pushed|"
    r"not merged|not released|not committed|next steps?|follow-?ups?|to-?do|waiting on you|waits on you)\b[^.\n]{0,60}:"
    r"|\b(?:left undone|(?:is|are|was|were) not (?:yet )?(?:done|finished|pushed|merged|committed|released|landed)\b"
    r"|not yet (?:done|finished|pushed|merged|committed|released|landed)\b|unpushed\b|uncommitted\b"
    r"|still (?:open|unmerged|has to|have to|needs?|to be done|waiting on you|waits on you)\b)", re.I)
QUICK_READ = 3  # seconds a quick sweep (a session's start) gives to logs of small sessions not read yet: the rest wait
LEFT_V = 5  # what `touched` keeps: raise it when that changes, so what was kept is read again


# a first message a program types for the person: runwatch's queue starts a session with one, and the log marks it as
# typed. A message another session sends, a notice and a fold's own row are told apart by `starter`.
STARTED_BY = re.compile(r"\s*runwatch queue:", re.I)


def typed_words(e):
    """The words of a row the log marks as typed by the person, else ""; a program's first message is one of them"""
    if e.get("isSidechain"):
        return ""
    said = e.get("type") == "user" and isinstance(e.get("message"), dict)
    who, words = queued(e) or (starter(e) if said else None, None)
    return (words or text_of(e["message"].get("content"))).strip() if who == "you" else ""


def own_words(e):
    """What a person typed in a row of a log, else "": not what a program started the session with, nor the folded view
    `ctxtree resume` opens one with"""
    words = typed_words(e)
    return "" if STARTED_BY.match(words) or CAME_FROM.search(words[:1000]) else words


def left_undone(said):
    """The sentence of an agent's last reply that says something is left, None if none does"""
    for line in (said or "").splitlines():
        m = LEFT.search(line)
        if m:
            a, b = line.rfind(". ", 0, m.start()), line.find(". ", m.end())
            return re.sub(r"[*_`#>]+", "", line[a + 2 if a >= 0 else 0:b + 1 if b >= 0 else len(line)]).strip(" -")
    return None


def cmd_kept(cmd, pattern, most=4000):
    """A command as the sweep keeps it: whole when short, else its start and the part around each place the pattern
    matches, so a branch named after a long heredoc is still in it"""
    if len(cmd) <= most:
        return cmd
    return "\n".join([cmd[:most // 2]] + [cmd[max(m.start() - 200, 0):m.end() + 400] for m in list(pattern.finditer(cmd))[:12]])


def touched(path):
    """What a session's log says it touched, each a list:
    - "edits": the files it edited; "dirs": the folders it ran in;
    - "at": each folder with the branch the log names there, and "on": the branches git said its commits went to;
    - "made": its git commands that make or push a branch or a worktree;
    - "went": the folders its commands that change what git holds went to by name (`cd <folder>`, `git -C <folder>`:
      a command's own cd leaves the row's folder as it was), and "cin": the folders it added commits in;
    - "prs": the pull requests its `gh pr create` printed; "ran": the handoffs it was started for or read by id;
    - "queue": the handoff runwatch's queue started it for, where its first message is the queue's and names one;
    - "closed": the handoffs a `runwatch handoff done` of its own closed, with no error;
    - "said": the person's own last words in it (`own_words`), as [words, when], or [] where they typed none
      or the agent never replied (nothing was begun);
    - "cut": which of these the log held more of than is kept, so no one reads the list as the whole of it.
    Its subagents' logs are its own. Only the rows that can say any of it are parsed: a cold session's log is long,
    and the sweep reads it once."""
    t = {k: [] for k in TOUCHED if k != "cut"}
    most = {"edits": 2000, "dirs": 400, "at": 400, "on": 200, "made": 400, "went": 200, "cin": 200, "prs": 200, "ran": 100,
            "queue": 1, "closed": 100}
    cut, replied, began = set(), False, False

    def add(kind, x):
        if x and x not in t[kind]:
            if len(t[kind]) < most[kind]:
                t[kind].append(x)
            else:
                cut.add(kind)

    def word(m):
        try:
            return json.loads(b'"' + m.group(1) + b'"') if m else None
        except ValueError:
            return None
    for log in [path] + sorted(glob.glob(os.path.join(path[:-len(".jsonl")], "subagents", "agent-*.jsonl"))):
        creating, adding, pending = set(), set(), set()  # this log's calls whose results are still to come
        closing = {}  # and the handoffs each of its calls would close
        with open(log, "rb") as f:
            for raw in f:
                cwd = word(ROW_CWD.search(raw))
                if isinstance(cwd, str) and cwd:
                    add("dirs", cwd)
                    branch = word(ROW_BRANCH.search(raw))
                    if isinstance(branch, str) and branch not in ("", "HEAD"):
                        add("at", [cwd, branch])
                # an error in a reply's place has <synthetic> for its model
                replied = replied or (b'"assistant"' in raw and b'"usage"' in raw and b'"<synthetic>"' not in raw)
                back = b'"tool_result"' in raw
                typed = log == path and not back and (b'"user"' in raw or b'"queued_command"' in raw)
                if not (typed or b'"tool_use"' in raw or (back and any(i in raw for i in pending)) or (not back and b"handoff" in raw)):
                    continue
                try:
                    e = json.loads(raw)
                except ValueError:
                    continue
                message = e.get("message") if isinstance(e, dict) and isinstance(e.get("message"), dict) else {}
                first = typed_words(e) if typed and not began and isinstance(e, dict) else ""
                if first:  # the session's first message: the queue's names the handoff it is for
                    began = True
                    for h in RAN.findall(first)[:1] if STARTED_BY.match(first) else []:
                        add("queue", h)
                words = own_words(e) if typed and isinstance(e, dict) else ""
                if words:
                    t["said"] = [one_line(masked(words), 200), when(e)]
                content = message.get("content")
                if isinstance(content, str):
                    content = [{"type": "text", "text": content}]
                for x in content if isinstance(content, list) else []:
                    if not isinstance(x, dict):
                        continue
                    if x.get("type") == "text" and e.get("type") == "user":  # a prompt: the queue's names its handoff
                        for h in RAN.findall(x["text"] if isinstance(x.get("text"), str) else ""):
                            add("ran", h)
                    elif x.get("type") == "tool_use":
                        args = x.get("input") if isinstance(x.get("input"), dict) else {}
                        name, call = x.get("name"), x.get("id")
                        file = args.get(EDITS.get(name, "")) if isinstance(name, str) else None
                        if isinstance(file, str) and os.path.isabs(file):
                            add("edits", file)
                        cmd = args.get("command") if name == "Bash" else None
                        if isinstance(cmd, str):
                            makes, adds, opens = MADE.search(cmd), ADDS.search(cmd), PR_MADE.search(cmd)
                            # one a variable names can't be followed
                            went = [os.path.expanduser(w) for w in (m.group(1) or m.group(2) or m.group(3) for m in WENT.finditer(cmd))
                                    if "$" not in w and "`" not in w] if makes or adds or opens else []
                            for w in went:
                                add("went", w)
                            if makes:
                                add("made", cmd_kept(cmd, MADE))
                            for w in (went or [cwd if isinstance(cwd, str) else None]) if adds else []:
                                add("cin", w)
                            for kind, said in ((creating, opens), (adding, adds)):
                                if said and isinstance(call, str):
                                    kind.add(call)
                                    pending.add(call.encode("utf-8"))
                            for h in RAN.findall(cmd):
                                add("ran", h)
                            if log == path and isinstance(call, str) and CLOSED.search(cmd):
                                closing[call] = CLOSED.findall(cmd)
                                pending.add(call.encode("utf-8"))
                    elif x.get("type") == "tool_result" and isinstance(x.get("tool_use_id"), str):
                        call = x["tool_use_id"]
                        pending.discard(call.encode("utf-8"))
                        said = text_of(x.get("content")) if call in creating or call in adding else ""
                        for h in closing.pop(call, []) if not x.get("is_error") else []:
                            add("closed", h)
                        if call in creating and not x.get("is_error"):
                            for u in PR_URL.finditer(said):
                                add("prs", u.group(0))
                        if call in adding:  # where git said the commit went: a quiet commit says nothing
                            for b in ADDED.findall(said):
                                add("on", b)
    return dict(t, cut=sorted(cut), **({} if replied else {"said": []}))


def left_file(folder):
    return os.path.join(state_dir(), "left-%s.json" % folder_key(folder)[-80:])


TOUCHED = ("edits", "dirs", "at", "on", "made", "went", "cin", "prs", "ran", "queue", "closed", "said", "cut")


def left_kept(folder):
    """What the sweep keeps of each session's log between runs, by the log's size and time"""
    try:
        with open(left_file(folder), encoding="utf-8") as f:
            kept = json.load(f)
    except (OSError, ValueError):
        kept = {}
    if not isinstance(kept, dict) or kept.get("v") != LEFT_V or not isinstance(kept.get("logs"), dict):
        kept = {"v": LEFT_V, "logs": {}}
    return kept


def touched_kept(sid, path, kept, read=True):
    """What a session's log says it touched, read once and kept while the log's size and time hold. `read` False: only
    what is kept, None where that is nothing."""
    at = os.stat(path)
    key = [at.st_size, int(at.st_mtime)]
    row = kept["logs"].get(sid)
    if not (isinstance(row, dict) and row.get("key") == key and isinstance(row.get("touched"), dict)
            and all(isinstance(row["touched"].get(k), list) for k in TOUCHED)):
        if not read:
            return None
        row = kept["logs"][sid] = {"key": key, "touched": touched(path)}
        kept["new"] = True
    return row["touched"]


def git_out(top, *args):
    """git's answer in a working tree: None when it can't be asked, or says no"""
    try:
        p = subprocess.run(["git", "-C", top, *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def git_top(path):
    """The working tree a path is in, found by its .git with no call to git: (the tree, whether it is a linked
    worktree, whose .git is a file), or (None, False). A path that is gone is looked for from the nearest folder
    still there."""
    d = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d, os.path.isfile(os.path.join(d, ".git"))
        up = os.path.dirname(d)
        if up == d:
            return None, False
        d = up


def real(path):
    return os.path.normcase(os.path.realpath(path))


def same(path):
    """A path folded so two spellings of one file match: its case, its slashes, how its accents are written"""
    import unicodedata
    return unicodedata.normalize("NFC", path).replace("\\", "/").casefold()


def path_in(path, base):
    """A path as git names it inside a working tree, folded (`same`): None when it isn't in it"""
    try:
        rel = os.path.relpath(path, base)
    except ValueError:  # on Windows, another drive
        return None
    return None if rel == os.pardir or rel.startswith(os.pardir + os.sep) else same(rel)


def status_rows(out):
    """Each path in `git status --porcelain -z`, with the name it had before where it was renamed or copied: (path,
    old name or None). The old name follows the row it belongs to."""
    rows, paths = out.split("\0"), []
    k = 0
    while k < len(rows):
        row = rows[k]
        k += 1
        if len(row) < 4:
            continue
        moved = "R" in row[:2] or "C" in row[:2]
        paths.append((row[3:], rows[k] if moved and k < len(rows) else None))
        k += moved
    return paths


def lines_in(top, paths, git):
    """About how many lines a working tree's uncommitted files hold: what git counts in the ones it tracks, and
    the lines of the new ones (the first hundred paths, a few hundred files at most). 0 when it can't be counted."""
    n = 0
    for row in (git(top, "diff", "HEAD", "--numstat", "--", *paths[:100]) or "").splitlines():
        a, b = (row.split("\t") + ["", ""])[:2]
        n += (int(a) if a.isdigit() else 0) + (int(b) if b.isdigit() else 0)
    seen = 0
    for p in (git(top, "ls-files", "--others", "--exclude-standard", "--", *paths[:100]) or "").splitlines()[:300]:
        try:
            with open(os.path.join(top, p), "rb") as f:
                seen += f.read(2 ** 20).count(b"\n")
        except OSError:
            pass
    return n + seen


class Trees:
    """git, asked once for each thing in one sweep: a project's sessions share its working trees"""
    def __init__(self, run=None):
        self.run, self.memo = run or git_out, {}

    def __call__(self, top, *args):
        key = (top,) + args
        if key not in self.memo:
            self.memo[key] = self.run(top, *args)
        return self.memo[key]

    def repo(self, top):
        """The repository a working tree is of: (its shared .git folder, the working tree git is asked in for it,
        which is the first one seen), or None when git can't say"""
        out = (self(top, "rev-parse", "--git-common-dir") or "").strip()
        if not out:
            return None
        rid = real(os.path.join(top, out))
        return rid, self.memo.setdefault(("repo", rid), top)

    def mains(self, top):
        """What counts as main in a working tree's repository: (its default branch's name, the refs that are it:
        the local branch and origin's as last fetched, its local branches). The default branch is the one origin
        names, else one of the usual names, else the only branch there is. None when git can't say or no branch
        is plainly it: then nothing can be said to be merged. A repository with no branch yet has ("", [], [])."""
        key = (top, "mains")
        if key not in self.memo:
            refs = self(top, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin")
            if refs is None:
                self.memo[key] = None
            else:
                refs = refs.split()
                heads = [r[len("refs/heads/"):] for r in refs if r.startswith("refs/heads/")]
                far = [r[len("refs/remotes/origin/"):] for r in refs if r.startswith("refs/remotes/origin/") and
                       r != "refs/remotes/origin/HEAD"]
                said = (self(top, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD") or "").strip()
                name = next((n for n in (said.partition("/")[2],) + MAINS if n and (n in heads or n in far)),
                            heads[0] if len(heads) == 1 else None)
                self.memo[key] = ("", [], []) if not heads and not far else (
                    name, [r for r, have in ((name, heads), ("origin/%s" % name, far)) if name in have], heads) if name else None
        return self.memo[key]

    def ahead(self, top, ref):
        """How many commits a branch or HEAD holds that main doesn't: None when git can't say"""
        m = self.mains(top)
        out = self(top, "rev-list", "--count", ref, "--not", *m[1]) if m and m[1] else None
        return int(out) if out and out.strip().isdigit() else None

    def merged(self, top):
        """The pull requests whose merge main holds, by GitHub's own subjects: each number with the owners its merges
        name as where the branch came from ("" for a squash's subject, which names none). None when git can't say."""
        key = (top, "merged")
        if key not in self.memo:
            m = self.mains(top)
            out = self(top, "log", "--format=%s", "-n", "5000", *m[1]) if m and m[1] else None
            if out is not None:
                found = {}
                for a, owner, b in (x.groups() for x in map(PR_MERGED.search, out.splitlines()) if x):
                    found.setdefault(a or b, set()).add((owner or "").lower())
            self.memo[key] = None if out is None else found
        return self.memo[key]


def worktrees(out):
    """Each working tree in `git worktree list --porcelain` as (its folder, its branch or None), the main one first"""
    rows = []
    for block in out.replace("\r\n", "\n").split("\n\n"):
        path = branch = None
        for line in block.splitlines():
            if line.startswith("worktree "):
                path = os.path.normpath(line[len("worktree "):])
            elif line.startswith("branch refs/heads/"):
                branch = line[len("branch refs/heads/"):]
        if path:
            rows.append((path, branch))
    return rows


def left_open(sid, path, info, ask, folder, handoffs, git, kept):
    """What a cold session left open, and what couldn't be read to tell: (its leads, each {"kind", "key", "what"} and
    where it is; the sources that couldn't be read). A lead is one of:
    - how it ended: a question to the person no one answered, a turn that never finished, or a last reply that says
      something is left;
    - a working tree it edited in or made, a linked worktree it ran in, or one a command of its own that changes
      what git holds went to, with uncommitted files (in a linked worktree all of them; in a checkout shared with
      others, only the files it edited itself);
    - commits main doesn't hold, in any repository it worked in: on a linked worktree's branch, on the branch of a
      shared checkout it committed in, or on a branch of its own (one its commands made or pushed, one git said its
      commits went to, one the log names in a folder that is gone since);
    - a pull request it opened whose merge main doesn't hold (main as this checkout last fetched it);
    - a handoff it was started for or read by id, or one addressed to it, that is still open.
    `handoffs` is None where they couldn't be read. Every lead's key holds between runs."""
    left, unread = [], []

    def lead(kind, key, what, **where):
        left.append(dict({"kind": kind, "key": ("%s:%s" % (kind, key)).rstrip(":"), "what": what}, **where))

    def s(n):
        return "" if n == 1 else "s"

    def named(name, text):  # a branch or a path as a word of its own, not a part of a longer one
        return name in text and re.search(r"(?<![\w./-])%s(?![\w./-])" % re.escape(name), text)
    if ask:
        lead("ask", "", "it asked you something, unanswered: \"%s\"" % one_line(masked(ask[0]), 110))
    elif not info["answered"]:
        lead("turn", "", "its last turn never finished")
    else:
        undone = left_undone(last_reply(path)[0])
        if undone:
            lead("reply", "", "its last reply says something is left: \"%s\"" % one_line(masked(undone), 110))
    try:
        t = touched_kept(sid, path, kept)
    except Exception:  # a log that can't be read, or isn't what a log is: then nothing is known of what it touched
        return left, ["its log"]
    if t["cut"]:
        unread.append("all of its log (it names more than the sweep keeps)")
    top = git_top(folder)[0]
    trees = {}  # each working tree it touched, and the files it edited there
    for f in t["edits"]:
        w = git_top(f)[0]
        if w:
            trees.setdefault(real(w), (w, set()))[1].add(f)
    for d in t["dirs"]:
        w, linked = git_top(d)
        if w and linked and os.path.isdir(d):
            trees.setdefault(real(w), (w, set()))
    for d in t["went"] + t["cin"]:  # reading in a shared checkout leaves nothing; making a branch or a commit there may
        w = git_top(d)[0]
        if w and os.path.isdir(w):
            trees.setdefault(real(w), (w, set()))
    # The repositories it worked in: each of those working trees', the project's, and each folder's it ran in. A
    # folder that is gone is looked for from the nearest one still there, which finds the repository a removed
    # worktree was under.
    tops, repos = {}, {}
    for w in ([top] if top else []) + [w for w, _ in trees.values()] + [git_top(d)[0] for d in t["dirs"]]:
        if w and os.path.isdir(w):
            tops.setdefault(real(w), w)
    for w in tops.values():
        r = git.repo(w)
        if r is None:
            unread.append("git in %s" % short(w))
        else:
            repos.setdefault(*r)
    home = (git.repo(top) or (None,))[0] if top else None

    def where(rid, b):  # a branch's key, and its repository where that isn't the project's
        return (b, "") if rid == home else ("%s@%s" % (b, rid), " in %s" % short(repos[rid], 50))
    said = "\n".join(t["made"])
    adds = [c for c in t["made"] if "worktree" in c]
    # the branches the log names in a folder that is gone since (a worktree it worked in, removed), and the ones git
    # said its commits went to
    been = set(t["on"]) | {b for d, b in (x for x in t["at"] if isinstance(x, list) and len(x) == 2) if not os.path.isdir(d)}
    own = {}  # in each repository, the branches that are its own
    for rid, w in repos.items():
        m, listed = git.mains(w), git(w, "worktree", "list", "--porcelain")
        if m is None or listed is None:
            unread.append("git in %s%s" % (short(w), "" if listed is None else " (which branch is its main)"))
            continue
        own[rid] = {b for b in m[2] if b != m[0] and (b in been or named(b, said))}
        rows = worktrees(listed)
        for wt, b in rows[1:]:  # a working tree on a branch of its own, or one its own command made
            names = {wt, wt.replace(os.sep, "/")} | {
                os.path.relpath(wt, base).replace(os.sep, "/") for base in {rows[0][0], top or rows[0][0]}
                if os.path.splitdrive(wt)[0].lower() == os.path.splitdrive(base)[0].lower()}
            if b in own[rid] or any(n in c for n in names for c in adds) or any(named(os.path.basename(wt), c) for c in adds):
                trees.setdefault(real(wt), (wt, set()))
    seen = set()  # the branches a working tree's own lead already speaks for
    added_in = {real(w) for w in (git_top(d)[0] for d in t["cin"]) if w}
    for _, (w, mine) in sorted(trees.items()):
        if not os.path.isdir(w):
            continue
        linked = os.path.isfile(os.path.join(w, ".git"))
        status = git(w, "status", "--porcelain", "-z")
        if status is None:
            unread.append("git in %s" % short(w))
            continue
        changed = status_rows(status)
        if not linked:  # a checkout others work in too: only what it edited itself is its own
            rel = {r for f in mine for r in (path_in(f, w), path_in(os.path.realpath(f), os.path.realpath(w))) if r}

            def its(c, rel=rel):
                c = same(c) if c else ""
                return c in rel or (c.endswith("/") and any(r.startswith(c) for r in rel))
            changed = [(c, old) for c, old in changed if its(c) or its(old)]
        if changed:
            n = lines_in(w, [c for c, _ in changed], git)
            lead("worktree", real(w), "%d uncommitted file%s%s in %s" % (
                len(changed), s(len(changed)), " (%d line%s)" % (n, s(n)) if n else "", short(w, 70)), path=w)
        # What its HEAD holds is its own in a linked worktree, and in a shared checkout it added commits in
        if linked or real(w) in added_in:
            branch = (git(w, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
            n, r = git.ahead(w, "HEAD"), git.repo(w)
            if n is None or r is None:
                unread.append("git in %s" % short(w))
            elif n:
                seen.add((r[0], branch))
                if branch in ("", "HEAD"):
                    lead("branch", real(w), "%d commit%s on a detached HEAD in %s that main doesn't hold" % (
                        n, s(n), short(w, 70)), path=w, ref="HEAD")
                else:
                    key, there = where(r[0], branch) if r[0] in repos else (branch, "")
                    lead("branch", key, "%d commit%s on %s that main doesn't hold%s" % (n, s(n), branch, there), path=w, ref="HEAD")
    for rid in sorted(own):
        for b in sorted(own[rid]):
            if (rid, b) in seen:
                continue
            n = git.ahead(repos[rid], "refs/heads/" + b)
            if n is None:
                unread.append("git in %s" % short(repos[rid]))
            elif n:
                key, there = where(rid, b)
                lead("branch", key, "%d commit%s on %s that main doesn't hold%s" % (n, s(n), b, there), path=repos[rid],
                     ref="refs/heads/" + b)
    blind = {}  # the pull requests that couldn't be read, by why
    for u in t["prs"]:
        owner, name, num = PR_URL.match(u).groups()
        # Its repository's checkout here, among the repositories it worked in: the one whose origin is that
        # repository. Else one whose origin has that name under another owner: a repository that changed owner
        # keeps its numbers, and a fork has numbers of its own. There a merge counts only where its subject names
        # the pull request's owner as where the branch came from; any other #N in main's log could be either's.
        near = [(w, git(w, "config", "--get", "remote.origin.url") or "") for w in repos.values()]
        tail = r"(?:\.git)?/?\s*$"
        exact = next((w for w, url in near if re.search(r"[/:]%s/%s%s" % (re.escape(owner), re.escape(name), tail), url, re.I)), None)
        here = exact or next((w for w, url in near if re.search(r"[/:]%s%s" % (re.escape(name), tail), url, re.I)), None)
        merged = git.merged(here) if here else None
        if merged is None:
            blind.setdefault("git in %s" % short(here) if here else
                             "no checkout of %s/%s is among what it touched" % (owner, name), []).append(int(num))
        elif num not in merged:
            lead("pr", u, "its pull request #%s is not merged into main, as this checkout last fetched it" % num, url=u)
        elif not exact and owner.lower() not in merged[num]:
            blind.setdefault("the checkout in %s is of another owner's %s, and its main holds a #%s that could be either's" % (
                short(here), name, num) if len(t["prs"]) == 1 else
                "the checkout in %s is of another owner's %s, whose main holds that number too" % (short(here), name),
                []).append(int(num))
    for why, nums in blind.items():
        unread.append("pull request%s %s (%s)" % (s(len(nums)), ", ".join("#%d" % n for n in sorted(nums)[:6]) + (
            " and %d more" % (len(nums) - 6) if len(nums) > 6 else ""), why))
    if handoffs is None:
        unread.append("the handoffs (runwatch didn't answer)")
    for h in handoffs or []:
        for_it = h.get("target") == sid and target_here(h)
        if for_it or any(str(h.get("id") or "").startswith(r) for r in t["ran"]):
            lead("handoff", str(h.get("id")), "a handoff %s is still open: \"%s\"" % (
                "for it" if for_it else "it ran", one_line(str(h.get("title") or os.path.basename(str(h.get("path") or ""))), 90)),
                handoff=h.get("id"), **({"path": h["path"]} if h.get("path") else {}))
    return left, sorted(set(unread))


def left_loose(sid, left, handoffs, git):
    """Of what an ended session left open, what nothing else carries, for the list to stay short. A question has its own
    line. An open pull request or handoff is followed where it is, and speaks for the session's last reply (what it says
    is left is what they say) and, where it is a pull request, for a branch that origin holds whole."""
    pr = any(v["kind"] == "pr" for v in left)
    carried = pr or any(v["kind"] == "handoff" for v in left) or any(h.get("from") == sid for h in handoffs or [])

    def pushed(v):
        out = git(v["path"], "rev-list", "--count", v["ref"], "--not", "--remotes=origin")
        return bool(out) and out.strip() == "0"
    return [v for v in left if not (v["kind"] in ("ask", "pr", "handoff") or v["kind"] == "reply" and carried
                                    or v["kind"] == "branch" and pr and pushed(v))]


def handed_on(left, unread, t):
    """Whether a cold session is one runwatch's queue started that did its unit and handed the rest on: it closed the
    handoff it was started for, the person typed nothing in it, and all it left open is its last reply saying what is
    left. The queue has it write that as a fresh handoff, which is listed where it is. With any other lead, or one
    that couldn't be read, it is not (a handoff still open is a lead of its own: `left_open`)."""
    return bool(left) and not unread and all(v["kind"] == "reply" for v in left) and not t["said"] and any(
        a.startswith(b) or b.startswith(a) for a in t["queue"] for b in t["closed"])


def sweep(folder=None, days=14, now=None, root=None, handoffs=None, running=None, quick=False):
    """A project's loose ends: questions an agent left hanging, big sessions whose cache has cooled, commits not
    released or a package with no release path, and handoffs to or from its sessions. Each has an id that holds what
    it is, so one that was cleared or muted stays away until it changes."""
    now, root = now or time.time(), root or ROOT
    folder = os.path.abspath(folder or os.getcwd())
    where = os.path.join(root, folder_key(folder))
    me = os.environ.get("CLAUDE_CODE_SESSION_ID")
    paths = [p for p in glob.glob(os.path.join(where, "*.jsonl")) if os.path.getmtime(p) >= now - days * 86400]
    ids = {os.path.basename(p)[:-len(".jsonl")] for p in glob.glob(os.path.join(where, "*.jsonl"))}  # this folder's sessions
    running = live() if running is None else running
    leaves = []

    def leaf(kind, key, who, what, at, play, name, **source):  # name: what doing it is called, for a reply in words
        # source: where it comes from, for a tool to act on (a session and its node, a handoff and its file)
        leaves.append(dict({"id": "%s:%s" % (kind, hashlib.sha256(key.encode()).hexdigest()[:10]), "kind": kind,
                            "who": who, "what": what, "at": at, "play": play, "name": name}, **source))
    # a session another carries on (picked up with resume, folded and cleared, or continued in one that Claude Code
    # names at its log's end) is not a loose end: its thread, and its last question, went on in the one that carries it
    carried = {came_from(p) for p in paths} - {None}
    folded = {x["session"] for x in folds_waiting(now)}  # a fold waits for its /clear there, and says so there
    let_go = handed = 0
    handoffs = handoffs_now() if handoffs is None else handoffs  # an Unread: runwatch is here and didn't answer
    git, logs = Trees(), left_kept(folder)
    reading = 0  # seconds spent on small sessions' logs
    for p in sorted(paths, key=os.path.getmtime, reverse=True):
        sid = os.path.basename(p)[:-len(".jsonl")]
        i = tail(p)
        if sid == me or machine_run(i["entrypoint"] or ""):  # a program's run: no one to answer or pick it up
            continue
        if sid[:8] in carried or i["continued"]:
            continue
        ask = last_ask(p)
        if ask and ask[1] and now - ask[1] > TTL:  # left hanging: more than the cache's life ago
            open_in = (", still open " + where_it_runs(running[sid])) if sid in running else ""
            leaf("ask", sid + ask[0], "you", "%s asked you something, unanswered%s: \"%s\"" % (sid[:8], open_in,
                 one_line(masked(ask[0]), 140)), ask[1], "answer it there, or %s resume %s" % (YOU, sid[:8]),
                 "answer %s" % sid[:8], session=sid, **({} if quick else {"node": asked_in(p, ask[0])}))
        if i["last"] + TTL > now:
            continue
        if i["window"] < 100000:
            # Too small for its size to matter, so it is a loose end only where the person spoke in it, it has ended,
            # and something in it is left open that nothing else carries. Most hold none of their words: that is asked
            # first, since git is slower.
            if sid in running or sid in folded:
                continue
            loose = []
            try:
                began = time.monotonic()
                t = touched_kept(sid, p, logs, read=not quick or reading < QUICK_READ)
                reading += time.monotonic() - began
                if t is None:
                    continue
                said = t["said"]
                known = None if isinstance(handoffs, Unread) else handoffs
                left, unread = left_open(sid, p, i, ask, folder, known, git, logs) if said else ([], [])
                loose = left_loose(sid, left, known, git)
            except Exception as err:  # never the whole sweep for one session: what it left isn't known, so it isn't said
                unread = ["what it left open (%s)" % type(err).__name__]
            if loose:
                pick = "reopen it with %s resume %s" % (YOU, sid[:8])
                leaf("cooled", "%s:%d" % (sid, int(i["last"])), "you", "you last said \"%s\" in %s, which ended with "
                     "something open" % (one_line(said[0], 110), sid[:8]), i["last"], cooled_play(pick, loose, unread),
                     "hand off what %s left open" % sid[:8], session=sid, pick=pick, left=loose, unread=unread, ended=True)
            continue
        # A cold session is let go without a word only when nothing is left open in it: its last turn ended on the
        # agent's answer with no question and nothing said to be left, no working tree, branch or pull request of
        # its own waits, and no handoff of its own is open. Then it goes once it is folded or has sat a day: until
        # then, picking it up folded is worth saying. One with anything open, or whose leads couldn't be read, is
        # listed whatever its age, and only the person lets it go. The one exception is a conversation of runwatch's
        # queue that handed its work on (handed_on): its last reply says what is left, and that is all, so it goes.
        passed = False
        try:
            left, unread = left_open(sid, p, i, ask, folder, None if isinstance(handoffs, Unread) else handoffs, git, logs)
            passed = handed_on(left, unread, touched_kept(sid, p, logs))
        except Exception as err:  # never the whole sweep for one session: it stays listed, and says what broke
            left, unread = [], ["what it left open (%s)" % type(err).__name__]
        if passed:
            handed += 1
        elif not left and not unread and (sid in folded or now - i["last"] > LET_GO):
            let_go += 1
        elif left or unread or len([x for x in leaves if x["kind"] == "cooled" and not (x["left"] or x["unread"])]) < 6:
            st = {} if quick else status_of(p, level_in_force(), now)  # quick: the yard counts, it doesn't price
            prices = " ($%.2f folded, against $%.2f to reopen)" % (st["fresh_usd"], st["cold_usd"]) \
                if st.get("fresh_usd") is not None and st.get("cold_usd") is not None else ""
            pick = "pick it up folded%s" % prices
            leaf("cooled", "%s:%d" % (sid, int(i["last"])), "you", "%s: %dk tokens, cold, on \"%s\"%s" % (
                sid[:8], i["window"] // 1000, one_line(masked(i["said"]), 70), (", still open " + where_it_runs(running[sid]))
                if sid in running else ""), i["last"], cooled_play(pick, left, unread),
                ("hand off what %s left open" if left else "let %s go") % sid[:8], session=sid, pick=pick, left=left,
                unread=unread)
    if logs.pop("new", None):  # kept for the next sweep: a cold log doesn't change, and reading one whole is slow
        logs["logs"] = {k: v for k, v in logs["logs"].items() if k in ids}
        try:
            write_whole(left_file(folder), json.dumps(logs))
        except OSError:
            pass
    rel = release_state(folder)
    if rel and rel["tag"] and rel["since"]:
        n = len(rel["since"])
        leaf("release", "%s:%d" % (rel["tag"], rel["at"]), "me", "%d commit%s since %s: %s" % (
            n, "" if n == 1 else "s", rel["tag"], one_line("; ".join(rel["since"][:3]), 110)), None,
            "release them" + (" through the release lane" if rel["path"] else ""), "release")
    if rel and rel["publishes"] and not rel["path"]:
        leaf("path", rel["top"], "me", "it publishes a package, and has no release path", None,
             "release-lane init %s" % short(rel["top"]) if shutil.which("release-lane") else "publish from a version tag",
             "add a release path")
    name = os.path.basename(folder.rstrip(os.sep))
    sent = {}  # this project's handoffs still out, by the session each is for and what it says it waits on
    for h in handoffs:
        to, frm = str(h.get("to") or ""), str(h.get("from") or "")
        # by session id where runwatch gives one; a name only where it can't, since two folders can share a name
        target = h.get("target")
        ours_to = target in ids if isinstance(target, str) and target and target_here(h) else \
            (to == name or (len(to) >= 6 and any(i.startswith(to) for i in ids)))
        ours_from = frm in ids if frm else h.get("from_name") == name
        title = one_line(str(h.get("title") or os.path.basename(str(h.get("path") or ""))), 110)
        # runwatch sent it to that machine, and shows it to no session on this one, though one here fits it
        far = str(h.get("sent") or "")
        if ours_to and not ours_from:
            leaf("handoff-in", str(h.get("id")), "me", "a handoff for this project from %s: \"%s\"" % (
                h.get("from_name") or frm[:8], title), h.get("at"), "read it, act on it, mark it done",
                "read \"%s\"" % first_words(title), handoff=h.get("id"), path=h.get("path"))
        elif ours_from and not ours_to:
            sent.setdefault((to, waits_on(h), far), []).append((h, title))
    # Several handoffs to one session that wait on one thing are one loose end, and one that waits on the person is
    # theirs, with what to open: four lines "waiting on others" hid that all four waited on one approval of theirs.
    # Those runwatch sent to another machine are apart from those it shows here, since only the second are seen.
    for (to, waits, far), group in sent.items():
        h, title = group[0]
        state = str(h.get("target_state") or "").replace("no such session here", "not on this machine")
        if far:
            state = "; ".join(x for x in (state, "runwatch sent it to %s and shows it to no session here" % far) if x)
        ids, n = [str(x.get("id")) for x, _ in group], len(group)
        at = min((x.get("at") for x, _ in group if x.get("at")), default=None)
        source = dict(handoff=h.get("id"), path=h.get("path"), **({"waits": waits} if waits else {}),
                      **({"handoffs": ids, "paths": [x.get("path") for x, _ in group]} if n > 1 else {}))
        claimed = [str(x.get("id")) for x, _ in group if handoff_claimed(x, running)]
        if claimed:
            source["claimed"] = claimed
        if len(claimed) == n:
            play, reply = "claimed, wait for a reply", "wait for %s" % to
        elif claimed:
            play = "%d of %d claimed, check only the unclaimed handoffs if they stall" % (len(claimed), n)
            reply = "check the unclaimed handoffs to %s" % to
        else:
            play, reply = "nothing yet: tell it again if it stalls", "tell %s again" % to
        kind, _, rest = waits.partition(" ")
        if n == 1 and not waits:
            leaf("handoff-out", ids[0], "waiting", "to %s%s: \"%s\"" % (to, " (%s)" % state if state else "", title),
                 at, play, "%s: \"%s\"" % (reply, first_words(title)), **source)
            continue
        titles = "; ".join("\"%s\"" % first_words(t, 7) for _, t in group[:2]) + (" and %d more" % (n - 2) if n > 2 else "")
        count = "%d handoff%s" % (n, "" if n == 1 else "s")
        if kind.lower() == "owner":
            # runwatch's label for the link ("Approve o/r#6"), where it gives one: what opening it is for
            label = next((str(x["waits"]["label"]).strip() for x, _ in group
                          if isinstance(x.get("waits"), dict) and x["waits"].get("label")), "")
            play = "open %s%s" % (rest.strip(), " (%s)" % label if label else "") if rest.strip() else \
                label or "do what they wait on"
            leaf("handoff-out", "+".join(sorted(ids)) + waits, "you", "%s to %s wait%s on you: %s" % (
                count, to, "s" if n == 1 else "", titles), at, play, "open what %s waits on" % to, **source)
        else:
            on = "the release of %s" % rest.strip() if kind.lower() == "release" and rest.strip() else waits
            leaf("handoff-out", "+".join(sorted(ids)) + waits, "waiting", "to %s%s: %s%s: %s" % (
                to, " (%s)" % state if state else "", count, ", waiting for %s" % on if on else "", titles), at,
                "nothing to do until then" if on else play, "wait for %s" % on if on else reply, **source)
    st = sweep_state(folder)

    def gone(x):
        """Let go before, and nothing new since: a cold session comes back when it shows something left open that
        it didn't show when it was let go (one let go before leads were read was shown only how it ended)"""
        was = st["cleared"].get(x["id"])
        seen = None if was is None else was["leads"] if isinstance(was.get("leads"), list) else ["ask", "turn"]
        return seen is not None and not any(v["key"] not in seen for v in x.get("left") or [])
    kept = [x for x in leaves if not gone(x) and x["kind"] not in st["muted"]]
    order = {w: k for k, (w, _) in enumerate(WHO)}
    # the big cold sessions last of the person's: they are listed for their size, the others for what waits in them
    kept.sort(key=lambda x: (order[x["who"]], x["kind"] == "cooled" and not x.get("ended"), -(x["at"] or now)))
    for n, x in enumerate(kept, 1):
        x["n"] = n
    lapses = report(7, root=root, now=now, only=where)
    # another session running in this folder may be on one of these moves already (a release it drives, a handoff it
    # acts on): name it, so a call is checked against it before it is made. One the list shows already is left out.
    mine = me or os.path.basename(this_session()[0] or "")[:-len(".jsonl")]
    shown = {x.get("session") for x in kept}
    here = [{"session": sid, "name": str(r.get("name") or ""), "state": str(r.get("state") or ""),
             "since": r.get("since") if isinstance(r.get("since"), (int, float)) else None,
             "where": where_it_runs(r), "said": one_line(masked(str(r.get("said") or "")), 90)}
            for sid, r in sorted(running.items()) if sid != mine and r.get("cwd") and same_place(str(r["cwd"]), folder)]
    # busy: working, or stopped with a command of its own still running that began lately (a lander, an agent); one
    # left running for hours (a watcher) doesn't hold a sweep off for ever
    busy = [s for s in here if s["state"] == "working" or s["state"] == "done-running" and s["since"] is not None
            and now - s["since"] < BUSY_RUNNING]
    return {"project": name, "folder": folder, "now": now, "leaves": kept, "muted": st["muted"],
            "live_here": [s for s in here if s["session"] not in shown], "busy_here": busy,
            "cleared_before": len([x for x in leaves if gone(x)]), "let_go": let_go,
            "handed_on": handed,
            "last": st["runs"][-1] if st["runs"] else None,
            "numbers": {"lapses": lapses["lapses"], "lapse_usd": lapses["lapse_usd"], "spend_usd": lapses["spend_usd"],
                        "looking": lapses["looking"]}}


def sweep_yard(days=14, now=None, root=None, handoffs=None, running=None):
    """Every project with sessions in the last `days`, swept: one line each, the fullest first, to pick which to clean.
    A project is a folder Claude Code keeps sessions for; its own folder is read from its newest session."""
    now, root = now or time.time(), root or ROOT
    handoffs = handoffs_now() if handoffs is None else handoffs
    running = live() if running is None else running
    rows = []
    for where in glob.glob(os.path.join(root, "*")):
        paths = sorted((p for p in glob.glob(os.path.join(where, "*.jsonl")) if os.path.getmtime(p) >= now - days * 86400),
                       key=os.path.getmtime, reverse=True)
        if not paths:
            continue
        folder = project_folder(where, paths)
        if not folder or scratch(folder):
            continue
        r = sweep(folder, days=days, now=now, root=root, handoffs=handoffs, running=running, quick=True)
        by = {w: len([x for x in r["leaves"] if x["who"] == w]) for w, _ in WHO}
        oldest = min((x["at"] for x in r["leaves"] if x["at"]), default=None)
        rows.append(dict({"project": r["project"], "folder": folder, "loose": len(r["leaves"]), "by": by,
                          "oldest": oldest, "lapse_usd": r["numbers"]["lapse_usd"],
                          "kinds": sorted({x["kind"] for x in r["leaves"]})}, **sweep_due(r)))
    names = [r["project"] for r in rows]
    for r in rows:  # two folders with one name: say which by its parent too
        if names.count(r["project"]) > 1:
            r["project"] = os.path.join(os.path.basename(os.path.dirname(r["folder"].rstrip(os.sep))), r["project"])
    rows.sort(key=lambda x: (-x["loose"], -x["lapse_usd"]))
    y = {"now": now, "days": days, "projects": rows}
    if root == ROOT:  # this machine's own yard: kept, so a session's start reads it rather than sweeping
        save_yard(y)
    return y


def project_folder(where, paths):
    """A Claude Code project's own folder, read from the newest of its sessions (`paths`, newest first) that is in it: one
    at work in a worktree, say, names that instead. None for a folder whose sessions moved and that is gone, or a name
    that doesn't map back: not a project here"""
    newest = None
    for folder in (tail(p)["cwd"] for p in paths):
        if folder and folder_key(os.path.abspath(folder)) == os.path.basename(where) and (not newest or os.path.isdir(folder)):
            return folder
        newest = newest or folder
    return None


def scratch(folder):
    """A folder that is never a project: one Claude Code gives a session for scratch work
    (<temp>/claude-<uid>/.../scratchpad), or one in the cache folder, where a tool runs its own sessions (runwatch's
    in ~/.cache/runwatch: swept as a project, it showed every handoff to runwatch a second time), or in ctxtree's own
    state folder (test sessions: a benchmark's thousand folders there took a sweep of every project from 6 s to 36)"""
    real = os.path.realpath(folder)
    parts = real.split(os.sep)
    cache = os.path.realpath(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"))
    return real.startswith((cache + os.sep, os.path.realpath(state_dir()) + os.sep)) or "scratchpad" in parts and \
        any(p.startswith("claude-") for p in parts[:parts.index("scratchpad")])


def same_place(a, b):
    """One folder, links resolved: a session's folder as runwatch gives it, and the folder swept"""
    return bool(a and b) and os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def sweep_due(r, st=None):
    """Whether a project's sweep is due, and whether it is safe now. Due: a loose end someone here can move (the user,
    or the agent on their yes), or a wait on another session past SWEEP_STALL, that no sweep here has shown yet; or
    moves a sweep showed and the user left, once SWEEP_AGAIN has passed. Not due when all of it waits on others, or
    nothing is new since the last sweep. Safe: no other session is working in the folder, where a sweep could cross
    one of its moves (a release it drives, a handoff it acts on); else `busy` names them."""
    now, st = r["now"], st if st is not None else sweep_state(r["folder"])
    seen = {v.get("id") for v in st["shown"].values() if isinstance(v, dict)}
    moves = [x for x in r["leaves"] if x["who"] in ("you", "me")]
    stalled = [x for x in r["leaves"] if x["who"] == "waiting" and x["at"] and now - x["at"] > SWEEP_STALL]
    new = [x for x in moves + stalled if x["id"] not in seen]
    last = r["last"]["at"] if r.get("last") else None
    since = " since the sweep %s" % ago(now - last) if last else ""
    if new and last:
        why = "%d new%s" % (len(new), since)
    elif new:
        why = "never swept here"
    elif moves and last and now - last > SWEEP_AGAIN:
        why = "%d left at the sweep %s" % (len(moves), ago(now - last))
    else:
        why = None
    busy = ["%s %s" % ("%s (%s)" % (s["name"], s["session"][:8]) if s["name"] else s["session"][:8],
                       "is working" if s["state"] == "working" else "has a command of its own running")
            for s in r.get("busy_here") or []]
    return {"due": bool(why), "why": why or ("nothing new%s" % since if moves or stalled else "nothing to move"),
            "moves": len(moves), "stalled": len(stalled), "new": [x["id"] for x in new], "safe": not busy, "busy": busy}


def yard_file():
    return os.path.join(state_dir(), "yard.json")


def save_yard(y):
    """Kept whole or not at all: runwatch's poll and a person's run can write at once, each through a file of its own"""
    with contextlib.suppress(OSError):  # not kept: a session's start sweeps its own folder instead, once a day, as before
        write_whole(yard_file(), json.dumps(y))


def yard_seen(now):
    """The last yard swept on this machine, if it is recent enough to answer for it (YARD_FRESH), else None"""
    try:
        with open(yard_file(), encoding="utf-8") as f:
            y = json.load(f)
    except (OSError, ValueError):
        return None
    return y if isinstance(y, dict) and isinstance(y.get("now"), (int, float)) and 0 <= now - y["now"] <= YARD_FRESH \
        else None


def due_first(projects):
    """The projects whose sweep is due: those safe now first, then the most to move"""
    return sorted((p for p in projects if p.get("due")), key=lambda p: (not p["safe"], -p["moves"], -p["stalled"]))


def say_due(y):
    """The sweeps due across the yard, those safe now first and the fullest first, and where to run the first"""
    due = due_first(y["projects"])
    rest = [p for p in y["projects"] if not p.get("due")]
    out = ["ctxtree sweep · due · %d of %d project%s" % (len(due), len(y["projects"]), "" if len(y["projects"]) == 1 else "s"), ""]
    if not due:
        out.append(" 🍂 no sweep is due anywhere.")
    for p in due:
        what = ", ".join(n for n in ("%d yours" % p["by"]["you"] if p["by"]["you"] else "",
                                     "%d the agent's" % p["by"]["me"] if p["by"]["me"] else "",
                                     "%d waiting over %d days" % (p["stalled"], SWEEP_STALL // 86400) if p["stalled"] else "") if n)
        out.append("  %-22s %-9s %s: %s%s" % (p["project"][:22], "safe now" if p["safe"] else "wait", what, p["why"],
                                              "; %s there" % " and ".join(p["busy"]) if p["busy"] else ""))
    if rest:
        out += ["", " Not due: %s" % "; ".join("%s (%s)" % (p["project"], p["why"]) for p in rest)]
    first = next((p for p in due if p["safe"]), None)
    if first:
        out += ["", " Next: cd %s && %s sweep (or /ctxtree:sweep in a session there)." % (short(first["folder"], 80), YOU)]
    elif due:
        out += ["", " Every sweep due waits for a session working there to stop."]
    return "\n".join(out)


def say_yard(y):
    rows = y["projects"]
    out = ["ctxtree sweep · every project · %d with sessions in the last %g days" % (len(rows), y["days"]), ""]
    if not rows:
        return out[0] + "\n\n 🍂 nothing to sweep anywhere."
    out.append(" %-22s %5s  %5s %7s %7s  %-12s %s" % ("project", "loose", "yours", "agent's", "waiting", "oldest",
                                                     "reopened cold, this week"))
    clean = [r["project"] for r in rows if not r["loose"]]
    for r in [r for r in rows if r["loose"]]:
        age = ago(y["now"] - r["oldest"]).replace(" ago", "") if r["oldest"] else "-"
        out.append(" %-22s %5d  %5d %7d %7d  %-12s %s" % (r["project"][:22], r["loose"], r["by"]["you"], r["by"]["me"],
                                                     r["by"]["waiting"], age, "$%s" % format(round(r["lapse_usd"]), ",")
                                                     if r["lapse_usd"] else "-"))
    if clean:
        out.append(" nothing to sweep in %s" % ", ".join(clean))
    top = next((r for r in rows if r["loose"]), None)
    if top:
        out += ["", " The fullest: %s. Sweep it there: cd %s && %s sweep (or /ctxtree:sweep in a session there)." % (
            top["project"], short(top["folder"], 80), YOU)]
    return "\n".join(out)


def shown_of(x):
    """What the sweep keeps of a loose end it showed: for a cold session, also what it left open, by key and in words"""
    return dict({"id": x["id"], "what": x["what"]}, **({"leads": [v["key"] for v in x["left"]],
                                                       "left": [v["what"] for v in x["left"]]} if "left" in x else {}))


def cooled_play(pick, left, unread, listed=False):
    """What to do about a cold session: with something left open, pick it up or hand that off (`listed`: the leads are
    on lines of their own above, as the terminal shows them); with nothing, pick it up or let it go. What couldn't
    be read is said: then it isn't known that nothing is open."""
    could = " (couldn't read: %s)" % ", ".join(unread) if unread and not listed else ""
    if left:
        return "%s, or hand off what's open%s%s" % (pick, "" if listed else ": " + "; ".join(v["what"] for v in left), could)
    if unread:
        return "%s; what it left open isn't known%s, so it stays until you let it go" % (pick, could)
    return "nothing left open: %s, or let it go" % pick


def remember_sweep(r):
    """Keep what was shown, so `sweep clear 2` means the 2 the user saw, and one line of each sweep for the trend"""
    st = sweep_state(r["folder"])
    st["shown"] = {str(x["n"]): shown_of(x) for x in r["leaves"]}
    last = st["runs"][-1] if st["runs"] else None
    if not last or r["now"] - last["at"] > 600 or last["found"] != len(r["leaves"]):
        st["runs"] = (st["runs"] + [{"at": r["now"], "found": len(r["leaves"])}])[-50:]
    save_sweep(r["folder"], st)


def say_sweep(r):
    leaves, last = r["leaves"], r["last"]
    by = {w: [x for x in leaves if x["who"] == w] for w, _ in WHO}
    head = "ctxtree sweep · %s · %s" % (r["project"], "first sweep" if not last else "last sweep %s, %d loose end%s then" % (
        ago(r["now"] - last["at"]), last["found"], "" if last["found"] == 1 else "s"))
    num, out = r["numbers"], [head, ""]
    money = "reopening cold sessions here this week: $%s (%d time%s)" % (
        format(round(num["lapse_usd"]), ","), num["lapses"], "" if num["lapses"] == 1 else "s") if num["lapses"] else ""
    if not leaves:
        out.append(" 🍂 nothing lying around here.%s" % ("   " + money if money else ""))
    else:
        counts = " · ".join("%d %s" % (len(by[w]), {"you": "yours", "me": "the agent's", "waiting": "waiting"}[w]) for w, _ in WHO if by[w])
        out.append(" 🍂 %d loose end%s · %s%s" % (len(leaves), "" if len(leaves) == 1 else "s", counts, "      " + money if money else ""))
        for w, title in WHO:
            if by[w]:
                out += ["", " " + title]
                for x in by[w]:
                    age = ago(r["now"] - x["at"]).replace(" ago", "") if x["at"] else ""
                    out.append("  %2d  %s%s" % (x["n"], x["what"], "   (%s)" % age if age else ""))
                    notes = ["left open: %s" % v["what"] for v in x.get("left") or []] + \
                        ["couldn't read: %s" % v for v in x.get("unread") or []]
                    out += ["      " + v for v in notes[:6]] + (
                        ["      and %d more (%s sweep --json has them all)" % (len(notes) - 6, YOU)] if len(notes) > 6 else [])
                    out.append("      → %s" % (cooled_play(x["pick"], x["left"], x["unread"], listed=True)
                                               if x.get("left") or x.get("unread") else x["play"]))
        if r.get("live_here"):
            out += ["", " ALSO LIVE IN THIS FOLDER: before making a move, check it isn't one of theirs already"]
            for s in r["live_here"]:
                held = r["now"] - s["since"] if s["since"] else 0
                held = " for %s" % ago(held).replace(" ago", "") if held >= 120 else ""
                out.append("      %s%s: %s%s, %s%s" % (
                    s["session"][:8], ' "%s"' % s["name"] if s["name"] else "", s["state"] or "running", held,
                    s["where"], '; last said: "%s"' % s["said"] if s["said"] else ""))
    lk = num["looking"]
    if lk.get("sessions"):
        out += ["", " THE NUMBERS   this week here: agents looked back in %d of %d session%s%s" % (
            lk["looked"], lk["sessions"], "" if lk["sessions"] == 1 else "s",
            "; %d of %d compacted looked back after it" % (lk["compacted_looked"], lk["compacted"]) if lk["compacted"] else "")]
    tail_line = []
    if r["cleared_before"]:
        tail_line.append("%d let go before" % r["cleared_before"])
    if r.get("let_go"):
        tail_line.append("%d cold session%s let go by itself (ended on an answer; folded, or a day old), with nothing "
                         "left open" % (r["let_go"], "" if r["let_go"] == 1 else "s"))
    if r.get("handed_on"):
        tail_line.append("%d conversation%s of runwatch's queue let go by itself (closed its handoff; only its last "
                         "reply says what is left)" % (r["handed_on"], "" if r["handed_on"] == 1 else "s"))
    if r["muted"]:
        tail_line.append("kinds let go here: %s" % ", ".join(r["muted"]))
    if leaves:
        pick = sorted(leaves, key=lambda x: x["who"] != "me")[:2]  # an example reply, in words: the agent's moves first
        out += ["", " Reply in words: all, skip, or which to do, as in `%s`." % ", ".join(
            "%d %s" % (x["n"], x["name"]) for x in sorted(pick, key=lambda x: x["n"]))]
        if tail_line:
            out.append(" " + "; ".join(tail_line))
    elif tail_line:
        out += ["", " " + "; ".join(tail_line)]
    return "\n".join(out)


def sweep_act(folder, verb, items):
    """clear N...: done with, or let go; it stays away until it changes. mute KIND / unmute KIND: stop or start showing a
    kind of loose end in this project."""
    st = sweep_state(folder)
    if verb in ("mute", "unmute"):
        bad = [k for k in items if k not in KINDS]
        if bad or not items:
            sys.exit("the kinds are: %s" % ", ".join(KINDS))
        st["muted"] = sorted(set(st["muted"]) | set(items)) if verb == "mute" else [k for k in st["muted"] if k not in items]
        save_sweep(folder, st)
        return "Kinds let go here: %s" % (", ".join(st["muted"]) or "none")
    done, fresh = [], None
    for n in items:
        x = st["shown"].get(str(n)) or next((v for v in st["shown"].values() if v["id"] == n), None)
        if not x and re.fullmatch(r"[a-z-]+:[0-9a-f]{10}", str(n)):  # a leaf's id, as `sweep --json` gives it
            fresh = fresh or sweep(folder)["leaves"]
            x = next((shown_of(v) for v in fresh if v["id"] == n), None)
        if not x:
            sys.exit("no %r in the last sweep shown here, and no loose end here has that id: run %s sweep first"
                     % (n, YOU))
        st["cleared"][x["id"]] = dict({"at": time.time(), "what": x["what"]},
                                      **({"leads": x["leads"]} if isinstance(x.get("leads"), list) else {}))
        done.append("  " + one_line(x["what"], 120) + "".join("\n      it left open: " + one_line(w, 160)
                                                              for w in x.get("left") or []))
    save_sweep(folder, st)
    return "Let go of %d:\n%s" % (len(done), "\n".join(done))


def entry():
    """The ctxtree command"""
    import signal
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # piped into head: stop quietly
    for stream in (sys.stdout, sys.stderr):  # a console that can't show a character gets a ? instead of an error
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    entry()
