"""Tests on a small made-up transcript in Claude Code's shape. Run: python3 -m unittest discover -s tests"""
import contextlib, io, json, os, re, subprocess, sys, tempfile, time, types, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ctxtree  # noqa: E402

# Made-up project folders, absolute the way this system writes them (D:\home\me\app on Windows)
APP = os.path.abspath("/home/me/app")
WORK_APP = os.path.abspath("/home/me/work.app")

BIG = "x" * 20000


def setUpModule():
    """Settings, state, cache and archives in a folder of the suite's own. A test that sets none up for itself would
    read and write this machine's, and the first ctxtree without the fill to run there tidies what the fill left
    (fill_gone); a session's start removes what a cut-off write left (cut_off_gone)."""
    home = tempfile.TemporaryDirectory()
    names = ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME")
    was = {k: os.environ.get(k) for k in names + ("CLAUDE_PID", "CTXTREE_WARM", "CTXTREE_KEEPWARM")}
    os.environ.update({k: os.path.join(home.name, k) for k in names})
    os.environ.pop("CLAUDE_PID", None)  # run from inside Claude Code, the suite is no session of that process
    os.environ.pop("CTXTREE_KEEPWARM", None)  # run from a keeper's copy, the hooks would say nothing
    os.environ["CTXTREE_WARM"] = "off"  # no keeper left running from a test's Stop hook (KeepWarm turns it on)

    def back():
        for k, v in was.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        home.cleanup()
    unittest.addModuleCleanup(back)


def plain_environment(test):
    """For a test that reloads ctxtree: start without the variables npx and the plugin's launcher set, so the suite
    passes however it was started (npx sets npm_lifecycle_event for everything it runs)"""
    from unittest import mock
    env = mock.patch.dict(os.environ)
    env.start()
    test.addCleanup(env.stop)
    for name in ("npm_lifecycle_event", "CTXTREE_PLUGIN_BIN"):
        os.environ.pop(name, None)


def ts(minutes):
    from datetime import datetime, timedelta
    t = datetime(2026, 11, 30, 10) + timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def human(text, m):
    return {"type": "user", "timestamp": ts(m), "origin": {"kind": "human"}, "promptSource": "typed",
            "message": {"role": "user", "content": text}}


def says(mid, text, m):
    return {"type": "assistant", "timestamp": ts(m),
            "message": {"id": mid, "role": "assistant", "content": [{"type": "text", "text": text}]}}


def use(mid, uid, name, args, m, side=False):
    e = {"type": "assistant", "timestamp": ts(m),
         "message": {"id": mid, "role": "assistant", "content": [{"type": "tool_use", "id": uid, "name": name,
                                                                   "input": args}]}}
    if side:
        e["isSidechain"] = True
    return e


def result(uid, body, m, error=False):
    return {"type": "user", "timestamp": ts(m),
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": uid, "content": body,
                                                     "is_error": error}]}}


FIXTURE = [
    human("fix the tray icon", 0),
    says("m1", "Looking at the tray code.", 1),
    use("m1", "u1", "Read", {"file_path": "/repo/src/tray.rs"}, 1),
    result("u1", "line1\nline2\nSECRET_WORD here\n", 2),
    use("m2", "u2", "Edit", {"file_path": "/repo/src/tray.rs", "old_string": "a\nb", "new_string": "a\nb\nc"}, 3),
    result("u2", "The file was updated", 3),
    use("m3", "u3", "Bash", {"command": "git commit -m 'tray: fix icon'", "description": "Commit the tray fix"}, 4),
    result("u3", "[rust abc123] tray: fix icon", 4),
    {"type": "user", "isMeta": True, "timestamp": ts(5),
     "message": {"role": "user", "content": [{"type": "text", "text": "Stop hook feedback: all good"}]}},
    human("now the dock badge", 10),
    use("m4", "u4", "Bash", {"command": "cargo test", "description": "Run the tests"}, 11),
    result("u4", "error: 1 test failed", 12, error=True),
    use("m5", "u5", "Read", {"file_path": "/repo/side.rs"}, 12, side=True),
    use("m6", "u6", "Bash", {"command": "cat big.log", "description": "Read the big log"}, 13),
    result("u6", BIG, 13),
    human("and the menu", 200),
    {"type": "system", "subtype": "compact_boundary", "timestamp": ts(205),
     "compactMetadata": {"trigger": "auto", "preTokens": 900000}},
    {"type": "user", "isCompactSummary": True, "timestamp": ts(205),
     "message": {"role": "user", "content": "This session is being continued from a previous conversation."}},
    human("after compaction", 206),
    {"type": "user", "timestamp": ts(207), "origin": {"kind": "task-notification"}, "promptSource": "system",
     "message": {"role": "user", "content": "<task-notification><summary>Build finished</summary></task-notification>"}},
]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "abcdef12-0000-0000-0000-000000000000.jsonl")
        self.write(FIXTURE)
        self.s = ctxtree.Session(self.path)

    def tearDown(self):
        self.dir.cleanup()

    def write(self, entries, mode="w"):
        with open(self.path, mode) as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")

    def test_who_starts_a_turn(self):
        self.assertEqual([t.who for t in self.s.turns], ["you", "you", "you", "you", "task"])
        self.assertEqual(self.s.turns[0].words, "fix the tray icon")

    def test_calls_fold_to_one_line_each(self):
        g = [ctxtree.gist(c) for c in self.s.turns[0].calls()]
        self.assertEqual(g[0], "t1.1 Read: /repo/src/tray.rs → 3 lines")
        self.assertEqual(g[1], "t1.2 Edit: /repo/src/tray.rs (-2 +3 lines) → ok")
        self.assertEqual(g[2], "t1.3 Bash: Commit the tray fix → 1 line")
        self.assertIn("error: error: 1 test failed", ctxtree.gist(self.s.turns[1].calls()[0]))

    def test_episodes_split_at_commits_pauses_and_compactions(self):
        self.assertEqual(self.s.turns[0].commits, 1)
        self.assertEqual([[t.node for t in ep] for ep in self.s.episodes()],
                         [["t1"], ["t2"], ["t3"], ["t4", "t5"]])

    def test_a_tool_call_opens_to_exactly_what_the_transcript_holds(self):
        out = ctxtree.open_node(self.s, "t1.1")
        self.assertIn('"file_path": "/repo/src/tray.rs"', out)
        self.assertTrue(out.endswith("line1\nline2\nSECRET_WORD here\n"))
        self.assertIn(BIG, ctxtree.open_node(self.s, "t2.2"))

    def test_a_turn_opens_with_its_injected_notes(self):
        self.assertNotIn("Stop hook feedback", ctxtree.render_turn(self.s.turns[0]))
        self.assertIn("Stop hook feedback: all good", ctxtree.open_node(self.s, "t1"))
        self.assertIn("task notification: Build finished", ctxtree.open_node(self.s, "e4"))
        self.assertIsNone(ctxtree.open_node(self.s, "t9"))

    def test_search_reaches_tool_output(self):
        hits = ctxtree.search(self.s, "secret_word")
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0].startswith("t1.1 output:"))

    def test_open_find_gives_each_match_with_the_text_around_it_and_the_node_it_is_in(self):
        out = ctxtree.find_in(self.s, "t1", "secret_word", around=6)  # a turn: its calls' outputs are searched too
        self.assertEqual(out.splitlines()[0], "1 match for 'secret_word' in t1, 6 characters around each:")
        self.assertIn("t1.1 output, at 12 of 29 characters: …line2 SECRET_WORD here", out)
        out = ctxtree.find_in(self.s, "t1.1", "line", around=10)  # the second is in the first one's text: one place
        self.assertIn("t1.1 output, at 0 of 29 characters (2 matches): line1 line2 SE…", out)
        self.assertEqual(ctxtree.find_in(self.s, "t1.1", "zebra"), "nothing in t1.1 matches 'zebra'")
        self.assertIsNone(ctxtree.find_in(self.s, "t9", "x"))

    def test_open_find_keeps_each_place_short_however_close_the_matches(self):
        out = ctxtree.find_in(self.s, "t2.2", "x{100}", around=10, most=3)  # 20,000 x's: 200 matches side by side
        lines = out.splitlines()
        self.assertEqual(lines[0], "200 matches for 'x{100}' in t2.2, 10 characters around each:")
        self.assertEqual(len(lines), 5)
        self.assertTrue(all(len(line) < 200 for line in lines[1:4]), lines[1:4])
        self.assertEqual(lines[4], "… and 197 more places: narrow the pattern, or look in one of the nodes above")

    def test_a_pattern_that_is_not_a_regular_expression_is_searched_as_plain_text(self):
        rx, note = ctxtree.pattern_rx("tray (fix")
        self.assertTrue(rx.search("the Tray (fix) here"))
        self.assertIn("isn't a regular expression", note)
        self.assertEqual(ctxtree.pattern_rx("tray|dock")[1], "")
        self.assertEqual(ctxtree.search(self.s, "SECRET_WORD ("), [])  # once a traceback
        out = ctxtree.find_in(self.s, "t1.1", "SECRET_WORD (").splitlines()
        self.assertIn("isn't a regular expression", out[0])
        self.assertEqual(out[1], "nothing in t1.1 matches 'SECRET_WORD ('")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["search", self.path, "SECRET_WORD ["])
        self.assertEqual(out.getvalue().splitlines()[1], "nothing matches")
        self.assertIn("so it was searched for as plain text", out.getvalue().splitlines()[0])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["open", self.path, "t1", "--find", "secret_word", "--around", "5"])
        self.assertIn("t1.1 output, at 12 of 29 characters: …ine2 SECRET_WORD here…", out.getvalue())
        with self.assertRaises(SystemExit):
            ctxtree.main(["open", self.path, "t3", "--find", "x", "--upto", "t2"])

    def test_sidechains_are_left_out(self):
        self.assertNotIn("u5", [c.id for t in self.s.turns for c in t.calls()])

    def test_the_folded_view_is_much_smaller_and_keeps_every_word(self):
        folded = ctxtree.fold(self.s, None)[0]
        self.assertLess(len(folded), self.s.chars / 10)
        for words in ("fix the tray icon", "now the dock badge", "Looking at the tray code."):
            self.assertIn(words, folded)
        self.assertNotIn(BIG, folded)

    def long_session(self, rule="dont add test files for the jobs, sanne does those", turns=40):
        """A rule said once early on, then ordinary turns with answers long enough to push it out of the last turns"""
        rows = [human("make the first report. " + rule, 0), says("a0", "Done.", 1)]
        for i in range(1, turns):
            rows += [human("how many orders went to town %d" % i, i * 2), says("a%d" % i, "Answer %d. " % i + "figures " * 120, i * 2 + 1)]
        self.write(rows)
        return ctxtree.Session(self.path)

    def test_a_fold_carries_what_the_user_typed_in_the_turns_it_does_not_show(self):
        s = self.long_session()
        text, shown, _, _ = ctxtree.fold(s, 4000)
        self.assertLess(shown, 20)
        self.assertLessEqual(len(text), 4000 * ctxtree.CHARS)
        older, latest = text.split("## The last ")
        self.assertIn("t1: make the first report. dont add test files for the jobs, sanne does those\n", older)
        self.assertIn("An instruction here still holds unless a later one changes it.", older)
        for turn in s.turns:  # each message once: in the list, or with its turn
            self.assertEqual(("%s: how many" % turn.node in older) + ("### %s ·" % turn.node in latest), turn.n != 1, turn.node)
        self.assertIn("dont add test files", ctxtree.fold_in_place(s, 4000))
        self.assertIn("dont add test files", ctxtree.prime(s, 4000)[0])

    def test_a_fold_that_shows_every_turn_lists_nothing_twice(self):
        self.assertNotIn("What the user typed", ctxtree.fold(self.s, 24000)[0])
        self.assertNotIn("What the user typed", ctxtree.fold(self.long_session(), None)[0])

    def test_what_was_typed_is_cut_in_its_middle_then_the_shortest_and_the_oldest_go(self):
        def turn(n, words, who="you", aside=None):
            return types.SimpleNamespace(node="t%d" % n, n=n, who=who, words=words, aside=aside)
        long = "start " + "x" * 1600 + " end"
        some = [turn(1, long), turn(2, "yes"), turn(3, "never touch the old reports"), turn(4, "a notice", who="task"),
                turn(5, "a wrong turn", aside={"why": "wrong", "at": 0}), turn(6, "<command-name>/compact</command-name>")]
        out = ctxtree.typed_before(some, 5000)
        self.assertEqual([x.split(":")[0] for x in out.split("\n")[2:]], ["t1", "t2", "t3"])
        self.assertRegex(out, r"t1: start x+ \[\.\.\.\] x+ end\n")
        self.assertNotIn("left out", out)
        # only as much as it must, and only the longest: a list's middle point is as likely to be the one that matters
        points = [turn(n, "1. point one of %d 2. the rule in the middle %d 3. point three" % (n, n) + " more" * n) for n in range(1, 41)]
        whole = sum(len("%s: %s" % (t.node, t.words)) + 1 for t in points)
        out = ctxtree.typed_before(points, whole + 300)
        self.assertNotIn("[...]", out)
        out = ctxtree.typed_before(points + [turn(41, "a log " + "y" * 9000)], whole + 1200)
        self.assertEqual(out.count("[...]"), 1)
        self.assertEqual(out.count("the rule in the middle"), 40)
        self.assertGreater(len(out), whole + 900)  # the room is used
        many = [turn(n, "yes" if n % 2 else "rule number %d holds for every report" % n) for n in range(1, 101)]
        out = ctxtree.typed_before(many, 1500)
        self.assertLessEqual(len(out), 1500)
        self.assertNotIn(": yes", out)
        self.assertNotIn("t2: ", out)
        self.assertTrue(out.endswith("t100: rule number 100 holds for every report"))
        listed = len(out.split("\n")) - 3
        self.assertIn("This list is not whole (%d more, the shortest and the oldest, left out)." % (100 - listed), out)
        # a sentence in a language without spaces is not "a word or two"
        rule = ("\u30c6\u30b9\u30c8\u306f\u79c1\u304c\u65e5\u66dc\u306e\u591c\u306b\u5b9f\u884c\u3059\u308b\u306e\u3067"
                "\u5b9f\u884c\u3057\u306a\u3044\u3067\u304f\u3060\u3055\u3044")
        out = ctxtree.typed_before([turn(n, "yes") for n in range(1, 100)] + [turn(100, rule)] + [turn(n, "go on") for n in range(101, 200)], 800)
        self.assertIn("t100: " + rule, out)
        self.assertNotIn(": yes", out)
        self.assertEqual(ctxtree.typed_before(many, 200), "")
        self.assertEqual(ctxtree.typed_before([turn(4, "a notice", who="task")], 5000), "")

    def test_a_list_that_is_not_whole_names_the_command_that_reads_it_whole(self):
        s = self.long_session()
        self.assertNotIn("not whole", ctxtree.fold(s, 4000)[0])
        letter = "Dear all, " + "the garden was lovely. " * 30 + "%s " + "I must close now. " * 30
        rows = []
        for i in range(60):
            said = "please never run the tests, I do that." if i == 3 else "and that is all about number %d." % i
            rows += [human(letter % said, i * 2), says("a%d" % i, "Done %d." % i, i * 2 + 1)]
        self.write(rows)
        s = ctxtree.Session(self.path)
        text = ctxtree.fold(s, 4000)[0]
        self.assertLessEqual(len(text), 4000 * ctxtree.CHARS)
        self.assertNotIn("never run the tests", text)
        pages = len(ctxtree.typed_pages(s.turns))
        self.assertGreater(pages, 2)
        self.assertIn("before your first change here, read every page, once: `%s open %s typed`, then typed.2 to typed.%d."
                      % (ctxtree.ME, s.id[:8], pages), text)
        read = [ctxtree.open_node(s, "typed" if n == 1 else "typed.%d" % n) for n in range(1, pages + 1)]
        self.assertIn("never run the tests", "".join(read))
        for turn in s.turns:  # every message, whole, once, and each page within what one command may print
            self.assertEqual(sum("%s: %s" % (turn.node, turn.words.strip()) in page for page in read), 1, turn.node)
        self.assertLess(max(map(len, read)), 30000)
        self.assertTrue(read[0].endswith("(page 1 of %d; next: typed.2)" % pages))
        self.assertTrue(read[-1].endswith("(page %d of %d)" % (pages, pages)))
        for none in ("typed.0", "typed.%d" % (pages + 1), "typed.x"):
            self.assertIsNone(ctxtree.open_node(s, none), none)

    def test_the_automatic_size_grows_by_what_was_typed_and_no_further_than_its_limit(self):
        s = self.long_session()
        said = sum(len(a) + len(b) + 3 for a, b in ctxtree.typed(s.turns)) // ctxtree.CHARS
        self.assertGreater(said, 300)

        def without(s):
            real, ctxtree.typed = ctxtree.typed, lambda turns: []
            self.addCleanup(setattr, ctxtree, "typed", real)
            size, ctxtree.typed = ctxtree.budget("auto", s), real
            return size

        self.assertEqual(ctxtree.budget("auto", s), without(s) + said)
        s = self.long_session(rule="word " * 20000)
        self.assertEqual(ctxtree.budget("auto", s), without(s) + ctxtree.TYPED_ROOM)
        self.assertEqual(ctxtree.budget("medium", s), 8000)

    def test_a_small_fold_still_shows_the_latest_turn(self):
        s = self.long_session()
        for tokens in (500, 700, 1000, 2000):
            text, shown, _, _ = ctxtree.fold(s, tokens)
            self.assertGreaterEqual(shown, 1, tokens)
            self.assertIn("### t40 ·", text)
            self.assertLessEqual(len(text), tokens * ctxtree.CHARS)

    def test_check_proves_nothing_is_lost_and_catches_a_stray_result(self):
        r = ctxtree.check(self.s)
        self.assertEqual((r["calls"], r["missing_calls"], r["unopened_results"], r["wrong_results"]), (5, 0, 0, 0))
        self.write([result("nobody", "orphan", 300)], mode="a")
        self.assertEqual(ctxtree.check(ctxtree.Session(self.path))["unopened_results"], 1)

    def test_nodes_keep_their_ids_as_the_session_grows(self):
        before = {c.node: ctxtree.gist(c) for t in self.s.turns for c in t.calls()}
        self.write([human("one more thing", 300), use("m9", "u9", "Read", {"file_path": "/repo/x.rs"}, 301),
                    result("u9", "x", 302)], mode="a")
        after = {c.node: ctxtree.gist(c) for t in ctxtree.Session(self.path).turns for c in t.calls()}
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertIn("t6.1", after)

    def test_upto_hides_later_turns_from_every_view(self):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ctxtree.main(["search", self.path, "dock badge|SECRET_WORD", "--upto", "t2"])
        self.assertIn("t1.1 output", out.getvalue())
        self.assertNotIn("dock badge", out.getvalue())
        with self.assertRaises(SystemExit):
            ctxtree.main(["open", self.path, "t3", "--upto", "t2"])

    def test_export_holds_the_tree_under_the_node_ids_open_takes(self):
        x = ctxtree.export(self.s)
        self.assertEqual(x["format"], "ctxtree/2")
        self.assertEqual(x["session"]["id"], "abcdef12-0000-0000-0000-000000000000")
        self.assertEqual(x["session"]["agent"], "claude")
        self.assertEqual([(e["node"], e["first"], e["last"]) for e in x["episodes"]],
                         [("e1", "t1", "t1"), ("e2", "t2", "t2"), ("e3", "t3", "t3"), ("e4", "t4", "t5")])
        self.assertEqual(x["episodes"][0]["commits"], 1)
        self.assertEqual(x["episodes"][0]["edited"], ["/repo/src/tray.rs"])
        self.assertEqual([(t["node"], t["episode"], t["who"]) for t in x["turns"]],
                         [("t1", "e1", "you"), ("t2", "e2", "you"), ("t3", "e3", "you"), ("t4", "e4", "you"),
                          ("t5", "e4", "task")])
        self.assertTrue(x["turns"][3]["after_compaction"])
        t1 = x["turns"][0]
        self.assertEqual(t1["words"], "fix the tray icon")
        self.assertEqual(t1["items"][0], {"type": "text", "text": "Looking at the tray code."})
        self.assertEqual([i["node"] for i in t1["items"] if i["type"] == "call"], ["t1.1", "t1.2", "t1.3"])
        self.assertEqual(t1["notes"][0]["text"], "Stop hook feedback: all good")
        # every node in it opens, and a call points at its lines in the log
        nodes = [e["node"] for e in x["episodes"]] + [t["node"] for t in x["turns"]] + \
            [i["node"] for t in x["turns"] for i in t["items"] if i["type"] == "call"]
        self.assertTrue(all(ctxtree.open_node(self.s, n) for n in nodes))
        with open(self.path) as f:
            log = f.read().splitlines()
        read = t1["items"][1]
        self.assertEqual(read["input"], {"file_path": "/repo/src/tray.rs"})
        self.assertIn('"u1"', log[read["line"] - 1])
        self.assertIn('"tool_use_id": "u1"', log[read["result_line"] - 1])

    def test_export_leaves_outputs_out_unless_full_and_keeps_them_exact(self):
        brief = ctxtree.export(self.s)["turns"][1]["items"]
        self.assertNotIn("output", brief[1])
        self.assertEqual(brief[1]["output_chars"], len(BIG))
        self.assertTrue(brief[0]["error"])
        whole = ctxtree.export(self.s, full=True)
        self.assertEqual(whole["turns"][1]["items"][1]["output"], BIG)
        self.assertEqual(whole["turns"][0]["items"][1]["output"], "line1\nline2\nSECRET_WORD here\n")
        calls = [i for t in whole["turns"] for i in t["items"] if i["type"] == "call"]
        self.assertEqual(len(calls), ctxtree.check(self.s)["calls"])  # lossless: every call the log holds

    def test_export_on_the_command_line_with_upto(self):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ctxtree.main(["export", self.path, "--json", "--upto", "t3"])
        x = json.loads(out.getvalue())
        self.assertEqual([t["node"] for t in x["turns"]], ["t1", "t2"])
        self.assertEqual(x["session"]["upto"], "t3")
        self.assertEqual(x["session"]["thread"], ["abcdef12"])

    def test_prime_tells_the_new_session_how_to_open_and_search(self):
        p = ctxtree.prime(self.s)[0]
        self.assertIn("open abcdef12 <node>", p)
        self.assertIn("search abcdef12", p)
        self.assertIn("## Map", p)


def attached(kind, m, **fields):
    return {"type": "attachment", "timestamp": ts(m), "attachment": dict(fields, type=kind)}


def from_peer(name, body, m, queued=False):
    """Another session's message, as Claude Code keeps it: an entry of its own between turns (marked meta), or an
    attachment when it is delivered while the agent works"""
    tag = '<cross-session-message from="uds:/run/x.sock" from-name="%s" from-mode="prompting">\n%s\n</cross-session-message>' \
        % (name, body)
    origin = {"kind": "peer", "from": "uds:/run/x.sock", "name": name, "body": body}
    if queued:
        return attached("queued_command", m, prompt=tag, commandMode="prompt", origin=origin, isMeta=True)
    return {"type": "user", "timestamp": ts(m), "isMeta": True, "promptSource": "system", "origin": origin,
            "message": {"role": "user", "content": "Another Claude session sent a message:\n%s\n\nThis came from another "
                        "Claude session, not typed by your user." % tag}}


class Messages(unittest.TestCase):
    """Every message that sets the agent working is a turn: the person's, another session's, and the ones delivered
    while the agent works, which the log keeps as attachments"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "feedbeef-0000.jsonl")
        self.s = write_session(self.path, [
            attached("hook_additional_context", 0, content=["This session continues session abc, folded."],
                     hookEvent="SessionStart"),
            human("ship the export", 1),
            attached("hook_additional_context", 1, content=["runwatch: a handoff is waiting"], hookEvent="UserPromptSubmit"),
            use("m1", "u1", "Bash", {"command": "make test"}, 2),
            result("u1", "ok", 3),
            attached("queued_command", 4, prompt="wait, name it export not dump", commandMode="prompt",
                     origin={"kind": "human"}, humanTurn=True),
            use("m2", "u2", "Edit", {"file_path": "/repo/a.py", "old_string": "dump", "new_string": "export"}, 5),
            result("u2", "The file was updated", 5),
            from_peer("sawbuck-public", "Not the one-line fix: it would open a hole in the wall.", 6, queued=True),
            says("m3", "Agreed, I'll correct the brief.", 7),
            attached("queued_command", 8, prompt="<task-notification><summary>CI passed</summary></task-notification>",
                     commandMode="task-notification", origin={"kind": "task-notification"}),
            from_peer("framework", "Your brief is built and live.", 20),
            says("m4", "Thanks.", 21),
            {"type": "user", "isMeta": True, "timestamp": ts(22),
             "message": {"role": "user", "content": [{"type": "text", "text": "Stop hook feedback: all good"}]}},
            attached("queued_command", 23, prompt='<agent-message from="a1b2c3">\nThe report: 3 findings.\n</agent-message>',
                     commandMode="prompt", origin={"kind": "peer", "handback": True}),
        ])

    def test_each_starts_a_turn_under_who_sent_it(self):
        self.assertEqual([(t.node, t.who) for t in self.s.turns],
                         [("t1", "you"), ("t2", "you"), ("t3", "peer"), ("t4", "peer"), ("t5", "peer")])
        self.assertEqual(self.s.turns[1].words, "wait, name it export not dump")  # typed while the agent worked
        self.assertEqual([c.node for c in self.s.turns[1].calls()], ["t2.1"])    # and what followed is its work
        self.assertEqual([c.node for c in self.s.turns[0].calls()], ["t1.1"])
        self.assertEqual([k for k, _ in self.s.turns[2].items], ["text"])
        self.assertEqual([t.queued for t in self.s.turns], [False, True, True, False, True])

    def test_a_notice_mid_turn_and_feedback_from_a_hook_start_none(self):
        self.assertEqual(len(self.s.turns), 5)
        self.assertEqual(self.s.turns[3].notes[0][1], "Stop hook feedback: all good")

    def test_the_map_says_who_sent_it_and_what(self):
        self.assertEqual(ctxtree.heading_words(self.s.turns[2]),
                         "from sawbuck-public: Not the one-line fix: it would open a hole in the wall.")
        self.assertEqual(ctxtree.heading_words(self.s.turns[3]), "from framework: Your brief is built and live.")
        self.assertEqual(ctxtree.heading_words(self.s.turns[4]), "from a subagent: The report: 3 findings.")
        self.assertIn("### t3 · peer", ctxtree.open_node(self.s, "t3"))
        self.assertEqual([t["who"] for t in ctxtree.export(self.s)["turns"]], ["you", "you", "peer", "peer", "peer"])

    def test_they_can_be_found(self):
        self.assertTrue(ctxtree.search(self.s, "hole in the wall")[0].startswith("t3 peer:"))
        self.assertTrue(ctxtree.search(self.s, "name it export")[0].startswith("t2 you:"))

    def test_what_hooks_add_is_kept_with_its_turn(self):
        notes = [w for _, w in self.s.turns[0].notes]
        self.assertEqual(notes, ["This session continues session abc, folded.", "runwatch: a handoff is waiting"])
        self.assertTrue(ctxtree.search(self.s, "handoff is waiting")[0].startswith("t1 note:"))
        self.assertIn("runwatch: a handoff is waiting", ctxtree.open_node(self.s, "t1"))

    def test_a_message_kept_twice_is_one_turn(self):
        q = attached("queued_command", 1, prompt="also the docs", commandMode="prompt", origin={"kind": "human"})
        for rows in ([human("first", 0), says("m1", "ok", 0), q, human("also the docs", 1), says("m2", "done", 2)],
                     [human("first", 0), says("m1", "ok", 0), human("also the docs", 1), q, says("m2", "done", 2)]):
            s = write_session(os.path.join(self.dir.name, "twice-0000.jsonl"), rows)
            self.assertEqual([t.words for t in s.turns], ["first", "also the docs"])
        again = write_session(os.path.join(self.dir.name, "again-0000.jsonl"),
                              [human("go", 0), says("m1", "ok", 0), human("go", 1), says("m2", "ok", 2)])
        self.assertEqual(len(again.turns), 2)  # the same words said twice are two turns

    def test_words_typed_mid_turn_are_the_persons_last_words_and_an_answer(self):
        self.assertEqual(ctxtree.tail(self.path)["said"], "wait, name it export not dump")
        asked = [human("fix it", 0), says("m1", "Want me to release it?", 1)]
        p = os.path.join(self.dir.name, "asked-0000.jsonl")
        write_session(p, asked)
        self.assertEqual(ctxtree.last_ask(p)[0], "Want me to release it?")
        write_session(p, asked + [from_peer("framework", "fyi", 2)])
        self.assertEqual(ctxtree.last_ask(p)[0], "Want me to release it?")  # another session's message is no answer
        write_session(p, asked + [attached("queued_command", 2, prompt="yes", commandMode="prompt",
                                           origin={"kind": "human"})])
        self.assertIsNone(ctxtree.last_ask(p))


def side(e):
    return dict(e, isSidechain=True)


class Subagents(unittest.TestCase):
    """A subagent's work is in its own log beside the session's: its calls open under the call that started it"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "cafe0000-0000.jsonl")
        self.subs = os.path.join(self.dir.name, "cafe0000-0000", "subagents")
        os.makedirs(self.subs)
        main = [human("find why the tray icon is blank", 0),
                use("m1", "ua", "Agent", {"description": "look at the tray", "prompt": "find it"}, 1),
                result("ua", "Report: the icon path is wrong.", 9),
                use("m2", "uf", "Agent", {"description": "try the fix", "subagent_type": "fork"}, 10),
                result("uf", "Forked.", 11),
                use("m3", "ub", "Bash", {"command": "make test", "description": "Run the tests"}, 12),
                result("ub", "ok", 13)]
        self.agent("x1", "ua", [side(human("find it", 1)), side(says("s0", "Looking in src.", 2)),
                                side(use("s1", "g1", "Grep", {"pattern": "tray"}, 2)), side(result("g1", "tray.rs:12", 3)),
                                side(use("s2", "g2", "Agent", {"description": "read the loader"}, 4)),
                                side(result("g2", "The loader is fine.", 6)),
                                side(use("s3", "g3", "Read", {"file_path": "/repo/src/tray.rs"}, 7)),
                                side(result("g3", "icon = load('tray.pngg')\n", 8))])
        self.agent("x2", "g2", [side(human("read the loader", 4)), side(use("n1", "h1", "Bash", {"command": "cat loader.rs"}, 5)),
                                side(result("h1", "fn load() { DEEP_WORD }", 5))], spawnDepth=2, parentAgentId="x1")
        # a fork's log opens with a copy of its parent's history, up to the call that forked it
        self.agent("x3", "uf", [side(e) for e in main[:4]] + [side(result("uf", "You are the fork.", 10)),
                                                              side(use("f1", "k1", "Bash", {"command": "sed -i s/pngg/png/ a"}, 11)),
                                                              side(result("k1", "", 11))], agentType="fork", isFork=True)
        # a skill run as a fork from a slash command: no tool call started it
        self.agent("x4", None, [side(human("/code-review", 20)), side(use("c1", "r1", "Bash", {"command": "git diff"}, 21)),
                                side(result("r1", "diff", 21))])
        self.s = write_session(self.path, main)

    def agent(self, name, starter, rows, **meta):
        with open(os.path.join(self.subs, "agent-%s.jsonl" % name), "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in rows))
        meta = dict({"agentType": "general-purpose", "description": "d", "spawnDepth": 1}, **meta)
        if starter:
            meta["toolUseId"] = starter
        with open(os.path.join(self.subs, "agent-%s.meta.json" % name), "w") as f:
            json.dump(meta, f)

    def test_its_calls_have_ids_under_the_call_that_started_it(self):
        self.assertEqual([c.node for c in self.s.every_call()],
                         ["t1.1", "t1.1.1", "t1.1.2", "t1.1.2.1", "t1.1.3", "t1.2", "t1.2.1", "t1.3"])
        self.assertEqual(self.s.find("t1.1.1").name, "Grep")
        self.assertEqual(self.s.find("t1.1.2.1").args, {"command": "cat loader.rs"})  # a subagent's own subagent
        self.assertEqual(self.s.find("t1.3").name, "Bash")  # the session's own calls keep their numbers
        for missing in ("t1.1.4", "t1.1.1.1", "t1.3.1", "t1.1.2.2"):
            self.assertIsNone(self.s.find(missing), missing)

    def test_a_forks_own_work_is_what_comes_after_the_call_that_forked_it(self):
        fork = self.s.sub(self.s.find("t1.2"))
        self.assertEqual([(c.node, c.args["command"]) for c in fork.calls()], [("t1.2.1", "sed -i s/pngg/png/ a")])
        self.assertFalse(self.s.find("t1.2.1").has_sub)

    def test_they_open_to_exactly_what_their_own_log_holds(self):
        out = ctxtree.open_node(self.s, "t1.1.3")
        self.assertIn("agent-x1.jsonl, line 7, result at line 8", out)
        self.assertTrue(out.endswith("icon = load('tray.pngg')\n"))
        whole = ctxtree.open_node(self.s, "t1.1")
        self.assertIn("Report: the icon path is wrong.", whole)
        self.assertIn("its subagent (general-purpose, 3 tool calls,", whole)
        self.assertIn("agent: Looking in src.", whole)
        self.assertIn("  t1.1.2 Agent: read the loader → 1 line · its subagent's steps: open t1.1.2", whole)
        self.assertTrue(ctxtree.gist(self.s.find("t1.1")).endswith(" · its subagent's steps: open t1.1"))
        self.assertEqual(ctxtree.gist(self.s.find("t1.3")), "t1.3 Bash: Run the tests → 1 line")

    def test_search_reaches_what_a_subagent_wrote_and_did(self):
        self.assertTrue(ctxtree.search(self.s, "deep_word")[0].startswith("t1.1.2.1 output:"))
        self.assertTrue(ctxtree.search(self.s, "Looking in src")[0].startswith("t1.1 subagent:"))
        self.assertEqual(len(ctxtree.search(self.s, "find why the tray")), 1)  # the fork's copy of the history is not its work

    def test_check_counts_them_and_catches_what_does_not_open(self):
        r = ctxtree.check(self.s)
        self.assertEqual((r["calls"], r["missing_calls"], r["unopened_results"], r["wrong_results"]), (3, 0, 0, 0))
        self.assertEqual((r["agents"], r["agent_calls"], r["agent_lost"], r["agents_unlinked"]), (4, 6, 0, 1))
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ctxtree.main(["check", self.path]), 0)
        self.assertIn("; 4 subagents with 6 calls: 0 that don't open or open wrong, 1 not started by a call here",
                      out.getvalue())
        with open(os.path.join(self.subs, "agent-x1.jsonl"), "a") as f:
            f.write(json.dumps(side(result("nobody", "stray", 30))) + "\n")
        self.assertEqual(ctxtree.check(ctxtree.Session(self.path))["agent_lost"], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ctxtree.main(["check", self.path]), 1)

    def test_export_holds_them_under_their_call(self):
        calls = [i for i in ctxtree.export(self.s, full=True)["turns"][0]["items"] if i["type"] == "call"]
        agent = calls[0]["agent"]
        self.assertEqual((agent["id"], agent["kind"], agent["log"]), ("x1", "general-purpose",
                                                                       os.path.join(self.subs, "agent-x1.jsonl")))
        self.assertEqual([i.get("node", i.get("text")) for i in agent["items"]],
                         ["Looking in src.", "t1.1.1", "t1.1.2", "t1.1.3"])
        self.assertEqual(agent["items"][2]["agent"]["items"][0]["output"], "fn load() { DEEP_WORD }")
        self.assertNotIn("agent", calls[2])

    def test_the_files_its_subagents_changed_are_among_the_files_the_session_edited(self):
        with open(os.path.join(self.subs, "agent-x1.jsonl"), "a") as f:  # one a call started
            f.write(json.dumps(side(use("s4", "g4", "Edit", {"file_path": "/repo/src/tray.rs", "old_string": "pngg",
                                                             "new_string": "png"}, 8))) + "\n")
            f.write(json.dumps(side(result("g4", "ok", 8))) + "\n")
        # and one no call started (a skill run as a fork): a write, and an edit that failed
        self.agent("x5", None, [side(human("/write-notes", 20)),
                                side(use("w1", "e1", "Write", {"file_path": "/repo/notes.md", "content": "x"}, 21)),
                                side(result("e1", "ok", 21)),
                                side(use("w2", "e2", "Edit", {"file_path": "/repo/bad.rs", "old_string": "a",
                                                             "new_string": "b"}, 22)),
                                side(result("e2", "String to replace not found", 22, error=True))])
        s = ctxtree.Session(self.path)
        self.assertEqual(sorted(ctxtree.subagent_edits(s)), ["/repo/notes.md", "/repo/src/tray.rs"])
        self.assertEqual(ctxtree.subagent_edits(s)["/repo/notes.md"], ctxtree.when({"timestamp": ts(21)}))
        files = ctxtree.standing(s).split("Files this session and its subagents edited")[1]
        self.assertIn("/repo/src/tray.rs", files)
        self.assertIn("/repo/notes.md", files)
        self.assertNotIn("bad.rs", files)
        self.assertEqual(ctxtree.subagent_edits(write_session(os.path.join(self.dir.name, "beef0000-0000.jsonl"),
                                                              [human("x", 0)])), {})

    def test_its_ids_hold_as_its_log_grows_and_a_session_without_any_is_as_before(self):
        before = {c.node: ctxtree.gist(c) for c in self.s.every_call()}
        with open(os.path.join(self.subs, "agent-x1.jsonl"), "a") as f:
            f.write(json.dumps(side(use("s4", "g4", "Bash", {"command": "ls"}, 30))) + "\n")
        after = {c.node: ctxtree.gist(c) for c in ctxtree.Session(self.path).every_call()}
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertIn("t1.1.4", after)
        plain = write_session(os.path.join(self.dir.name, "beef0000-0000.jsonl"),
                              [human("x", 0), use("m1", "ua", "Agent", {"description": "d"}, 1), result("ua", "r", 2)])
        self.assertFalse(plain.find("t1.1").has_sub)
        self.assertIsNone(plain.find("t1.1.1"))
        self.assertEqual(ctxtree.check(plain)["agents"], 0)


class FoldInPlace(unittest.TestCase):
    """The fold that stands in for a compaction's summary, when the plugin answers the compaction itself"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.dir.name, "XDG_STATE_HOME": self.dir.name})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CTXTREE_COMPACT", None)
        self.path = os.path.join(self.dir.name, "f01d0000-0000.jsonl")
        self.rows = [human("fix the tray icon", 0), says("m1", "The path was wrong; fixed.", 1),
                     use("m1", "u1", "Bash", {"command": "make test", "description": "Run the tests"}, 2),
                     result("u1", "ok", 2)]
        self.s = write_session(self.path, self.rows)

    def run_main(self, argv):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = ctxtree.main(argv)
        return code, out.getvalue()

    def test_it_is_the_same_sessions_map_and_last_turns_with_how_to_open_them(self):
        text = ctxtree.fold_in_place(self.s, 8000)
        self.assertTrue(text.startswith(ctxtree.FOLDED))
        self.assertIn("open f01d0000 <node>", text)
        self.assertIn("search f01d0000", text)
        self.assertIn("## Map", text)
        self.assertIn("fix the tray icon", text)
        self.assertIn("t1.1 Bash: Run the tests → 1 line", text)

    def test_the_command_says_nothing_unless_asked_for(self):
        self.assertEqual(self.run_main(["fold", "--in-place", self.path]), (3, ""))
        os.environ["CTXTREE_COMPACT"] = "fold"
        code, out = self.run_main(["fold", "--in-place", self.path])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(ctxtree.FOLDED))
        self.assertFalse(os.path.exists(ctxtree.fold_file(self.dir.name)))  # nothing is marked: no /clear is waited for

    def test_the_tree_does_not_take_its_own_fold_for_something_said(self):
        folded = {"type": "user", "timestamp": ts(5), "rowSource": "hook",
                  "message": {"role": "user", "content": ctxtree.fold_in_place(self.s, 8000)}}
        s = write_session(self.path, self.rows + [
            {"type": "system", "subtype": "compact_boundary", "timestamp": ts(5)}, folded,
            human("now the dock badge", 6), says("m2", "On it.", 7)])
        self.assertEqual([(t.node, t.who, t.words) for t in s.turns],
                         [("t1", "you", "fix the tray icon"), ("t2", "you", "now the dock badge")])
        self.assertTrue(s.turns[1].after_compact)
        self.assertEqual(s.turns[0].notes, [])  # and it is no note: it holds nothing the log does not
        self.assertEqual(len(ctxtree.search(s, "fix the tray icon")), 1)
        self.assertEqual(ctxtree.tail(self.path)["said"], "now the dock badge")
        # Claude Code before 2.1.333 writes that row with no mark that a hook built it: the fold is known by its words
        del folded["rowSource"]
        s = write_session(self.path, self.rows + [
            {"type": "system", "subtype": "compact_boundary", "timestamp": ts(5)}, folded,
            human("now the dock badge", 6), says("m2", "On it.", 7)])
        self.assertEqual([(t.node, t.who, t.words) for t in s.turns],
                         [("t1", "you", "fix the tray icon"), ("t2", "you", "now the dock badge")])
        self.assertEqual(s.turns[0].notes, [])
        folded["rowSource"] = "hook"
        # what another plugin leaves in a compaction's place is no turn either, and is kept as a note
        other = dict(folded, message={"role": "user", "content": "Summary by another plugin: the tray was fixed."})
        s = write_session(self.path, self.rows + [{"type": "system", "subtype": "compact_boundary", "timestamp": ts(5)},
                                                  other])
        self.assertEqual(len(s.turns), 1)
        self.assertEqual(s.turns[0].notes[0][1], "Summary by another plugin: the tray was fixed.")


def row(e, uuid):
    return dict(e, uuid=uuid)


def thinks(mid, m):
    return {"type": "assistant", "timestamp": ts(m),
            "message": {"id": mid, "role": "assistant", "content": [{"type": "thinking", "thinking": "hm"}]}}


class FoldInPlaceKeepsTheNewest(unittest.TestCase):
    """A fold in place leaves the conversation's newest messages whole after it: ctxtree picks where they begin (it
    reads which rows are one reply), and the plugin's hooks module hands those rows back to the engine as they were"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.dir.name, "XDG_STATE_HOME": self.dir.name,
                                           "CTXTREE_COMPACT": "fold"})
        env.start()
        self.addCleanup(env.stop)
        for name in ("CTXTREE_KEPT", "CTXTREE_LEVEL"):
            os.environ.pop(name, None)
        share = mock.patch.object(ctxtree, "KEPT_SHARE", 1)  # these sessions are tiny: the share is tested by itself
        share.start()
        self.addCleanup(share.stop)
        later = mock.patch.object(ctxtree, "mend_later")  # no mender left running past a test (FoldMend has those)
        later.start()
        self.addCleanup(later.stop)
        self.path = os.path.join(self.dir.name, "f01d0000-0000.jsonl")
        # two turns. The second is one reply in four rows (thinking, a call, its result, a second call, its result:
        # Claude Code writes a reply block by block, results between), then a reply of words.
        self.rows = [
            row(human("fix the tray icon", 0), "a1"), row(says("m1", "The path was wrong; fixed.", 1), "a2"),
            row(use("m1", "u1", "Bash", {"command": "git commit -m tray", "description": "Commit it"}, 2), "a3"),
            row(result("u1", "[main 1a2b3c] tray", 2), "a4"),
            row(human("now the dock badge", 10), "b1"), row(thinks("m2", 11), "b2"),
            row(use("m2", "u2", "Read", {"file_path": "/repo/dock.rs"}, 11), "b3"), row(result("u2", "BADGE = 3", 11), "b4"),
            row(use("m2", "u3", "Bash", {"command": "make test", "description": "Run the tests"}, 12), "b5"),
            row(result("u3", "ok", 12), "b6"), row(says("m3", "The badge counts agents now.", 13), "b7")]
        self.all = [r["uuid"] for r in self.rows]
        self.s = write_session(self.path, self.rows)

    def kept(self, handles=None, tokens=20000, rows=None):
        rows = rows if rows is not None else ctxtree.message_rows(self.path)[0]
        at = ctxtree.kept_from(rows, self.all if handles is None else handles, tokens)
        return None if at is None else rows[at]["uuid"]

    def ask(self, **event):
        return ctxtree.hook(dict({"hook_event_name": "session.compact", "transcript_path": self.path,
                                  "trigger": "manual", "handles": self.all}, **event), now=1000.0)

    def test_the_rows_are_the_conversations_own_since_the_last_compaction(self):
        rows, said = ctxtree.message_rows(self.path)
        self.assertEqual([r["uuid"] for r in rows], self.all)
        self.assertEqual([r["uuid"] for r in rows if r["begins"]], ["a1", "b1"])
        self.assertEqual({r["uuid"]: r["mid"] for r in rows if r["mid"]},
                         {"a2": "m1", "a3": "m1", "b2": "m2", "b3": "m2", "b5": "m2", "b7": "m3"})
        self.assertEqual((rows[6]["uses"], rows[7]["results"]), ({"u2"}, {"u2"}))
        self.assertEqual(said, [])
        write_session(self.path, self.rows + [
            {"type": "system", "subtype": "compact_boundary", "timestamp": ts(20)},
            row(human("and the menu", 21), "c1"),
            attached("queued_command", 22, prompt="wait, the tray first", commandMode="prompt", origin={"kind": "human"}),
            row(says("m4", "Yes.", 23), "c2")])
        rows, said = ctxtree.message_rows(self.path)
        self.assertEqual([r["uuid"] for r in rows], ["c1", "c2"])
        self.assertEqual([(who, words) for _, who, _, words in said], [("you", "wait, the tray first")])

    def test_a_fold_that_keeps_rows_has_them_mended_once_they_are_written(self):
        self.assertTrue(self.ask()["keep"])
        self.assertEqual(ctxtree.inplace("f01d0000")["mend"], os.path.getsize(self.path))  # its rows come after this

    def test_a_turn_set_aside_is_not_left_whole_in_the_window(self):
        rows = self.rows + [row(human("and the menu bar", 20), "c1"), row(says("m4", "The menu bar is done.", 21), "c2"),
                            row(human("then the settings pane", 30), "d1"), row(says("m5", "The settings pane is done.", 31), "d2")]
        write_session(self.path, rows)
        self.all = [r["uuid"] for r in rows]
        os.environ["CTXTREE_KEPT"] = str(sum(r["size"] for r in ctxtree.message_rows(self.path)[0][4:]) // 4 + 1)
        self.addCleanup(os.environ.pop, "CTXTREE_KEPT", None)
        self.assertEqual(self.ask()["keep"], "b1")           # room for the three newest turns: they stay whole
        ctxtree.set_aside(ctxtree.Session(self.path), "t3", "the menu bar was never asked for", now=1796800000)
        told = self.ask()
        self.assertEqual(told["keep"], "d1")                 # what stays whole begins after the turn set aside
        self.assertIn("the menu bar was never asked for", told["text"])
        self.assertNotIn("The menu bar is done.", told["text"])
        self.assertIn("The badge counts agents now.", told["text"])   # the turn before it is in the fold, in words
        ctxtree.set_aside(ctxtree.Session(self.path), "t4", "nor the settings pane", now=1796800001)
        told = self.ask()
        self.assertIsNone(told["keep"])                      # the newest turn set aside: nothing after it to leave whole
        self.assertIn("nor the settings pane", told["text"])
        self.assertNotIn("The settings pane is done.", told["text"])

    def test_it_keeps_as_many_of_the_newest_whole_turns_as_fit(self):
        self.assertEqual(self.kept(), "a1")  # all of it fits
        last = sum(r["size"] for r in ctxtree.message_rows(self.path)[0][4:])
        self.assertEqual(self.kept(tokens=last // 4 + 1), "b1")  # the last turn fits, and no more
        self.assertIsNone(self.kept(tokens=0))
        empty = [dict(r, size=0) for r in ctxtree.message_rows(self.path)[0]]
        self.assertIsNone(self.kept(tokens=0, rows=empty))  # asked to keep nothing, it keeps nothing, however small

    def test_of_a_turn_too_big_it_keeps_the_newest_part_and_never_parts_a_reply_or_a_call_from_its_result(self):
        rows = ctxtree.message_rows(self.path)[0]

        def size(uuids):
            return sum(r["size"] for r in rows if r["uuid"] in uuids)
        # room for the second call, its result and the last words: but that call is a block of the reply that begins
        # at b2, so the part kept begins at the next reply
        self.assertEqual(self.kept(tokens=size({"b5", "b6", "b7"}) // 4 + 1), "b7")
        # room for the whole reply (b2 on) but not the turn's first row
        self.assertEqual(self.kept(tokens=size({"b2", "b3", "b4", "b5", "b6", "b7"}) // 4 + 1), "b2")
        # a result is never kept without its call: with only results and words to hand back, the words alone
        self.assertEqual(self.kept(handles=["b4", "b6", "b7"]), "b7")
        self.assertIsNone(self.kept(handles=["b4", "b6"]))

    def test_it_keeps_at_most_a_quarter_of_what_is_compacted(self):
        from unittest import mock
        rows = ctxtree.message_rows(self.path)[0]
        whole = sum(r["size"] for r in rows) // 4
        self.assertEqual(ctxtree.kept_tokens(), 20000)
        with mock.patch.object(ctxtree, "KEPT_SHARE", 4):
            self.assertEqual(ctxtree.kept_tokens(rows), whole // 4)  # a small conversation still comes out smaller
            os.environ["CTXTREE_KEPT"] = "3"
            self.assertEqual(ctxtree.kept_tokens(rows), 3)
            os.environ["CTXTREE_KEPT"] = "30k"
            self.assertEqual(ctxtree.kept_tokens(), 30000)
            self.assertEqual(ctxtree.kept_tokens(rows), whole // 4)
            out = self.ask()  # so the hook keeps the last reply here, not both turns
        self.assertEqual((out["keep"], out["kept"]), ("b7", 1))

    def test_it_begins_only_on_a_row_the_hook_can_hand_back(self):
        self.assertEqual(self.kept(handles=[u for u in self.all if u != "a1"]), "b1")
        self.assertIsNone(self.kept(handles=[]))
        self.assertIsNone(self.kept(handles=["not-in-the-log"]))

    def test_the_hook_gets_the_fold_of_what_comes_before_and_the_row_the_kept_part_begins_at(self):
        last = sum(r["size"] for r in ctxtree.message_rows(self.path)[0][4:])
        os.environ["CTXTREE_KEPT"] = str(last // 4 + 1)
        out = self.ask()
        self.assertEqual((out["keep"], out["kept"]), ("b1", 7))
        self.assertTrue(out["text"].startswith(ctxtree.FOLDED))
        self.assertIn("Its newest messages come after this one exactly as they were", out["text"])
        self.assertIn("carry on from where those messages leave the work", out["text"])
        self.assertIn("fix the tray icon", out["text"])
        self.assertIn("t1.1 Bash: Commit it", out["text"])
        self.assertNotIn("dock badge", out["text"])  # the kept turn is not folded too
        self.assertIn("1 turn in 1 stretch of work", out["text"])

    def test_with_nothing_before_the_kept_part_or_no_handles_it_folds_it_all(self):
        from unittest import mock
        with mock.patch.object(ctxtree, "kept_tokens", lambda rows=(): 20000):
            out = self.ask()  # everything fits in what is kept: a fold of nothing says nothing, so all of it is folded
        self.assertEqual((out["keep"], out["kept"]), (None, 0))
        self.assertIn("now the dock badge", out["text"])
        self.assertIn("its last turns word for word", out["text"])
        self.assertNotIn("newest messages", out["text"])
        out = self.ask(handles=None)
        self.assertEqual(out["keep"], None)
        self.assertIn("now the dock badge", out["text"])

    def test_a_cut_inside_a_turn_folds_the_turn_up_to_it(self):
        rows = ctxtree.message_rows(self.path)[0]
        os.environ["CTXTREE_KEPT"] = str(sum(r["size"] for r in rows[5:]) // 4 + 1)
        out = self.ask()
        self.assertEqual((out["keep"], out["kept"]), ("b2", 6))
        self.assertIn("now the dock badge", out["text"])  # the turn's ask is folded: its row is before the cut
        self.assertNotIn("Run the tests", out["text"])   # its calls are in the kept part
        self.assertNotIn("The badge counts agents now.", out["text"])

    def test_what_was_typed_mid_turn_in_the_kept_part_is_carried_in_the_fold(self):
        typed = attached("queued_command", 12, prompt="also count the paused ones", commandMode="prompt",
                         origin={"kind": "human"})
        write_session(self.path, self.rows[:8] + [typed] + self.rows[8:])
        rows = ctxtree.message_rows(self.path)[0]
        os.environ["CTXTREE_KEPT"] = str(sum(r["size"] for r in rows[4:]) // 4 + 1)
        out = self.ask()
        self.assertEqual(out["keep"], "b1")
        self.assertIn("Said while those newest messages were written, and not among them:", out["text"])
        self.assertIn("- the user, %s: also count the paused ones" % ctxtree.stamp(ctxtree.when({"timestamp": ts(12)})),
                      out["text"])
        # one typed before the kept part is a turn of the fold, and is not said twice
        write_session(self.path, self.rows[:2] + [typed] + self.rows[2:])
        out = self.ask()
        self.assertNotIn("not among them", out["text"])
        self.assertIn("also count the paused ones", out["text"])

    def test_it_is_silent_unless_asked_for_and_skips_a_summary_made_ahead_of_time(self):
        self.assertEqual(self.ask(trigger="precompute"), {
            "skip": "ctxtree folds this conversation in place of a summary, so none is computed ahead of time"})
        os.environ.pop("CTXTREE_COMPACT")
        self.assertIsNone(self.ask())
        self.assertIsNone(self.ask(trigger="precompute"))
        self.assertIsNone(ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path}))
        self.assertIsNone(ctxtree.status_of(self.path, "auto")["compact"])

    def test_status_says_a_compaction_folds_once_the_module_is_loaded_in_the_session(self):
        self.assertIsNone(ctxtree.status_of(self.path, "auto")["compact"])  # asked for, but no module said it is there
        self.assertEqual(ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path}),
                         {"compact": "fold"})
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], "fold")
        os.environ.pop("CTXTREE_COMPACT")
        self.assertIsNone(ctxtree.status_of(self.path, "auto")["compact"])

    def test_the_switch_is_a_command_and_says_where_it_holds(self):
        import contextlib, io
        os.environ.pop("CTXTREE_COMPACT")

        def run(*argv):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctxtree.main(["compact", *argv]), 0)
            return out.getvalue()
        self.assertIn("A compaction leaves Claude Code's summary", run())
        self.assertFalse(ctxtree.fold_compactions())
        said = run("fold")
        self.assertIn("A compaction leaves the session's fold, its newest messages whole after it", said)
        self.assertIn("a session already running takes it up when its next turn ends", said)   # the module asks each time
        self.assertIn("began before ctxtree 0.2.19", said)                 # one that holds the older module: restarted once
        self.assertTrue(ctxtree.fold_compactions())
        self.assertEqual(ctxtree.config_get("compact"), "fold")
        self.assertIn("the session's fold", run())
        self.assertIn("Claude Code's summary", run("summary"))
        self.assertFalse(ctxtree.fold_compactions())

    def test_a_size_to_fold_at_is_told_to_the_module_and_to_other_tools(self):
        import contextlib, io
        start = {"hook_event_name": "session.start", "transcript_path": self.path}
        self.assertEqual(ctxtree.fold_at(), 0)
        self.assertEqual(ctxtree.hook(start), {"compact": "fold"})  # none asked for: only when a compaction comes
        self.assertIsNone(ctxtree.status_of(self.path, "auto")["fold_at"])

        def run(*argv):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctxtree.main(["compact", *argv]), 0)
            return out.getvalue()
        self.assertIn("To have a session fold by itself as it grows", run())
        said = run("fold", "--at", "200k")
        self.assertIn("folds by itself once its window passes 200k tokens at the end of a turn", said)
        self.assertEqual(ctxtree.fold_at(), 200000)
        self.assertEqual(ctxtree.hook(start), {"compact": "fold", "fold_at": 200000})
        self.assertEqual(ctxtree.status_of(self.path, "auto")["fold_at"], 200000)
        run("fold", "--at", "10k")  # no session is asked to fold below what one starts with
        self.assertEqual(ctxtree.fold_at(), ctxtree.FOLD_AT_LEAST)
        run("fold", "--at", "1.5m")
        self.assertEqual(ctxtree.fold_at(), 1500000)
        self.assertIn("It folds when a compaction comes", run("fold", "--at", "off"))
        self.assertEqual((ctxtree.fold_at(), ctxtree.hook(start)), (0, {"compact": "fold"}))
        os.environ["CTXTREE_FOLD_AT"] = "300k"
        self.assertEqual(ctxtree.fold_at(), 300000)
        os.environ.pop("CTXTREE_FOLD_AT")
        run("fold", "--at", "200k")
        with self.assertRaises(SystemExit):  # a size goes with fold
            ctxtree.main(["compact", "summary", "--at", "200k"])
        with self.assertRaises(SystemExit):
            ctxtree.main(["compact", "fold", "--at", "big"])
        os.environ.pop("CTXTREE_COMPACT")
        run("summary")
        self.assertEqual(ctxtree.fold_at(), 0)  # compactions that don't fold: nothing folds by itself either
        self.assertIsNone(ctxtree.hook(start))

    def test_the_module_asks_again_as_each_turn_ends_so_a_setting_reaches_a_session_already_running(self):
        import contextlib, io
        # Claude Code runs for days and a /clear starts a session with no start the module hears: asked once, at the
        # start, the size never reached a session whose Claude Code began before it was set (2026-12-10: none of seven)
        end = {"hook_event_name": "turn.complete", "transcript_path": self.path}
        self.assertIsNone(ctxtree.status_of(self.path, "auto")["compact"])
        self.assertEqual(ctxtree.hook(end), {"compact": "fold"})           # no size yet: only when a compaction comes
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], "fold")   # and the session is known to fold
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["compact", "fold", "--at", "200k"])              # set while it runs
        # (the size told is the size set and a token more at each turn's end: fold_told)
        self.assertEqual(ctxtree.hook(end), {"compact": "fold", "fold_at": 200001})
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["compact", "fold", "--at", "150k"])              # changed
        self.assertEqual(ctxtree.hook(end), {"compact": "fold", "fold_at": 150002})
        os.environ.pop("CTXTREE_COMPACT")
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["compact", "summary"])                           # turned off: the module is told nothing
        self.assertIsNone(ctxtree.hook(end))
        self.assertIsNone(ctxtree.status_of(self.path, "auto")["compact"])

    def test_after_a_fold_the_module_is_told_another_size_so_a_long_turn_next_still_folds(self):
        # the module remembers the size it last asked for a fold at, and reads a second turn's end past it as "the
        # fold could not get under the size": it then never folds the session again. One long turn after a fold did
        # that (2026-12-13: folded at 337k, the next turn alone ended at 214k, thirteen turns ended with no fold)
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        end = {"hook_event_name": "turn.complete", "transcript_path": self.path}
        told = lambda: ctxtree.hook(end)["fold_at"]
        # another size at every turn's end, a token more each time: to the module each starts anew, so the one it
        # remembers is never the one it is told (after each fold alone was not enough: see the two tests below)
        self.assertEqual((told(), told()), (200001, 200002))
        self.assertTrue(self.ask()["text"])                   # it folds
        self.assertEqual((told(), told()), (200003, 200004))
        self.ask()
        ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path})  # a start is no turn's end
        self.assertEqual((told(), told()), (200005, 200006))
        ctxtree.inplace_note("f01d0000-0000", shift=ctxtree.FOLD_SHIFTS)
        self.assertEqual((told(), told()), (200001, 200002))  # and round again: never far from the size as set

    def test_a_session_that_had_stopped_folding_is_told_another_size_at_its_next_turns_end(self):
        # a Claude Code runs the module it started with, so the way out is in what the module is told: a session whose
        # module had concluded, under 0.3.3 or older, that it can't fold starts folding again with no restart
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        end = {"hook_event_name": "turn.complete", "transcript_path": self.path}
        ctxtree.inplace_note("f01d0000-0000", ready=900, folded=950, tokens=20000)  # the note as 0.3.3 left it
        self.assertEqual(ctxtree.hook(end)["fold_at"], 200001)
        self.assertEqual(ctxtree.hook(end)["fold_at"], 200002)

    def test_a_fold_that_left_the_session_past_the_size_is_asked_for_again_once_it_has_grown(self):
        # the module's memory was there for this: a size no fold can get under must not fold at every turn's end.
        # What a fold left is the first request after it, not the turn's end (the turn may be long), and not a reply
        # the fold kept: that is written again after the boundary with its old time and its old window
        def reply(mid, m, window, uuid):
            e = says(mid, "ok", m)
            e["message"]["usage"] = {"input_tokens": 2, "cache_read_input_tokens": window - 2000,
                                     "cache_creation_input_tokens": 1998, "output_tokens": 5}
            return row(e, uuid)
        os.environ["CTXTREE_FOLD_AT"] = "60k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        end = {"hook_event_name": "turn.complete", "transcript_path": self.path}
        self.assertIsNone(ctxtree.left_by_fold(self.path))             # no compaction in the log
        self.assertEqual(ctxtree.hook(end)["fold_at"], 60001)
        self.ask()
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": ts(20), "uuid": "x1"}
        write_session(self.path, self.rows + [boundary, reply("m3", 13, 300000, "b7")])
        self.assertIsNone(ctxtree.left_by_fold(self.path))             # nothing but a kept reply after it yet
        write_session(self.path, self.rows + [boundary, reply("m3", 13, 300000, "b7"), row(human("go on", 21), "c1"),
                                              reply("m4", 22, 64000, "c2"), reply("m5", 23, 190000, "c3")])
        self.assertEqual(ctxtree.left_by_fold(self.path), 64000)       # the first request after it, not the turn's end
        self.assertEqual(ctxtree.hook(end)["fold_at"], 84002)          # 64k left, past 60k: again at 20k more, and
        self.assertEqual(ctxtree.hook(end)["fold_at"], 84003)          # so not at every turn's end, and not never
        os.environ["CTXTREE_FOLD_AT"] = "100k"                         # a size the fold did get well under
        self.assertEqual(ctxtree.hook(end)["fold_at"], 100004)
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.assertEqual(ctxtree.hook(end)["fold_at"], 200005)
        # where the log shows no compaction after a fold, what it left can't be read: the size as set
        self.ask()
        write_session(self.path, self.rows)
        os.environ["CTXTREE_FOLD_AT"] = "60k"
        self.assertEqual(ctxtree.hook(end)["fold_at"], 60006)

    def module(self):
        """hooks/register.ts has no tests of its own, and a Claude Code runs the one it started with: this is its
        memory of a fold by itself, line for line (turn.complete there, as shipped from 0.2.19), asking ctxtree what
        it asks, with the log written as the engine writes it after a compaction. A Claude Code that starts, in a
        session with no fold yet: what it remembers, and a turn's end."""
        mem = {"folded_at": "", "ended_at": "", "log": list(self.rows), "at": 30}
        if os.path.exists(ctxtree.inplace_file("f01d0000-0000")):
            os.remove(ctxtree.inplace_file("f01d0000-0000"))

        def reply(window):
            mem["at"] += 1
            e = says("n%d" % mem["at"], "ok", mem["at"])
            e["message"]["usage"] = {"input_tokens": 2, "cache_read_input_tokens": window - 2,
                                     "cache_creation_input_tokens": 0, "output_tokens": 5}
            return row(e, "n%d" % mem["at"])

        def turn_ends(*windows, comes=True):  # the windows of the turn's requests; True if it asked for a fold
            mem["log"] += [reply(w) for w in windows]
            write_session(self.path, mem["log"])
            told = ctxtree.hook({"hook_event_name": "turn.complete", "transcript_path": self.path}) or {}
            fold_at, tokens = told.get("fold_at") or 0, windows[-1]
            if fold_at <= 0:
                return False
            here = "%s at %d" % (self.path, fold_at)
            if tokens < fold_at:
                mem["folded_at"] = "" if mem["folded_at"] == here else mem["folded_at"]
                mem["ended_at"] = "" if mem["ended_at"] == here else mem["ended_at"]
            elif mem["ended_at"] == here:
                pass  # past the size, and a fold could not bring it under: left alone
            elif mem["folded_at"] == here:
                mem["ended_at"] = here
            else:
                mem["folded_at"] = here
                if comes:  # (not: the engine returned and compacted nothing)
                    self.assertTrue(self.ask()["text"])
                    mem["at"] += 1
                    mem["log"].append({"type": "system", "subtype": "compact_boundary", "timestamp": ts(mem["at"]),
                                       "uuid": "x%d" % mem["at"]})
                return True
            return False
        return mem, turn_ends

    def test_the_module_as_it_is_folds_after_a_long_turn_and_not_at_every_turn(self):
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        mem, ends = self.module()
        self.assertEqual([ends(150000, 210000),          # past the size: it folds
                          ends(70000, 120000, 214000),   # the fold left 70k, and this turn alone passed the size
                          ends(72000, 80000),
                          ends(90000, 230000),
                          ends(71000, 180000, 260000),   # and a long turn straight after a fold again
                          ends(75000)], [True, True, False, True, True, False])
        self.assertEqual(mem["ended_at"], "")            # it never concluded that it can't fold

        os.environ["CTXTREE_FOLD_AT"] = "60k"            # a size no fold gets under here: each leaves 64k
        mem, ends = self.module()
        self.assertEqual([ends(40000, 62000), ends(64000, 66000), ends(70000), ends(78000),
                          ends(86000),                   # 20k past what the fold left: again
                          ends(64000, 67000), ends(72000)], [True, False, False, False, True, False, False])

        os.environ["CTXTREE_FOLD_AT"] = "200k"           # a module that had concluded it can't, under 0.3.3
        mem, ends = self.module()
        ctxtree.inplace_note("f01d0000-0000", ready=900, folded=950, tokens=20000)
        mem["folded_at"] = mem["ended_at"] = "%s at %d" % (self.path, 200000)
        self.assertEqual([ends(231000), ends(70000, 90000)], [True, False])

    def test_a_session_that_had_stopped_keeps_folding_when_the_turn_after_its_next_fold_is_long(self):
        # told one token more, then one less, after each fold (as first written), a module that had stopped at the
        # size as set was told that same size again after its next fold: if that turn was long, it stopped again
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        mem, ends = self.module()
        ctxtree.inplace_note("f01d0000-0000", ready=900, folded=950, tokens=20000)  # the note as 0.3.3 left it
        mem["folded_at"] = mem["ended_at"] = "%s at %d" % (self.path, 200000)
        self.assertEqual([ends(231000),                  # it folds again, with no restart
                          ends(70000, 120000, 214000),   # and the turn straight after that fold is long
                          ends(71000, 150000, 230000),   # and the one after
                          ends(72000), ends(180000, 240000)], [True, True, True, False, True])

    def test_a_fold_asked_for_that_did_not_come_is_asked_for_again(self):
        # the module notes the size before it asks the engine to compact. When the engine returns and nothing was
        # compacted, the next turn's end past the same size read as "the fold could not get under it", for good
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        mem, ends = self.module()
        self.assertEqual([ends(150000, 210000, comes=False), ends(215000, comes=False), ends(221000),
                          ends(70000, 80000), ends(120000, 205000)], [True, True, True, False, True])

    def test_what_a_fold_left_is_read_from_the_log_once_a_fold_and_not_at_every_turns_end(self):
        from unittest import mock
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        mem, ends = self.module()
        with mock.patch.object(ctxtree, "left_by_fold", wraps=ctxtree.left_by_fold) as read:
            ends(150000, 210000), ends(70000, 90000), ends(95000), ends(110000), ends(150000, 215000), ends(70000)
        # at the first turn's end the note sees, then once a fold: a log can be hundreds of megabytes
        self.assertEqual(read.call_count, 3)

    def test_what_a_fold_left_is_read_until_the_log_shows_it_and_again_when_the_note_is_lost(self):
        from unittest import mock

        def reply(mid, m, window, uuid):
            e = says(mid, "ok", m)
            e["message"]["usage"] = {"input_tokens": 2, "cache_read_input_tokens": window - 2,
                                     "cache_creation_input_tokens": 0, "output_tokens": 5}
            return row(e, uuid)
        os.environ["CTXTREE_FOLD_AT"] = "60k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        end = {"hook_event_name": "turn.complete", "transcript_path": self.path}
        told = lambda: ctxtree.hook(end)["fold_at"]
        self.assertEqual(told(), 60001)
        self.ask()
        # a turn can end with no reply after the fold in the log yet: cleared then, what the fold left was never
        # read, and a size it can't get under folded at every turn's end
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": ts(20), "uuid": "x1"}
        write_session(self.path, self.rows + [boundary, reply("m3", 13, 300000, "b7")])
        self.assertEqual(told(), 60002)
        after = [boundary, reply("m3", 13, 300000, "b7"), row(human("go on", 21), "c1"), reply("m4", 22, 64000, "c2")]
        write_session(self.path, self.rows + after)
        with mock.patch.object(ctxtree, "left_by_fold", wraps=ctxtree.left_by_fold) as read:
            self.assertEqual((told(), told(), told()), (84003, 84004, 84005))
        self.assertEqual(read.call_count, 1)             # and once it is read, not again
        os.remove(ctxtree.inplace_file("f01d0000-0000"))  # the note lost: read again at the next turn's end
        self.assertEqual(told(), 84001)
        ctxtree.inplace_note("f01d0000-0000", shift="one")  # a note is a file: what is in it must not cost the answer
        self.assertEqual(told(), 84001)
        # a compaction whose own time can't be read: the reply it kept can't be told from a new one
        write_session(self.path, self.rows + [dict(boundary, timestamp=None)] + after[1:])
        self.assertIsNone(ctxtree.left_by_fold(self.path))

    def asked_about(self, rows, minutes_on, seconds=0):
        """What the module is told when it asks about the session, its log as given, so long after 10:00"""
        write_session(self.path, rows)
        return ctxtree.hook({"hook_event_name": "session.idle", "transcript_path": self.path},
                            now=ctxtree.when({"timestamp": ts(minutes_on)}) + seconds)

    @staticmethod
    def request(mid, m, window, uuid, **made):
        """A reply as the log holds it: the window its request carried, and what it wrote to the cache for how long"""
        e = says(mid, "ok", m)
        e["message"]["model"] = "claude-opus-5-5"
        e["message"]["usage"] = {"input_tokens": 2, "cache_read_input_tokens": window - 2000,
                                 "cache_creation_input_tokens": 1998, "output_tokens": 5,
                                 "cache_creation": made or {"ephemeral_1h_input_tokens": 1998}}
        return row(e, uuid)

    def test_a_session_whose_cache_has_lapsed_folds_from_half_the_size(self):
        # the next request after the cache has lapsed writes the whole window again: a fold before it costs nothing
        # more. The module waits out the cache's life and asks; ctxtree reads the log and says
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        big = self.rows + [row(human("go on", 29), "c1"), self.request("m4", 30, 150000, "c2")]
        # its cache lives an hour from its last request, and it is taken for lapsed a minute after that
        self.assertEqual(self.asked_about(big, 30 + 10), {"wait": 3000 + 60 + 1})
        self.assertEqual(self.asked_about(big, 30 + 60, seconds=59), {"wait": 2})
        self.assertEqual(self.asked_about(big, 30 + 60, seconds=60), {"fold": True})
        self.assertEqual(self.asked_about(big, 30 + 600), {"fold": True})
        # from half the size: a fold leaves the system prompt, the tools, the map and the newest messages, so a
        # smaller window would gain little (the window is what the request carried and its reply)
        small = self.rows + [row(human("go on", 29), "c1"), self.request("m4", 30, 99994, "c2")]
        self.assertIsNone(self.asked_about(small, 30 + 600))
        half = self.rows + [row(human("go on", 29), "c1"), self.request("m4", 30, 99995, "c2")]
        self.assertEqual(self.asked_about(half, 30 + 600), {"fold": True})
        os.environ["CTXTREE_FOLD_AT"] = "400k"    # someone who set a larger size is not folded far below it
        self.assertIsNone(self.asked_about(big, 30 + 600))
        os.environ.pop("CTXTREE_FOLD_AT")          # no size: nothing folds by itself, a lapsed cache or not
        self.assertIsNone(self.asked_about(big, 30 + 600))
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        os.environ.pop("CTXTREE_COMPACT")          # and where compactions don't fold, nothing does
        self.assertIsNone(self.asked_about(big, 30 + 600))
        os.environ["CTXTREE_COMPACT"] = "fold"
        self.assertIsNone(ctxtree.hook({"hook_event_name": "session.idle", "transcript_path": self.path + ".gone"}))

    def test_a_keepers_ping_since_the_last_request_keeps_the_cache_from_the_ping(self):
        # 2026-12-21: a session folded as lapsed 9 minutes after its keeper's ping, which only keep-warm's journal says
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        big = self.rows + [row(human("go on", 29), "c1"), self.request("m4", 30, 150000, "c2")]
        at = lambda m: ctxtree.when({"timestamp": ts(m)})
        ctxtree.warm_journal({"t": at(20), "session": "f01d0000-0000", "read": 140000, "write": 4000})  # before it
        ctxtree.warm_journal({"t": at(85), "session": "f01d0000-0000", "read": 150000, "write": 4000})
        ctxtree.warm_journal({"t": at(86), "session": "f01d0000-0000", "stopped": "deadline"})
        ctxtree.warm_journal({"t": at(140), "session": "0ther000-0000", "read": 90000, "write": 4000})
        self.assertEqual(self.asked_about(big, 30 + 60, seconds=60), {"wait": 3300 + 1})
        self.assertEqual(self.asked_about(big, 85 + 60, seconds=59), {"wait": 2})
        self.assertEqual(self.asked_about(big, 85 + 60, seconds=60), {"fold": True})

    def test_the_cache_lives_as_long_as_the_last_request_that_wrote_to_it_asked_for(self):
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        at = ctxtree.when({"timestamp": ts(30)})
        short = self.rows + [self.request("m4", 30, 150000, "c2", ephemeral_5m_input_tokens=1998)]
        self.assertEqual(self.asked_about(short, 30 + 4), {"wait": 60 + 60 + 1})   # five minutes, on an API key
        self.assertEqual(self.asked_about(short, 30 + 6), {"fold": True})
        self.assertEqual(ctxtree.last_request(self.path), (at, 150005, 300))
        # where none says, or one request asked for both: an hour, the longer, never lapsed while it may live
        both = self.rows + [self.request("m4", 30, 150000, "c2", ephemeral_5m_input_tokens=998,
                                         ephemeral_1h_input_tokens=1000)]
        self.assertEqual(self.asked_about(both, 30 + 6), {"wait": 54 * 60 + 60 + 1})
        none = self.request("m4", 30, 150000, "c2")
        del none["message"]["usage"]["cache_creation"]
        self.assertEqual(self.asked_about(self.rows + [none], 30 + 6), {"wait": 54 * 60 + 60 + 1})
        # a request that only read the cache keeps the life the one before it wrote for
        read = self.request("m5", 31, 150000, "c3")
        read["message"]["usage"]["cache_creation"] = {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 0}
        self.assertEqual(self.asked_about(short + [read], 31 + 6), {"fold": True})
        self.assertEqual(ctxtree.last_request(self.path)[2], 300)

    def test_a_session_folded_since_its_last_request_is_left_and_one_that_has_hardly_grown_since_too(self):
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": ts(40), "uuid": "x1"}
        # folded at 10:40: the reply it kept is written again after the fold, with its first time and the window as
        # it was before. Nothing has been asked of what the fold left: it is that fold, and none of it is cached
        folded = self.rows + [self.request("m4", 30, 300000, "c2"), boundary, self.request("m4", 30, 300000, "c2")]
        self.assertIsNone(self.asked_about(folded, 40 + 600))
        self.assertIsNone(ctxtree.last_request(self.path))
        # the same where the fold kept so much that the log's last megabyte holds nothing but what it kept: a
        # megabyte and a half of tool results, written again under their first times
        kept = [row(result("u9", "x" * 100000, 29), "k%d" % i) for i in range(15)]
        heavy = self.rows + [self.request("m4", 30, 300000, "c2"), boundary] + kept + [
            self.request("m4", 30, 300000, "c2")]
        write_session(self.path, heavy)
        self.assertEqual(ctxtree.last_request(self.path)[1], 300005)   # the end of the log reads as a request
        self.assertIsNone(self.asked_about(heavy, 40 + 600))           # and the whole log says it is not one
        # then it went on: the fold left 116k (the first request after it), and it has grown to 130k
        on = folded + [row(human("go on", 50), "d1"), self.request("m5", 51, 116000, "d2"),
                       self.request("m6", 52, 130000, "d3")]
        self.assertEqual(ctxtree.left_by_fold(self.path if write_session(self.path, on) else self.path), 116000)
        self.assertIsNone(self.asked_about(on, 52 + 600))         # past half the size, but only 14k past the fold
        more = on + [self.request("m7", 53, 135995, "d4")]
        self.assertEqual(self.asked_about(more, 53 + 600), {"fold": True})   # 20k grown: worth folding again
        self.assertEqual(self.asked_about(more, 53 + 10), {"wait": 3000 + 60 + 1})
        # a compaction whose time can't be read: a kept reply could not be told from a new one, so it is left
        untimed = self.rows + [dict(boundary, timestamp=None), self.request("m5", 51, 300000, "d2")]
        self.assertIsNone(self.asked_about(untimed, 51 + 600))
        # a subagent's requests are not the conversation's
        side = self.request("m8", 90, 300000, "s1")
        side["isSidechain"] = True
        self.assertEqual(ctxtree.last_request(self.path if write_session(self.path, more + [side]) else self.path)[0],
                         ctxtree.when({"timestamp": ts(53)}))

    def test_the_newest_request_is_found_however_much_was_written_after_it(self):
        os.environ["CTXTREE_FOLD_AT"] = "200k"
        self.addCleanup(os.environ.pop, "CTXTREE_FOLD_AT", None)
        # a turn's end is read from the last megabyte of the log, then four times as far back each time: an
        # interrupted turn can leave megabytes of tool results after its last reply
        tail = [row(result("u9", "x" * 700000, 31), "r%d" % i) for i in range(3)]
        rows = self.rows + [self.request("m4", 30, 150000, "c2")] + tail
        write_session(self.path, rows)
        self.assertEqual(ctxtree.last_request(self.path, size=1 << 20)[1], 150005)
        # that turn did not end on an answer (it was interrupted, or it still runs): the session is left as it is,
        # since a fold asked for while a turn runs would come at its end, with the cache warm again
        self.assertIsNone(self.asked_about(rows, 30 + 600))
        self.assertEqual(self.asked_about(rows + [row(says("m9", "Done.", 32), "c9")], 30 + 600), {"fold": True})
        self.assertIsNone(ctxtree.last_request(self.path, size=1 << 20, most=1 << 20))   # not looked that far: not known
        write_session(self.path, [row(human("hello", 0), "a1")])                          # a session nothing answered
        self.assertIsNone(ctxtree.last_request(self.path))
        self.assertIsNone(self.asked_about([row(human("hello", 0), "a1")], 600))

    def test_a_session_started_by_a_clear_folds_too_when_the_one_cleared_did(self):
        # the module hears no start after a /clear; the classic start hook knows which session was cleared
        new = os.path.join(self.dir.name, "c1ea0000-0000.jsonl")
        write_session(new, [{"type": "derived-from", "sessions": [{"via": "clear", "id": "f01d0000-0000"}]}])
        clear = {"hook_event_name": "SessionStart", "source": "clear", "session_id": "c1ea0000-0000",
                 "transcript_path": new, "cwd": self.dir.name}
        ctxtree.hook(clear, now=1000.0)
        self.assertIsNone(ctxtree.status_of(new, "auto")["compact"])  # the cleared one had no module loaded
        ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path})
        ctxtree.hook(clear, now=1000.0)
        self.assertEqual(ctxtree.status_of(new, "auto")["compact"], "fold")

    def test_a_session_started_by_a_clear_folds_too_when_its_process_says_which_it_cleared(self):
        # Claude Code 2.1.340: at the start hook of a /clear the new log is not written, so it names no session yet
        from unittest import mock
        new = os.path.join(self.dir.name, "c1ea1111-0000.jsonl")
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
            ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path})  # the module, loaded
            ctxtree.hook({"hook_event_name": "SessionStart", "source": "startup", "session_id": "f01d0000-0000",
                          "transcript_path": self.path, "cwd": self.dir.name}, now=900.0)
            ctxtree.hook({"hook_event_name": "SessionStart", "source": "clear", "session_id": "c1ea1111-0000",
                          "transcript_path": new, "cwd": self.dir.name}, now=1000.0)
        self.assertFalse(os.path.exists(new))
        write_session(new, [human("go on", 30), says("n1", "Done.", 31)])
        self.assertEqual(ctxtree.status_of(new, "auto")["compact"], "fold")

    def folded_log(self):
        """The log as Claude Code leaves it after such a fold: the boundary, the fold as a hook's row, then the kept
        rows written again under new ids, with the times they first had"""
        last = sum(r["size"] for r in ctxtree.message_rows(self.path)[0][4:])
        os.environ["CTXTREE_KEPT"] = str(last // 4 + 1)
        out = self.ask()
        at = self.all.index(out["keep"])
        fold = {"type": "user", "timestamp": ts(20), "rowSource": "hook", "uuid": "f1",
                "message": {"role": "user", "content": out["text"]}}
        return self.rows + [{"type": "system", "subtype": "compact_boundary", "timestamp": ts(20),
                             "compactMetadata": {"trigger": "manual", "preTokens": 400000, "postTokens": 900}}, fold] + \
            [dict(r, uuid="k%d" % i) for i, r in enumerate(self.rows[at:])]

    def test_rows_written_again_after_the_fold_are_the_turns_and_calls_they_copy(self):
        self.rows[8]["message"]["content"][0]["input"] = {"command": "git commit -m dock", "description": "Commit"}
        self.rows[9]["message"]["content"][0]["content"] = "[main 4d5e6f] dock"
        write_session(self.path, self.rows)
        before = ctxtree.Session(self.path)
        log = self.folded_log()
        s = write_session(self.path, log)
        self.assertEqual([(t.node, t.words) for t in s.turns], [("t1", "fix the tray icon"), ("t2", "now the dock badge")])
        self.assertEqual([c.node for c in s.every_call()], ["t1.1", "t2.1", "t2.2"])
        self.assertEqual([t.commits for t in s.turns], [1, 1])
        self.assertEqual(ctxtree.render_turn(s.turns[1]), ctxtree.render_turn(before.turns[1]))
        self.assertEqual(s.chars, before.chars)
        checked = ctxtree.check(s)
        self.assertEqual((checked["calls"], checked["missing_calls"], checked["unopened_results"], checked["wrong_results"]),
                         (3, 0, 0, 0))
        # work that goes on after the fold is the kept turn's own, and a new message starts the next
        s = write_session(self.path, log + [
            row(use("m5", "u9", "Bash", {"command": "ls", "description": "List"}, 21), "n1"), row(result("u9", "a", 21), "n2"),
            row(human("ship it", 30), "n3")])
        self.assertEqual([c.node for c in s.every_call()], ["t1.1", "t2.1", "t2.2", "t2.3"])
        self.assertEqual([(t.node, t.words, t.after_compact) for t in s.turns][2:], [("t3", "ship it", True)])
        # and the next fold takes in none of the copies: it begins after them
        rows = ctxtree.message_rows(self.path)[0]
        self.assertEqual([r["uuid"] for r in rows if r["copy"]], ["k%d" % i for i in range(7)])
        self.assertEqual(self.kept(handles=[r["uuid"] for r in rows], rows=rows), "n3")  # the newest whole turn
        self.assertEqual(self.kept(handles=[r["uuid"] for r in rows[:-1]], rows=rows[:-1]), "n1")  # or the part after them

    def test_the_window_after_the_fold_is_what_it_left_until_a_reply_says(self):
        for r in self.rows:
            if r["type"] == "assistant":
                r["message"].update(model="claude-opus-5-5", usage={"input_tokens": 400000})
        log = self.folded_log()
        s = write_session(self.path, log)
        self.assertEqual(s.window, 400000)  # the tree reads the replies as they first were
        left = ctxtree.inplace("f01d0000")["tokens"]
        self.assertGreater(left, 100)
        self.assertEqual(ctxtree.inplace("f01d0000")["folded"], 1000)
        from unittest import mock
        with mock.patch.object(ctxtree, "when", lambda e: 500.0):  # the kept replies were written before the fold
            self.assertEqual(ctxtree.tail(self.path)["window"], left)
        with mock.patch.object(ctxtree, "when", lambda e: 2000.0):  # a reply after it says what the window holds
            self.assertEqual(ctxtree.tail(self.path)["window"], 400000)

    def test_a_reply_kept_from_the_second_of_the_fold_is_not_the_window(self):
        def log(tokens):
            for r in self.rows:
                if r["type"] == "assistant":
                    r["message"].update(model="claude-opus-5-5", usage={"input_tokens": tokens})
            write_session(self.path, self.rows)  # as it was before any fold
            write_session(self.path, self.folded_log())
            return ctxtree.inplace("f01d0000")["tokens"]

        from unittest import mock
        # the fold's time is noted in whole seconds (1000), and a reply's has fractions
        for tokens in (0, 400000):  # a kept reply's counts: zeros as Claude Code writes them now, its old ones before
            left = log(tokens)
            self.assertGreater(left, 100)
            for t in (1000.0, 1000.067, 1000.999):
                with mock.patch.object(ctxtree, "when", lambda e, t=t: t):
                    self.assertEqual(ctxtree.tail(self.path)["window"], left, (tokens, t))
        with mock.patch.object(ctxtree, "when", lambda e: 1001.0):
            self.assertEqual(ctxtree.tail(self.path)["window"], 400000)  # the next second's reply is a new one
        left = log(0)
        with mock.patch.object(ctxtree, "when", lambda e: 1002.5):  # no request is of 0 tokens, whatever its time
            self.assertEqual(ctxtree.tail(self.path)["window"], left)

    def test_the_compactions_own_start_hook_says_nothing_after_a_fold_in_place(self):
        event = {"hook_event_name": "SessionStart", "source": "compact", "session_id": "f01d0000-0000",
                 "transcript_path": self.path}
        self.assertIn("just compacted", ctxtree.hook(event, now=1000.0)["hookSpecificOutput"]["additionalContext"])
        self.ask()
        self.assertIsNone(ctxtree.hook(event, now=1030.0))
        self.assertIn("just compacted", ctxtree.hook(event, now=5000.0)["hookSpecificOutput"]["additionalContext"])

    def test_the_command_answers_the_module_in_json(self):
        import contextlib, io
        from unittest import mock
        event = {"hook_event_name": "session.compact", "transcript_path": self.path, "trigger": "auto", "handles": []}
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ctxtree.main(["hook"]), 0)
        said = json.loads(out.getvalue())
        self.assertEqual((said["keep"], said["kept"]), (None, 0))
        self.assertTrue(said["text"].startswith(ctxtree.FOLDED))


class Slider(unittest.TestCase):
    """A longer session, so the levels have something to choose between"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "fedcba98-0000-0000-0000-000000000000.jsonl")
        entries = []
        for i in range(40):
            entries += [human("step %d of the work" % (i + 1), i * 60), says("m%d" % i, ("note %d " % i) * 300, i * 60 + 1)]
        with open(self.path, "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))
        self.s = ctxtree.Session(self.path)

    def tearDown(self):
        self.dir.cleanup()

    def test_each_level_holds_more_and_keeps_to_its_size(self):
        sizes = []
        for name, tokens in ctxtree.FIXED:
            text, n, cut, mapped = ctxtree.prime(self.s, tokens)
            sizes.append(len(text))
            self.assertIn("### t40 ", text, name)  # the latest turn always shows
            if tokens:
                self.assertLessEqual(len(text), tokens * ctxtree.CHARS, name)
        self.assertEqual(sizes, sorted(sizes))
        self.assertLess(sizes[0], sizes[-1] / 5)
        self.assertEqual(ctxtree.prime(self.s, None)[1], 40)

    def test_a_turn_too_big_for_the_level_is_cut_with_a_way_to_open_it(self):
        with open(self.path, "a") as f:
            f.write(json.dumps(human("one more", 2500)) + "\n" + json.dumps(says("mx", "y" * 50000, 2501)) + "\n")
        text, n, cut, _ = ctxtree.prime(ctxtree.Session(self.path), 2000)
        self.assertTrue(cut)
        self.assertEqual(n, 1)
        self.assertIn("characters left out here: open t41 for all of it", text)

    def test_the_map_keeps_its_newest_episodes_when_it_must_be_cut(self):
        text = ctxtree.fold(self.s, 1000)[0]
        self.assertIn("older stretches of work; `show --level max` lists them all", text)
        self.assertIn("e40 ·", text)

    def test_level_names_sizes_and_what_wins(self):
        self.assertEqual(ctxtree.budget("high"), 24000)
        self.assertEqual(ctxtree.budget("30k"), 30000)
        self.assertIsNone(ctxtree.budget("max"))
        with self.assertRaises(ValueError):
            ctxtree.budget("loud")
        from unittest import mock
        import contextlib, io
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.dir.name, "CTXTREE_LEVEL": ""}):
            self.assertEqual(ctxtree.level_in_force(), "auto")
            with contextlib.redirect_stdout(io.StringIO()):
                ctxtree.main(["level", "xhigh"])
            self.assertEqual(ctxtree.level_in_force(), "xhigh")
            with mock.patch.dict(os.environ, {"CTXTREE_LEVEL": "low"}):
                self.assertEqual(ctxtree.level_in_force(), "low")
                self.assertEqual(ctxtree.level_in_force("max"), "max")
        self.assertIn("[high]", ctxtree.slider("high"))


class Kept(unittest.TestCase):
    """`ctxtree keep`: a session past the day Claude Code deletes its log, still opened by its id"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = os.path.join(self.dir.name, "projects")
        env = mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.dir.name, "data"),
                                           "XDG_CACHE_HOME": os.path.join(self.dir.name, "cache"),
                                           "XDG_STATE_HOME": os.path.join(self.dir.name, "state")})
        env.start()
        self.addCleanup(env.stop)
        for name, value in (("ROOT", root), ("SETTINGS", os.path.join(self.dir.name, "settings.json"))):
            patch = mock.patch.object(ctxtree, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.folder = os.path.join(root, "-home-me-app")
        self.path = os.path.join(self.folder, "feed0000-1111-2222.jsonl")
        self.beside = self.path[:-len(".jsonl")]
        os.makedirs(os.path.join(self.beside, "subagents"))
        os.makedirs(os.path.join(self.beside, "tool-results"))
        rows = [dict(human("find why the tray icon is blank", 0), cwd=APP),
                use("m1", "ua", "Agent", {"description": "look at the tray", "prompt": "find it"}, 1),
                result("ua", "Report: the icon path is wrong.", 9), says("m2", "It was the path." + "x" * 3000, 10)]
        write_session(self.path, rows)
        with open(os.path.join(self.beside, "subagents", "agent-x1.jsonl"), "w") as f:
            f.write("".join(json.dumps(side(e)) + "\n" for e in [
                human("find it", 1), use("s1", "g1", "Grep", {"pattern": "tray"}, 2), result("g1", "tray.rs:12", 3)]))
        with open(os.path.join(self.beside, "subagents", "agent-x1.meta.json"), "w") as f:
            json.dump({"agentType": "general-purpose", "toolUseId": "ua"}, f)
        with open(os.path.join(self.beside, "tool-results", "toolu_big.txt"), "w") as f:
            f.write("a big output\n")

    def run_main(self, argv):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = ctxtree.main(argv)
        return code, out.getvalue()

    def gone(self):
        import shutil
        os.remove(self.path)
        shutil.rmtree(self.beside)

    def test_a_kept_session_still_opens_by_its_id_once_its_own_log_is_gone(self):
        before = ctxtree.Session(self.path)
        meta, made = ctxtree.keep(self.path, now=1000.0)
        self.assertTrue(made)
        self.assertEqual((meta["session"], meta["turns"], meta["files"], meta["cwd"]), ("feed0000-1111-2222", 1, 4, APP))
        self.assertEqual(meta["said"], "find why the tray icon is blank")
        if os.name == "posix":  # Windows has no such modes; its user folders are private by their own rules
            self.assertEqual(os.stat(meta["archive"]).st_mode & 0o077, 0)  # yours alone
        self.assertLess(meta["packed"], meta["bytes"])
        self.assertEqual(ctxtree.find_session("feed0000"), self.path)  # while Claude Code has it, its own log is read
        self.gone()
        found = ctxtree.find_session("feed0000")
        self.assertTrue(found.startswith(os.path.join(self.dir.name, "cache")))
        s = ctxtree.Session(found)
        self.assertEqual(s.id, before.id)
        self.assertEqual(ctxtree.render_turn(s.turns[0]), ctxtree.render_turn(before.turns[0]))
        self.assertEqual([c.node for c in s.every_call()], ["t1.1", "t1.1.1"])  # its subagent's work came too
        self.assertEqual(s.find("t1.1.1").result, "tray.rs:12")
        with open(os.path.join(found[:-len(".jsonl")], "tool-results", "toolu_big.txt")) as f:
            self.assertEqual(f.read(), "a big output\n")
        checked = ctxtree.check(s)
        self.assertEqual((checked["missing_calls"], checked["wrong_results"], checked["agent_lost"]), (0, 0, 0))
        code, out = self.run_main(["open", "feed0000", "t1.1.1"])
        self.assertEqual(code, 0)
        self.assertIn("tray.rs:12", out)
        self.assertIsNone(ctxtree.find_session("beef0000"))

    def test_an_unchanged_session_is_not_kept_twice_and_a_grown_one_is_kept_again(self):
        first, made = ctxtree.keep(self.path, now=1000.0)
        again, made_again = ctxtree.keep(self.path, now=2000.0)
        self.assertEqual((made, made_again, again["kept"]), (True, False, 1000))
        with open(self.path, "a") as f:
            f.write(json.dumps(human("and the dock badge", 20)) + "\n")
        grown, made = ctxtree.keep(self.path, now=3000.0)
        self.assertEqual((made, grown["turns"], grown["kept"]), (True, 2, 3000))
        self.gone()
        self.assertEqual(len(ctxtree.Session(ctxtree.find_session("feed0000")).turns), 2)
        self.assertEqual(len(ctxtree.kept_find("feed0000")), 1)

    def test_the_command_keeps_one_or_all_and_lists_them(self):
        other = os.path.join(self.folder, "beef0000-3333.jsonl")
        write_session(other, [dict(human("rename the export", 0), cwd=APP), says("m9", "Done." + "y" * 3000, 1)])
        from unittest import mock
        with mock.patch.object(ctxtree, "here", lambda cwd=None, agents=("claude",): [other, self.path]):
            code, out = self.run_main(["keep", "feed0000"])
            self.assertIn("Kept feed0000", out)
            self.assertIn("1 turns", out)
            self.assertIn("Claude Code deletes a session's log 30 days after it was last written", out)
            with open(ctxtree.SETTINGS, "w") as f:
                json.dump({"cleanupPeriodDays": 90}, f)
            code, out = self.run_main(["keep", "--all"])
            self.assertIn("Kept 1 session (1 more were kept already and are unchanged)", out)
            self.assertIn("90 days", out)
        self.gone()
        code, out = self.run_main(["keep", "--list"])
        lines = out.splitlines()
        self.assertTrue(any(ln.startswith("feed0000") and "its own log is gone: it opens from here" in ln for ln in lines))
        self.assertTrue(any(ln.startswith("beef0000") and "Claude Code still has its log" in ln for ln in lines))
        self.assertIn("find why the tray icon is blank", out)
        code, out = self.run_main(["keep", "--list", "--json"])
        self.assertEqual(sorted(m["name"][:8] for m in json.loads(out)), ["beef0000", "feed0000"])

    def test_only_the_sessions_own_plain_files_come_out_of_an_archive(self):
        import io, tarfile
        ctxtree.keep(self.path, now=1000.0)
        archive = ctxtree.kept_find("feed0000")[0]
        evil = os.path.join(self.dir.name, "data", "ctxtree", "kept", "feed0000-1111-2222.tar.gz")
        with tarfile.open(archive, "r:gz") as old:
            members = [(m, old.extractfile(m).read() if m.isfile() else None) for m in old]
        with tarfile.open(evil, "w:gz") as tar:
            for m, body in members:
                tar.addfile(m, io.BytesIO(body) if body is not None else None)
            for name in ("../escaped.txt", "feed0000-1111-2222/../../escaped2.txt", "other-session.jsonl",
                         "/abs.txt", "feed0000-1111-2222.jsonl/x"):
                info = tarfile.TarInfo(name)
                info.size = 3
                tar.addfile(info, io.BytesIO(b"bad"))
            link = tarfile.TarInfo("feed0000-1111-2222/link")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tar.addfile(link)
        self.gone()
        found = ctxtree.find_session("feed0000")
        out = os.path.dirname(found)
        took = sorted(os.path.relpath(os.path.join(r, n), out) for r, _, names in os.walk(out) for n in names)
        self.assertEqual(took, ["feed0000-1111-2222.jsonl", "feed0000-1111-2222.kept",
                                os.path.join("feed0000-1111-2222", "subagents", "agent-x1.jsonl"),
                                os.path.join("feed0000-1111-2222", "subagents", "agent-x1.meta.json"),
                                os.path.join("feed0000-1111-2222", "tool-results", "toolu_big.txt")])
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, "cache", "ctxtree", "escaped.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, "cache", "escaped2.txt")))

    def test_a_file_that_is_no_archive_of_ctxtrees_is_passed_by(self):
        with open(os.path.join(ctxtree.kept_dir(), "feed0000-junk.tar.gz"), "w") as f:
            f.write("not a tar")
        self.assertEqual(ctxtree.kept_list(), [])
        os.remove(self.path)
        self.assertIsNone(ctxtree.find_session("feed0000"))


def uid(n):
    return "00000000-0000-4000-8000-%012d" % n


class FoldMend(unittest.TestCase):
    """A fold in place's kept rows as Claude Code 2.1.340 writes them: a kept tool result's parentUuid and
    sourceToolAssistantUUID name the call before the boundary, and kept replies have their originals' message ids.
    fold_mend points each at the kept copy and gives each kept reply an id of its own, in place."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "f01d0001-0000.jsonl")
        m1, m2 = "msg_01AbCdEfGhIjKlMnOpQrStUv", "msg_01ZyXwVuTsRqPoNmLkJiHgFe"

        def at(e, n, parent):
            return dict(e, uuid=uid(n), parentUuid=parent, sessionId="f01d0001-0000")
        call, ok = use(m1, "toolu_1", "Bash", {"command": "make", "description": "Build"}, 2), result("toolu_1", "ok", 3)
        self.before = [at(human("build it", 1), 1, None), at(call, 2, uid(1)),
                       at(dict(ok, sourceToolAssistantUUID=uid(2)), 3, uid(2)), at(says(m2, "Built.", 4), 4, uid(3))]
        self.fold = [{"type": "system", "subtype": "compact_boundary", "timestamp": ts(10), "uuid": uid(10),
                      "parentUuid": None, "logicalParentUuid": uid(4)},
                     at(human(ctxtree.FOLDED + " The map.", 10), 11, uid(10)),
                     at(human("build it", 1), 12, uid(11)), at(call, 13, uid(12)),
                     at(dict(ok, sourceToolAssistantUUID=uid(2)), 14, uid(2)),  # the stale link
                     at(says(m2, "Built.", 4), 15, uid(14))]
        self.next = [at(human("now ship it", 11), 16, uid(15))]
        self.write(self.before + self.fold + self.next)

    def write(self, rows, mode="w"):
        with open(self.path, mode, encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(e) + "\n" for e in rows))

    def rows(self):
        with open(self.path, encoding="utf-8", newline="\n") as f:
            return [json.loads(line) for line in f]

    def test_each_kept_result_points_at_the_kept_call_and_each_kept_reply_has_an_id_of_its_own(self):
        with open(self.path, "rb") as f:
            was = f.read()
        r = ctxtree.fold_mend(self.path)
        at = sum(len(json.dumps(e)) + 1 for e in self.before)  # where the boundary's row begins
        self.assertEqual((r["links"], r["ids"], r["left"], r["offset"], r["settled"]), (1, 2, 0, at, True))
        rows = self.rows()
        self.assertEqual(rows[:5], json.loads(json.dumps(self.before + self.fold[:1])))  # before the boundary: as it was
        self.assertEqual((rows[8]["parentUuid"], rows[8]["sourceToolAssistantUUID"]), (uid(13), uid(13)))
        ids = [rows[i]["message"]["id"] for i in (7, 9)]
        for old, new in zip(("msg_01AbCdEfGhIjKlMnOpQrStUv", "msg_01ZyXwVuTsRqPoNmLkJiHgFe"), ids):
            self.assertEqual((len(new), new[:14]), (len(old), old[:14]))
            self.assertNotEqual(new, old)
        with open(self.path, "rb") as f:
            now = f.read()
        self.assertEqual(len(now), len(was))  # in place: the log keeps its size, and only those values changed
        self.assertEqual(sum(a != b for a, b in zip(was, now)) <= 2 * 36 + 2 * 12, True)
        self.assertEqual({k: v for k, v in ctxtree.fold_mend(self.path).items() if k in ("links", "ids")},
                         {"links": 0, "ids": 0})  # a second time: nothing left to do

    def test_every_row_of_a_kept_reply_gets_the_same_id(self):
        m = "msg_01AbCdEfGhIjKlMnOpQrStUv"
        two = [dict(says(m, "Building.", 2), uuid=uid(20), parentUuid=uid(11)),
               dict(says(m, "Then testing.", 2), uuid=uid(21), parentUuid=uid(20))]
        self.write(self.before + self.fold[:2] + two + [dict(self.next[0], parentUuid=uid(21))])
        ctxtree.fold_mend(self.path)
        rows = self.rows()
        self.assertEqual(rows[6]["message"]["id"], rows[7]["message"]["id"])
        self.assertNotEqual(rows[6]["message"]["id"], m)

    def test_a_mended_kept_reply_is_still_read_as_a_copy(self):
        ctxtree.fold_mend(self.path)
        words = [w for t in ctxtree.Session(self.path).turns for kind, w in t.items if kind == "text"]
        self.assertEqual(words.count("Built."), 1)

    def test_a_patch_while_rows_are_appended_leaves_every_appended_row_whole(self):
        import threading
        self.write(self.before + self.fold)
        with open(self.path, "ab") as f:  # a row half written: not read, not touched
            f.write(b'{"type": "user", "uuid": "' + uid(16).encode())
        added = [dict(human("row %d" % i, 11), uuid=uid(100 + i), parentUuid=uid(99 + i)) for i in range(400)]
        lines = [(json.dumps(e) + "\n").encode() for e in added]
        lines[0] = b'", "timestamp": "%s"}\n' % ts(11).encode()  # the half row's end

        def append():
            for line in lines:
                with open(self.path, "ab") as f:  # as Claude Code writes: appended, nothing else
                    f.write(line)
        t = threading.Thread(target=append)
        t.start()
        mended = 0
        while t.is_alive() or not mended:
            try:
                mended += ctxtree.fold_mend(self.path)["links"]
            except ValueError:
                pass
        t.join()
        rows = self.rows()
        self.assertEqual(mended, 1)
        self.assertEqual((rows[8]["parentUuid"], rows[10]["uuid"]), (uid(13), uid(16)))
        with open(self.path, "rb") as f:
            self.assertTrue(f.read().endswith(b"".join(lines[1:])))  # every appended byte where it was written
        self.assertEqual(len(rows), 10 + len(added))

    def test_nothing_is_written_when_a_value_changed_after_it_was_read(self):
        from unittest import mock
        real, once = ctxtree.mend_id, []

        def meddle(*a):  # another writer changes the stale link between the read and the write
            if once:
                return real(*a)
            once.append(1)
            with open(self.path, "r+b") as f:
                data = f.read()
                f.seek(data.rindex(b'"parentUuid": "%s"' % uid(2).encode()) + len('"parentUuid": "'))
                f.write(uid(3).encode())
            return real(*a)
        with open(self.path, "rb") as f:
            was = f.read()
        with mock.patch.object(ctxtree, "mend_id", side_effect=meddle), self.assertRaises(ValueError):
            ctxtree.fold_mend(self.path)
        at = was.rindex(b'"parentUuid": "%s"' % uid(2).encode()) + len('"parentUuid": "')
        with open(self.path, "rb") as f:  # the other writer's change, and none of fold_mend's
            self.assertEqual(f.read(), was[:at] + uid(3).encode() + was[at + 36:])

    def test_a_hook_after_a_fold_mends_it_and_stops_looking_once_its_rows_are_all_there(self):
        from unittest import mock
        self.write(self.before)
        ctxtree.inplace_note("f01d0001", folded=1000, mend=os.path.getsize(self.path))  # as the fold notes it
        stop = {"hook_event_name": "Stop", "transcript_path": self.path, "session_id": "f01d0001-0000"}
        self.write(self.fold, "a")  # kept rows, and nothing yet after them: looked for again
        with mock.patch.object(ctxtree, "fold_tip", return_value=None):
            ctxtree.hook(stop, now=1010)
            self.assertEqual(self.rows()[8]["parentUuid"], uid(13))
            self.assertIn("mend", ctxtree.inplace("f01d0001"))
            self.write(self.next, "a")
            ctxtree.hook(stop, now=1020)
            self.assertNotIn("mend", ctxtree.inplace("f01d0001"))

    def test_a_compactions_start_hook_leaves_a_mender_to_wait_for_the_rows(self):
        from unittest import mock
        self.write(self.before)
        ctxtree.inplace_note("f01d0001", folded=1000, mend=os.path.getsize(self.path))
        event = {"hook_event_name": "SessionStart", "source": "compact", "transcript_path": self.path,
                 "session_id": "f01d0001-0000"}
        with mock.patch.object(ctxtree.subprocess, "Popen") as popen:
            ctxtree.mend_due(event, 1001)
        self.assertEqual(popen.call_args[0][0][-6:], ["mend", "--sid", "f01d0001-0000", "--wait", str(ctxtree.MEND_WAIT),
                                                      self.path])
        self.write(self.fold + self.next, "a")  # what Claude Code writes next: the mender finds it
        ctxtree.mend_wait(self.path, 5)
        self.assertEqual((self.rows()[8]["parentUuid"], ctxtree.inplace("f01d0001").get("mend")), (uid(13), None))

    def test_a_log_folded_before_this_is_mended_by_the_command(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ctxtree.main(["mend", self.path]), 0)
        self.assertIn("1 tool result linked to the kept call, 2 kept replies given an id of their own", out.getvalue())
        self.assertEqual(self.rows()[8]["parentUuid"], uid(13))

    def journal(self):
        with open(ctxtree.mend_journal(), encoding="utf-8") as f:
            return [json.loads(line) for line in f if json.loads(line)["log"] == os.path.realpath(self.path)]

    def test_each_value_a_mend_writes_is_journaled_first_and_undo_puts_back_what_it_found(self):
        with open(self.path, "rb") as f:
            was = f.read()
        ctxtree.fold_mend(self.path)
        with open(self.path, "rb") as f:
            mended = f.read()
        notes = self.journal()
        self.assertEqual(len(notes), 4)  # parentUuid and sourceToolAssistantUUID of one result, the ids of two replies
        for n in notes:
            old, new = n["old"].encode("latin-1"), n["new"].encode("latin-1")
            self.assertEqual((was[n["at"]:n["at"] + len(old)], mended[n["at"]:n["at"] + len(new)]), (old, new))
            self.assertNotEqual(old, new)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ctxtree.main(["mend", "--undo", self.path]), 0)
        self.assertIn("4 values put back", out.getvalue())
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)
        self.assertEqual([n.get("undo") for n in self.journal()[4:]], [True] * 4)  # the undo is journaled too
        self.assertEqual(ctxtree.mend_undo(self.path), 0)  # again: nothing left to put back
        ctxtree.fold_mend(self.path)  # mended again, the same way, and undone again
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), mended)
        self.assertEqual(ctxtree.mend_undo(self.path), 4)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)

    def test_undo_leaves_the_log_as_it_is_where_a_mended_value_has_changed_since(self):
        ctxtree.fold_mend(self.path)
        n = self.journal()[-1]
        with open(self.path, "r+b") as f:  # someone else wrote there since
            f.seek(n["at"])
            f.write(b"Z" * len(n["new"]))
        with open(self.path, "rb") as f:
            now = f.read()
        with self.assertRaises(ValueError):
            ctxtree.mend_undo(self.path)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), now)

    def test_nothing_is_written_to_a_log_where_the_journal_cannot_be(self):
        from unittest import mock
        with open(self.path, "rb") as f:
            was = f.read()
        with mock.patch.object(ctxtree, "mend_journal", return_value=os.path.join(self.dir.name, "no", "journal")):
            with self.assertRaises(OSError):
                ctxtree.fold_mend(self.path)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)

    def test_a_mend_reads_from_where_the_kept_turns_began_not_the_whole_log(self):
        from unittest import mock
        pad = [dict(human("pad %d %s" % (i, "x" * 3000), 0), uuid=uid(1000 + i), parentUuid=uid(999 + i) if i else None)
               for i in range(1500)]  # 4.5 MB of older turns, before the turn the fold keeps
        self.write(pad + [dict(self.before[0], parentUuid=uid(2499))] + self.before[1:] + self.fold + self.next)
        read, real = [], open

        class Counted:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def read(self, *a):
                b = self.f.read(*a)
                read.append(len(b))
                return b

            def readline(self, *a):
                b = self.f.readline(*a)
                read.append(len(b))
                return b

            def __getattr__(self, name):
                return getattr(self.f, name)
        with mock.patch.object(ctxtree, "open", create=True, new=lambda *a, **k: Counted(real(*a, **k))):
            r = ctxtree.fold_mend(self.path)
            self.assertEqual((r["links"], r["ids"]), (1, 2))
            self.assertLess(sum(read), (1 << 20) + (1 << 18))  # back to the boundary: one step of 1 MB; then 64 KB
            self.assertGreater(os.path.getsize(self.path), 4 * (1 << 20))
            self.assertLess(r["read"], 4000)  # what is parsed: the kept turn's originals, the boundary and on
            del read[:]
            self.assertIsNone(ctxtree.fold_mend(self.path, since=os.path.getsize(self.path)))  # its rows not yet in
            self.assertLess(sum(read), 100)

    def test_a_fold_that_keeps_a_turn_an_earlier_fold_kept_finds_its_original_past_that_fold(self):
        ctxtree.fold_mend(self.path)
        first = [self.rows()[i]["message"]["id"] for i in (7, 9)]
        again = [dict(self.fold[0], uuid=uid(30), timestamp=ts(20)), dict(self.fold[1], uuid=uid(31), parentUuid=uid(30))]
        again += [dict(e, uuid=uid(n), parentUuid=p) for e, n, p in zip(self.fold[2:], (32, 33, 34, 35),
                                                                        (uid(31), uid(32), uid(2), uid(34)))]
        self.write(again + [dict(self.next[0], uuid=uid(36), parentUuid=uid(35), timestamp=ts(21))], "a")
        r = ctxtree.fold_mend(self.path)
        self.assertEqual((r["links"], r["ids"]), (1, 2))
        rows = self.rows()
        for i, m in zip((14, 16), ("msg_01AbCdEfGhIjKlMnOpQrStUv", "msg_01ZyXwVuTsRqPoNmLkJiHgFe")):
            self.assertNotIn(rows[i]["message"]["id"], [m] + first)

    def test_the_mender_a_start_hook_leaves_runs_on_by_itself_and_mends_the_rows_once_written(self):
        import subprocess
        from unittest import mock
        self.write(self.before)
        ctxtree.inplace_note("f01d0001", folded=int(time.time()), mend=os.path.getsize(self.path))
        event = {"hook_event_name": "SessionStart", "source": "compact", "transcript_path": self.path,
                 "session_id": "f01d0001-0000"}
        started, real = [], subprocess.Popen

        def spawn(*a, **k):  # the real process, kept to wait for, and ended if a check fails before it ends
            started.append(real(*a, **k))
            self.addCleanup(lambda p=started[-1]: p.poll() is None and (p.kill(), p.wait()))
            return started[-1]
        with mock.patch.object(ctxtree, "MEND_WAIT", 30), mock.patch.object(ctxtree.subprocess, "Popen", side_effect=spawn):
            ctxtree.mend_due(event, time.time())
        self.assertEqual(len(started), 1)
        time.sleep(0.5)
        self.write(self.fold + self.next, "a")  # Claude Code writes the fold's rows after the hook has ended
        started[0].wait(timeout=60)
        self.assertEqual((self.rows()[8]["parentUuid"], ctxtree.inplace("f01d0001").get("mend")), (uid(13), None))
        self.assertEqual(len(self.journal()), 4)

    def two_rows(self):
        """the fold's kept reply "Built." as two rows of one id, the way Claude Code writes a reply block by block"""
        m = "msg_01ZyXwVuTsRqPoNmLkJiHgFe"
        return [dict(says(m, "Built.", 4), uuid=uid(15), parentUuid=uid(14), sessionId="f01d0001-0000"),
                dict(says(m, "All green.", 4), uuid=uid(17), parentUuid=uid(15), sessionId="f01d0001-0000")]

    def whole_rows(self):
        with open(self.path, "rb") as f:
            return [json.loads(line) for line in f.read().split(b"\n")[:-1]]

    def test_a_kept_reply_read_over_several_passes_keeps_one_id(self):
        from unittest import mock
        first, second = self.two_rows()
        line = (json.dumps(second) + "\n").encode()
        for journal in (True, False):  # and a mender with no journal to go by works out the same id
            with self.subTest(journal=journal):
                self.write(self.before + self.fold[:5] + [first])
                with open(self.path, "ab") as f:
                    f.write(line[:40])  # the reply's second row, half written when a pass reads
                ctxtree.fold_mend(self.path)
                fresh = self.whole_rows()[9]["message"]["id"]
                self.assertNotEqual(fresh, first["message"]["id"])
                with open(self.path, "ab") as f:  # the rest of it, then a row that quotes the fresh id
                    f.write(line[40:] + (json.dumps(dict(human("grep found %s" % fresh, 11), uuid=uid(18),
                                                         parentUuid=uid(17))) + "\n").encode())
                with mock.patch.object(ctxtree, "mend_known", return_value={}) if not journal \
                        else contextlib.nullcontext():
                    self.assertEqual(ctxtree.fold_mend(self.path)["ids"], 1)
                rows = self.whole_rows()
                self.assertEqual([rows[i]["message"]["id"] for i in (9, 10)], [fresh, fresh])

    def test_a_mend_in_two_passes_undone_and_made_again_writes_the_same_bytes(self):
        first, second = self.two_rows()
        whole = self.before + self.fold[:5] + [first, second, dict(self.next[0], parentUuid=uid(17))]
        self.write(whole)
        with open(self.path, "rb") as f:
            was = f.read()
        self.write(whole[:-2])
        ctxtree.fold_mend(self.path)
        self.write(whole[-2:], "a")
        self.assertEqual(ctxtree.fold_mend(self.path)["ids"], 1)
        with open(self.path, "rb") as f:
            mended = f.read()
        self.assertEqual(ctxtree.mend_undo(self.path), 5)  # a link and its source, the call's id, two rows' ids
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)
        ctxtree.fold_mend(self.path)  # in one pass now
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), mended)

    def test_ids_and_links_of_other_shapes_are_left_as_they_are(self):
        call, ok, built = self.fold[3:6]
        odd = [dict(call, message=dict(call["message"], id=[call["message"]["id"]])),  # an id that is a list
               dict(ok, message=dict(ok["message"], content=[dict(ok["message"]["content"][0], tool_use_id=["toolu_1"])])),
               dict(built, uuid=[uid(15)], message=dict(built["message"], id={"id": built["message"]["id"]})),
               dict(says("msg_012", "Short.", 5), uuid=uid(18), parentUuid=uid(14))]  # an id too short to make anew
        self.write(self.before + [dict(says("msg_012", "Short.", 5), uuid=uid(5), parentUuid=uid(4))] + self.fold[:3]
                   + odd + self.next)
        with open(self.path, "rb") as f:
            was = f.read()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ctxtree.main(["mend", self.path]), 0)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)
        for n in range(8):
            self.assertIsNone(ctxtree.mend_id("m" * n, "salt", b""))
        for n in range(8, 40):  # msg_bench_001 (a stand-in API's) is 13
            fresh = ctxtree.mend_id("m" * n, "salt", b"")
            self.assertEqual((len(fresh), fresh[:max(4, n - 12)]), (n, "m" * max(4, n - 12)))

    def test_a_value_of_another_length_is_not_written(self):
        with open(self.path, "rb") as f:
            was = f.read()
        at, m = was.index(b"msg_01AbCdEfGhIjKlMnOpQrStUv"), b"msg_01AbCdEfGhIjKlMnOpQrStUv"
        with self.assertRaises(ValueError):
            ctxtree.mend_write(self.path, [(at, m, m[:-1] + b"X"), (at, m, m + b"X")])
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)
        self.assertFalse(os.path.exists(ctxtree.mend_journal()) and self.journal())

    def test_a_second_fold_before_the_first_is_all_mended_hides_neither(self):
        stop = {"hook_event_name": "Stop", "transcript_path": self.path, "session_id": "f01d0001-0000"}
        self.write(self.before)
        floor, folds = ctxtree.mend_floor(self.path, 1000)
        self.assertEqual((floor, folds), (os.path.getsize(self.path), 1))
        ctxtree.inplace_note("f01d0001", folded=1000, mend=floor, folds=folds)
        self.write(self.fold, "a")  # the first fold's rows, and none after them yet: then the second fold's hook
        self.assertEqual(ctxtree.mend_floor(self.path, 1010, ctxtree.inplace("f01d0001")["mend"]), (floor, 2))
        ctxtree.inplace_note("f01d0001", folded=1010, mend=floor, folds=2)
        self.write([dict(human("/compact", 10), uuid=uid(19), parentUuid=uid(15))], "a")  # after the first's rows
        ctxtree.mend_due(stop, 1011)
        self.assertEqual(self.rows()[8]["parentUuid"], uid(13))  # the first fold's rows are mended
        self.assertEqual(ctxtree.inplace("f01d0001")["mend"], floor)  # and the second's still looked for
        again = [dict(self.fold[0], uuid=uid(30), timestamp=ts(20)), dict(self.fold[1], uuid=uid(31), parentUuid=uid(30))]
        again += [dict(e, uuid=uid(n), parentUuid=p) for e, n, p in zip(self.fold[2:], (32, 33, 34, 35),
                                                                        (uid(31), uid(32), uid(2), uid(34)))]
        self.write(again + [dict(self.next[0], uuid=uid(36), parentUuid=uid(35), timestamp=ts(21))], "a")
        ctxtree.mend_due(stop, 1030)
        rows = self.rows()
        self.assertEqual((rows[15]["parentUuid"], rows[15]["sourceToolAssistantUUID"]), (uid(33), uid(33)))
        self.assertNotIn("mend", ctxtree.inplace("f01d0001"))

    def test_a_fold_whose_boundary_is_written_before_its_hook_reads_the_log_is_still_mended(self):
        self.write(self.before + self.fold[:1])
        b = ctxtree.when(self.fold[0])
        self.assertEqual(ctxtree.mend_floor(self.path, b + 3600), (os.path.getsize(self.path), 1))  # an old one's
        floor = sum(len(json.dumps(e)) + 1 for e in self.before)
        self.assertEqual(ctxtree.mend_floor(self.path, b + 1), (floor, 1))  # written a moment ago: its own
        ctxtree.inplace_note("f01d0001", folded=int(b) + 1, mend=floor, folds=1)
        self.write(self.fold[1:] + self.next, "a")
        ctxtree.mend_due({"hook_event_name": "Stop", "transcript_path": self.path, "session_id": "f01d0001-0000"}, b + 2)
        self.assertEqual((self.rows()[8]["parentUuid"], ctxtree.inplace("f01d0001").get("mend")), (uid(13), None))

    def test_the_mender_reads_the_note_of_the_session_it_is_told(self):
        from unittest import mock
        self.write(self.before)
        sid = "5e55e55e-0000"  # not the log's name
        ctxtree.inplace_note(sid, folded=int(time.time()), mend=os.path.getsize(self.path))
        event = {"hook_event_name": "SessionStart", "source": "compact", "transcript_path": self.path, "session_id": sid}
        with mock.patch.object(ctxtree.subprocess, "Popen") as popen:
            ctxtree.mend_due(event, time.time())
        cli = popen.call_args[0][0]
        cli = cli[cli.index("mend"):]
        self.assertEqual(cli, ["mend", "--sid", sid, "--wait", str(ctxtree.MEND_WAIT), self.path])
        self.write(self.fold + self.next, "a")
        cli[cli.index("--wait") + 1] = "5"
        self.assertEqual(ctxtree.main(cli), 0)
        self.assertEqual((self.rows()[8]["parentUuid"], ctxtree.inplace(sid).get("mend")), (uid(13), None))

    def test_a_log_replaced_while_it_is_mended_is_not_said_to_be_mended(self):
        from unittest import mock
        with open(self.path, "rb") as f:
            was = f.read()
        other = os.path.join(self.dir.name, "other.jsonl")  # what the log's path names once it is replaced
        with open(other, "wb") as f:
            f.write(was)
        real_note, real_stat, moved = ctxtree.mend_note, os.stat, []

        def note(rows):  # the path moves to the other file after the journal is written, before the log is
            real_note(rows)
            moved.append(1)

        def stat(p, *a, **k):  # as the path reads then (a rename over an open file: POSIX allows it, Windows doesn't)
            return real_stat(other if moved and os.fspath(p) == self.path else p, *a, **k)
        with mock.patch.object(ctxtree, "mend_note", side_effect=note), mock.patch.object(ctxtree.os, "stat", stat), \
                self.assertRaises(ValueError):
            ctxtree.fold_mend(self.path)
        self.assertEqual(len([n for n in self.journal() if n.get("void")]), 4)
        self.assertEqual(ctxtree.mend_undo(self.path), 0)  # nothing it wrote is said to be in the log: no place to check

    def test_one_mender_at_a_time(self):
        from unittest import mock
        with open(self.path, "rb") as f:
            was = f.read()
        with mock.patch.object(ctxtree, "MEND_LOCK", 0.2), ctxtree.mend_lock():
            with self.assertRaises(OSError):
                ctxtree.fold_mend(self.path)
            with self.assertRaises(OSError):
                ctxtree.mend_undo(self.path)
            self.assertEqual(ctxtree.fold_mend(self.path, write=False)["links"], 1)  # a read alone doesn't wait
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)
        self.assertEqual(ctxtree.fold_mend(self.path)["links"], 1)  # once the other has let go

    def test_every_row_of_a_kept_reply_takes_its_id_and_its_words_are_read_once(self):
        m = "msg_01ZyXwVuTsRqPoNmLkJiHgFe"
        bare = dict(says(m, "All green.", 4), uuid=uid(17), parentUuid=uid(15))
        del bare["timestamp"]  # a copy with no time
        newer = dict(says(m, "And tested.", 10), uuid=uid(18), parentUuid=uid(17))  # the reply goes on past the boundary
        self.write(self.before + [dict(says(m, "All green.", 4), uuid=uid(5), parentUuid=uid(4))] + self.fold
                   + [bare, newer, dict(self.next[0], parentUuid=uid(18))])
        ctxtree.fold_mend(self.path)
        ids = {e["message"]["id"] for e in self.rows()[6:] if e.get("type") == "assistant" and "Built." not in str(e)
               and "make" not in str(e)} | {self.rows()[10]["message"]["id"]}
        self.assertEqual(len(ids), 1)
        self.assertNotIn(m, ids)
        words = [w for t in ctxtree.Session(self.path).turns for kind, w in t.items if kind == "text"]
        self.assertEqual([words.count(w) for w in ("Built.", "All green.", "And tested.")], [1, 1, 1])

    def test_a_summary_and_a_log_with_no_compaction_are_left_alone(self):
        self.write(self.before)
        self.assertIsNone(ctxtree.fold_mend(self.path))
        summary = [self.fold[0], dict(human("Summary: built.", 10), uuid=uid(11), parentUuid=uid(10)),
                   dict(self.next[0], parentUuid=uid(11))]
        self.write(self.before + summary)
        with open(self.path, "rb") as f:
            was = f.read()
        r = ctxtree.fold_mend(self.path)
        self.assertEqual((r["links"], r["ids"], r["left"]), (0, 0, 0))
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), was)


class ATurnThatWaits(unittest.TestCase):
    """turn_waits: whether a session's newest request asked for a tool call whose result isn't in the log yet"""

    def waits(self, *rows):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.jsonl")
            write_session(path, [row(r, "r%d" % n) for n, r in enumerate(rows)])
            return ctxtree.turn_waits(path)

    def test_a_call_with_no_result_waits_and_one_with_its_result_does_not(self):
        ask = human("commit it", 0)
        call = use("m1", "u1", "Bash", {"command": "git commit"}, 1)
        self.assertTrue(self.waits(ask, thinks("m1", 1), call))
        self.assertFalse(self.waits(ask, call, result("u1", "done", 2)))            # between its requests
        self.assertFalse(self.waits(ask, call, result("u1", "done", 2), says("m2", "Committed.", 3)))
        self.assertFalse(self.waits(ask, says("m1", "Nothing to commit.", 1)))
        self.assertFalse(self.waits())

    def test_calls_of_one_request_written_over_several_rows_are_all_read(self):
        ask, a, b = human("look", 0), use("m1", "u1", "Read", {"file_path": "/a"}, 1), use("m1", "u2", "Bash", {}, 1)
        self.assertTrue(self.waits(ask, a, b, result("u1", "A", 2)))
        self.assertTrue(self.waits(ask, a, b, result("u2", "B", 2)))                 # the other one waits
        self.assertFalse(self.waits(ask, a, b, result("u2", "B", 2), result("u1", "A", 2)))

    def test_a_refused_or_interrupted_call_and_a_subagents_call_do_not_wait(self):
        ask, call = human("commit it", 0), use("m1", "u1", "Bash", {"command": "git commit"}, 1)
        no = result("u1", "The user doesn't want to proceed with this tool use.", 2, error=True)
        stop = {"type": "user", "timestamp": ts(2), "message": {"role": "user", "content": [
            {"type": "text", "text": "[Request interrupted by user for tool use]"}]}}
        self.assertFalse(self.waits(ask, call, no, stop))                           # No or Esc, as 2.1.340 writes them
        self.assertFalse(self.waits(ask, call, stop))
        self.assertFalse(self.waits(ask, says("m1", "Done.", 1), use("s1", "x1", "Bash", {}, 2, side=True)))


class ThePluginsHooksModule(unittest.TestCase):
    """plugin/hooks/register.ts, as far as Python can check it. Its behaviour is tested with Claude Code's own kit
    (`claude plugin test plugin`), which runs where Claude Code is installed."""

    def test_it_is_listed_and_hooks_only_the_events_older_versions_know(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin")
        with open(os.path.join(root, "hooks", "hooks.json"), encoding="utf-8") as f:
            listed = json.load(f)
        self.assertEqual(listed["modules"], ["./register.ts"])
        # the classic hooks stay: at a session's start, at a turn's end and at a permission prompt (a keeper for a turn
        # that waits there), and none on a message as it is sent
        self.assertEqual(sorted(listed["hooks"]), ["Notification", "SessionStart", "Stop"])
        self.assertEqual([m.get("matcher") for m in listed["hooks"]["Notification"]], ["permission_prompt"])
        with open(os.path.join(root, "hooks", "hooks.json"), encoding="utf-8") as f:
            self.assertNotIn("UserPromptSubmit", f.read())
        self.assertEqual({h["command"] for on in listed["hooks"].values() for m in on for h in m["hooks"]},
                         {'"${CLAUDE_PLUGIN_ROOT}/bin/ctxtree" hook 2>/dev/null || true'})
        with open(os.path.join(root, "hooks", "register.ts"), encoding="utf-8") as f:
            src = f.read()
        # an event a Claude Code doesn't know keeps the whole module from loading there (session.load did, on 2.1.275)
        # (turn.complete, for the fold by itself at a size, and ui.render, for the fold's one line on screen, are known
        # to 2.1.327; session.state and session.load are not)
        self.assertEqual(re.findall(r"\bon\('([a-z.]+)'", src),
                         ["session.start", "turn.complete", "ui.render", "session.compact"])
        # the row it redraws is the one that opens as ctxtree.py opens a fold in place
        self.assertIn("const FOLDED = '%s'" % ctxtree.FOLDED, src)
        # and it asks ctxtree.py beside the manifest, by the names module_hook answers to
        self.assertIn("`${$.plugin.root}/ctxtree.py`, 'hook'", src)
        self.assertEqual(sorted(set(re.findall(r"hook_event_name: '([a-z.]+)'", src))),
                         ["session.compact", "session.idle", "session.start", "turn.complete"])
        for name in ("session.start", "session.compact", "session.idle", "turn.complete"):
            self.assertIn('"%s"' % name, open(ctxtree.__file__, encoding="utf-8").read())


def write_session(path, entries):
    with open(path, "w") as f:
        f.write("".join(json.dumps(e) + "\n" for e in entries))
    return ctxtree.Session(path)


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class ResumeAfterAFold(unittest.TestCase):
    """Claude Code resumes a session from its newest row by following parentUuid back. A fold can leave rows after
    it that name a row from before it (a kept tool result, written again with its call's old row as parent), and a
    resume of such a session doesn't come back as it was: wherever ctxtree would say `claude --resume`, it offers a
    fresh start from the folded view instead. A session folded cleanly, or never folded, is told as before."""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        mock.patch.object(ctxtree, "YOU", "ctxtree").start()  # as when it's installed
        self.addCleanup(mock.patch.stopall)

    def log(self, sid, fold=None, filler=None):
        """A session warm ten minutes ago, its window 500k. fold: None, "clean" (every row after the fold follows
        one after it) or "stale" (the kept tool result names its call's row from before the fold). filler: the
        bytes of a row written after the fold, to move where a read from the end cuts its chunks."""
        t, rows = time.time() - 600, []

        def add(e, at, parent=True):
            e = dict(e, uuid="%s-r%d" % (sid, len(rows)), parentUuid=rows[-1]["uuid"] if rows and parent else None,
                     timestamp=iso(t + at), sessionId=sid, cwd=APP)
            rows.append(e)
            return e

        add(human("make the dock badge count the agents that need you", 0), -300)
        call = add(use("m1", "u1", "Read", {"file_path": "/repo/badge.rs"}, 0), -290)
        add(result("u1", "fn badge() {}", 0), -280)
        add(says("m2", "Read it; changing it now.", 0), -270)
        if fold:
            add({"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted",
                 "logicalParentUuid": rows[-1]["uuid"], "compactMetadata": {"trigger": "manual"}}, -200, parent=False)
            add(use("m1", "u1", "Read", {"file_path": "/repo/badge.rs"}, 0), -290)  # a kept row, written again
            kept = add(result("u1", "fn badge() {}", 0), -280)
            if fold == "stale":
                kept["parentUuid"] = call["uuid"]
            if filler:
                row_ = add(says("m3", 'quoted, not a row: "compact_boundary" ', 0), -100)
                row_["message"]["content"][0]["text"] += "x" * (filler - len(json.dumps(row_)) - 1)
        add(human("ok", 0), -60)
        reply = add(says("m4", "Done: the badge now counts agents that need you.", 0), -30)
        reply["message"].update(model="claude-opus-5-5", usage={
            "input_tokens": 0, "cache_read_input_tokens": 500000, "cache_creation_input_tokens": 0})
        path = os.path.join(self.dir.name, sid + ".jsonl")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(e) + "\n" for e in rows))
        return path

    def test_a_session_whose_fold_left_stale_links_is_offered_a_fresh_start_not_a_resume(self):
        path = self.log("aaaa1111", fold="stale")
        s = ctxtree.Session(path)
        self.assertEqual((s.stale_links, ctxtree.stale_links(path)), (1, 1))
        said = ctxtree.card(s, "auto")
        lines = said.splitlines()
        lead = next(i for i, line in enumerate(lines) if line.startswith("Start fresh from the folded view"))
        self.assertEqual(lines[lead + 1].strip(), "ctxtree resume")
        self.assertIn("a resume of it wouldn't come back as it was", lines[lead + 2])
        self.assertNotIn("claude --resume aaaa1111", said)
        self.assertNotIn("go straight back", said)
        running = {s.id: {"session": s.id, "state": "done", "reach": {"kind": "tmux", "target": "w:1"}}}
        self.assertIn("switch to it in tmux session w", ctxtree.card(s, "auto", running))  # open: switching is fine
        line = ctxtree.restart_line(s.id, path)
        self.assertIn("`/reload-plugins`", line)
        self.assertIn("/exit, then `ctxtree resume aaaa1111` to start fresh from its folded view", line)
        self.assertNotIn("`claude --resume %s`" % s.id, line)
        self.assertIs(ctxtree.status_of(path, "auto")["resumes"], False)

    def test_a_session_folded_before_the_mend_is_offered_one_and_once_mended_resumes(self):
        path = self.log("aaaa1111", fold="stale")
        said = ctxtree.card(ctxtree.Session(path), "auto")
        lines = said.splitlines()
        lead = next(i for i, line in enumerate(lines) if line.startswith("Going back instead"))
        self.assertIn("500k tokens", lines[lead])
        self.assertIn("a resume brings back its fold", lines[lead])
        self.assertEqual(lines[lead + 1].strip(), "ctxtree mend aaaa1111")
        self.assertLess(said.index("ctxtree resume"), said.index("ctxtree mend"))  # a fresh start is still first
        self.assertIn("wouldn't come back as it was, until `ctxtree mend aaaa1111` puts its log right)",
                      ctxtree.restart_line("aaaa1111", path))
        with open(path, "rb") as f:
            size = len(f.read())
        self.assertEqual(ctxtree.fold_mend(path)["left"], 0)  # what the card offered
        with open(path, "rb") as f:
            self.assertEqual(len(f.read()), size)
        s = ctxtree.Session(path)
        self.assertEqual((s.stale_links, ctxtree.stale_links(path), ctxtree.mend_fixes(path)), (0, 0, False))
        said = ctxtree.card(s, "auto")
        self.assertIn("  claude --resume aaaa1111", said)
        self.assertNotIn("mend", said)
        self.assertIn("/exit, then `claude --resume aaaa1111`)", ctxtree.restart_line("aaaa1111", path))

    def test_a_session_the_mend_cant_put_right_is_offered_only_a_fresh_start(self):
        path = self.log("eeee5555", fold="stale")
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]
        cut = next(i for i, e in enumerate(rows) if e.get("subtype") == "compact_boundary")
        del rows[cut + 1]  # the kept call: the kept result's stale link has no row after the fold to point at
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(e) + "\n" for e in rows))
        self.assertEqual(ctxtree.stale_links(path), 1)
        self.assertIs(ctxtree.mend_fixes(path), False)
        said = ctxtree.card(ctxtree.Session(path), "auto")
        self.assertIn("a resume of it wouldn't come back as it was", said)
        self.assertNotIn("mend", said)
        line = ctxtree.restart_line("eeee5555", path)
        self.assertIn("(a `claude --resume` of it wouldn't come back as it was)", line)
        self.assertNotIn("mend", line)

    def test_a_session_folded_cleanly_or_never_is_told_to_resume_as_before(self):
        for sid, fold in (("bbbb2222", "clean"), ("cccc3333", None)):
            path = self.log(sid, fold=fold)
            s = ctxtree.Session(path)
            self.assertEqual((s.stale_links, ctxtree.stale_links(path)), (0, 0), fold)
            said = ctxtree.card(s, "auto")
            self.assertIn("Cheaper now: go straight back while its cache is warm", said)
            self.assertIn("  claude --resume %s" % sid, said)
            self.assertNotIn("wouldn't come back", said)
            self.assertIn("/exit, then `claude --resume %s`)" % sid, ctxtree.restart_line(sid, path))
            self.assertIs(ctxtree.status_of(path, "auto")["resumes"], True)

    def test_the_read_from_the_end_counts_as_the_whole_read_wherever_its_chunks_are_cut(self):
        # a chunk's edge in the compaction's row: at its start, inside it, inside its mark, at its end; and a row
        # after it that quotes the mark in its words is not one
        with open(self.log("dddd4444", fold="stale", filler=2000), "rb") as f:
            data = f.read()
        mark = data.index(b'"compact_boundary"')
        start = data.rindex(b"\n", 0, mark) + 1
        size, mark = data.index(b"\n", mark) + 1 - start, mark - start
        for cut in (0, 1, mark + 3, size // 2, size - 1):
            path = self.log("dddd4444", fold="stale", filler=2000 + start + cut + (1 << 20) - len(data))
            self.assertEqual(os.path.getsize(path) - (1 << 20), start + cut)
            self.assertEqual((ctxtree.stale_links(path), ctxtree.Session(path).stale_links), (1, 1), cut)
            with open(path, "rb") as f:
                self.assertEqual(ctxtree.last_compaction_at(f), start)


class ForPeople(unittest.TestCase):
    """The defaults a person gets without choosing anything"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def session(self, minutes_ago, window=500000):
        t = time.time() - minutes_ago * 60
        reply = says("m1", "Done: the badge now counts agents that need you.", 0)
        reply["timestamp"] = iso(t)
        reply["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": window,
                                                                "cache_creation_input_tokens": 0})
        entries = [dict(human("yes", 0), timestamp=iso(t - 120)),
                   dict(human("make the dock badge count the agents that need you", 0), timestamp=iso(t - 60)),
                   reply, dict(human("ok", 0), timestamp=iso(t - 1))]
        return write_session(os.path.join(self.dir.name, "aaaabbbb-%d.jsonl" % minutes_ago), entries)

    def test_the_card_says_where_you_left_off_and_what_each_way_back_costs(self):
        from unittest import mock
        mock.patch.object(ctxtree, "YOU", "ctxtree").start()  # as when it's installed; else the hints give its full path
        self.addCleanup(mock.patch.stopall)
        cooled = ctxtree.card(self.session(180), "auto")
        self.assertIn('The task: "make the dock badge count the agents that need you"', cooled)
        self.assertIn('Last you said: "ok"', cooled)
        lines = cooled.splitlines()
        lead = next(i for i, line in enumerate(lines) if line.startswith("Cheaper now"))
        self.assertIn("start fresh from the folded view", lines[lead])
        self.assertEqual(lines[lead + 1].strip(), "ctxtree resume")
        self.assertIn("Going back instead reopens its whole window cold: 500k tokens, about $4.00", cooled)
        warm = ctxtree.card(self.session(10), "auto")
        self.assertIn("Cheaper now: go straight back while its cache is warm, about 50 more minutes: about $0.10", warm)
        self.assertIn("claude --resume aaaabbbb", warm)
        self.assertNotIn("cooled", warm)

    def test_auto_holds_the_current_task_and_stays_in_its_range(self):
        entries = []
        for i in range(10):  # one long task: a turn every 5 minutes, so one episode
            entries += [human("part %d of the task" % i, i * 5), says("m%d" % i, ("detail %d " % i) * 300, i * 5 + 1)]
        s = write_session(os.path.join(self.dir.name, "cccc.jsonl"), entries)
        tokens = ctxtree.budget("auto", s)
        self.assertTrue(8000 <= tokens <= 24000, tokens)
        text, n, cut, _ = ctxtree.prime(s, tokens)
        self.assertEqual((n, cut), (10, False))
        self.assertEqual(ctxtree.budget("auto"), 8000)

    def test_the_default_session_is_the_newest_in_this_folder(self):
        from unittest import mock
        folder = os.path.join(self.dir.name, "projects", ctxtree.folder_key(WORK_APP))
        os.makedirs(folder)
        old, new, tiny = (os.path.join(folder, n + ".jsonl") for n in ("old", "new", "tiny"))
        for path, size, t in ((old, 5000, 100), (new, 5000, 200), (tiny, 10, 300)):
            with open(path, "w") as f:
                f.write("x" * size)
            os.utime(path, (t, t))
        self.assertEqual(ctxtree.folder_key("/home/me/work.app"), "-home-me-work-app")
        self.assertEqual(ctxtree.folder_key(r"C:\Users\me\code\api"), "C--Users-me-code-api")  # Windows
        with mock.patch.object(ctxtree, "ROOT", os.path.join(self.dir.name, "projects")):
            self.assertEqual(ctxtree.newest_here(WORK_APP), new)
            with self.assertRaises(SystemExit):
                ctxtree.newest_here("/nowhere")

    def test_resume_writes_a_private_opening_and_starts_claude_there(self):
        from unittest import mock
        import contextlib, io, stat
        s = self.session(180)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.dir.name}), contextlib.redirect_stdout(out):
            ctxtree.resume(s, 8000, dry=True)
        opening = os.path.join(self.dir.name, "ctxtree", "opening-%s.md" % s.id[:8])
        if os.name == "posix":  # Windows has no such modes; its user folders are private by their own rules
            self.assertEqual(stat.S_IMODE(os.stat(opening).st_mode), 0o600)
        with open(opening) as f:
            self.assertIn("## Map", f.read())
        self.assertIn("claude", out.getvalue())
        self.assertIn(opening, out.getvalue())

    def test_a_map_line_names_the_task_not_a_reply(self):
        s = self.session(180)
        self.assertIn('"make the dock badge count the agents that need you"', ctxtree.episode_line(1, s.turns))
        self.assertEqual(ctxtree.ago(30), "just now")
        self.assertEqual(ctxtree.ago(3 * 3600), "3 hours ago")


if __name__ == "__main__":
    unittest.main()


class Graceful(unittest.TestCase):
    """The parts that run on their own: status for deskblock, the plugin's hook, runwatch's live sessions"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.dir.name, "projects")
        self.folder = os.path.join(self.root, ctxtree.folder_key(APP))
        os.makedirs(self.folder)
        self.patches = [mock.patch.object(ctxtree, "ROOT", self.root),
                        mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.dir.name, "CTXTREE_LEVEL": "",
                                                     "XDG_CONFIG_HOME": self.dir.name, "CLAUDE_CODE_SESSION_ID": ""})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.dir.cleanup()

    def session(self, sid, minutes_ago, window=500000, said="make the dock badge count the agents that need you"):
        t = time.time() - minutes_ago * 60
        reply = says("m-" + sid, "Done.", 0)
        reply["timestamp"] = iso(t)
        reply["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": window,
                                                                "cache_creation_input_tokens": 0})
        entries = [dict(human(said, 0), timestamp=iso(t - 60), cwd=APP), reply]
        entries.insert(1, dict(says("m-pad-" + sid, "padding " * 400, 0), timestamp=iso(t - 30)))  # over 2 KB
        path = os.path.join(self.folder, sid + ".jsonl")
        write_session(path, entries)
        os.utime(path, (t, t))
        return path

    def test_tail_reads_the_end_of_a_log_for_warm_or_cooled(self):
        path = self.session("s1", 90)
        i = ctxtree.tail(path)
        self.assertEqual((i["window"], i["model"], i["cwd"]), (500000, "claude-opus-5-5", APP))
        self.assertIn("dock badge", i["said"])
        self.assertAlmostEqual(i["last"], time.time() - 90 * 60, delta=5)
        self.assertEqual(ctxtree.tail(path, size=100)["model"], None)  # a cut that holds no whole reply: nothing made up

    def test_status_prices_each_way_back_and_remembers_the_opening(self):
        cooled = ctxtree.status_of(self.session("s1", 90), "auto")
        self.assertEqual((cooled["warm_usd"], cooled["cold_usd"]), (0.1, 4.0))
        self.assertGreater(cooled["fresh_tokens"], ctxtree.START)
        self.assertTrue(os.path.exists(ctxtree.cache_file()))
        warm = ctxtree.status_of(self.session("s2", 10), "auto")
        self.assertIsNone(warm["fresh_tokens"])  # warm: going back is the cheaper way, no need to price a fresh start

    def test_the_hook_speaks_only_when_it_helps(self):
        cooled = self.session("old1", 180)
        note = ctxtree.hook({"source": "startup", "cwd": APP, "session_id": "new1"})
        context = note["hookSpecificOutput"]["additionalContext"]
        self.assertIn("old1", context)
        self.assertIn("search --here", context)
        self.assertIn("dock badge", context)
        self.assertIsNone(ctxtree.hook({"source": "startup", "cwd": APP, "session_id": "old1"}))
        self.session("small", 120, window=30000)  # the newest is small: nothing worth a note
        self.assertIsNone(ctxtree.hook({"source": "startup", "cwd": APP, "session_id": "new1"}))
        said = ctxtree.hook({"source": "resume", "transcript_path": cooled, "context_tokens": 500000,
                             "prompt_cache_likely_expired": True, "estimated_cache_write_usd": 4.0})
        self.assertIn("This session is cold: 500k tokens, about $4.00 to reopen.", said["systemMessage"])
        self.assertIn("resume old1", said["systemMessage"])
        self.assertIsNone(ctxtree.hook({"source": "resume", "transcript_path": cooled, "context_tokens": 500000,
                                        "prompt_cache_likely_expired": False}))
        self.assertIsNone(ctxtree.hook({"source": "compact"}))

    def test_after_a_compaction_claude_hears_every_turn_still_opens(self):
        note = ctxtree.hook({"source": "compact", "session_id": "abcdef1234", "cwd": APP})
        text = note["hookSpecificOutput"]["additionalContext"]
        self.assertIn("search abcdef12 '<regex>'", text)
        self.assertIn("open abcdef12 <node>", text)

    def test_after_clear_a_big_session_leaves_its_map_and_a_small_one_a_pointer(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.dir.name}), \
                mock.patch.object(ctxtree.os, "getcwd", return_value=APP):
            self.session("big1", 1)
            out = ctxtree.hook({"source": "clear", "session_id": "new1", "cwd": APP})
            note = out["hookSpecificOutput"]["additionalContext"]
            path = re.search(r"read (\S+opening-big1\.md) first", note).group(1)
            self.assertTrue(os.path.exists(path))
            if os.name == "posix":
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertIn("dock badge", note)
            self.assertIn("ready", out["systemMessage"])
            self.session("big1", 1, window=20000)
            small = ctxtree.hook({"source": "clear", "session_id": "new1", "cwd": APP})
            self.assertNotIn("systemMessage", small)                   # no map made, and no line to the user:
            self.assertNotIn("opening-big1", json.dumps(small))
            self.assertIn("show big1`", small["hookSpecificOutput"]["additionalContext"])  # where it is, for Claude
            self.session("big1", 30)  # cleared long ago: not this /clear
            idle = ctxtree.hook({"source": "clear", "session_id": "new1", "cwd": APP})
            self.assertNotIn("systemMessage", idle)
            self.assertNotIn("opening-big1", json.dumps(idle))
            self.assertIn("could not say which session it cleared", idle["hookSpecificOutput"]["additionalContext"])

    def test_after_clear_a_big_session_that_sat_for_hours_leaves_its_map_when_its_process_says_it_was_cleared(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.dir.name, "CLAUDE_PID": "4242"}), \
                mock.patch.object(ctxtree.os, "getcwd", return_value=APP):
            big = self.session("big2", 180)   # three hours since its last reply
            self.session("busy3", 1, said="rename the settings pane")  # another terminal's, written a minute ago
            ctxtree.hook({"hook_event_name": "Stop", "session_id": "big2", "transcript_path": big, "cwd": APP})
            out = ctxtree.hook({"hook_event_name": "SessionStart", "source": "clear", "session_id": "new2", "cwd": APP,
                                "transcript_path": os.path.join(self.folder, "new2.jsonl")})
            note = out["hookSpecificOutput"]["additionalContext"]
            self.assertIn("session big2", note)        # the one this Claude Code ran, not the newest in the folder
            self.assertIn("dock badge", note)
            self.assertNotIn("settings pane", note)

    def test_the_hook_command_never_fails_a_session(self):
        from unittest import mock
        import contextlib, io
        for stdin in ("not json", '{"source": "startup", "cwd": "/nowhere"}', ""):
            out = io.StringIO()
            with mock.patch("sys.stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out):
                self.assertEqual(ctxtree.main(["hook"]), 0)
            self.assertEqual(out.getvalue(), "")

    def test_inside_a_session_this_folder_means_the_others(self):
        from unittest import mock
        self.session("aaa111", 30)
        self.session("bbb222", 5)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "bbb222"}):
            self.assertEqual(os.path.basename(ctxtree.newest_here(APP)), "aaa111.jsonl")
        self.assertEqual(os.path.basename(ctxtree.newest_here(APP)), "bbb222.jsonl")

    def test_without_runwatch_nothing_is_live_and_the_card_still_works(self):
        from unittest import mock
        with mock.patch.object(ctxtree.shutil, "which", return_value=None), \
                mock.patch.object(ctxtree.os.path, "expanduser", return_value="/no/such/runwatch"):
            self.assertEqual(ctxtree.live(), {})
        s = ctxtree.Session(self.session("s1", 90))
        row = {"state": "needs-input", "reach": {"kind": "tmux", "target": "app:1.1"}}
        card = ctxtree.card(s, "auto", {"s1": row})
        self.assertIn("It's still open in tmux session app, waiting for you.", card)
        self.assertNotIn("still open", ctxtree.card(s, "auto", {}))

    def test_a_fresh_start_is_measured_from_the_folders_own_sessions(self):
        self.session("a1", 50, window=40000)
        self.session("a2", 40, window=44000)
        self.assertEqual(ctxtree.start_tokens(self.folder), ctxtree.START)  # two are too few to go by
        self.session("a3", 30, window=42000)
        self.session("resumed", 20, window=500000)  # a resumed session starts big: not a fresh start
        self.assertEqual(ctxtree.start_tokens(self.folder), 42000)

    def test_one_huge_turn_in_the_middle_doesnt_leave_the_level_empty(self):
        from unittest import mock
        path = os.path.join(self.folder, "huge.jsonl")
        write_session(path, [human("first, small", 0), says("m1", "ok", 1),
                             human("then a long run", 10), says("m2", "z" * 60000, 11),
                             human("last, small", 20), says("m3", "done", 21)])
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": ""}):
            text, n, cut, _ = ctxtree.fold(ctxtree.Session(path), 8000)
        self.assertTrue(cut)
        self.assertEqual(n, 2)  # the last turn whole, the huge one cut to fit
        self.assertIn("characters left out here: open t2 for all of it", text)
        self.assertGreater(len(text), 8000 * ctxtree.CHARS * 0.8)  # the room is used, not left empty

    def test_status_and_level_work_with_no_session_given(self):
        from unittest import mock
        import contextlib, io
        self.session("s1", 90)
        out = io.StringIO()
        with mock.patch.object(ctxtree.os, "getcwd", return_value=APP), contextlib.redirect_stdout(out):
            ctxtree.main(["status", "--json"])
            ctxtree.main(["level"])
        rows = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(rows[0]["session"], "s1")
        self.assertIn("[auto]", out.getvalue())


class Npx(unittest.TestCase):
    def test_under_npx_people_are_told_npx_and_agents_get_the_full_path(self):
        import importlib, shutil
        from unittest import mock
        plain_environment(self)
        try:
            with mock.patch.dict(os.environ, {"npm_lifecycle_event": "npx"}), \
                    mock.patch.object(shutil, "which", return_value="/cache/_npx/1/node_modules/.bin/ctxtree"):
                importlib.reload(ctxtree)
                self.assertEqual(ctxtree.YOU, "npx ctxtree")
                self.assertTrue(ctxtree.ME.startswith(("python3 ", "python ")) and "ctxtree.py" in ctxtree.ME)
        finally:
            importlib.reload(ctxtree)
        self.assertEqual(ctxtree.YOU, ctxtree.ME)


class Plugin(unittest.TestCase):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    @unittest.skipUnless(os.name == "posix", "the plugin's launcher is a sh script")
    def test_the_plugin_runs_this_same_file(self):
        import subprocess
        link = os.path.join(self.ROOT, "plugin", "ctxtree.py")
        self.assertEqual(os.path.realpath(link), os.path.realpath(os.path.join(self.ROOT, "ctxtree.py")))
        out = subprocess.run([os.path.join(self.ROOT, "plugin", "bin", "ctxtree"), "--version"],
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, "ctxtree " + ctxtree.__version__)

    def test_every_version_number_agrees(self):
        import re
        def r(*p):
            with open(os.path.join(self.ROOT, *p)) as f:
                return f.read()
        found = {"package.json": json.loads(r("package.json"))["version"],
                 "pyproject.toml": re.search(r'^version = "([^"]+)"', r("pyproject.toml"), re.M).group(1),
                 "plugin.json": json.loads(r("plugin", ".claude-plugin", "plugin.json"))["version"],
                 "marketplace.json": json.loads(r(".claude-plugin", "marketplace.json"))["plugins"][0]["version"]}
        self.assertEqual(found, {k: ctxtree.__version__ for k in found})

    def test_under_the_plugin_claude_gets_ctxtree_and_people_the_full_path(self):
        import importlib, shutil
        from unittest import mock
        plain_environment(self)
        try:
            with mock.patch.dict(os.environ, {"CTXTREE_PLUGIN_BIN": "/cache/ctxtree/bin"}), \
                    mock.patch.object(shutil, "which", return_value=None):
                importlib.reload(ctxtree)
                self.assertEqual(ctxtree.ME, "ctxtree")
                self.assertEqual(ctxtree.YOU, ctxtree.FULL)
        finally:
            importlib.reload(ctxtree)

    def test_the_card_with_no_sessions_says_so_and_succeeds(self):
        import contextlib, io, tempfile
        from unittest import mock
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as root, mock.patch.object(ctxtree, "ROOT", root), \
                mock.patch.object(ctxtree.os, "getcwd", return_value="/nowhere"), contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main([]), 0)
        self.assertIn("No Claude Code sessions for this folder yet", out.getvalue())


class Shape(unittest.TestCase):
    """The commands as people meet them: the card for a named session, help, show --opening, level"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def run_main(self, argv):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ctxtree.main(argv)
        return code, out.getvalue()

    def test_a_named_session_card_names_it_in_its_commands(self):
        from unittest import mock
        mock.patch.object(ctxtree, "YOU", "ctxtree").start()
        self.addCleanup(mock.patch.stopall)
        s = write_session(os.path.join(self.dir.name, "abcdef12.jsonl"),
                          [human("make the dock badge count the agents that need you", 0), says("m1", "x" * 3000, 1)])
        s.window = 500000
        text = ctxtree.card(s, "auto", named=True)
        self.assertIn("ctxtree resume abcdef12", text)
        self.assertIn("ctxtree show abcdef12", text)

    def test_the_task_skips_stretches_of_background_notices(self):
        notice = human("<task-notification><summary>job done</summary></task-notification>", 200)
        notice["origin"] = {"kind": "task-notification"}
        s = write_session(os.path.join(self.dir.name, "bbbb.jsonl"),
                          [human("move the billing webhooks to the new queue", 0), says("m1", "ok " * 900, 1), notice])
        self.assertIn('The task: "move the billing webhooks to the new queue"', ctxtree.card(s, "auto"))

    def test_help_lists_commands_for_you_and_for_tools(self):
        code, out = self.run_main(["--help"])
        self.assertEqual(code, 0)
        self.assertLess(out.index("For you:"), out.index("For Claude and other tools:"))
        self.assertNotIn("positional arguments", out)


class Report(unittest.TestCase):
    def reply(self, mid, m, read, write, hour=True, model="claude-opus-5-5"):
        e = says(mid, "ok", m)
        e["message"].update(model=model, usage={"input_tokens": 0, "output_tokens": 100, "cache_read_input_tokens": read,
                                                "cache_creation_input_tokens": write,
                                                "cache_creation": {"ephemeral_1h_input_tokens": write if hour else 0}})
        return e

    def test_a_return_after_the_hour_is_a_lapse_and_a_warm_one_is_not(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "-home-me-app")
            os.makedirs(folder)
            entries = [dict(self.reply("a", 0, 0, 400000), cwd=APP),
                       self.reply("b", 30, 400000, 1000),             # 30 minutes later: warm, read back
                       self.reply("c", 150, 0, 401000),               # two hours later: re-cached, a lapse
                       {"type": "system", "subtype": "compact_boundary", "timestamp": ts(151)},
                       self.reply("d", 400, 0, 50000)]                # after a compaction: not counted
            with open(os.path.join(folder, "s1.jsonl"), "w") as f:
                f.write("\n".join(json.dumps(e) for e in entries) + "\n")
            now = datetime(2026, 11, 30, 10, tzinfo=timezone.utc).timestamp() + 401 * 60
            r = ctxtree.report(7, root=root, now=now)
        self.assertEqual(r["lapses"], 1)
        self.assertEqual(r["biggest"][0]["folder"], "app")
        self.assertAlmostEqual(r["lapse_usd"], 401000 * (8 - 0.2) / 1e6, places=4)
        self.assertIn("1 time, you went back to a cold session. Reopening it cost about $", ctxtree.say_report(r))

    def test_a_newer_models_price_is_its_own_and_never_an_older_ones(self):
        self.assertEqual(ctxtree.prices("claude-opus-5-6"), (4, 20, 0.20, 5, 8))
        self.assertEqual(ctxtree.prices("claude-sonnet-5-6"), (2, 10, 0.10, 2.5, 4))
        for name in ctxtree.PRICES:  # a dated name is the same model
            self.assertEqual(ctxtree.prices(name + "-20261201"), ctxtree.PRICES[name])
        # names that start with a listed one's, of models it doesn't know
        for name in ("claude-opus-5-9", "claude-sonnet-5-9", "claude-fable-5-2-1", "claude-opus-5-9-20270101",
                     "claude-opus-5-", "claude-opus", "", None):
            self.assertIsNone(ctxtree.prices(name), name)
            self.assertIsNone(ctxtree.READ.get(name), name)

    def test_replies_by_a_model_with_no_price_are_named_and_count_toward_no_sum(self):
        from datetime import datetime, timezone
        now = datetime(2026, 11, 30, 10, tzinfo=timezone.utc).timestamp() + 401 * 60

        def report(*rows):
            with tempfile.TemporaryDirectory() as root:
                folder = os.path.join(root, "-home-me-app")
                os.makedirs(folder)
                with open(os.path.join(folder, "s1.jsonl"), "w") as f:
                    f.write("\n".join(json.dumps(e) for e in rows) + "\n")
                return ctxtree.report(7, root=root, now=now)
        first = dict(self.reply("a", 0, 0, 400000), cwd=APP)
        new = [self.reply("b%d" % i, m, 400000, 1000, model="claude-opus-9") for i, m in enumerate((50, 100))]
        r = report(first, *new, self.reply("c", 150, 350000, 1000))
        self.assertEqual(r["unpriced"], {"claude-opus-9": 2})
        self.assertAlmostEqual(r["spend_usd"], report(first, self.reply("c", 150, 350000, 1000))["spend_usd"], places=6)
        self.assertEqual(r["lapses"], 0)  # the new model's replies kept the cache: 50 minutes since the last, not 150
        self.assertIn("\n  Not counted, as ctxtree has no list price for it: claude-opus-9 (2 replies).\n", ctxtree.say_report(r))
        r = report(*new[:1])
        self.assertEqual(r["spend_usd"], 0)
        self.assertEqual(ctxtree.say_report(r), "Nothing to price in the last 7 days. Not counted, as ctxtree has no "
                                                "list price for it: claude-opus-9 (1 reply).")
        # an error in a reply's place used nothing, so there is nothing to name
        failed = self.reply("e", 10, 0, 0, model="<synthetic>")
        failed["message"]["usage"]["output_tokens"] = 0
        r = report(first, failed)
        self.assertEqual(r["unpriced"], {})
        self.assertNotIn("Not counted", ctxtree.say_report(r))

    def test_it_counts_whether_agents_look_back(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "-home-me-app")
            os.makedirs(folder)
            resumed = [dict(human("Read /x/opening-abc.md first, all of it: it is a folded view of an earlier session "
                                  "in this folder (abc).", 0), cwd=APP),
                       self.reply("a", 1, 0, 40000),
                       use("b", "u1", "Bash", {"command": "ctxtree search 'tray'"}, 2),
                       {"type": "system", "subtype": "compact_boundary", "timestamp": ts(3)},
                       use("c", "u2", "Bash", {"command": "cd /repo && ctxtree open abc t1 | head"}, 4),
                       use("d", "u3", "mcp__ctxtree__show", {"session": "abc"}, 5),
                       use("e", "u4", "Bash", {"command": "git commit -m \"ctxtree open gives exact text\""}, 6),
                       # a tool's output that quotes the opening's words is not an opening
                       result("u4", "it is a folded view of an earlier session", 7)]
            fresh = [dict(human("fix the tray icon", 0), cwd=APP), self.reply("f", 1, 0, 40000),
                     result("x", "Read /x/opening-def.md: it is a folded view of an earlier session", 2),
                     use("g", "u5", "Bash", {"command": "grep -n 'ctxtree search' README.md"}, 3)]
            # looked back only before its compaction: compacted, but not looked back after it
            before = [dict(human("go on", 0), cwd=APP), use("h", "u6", "Bash", {"command": "ctxtree show"}, 1),
                      {"type": "system", "subtype": "compact_boundary", "timestamp": ts(2)}, self.reply("i", 3, 0, 9000)]
            for name, rows in (("s1.jsonl", resumed), ("s2.jsonl", fresh), ("s3.jsonl", before)):
                with open(os.path.join(folder, name), "w") as f:
                    f.write("\n".join(json.dumps(e) for e in rows) + "\n")
            now = datetime(2026, 11, 30, 10, tzinfo=timezone.utc).timestamp() + 60 * 60
            r = ctxtree.report(7, root=root, now=now)
        self.assertEqual(r["looking"], {"sessions": 3, "looked": 2, "lookups": 4, "by": {"search": 1, "open": 1, "show": 2},
                                        "from_opening": 1, "from_opening_looked": 1, "compacted": 2, "compacted_looked": 1})
        said = ctxtree.say_report(r)
        self.assertIn("Looking back: agents ran ctxtree search, open or show 4 times, in 2 of 3 sessions.", said)
        self.assertIn("Of 1 session that began from a ctxtree opening, 1 looked back. Of 2 compacted, 1 looked back "
                      "after the compaction.", said)

    def test_a_look_back_that_a_compaction_kept_and_wrote_again_is_counted_once(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "-home-me-app")
            os.makedirs(folder)
            looked = use("h", "u6", "Bash", {"command": "ctxtree show"}, 1)
            # the reply is kept through the compaction: the log holds it again after the boundary, with its old time
            rows = [dict(human("go on", 0), cwd=APP), looked,
                    {"type": "system", "subtype": "compact_boundary", "timestamp": ts(2)}, dict(looked, uuid="copy"),
                    self.reply("i", 3, 0, 9000)]
            with open(os.path.join(folder, "s1.jsonl"), "w") as f:
                f.write("\n".join(json.dumps(e) for e in rows) + "\n")
            now = datetime(2026, 11, 30, 10, tzinfo=timezone.utc).timestamp() + 60 * 60
            look = ctxtree.report(7, root=root, now=now)["looking"]
        self.assertEqual((look["lookups"], look["by"], look["compacted"], look["compacted_looked"]),
                         (1, {"search": 0, "open": 0, "show": 1}, 1, 0))

    def test_it_prices_the_size_carried_and_what_folding_would_have_cost(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "-home-me-app")
            os.makedirs(folder)
            entries = [dict(self.reply("a", 0, 0, 100000), cwd=APP),   # 100k: under the line, nothing carried
                       self.reply("b", 5, 100000, 200000),             # 300k, a third of it read: 100k above
                       self.reply("c", 10, 300000, 0)]                 # 300k, all read
            with open(os.path.join(folder, "s1.jsonl"), "w") as f:
                f.write("\n".join(json.dumps(e) for e in entries) + "\n")
            now = datetime(2026, 11, 30, 10, tzinfo=timezone.utc).timestamp() + 20 * 60
            r = ctxtree.report(7, root=root, now=now)
        c = r["carry"]
        self.assertEqual((c["over"], c["replies"], c["above"], c["median"]), (200000, 3, 2, 300000))
        # read again above the line: a third of 100k at b, all of 100k at c, at Opus 5.5's $0.20 a million
        self.assertAlmostEqual(c["usd"], (100000 / 3 + 100000) * 0.20 / 1e6, places=6)
        # folding in its place: the window grew 100k while above it, a fresh 50k start ($8 a million) for each 150k
        self.assertAlmostEqual(c["fold_usd"], 100000 / 150000 * 50000 * 8 / 1e6, places=6)
        self.assertNotIn("The size you carry", ctxtree.say_report(r))  # under a dollar: not worth a line
        r["carry"].update(usd=653.3, fold_usd=45.9, replies=11830, above=9569, median=440629)
        r["spend_usd"] = 2264.0
        said = ctxtree.say_report(r)
        self.assertIn("Half of yours carried more than 440k tokens, and 81% more than 200k.", said)
        self.assertIn("Reading the part above 200k again cost about $653: 29% of the total. Folding each session at 200k",
                      said)
        self.assertIn("would have cost about $46 in fresh starts in its place.", said)
        from unittest import mock
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": home}):
            for name in ("CTXTREE_COMPACT", "CTXTREE_FOLD_AT"):
                os.environ.pop(name, None)
            self.assertIn("A session can fold by itself at that size, with no /clear: `%s compact fold --at 200k`."
                          % ctxtree.YOU, ctxtree.say_report(r))
            os.environ.update(CTXTREE_COMPACT="fold", CTXTREE_FOLD_AT="300k")
            self.assertIn("compact fold --at 200k` (it is on, at 300k).", ctxtree.say_report(r))

    def test_it_says_nothing_of_the_fill(self):
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "-home-me-app")
            os.makedirs(folder)
            write_session(os.path.join(folder, "s1.jsonl"), [dict(self.reply("a", 0, 0, 400000), cwd=APP)])
            with open(os.path.join(ctxtree.state_dir(), "fill.log"), "w") as f:  # left by a version before 0.3.0
                f.write(json.dumps({"t": 1796083200, "session": "s1", "excerpts": 5, "chars": 5130}) + "\n")
            r = ctxtree.report(7, root=root, now=1796083200 + 60)
        self.assertNotIn("fill", r)
        self.assertNotIn("fill", ctxtree.say_report(r).lower())


class Standing(unittest.TestCase):
    """What is put back after a compaction: the user's latest words, Claude's words they answer, pins, files edited"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        state = mock.patch.dict(os.environ, {"XDG_STATE_HOME": os.path.join(self.dir.name, "state")})
        state.start()
        self.addCleanup(state.stop)
        self.work = os.path.join(self.dir.name, "work")
        os.makedirs(self.work)
        self.kept = os.path.join(self.work, "kept.py")
        self.later = os.path.join(self.work, "later.py")
        for p in (self.kept, self.later):
            with open(p, "w") as f:
                f.write("x = 1\n")
        old = time.time() - 7200  # both files were written two hours ago, in the session below
        for p in (self.kept, self.later):
            os.utime(p, (old, old))
        os.utime(self.later, None)  # and one was changed again just now, after the session's edit
        gone = os.path.join(self.work, "gone.py")
        edit = lambda mid, uid, path, m: use(mid, uid, "Edit", {"file_path": path, "old_string": "a", "new_string": "b"}, m)
        rows = [dict(human("build the standing block for ctxtree, capped, put back after compaction", 0), cwd=self.work),
                says("m1", "Starting on it.", 1), edit("m1", "u1", self.kept, 1), result("u1", "ok", 1),
                edit("m1", "u2", self.later, 2), result("u2", "ok", 2), edit("m1", "u3", gone, 3), result("u3", "ok", 3),
                human("Base directory for this skill: /x/skills/release", 4), says("m2", "Loaded.", 4),
                human("pin the decision", 5), says("m3", "Two ways: a hook, or the opening. I'd do both.", 6),
                human("yes all", 7), says("m4", "Doing both.", 8)]
        for e in rows:  # the session ran two hours ago
            e["timestamp"] = iso(old + 60 * rows.index(e) / 10)
        self.path = os.path.join(self.dir.name, "abcdef12.jsonl")
        self.s = write_session(self.path, rows)
        self.rows = rows

    def test_it_carries_the_latest_words_what_they_answer_and_the_files_edited(self):
        block = ctxtree.standing(self.s)
        words = block.split("What Claude said")[0]
        self.assertLess(words.index("build the standing block"), words.index("pin the decision"))
        self.assertLess(words.index("pin the decision"), words.index("yes all"))
        self.assertNotIn("Base directory for this skill", block)  # a skill's body is not the user's words
        self.assertIn("What Claude said just before the user's newest words (t3):\n  Two ways: a hook, or the opening.", block)
        files = block.split("Files this session edited")[1]
        self.assertIn("  kept.py\n", files)
        self.assertIn("later.py: changed after this session last edited it", files)
        self.assertIn("gone.py: gone since", files)

    def test_it_carries_the_last_reply_when_the_session_went_on_past_the_newest_words(self):
        # the reply to the newest words is often the plan for what comes next ("build it in the new session")
        block = ctxtree.standing(self.s)
        self.assertIn("What Claude said last, after the user's newest words (t4):\n  Doing both.", block)
        self.assertLess(block.index("just before the user's newest words"), block.index("after the user's newest words"))
        cut = write_session(self.path, self.rows + [dict(human("and the tests", 9), timestamp=iso(time.time() - 60))])
        self.assertNotIn("What Claude said last", ctxtree.standing(cut))  # cleared mid-turn: no reply to carry yet

    def test_older_one_word_replies_give_way_to_longer_words(self):
        rows = [human("design the schema: now, decisions, rules, open leads, zones, verified facts", 0),
                says("m0", "Drafted.", 1)]
        for k, word in enumerate(["done", "go", "don", "ok", "yes", "go"]):
            rows += [human(word, 2 + 2 * k), says("m%d" % (k + 1), "Next step %d." % k, 3 + 2 * k)]
        s = write_session(self.path, rows)
        words = ctxtree.standing(s).split("What Claude said")[0]
        self.assertIn("design the schema", words)                        # older, but it says something
        self.assertEqual([line.split(": ", 1)[1] for line in words.splitlines()[1:] if line.strip()],
                         ["design the schema: now, decisions, rules, open leads, zones, verified facts",
                          "ok", "yes", "go"])                              # the newest three, however short

    def test_a_file_its_own_commands_changed_is_not_flagged_as_changed_after(self):
        old = time.time() - 7200
        pulled, merged, edited = (os.path.join(self.work, n) for n in ("pulled.py", "merged.py", "edited.py"))
        for p in (pulled, merged, edited):
            with open(p, "w") as f:
                f.write("x = 1\n")
        edit = lambda uid, path: use("m1", uid, "Edit", {"file_path": path, "old_string": "a", "new_string": "b"}, 0)
        rows = [(0, dict(human("edit all three", 0), cwd=self.work)),
                (6, edit("u1", pulled)), (6, result("u1", "ok", 0)), (6, edit("u2", merged)), (6, result("u2", "ok", 0)),
                (6, edit("u3", edited)), (6, result("u3", "ok", 0)),
                (60, human("pull main", 0)), (66, use("m2", "u4", "Bash", {"command": "git pull --ff-only"}, 0)),
                (120, result("u4", "Fast-forward", 0)), (121, says("m2", "Pulled.", 0)),
                (700, human("watch CI and merge", 0)),
                (706, use("m3", "u5", "Bash", {"command": "gh pr checks --watch && gh pr merge && git pull",
                                               "run_in_background": True}, 0)),
                (707, result("u5", "Command running in background with ID: b1", 0)), (708, says("m3", "Watching.", 0)),
                (1200, dict(human("<task-notification><tool-use-id>u5</tool-use-id><summary>merged</summary>"
                                  "</task-notification>", 0), origin={"kind": "task-notification"})),
                (1206, says("m4", "Merged.", 0))]
        for sec, e in rows:  # seconds into the session
            e["timestamp"] = iso(old + sec)
        s = write_session(self.path, [e for _, e in rows])
        os.utime(pulled, (old + 90, old + 90))     # rewritten by the pull, inside the turn that ran it
        os.utime(merged, (old + 1000, old + 1000))  # by the background merge: between turns, but while it ran
        os.utime(edited, (old + 300, old + 300))    # between turns, with nothing of its own running: someone else
        files = ctxtree.standing(s).split("Files this session edited")[1] + "\n"
        self.assertIn("  pulled.py\n", files)
        self.assertIn("  merged.py\n", files)
        self.assertIn("edited.py: changed after this session last edited it", files)

    def test_commands_still_running_in_the_background_are_named(self):
        launch = lambda mid, uid, what, m: use(mid, uid, "Bash", {"command": "sleep 600", "description": what,
                                                                 "run_in_background": True}, m)
        started = lambda uid, task, m: result(uid, "Command running in background with ID: %s. Output is being "
                                                   "written to: /tmp/x/%s.output" % (task, task), m)
        notice = dict(human("<task-notification><task-id>bdone1</task-id><tool-use-id>u1</tool-use-id>"
                            "<status>completed</status></task-notification>", 5), origin={"kind": "task-notification"})
        rows = [dict(human("watch three things", 0), cwd=self.work),
                launch("m1", "u1", "Wait for CI and merge", 1), started("u1", "bdone1", 1),
                launch("m1", "u2", "Watch the deploy", 1), started("u2", "bstop2", 1),
                launch("m1", "u3", "Grade the schema answers", 1), started("u3", "brun3", 1),
                use("m1", "u4", "TaskStop", {"task_id": "bstop2"}, 2), result("u4", "stopped", 2),
                launch("m1", "u5", "Build the site", 2), started("u5", "bmid5", 2),
                use("m1", "u6", "Bash", {"command": "grep -n bg239 log.jsonl"}, 3),
                result("u6", "637: {\"content\": \"Command running in background with ID: bquote. Output\"}", 3),
                # its notice landed mid-turn: a queued entry beside the turn, not a turn of its own
                {"type": "queue-operation", "operation": "enqueue", "timestamp": ts(4),
                 "content": "<task-notification><task-id>bmid5</task-id><tool-use-id>u5</tool-use-id></task-notification>"},
                says("m1", "Three running.", 4), notice, says("m2", "Merged.", 6)]
        s = write_session(self.path, rows)
        self.assertEqual([c.node for _, c in ctxtree.still_running(s)], ["t1.3"])  # not the quoted one, nor the built one
        block = ctxtree.standing(s)
        self.assertIn("Commands it started in the background that hadn't reported yet", block)
        self.assertIn("t1.3 (", block)
        self.assertIn("Grade the schema answers", block)
        self.assertNotIn("Wait for CI and merge", block)  # it reported
        self.assertNotIn("Watch the deploy", block)       # it was stopped
        self.assertNotIn("hadn't reported yet", ctxtree.prime(s, 8000)[0])  # a resume, long after: they're gone

    def test_a_pinned_node_rides_along_and_the_block_keeps_to_its_cap(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["pin", self.path, "t2"])
        self.assertIn("Pinned t2 in abcdef12", out.getvalue())
        self.assertEqual(ctxtree.load_pins("abcdef12"), ["t2"])
        self.assertIn("Pinned in this session", ctxtree.standing(self.s))
        self.assertIn("  t2: ", ctxtree.standing(self.s))
        self.assertLessEqual(len(ctxtree.standing(self.s, chars=300)), 300)
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["unpin", self.path, "t2"])
        self.assertEqual(ctxtree.load_pins("abcdef12"), [])
        with self.assertRaises(SystemExit):
            ctxtree.main(["pin", self.path, "t99"])  # no such node: nothing is pinned

    def test_it_is_put_back_after_a_compaction_and_the_opening_carries_pins_and_files(self):
        note = ctxtree.hook({"source": "compact", "session_id": "abcdef12", "transcript_path": self.path})
        text = note["hookSpecificOutput"]["additionalContext"]
        self.assertIn("search abcdef12 '<regex>'", text)  # the note it always gave is still there
        self.assertIn("What this session stands on, put back by ctxtree:", text)
        self.assertIn("yes all", text)
        opening = ctxtree.prime(self.s, 8000)[0]
        self.assertIn("later.py: changed after this session last edited it", opening)
        self.assertNotIn("The user's latest words", opening)  # its last turns already hold them


class Recall(unittest.TestCase):
    """The history a question points at, searched when it is asked for (`ctxtree recall`, the MCP tool) and never as a
    message is sent: ctxtree has no hook there, and adds nothing to a message"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(os.environ, {k: os.path.join(self.dir.name, k) for k in
                                           ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.root = os.path.join(self.dir.name, "projects")
        root = mock.patch.object(ctxtree, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        codex = mock.patch.object(ctxtree, "CODEX", os.path.join(self.dir.name, "no-codex"))  # never this machine's
        codex.start()
        self.addCleanup(codex.stop)
        watcher = mock.patch.object(ctxtree, "runwatch_exe", return_value=None)                # nor its runwatch
        watcher.start()
        self.addCleanup(watcher.stop)
        self.where = os.path.join(self.root, ctxtree.folder_key(os.path.abspath(APP)))
        os.makedirs(self.where)
        key = "sk-ant-" + "q1W2e3R4t5" * 4
        self.now = time.time()
        self.rows = [human("fix the loader", 0),
                     says("m1", "The E401 came from a stale token in .npmrc (%s); the loader now reads it fresh." % key, 1),
                     use("m1", "u1", "Bash", {"command": "pytest -q"}, 1), result("u1", "13 passed", 2),
                     {"type": "system", "subtype": "compact_boundary", "timestamp": ts(3)},
                     human("now the tray icon", 4), says("m2", "On it. " + BIG, 5)]
        self.key = key
        self.path = os.path.join(self.where, "aaaa1111.jsonl")
        write_session(self.path, self.rows)
        write_session(os.path.join(self.where, "bbbb2222.jsonl"),
                      [human("point the domain", 0), says("m1", "Done: the CNAME for ctxtree.com points at cname.vercel-dns.com. "
                                                                  + BIG, 1)])

    def event(self, prompt):
        return {"hook_event_name": "UserPromptSubmit", "prompt": prompt, "transcript_path": self.path, "cwd": APP,
                "session_id": "aaaa1111"}

    def test_a_message_as_it_is_sent_is_never_read(self):
        from unittest import mock
        # a plugin older than 0.3.0, or a session that began under one, still calls as each message is sent
        ctxtree.config_set("fill", "on")                                   # as an install that had the fill on
        ctxtree.fold_for_clear(ctxtree.Session(self.path), APP, now=self.now)  # and a fold waiting, to speak of
        nothing = AssertionError("looked something up for a message")
        with mock.patch.dict(os.environ, {"CTXTREE_FILL": "on"}), mock.patch.object(ctxtree, "Session", side_effect=nothing), \
                mock.patch.object(ctxtree, "tail", side_effect=nothing), mock.patch.object(ctxtree, "fold_mark", side_effect=nothing), \
                mock.patch.object(ctxtree, "session_nodes", side_effect=nothing), mock.patch("builtins.open", side_effect=nothing):
            for prompt in ("what was behind the E401 before?", "remind me what the CNAME was set to?", "ok one more thing"):
                self.assertIsNone(ctxtree.hook(self.event(prompt), now=self.now + 60))
        self.assertFalse(os.path.exists(os.path.join(ctxtree.state_dir(), "fill.log")))
        with open(ctxtree.__file__, encoding="utf-8") as f:  # and nothing in ctxtree asks an event for its message
            self.assertNotIn("prompt", re.findall(r"event\.get\(\"(\w+)\"", f.read()))

    def test_the_fill_is_gone_and_the_command_says_so(self):
        for args, code in ((["fill"], 0), (["fill", "off"], 0), (["fill", "on"], 1), (["fill", "what did we decide?"], 1),
                           (["bench"], 1), (["bench", "--reach"], 1)):  # the bench measured the fill: gone with it
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctxtree.main(args), code)
            self.assertIn("The fill was taken out in ctxtree 0.3.0, and the bench that measured it: nothing is added to a "
                          "message", out.getvalue())
            self.assertIn('recall "<the question>"', out.getvalue())
        self.assertIsNone(ctxtree.config_get("fill"))                      # and it sets nothing
        for gone in ("fill_hook", "fill_on", "fill_sources", "fill_count", "bench", "FILL_CUE"):
            self.assertFalse(hasattr(ctxtree, gone), gone)

    def test_what_the_fill_left_on_a_machine_is_tidied_the_first_time_it_runs(self):
        old = ctxtree.recall_cache("aaaa1111", "fill")                      # where versions before 0.3.0 kept the index
        os.makedirs(os.path.dirname(old))
        with open(old, "w") as f:
            json.dump({"key": "size:1", "nodes": [["t1", "the E401 came from a stale token"]]}, f)
        log = os.path.join(ctxtree.state_dir(), "fill.log")
        with open(log, "w") as f:
            f.write(json.dumps({"t": 1, "session": "aaaa1111", "excerpts": 1, "chars": 9}) + "\n")
        ctxtree.config_set("level", "high")
        ctxtree.config_set("fill", "on", "ctxtree: fill = on adds the history a message points at to it, from what "
                                         "the agent can no longer see (the plugin's prompt hook).")
        ctxtree.config_set("nudge", "off")
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["folds"])                                        # any command at all
        self.assertFalse(os.path.exists(os.path.dirname(old)))             # the index is recall's, as it always also was
        self.assertTrue(os.path.exists(ctxtree.recall_cache("aaaa1111")))
        self.assertFalse(os.path.exists(log))
        with open(ctxtree.config_path(), encoding="utf-8") as f:
            self.assertNotIn("fill", f.read())                             # the setting and its note
        self.assertEqual((ctxtree.config_get("level"), ctxtree.config_get("nudge")), ("high", "off"))  # the others stay
        os.makedirs(os.path.dirname(old))                                  # an older ctxtree ran again beside this one
        with open(old, "w") as f:
            f.write("{}")
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["folds"])
        self.assertFalse(os.path.exists(os.path.dirname(old)))
        self.assertTrue(os.path.exists(ctxtree.recall_cache("aaaa1111")))   # recall's own is left as it is

    def test_show_names_the_thread_a_session_sits_in(self):
        cleared = os.path.join(self.where, "cccc3333.jsonl")
        handed = {"type": "attachment", "timestamp": ts(0), "attachment": {
            "type": "hook_additional_context", "hookEvent": "SessionStart", "content": [
                "This session continues session aaaa1111 (~/app), folded by ctxtree when the user cleared it."]}}
        write_session(cleared, [handed, human("carry on", 1), says("m1", "Back on the tray icon.", 2)])
        write_session(os.path.join(self.where, "dddd4444.jsonl"), [human(
            "Read /x/opening-cccc3333.md first, all of it: it is a folded view of an earlier session in this folder "
            "(cccc3333), whose work you are picking up.", 0), says("m1", "It left off at the tray icon.", 1)])
        self.assertEqual(ctxtree.chain(ctxtree.Session(cleared)), ["aaaa1111", "cccc3333", "dddd4444"])
        view = ctxtree.fold(ctxtree.Session(cleared), 2000)[0]
        self.assertIn("One thread across 3 sessions, oldest first: aaaa1111 > cccc3333 (this one) > dddd4444.", view)
        self.assertIn("aaaa1111 (this one) > cccc3333 > dddd4444", ctxtree.fold(ctxtree.Session(self.path), 2000)[0])
        alone = ctxtree.fold(ctxtree.Session(os.path.join(self.where, "bbbb2222.jsonl")), 2000)[0]
        self.assertNotIn("One thread", alone)  # a session no other carries on, and that carries on none

    def test_the_nodes_are_kept_between_calls(self):
        from unittest import mock
        first = ctxtree.session_nodes([self.path])
        with mock.patch.object(ctxtree, "Session", side_effect=AssertionError("parsed again")):
            again = ctxtree.session_nodes([self.path])
        self.assertEqual(first, again)
        if os.name == "posix":
            cached = ctxtree.recall_cache("aaaa1111")
            self.assertEqual(os.stat(cached).st_mode & 0o777, 0o600)

    def test_recall_finds_what_a_compaction_hid_and_what_an_earlier_session_did(self):
        text = ctxtree.recall(APP, "what was behind the E401 before?", now=self.now)
        self.assertIn("[aaaa1111 t1] ", text)                # this session's work from before its compaction
        self.assertIn("stale token", text)
        self.assertNotIn(self.key, text)                     # masked
        self.assertIn("[bbbb2222 t1] ", ctxtree.recall(APP, "remind me what the CNAME was set to?", now=self.now))
        self.assertIn("Nothing in this folder's sessions", ctxtree.recall(APP, "what does the weather look like?", now=self.now))

    def test_a_programs_run_is_not_history(self):
        e = dict(human("classify these panes: which is waiting? the CNAME one?", 0), cwd=APP, entrypoint="sdk-cli")
        write_session(os.path.join(self.where, "eeee5555.jsonl"), [e, says("m1", "CNAME waiting. " + BIG, 1)])
        self.assertNotIn("eeee5555", ctxtree.recall(APP, "which pane is waiting on the CNAME?", now=self.now))

    def test_a_setting_lives_beside_the_level_and_neither_wipes_the_other(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["compact", "fold"])
            ctxtree.main(["level", "high"])
        self.assertEqual((ctxtree.config_get("compact"), ctxtree.config_get("level")), ("fold", "high"))
        self.assertTrue(ctxtree.fold_compactions())
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["compact", "summary"])
        self.assertEqual((ctxtree.fold_compactions(), ctxtree.level_in_force()), (False, "high"))

    def test_a_word_counts_by_its_share_of_a_big_history_and_a_small_one_is_unchanged(self):
        from unittest import mock
        # every node says check and runs, one in 25 measurement, one in 40 token, never both: only the answer has all
        big = [("t%d" % k, "check the runs again " + ("measurement noted " if k % 25 == 0 else "") +
                ("token rotated " if k % 40 == 7 else "") + BIG[:200]) for k in range(12000)]
        big.append(("t12000", "the measurement settled on the classic token: fine-grained ones can't read check runs"))
        q = "what did the measurement decide about the token for check runs?"
        blocks, _ = ctxtree.recall_from(big, q)
        self.assertTrue(blocks and blocks[0].startswith("[t12000]"))  # in proportion, measurement and token tell
        with mock.patch.object(ctxtree, "RECALL_NODES", 10 ** 12):  # counted as before: every word weighs too little
            self.assertEqual(ctxtree.recall_from(big, q)[0], [])
        small = big[-1000:]
        with mock.patch.object(ctxtree, "RECALL_NODES", 10 ** 12):
            before = ctxtree.recall_from(small, q)
        self.assertEqual(ctxtree.recall_from(small, q), before)  # a history under 1,500 nodes is weighed as it was

    def test_the_words_it_points_with(self):
        self.assertEqual(ctxtree.recall_terms("Why was the plugin's MCP server limited to session ids?"),
                         ["MCP", "plugin", "server", "limited", "ids"])
        self.assertEqual(ctxtree.recall_terms("yes, go on, thanks"), [])
        self.assertIn("E401", ctxtree.recall_terms("what did the E401 from npm mean?"))


class Fold(unittest.TestCase):
    """A session folded before /clear comes over whole: inline what a hook can hold, the rest a read away"""

    def setUp(self):
        Recall.setUp(self)  # the same folder of sessions, settings and state

    def cleared(self, now=None):
        return ctxtree.hook({"source": "clear", "session_id": "new99999", "cwd": APP}, now=now or self.now + 60)

    def test_the_clear_after_a_fold_brings_the_session_over_and_uses_the_fold_once(self):
        s = ctxtree.Session(self.path)
        opening, block = ctxtree.fold_for_clear(s, APP, now=self.now)
        self.assertTrue(os.path.exists(opening))
        out = self.cleared()
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(text.startswith("This session continues session aaaa1111"))
        self.assertIn("The user's latest words, word for word, newest last:\n  t1 ", text)  # the standing block
        self.assertIn("now the tray icon", text)
        self.assertIn(opening, text)                     # the whole folded view, a read away
        self.assertNotIn(self.key, text)                 # masked
        self.assertLessEqual(len(text), ctxtree.FOLD_INLINE)
        self.assertIn("folded aaaa1111", out["systemMessage"])
        again = self.cleared()                           # one fold, one clear: the next clear is an ordinary one,
        self.assertNotIn("This session continues session", json.dumps(again))  # which only points at what is here
        self.assertNotIn("systemMessage", again)

    def test_turns_after_the_fold_come_over_too(self):
        s = ctxtree.Session(self.path)
        opening, _ = ctxtree.fold_for_clear(s, APP, now=self.now)
        write_session(self.path, self.rows + [human("will we lose anything by clearing?", 6),
                                              says("m3", "No. Build it in the new session: type /clear.", 7)])
        text = self.cleared()["hookSpecificOutput"]["additionalContext"]
        self.assertIn("What Claude said last, after the user's newest words (t3):\n  No. Build it in the new session", text)
        with open(opening, encoding="utf-8") as f:
            full = f.read()
        self.assertIn("Build it in the new session", full)  # the whole folded view, written again at the clear

    def test_the_sessions_own_note_comes_over_first_masked_and_capped(self):
        s = ctxtree.Session(self.path)
        note = "NOW: release 0.2.10 once the note is in.\nDECISIONS: no rules-drafted schema (t12: it added nothing). " \
               "The npm token is " + self.key
        ctxtree.fold_for_clear(s, APP, now=self.now, note=note)
        text = self.cleared()["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Its own note, written by Claude as it folded (now, decisions, rules, open):\nNOW: release 0.2.10", text)
        self.assertLess(text.index("NOW: release 0.2.10"), text.index("The user's latest words"))  # ahead of the rest
        self.assertNotIn(self.key, text)
        ctxtree.fold_for_clear(s, APP, now=self.now, note="word " * 5000)  # too long: cut, and the rest still fits
        text = self.cleared()["hookSpecificOutput"]["additionalContext"]
        self.assertIn("[... cut at %d characters" % ctxtree.FOLD_NOTE, text)
        self.assertIn("The user's latest words", text)
        self.assertLessEqual(len(text), ctxtree.FOLD_INLINE)

    def test_fold_takes_the_note_on_stdin(self):
        import contextlib, io
        from unittest import mock
        write_session(self.path, [dict(self.rows[0], cwd=APP)] + self.rows[1:])
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "aaaa1111"}), \
                mock.patch("sys.stdin", io.StringIO("NOW: carry on with the tray icon\n")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["fold", "--note", "-"])
        self.assertIn("NOW: carry on with the tray icon", out.getvalue())  # shown in what the new session starts with
        with open(ctxtree.fold_file(APP), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["note"], "NOW: carry on with the tray icon")

    def test_an_old_fold_or_one_for_this_very_session_is_not_used(self):
        s = ctxtree.Session(self.path)
        ctxtree.fold_for_clear(s, APP, now=self.now)
        late = self.cleared(now=self.now + (ctxtree.FOLD_HOURS + 1) * 3600)  # a clear that can't say which it cleared
        self.assertNotIn("This session continues session", json.dumps(late))  # not brought in whole
        self.assertIn("A FOLDED SESSION IS WAITING HERE: aaaa1111", late["systemMessage"])  # and not dropped: told of
        self.assertTrue(os.path.exists(ctxtree.fold_file(APP)))
        ctxtree.fold_for_clear(s, APP, now=self.now)
        own = ctxtree.hook({"source": "clear", "session_id": "aaaa1111", "cwd": APP}, now=self.now + 60)
        self.assertNotIn("This session continues session", json.dumps(own))
        self.assertNotIn("aaaa1111", json.dumps(own))    # nor is the session pointed at itself
        self.assertTrue(os.path.exists(ctxtree.fold_file(APP)))  # and its fold goes on waiting

    def clear_from(self, old, new="new99999", now=None):
        """A /clear of session `old`, as Claude Code starts the new log: derived-from names the session it cleared"""
        path = os.path.join(self.where, new + ".jsonl")
        write_session(path, [{"type": "derived-from", "v": 1, "sessionId": new,
                              "sessions": [{"type": "claude_code_session", "id": old, "via": "clear"}]}])
        return ctxtree.hook({"source": "clear", "session_id": new, "cwd": APP, "transcript_path": path}, now=now)

    def test_a_note_older_than_the_sessions_last_turns_says_so(self):
        s = ctxtree.Session(self.path)
        t2 = ctxtree.when({"timestamp": ts(4)})  # when its second turn began
        ctxtree.fold_for_clear(s, APP, now=t2 - 60, note="NOW: fix the loader.")  # folded before it: the session went on
        text = self.cleared(now=t2 + 600)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Its own note, written by Claude as it folded on %s (now, decisions, rules, open). 1 turn came "
                      "after it: where it differs from the note, it is newer.\nNOW: fix the loader." % ctxtree.stamp(t2 - 60),
                      text)
        self.assertIn("now the tray icon", text)  # and that turn's words come over, as ever
        ctxtree.fold_for_clear(s, APP, now=t2 + 300, note="NOW: fix the loader.")  # folded in its last turn: nothing newer
        text = self.cleared(now=t2 + 600)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Its own note, written by Claude as it folded (now, decisions, rules, open):\nNOW: fix the loader.", text)

    def test_a_fold_waits_overnight_for_its_own_clear_and_not_anothers(self):
        s = ctxtree.Session(self.path)
        ctxtree.fold_for_clear(s, APP, now=self.now)
        other = self.clear_from("bbbb2222", "new11111", now=self.now + 3600)  # another session cleared meanwhile
        self.assertNotIn("folded aaaa1111", (other or {}).get("systemMessage", ""))
        self.assertTrue(os.path.exists(ctxtree.fold_file(APP)))  # still waiting for its own
        out = self.clear_from("aaaa1111", now=self.now + 10 * 3600)  # the next morning, past the old two hours
        self.assertIn("folded aaaa1111", out["systemMessage"])
        self.assertTrue(out["hookSpecificOutput"]["additionalContext"].startswith("This session continues session aaaa1111"))
        self.assertFalse(os.path.exists(ctxtree.fold_file(APP)))  # used once
        ctxtree.fold_for_clear(s, APP, now=self.now)
        late = self.clear_from("aaaa1111", "new22222", now=self.now + (ctxtree.FOLD_DAYS + 1) * 86400)
        self.assertNotIn("folded aaaa1111", (late or {}).get("systemMessage", ""))  # a week on: forgotten

    def test_an_old_fold_comes_over_at_its_own_clear_though_the_new_log_is_not_written_yet(self):
        # Claude Code 2.1.340 runs the start hook of a /clear before the new session's log exists, so that log cannot
        # say which session was cleared. Its process can: it ran the folded session until now.
        from unittest import mock
        s = ctxtree.Session(self.path)
        ctxtree.fold_for_clear(s, APP, now=self.now, note="NOW: finish the tray icon.")
        new = os.path.join(self.where, "new44444.jsonl")  # named in the event, and not there yet
        clear = {"hook_event_name": "SessionStart", "source": "clear", "session_id": "new44444", "cwd": APP,
                 "transcript_path": new}
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
            self.assertIsNone(ctxtree.hook({"hook_event_name": "Stop", "transcript_path": self.path,
                                            "session_id": "aaaa1111", "cwd": APP}, now=self.now + 5))
            out = ctxtree.hook(clear, now=self.now + 30 * 3600)  # the next day, long past the two hours
        self.assertFalse(os.path.exists(new))
        self.assertIn("folded aaaa1111", out["systemMessage"])
        self.assertTrue(out["hookSpecificOutput"]["additionalContext"].startswith("This session continues session aaaa1111"))
        self.assertIn("NOW: finish the tray icon.", out["hookSpecificOutput"]["additionalContext"])
        self.assertFalse(os.path.exists(ctxtree.fold_file(APP)))  # used once

    def test_another_sessions_clear_leaves_a_fresh_fold_waiting_when_its_process_says_which_it_cleared(self):
        from unittest import mock
        ctxtree.fold_for_clear(ctxtree.Session(self.path), APP, now=self.now)
        other = os.path.join(self.where, "bbbb2222.jsonl")
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "5151"}):  # another terminal's Claude Code, in the same folder
            ctxtree.hook({"hook_event_name": "Stop", "transcript_path": other, "session_id": "bbbb2222", "cwd": APP},
                         now=self.now + 60)
            out = ctxtree.hook({"hook_event_name": "SessionStart", "source": "clear", "session_id": "new55555",
                                "cwd": APP, "transcript_path": os.path.join(self.where, "new55555.jsonl")},
                               now=self.now + 120)  # minutes after the fold: once it took it for its own
        self.assertNotIn("folded aaaa1111", (out or {}).get("systemMessage", ""))
        self.assertNotIn("continues session aaaa1111", json.dumps(out or {}))
        self.assertEqual([w["session"] for w in ctxtree.folds_waiting(now=self.now + 130)], ["aaaa1111"])

    def test_an_old_fold_is_not_dropped_by_a_clear_that_cannot_say_which_session_it_cleared(self):
        s = ctxtree.Session(self.path)
        ctxtree.fold_for_clear(s, APP, now=self.now, note="NOW: finish the tray icon.")
        new = os.path.join(self.where, "new66666.jsonl")
        clear = {"hook_event_name": "SessionStart", "source": "clear", "session_id": "new66666", "cwd": APP,
                 "transcript_path": new}
        out = ctxtree.hook(clear, now=self.now + 30 * 3600)  # no log yet and no process named: it cannot tell
        self.assertTrue(os.path.exists(ctxtree.fold_file(APP)))  # so the fold is kept, and the session told of it
        self.assertIn("aaaa1111", out["systemMessage"])
        self.assertIn("pick up the fold", out["systemMessage"])
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn(ctxtree.fold_mark(APP)["opening"], context)
        self.assertIn("NOW: finish the tray icon.", context)
        # the fresh session's first turn is written: its log now names the session it cleared, and the fold is spent
        write_session(new, [{"type": "derived-from", "v": 1, "sessionId": "new66666",
                             "sessions": [{"type": "claude_code_session", "id": "aaaa1111", "via": "clear"}]},
                            human("carry on", 2000), says("n1", "Done.", 2001)])
        ended = {"hook_event_name": "Stop", "transcript_path": new, "session_id": "new66666", "cwd": APP}
        self.assertIsNone(ctxtree.hook(ended, now=self.now + 31 * 3600))
        self.assertFalse(os.path.exists(ctxtree.fold_file(APP)))
        self.assertEqual(ctxtree.folds_waiting(now=self.now + 31 * 3600), [])

    def test_a_fold_not_picked_up_says_so_in_its_session_and_in_a_new_one(self):
        at = lambda m: ctxtree.when({"timestamp": ts(m)})  # the rows' own clock: the fold comes after the last of them
        s, folded = ctxtree.Session(self.path), at(6)
        ctxtree.fold_for_clear(s, APP, now=folded, note="NOW: finish the tray icon.\nOPEN: none")
        ended = {"hook_event_name": "Stop", "transcript_path": self.path, "session_id": "aaaa1111", "cwd": APP}
        self.assertIsNone(ctxtree.hook(ended, now=folded + 5))  # the turn that folded it ends: nothing typed since
        write_session(self.path, self.rows + [dict(human("<command-name>/compact</command-name>", 7))])
        self.assertIsNone(ctxtree.hook(ended, now=at(7) + 5))   # nor is a command a message typed
        rows = self.rows + [human("ok one more thing", 8), says("m3", "Done.", 9)]
        write_session(self.path, rows)
        self.assertIsNone(ctxtree.hook(dict(ended, session_id="bbbb2222"), now=at(9) + 1))  # another session's turn
        said = ctxtree.hook(ended, now=at(9) + 1)["systemMessage"]  # typed in place of /clear: said as that turn ends
        self.assertIn("THIS SESSION IS FOLDED AND WAITING", said)
        self.assertIn("Type /clear to carry it over", said)
        rows += [human("and another", 10), says("m4", "Done.", 11)]
        write_session(self.path, rows)
        self.assertIsNone(ctxtree.hook(ended, now=at(11) + 1))  # not at every turn's end
        self.assertIsNone(ctxtree.hook(ended, now=at(12)))      # nor twice for one message
        away = 12 + ctxtree.FOLD_AGAIN // 60 + 60
        rows += [human("back again", away), says("m5", "Done.", away + 1)]
        write_session(self.path, rows)
        later = ctxtree.hook(ended, now=at(away + 1) + 1)       # back after time away
        self.assertIn("FOLDED AND WAITING", later["systemMessage"])
        resumed = ctxtree.hook({"hook_event_name": "SessionStart", "source": "resume", "transcript_path": self.path,
                                "session_id": "aaaa1111", "cwd": APP}, now=at(away + 5))
        self.assertIn("THIS SESSION IS FOLDED AND WAITING", resumed["systemMessage"])  # and when it is resumed
        self.now = folded
        start = ctxtree.hook({"hook_event_name": "SessionStart", "source": "startup", "session_id": "new33333",
                              "cwd": APP}, now=self.now + 9 * 3600)  # the next morning, a new terminal
        self.assertIn("A FOLDED SESSION IS WAITING HERE: aaaa1111", start["systemMessage"])
        context = start["hookSpecificOutput"]["additionalContext"]
        self.assertIn("pick up the fold", context)
        self.assertIn(ctxtree.fold_mark(APP)["opening"], context)  # where the fold is, for Claude to read
        self.assertIn("NOW: finish the tray icon.", context)
        again = ctxtree.hook({"hook_event_name": "SessionStart", "source": "startup", "session_id": "new33333",
                              "cwd": APP}, now=self.now + 9 * 3600 + 60)
        self.assertNotIn("A FOLDED SESSION IS WAITING", (again or {}).get("systemMessage", ""))  # once a session

    def test_a_fold_stops_waiting_once_its_session_folds_in_place(self):
        from unittest import mock
        at = lambda m: ctxtree.when({"timestamp": ts(m)})  # the rows' own clock
        s, me = ctxtree.Session(self.path), {"transcript_path": self.path, "session_id": "aaaa1111", "cwd": APP}
        ended, resumed = dict(me, hook_event_name="Stop"), dict(me, hook_event_name="SessionStart", source="resume")
        ctxtree.fold_for_clear(s, APP, now=at(6), note="NOW: finish the tray icon.")
        with mock.patch.dict(os.environ, {"CTXTREE_COMPACT": "fold"}):  # it went on, and a compaction folded it in place
            folded = ctxtree.hook(dict(me, hook_event_name="session.compact", trigger="auto", handles=[]), now=at(7))
        self.assertTrue(folded["text"].startswith(ctxtree.FOLDED))
        rows = self.rows + [human("ok one more thing", 8), says("m3", "Done.", 9)]
        write_session(self.path, rows)
        # it runs from its own fold now: the big window the fold was made to leave behind is gone, so nothing is said
        self.assertIsNone(ctxtree.hook(ended, now=at(9) + 1))
        self.assertNotIn("FOLDED AND WAITING", (ctxtree.hook(resumed, now=at(9) + 5) or {}).get("systemMessage", ""))
        start = ctxtree.hook({"hook_event_name": "SessionStart", "source": "startup", "session_id": "new33333",
                              "cwd": APP}, now=at(9) + 5)  # nor in a new session in the folder
        self.assertNotIn("FOLDED SESSION IS WAITING", (start or {}).get("systemMessage", ""))
        self.assertEqual(ctxtree.folds_waiting(now=at(9) + 5), [])  # nor is it listed for other tools as waiting
        self.assertIsNone(ctxtree.status_of(self.path, "auto", now=at(9) + 5)["fold"])
        self.assertTrue(os.path.exists(ctxtree.fold_file(APP)))  # kept all the same: a /clear there still uses it
        out = self.clear_from("aaaa1111", now=at(9) + 60)
        self.assertIn("folded aaaa1111", out["systemMessage"])
        self.assertIn("NOW: finish the tray icon.", out["hookSpecificOutput"]["additionalContext"])

    def test_a_fold_made_after_a_fold_in_place_waits(self):
        at = lambda m: ctxtree.when({"timestamp": ts(m)})
        ctxtree.inplace_note("aaaa1111", folded=int(at(5)), tokens=20000)  # folded in place earlier in the session
        ctxtree.fold_for_clear(ctxtree.Session(self.path), APP, now=at(6))  # then folded by hand, for a /clear
        self.assertEqual([w["session"] for w in ctxtree.folds_waiting(now=at(6) + 5)], ["aaaa1111"])
        write_session(self.path, self.rows + [human("ok one more thing", 8), says("m3", "Done.", 9)])
        ended = {"hook_event_name": "Stop", "transcript_path": self.path, "session_id": "aaaa1111", "cwd": APP}
        self.assertIn("THIS SESSION IS FOLDED AND WAITING", ctxtree.hook(ended, now=at(9) + 1)["systemMessage"])

    def test_other_tools_can_list_the_folds_waiting_for_their_clear(self):
        import contextlib, io
        s = ctxtree.Session(self.path)
        ctxtree.fold_for_clear(s, APP, now=self.now, note="NOW: finish the tray icon.")
        waiting = ctxtree.folds_waiting(now=self.now + 60)
        self.assertEqual([(w["session"], w["cwd"], w["now"]) for w in waiting], [("aaaa1111", APP, "finish the tray icon.")])
        self.assertTrue(os.path.exists(waiting[0]["opening"]))
        self.assertEqual(ctxtree.status_of(self.path, "auto", now=self.now + 60)["fold"]["session"], "aaaa1111")
        self.assertIsNone(ctxtree.status_of(os.path.join(self.where, "bbbb2222.jsonl"), "auto")["fold"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ctxtree.main(["folds", "--json"])
        self.assertEqual(json.loads(out.getvalue())[0]["session"], "aaaa1111")
        self.cleared()  # picked up: no longer waiting
        self.assertEqual(ctxtree.folds_waiting(now=self.now + 120), [])

    def test_the_inline_part_keeps_to_what_a_hook_can_hold(self):
        rows = self.rows + [human("a long message " + "word " * 3000, 6 + k) for k in range(3)]
        s = write_session(self.path, rows)
        self.assertLessEqual(len(ctxtree.fold_block(s, "/x/opening.md")), ctxtree.FOLD_INLINE)

    def test_fold_run_inside_a_session_folds_that_session(self):
        import contextlib, io
        from unittest import mock
        write_session(self.path, [dict(self.rows[0], cwd=APP)] + self.rows[1:])  # its folder, as Claude Code writes it
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "aaaa1111"}), contextlib.redirect_stdout(out):
            ctxtree.main(["fold"])
        self.assertIn("Folded aaaa1111", out.getvalue())
        self.assertIn("Now type /clear", out.getvalue())
        self.assertTrue(os.path.exists(ctxtree.fold_file(APP)))


@contextlib.contextmanager
def disk_watched():
    """What is put on disk and what takes a file's place, as it happens: ("sync", its size), ("move", the file's name)"""
    from unittest import mock
    did, sync, move = [], os.fsync, os.replace
    with mock.patch.object(ctxtree.os, "fsync", lambda fd: (did.append(("sync", os.fstat(fd).st_size)), sync(fd))), \
            mock.patch.object(ctxtree.os, "replace", lambda a, b: (did.append(("move", os.path.basename(b))), move(a, b))):
        yield did


class WrittenWhole(unittest.TestCase):
    """A machine that stops while ctxtree writes one of its files leaves the file as it was, never an empty one"""

    class Stopped(Exception):
        """The machine stops: nothing written since the file was opened reaches it"""

    def setUp(self):
        from unittest import mock
        Recall.setUp(self)
        # archives of each test's own: one of the same session, kept in the same second by another test, is left alone
        env = mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.dir.name, "XDG_DATA_HOME")})
        env.start()
        self.addCleanup(env.stop)
        self.s = ctxtree.Session(self.path)

    def stopping(self):
        """Every file opened to write stops at its first word, however it was opened"""
        from unittest import mock

        def stops(real):
            def opened(*args, **kwargs):
                f = real(*args, **kwargs)
                if f.writable():
                    f.write = mock.Mock(side_effect=self.Stopped)
                return f
            return opened
        both = contextlib.ExitStack()
        both.enter_context(mock.patch.object(ctxtree, "open", stops(open), create=True))
        both.enter_context(mock.patch.object(ctxtree.os, "fdopen", stops(os.fdopen)))
        return both

    def test_a_write_that_stops_leaves_what_was_there(self):
        from unittest import mock
        sid, todo = self.s.id, list(enumerate(self.s.episodes(), 1))[:1]

        def fold(n):  # its mark alone: the opening, written before it, has a row of its own
            with mock.patch.object(ctxtree, "write_opening", return_value="opening.md"):
                ctxtree.fold_for_clear(self.s, APP, now=self.now + n, note="NOW: step %d." % n)

        def warm(n):
            with contextlib.redirect_stdout(io.StringIO()):
                ctxtree.main(["warm", self.path, "--hours", "0"])
        for what, path, write in (
                ("pins", ctxtree.pins_file(sid), lambda n: ctxtree.save_pins(sid, ["t%d" % n])),
                ("aside", ctxtree.aside_file(sid), lambda n: ctxtree.save_aside(sid, [{"lines": [1, n], "why": "no"}])),
                ("sweep", ctxtree.sweep_file(APP), lambda n: ctxtree.save_sweep(APP, {"muted": ["m%d" % n]})),
                ("fold", ctxtree.fold_file(APP), fold),
                ("opening", os.path.join(ctxtree.state_dir(), "opening-%s.md" % sid[:8]),
                 lambda n: ctxtree.write_opening(self.s, 1000 * n)),
                ("in place", ctxtree.inplace_file(sid), lambda n: ctxtree.inplace_note(sid, folded=n)),
                ("titles", ctxtree.titles_file(), lambda n: ctxtree.titles_keep(self.s, todo, {"e1": "Step %d" % n})),
                ("settings", ctxtree.config_path(), lambda n: ctxtree.config_set("level", "high" if n > 1 else "low")),
                ("warm", os.path.join(ctxtree.warm_dir(), sid + ".json"), warm)):
            with self.subTest(what):
                write(1)
                with open(path, "rb") as f:
                    had = f.read()
                self.assertTrue(had)
                with self.stopping(), self.assertRaises(self.Stopped):
                    write(2)
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), had)
                self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if n.endswith(".new")], [])
                write(2)  # and the next write goes through
                if os.name == "posix":
                    self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_a_fold_made_again_keeps_the_earlier_one_until_the_new_one_is_kept(self):
        from unittest import mock
        other = write_session(os.path.join(self.where, "eeee5555.jsonl"), [human("the other work", 1), says("m1", "ok", 1)])
        real = ctxtree.write_whole

        def write(path, text):
            if path == ctxtree.fold_file(APP):
                raise self.Stopped
            return real(path, text)
        for between in (False, True):  # the session's mark is the folder's newest, or set beside another's
            with self.subTest(between=between):
                ctxtree.fold_for_clear(self.s, APP, now=self.now, note="NOW: finish the tray icon.")
                if between:
                    ctxtree.fold_for_clear(other, APP, now=self.now + 1)
                with mock.patch.object(ctxtree, "write_whole", write), self.assertRaises(self.Stopped):
                    ctxtree.fold_for_clear(self.s, APP, now=self.now + 2, note="NOW: later.")
                self.assertIn("finish the tray icon", ctxtree.fold_mark_of(APP, self.s.id)["note"])
                ctxtree.fold_for_clear(self.s, APP, now=self.now + 3, note="NOW: later.")
                mine = [m for m in ctxtree.fold_marks(APP) if m["session"] == self.s.id]
                self.assertEqual([m["at"] for m in mine], [self.now + 3])  # one mark for each session, as before
                self.assertEqual(len(ctxtree.fold_marks(APP)), 2 if between else 1)

    def test_the_new_words_are_on_disk_before_they_take_the_files_place(self):
        from unittest import mock
        path, did = os.path.join(self.dir.name, "kept.json"), []
        sync, move = os.fsync, os.replace
        with mock.patch.object(ctxtree.os, "fsync", lambda fd: (did.append(("sync", os.fstat(fd).st_size)), sync(fd))), \
                mock.patch.object(ctxtree.os, "replace", lambda a, b: (did.append(("move", None)), move(a, b))):
            ctxtree.write_whole(path, "[1, 2]")
        self.assertEqual(did, [("sync", 6), ("move", None)])

    def test_a_settings_file_that_is_a_link_stays_one(self):
        if os.name != "posix":
            return  # making a link there takes a right the suite may not have
        real = os.path.join(self.dir.name, "dotfiles-ctxtree")
        with open(real, "w", encoding="utf-8") as f:
            f.write("# mine\nlevel = low\n")
        os.makedirs(os.path.dirname(ctxtree.config_path()), exist_ok=True)
        os.symlink(real, ctxtree.config_path())
        ctxtree.config_set("nudge", "off")
        self.assertTrue(os.path.islink(ctxtree.config_path()))
        with open(real, encoding="utf-8") as f:
            self.assertEqual(f.read(), "# mine\nlevel = low\nnudge = off\n")

    def test_every_file_that_is_kept_is_on_disk_before_it_takes_the_others_place(self):
        from unittest import mock
        sid, state = self.s.id, ctxtree.state_dir()
        archive, secret = os.path.join(ctxtree.kept_dir(), sid + ".tar.gz"), "a stale token in .npmrc"
        ctxtree.save_aside(sid, [{"lines": [1, 2], "why": secret, "at": 5}])
        ctxtree.fold_for_clear(self.s, APP, now=self.now)
        [mark] = ctxtree.fold_marks(APP)
        ctxtree.config_set("level", "high")
        ctxtree.config_set("fill", "on")
        big = {"hook_event_name": "Stop", "session_id": "bbbb2222", "cwd": APP,
               "transcript_path": os.path.join(self.where, "bbbb2222.jsonl")}

        def nudge():
            with mock.patch.multiple(ctxtree, FOLD_NUDGE_LOG=0, FOLD_NUDGE=0, machine_run=lambda: False):
                ctxtree.fold_nudge(big, self.now)
        for what, path, write in (
                ("an archive", archive, lambda: ctxtree.keep(self.path)),
                ("an archive a text is erased from", archive, lambda: self.assertEqual(ctxtree.erase_text_archive(
                    archive, secret, ctxtree.text_forms(secret), None, True), 1)),
                ("a file a text is erased from", ctxtree.aside_file(sid), lambda: self.assertEqual(ctxtree.erase_text_own(
                    ctxtree.aside_file(sid), secret, ctxtree.text_forms(secret), True), 1)),
                ("a fold's mark", mark["file"], lambda: ctxtree.fold_save(dict(mark, told=1))),
                ("the receipts", os.path.join(state, "clears.jsonl"), lambda: ctxtree.fold_taken(mark, "x", self.now, "log")),
                ("the nudge", os.path.join(state, "nudged.json"), nudge),
                ("the hooks' date", os.path.join(state, "hooks.json"), lambda: ctxtree.hooks_changed(self.now)),
                ("the settings", ctxtree.config_path(), ctxtree.fill_gone),
                ("the yard", ctxtree.yard_file(), lambda: ctxtree.save_yard({"now": 1}))):
            with self.subTest(what):
                with disk_watched() as did:
                    write()
                self.assertEqual(did, [("sync", os.path.getsize(path)), ("move", os.path.basename(path))])

    def test_an_archive_cut_off_leaves_the_earlier_one_and_nothing_beside_it(self):
        archive, secret = ctxtree.keep(self.path)[0]["archive"], "a stale token in .npmrc"
        with open(archive, "rb") as f:
            had = f.read()
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(human("and the dock badge", 20)) + "\n")  # grown: it is kept again
        for write in (lambda: ctxtree.keep(self.path),
                      lambda: ctxtree.erase_text_archive(archive, secret, ctxtree.text_forms(secret), None, True)):
            with self.stopping(), self.assertRaises(self.Stopped):
                write()
            with open(archive, "rb") as f:
                self.assertEqual(f.read(), had)
            self.assertEqual(os.listdir(ctxtree.kept_dir()), [os.path.basename(archive)])
        self.assertTrue(ctxtree.keep(self.path)[1])  # and the next one goes through

    def test_a_turns_end_does_not_wait_for_the_disk_to_note_that_its_hook_ran(self):
        from unittest import mock
        end = {"hook_event_name": "Stop", "transcript_path": self.path, "session_id": "aaaa1111", "cwd": APP}
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
            ctxtree.hook(end, now=self.now)  # the first also notes when the hooks last changed
            with disk_watched() as did:
                ctxtree.hook(end, now=self.now + 60)
        self.assertEqual(did, [("move", "ran-4242.json")])

    def left_by_a_cut_off_write(self, hours):
        """Files as a write cut off so long ago leaves them, in each folder ctxtree writes in"""
        settings = os.path.dirname(ctxtree.config_path())
        os.makedirs(settings, exist_ok=True)
        os.makedirs(os.path.dirname(ctxtree.titles_file()), exist_ok=True)
        return [self.aged(os.path.join(d, n), hours) for d, n in (
            (ctxtree.state_dir(), "pins-aaaa1111.json.4242.new"), (ctxtree.state_dir(), "ran-4242.json.new"),
            (ctxtree.warm_dir(), "aaaa1111.json.4242.new"), (os.path.dirname(ctxtree.titles_file()), "titles.json.4242.new"),
            (ctxtree.kept_dir(), "aaaa1111.tar.gz.4242.new"), (ctxtree.kept_dir(), "aaaa1111.tar.gz.part"),
            (settings, "config.4242.new"))]

    def aged(self, path, hours):
        with open(path, "w", encoding="utf-8") as f:
            f.write("{")
        os.utime(path, (self.now - hours * 3600,) * 2)
        return path

    def test_what_a_cut_off_write_left_goes_after_a_day_and_nothing_else_does(self):
        settings = os.path.dirname(ctxtree.config_path())
        late = self.left_by_a_cut_off_write(23)  # one could still be being written
        ctxtree.cut_off_gone(self.now)
        self.assertEqual([p for p in late if not os.path.exists(p)], [])
        others = [self.aged(os.path.join(d, n), 24 * 90) for d, n in (
            (ctxtree.state_dir(), "pins-aaaa1111.json"), (ctxtree.kept_dir(), "aaaa1111.tar.gz"),
            (settings, "config"), (settings, "config.new"), (settings, "notes.4242.new"))]  # the last two: the person's
        folder = os.path.join(ctxtree.state_dir(), "a-folder.new")
        os.makedirs(folder)
        os.utime(folder, (self.now - 90 * 86400,) * 2)
        old = self.left_by_a_cut_off_write(25)
        ctxtree.cut_off_gone(self.now)
        self.assertEqual([p for p in old if os.path.exists(p)], [])
        self.assertEqual([p for p in others + [folder] if not os.path.exists(p)], [])

    def test_beside_linked_settings_only_what_ctxtree_left_goes(self):
        if os.name != "posix":
            return  # making a link there takes a right the suite may not have
        dotfiles = os.path.join(self.dir.name, "dotfiles")
        os.makedirs(dotfiles)
        os.makedirs(os.path.dirname(ctxtree.config_path()))
        os.symlink(os.path.join(dotfiles, "ctxtree.conf"), ctxtree.config_path())
        mine = [self.aged(os.path.join(dotfiles, n), 48) for n in ("ctxtree.conf", "ctxtree.conf.new", "zshrc.77.new")]
        left = self.aged(os.path.join(dotfiles, "ctxtree.conf.4242.new"), 48)
        ctxtree.cut_off_gone(self.now)
        self.assertEqual(([os.path.exists(p) for p in mine], os.path.exists(left)), ([True] * 3, False))

    def test_a_sessions_start_and_keep_look_for_what_was_left_and_a_turns_end_does_not(self):
        from unittest import mock
        start = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "aaaa1111", "cwd": APP,
                 "transcript_path": self.path}
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
            left = self.left_by_a_cut_off_write(48)
            ctxtree.hook(start, now=self.now)
            self.assertEqual([p for p in left if os.path.exists(p)], [])
            with mock.patch.object(ctxtree, "cut_off_gone") as look:
                ctxtree.hook(dict(start, hook_event_name="Stop"), now=self.now + 60)
            look.assert_not_called()
        left = self.left_by_a_cut_off_write(48)
        with contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["keep", self.path])
        self.assertEqual([p for p in left if os.path.exists(p)], [])

    def test_looking_for_what_was_left_makes_no_folder(self):
        from unittest import mock
        home = os.path.join(self.dir.name, "a-new-home")
        with mock.patch.dict(os.environ, {k: os.path.join(home, k) for k in (
                "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME")}):
            ctxtree.cut_off_gone(self.now)
        self.assertFalse(os.path.exists(home))


class Sweep(unittest.TestCase):
    """A project's loose ends: hanging questions, cooled sessions, releases, handoffs; cleared and muted ones stay away"""

    def setUp(self):
        import subprocess
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        state = mock.patch.dict(os.environ, {"XDG_STATE_HOME": os.path.join(self.dir.name, "state")})
        state.start()
        self.addCleanup(state.stop)
        self.root = os.path.join(self.dir.name, "projects")
        # the real path: a folder the sweep finds from the working directory is named as the system resolves it
        # (on macOS the temporary folder is a link: /var -> /private/var)
        self.app = os.path.join(os.path.realpath(self.dir.name), "app")
        os.makedirs(self.app)
        self.git = lambda *a: subprocess.run(["git", "-C", self.app, "-c", "user.email=t@example.com", "-c", "user.name=t",
                                              "-c", "commit.gpgsign=false", *a], capture_output=True, text=True, check=True)
        self.git("init", "-q")
        with open(os.path.join(self.app, "package.json"), "w") as f:
            json.dump({"name": "app", "version": "0.1.0"}, f)
        self.git("add", "-A")
        self.git("commit", "-qm", "first")
        self.git("tag", "v0.1.0")
        self.git("commit", "-q", "--allow-empty", "-m", "fix: the tray icon")
        self.where = os.path.join(self.root, ctxtree.folder_key(os.path.abspath(self.app)))
        os.makedirs(self.where)
        self.now = time.time()
        at = lambda minutes_ago: iso(self.now - 60 * minutes_ago)

        def reply(mid, text, minutes_ago, window=0):
            e = says(mid, text, 0)
            e["timestamp"] = at(minutes_ago)
            if window:
                e["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": window,
                                                                    "cache_creation_input_tokens": 0, "output_tokens": 10})
            return e

        def typed(text, minutes_ago):
            e = dict(human(text, 0), cwd=self.app)
            e["timestamp"] = at(minutes_ago)
            return e
        sessions = {
            "aaaa1111": [typed("fix the tray icon", 200), reply("m1", "Fixed and tested.\n\n**Want me to release it?**", 180)],
            "bbbb2222": [typed("fix it", 200), reply("m1", "Want me to release it?", 190), typed("not yet", 185)],  # answered
            "cccc3333": [typed("go", 20), reply("m1", "Say the word and I'll merge it.", 10)],  # asked 10 minutes ago: not hanging
            "dddd4444": [typed("refactor the parser", 400), reply("m1", "Done: the parser is split in two.", 300, window=250000)],
            "eeee5555": [typed("small thing", 400), reply("m1", "Done.", 300, window=30000)]}
        for sid, rows in sessions.items():
            write_session(os.path.join(self.where, sid + ".jsonl"), rows)
        self.handoffs = [  # the one waiting on others comes first here, so the field's grouping is what orders them
            {"id": "h2", "to": "framework", "target": "ffff0000", "target_state": "working", "from": "aaaa1111",
             "from_name": "app", "at": self.now - 600, "title": "Work on ice until a date"},
            {"id": "h1", "to": "app", "target": "aaaa1111", "from": "ffff0000", "from_name": "framework", "at": self.now - 3600,
             "title": "The lane drafts your kind of tool now"},
            {"id": "h3", "to": "other", "from": "ffff0000", "from_name": "framework", "at": self.now, "title": "not ours"}]

    def run_sweep(self):
        return ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=self.handoffs, running={})

    def test_a_cooled_session_in_which_nothing_hangs_is_let_go_by_itself(self):
        usage = {"input_tokens": 0, "cache_read_input_tokens": 250000, "cache_creation_input_tokens": 0, "output_tokens": 10}

        def big(sid, *rows):  # a session of 250k tokens: (who, words or a tool call, hours ago)
            out = []
            for k, (who, words, hours) in enumerate(rows):
                e = dict(human(words, 0), cwd=self.app) if who == "you" else \
                    use("m%d" % k, "u%d" % k, "Bash", {"command": words}, 0) if who == "call" else says("m%d" % k, words, 0)
                e["timestamp"] = iso(self.now - 3600 * hours)
                if who != "you":
                    e["message"].update(model="claude-opus-5-5", usage=usage)
                out.append(e)
            write_session(os.path.join(self.where, sid + ".jsonl"), out)
        big("ffff6666", ("you", "clear the cache", 30), ("agent", "Done: the cache is cleared.", 29))  # ended, a day ago
        big("gggg7777", ("you", "clear it", 30), ("agent", "Done.", 29.5), ("you", "and the tests?", 29))  # a prompt hangs
        big("hhhh8888", ("you", "fix it", 30), ("agent", "Fixed. Want me to release it?", 29))  # a question hangs
        big("iiii9999", ("you", "run them", 30), ("agent", "Running the tests.", 29.5), ("call", "pytest -q", 29))  # cut off

        def cooled(r):
            return sorted(x["session"] for x in r["leaves"] if x["kind"] == "cooled")
        r = self.run_sweep()
        # dddd4444 ended on an answer too, five hours ago: within the day, picking it up folded is still worth saying
        self.assertEqual(cooled(r), ["dddd4444", "gggg7777", "hhhh8888", "iiii9999"])
        self.assertEqual(r["let_go"], 1)
        self.assertIn("1 cold session let go by itself (ended on an answer; folded, or a day old)", ctxtree.say_sweep(r))
        self.assertIn("hhhh8888 asked you something, unanswered", " ".join(x["what"] for x in r["leaves"]))
        # folded: the fold waits for its /clear and says so in that session, so the sweep need not
        ctxtree.fold_for_clear(ctxtree.Session(os.path.join(self.where, "dddd4444.jsonl")), self.app, now=self.now)
        r = self.run_sweep()
        self.assertEqual(cooled(r), ["gggg7777", "hhhh8888", "iiii9999"])
        self.assertEqual(r["let_go"], 2)

    def test_handoffs_to_one_session_are_one_loose_end_and_a_wait_on_the_person_is_theirs(self):
        out = {"to": "framework", "target": "ffff0000", "target_state": "working", "from": "aaaa1111", "from_name": "app"}
        held = os.path.join(self.dir.name, "brief-held.md")  # one whose own header says what it waits on
        with open(held, "w") as f:
            f.write("---\nhandoff: framework\nfrom: app\nwaits: release sawbuck 0.2.18\n---\n# Say it once\n")
        self.handoffs += [
            dict(out, id="h4", at=self.now - 7200, title="A read of the settings file stops for approval",
                 waits="release sawbuck 0.2.18"),
            dict(out, id="h5", at=self.now - 3600, title="Say it once, not at the end of every turn", path=held),
            dict(out, id="h6", at=self.now - 1800, title="Publish from a tag", waits="owner https://github.com/o/r/pull/6")]
        r = self.run_sweep()
        sent = [x for x in r["leaves"] if x["kind"] == "handoff-out"]
        self.assertEqual(sorted((x["who"], x["what"]) for x in sent), [
            ("waiting", 'to framework (working): "Work on ice until a date"'),  # one, waiting on nothing named: as it was
            ("waiting", 'to framework (working): 2 handoffs, waiting for the release of sawbuck 0.2.18: '
                        '"A read of the settings file stops…"; "Say it once, not at the end…"'),
            ("you", '1 handoff to framework waits on you: "Publish from a tag"')])
        two = next(x for x in sent if x.get("handoffs"))
        self.assertEqual((two["handoffs"], two["handoff"], two["paths"], two["waits"], two["at"]),
                         (["h4", "h5"], "h4", [None, held], "release sawbuck 0.2.18", self.now - 7200))
        his = next(x for x in sent if x["who"] == "you")
        self.assertEqual((his["play"], his["name"], his["handoff"]), ("open https://github.com/o/r/pull/6",
                                                                   "open what framework waits on", "h6"))
        self.assertIn("YOURS", ctxtree.say_sweep(r).split("1 handoff to framework waits on you")[0])
        # the two as one loose end: a third to that session for that release makes it a new one
        ctxtree.remember_sweep(r)
        self.assertIn("Let go of 1", ctxtree.sweep_act(self.app, "clear", [str(two["n"])]))
        self.assertNotIn(two["id"], [x["id"] for x in self.run_sweep()["leaves"]])
        self.handoffs.append(dict(out, id="h7", at=self.now, title="One more", waits="release sawbuck 0.2.18"))
        self.assertIn('3 handoffs, waiting for the release of sawbuck 0.2.18: "A read of the settings file stops…"; '
                      '"Say it once, not at the end…" and 1 more', " ".join(x["what"] for x in self.run_sweep()["leaves"]))

    def test_a_claim_changes_the_advice_but_a_hook_pointing_out_the_handoff_does_not(self):
        h = self.handoffs[0]
        h.update(state="new", there=True, fits=1, primed=True, taken=None)

        def outgoing():
            return next(x for x in self.run_sweep()["leaves"] if x["kind"] == "handoff-out")
        before = outgoing()
        self.assertIn("tell it again", before["play"])
        self.assertIn("tell framework again", before["name"])
        h["taken"] = h["target"]
        after = outgoing()
        self.assertIn("claimed", after["play"])
        self.assertEqual((after["id"], after["who"], after["claimed"]), (before["id"], "waiting", ["h2"]))
        self.assertNotIn("again", ctxtree.say_sweep(dict(self.run_sweep(), leaves=[after])))
        h.update(primed=False)
        self.assertEqual(outgoing(), after)
        # A stale, malformed or remote claim must not suppress the normal advice.
        for change in ({"taken": None}, {"taken": True}, {"taken": ["ffff0000"]}, {"taken": "ffff0000\n"},
                       {"taken": "short", "target": "short"}, {"fits": True}, {"target": ["ffff0000"]},
                       {"taken": "other-session"}, {"fits": 2, "target": None}, {"target_state": "no such session here"},
                       {"target_state": "ended"}, {"fits": 0}, {"fits": 2},
                       {"target_machine": "wavecutter"}, {"sent": "wavecutter"}, {"remote": True}):
            with self.subTest(change=change):
                self.handoffs[0] = dict(h, **change)
                self.assertEqual(outgoing()["play"], before["play"])
        # Another local session can take a request by name. A prefix match cannot establish that.
        self.handoffs[0] = dict(h, taken="other-session")
        for sid in ("other-session", "other-session-2"):
            r = ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=self.handoffs, running={sid: {"session": sid}})
            x = next(x for x in r["leaves"] if x["kind"] == "handoff-out")
            self.assertEqual(x, after if sid == "other-session" else before)

    def test_no_unique_recipient_needs_a_live_local_taker(self):
        h = dict(self.handoffs[0], taken="ffff0000")
        running = {"ffff0000": {"session": "ffff0000", "state": "working"}}

        def claimed(row, live):
            r = ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=[row], running=live)
            return next(x.get("claimed") for x in r["leaves"] if x["kind"] == "handoff-out")
        for row in (h, dict(h, fits=2, target=None, target_state=None)):
            self.assertIsNone(claimed(row, {}))
            self.assertEqual(claimed(row, running), ["h2"])
        self.assertIsNone(claimed(dict(h, fits=1, target_state="ended"), running))
        self.assertIsNone(claimed(dict(h, fits=1, target_machine="wavecutter"), running))

    def test_claims_in_a_group_leave_other_handoffs_and_waits_visible(self):
        h = dict(self.handoffs[0], fits=1, taken="ffff0000")
        self.handoffs = [h, dict(h, id="h4", title="Another request", taken=None),
                         dict(h, id="h5", waits="owner https://github.com/o/r/pull/6"),
                         dict(h, id="h6", waits="release sawbuck 0.2.18")]
        sent = {x["handoff"]: x for x in self.run_sweep()["leaves"] if x["kind"] == "handoff-out"}
        mixed = sent["h2"]
        self.assertIn("unclaimed", mixed["play"])
        self.assertEqual((mixed["handoffs"], mixed["claimed"]), (["h2", "h4"], ["h2"]))
        self.assertIn("unclaimed", mixed["name"])
        self.assertEqual((sent["h5"]["who"], sent["h5"]["play"]), ("you", "open https://github.com/o/r/pull/6"))
        self.assertEqual(sent["h6"]["play"], "nothing to do until then")
        self.assertNotIn("again", sent["h6"]["name"])
        self.handoffs[1]["taken"] = h["taken"]
        both = next(x for x in self.run_sweep()["leaves"] if x.get("handoff") == "h2")
        self.assertEqual((both["id"], both["claimed"]), (mixed["id"], ["h2", "h4"]))
        self.assertIn("claimed", both["play"])
        self.assertNotIn("again", both["play"] + both["name"])

    def test_a_target_on_another_machine_is_not_a_session_here(self):
        # runwatch names a sent handoff's session on the machine it went to; a log here can share that id (one copied
        # from there), and the sweep showed another project's handoffs as this one's
        import sys
        from unittest import mock
        theirs = {"id": "h7", "to": "deskblock", "target": "aaaa1111", "target_state": "done", "target_machine": "wavecutter",
                  "sent": "wavecutter", "fits": 0, "from_name": "ctxtree", "state": "new", "there": True,
                  "at": self.now - 3600, "title": "Lessons kept as memory"}
        self.handoffs.append(theirs)
        r = self.run_sweep()
        self.assertEqual([], [x for x in r["leaves"] if x.get("handoff") == "h7"
                              or "handoff:h7" in [v["key"] for v in x.get("left") or []]])
        self.assertIn("h1", [x.get("handoff") for x in r["leaves"]])  # one for a session here still is
        ran = mock.Mock(stdout=json.dumps({"handoffs": [theirs, dict(theirs, id="h8", fits=1),
                                                        dict(theirs, id="h9", target_machine=None)]}), returncode=0)
        with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable), \
                mock.patch.object(ctxtree.subprocess, "run", return_value=ran):
            got = ctxtree.handoffs_now()
        # kept only where a session here fits it: runwatch's fits, or a target of this machine's that is there
        self.assertEqual(["h8", "h9"], [h["id"] for h in got])

    def test_a_handoff_runwatch_sent_to_another_machine_says_so(self):
        # runwatch marks a handoff sent to another machine and shows it to no session here, even one here that fits it
        out = {"from": "aaaa1111", "from_name": "app"}
        self.handoffs += [
            dict(out, id="h4", to="runwatch", target=None, target_state=None, fits=2, sent="wavecutter",
                 at=self.now - 7200, title="went_on: null where it can't tell"),
            dict(out, id="h5", to="tools", target="ffff1111", target_state="working", sent="wavecutter",
                 at=self.now - 3600, title="Three gaps in the release lane"),
            # to the same session, and shown to it: apart from h5, so neither line says what is true only of the other
            dict(out, id="h6", to="tools", target="ffff1111", target_state="working", at=self.now - 1800,
                 title="A fourth gap")]
        sent = {x["handoff"]: x for x in self.run_sweep()["leaves"] if x["kind"] == "handoff-out"}
        self.assertEqual(sent["h4"]["what"], 'to runwatch (runwatch sent it to wavecutter and shows it to no session '
                                             'here): "went_on: null where it can\'t tell"')
        self.assertEqual(sent["h5"]["what"], 'to tools (working; runwatch sent it to wavecutter and shows it to no '
                                             'session here): "Three gaps in the release lane"')
        self.assertEqual(sent["h6"]["what"], 'to tools (working): "A fourth gap"')
        self.assertEqual((sent["h4"]["who"], sent["h5"]["who"]), ("waiting", "waiting"))

    def test_a_wait_runwatch_gives_as_an_object_reads_as_the_headers_line_does(self):
        # runwatch 1.5 gives `waits` parsed: {"on": "owner", "link", "label"}, {"on": "release", "tool", "version"},
        # {"on": "session", "name"} or null. Each is the same wait as the header's own line, and groups with it.
        out = {"to": "framework", "target": "ffff0000", "target_state": "working", "from": "aaaa1111", "from_name": "app"}
        held = os.path.join(self.dir.name, "brief-held.md")
        with open(held, "w") as f:
            f.write("---\nhandoff: framework\nfrom: app\nwaits: release sawbuck 0.2.18\n---\n# Say it once\n")
        self.handoffs += [
            dict(out, id="h4", at=self.now - 7200, title="A read of the settings file stops for approval",
                 waits={"on": "release", "tool": "sawbuck", "version": "0.2.18"}),
            dict(out, id="h5", at=self.now - 3600, title="Say it once, not at the end of every turn", path=held, waits=None),
            dict(out, id="h6", at=self.now - 1800, title="Publish from a tag",
                 waits={"on": "owner", "link": "https://github.com/o/r/pull/6", "label": "Approve o/r#6"}),
            dict(out, id="h8", at=self.now - 900, title="Group by what a handoff waits on",
                 waits={"on": "session", "name": "runwatch"}),
            dict(out, id="h9", at=self.now - 600, title="A shape from a later runwatch", waits={"on": "weather"})]
        sent = [x for x in self.run_sweep()["leaves"] if x["kind"] == "handoff-out"]
        self.assertEqual(sorted((x["who"], x["what"]) for x in sent), [
            ("waiting", 'to framework (working): "Work on ice until a date"'),
            ("waiting", 'to framework (working): 1 handoff, waiting for runwatch: "Group by what a handoff waits on"'),
            ("waiting", 'to framework (working): 1 handoff, waiting for weather: "A shape from a later runwatch"'),
            ("waiting", 'to framework (working): 2 handoffs, waiting for the release of sawbuck 0.2.18: '
                        '"A read of the settings file stops…"; "Say it once, not at the end…"'),
            ("you", '1 handoff to framework waits on you: "Publish from a tag"')])
        self.assertNotIn("{", " ".join(x["what"] + x["id"] + str(x.get("waits")) for x in sent))
        two = next(x for x in sent if x.get("handoffs"))
        self.assertEqual((two["handoffs"], two["waits"]), (["h4", "h5"], "release sawbuck 0.2.18"))
        his = next(x for x in sent if x["who"] == "you")
        self.assertEqual((his["play"], his["waits"]), ("open https://github.com/o/r/pull/6 (Approve o/r#6)",
                                                       "owner https://github.com/o/r/pull/6"))

    def test_another_session_live_in_this_folder_is_named_so_a_move_is_checked_against_it(self):
        # 2026-12-13: a sweep offered to release again while another session in the same folder was driving that release
        running = {
            "9999aaaa-live": {"session": "9999aaaa-live", "cwd": self.app, "name": "release-run", "state": "done-running",
                              "since": self.now - 600, "said": "Released 0.2.0;\nCI on the tag is running.",
                              "reach": {"kind": "tmux", "target": "app:1"}},
            "8888bbbb-away": {"session": "8888bbbb-away", "cwd": os.path.join(self.dir.name, "other"), "state": "working"},
            # the list names this one already (it asked something unanswered), so it isn't named twice
            "aaaa1111": {"session": "aaaa1111", "cwd": self.app, "state": "done", "reach": {"kind": "tmux", "target": "app:2"}}}
        r = ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=self.handoffs, running=running)
        self.assertEqual(["9999aaaa-live"], [s["session"] for s in r["live_here"]])
        text = ctxtree.say_sweep(r)
        self.assertIn("ALSO LIVE IN THIS FOLDER", text)
        self.assertIn('9999aaaa "release-run": done-running for 10 minutes, in tmux session app; last said: "Released 0.2.0;'
                      ' CI on the tag is running."', text)
        self.assertNotIn("8888bbbb", text)
        r = self.run_sweep()  # nothing else running here: no such line
        self.assertEqual([], r["live_here"])
        self.assertNotIn("ALSO LIVE", ctxtree.say_sweep(r))

    def ask_left(self, sid, folder=None, where=None):
        """A session whose agent asked something two hours ago, unanswered: a move of the user's"""
        e = dict(human("ship it", 0), cwd=folder or self.app, timestamp=iso(self.now - 7200))
        ask = says("m1", "Built and tested. Want me to release it?", 0)
        ask["timestamp"] = iso(self.now - 7000)
        write_session(os.path.join(where or self.where, sid + ".jsonl"), [e, ask])

    def test_a_project_stays_listed_while_its_newest_session_works_in_a_worktree(self):
        here = os.path.join(os.path.realpath(self.dir.name), "busy")
        gone = os.path.join(os.path.realpath(self.dir.name), "renamed")  # never made: its sessions went on elsewhere
        os.makedirs(here)
        for folder, now_in in ((here, os.path.join(here, ".claude", "worktrees", "fix")), (gone, here)):
            where = os.path.join(self.root, ctxtree.folder_key(os.path.abspath(folder)))
            os.makedirs(where)
            self.ask_left("aaaa1111", folder, where)
            self.ask_left("bbbb2222", now_in, where)
            os.utime(os.path.join(where, "aaaa1111.jsonl"), (self.now - 600, self.now - 600))
            os.utime(os.path.join(where, "bbbb2222.jsonl"), (self.now - 60, self.now - 60))
        listed = [p["folder"] for p in ctxtree.sweep_yard(root=self.root, now=self.now, handoffs=self.handoffs, running={})["projects"]]
        self.assertIn(here, listed)
        self.assertNotIn(gone, listed)

    def test_a_sweep_is_due_for_what_is_new_and_waits_while_a_session_works_there(self):
        d = ctxtree.sweep_due(self.run_sweep())
        self.assertEqual((True, "never swept here", True), (d["due"], d["why"], d["safe"]))
        ctxtree.remember_sweep(self.run_sweep())  # the user saw them all and left them
        d = ctxtree.sweep_due(self.run_sweep())
        self.assertFalse(d["due"])
        self.assertTrue(d["why"].startswith("nothing new since the sweep"), d["why"])
        self.ask_left("gggg7777")  # a question left since: new, so due
        d = ctxtree.sweep_due(self.run_sweep())
        self.assertTrue(d["due"])
        self.assertTrue(d["why"].startswith("1 new since the sweep"), d["why"])
        # what the user left at a sweep comes back once SWEEP_AGAIN has passed
        os.remove(os.path.join(self.where, "gggg7777.jsonl"))
        ins = [h for h in self.handoffs if h["id"] != "h2"]  # by then the wait on framework would be stalled: new
        at = lambda t: ctxtree.sweep(self.app, root=self.root, now=t, handoffs=ins, running={})
        ctxtree.remember_sweep(at(self.now + 7200))  # cccc3333's question hangs by then too: all of it shown
        self.assertFalse(ctxtree.sweep_due(at(self.now + 7200 + ctxtree.SWEEP_AGAIN - 60))["due"])
        d = ctxtree.sweep_due(at(self.now + 7200 + ctxtree.SWEEP_AGAIN + 60))
        self.assertTrue(d["due"])
        self.assertIn("left at the sweep 3 days ago", d["why"])
        # a wait on another session past SWEEP_STALL, not shown in a sweep yet, is new: to nudge it
        stale = [dict(h, at=self.now - ctxtree.SWEEP_STALL - 60, id="h2b") if h["id"] == "h2" else h for h in self.handoffs]
        d = ctxtree.sweep_due(ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=stale, running={}))
        self.assertEqual((True, 1), (d["due"], d["stalled"]))
        # safe only while no other session works here: working, or its own command started lately
        for state, since, busy in (("working", None, ["release-run (9999aaaa) is working"]),
                                   ("done-running", self.now - 600, ["release-run (9999aaaa) has a command of its own running"]),
                                   ("done-running", self.now - ctxtree.BUSY_RUNNING - 60, []),  # a watcher left for hours
                                   ("done", self.now - 60, [])):
            running = {"9999aaaa-live": {"session": "9999aaaa-live", "cwd": self.app, "name": "release-run", "state": state,
                                         "since": since},
                       "8888bbbb-away": {"session": "8888bbbb-away", "cwd": self.dir.name, "state": "working"}}
            d = ctxtree.sweep_due(ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=self.handoffs,
                                                running=running))
            self.assertEqual((busy, not busy), (d["busy"], d["safe"]), state)

    def test_the_due_list_puts_safe_sweeps_first_and_leaves_out_scratch_cache_and_state_folders(self):
        from unittest import mock
        cache = os.path.join(os.path.realpath(self.dir.name), "cache")
        state = os.path.join(os.path.realpath(self.dir.name), "state")
        mock.patch.dict(os.environ, {"XDG_CACHE_HOME": cache, "XDG_STATE_HOME": state}).start()
        self.addCleanup(mock.patch.stopall)
        other = os.path.join(os.path.realpath(self.dir.name), "other")
        for n, folder in enumerate((os.path.join(os.path.realpath(self.dir.name), "claude-1000", "s", "1", "scratchpad"),
                                    os.path.join(cache, "runwatch"), os.path.join(state, "ctxtree", "bench", "w", "run1"), other)):
            where = os.path.join(self.root, ctxtree.folder_key(os.path.abspath(folder)))
            os.makedirs(where)
            self.ask_left("hhhh%04d" % n, folder, where)  # each with a question left: a move in a project
        busy = {"9999aaaa-live": {"session": "9999aaaa-live", "cwd": self.app, "name": "release-run", "state": "working"}}
        y = ctxtree.sweep_yard(root=self.root, now=self.now, handoffs=self.handoffs, running=busy)
        self.assertEqual(sorted(p["folder"] for p in y["projects"]), sorted([self.app, other]))  # no scratch, cache or state
        self.assertEqual(["other", "app"], [p["project"] for p in ctxtree.due_first(y["projects"])])  # safe first
        said = ctxtree.say_due(y)
        self.assertIn("ctxtree sweep · due · 2 of 2 projects", said)
        self.assertIn("release-run (9999aaaa) is working there", said)
        self.assertIn("Next: cd %s && " % ctxtree.short(other, 80), said)
        ctxtree.remember_sweep(ctxtree.sweep(other, root=self.root, now=self.now, handoffs=self.handoffs, running={}))
        ctxtree.remember_sweep(self.run_sweep())
        said = ctxtree.say_due(ctxtree.sweep_yard(root=self.root, now=self.now, handoffs=self.handoffs, running={}))
        self.assertIn("no sweep is due anywhere", said)
        self.assertIn("Not due: ", said)

    def test_a_loose_end_new_since_it_was_said_is_said_at_the_next_start(self):
        from unittest import mock
        mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "cli", "CTXTREE_NUDGE": "on"}).start()
        self.addCleanup(mock.patch.stopall)
        other = os.path.join(os.path.realpath(self.dir.name), "other")
        where = os.path.join(self.root, ctxtree.folder_key(os.path.abspath(other)))
        os.makedirs(where)
        self.ask_left("hhhh0000", other, where)  # a sweep due elsewhere
        event = {"hook_event_name": "SessionStart", "source": "startup", "cwd": self.app, "session_id": "zzzz9999"}
        yard = lambda now: ctxtree.sweep_yard(root=self.root, now=now, handoffs=self.handoffs, running={})
        nudge = lambda now: ctxtree.sweep_nudge(event, now, root=self.root, handoffs=self.handoffs, running={},
                                                yard=yard(now))
        out = nudge(self.now)
        self.assertIn("Sweeps due elsewhere: other (ctxtree sweep --due)".replace("ctxtree", ctxtree.YOU),
                      out["systemMessage"])
        self.assertIsNone(nudge(self.now + 600))  # nothing new: not again until tomorrow
        self.ask_left("gggg7777")
        out = nudge(self.now + 1200)  # new since it was said: at once, not a day later
        self.assertIn("gggg7777 asked you something", out["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(nudge(self.now + 1800))

    def test_a_session_continued_in_another_is_not_a_loose_end(self):
        usage = {"input_tokens": 0, "cache_read_input_tokens": 250000, "cache_creation_input_tokens": 0, "output_tokens": 10}

        def rows(*more):  # a big session that asked something two hours ago, and what its log holds after that
            asked = says("m1", "Fixed. Want me to release it?", 0)
            asked["message"].update(model="claude-opus-5-5", usage=usage)
            out = [dict(human("fix it", 0), cwd=self.app), asked] + list(more)
            return [dict(e, timestamp=iso(self.now - 7200 + 60 * k)) for k, e in enumerate(out)]
        on = {"type": "continued-in", "sessionId": "jjjj0000", "continuedInSessionId": "kkkk1111"}
        path = os.path.join(self.where, "jjjj0000.jsonl")
        write_session(path, rows())
        self.assertIn("jjjj0000", [x.get("session") for x in self.run_sweep()["leaves"]])  # its question, and cooled
        # Claude Code's own last row: the conversation went on in another session (a fork, as when one is sent to
        # the background), and so did its question
        write_session(path, rows(on))
        self.assertEqual(ctxtree.tail(path)["continued"], "kkkk1111")
        self.assertNotIn("jjjj0000", [x.get("session") for x in self.run_sweep()["leaves"]])
        write_session(path, rows(on, dict(human("no, wait", 0), cwd=self.app)))  # said here since: this one went on too
        self.assertIsNone(ctxtree.tail(path)["continued"])
        self.assertIn("jjjj0000", [x.get("session") for x in self.run_sweep()["leaves"]])

    def test_the_end_of_a_log_says_whether_its_last_turn_ended_on_an_answer(self):
        def ends(*rows):
            path = os.path.join(self.where, "tail0000.jsonl")
            write_session(path, [dict(e, timestamp=iso(self.now - 60 * (len(rows) - k))) for k, e in enumerate(rows)])
            return ctxtree.tail(path)["answered"]
        self.assertTrue(ends(human("fix it", 0), says("m1", "Fixed.", 0)))
        self.assertTrue(ends(human("fix it", 0), says("m1", "Fixed.", 0),  # what Claude Code notes after a turn
                             {"type": "system", "subtype": "turn_duration"}, {"type": "file-history-snapshot"}))
        self.assertTrue(ends(human("fix it", 0), says("m1", "Fixed.", 0),  # a command typed after it asks nothing
                             human("<command-name>/model</command-name>", 0)))
        self.assertFalse(ends(human("fix it", 0), says("m1", "Fixed.", 0), human("and the tests?", 0)))  # a prompt hangs
        self.assertFalse(ends(human("fix it", 0), says("m1", "On it.", 0), use("m1", "u1", "Bash", {"command": "ls"}, 0)))
        self.assertFalse(ends(human("fix it", 0), use("m1", "u1", "Bash", {"command": "ls"}, 0), result("u1", "a.txt", 0)))
        self.assertFalse(ends(human("fix it", 0), says("m1", "On it.", 0), human("[Request interrupted by user]", 0)))
        error = says("m2", "API Error: 529 overloaded", 0)
        error["message"]["model"] = "<synthetic>"
        self.assertFalse(ends(human("fix it", 0), error))  # an error stands where the reply would
        self.assertFalse(ends(human("fix it", 0)))

    def test_it_finds_each_kind_and_groups_them_by_whose_move_it_is(self):
        r = self.run_sweep()
        kinds = [(x["n"], x["who"], x["kind"]) for x in r["leaves"]]
        self.assertEqual([k for _, _, k in kinds].count("ask"), 1)  # aaaa1111 only: bbbb2222 was answered, cccc3333 is recent
        self.assertIn("aaaa1111 asked you something, unanswered", " ".join(x["what"] for x in r["leaves"]))
        self.assertIn("\"Want me to release it?\"", " ".join(x["what"] for x in r["leaves"]))  # without the markdown
        self.assertEqual([x["what"][:8] for x in r["leaves"] if x["kind"] == "cooled"], ["dddd4444"])  # eeee5555 is small
        self.assertIn("1 commit since v0.1.0: fix: the tray icon", [x["what"] for x in r["leaves"] if x["kind"] == "release"])
        self.assertTrue(any(x["kind"] == "path" for x in r["leaves"]))  # it publishes (package.json) and has no release.json
        self.assertEqual([x["what"].split(":")[0] for x in r["leaves"] if x["kind"].startswith("handoff")],
                         ["a handoff for this project from framework", "to framework (working)"])
        self.assertEqual([w for _, w, _ in kinds], sorted([w for _, w, _ in kinds], key=["you", "me", "waiting"].index))
        self.assertEqual([n for n, _, _ in kinds], list(range(1, len(kinds) + 1)))
        said = ctxtree.say_sweep(r)
        self.assertIn("ctxtree sweep · app · first sweep", said)
        self.assertIn("🍂 6 loose ends · 2 yours · 3 the agent's · 1 waiting", said)
        names = {x["kind"]: x["name"] for x in r["leaves"]}
        self.assertEqual((names["ask"], names["cooled"], names["release"], names["handoff-in"], names["handoff-out"]),
                         ("answer aaaa1111", "let dddd4444 go", "release", "read \"The lane drafts your kind…\"",
                          "tell framework again: \"Work on ice until a…\""))
        mine = sorted(x["n"] for x in r["leaves"] if x["who"] == "me")[:2]
        self.assertIn(" Reply in words: all, skip, or which to do, as in `%d release, %d add a release path`." % tuple(mine), said)

    def test_a_new_session_hears_the_moves_once_a_day_and_not_after_a_sweep(self):
        from unittest import mock
        mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "cli", "CTXTREE_NUDGE": "on"}).start()
        self.addCleanup(mock.patch.stopall)
        event = {"hook_event_name": "SessionStart", "source": "startup", "cwd": self.app, "session_id": "zzzz9999"}
        nudge = lambda now: ctxtree.sweep_nudge(event, now, root=self.root, handoffs=self.handoffs, running={})
        out = nudge(self.now)
        self.assertIn("ctxtree: 5 loose ends in app can be done now (2 yours, 3 the agent's, on your yes), the oldest "
                      "from ", out["systemMessage"])
        self.assertIn("/ctxtree:sweep", out["systemMessage"])
        told = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("- the user's: aaaa1111 asked you something, unanswered", told)
        self.assertIn("- the agent's, on the user's yes: 1 commit since v0.1.0", told)
        self.assertNotIn("Work on ice", told)  # waiting on others is no one's move here
        self.assertIsNone(nudge(self.now + 3600))  # once a day
        self.assertIsNotNone(nudge(self.now + 86400 + 60))  # the next day, again
        r = ctxtree.sweep(self.app, root=self.root, now=self.now + 3 * 86400, handoffs=self.handoffs, running={})
        ctxtree.remember_sweep(r)
        self.assertIsNone(nudge(self.now + 3 * 86400 + 600))  # swept today: nothing to add
        os.environ["CTXTREE_NUDGE"] = "off"
        self.assertIsNone(nudge(self.now + 9 * 86400))
        os.environ["CTXTREE_NUDGE"] = "on"
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"  # a program's run: no one to tell
        self.assertIsNone(nudge(self.now + 9 * 86400))

    def test_the_startup_hook_carries_the_nudge_beside_its_own_note(self):
        from unittest import mock
        said = {"systemMessage": "ctxtree: 1 loose end", "hookSpecificOutput": {
            "hookEventName": "SessionStart", "additionalContext": "the moves"}}
        mock.patch.object(ctxtree, "sweep_nudge", lambda event, now: dict(said)).start()
        mock.patch.object(ctxtree, "ROOT", self.root).start()
        self.addCleanup(mock.patch.stopall)
        big = os.path.join(self.where, "dddd4444.jsonl")
        e = dict(human("refactor the parser", 0), cwd=self.app, timestamp=iso(self.now - 60 * 400))
        done = says("m1", "Done: the parser is split in two. " + "x" * 3000, 0)
        done["timestamp"] = iso(self.now - 60 * 300)
        done["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": 250000,
                                                               "cache_creation_input_tokens": 0, "output_tokens": 10})
        write_session(big, [e, done])
        os.utime(big, (time.time() + 5, time.time() + 5))  # the newest log here: the big one, cooled
        out = ctxtree.hook({"hook_event_name": "SessionStart", "source": "startup", "cwd": self.app,
                            "session_id": "zzzz9999"}, now=self.now)
        self.assertEqual(out["systemMessage"], "ctxtree: 1 loose end")
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(context.startswith("Earlier work in this folder is kept in full"))  # dddd4444: big, cooled
        self.assertTrue(context.endswith("\n\nthe moves"))

    def test_leaves_say_what_they_come_from_and_clear_by_id_for_a_tool(self):
        import contextlib, io
        from unittest import mock
        r = self.run_sweep()
        by = {x["kind"]: x for x in r["leaves"]}
        self.assertEqual((by["ask"]["session"], by["ask"]["node"]), ("aaaa1111", "t1"))
        self.assertEqual(by["cooled"]["session"], "dddd4444")
        self.assertEqual(by["handoff-in"]["handoff"], "h1")
        self.assertEqual(by["handoff-out"]["handoff"], "h2")
        self.assertNotIn("node", ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=self.handoffs, running={},
                                               quick=True)["leaves"][0])  # the yard's quick count reads no whole log
        # a tool reads the field as JSON: that's not the person sweeping, so the numbers they saw keep their meaning
        for name, value in (("ROOT", self.root), ("handoffs_now", lambda: self.handoffs), ("live", lambda: {})):
            mock.patch.object(ctxtree, name, value).start()
        self.addCleanup(mock.patch.stopall)
        cwd = os.getcwd()
        os.chdir(self.app)
        self.addCleanup(os.chdir, cwd)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["sweep", "--json"])
        self.assertEqual(len(json.loads(out.getvalue())["leaves"]), 6)
        self.assertEqual(ctxtree.sweep_state(self.app)["runs"], [])
        # and clears a leaf by its id, with no sweep shown
        self.assertIn("Let go of 1", ctxtree.sweep_act(self.app, "clear", [by["cooled"]["id"]]))
        self.assertNotIn("cooled", [x["kind"] for x in self.run_sweep()["leaves"]])
        with self.assertRaises(SystemExit):
            ctxtree.sweep_act(self.app, "clear", ["cooled:0000000000"])

    def test_cleared_stays_away_until_it_changes_and_muted_kinds_stay_away(self):
        import contextlib, io
        r = self.run_sweep()
        ctxtree.remember_sweep(r)
        n = next(x["n"] for x in r["leaves"] if x["kind"] == "release")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIn("Let go of 1", ctxtree.sweep_act(self.app, "clear", [str(n)]))
        r2 = self.run_sweep()
        self.assertFalse(any(x["kind"] == "release" for x in r2["leaves"]))
        self.assertEqual(r2["cleared_before"], 1)
        self.git("commit", "-q", "--allow-empty", "-m", "feat: a new thing")  # it changed: it comes back
        self.assertIn("2 commits since v0.1.0", " ".join(x["what"] for x in self.run_sweep()["leaves"]))
        ctxtree.sweep_act(self.app, "mute", ["cooled"])
        r3 = self.run_sweep()
        self.assertFalse(any(x["kind"] == "cooled" for x in r3["leaves"]))
        self.assertIn("kinds let go here: cooled", ctxtree.say_sweep(r3))
        with self.assertRaises(SystemExit):
            ctxtree.sweep_act(self.app, "mute", ["leaves"])  # not a kind
        with self.assertRaises(SystemExit):
            ctxtree.sweep_act(self.app, "clear", ["99"])  # not in the last sweep shown

    def put(self, subject, *paths, tag=None, **texts):
        """A commit that writes these files (a keyword's `__` stands for a dot, for the few whose text matters)"""
        for path, text in [(p, subject) for p in paths] + [(k.replace("__", "."), v) for k, v in texts.items()]:
            path = os.path.join(self.app, *path.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        self.git("add", "-A", "-f")
        self.git("commit", "-qm", subject)
        if tag:
            self.git("tag", tag)

    def package(self, **more):
        return json.dumps(dict({"name": "app", "version": "0.2.0"}, **more))

    def unreleased(self):
        return ctxtree.release_state(self.app)["since"]

    def test_a_commit_that_changes_nothing_that_ships_asks_for_no_release(self):
        self.put("release 0.2.0", "app.js", "lib/a.js", "lib/b.js", "page.html", "README.md", tag="v0.2.0",
                 package__json=self.package(files=["app.js", "./lib/", "*.html"], bin={"app": "app.js"}))
        self.put("chore: the contract", "promptwheel.config.json")
        self.put("ci: a time limit", ".github/workflows/test.yml")
        self.put("test: one more", "tests/a.js", "library/a.js")  # library/ only starts like lib/
        self.assertEqual(self.unreleased(), [])
        self.assertNotIn("release", [x["kind"] for x in self.run_sweep()["leaves"]])
        self.put("fix: the lib", "lib/a.js", "tests/a.js")  # one of its files ships
        self.put("docs: the readme", "README.md")           # npm packs it, listed or not
        self.put("feat: a page", "page.html")
        self.git("rm", "-q", "lib/a.js")
        self.git("commit", "-qm", "refactor: the lib goes")
        self.assertEqual(self.unreleased(), ["refactor: the lib goes", "feat: a page", "docs: the readme", "fix: the lib"])
        self.assertIn("4 commits since v0.2.0", " ".join(x["what"] for x in self.run_sweep()["leaves"]))

    def test_a_shipped_file_moved_out_of_the_package_still_asks_for_a_release(self):
        self.put("release 0.2.0", "lib/a.js", "lib/b.js", tag="v0.2.0", package__json=self.package(files=["lib"]))
        os.makedirs(os.path.join(self.app, "old"))
        self.git("mv", "lib/a.js", "old/a.js")
        self.git("commit", "-qm", "move it out")
        self.assertEqual(self.unreleased(), ["move it out"])

    def test_where_the_package_list_cannot_say_every_file_counts_but_ci(self):
        for i, (why, more, beside) in enumerate((
                ("no list", {}, []),
                ("private: nothing goes to npm", {"private": True, "files": ["app.js"]}, []),
                ("a listed folder that is built, not kept in git", {"files": ["app.js", "dist"]}, []),
                ("a program that is built", {"files": ["app.js"], "bin": "out/app.js"}, []),
                ("an Action, taken from the repository", {"files": ["app.js"]}, ["action.yml"]),
                ("another language beside it", {"files": ["app.js"]}, ["Cargo.toml"]))):
            with self.subTest(why):
                tag = "v0.%d.0" % (i + 2)
                self.put(tag, "app.js", *beside, tag=tag, package__json=self.package(**more))
                self.put("fix %d" % i, "src/a.ts")
                self.put("ci %d" % i, ".github/workflows/test.yml")
                self.assertEqual(self.unreleased(), ["fix %d" % i])
                for f in beside:  # the next case stands on its own
                    os.remove(os.path.join(self.app, f))

    def test_a_plugins_own_files_and_a_python_package_beside_npms_ship_too(self):
        self.put("release 0.2.0", "app.py", "plugin/hooks/register.ts", tag="v0.2.0",
                 package__json=self.package(files=["app.py"]))
        self.put("the plugin's hook", "plugin/hooks/register.ts")
        self.assertEqual(self.unreleased(), [])  # nothing says it is a plugin
        self.put("a marketplace", **{".claude-plugin/marketplace__json": json.dumps(
            {"plugins": [{"name": "app", "source": "./plugin"}, {"name": "far", "source": {"source": "github"}}]})})
        self.assertEqual(self.unreleased(), ["the plugin's hook"])
        self.put("a module", "more.py")
        self.assertEqual(self.unreleased(), ["the plugin's hook"])  # no Python package yet
        self.put("python too", "tests/test_app.py", pyproject__toml="[project]\nname = 'app'\n")
        self.put("a test", "tests/test_app.py")
        self.assertEqual(self.unreleased(), ["python too", "a module", "the plugin's hook"])

    def pull(self, n, subject, *paths, squash=False):
        """A pull request merged as GitHub does it: a branch of two commits and a merge, or one squashed commit"""
        if squash:
            return self.put("%s (#%d)" % (subject, n), *paths)
        self.git("checkout", "-q", "-b", "pr-%d" % n)
        self.put(subject, *paths)
        self.put(subject + ", again", *[p + ".more" for p in paths])
        self.git("checkout", "-q", "-")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #%d from o/pr-%d" % (n, n), "pr-%d" % n)

    def notes(self, text, name="CHANGES.md", **release):
        """The notes file as it stands in the working tree, and the release.json that names it"""
        for path, x in ((name, text), ("release.json", json.dumps(dict({"notes": name}, **release)))):
            with open(os.path.join(self.app, path), "w", encoding="utf-8", newline="\n") as f:
                f.write(x)

    def test_a_change_the_notes_say_no_reader_needs_asks_for_no_release(self):
        # 2026-12-30: copy-blocks' sweep asked for a release of two pull requests its changelog already covered
        self.put("release 0.2.0", "a.py", tag="v0.2.0")
        self.pull(9, "chore: the rules", "AGENTS.md")
        self.pull(13, "chore: the release file", "tools.json", squash=True)
        self.put("chore: a typo", "NOTES.md")
        typo = subprocess.run(["git", "-C", self.app, "rev-parse", "HEAD"], capture_output=True, text=True).stdout[:7]
        self.assertEqual(len(self.unreleased()), 4)
        self.notes("# Changes\n\n## Unreleased\n\n<!-- covers: #9, #13 -->\n\n## 0.2.0\n\n- First. (#1)\n")
        self.assertEqual(self.unreleased(), ["chore: a typo"])  # pushed with no pull request, and not named
        self.notes("# Changes\n\n## [Unreleased]\n\n<!-- covers: #9,\n  #13 (the lane's file)\n-->\n<!-- covers: %s -->\n" % typo)
        self.assertEqual(self.unreleased(), [])
        self.assertNotIn("release", [x["kind"] for x in self.run_sweep()["leaves"]])
        self.pull(14, "feat: a mark", "mark.py")  # named by none: it shows, and only it
        self.assertEqual(self.unreleased(), ["feat: a mark, again", "feat: a mark"])
        self.assertIn("2 commits since v0.2.0: feat: a mark, again; feat: a mark",
                      " ".join(x["what"] for x in self.run_sweep()["leaves"]))

    def test_only_a_covers_comment_under_unreleased_covers_a_change(self):
        self.put("release 0.2.0", "a.py", tag="v0.2.0")
        self.pull(12, "fix: the parser", "a.py", squash=True)
        covers = "<!-- covers: #12 -->\n"
        self.notes("# Changes\n\n## Unreleased\n\n" + covers)
        self.assertEqual(self.unreleased(), [])
        for why, text in (
                ("an older version's", "## Unreleased\n\n- A fix. (#12)\n\n## 0.2.0\n\n" + covers),
                ("no Unreleased heading", "# Changes\n\n" + covers),
                ("above the heading", "# Changes\n\n" + covers + "\n## Unreleased\n"),
                ("a comment that explains the rule", '## Unreleased\n\n<!-- name it in one that says "covers: #12". -->\n'),
                ("a heading that is a comment's own line", "<!-- as in\n## Unreleased\n-->\n\n" + covers),
                ("words a reader sees", "## Unreleased\n\ncovers: #12\n"),
                ("a comment never closed", "## Unreleased\n\n<!-- covers: #12\n"),
                ("other numbers", "## Unreleased\n\n<!-- covers: #1, #121, o/r#12, &#12; -->\n")):
            with self.subTest(why):
                self.notes(text)
                self.assertEqual(self.unreleased(), ["fix: the parser (#12)"])
        for why, release in (("no notes named", {"notes": None}), ("a notes file that isn't there", {"notes": "GONE.md"})):
            with self.subTest(why):
                self.notes("## Unreleased\n\n" + covers, **release)
                self.assertEqual(self.unreleased(), ["fix: the parser (#12)"])
        os.remove(os.path.join(self.app, "release.json"))
        self.assertEqual(self.unreleased(), ["fix: the parser (#12)"])

    def test_a_release_line_let_go_comes_back_for_new_commits_once_the_old_are_covered(self):
        # the line is let go by its id: by the number of commits alone, two new ones would read as the two let go
        def line():
            return next((x for x in self.run_sweep()["leaves"] if x["kind"] == "release"), None)
        self.put("release 0.2.0", "a.py", tag="v0.2.0")
        self.pull(9, "chore: the rules", "AGENTS.md")
        ctxtree.sweep_act(self.app, "clear", [line()["id"]])
        self.assertIsNone(line())
        self.notes("## Unreleased\n\n<!-- covers: #9 -->\n")
        self.assertIsNone(line())
        self.pull(10, "feat: a mark", "mark.py")
        self.assertIn("2 commits since v0.2.0", line()["what"])
        ctxtree.sweep_act(self.app, "clear", [line()["id"]])
        self.pull(11, "chore: more rules", "AGENTS.md")
        self.notes("## Unreleased\n\n<!-- covers: #9, #11 -->\n")
        self.assertIsNone(line())  # a covered change is no news

    def test_the_yard_shows_every_project_the_fullest_first(self):
        other = os.path.join(self.dir.name, "elsewhere", "app")  # a second project, by the same folder name
        os.makedirs(other)
        where = os.path.join(self.root, ctxtree.folder_key(os.path.abspath(other)))
        os.makedirs(where)
        e = dict(human("tidy the readme", 0), cwd=other)
        e["timestamp"] = iso(self.now - 600)
        write_session(os.path.join(where, "ffff6666.jsonl"), [e])
        y = ctxtree.sweep_yard(root=self.root, now=self.now, handoffs=self.handoffs, running={})
        names = [r["project"] for r in y["projects"]]
        self.assertEqual(len(names), 2)
        self.assertEqual(sorted(names), sorted([os.path.basename(self.dir.name) + os.sep + "app", "elsewhere" + os.sep + "app"]))
        self.assertGreater(y["projects"][0]["loose"], 0)  # the fullest first
        self.assertEqual(y["projects"][1]["loose"], 0)
        said = ctxtree.say_yard(y)
        self.assertIn("ctxtree sweep · every project · 2 with sessions in the last 14 days", said)
        self.assertIn("nothing to sweep in elsewhere" + os.sep + "app", said)
        self.assertIn("The fullest: " + y["projects"][0]["project"], said)

    def test_the_session_it_runs_in_is_not_counted_as_every_projects(self):
        from unittest import mock
        self.handoffs.append({"id": "h4", "to": "framework", "from": "zzzz9999", "from_name": "ctxtree", "at": self.now,
                              "title": "sent from the session this runs in, which is another project's"})
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "zzzz9999"}):
            r = self.run_sweep()
        self.assertNotIn("sent from the session this runs in", " ".join(x["what"] for x in r["leaves"]))

    def test_a_programs_runs_are_not_loose_ends(self):
        e = dict(human("classify the panes", 0), cwd=self.app, entrypoint="sdk-cli")
        e["timestamp"] = iso(self.now - 60 * 200)
        q = says("m1", "Want me to classify them again?", 0)
        q["timestamp"], q["entrypoint"] = iso(self.now - 60 * 180), "sdk-cli"
        write_session(os.path.join(self.where, "ffff7777.jsonl"), [e, q])
        r = self.run_sweep()
        self.assertFalse([x for x in r["leaves"] if "ffff7777" in x["what"]])

    def test_a_session_carried_on_in_another_is_not_a_loose_end(self):
        before = [x["what"][:8] for x in self.run_sweep()["leaves"] if x["kind"] in ("ask", "cooled")]
        self.assertEqual(sorted(before), ["aaaa1111", "dddd4444"])
        handed = {"type": "attachment", "timestamp": iso(self.now - 60 * 5), "attachment": {
            "type": "hook_additional_context", "hookEvent": "SessionStart",
            "content": ["This session continues session dddd4444 (~/app), folded by ctxtree when the user cleared it."]}}
        write_session(os.path.join(self.where, "abab0001.jsonl"), [handed, dict(human("carry on", 0), cwd=self.app)])
        write_session(os.path.join(self.where, "abab0002.jsonl"), [dict(human(  # picked up with ctxtree resume
            "Read /x/opening-aaaa1111.md first, all of it: it is a folded view of an earlier session in this folder "
            "(aaaa1111), whose work you are picking up.", 0), cwd=self.app)])
        after = [x["what"][:8] for x in self.run_sweep()["leaves"] if x["kind"] in ("ask", "cooled")]
        self.assertEqual(after, [])  # dddd4444 was folded and cleared, aaaa1111 resumed: both went on elsewhere

    def test_an_empty_field_says_so(self):
        for p in glob_paths(self.where):
            os.remove(p)
        r = ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=[], running={})
        self.assertEqual([x["kind"] for x in r["leaves"]], ["release", "path"])
        ctxtree.sweep_act(self.app, "mute", ["release", "path"])
        self.assertIn("🍂 nothing lying around here.", ctxtree.say_sweep(
            ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=[], running={})))

    def test_what_counts_as_a_question_left_for_the_user(self):
        for text in ("Want me to merge it?", "Say the word and I'll push.", "Tell me when it's done.", "It's your call.",
                     "Which do you prefer: the VM or a machine?", "Approve it, then tell me which way it went."):
            self.assertTrue(ctxtree.ASKS.search(text), text)
        for text in ("It's done, and every check passed.", "I told the framework; it says it will build it.",
                     "The question was answered by the owner."):
            self.assertFalse(ctxtree.ASKS.search(text), text)

    def test_a_question_with_a_short_sentence_after_it_is_left_for_the_user(self):
        p = os.path.join(self.where, "abab0003.jsonl")

        def ask(text):
            write_session(p, [dict(human("do the pass", 0), cwd=self.app), says("m1", text, 1)])
            return (ctxtree.last_ask(p) or (None,))[0]
        after = "Should it run by itself, or only when you ask? Until you say, it does one unit and stops."
        self.assertEqual(ask("The pass is done.\n\n" + after), after)
        self.assertIn(after[:60], " ".join(x["what"] for x in self.run_sweep()["leaves"] if x["kind"] == "ask"))
        self.assertEqual(ask("Still open:\n- **The pause:** stop pushes too? Nothing is built until you answer.\n- Not live yet."),
                         "- The pause: stop pushes too? Nothing is built until you answer.")
        self.assertEqual(ask("**Is it switched on?** If so, give it until 3.45 pm."),
                         "Is it switched on? If so, give it until 3.45 pm.")
        for text in ("Is it only for the Comet? No.", "Why now? Because the cache lapses.",       # it answers itself
                     "Should it wait? I'd say so.\n\nThe owner said yes, and it's built.",         # settled further on
                     "Which is it? The first run was slow. The second was not. Both are in the log.",  # no short tail
                     "The listing: https://example.com/p?d=ddr5 has it.", "It asks \"ready?\" and waits."):
            self.assertIsNone(ask(text), text)

    # What a cold session left open: it is listed with that, and only the person lets it go

    def cold(self, sid, hours, *rows, last="Done.", then=None, cwd=None, branch=None):
        """A session of 250k tokens, cold: a prompt (a first row that is words), its tool calls (name, input, output),
        then the agent's last words, `hours` ago; `then` is a prompt typed after them, which no one answered. Its
        tool calls were made in `cwd` (the project's folder, unless given), on `branch` where the log names one."""
        at = iso(self.now - 3600 * hours)
        words = [r for r in rows if isinstance(r, str)]
        out = [dict(human(words[0] if words else "do it", 0), cwd=self.app, timestamp=at)]
        row = dict({"cwd": cwd or self.app, "timestamp": at}, **({"gitBranch": branch} if branch else {}))
        for k, (name, args, body) in enumerate(r for r in rows if not isinstance(r, str)):
            out += [dict(use("c%d" % k, "u%d" % k, name, args, 0), **row), dict(result("u%d" % k, body, 0), timestamp=at)]
        end = dict(says("end", last, 0), timestamp=at)
        end["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": 250000,
                                                              "cache_creation_input_tokens": 0, "output_tokens": 10})
        out += [end] + ([dict(human(then, 0), cwd=self.app, timestamp=at)] if then else [])
        write_session(os.path.join(self.where, sid + ".jsonl"), out)
        return os.path.join(self.where, sid + ".jsonl")

    def cooled_leaf(self, r, sid):
        return next((x for x in r["leaves"] if x["kind"] == "cooled" and x["session"] == sid), None)

    def small(self, sid, hours, *rows, **more):
        """`cold`, with a window of 30k tokens: under the size a session is listed for by itself"""
        path = self.cold(sid, hours, *rows, **more)
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.replace("250000", "30000"))
        return path

    def test_a_small_ended_session_the_person_spoke_in_is_listed_when_something_is_left_open(self):
        left = "The parser is split.\n\nNot done: the tests for it."
        self.small("smal0001", 30, "split the parser", last=left)
        self.small("smal0002", 30, "split the lexer", last="Done.")             # nothing left open
        self.small("smal0003", 0.5, "split the printer", last=left)             # half an hour ago: not over yet
        self.small("smal0004", 30, "split it", last="Split. Want me to test it?")  # its question has a line of its own
        self.small("smal0005", 30, "go", last="Done.", then="what now")         # their last words were never answered
        path = self.small("smal0006", 30, "go", last="API Error: 500")          # no reply ever came: nothing was begun
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.replace("claude-opus-5-5", "<synthetic>"))
        r = self.run_sweep()
        ended = [x for x in r["leaves"] if x.get("ended")]
        self.assertEqual({x["session"] for x in ended}, {"smal0001", "smal0005"})
        x = self.cooled_leaf(r, "smal0001")
        self.assertTrue(x["what"].startswith('you last said "split the parser" in smal0001'), x["what"])
        self.assertIn("resume smal0001", x["play"])
        self.assertEqual([v["kind"] for v in x["left"]], ["reply"])
        self.assertIn('"what now"', self.cooled_leaf(r, "smal0005")["what"])
        self.assertEqual([v["kind"] for v in self.cooled_leaf(r, "smal0005")["left"]], ["turn"])
        self.assertEqual(len([v for v in r["leaves"] if v.get("session") == "smal0004"]), 1)
        # above the sessions listed for their size, though dddd4444 is the newer
        yours = [v.get("session") for v in r["leaves"] if v["who"] == "you"]
        self.assertLess(yours.index("smal0001"), yours.index("dddd4444"))
        self.assertIn("left open: its last reply says something is left", ctxtree.say_sweep(r))
        # one still open somewhere has not ended
        r = ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=self.handoffs,
                          running={"smal0001": {"session": "smal0001", "cwd": self.app, "state": "done"}})
        self.assertIsNone(self.cooled_leaf(r, "smal0001"))

    def test_only_the_persons_own_words_list_a_small_session(self):
        left = "Not done: the tests."
        queue = "runwatch queue: this conversation was started for one handoff in this project."
        self.small("smal0011", 30, queue, last=left)
        self.small("smal0012", 30, "Below is a folded view of an earlier session in this folder (0abc1234).", last=left)
        self.small("smal0013", 30, ctxtree.FOLDED + " Nothing of it is lost.", last=left)
        for sid, row in (("smal0014", {"origin": {"kind": "peer"}, "isMeta": True}),
                         ("smal0015", {"origin": {"kind": "task-notification"}})):
            path = self.small(sid, 30, "the tests failed", last=left)
            with open(path) as f:
                rows = [json.loads(x) for x in f]
            rows[0].update(row)
            write_session(path, rows)
        r = self.run_sweep()
        self.assertEqual([x["session"] for x in r["leaves"] if x.get("ended")], [])
        # the person joins one: their words are said, not the queue's
        path = os.path.join(self.where, "smal0011.jsonl")
        with open(path) as f:
            rows = [json.loads(x) for x in f]
        write_session(path, rows[:1] + [dict(rows[0], message={"role": "user", "content": "and the icon too"})] + rows[1:])
        self.assertIn('you last said "and the icon too"', self.cooled_leaf(self.run_sweep(), "smal0011")["what"])

    def test_a_small_session_whose_open_things_are_carried_elsewhere_is_not_listed(self):
        self.small("smal0021", 30, "split the parser", last="Not done: the tests.")
        self.assertIsNotNone(self.cooled_leaf(self.run_sweep(), "smal0021"))
        self.handoffs.append({"id": "h9", "to": "app", "from": "smal0021", "at": self.now, "title": "The tests"})
        self.assertIsNone(self.cooled_leaf(self.run_sweep(), "smal0021"))
        # a branch goes with its pull request only as far as origin holds it
        lead = lambda kind: {"kind": kind, "key": kind, "what": kind, "path": "/r", "ref": "HEAD"}
        for unpushed, kinds in (("0\n", []), ("2\n", ["branch"]), (None, ["branch"])):
            got = ctxtree.left_loose("s", [lead("branch"), lead("pr"), lead("reply")], [], lambda *a, n=unpushed: n)
            self.assertEqual([v["kind"] for v in got], kinds)
        dirty = ctxtree.left_loose("s", [lead("worktree"), lead("pr")], [], lambda *a: "0\n")
        self.assertEqual([v["kind"] for v in dirty], ["worktree"])  # no pull request holds what isn't committed

    def test_a_quick_sweep_leaves_small_sessions_logs_for_later_once_its_time_is_spent(self):
        from unittest import mock
        self.small("smal0031", 30, "split the parser", last="Not done: the tests.")
        quick = lambda: ctxtree.sweep(self.app, root=self.root, now=self.now, handoffs=[], running={}, quick=True)
        with mock.patch.object(ctxtree, "QUICK_READ", 0):
            self.assertIsNone(self.cooled_leaf(quick(), "smal0031"))
            self.assertIsNotNone(self.cooled_leaf(self.run_sweep(), "smal0031"))  # a whole sweep reads it, and keeps it
            self.assertIsNotNone(self.cooled_leaf(quick(), "smal0031"))

    def test_a_cold_session_that_left_nothing_says_so_and_is_let_go_as_before(self):
        r = self.run_sweep()
        x = self.cooled_leaf(r, "dddd4444")  # ended on an answer five hours ago: listed for a day
        self.assertEqual((x["left"], x["unread"], x["name"]), ([], [], "let dddd4444 go"))
        self.assertRegex(x["play"], r"^nothing left open: pick it up folded.*, or let it go$")
        self.assertIn("→ nothing left open: pick it up folded", ctxtree.say_sweep(r))
        self.cold("mmmm0001", 30)  # and one a day old goes by itself
        r = self.run_sweep()
        self.assertIsNone(self.cooled_leaf(r, "mmmm0001"))
        self.assertEqual(r["let_go"], 1)
        self.assertIn("1 cold session let go by itself (ended on an answer; folded, or a day old), with nothing left open",
                      ctxtree.say_sweep(r))
        json.dumps(r)  # a tool reads it as JSON

    def test_a_cold_session_that_left_a_worktree_dirty_is_listed_with_it_and_never_let_go_by_itself(self):
        import subprocess
        wt = os.path.join(os.path.realpath(self.dir.name), "wt-health")
        self.git("worktree", "add", "-q", wt, "-b", "feat/health")
        file = os.path.join(wt, "health.py")
        with open(file, "w") as f:
            f.write("one\ntwo\nthree\n")
        self.cold("jjjj0001", 30, ("Write", {"file_path": file, "content": "one\ntwo\nthree\n"}, "written"))
        self.cold("jjjj0002", 30)  # as old, and it left nothing
        r = self.run_sweep()
        x = self.cooled_leaf(r, "jjjj0001")  # ended on an answer more than a day ago: it would have gone by itself
        self.assertEqual([v["kind"] for v in x["left"]], ["worktree"])
        self.assertIn("1 uncommitted file (3 lines) in ", x["left"][0]["what"])
        self.assertTrue(x["left"][0]["what"].endswith("wt-health"))
        self.assertIn(", or hand off what's open: 1 uncommitted file (3 lines) in ", x["play"])
        self.assertNotIn("let it go", x["play"])
        self.assertEqual(x["name"], "hand off what jjjj0001 left open")
        self.assertIsNone(self.cooled_leaf(r, "jjjj0002"))
        self.assertEqual(r["let_go"], 1)
        said = ctxtree.say_sweep(r)  # the terminal: each lead on a line of its own, then what to do
        self.assertIn("\n      left open: 1 uncommitted file (3 lines) in ", said)
        self.assertRegex(said, r"\n      → pick it up folded[^\n]*, or hand off what's open\n")
        # committed there: what's left is the commit main doesn't hold
        there = lambda *a: subprocess.run(["git", "-C", wt, "-c", "user.email=t@example.com", "-c", "user.name=t", "-c",
                                           "commit.gpgsign=false", *a], capture_output=True, text=True, check=True)
        there("add", "-A")
        there("commit", "-qm", "health")
        x = self.cooled_leaf(self.run_sweep(), "jjjj0001")
        self.assertEqual([(v["kind"], v["what"]) for v in x["left"]],
                         [("branch", "1 commit on feat/health that main doesn't hold")])
        # merged: nothing is left, and it goes by itself
        self.git("merge", "-q", "--no-ff", "feat/health", "-m", "merge health")
        r = self.run_sweep()
        self.assertIsNone(self.cooled_leaf(r, "jjjj0001"))
        self.assertEqual(r["let_go"], 2)

    def test_a_worktree_its_own_command_made_is_its_own_whatever_it_did_there(self):
        wt = os.path.join(os.path.realpath(self.dir.name), "wt-made")
        self.git("worktree", "add", "-q", wt, "-b", "feat/made")
        with open(os.path.join(wt, "new.py"), "w") as f:
            f.write("x\n")
        self.cold("rrrr0001", 30, ("Bash", {"command": "W=%s; git worktree add -q \"$W\" -b feat/made && cd \"$W\" && echo x > new.py" % wt}, ""))
        self.cold("rrrr0002", 30, ("Bash", {"command": "git worktree list"}, wt))  # it only looked
        r = self.run_sweep()
        self.assertIn("1 uncommitted file (1 line) in ", self.cooled_leaf(r, "rrrr0001")["left"][0]["what"])
        self.assertIsNone(self.cooled_leaf(r, "rrrr0002"))

    def test_in_a_shared_checkout_only_the_files_it_edited_are_its_own(self):
        mine, theirs = os.path.join(self.app, "mine.py"), os.path.join(self.app, "theirs.py")
        for p in (mine, theirs):
            with open(p, "w") as f:
                f.write("x\n")
        self.cold("pppp0001", 30, ("Edit", {"file_path": mine, "old_string": "", "new_string": "x"}, "ok"))
        self.cold("pppp0002", 30, ("Bash", {"command": "ls"}, "mine.py theirs.py"))
        r = self.run_sweep()
        self.assertEqual([v["kind"] for v in self.cooled_leaf(r, "pppp0001")["left"]], ["worktree"])
        self.assertIn("1 uncommitted file (1 line) in ", self.cooled_leaf(r, "pppp0001")["left"][0]["what"])
        self.assertIsNone(self.cooled_leaf(r, "pppp0002"))
        self.assertEqual(r["let_go"], 1)

    def test_a_branch_its_own_command_made_is_left_open_while_main_lacks_its_commits(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.git("commit", "-q", "--allow-empty", "-m", "wip")
        self.git("checkout", "-q", "-")
        self.cold("qqqq0001", 30, ("Bash", {"command": "git checkout -b feat/x && git commit -qm wip --allow-empty"}, ""))
        self.cold("qqqq0002", 30, ("Bash", {"command": "git log --oneline feat/x"}, "abc wip"))  # it only read the branch
        r = self.run_sweep()
        self.assertEqual([(v["kind"], v["key"], v["what"]) for v in self.cooled_leaf(r, "qqqq0001")["left"]],
                         [("branch", "branch:feat/x", "1 commit on feat/x that main doesn't hold")])
        self.assertIsNone(self.cooled_leaf(r, "qqqq0002"))

    def test_a_pull_request_it_opened_is_left_open_until_main_holds_its_merge(self):
        self.git("remote", "add", "origin", "https://github.com/o/app.git")
        log = self.cold("kkkk0001", 30, ("Bash", {"command": "git push -u origin feat/x && gh pr create --fill"},
                                         "https://github.com/o/app/pull/7\n"))
        self.assertEqual(ctxtree.touched(log)["prs"], ["https://github.com/o/app/pull/7"])
        x = self.cooled_leaf(self.run_sweep(), "kkkk0001")
        self.assertEqual([(v["kind"], v["url"]) for v in x["left"]], [("pr", "https://github.com/o/app/pull/7")])
        self.assertEqual(x["left"][0]["what"], "its pull request #7 is not merged into main, as this checkout last fetched it")
        self.git("commit", "-q", "--allow-empty", "-m", "Merge pull request #7 from o/feat/x")
        r = self.run_sweep()
        self.assertIsNone(self.cooled_leaf(r, "kkkk0001"))
        self.assertEqual(r["let_go"], 1)
        # one in a repository with no checkout among what it touched can't be read: it stays, and says so
        self.cold("kkkk0002", 30, ("Bash", {"command": "gh pr create --fill -R o/else"}, "https://github.com/o/else/pull/3\n"))
        x = self.cooled_leaf(self.run_sweep(), "kkkk0002")
        self.assertEqual((x["left"], x["unread"]),
                         ([], ["pull request #3 (no checkout of o/else is among what it touched)"]))
        self.assertIn("what it left open isn't known (couldn't read: pull request #3 ", x["play"])

    def test_an_open_handoff_it_ran_or_one_for_it_is_left_open(self):
        self.cold("llll0001", 30, "runwatch queue: this conversation was started for one handoff. Read it: "
                                  "`~/.local/bin/runwatch handoff show abcdef12`.")
        self.cold("llll0002", 30)
        frm = {"from": "ffff0000", "from_name": "framework", "at": self.now - 7200}
        self.handoffs += [dict(frm, id="abcdef123456", to="other", target="ffff0000", title="Take over health"),
                          dict(frm, id="h9", to="app", target="llll0002", title="One for that session")]
        r = self.run_sweep()
        self.assertEqual([(v["kind"], v["what"], v["handoff"]) for v in self.cooled_leaf(r, "llll0001")["left"]],
                         [("handoff", 'a handoff it ran is still open: "Take over health"', "abcdef123456")])
        self.assertEqual(self.cooled_leaf(r, "llll0002")["left"][0]["what"],
                         'a handoff for it is still open: "One for that session"')
        self.assertEqual(r["let_go"], 0)
        self.handoffs = self.handoffs[:-2]  # both closed since: nothing is left, and they go
        self.assertEqual(self.run_sweep()["let_go"], 2)

    def test_a_queue_conversation_that_handed_its_work_on_is_let_go_and_no_other_is(self):
        queue = ("runwatch queue: this conversation was started for one handoff in this project, written 1 day ago. Read "
                 "it: `~/.local/bin/runwatch handoff show %s`. When it's done, run `~/.local/bin/runwatch handoff done %s`.")
        left = "Merged.\n\nNot done: the docs, in a fresh handoff."
        run = lambda command, out="": ("Bash", {"command": command}, out)
        done = run("~/.local/bin/runwatch handoff done abcdef12")

        def one(sid, *rows, opening=queue % ("abcdef12", "abcdef12"), hours=30, **more):
            return self.cold(sid, hours, opening, *rows, **dict({"last": left}, **more))

        def rewrite(path, change):
            with open(path) as f:
                rows = [json.loads(x) for x in f]
            write_session(path, change(rows))
        # let go: at once, however its command names runwatch, and whatever a session or a notice told it
        one("qqqq0001", done)
        one("qqqq0002", run("R=~/.local/bin/runwatch\ncd /tmp && $R handoff done abcdef1234567890 2>&1 | tail -1"), hours=5)
        for sid, row in (("qqqq0003", {"origin": {"kind": "peer"}, "isMeta": True}),
                         ("qqqq0004", {"origin": {"kind": "task-notification"}})):
            rewrite(one(sid, done), lambda rows, row=row: rows[:1] + [
                dict(rows[0], message={"role": "user", "content": "the tests failed"}, **row)] + rows[1:])
        # listed: each lacks one thing
        one("rrrr0001")                                                                    # it never closed its handoff
        one("rrrr0002", run("~/.local/bin/runwatch handoff done 99999999"))                # it closed another
        one("rrrr0003", run("~/.local/bin/runwatch queue done abcdef12 --not-mine 'its own'"))  # it gave it back
        one("rrrr0004", run("echo 'then run: runwatch handoff done abcdef12'"))            # it only named the command
        one("rrrr0005", done, opening="take up handoff abcdef12")                          # the person started it
        one("rrrr0006", done, opening="runwatch queue: this conversation was started for one sweep in this project.")
        rewrite(one("rrrr0007", done), lambda rows: rows[:1] + [                           # the person wrote in it
            dict(rows[0], message={"role": "user", "content": "and the icon too"})] + rows[1:])
        rewrite(one("rrrr0008", done), lambda rows: [                                      # its command failed
            dict(e, message=dict(e["message"], content=[dict(x, is_error=True) if x.get("type") == "tool_result" else x
                                                        for x in e["message"]["content"]]))
            if isinstance(e["message"]["content"], list) else e for e in rows])
        one("rrrr0009", done, last="Merged. Want me to do the docs too?")                  # a question hangs
        one("rrrr0010", done, then="and now?")                                             # its last turn never finished
        file = os.path.join(self.app, "docs.md")
        with open(file, "w") as f:
            f.write("one\n")
        one("rrrr0011", ("Write", {"file_path": file, "content": "one\n"}, "written"), done)  # it left a file uncommitted
        one("rrrr0012", run("gh pr create --fill -R o/else", "https://github.com/o/else/pull/3\n"), done)  # can't be read
        # a session `ctxtree resume` opened with a queue conversation's folded view, which quotes its first message
        one("rrrr0014", done, opening="Below is a folded view of an earlier session in this folder (0abc1234).\n\n" +
            queue % ("abcdef12", "abcdef12"))
        # nothing left open at all: as any session, listed for its first day
        one("rrrr0013", done, last="Done.", hours=5)
        r = self.run_sweep()
        listed = sorted(x["session"] for x in r["leaves"] if x["kind"] == "cooled" and x["session"][:4] in ("qqqq", "rrrr"))
        self.assertEqual(listed, ["rrrr%04d" % n for n in range(1, 15)])
        self.assertEqual((r["handed_on"], r["let_go"]), (4, 0))
        self.assertEqual({v["kind"] for v in self.cooled_leaf(r, "rrrr0011")["left"]}, {"reply", "worktree"})
        self.assertIn("4 conversations of runwatch's queue let go by itself (closed its handoff; only its last reply says "
                      "what is left)", ctxtree.say_sweep(r))
        # its handoff is open again, or whether it is can't be read: each is listed
        self.handoffs.append({"id": "abcdef1234567890", "to": "other", "target": "ffff0000", "from": "ffff0000",
                              "from_name": "framework", "at": self.now - 7200, "title": "Take over health"})
        self.assertIsNotNone(self.cooled_leaf(self.run_sweep(), "qqqq0001"))
        self.handoffs = ctxtree.Unread()
        r = self.run_sweep()
        self.assertIsNotNone(self.cooled_leaf(r, "qqqq0001"))
        self.assertEqual(r["handed_on"], 0)

    def test_a_last_reply_that_says_something_is_left_keeps_it_listed(self):
        self.cold("oooo0001", 30, last="Fixed, and the tests pass.\n\n- **Not tested:** the Windows path. I can't run it here.")
        self.cold("oooo0002", 30, last="The fix is merged. It is not released yet; it rides the next release.")
        self.cold("oooo0003", 30, last="One that waits on you is now listed under yours.")  # it describes: nothing is left
        r = self.run_sweep()
        self.assertEqual([(v["kind"], v["what"]) for v in self.cooled_leaf(r, "oooo0001")["left"]],
                         [("reply", 'its last reply says something is left: "Not tested: the Windows path."')])
        self.assertEqual(self.cooled_leaf(r, "oooo0002")["left"][0]["what"],
                         'its last reply says something is left: "It is not released yet; it rides the next release."')
        self.assertIsNone(self.cooled_leaf(r, "oooo0003"))
        self.assertEqual(r["let_go"], 1)

    def test_what_cannot_be_read_lets_nothing_go_by_itself(self):
        from unittest import mock
        self.cold("nnnn0001", 30)
        self.assertEqual(self.run_sweep()["let_go"], 1)
        with mock.patch.object(ctxtree, "git_out", return_value=None):  # git is gone, or says no
            r = self.run_sweep()
        x = self.cooled_leaf(r, "nnnn0001")
        self.assertEqual((r["let_go"], x["left"], len(x["unread"])), (0, [], 1))
        self.assertTrue(x["unread"][0].startswith("git in "))
        self.assertIn("; what it left open isn't known (couldn't read: git in ", x["play"])
        self.assertTrue(x["play"].endswith(", so it stays until you let it go"))
        self.assertIn("\n      couldn't read: git in ", ctxtree.say_sweep(r))
        self.handoffs = ctxtree.Unread()  # runwatch is here and didn't answer
        r = self.run_sweep()
        self.assertEqual((r["let_go"], self.cooled_leaf(r, "nnnn0001")["unread"]),
                         (0, ["the handoffs (runwatch didn't answer)"]))
        os.remove(os.path.join(self.where, "nnnn0001.jsonl"))  # and a log that is gone is no session at all
        self.assertIsNone(self.cooled_leaf(self.run_sweep(), "nnnn0001"))

    def test_a_cold_session_let_go_comes_back_only_for_something_new_left_open(self):
        r = self.run_sweep()
        ctxtree.remember_sweep(r)
        x = self.cooled_leaf(r, "dddd4444")
        self.assertIn("Let go of 1", ctxtree.sweep_act(self.app, "clear", [str(x["n"])]))
        self.assertIsNone(self.cooled_leaf(self.run_sweep(), "dddd4444"))
        # a handoff for it opens: that wasn't there when the person let the session go
        self.handoffs.append({"id": "h9", "to": "app", "target": "dddd4444", "from": "ffff0000", "from_name": "framework",
                              "at": self.now, "title": "One more thing"})
        r = self.run_sweep()
        x = self.cooled_leaf(r, "dddd4444")
        self.assertEqual([v["key"] for v in x["left"]], ["handoff:h9"])
        ctxtree.remember_sweep(r)
        said = ctxtree.sweep_act(self.app, "clear", [str(x["n"])])  # letting it go says what it left, and keeps it
        self.assertIn('\n      it left open: a handoff for it is still open: "One more thing"', said)
        self.assertEqual(ctxtree.sweep_state(self.app)["cleared"][x["id"]]["leads"], ["handoff:h9"])
        self.assertIsNone(self.cooled_leaf(self.run_sweep(), "dddd4444"))  # let go with that seen: it stays away
        # one let go before leads were read was shown only how it ended: anything else it left brings it back,
        st = ctxtree.sweep_state(self.app)
        del st["cleared"][x["id"]]["leads"]
        ctxtree.save_sweep(self.app, st)
        self.assertIsNotNone(self.cooled_leaf(self.run_sweep(), "dddd4444"))
        # and a turn that never finished does not: that much was plain then
        self.cold("ssss0001", 30, then="and the tests?")
        hung = self.cooled_leaf(self.run_sweep(), "ssss0001")
        self.assertEqual([v["what"] for v in hung["left"]], ["its last turn never finished"])
        st = ctxtree.sweep_state(self.app)
        st["cleared"][hung["id"]] = {"at": self.now, "what": hung["what"]}
        ctxtree.save_sweep(self.app, st)
        self.assertIsNone(self.cooled_leaf(self.run_sweep(), "ssss0001"))

    def test_what_a_log_says_it_touched_is_read_once_and_kept(self):
        from unittest import mock
        log = self.cold("tttt0001", 30, ("Edit", {"file_path": os.path.join(self.app, "a.py")}, "ok"))
        with mock.patch.object(ctxtree, "touched", wraps=ctxtree.touched) as read:
            with disk_watched() as did:
                self.run_sweep()
            left = ctxtree.left_file(self.app)
            self.assertEqual(did[-2:], [("sync", os.path.getsize(left)), ("move", os.path.basename(left))])
            first = read.call_count
            self.run_sweep()
            self.assertEqual(read.call_count, first)  # every cold log was read the first time, none again
            os.utime(log, (self.now, self.now - 5))  # the log changed: read again
            self.run_sweep()
            self.assertEqual(read.call_count, first + 1)
        self.assertGreater(first, 0)

    # From the review of this change: each a way a session that left something could have read as having left nothing

    def beside(self, name="lib"):
        """A second repository beside the project's, with one commit: (its folder, git run in it)"""
        import subprocess
        there = os.path.join(os.path.realpath(self.dir.name), name)
        os.makedirs(there)
        git = lambda *a: subprocess.run(["git", "-C", there, "-c", "user.email=t@example.com", "-c", "user.name=t", "-c",
                                         "commit.gpgsign=false", *a], capture_output=True, text=True, check=True)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "first")
        return there, git

    def test_commits_in_another_repository_it_worked_in_are_left_open(self):
        lib, git = self.beside()
        for b in ("feat/made", "feat/said", "feat/quiet"):
            git("checkout", "-q", "-b", b)
            git("commit", "-q", "--allow-empty", "-m", "wip")
        git("checkout", "-q", "-b", "feat/read")  # what is checked out there, holding nothing more
        # a branch its own command made there, from the project's folder: the row's folder never names that repository
        self.cold("uuuu0001", 30, ("Bash", {"command": "cd %s && git checkout -q -b feat/made && git commit -qm wip" % lib}, ""))
        # one it only committed on, which no command names: git's own word for the commit names it
        self.cold("uuuu0002", 30, ("Bash", {"command": "git -C '%s' commit -m wip --allow-empty" % lib}, "[feat/said 1a2b3c4] wip\n"))
        # a quiet commit on a branch that was there: what that checkout's HEAD holds is the lead
        self.cold("uuuu0003", 30, ("Bash", {"command": "cd \"%s\" && git add -A && git commit -qm wip" % lib}, ""))
        self.cold("uuuu0004", 30, ("Bash", {"command": "cd %s && git log --oneline -3" % lib}, "abc wip"))  # it only read there
        git("checkout", "-q", "feat/quiet")
        r = self.run_sweep()
        for sid, branch in (("uuuu0001", "feat/made"), ("uuuu0002", "feat/said"), ("uuuu0003", "feat/quiet")):
            leads = [v for v in self.cooled_leaf(r, sid)["left"] if " on %s " % branch in v["what"]]
            self.assertEqual([(v["kind"], v["path"]) for v in leads], [("branch", lib)], sid)
            self.assertRegex(leads[0]["what"], r"^\d commits? on %s that main doesn't hold in .*lib$" % branch)
        self.assertEqual(len(self.cooled_leaf(r, "uuuu0003")["left"]), 1)
        self.assertIsNone(self.cooled_leaf(r, "uuuu0004"))
        self.assertEqual(r["let_go"], 1)
        # a quiet commit there says no more than that it was there: with a branch checked out that holds nothing of
        # its own, nothing is left by it
        git("checkout", "-q", "main" if "main" in git("branch", "--format=%(refname:short)").stdout.split() else "master")
        self.assertIsNone(self.cooled_leaf(self.run_sweep(), "uuuu0003"))

    def test_a_branch_whose_worktree_is_gone_is_still_left_open(self):
        gone = os.path.join(self.app, ".claude", "worktrees", "gone")
        self.git("worktree", "add", "-q", gone, "-b", "feat/gone")
        self.git("-C", gone, "commit", "-q", "--allow-empty", "-m", "wip")
        self.git("worktree", "remove", "--force", gone)
        # no command of its own made the worktree or names the branch: the log's rows say where it was, and on what
        self.cold("wwww0001", 30, ("Bash", {"command": "python3 -m pytest -q"}, "1 passed"), cwd=gone, branch="feat/gone")
        self.cold("wwww0002", 30, ("Bash", {"command": "python3 -m pytest -q"}, "1 passed"), branch="feat/gone")  # in a folder still there
        r = self.run_sweep()
        self.assertEqual([(v["kind"], v["what"]) for v in self.cooled_leaf(r, "wwww0001")["left"]],
                         [("branch", "1 commit on feat/gone that main doesn't hold")])
        self.assertIsNone(self.cooled_leaf(r, "wwww0002"))

    def test_a_file_it_edited_is_its_own_under_another_spelling_or_a_new_name(self):
        os.makedirs(os.path.join(self.app, "src"))
        for name in ("src/mod.py", "old.py"):
            with open(os.path.join(self.app, name), "w") as f:
                f.write("x\n")
        self.git("add", "old.py")
        self.git("commit", "-qm", "old")
        self.git("mv", "old.py", "new.py")  # renamed after it edited it, and not committed
        self.cold("xxxx0001", 30, ("Write", {"file_path": os.path.join(self.app, "SRC", "Mod.py"), "content": "x\n"}, "ok"))
        self.cold("xxxx0002", 30, ("Edit", {"file_path": os.path.join(self.app, "old.py"), "old_string": "", "new_string": "x"}, "ok"))
        r = self.run_sweep()
        for sid in ("xxxx0001", "xxxx0002"):
            self.assertRegex(self.cooled_leaf(r, sid)["left"][0]["what"], r"^1 uncommitted file(?: \(1 line\))? in ", sid)
        self.assertEqual(ctxtree.status_rows(" M a.py\0R  new.py\0old.py\0?? b/\0"), [("a.py", None), ("new.py", "old.py"), ("b/", None)])
        from unittest import mock
        with mock.patch.object(ctxtree.os.path, "relpath", side_effect=ValueError("path is on mount 'D:'")):
            self.assertIsNone(ctxtree.path_in("D:\\repo\\a.py", "C:\\repo"))  # another drive: not in it, and no crash

    def test_a_branch_named_late_in_a_long_command_is_still_its_own(self):
        self.git("checkout", "-q", "-b", "feat/far")
        self.git("commit", "-q", "--allow-empty", "-m", "wip")
        self.git("checkout", "-q", "-")
        long = "cat > /tmp/notes.txt <<'EOF'\n%s\nEOF\ngit checkout -q -b feat/far && git commit -qm wip" % ("words " * 2000)
        log = self.cold("yyyy0001", 30, ("Bash", {"command": long}, ""))
        self.assertLess(len(ctxtree.touched(log)["made"][0]), 5000)  # kept short, with the part that names it
        self.assertEqual([v["what"] for v in self.cooled_leaf(self.run_sweep(), "yyyy0001")["left"]],
                         ["1 commit on feat/far that main doesn't hold"])

    def test_a_log_that_names_more_than_is_kept_is_not_read_as_the_whole_of_it(self):
        log = self.cold("zzzz0001", 30, *[("Bash", {"command": "git push origin b%d" % k}, "") for k in range(401)])
        self.assertEqual(ctxtree.touched(log)["cut"], ["made"])
        r = self.run_sweep()
        x = self.cooled_leaf(r, "zzzz0001")
        self.assertEqual((r["let_go"], x["left"], x["unread"]), (0, [], ["all of its log (it names more than the sweep keeps)"]))

    def test_where_no_branch_is_plainly_main_nothing_reads_as_merged(self):
        self.git("branch", "-m", "work")  # no origin names a default branch, and neither is a usual name for one
        git = ctxtree.Trees()
        self.assertEqual(git.mains(self.app), ("work", ["work"], ["work"]))  # the only branch there is: that's it
        self.git("branch", "feat/a")
        self.assertIsNone(ctxtree.Trees().mains(self.app))
        self.cold("aaab0001", 30)
        r = self.run_sweep()
        x = self.cooled_leaf(r, "aaab0001")
        self.assertEqual(r["let_go"], 0)
        self.assertEqual(len(x["unread"]), 1)
        self.assertRegex(x["unread"][0], r"^git in .*app \(which branch is its main\)$")
        self.git("branch", "-m", "work", "develop")  # a usual name
        self.assertEqual(ctxtree.Trees().mains(self.app), ("develop", ["develop"], ["develop", "feat/a"]))
        self.assertEqual(self.run_sweep()["let_go"], 1)
        new = os.path.join(os.path.realpath(self.dir.name), "new")  # a repository with no branch yet holds no commit
        os.makedirs(new)
        self.git("-C", new, "init", "-q")
        self.assertEqual(ctxtree.Trees().mains(new), ("", [], []))

    def test_a_pull_request_number_in_a_same_named_repository_of_another_owner_is_not_taken_for_merged(self):
        self.git("remote", "add", "origin", "git@github.com:me/app.git")
        self.git("commit", "-q", "--allow-empty", "-m", "Merge pull request #7 from me/fix/own")  # the fork's own #7
        self.git("commit", "-q", "--allow-empty", "-m", "Merge pull request #8 from up/feat/x")  # up's, as up merged it
        self.git("commit", "-q", "--allow-empty", "-m", "a squash, whose subject names no owner (#9)")
        made = lambda n: ("Bash", {"command": "gh pr create --fill"}, "https://github.com/up/app/pull/%d\n" % n)
        for k, n in enumerate((7, 8, 9, 10)):
            self.cold("bbbc000%d" % k, 30, made(n))
        r = self.run_sweep()
        for k in (0, 2):  # a #7 and a #9 are in main's log, and nothing says they are up's
            x = self.cooled_leaf(r, "bbbc000%d" % k)
            self.assertEqual(x["left"], [])
            self.assertRegex(x["unread"][0], r"^pull request #[79] \(the checkout in .*app is of another owner's app, and its main "
                                             r"holds a #[79] that could be either's\)$")
        self.assertIsNone(self.cooled_leaf(r, "bbbc0001"))  # merged from up's own branch: up's, whoever owns the checkout
        self.assertEqual(self.cooled_leaf(r, "bbbc0003")["left"][0]["what"],
                         "its pull request #10 is not merged into main, as this checkout last fetched it")
        self.assertEqual(r["let_go"], 1)

    def test_runwatch_that_answers_with_anything_but_its_list_has_not_answered(self):
        import sys
        from unittest import mock

        class Ran:
            def __init__(self, out, code):
                self.stdout, self.returncode = out, code
        with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable):
            for out, code, unread in (('{"handoffs": [{"id": "h"}]}', 0, False), ('[{"id": "h"}]', 0, False),
                                      ('{"handoffs": []}', 0, False), ('{"error": "the store is locked"}', 0, True),
                                      ('{"handoffs": []}', 1, True), ('"no"', 0, True), ("", 0, True)):
                with mock.patch.object(ctxtree.subprocess, "run", return_value=Ran(out, code)):
                    got = ctxtree.handoffs_now()
                self.assertEqual((isinstance(got, ctxtree.Unread), len(got)), (unread, 0 if unread or out.endswith("[]}") else 1), out)

    def test_sweep_respects_runwatch_snooze_and_wake(self):
        from unittest import mock
        rows = [{"id": "trip", "state": "snoozed", "snoozed": {"until": None}},
                {"id": "later", "state": "snoozed"}, {"id": "old", "snoozed": {"until": 123}},
                {"id": "wake", "state": "new", "snoozed": None}, {"id": "legacy"}]
        with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable), \
                mock.patch.object(ctxtree.subprocess, "run", return_value=mock.Mock(
                    stdout=json.dumps({"handoffs": rows}), returncode=0)):
            self.assertEqual([r["id"] for r in ctxtree.handoffs_now()], ["wake", "legacy"])

    def test_sweep_does_not_count_its_own_reminder(self):
        import hashlib
        from unittest import mock
        sid = "a2345678-1234-1234-1234-123456789abc"
        note = (f"---\nhandoff: {sid}\nfrom: framework\nasks: {sid}\n"
                "done-when: ctxtree sweep shows none of the agent's moves left in my-app\n---\n"
                "# 2 of your moves wait in my-app (the oldest 8 days): run /ctxtree:sweep and clear what's yours\n\n"
                "Sent by chew's flow, once a day at most, so the owner need not kick each session himself "
                "(his words, 2026-01-01: \"keep going\").\n")
        path = os.path.join(self.dir.name, "note-my-app-loose-ends-2026-01-02.md")

        def remaining(body=note, **changes):
            with open(path, "wb") as f:
                f.write(body.encode())
            item = dict(path=path, hash=hashlib.sha256(body.encode()).hexdigest()[:12], to=sid, target=sid)
            item.update(changes)
            with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable), \
                    mock.patch.object(ctxtree.subprocess, "run", return_value=mock.Mock(
                        stdout=json.dumps({"handoffs": [item, {"id": "real"}]}), returncode=0)):
                return ctxtree.handoffs_now()

        self.assertEqual(remaining(), [{"id": "real"}])
        self.assertEqual(remaining(note.replace("\n", "\r\n")), [{"id": "real"}])
        for changed in (note + "Also fix the build.\n", note.replace("framework", "someone"),
                        note.replace("in my-app", "in other", 1), note.replace("asks: ", "asks: person\nasks: "),
                        note.replace("clear what's yours", "fix all issues"), note + " " * 4200 + "and release"):
            self.assertEqual(len(remaining(changed)), 2)
        for other in (dict(hash="0" * 12), dict(target="other"), dict(to="other"), dict(waits={"on": "owner"})):
            self.assertEqual(len(remaining(**other)), 2)

    def test_sweep_ignores_only_verified_information(self):
        import hashlib
        from unittest import mock
        rows = []
        for name, header in (("reply", "asks: none"), ("owner", "asks: owner"),
                             ("body", "from: someone"), ("unknown", "asks: none now"),
                             ("mixed", "asks: none\nasks: owner"), ("changed", "asks: none"),
                             ("pending", "asks: none\ndone-when: deploy"), ("unhashed", "asks: none")):
            path = os.path.join(self.dir.name, name + ".md")
            data = ("---\nhandoff: app\n" + header + "\n---\n# Status\nasks: none\n").replace("\n", "\r\n").encode()
            with open(path, "wb") as f:
                f.write(data)
            rows.append(dict(id=name, path=path, hash=hashlib.sha256(data).hexdigest()[:12]))
            if name == "changed":
                with open(path, "ab") as f:
                    f.write(b"new request")
            if name == "unhashed":
                del rows[-1]["hash"]
        rows.append(dict(id="missing", path=path + ".missing", hash="1" * 12))
        with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable), \
                mock.patch.object(ctxtree.subprocess, "run", return_value=mock.Mock(
                    stdout=json.dumps({"handoffs": rows}), returncode=0)):
            self.assertEqual([r["id"] for r in ctxtree.handoffs_now()],
                             ["owner", "body", "unknown", "mixed", "changed", "pending", "unhashed", "missing"])

    def test_runwatch_is_read_whole_and_what_is_open_is_kept(self):
        # runwatch's plain list leaves out a handoff it marked sent to another machine, even once a session here fits
        # it, so the sweep reads `--all` and keeps what is open itself: not done, not closed, its file still there,
        # and if sent away, one a session here fits. One that went where its session is stays off, as runwatch has it.
        import sys
        from unittest import mock

        class Ran:
            def __init__(self, out, code):
                self.stdout, self.returncode = out, code
        away = {"state": "new", "sent": "wavecutter", "there": True}
        rows = [{"id": "plain"}, dict(away, id="fits", fits=2, target_state=None),
                dict(away, id="target", fits=1, target_state="working"), dict(away, id="there", fits=0),
                dict(away, id="elsewhere", fits=0, target_state="no such session here"),
                dict(away, id="odd", fits="many"), {"id": "done", "state": "done"},
                {"id": "closed", "state": "new", "closed": 1797300000}, {"id": "gone", "state": "new", "there": False},
                {"id": "here", "state": "new", "there": True}]
        asked = []

        def run(cmd, **kw):
            asked.append(cmd[1:])
            return Ran(json.dumps({"handoffs": rows}), 0)
        with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable), \
                mock.patch.object(ctxtree.subprocess, "run", side_effect=run):
            got = ctxtree.handoffs_now()
        self.assertEqual(([h["id"] for h in got], asked),
                         (["plain", "fits", "target", "here"], [["handoffs", "--json", "--all"]]))
        # a runwatch that won't give --all is read by its plain list
        del asked[:]

        def older(cmd, **kw):
            asked.append(cmd[1:])
            return Ran("unknown option: --all", 2) if "--all" in cmd else Ran(json.dumps([{"id": "h"}]), 0)
        with mock.patch.object(ctxtree.shutil, "which", return_value=sys.executable), \
                mock.patch.object(ctxtree.subprocess, "run", side_effect=older):
            got = ctxtree.handoffs_now()
        self.assertEqual(([h["id"] for h in got], asked), (["h"], [["handoffs", "--json", "--all"], ["handoffs", "--json"]]))

    def test_a_row_that_is_not_what_a_row_is_stops_nothing(self):
        from unittest import mock
        log = os.path.join(self.dir.name, "cccd0001.jsonl")
        odd = [{"type": "assistant", "cwd": 7, "gitBranch": ["x"],
                "message": {"content": [{"type": "tool_use", "id": ["u"], "name": ["Edit"], "input": {"command": 3}},
                                        {"type": "tool_use", "id": {"u": 1}, "name": "Bash", "input": {"command": "git commit -m x"}},
                                        {"type": "tool_use", "id": "u1", "name": "Bash", "input": ["git push"]}]}},
               {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": {"a": 1}, "content": [3]},
                                                        {"type": "tool_result", "tool_use_id": ["u"], "content": None},
                                                        {"type": "text", "text": ["handoff show abcdef12"]}]}},
               ["tool_use"], "tool_use", {"type": "user", "message": "tool_use"}, {"message": {"content": [None, 3, "tool_use"]}}]
        with open(log, "w") as f:
            f.write("".join(json.dumps(x) + "\n" for x in odd) + '{"tool_use": not json\n')
            f.write(json.dumps(dict(use("c", "u2", "Edit", {"file_path": os.path.join(self.app, "a.py")}, 0), cwd=self.app)) + "\n")
        t = ctxtree.touched(log)
        self.assertEqual((t["edits"], t["dirs"], t["cut"]), ([os.path.join(self.app, "a.py")], [self.app], []))
        # and whatever else breaks in reading one session, the sweep goes on and that session stays, saying so
        self.cold("cccd0002", 30)
        with mock.patch.object(ctxtree, "left_open", side_effect=ValueError("odd")):
            r = self.run_sweep()
        x = self.cooled_leaf(r, "cccd0002")
        self.assertEqual((r["let_go"], x["left"], x["unread"]), (0, [], ["what it left open (ValueError)"]))


def glob_paths(folder):
    import glob
    return glob.glob(os.path.join(folder, "*.jsonl"))


class Lookups(unittest.TestCase):
    def test_a_command_that_runs_a_lookup_counts_and_one_that_mentions_it_does_not(self):
        runs = {"ctxtree search 'tray icon'": ["search"],
                "python3 ~/IdeaProjects/ctxtree/ctxtree.py open e956eb01 t57": ["open"],
                "cd /repo && ctxtree show abc123 | head -40": ["show"],
                "npx -y ctxtree@0.2.3 search tray": ["search"],
                "x=$(ctxtree open abc123 t3) && echo \"$x\"": ["open"],
                "CTXTREE_LEVEL=high ctxtree show": ["show"],
                "pipx run --spec ctxtree==0.2.3 ctxtree search x": ["search"],
                "/home/me/.claude/plugins/ctxtree/bin/ctxtree search q; ctxtree open s t2": ["search", "open"]}
        for command, verbs in runs.items():
            self.assertEqual(ctxtree.lookups_in(command), verbs, command)
        for command in ("git commit -m \"ctxtree open still gives the exact text\"",
                        "git commit -q -m \"a line\nctxtree open on its own line\"",
                        "cat > notes.md <<'EOF'\nRun ctxtree search to find it.\nctxtree open s t1\nEOF",
                        "echo 'ctxtree show is the folded view'", "grep -n 'ctxtree search' README.md",
                        "echo 'done; ctxtree open s t1 is next'",
                        "ctxtree status", "ctxtree abc123", "ctxtree report --days 7", "ctxtree"):
            self.assertEqual(ctxtree.lookups_in(command), [], command)
        self.assertEqual(ctxtree.lookups_of("mcp__ctxtree__open", {"session": "abc", "node": "t1"}), ["open"])
        self.assertEqual(ctxtree.lookups_of("mcp__ctxtree__report", {}), [])
        self.assertEqual(ctxtree.lookups_of("Read", {"file_path": "/x/ctxtree.py"}), [])


class Secrets(unittest.TestCase):
    def test_views_mask_keys_and_tokens_and_open_keeps_them(self):
        key = "sk-ant-" + "a1B2c3D4e5" * 4
        text = ctxtree.masked("curl -H 'x-api-key: %s' https://x ; export GH=ghp_%s ; db?password=hunter2hunter2&x=1" %
                              (key, "Z" * 36))
        self.assertNotIn(key, text)
        self.assertNotIn("ghp_", text)
        self.assertNotIn("hunter2hunter2", text)
        self.assertEqual(text.count("[masked: open its node for the exact text]"), 3)
        self.assertEqual(ctxtree.masked("a plain sentence about sk- prefixes and tokens"),
                         "a plain sentence about sk- prefixes and tokens")
        with tempfile.TemporaryDirectory() as d:
            s = write_session(os.path.join(d, "abc123.jsonl"), [human("use key %s" % key, 0), says("m1", "ok", 1)])
            self.assertIn(key, ctxtree.open_node(s, "t1"))

    def test_more_shapes_and_places_are_masked_and_plain_text_is_not(self):
        x = "aB3dE5gH7j" * 6  # made here, so no real-looking token is written in this file
        secret = {
            "GitLab": "glpat-" + x[:24], "Hugging Face": "hf_" + x[:34], "Doppler": "dp.pt." + x[:43],
            "Tailscale": "tskey-auth-" + x[:30], "SendGrid": "SG." + x[:22] + "." + x[:40],
            "GitHub server": "ghs_" + x[:36], "after Bearer": "Authorization: Bearer " + x[:40],
            "in an address": "postgres://app:" + x[:16] + "@db.internal:5432/main",
            "a named value": "API_KEY=" + x[:20], "in JSON": '{"password": "' + x[:14] + '"}'}
        for what, text in secret.items():
            out = ctxtree.masked("run with " + text + " now")
            self.assertIn("[masked: open its node for the exact text]", out, what)
            self.assertNotIn(x[:14], out, what)
        # what stands around a masked value stays readable
        self.assertEqual(ctxtree.masked("postgres://app:%s@db.internal:5432/main" % x[:16]),
                         "postgres://[masked: open its node for the exact text]@db.internal:5432/main")
        for plain in ("see https://ctxtree.com/install/ and git@github.com:ctxtree/ctxtree.git",
                      "the bearer of this note, a token of thanks, password=short",
                      "ssh wavecutter@192.168.0.105 and http://localhost:3001/a:b",
                      "version 0.2.2 at 96466e8197, sha256 d686ac980642427baf79ba227794fec4c35812a4b37b70d6b4b4dd2406d8931e"):
            self.assertEqual(ctxtree.masked(plain), plain)


class StatusLine(unittest.TestCase):
    def test_warm_then_near_the_end_then_cooled(self):
        now = 1_800_000_000
        info = {"model": {"id": "claude-opus-5-5"}, "transcript_path": "/no/such/file.jsonl",
                "prompt_cache": {"expires_at": now + 23 * 60 + 5, "recache_tokens_if_cold": 612000}}
        self.assertEqual(ctxtree.statusline(info, now), "cache warm 23m")
        info["prompt_cache"]["expires_at"] = now + 5 * 60
        self.assertEqual(ctxtree.statusline(info, now), "cache goes cold in 6m: then $4.90 to reopen")
        info["prompt_cache"]["expires_at"] = now - 60
        self.assertEqual(ctxtree.statusline(info, now), "cache cold: $4.90 to reopen")
        self.assertEqual(ctxtree.statusline({}, now), "")


class Mcp(unittest.TestCase):
    def test_the_server_lists_its_tools_answers_calls_and_survives_a_bad_one(self):
        import io
        with tempfile.TemporaryDirectory() as d:
            write_session(os.path.join(d, "abcdef12.jsonl"), [human("move the billing webhooks", 0), says("m1", "ok", 1)])
            lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                     {"jsonrpc": "2.0", "method": "notifications/initialized"},
                     {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                     {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                      "params": {"name": "open", "arguments": {"session": "/no/such.jsonl", "node": "t1"}}},
                     {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                      "params": {"name": "open", "arguments": {"session": "abcdef12", "node": "t1"}}},
                     {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                      "params": {"name": "show", "arguments": {"session": os.path.join(d, "abcdef12.jsonl")}}}]
            out = io.StringIO()
            from unittest import mock
            with mock.patch.object(ctxtree, "ROOT", os.path.dirname(d)), \
                    mock.patch.object(ctxtree, "find_session", lambda arg: os.path.join(d, "abcdef12.jsonl") if arg == "abcdef12" else None):
                ctxtree.mcp(io.StringIO("\n".join(json.dumps(x) for x in lines) + "\n"), out)
        replies = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4, 5])
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "ctxtree")
        self.assertEqual([t["name"] for t in replies[1]["result"]["tools"]], ["recall", "search", "open", "show", "report"])
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertIn("billing webhooks", replies[3]["result"]["content"][0]["text"])
        self.assertTrue(replies[4]["result"]["isError"])  # a path, not an id: refused


class Titles(unittest.TestCase):
    def test_titles_name_each_stretch_once_and_the_map_keeps_the_exact_words(self):
        from unittest import mock
        sent = []

        def fake_claude(text):
            sent.append(text)
            return json.dumps({"result": '```json\n{"e1": "Moved billing webhooks to queue"}\n```',
                               "usage": {"input_tokens": 900, "output_tokens": 20}})
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": d}):
            key = "sk-ant-" + "x1Y2z3" * 5
            s = write_session(os.path.join(d, "abcdef12.jsonl"),
                              [human("move the billing webhooks to the new queue, key %s" % key, 0), says("m1", "ok", 1)])
            titles, new, usage = ctxtree.make_titles(s, run=fake_claude)
            self.assertEqual((new, usage["output_tokens"]), (1, 20))
            self.assertNotIn(key, sent[0])
            self.assertEqual(ctxtree.make_titles(s, run=fake_claude)[1], 0)  # nothing new: no second call
            self.assertEqual(len(sent), 1)
            line = ctxtree.episode_line(1, s.episodes()[0], titles[ctxtree.span(s.episodes()[0])])
        self.assertIn("Moved billing webhooks to queue", line)
        self.assertIn('"move the billing webhooks', line)

    @staticmethod
    def stretches(path, n, pad=0):
        """A session of n stretches of work, an hour apart (a pause over GAP starts a stretch)"""
        rows = []
        for k in range(n):
            rows += [human("step %d of the release%s" % (k, " now" * pad), 60 * k), says("m%d" % k, "done %d" % k, 60 * k + 1)]
        return write_session(path, rows)

    @staticmethod
    def answer(text):
        """A local model's answer to an ask: a title for each block in it, naming the step its block names"""
        import re
        return json.dumps({"result": json.dumps({b: "Ship " + step for b, step in
                                                 re.findall(r"^## (e\d+)\n(step \d+)", text, re.M)})})

    def test_a_local_model_names_stretches_in_batches_with_its_own_ask(self):
        from unittest import mock
        sent = []

        def local(text):
            sent.append(text)
            return self.answer(text)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": d}):
            s = self.stretches(os.path.join(d, "abcdef12.jsonl"), 12)
            later = s.last_active() + ctxtree.GAP + 60
            titles, new, usage = ctxtree.make_titles(s, run=local, model="ollama:qwen3:8b", now=later)
            self.assertEqual((new, len(titles), usage), (12, 12, {}))
            # in batches its window holds, each with the ask that makes a small model name what was done
            self.assertEqual([t.count("\n## e") for t in sent], [10, 2])
            self.assertTrue(all(t.startswith(ctxtree.TITLES_ASK_LOCAL) for t in sent))
            self.assertEqual(titles[ctxtree.span(s.episodes()[11])], "Ship step 11")
            self.assertEqual(ctxtree.make_titles(s, run=local, model="ollama:qwen3:8b", now=later)[1], 0)
            self.assertEqual(len(sent), 2)  # nothing new: no call

    def test_a_stretch_still_growing_is_named_once_it_is_finished(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": d}):
            s = self.stretches(os.path.join(d, "abcdef12.jsonl"), 3)
            busy = s.last_active() + 60  # the last stretch may still grow, and change its name
            titles, new, _ = ctxtree.make_titles(s, run=self.answer, model="ollama:m", finished=True, now=busy)
            self.assertEqual(new, 2)
            self.assertNotIn(ctxtree.span(s.episodes()[2]), titles)
            titles, new, _ = ctxtree.make_titles(s, run=self.answer, model="ollama:m", finished=True,
                                                 now=s.last_active() + ctxtree.GAP + 60)
            self.assertEqual((new, len(titles)), (1, 3))

    def test_titles_for_all_take_a_local_model_and_stop_when_it_is_not_there(self):
        import io
        from unittest import mock
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": d}):
            # big enough to be a session: under 2000 bytes, a log is passed over as `keep` passes it
            paths = [self.stretches(os.path.join(d, "%s.jsonl" % sid), 2, 300).path for sid in ("aaaa1111", "bbbb2222")]
            odd = self.stretches(os.path.join(d, "cccc3333.jsonl"), 2, 300).path
            self.stretches(os.path.join(d, "dddd4444.jsonl"), 2)  # too small: never asked about
            paths.insert(1, os.path.join(d, "dddd4444.jsonl"))
            late = time.time() + 86400
            # each session asked in turn: one whose answer isn't JSON is passed over, not the rest
            two = self.answer("## e1\nstep 0\n\n## e2\nstep 1")
            answers = iter([two, "not json", two])
            with mock.patch.object(ctxtree, "ollama_ask", side_effect=lambda name, text: next(answers)):
                self.assertEqual(ctxtree.titles_all(paths[:2] + [odd] + paths[2:], "ollama:m", now=late),
                                 (2, 4, ["cccc3333"]))
            # no server there: stopped at once, said plainly
            os.remove(ctxtree.titles_file())
            with mock.patch.object(ctxtree, "ollama_ask", side_effect=ConnectionRefusedError("refused")), \
                    mock.patch.object(ctxtree, "recent_paths", return_value=paths), \
                    self.assertRaises(SystemExit) as stop:
                ctxtree.main(["titles", "--all", "--model", "ollama:m"])
            self.assertIn("ollama:m didn't answer", str(stop.exception))
            # Haiku for every session would spend tokens unasked: refused
            with self.assertRaises(SystemExit) as stop, mock.patch("sys.stdout", io.StringIO()):
                ctxtree.main(["titles", "--all", "--model", "haiku"])
            self.assertIn("only with a local model", str(stop.exception))
            with self.assertRaises(SystemExit) as stop:
                ctxtree.titles_model("sonnet")
            self.assertIn("not 'sonnet'", str(stop.exception))

    def test_a_small_models_copied_example_or_made_up_number_is_left_out(self):
        from unittest import mock
        replies = {"e1": "Merge PR 41 and tag 1.2.0", "e2": "Land PR 88 for the sweep", "e3": "Land PR 62 and update main",
                   "e4": "fix the sweep test for moved logs"}

        def local(text):
            return json.dumps({"result": json.dumps({b: replies[b] for b in re.findall(r"^## (e\d+)$", text, re.M)})})
        import re
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": d}):
            rows = []
            for k, words in enumerate(["tag the release", "land the sweep fix", "land PR 62 please", "fix that test"]):
                rows += [human(words, 60 * k), says("m%d" % k, "done", 60 * k + 1)]
            s = write_session(os.path.join(d, "abcdef12.jsonl"), rows)
            titles, new, _ = ctxtree.make_titles(s, run=local, model="ollama:m", now=s.last_active() + ctxtree.GAP + 60)
            # an example copied (in any case) and a PR its stretch never names are left out; one it names is kept
            self.assertEqual((new, list(titles.values())), (1, ["Land PR 62 and update main"]))

    def test_a_stretch_with_nothing_in_it_and_sessions_nobody_typed_in_are_not_asked_about(self):
        from unittest import mock
        sent = []

        def local(name, text):
            sent.append(text)
            return self.answer(text)
        scratchpad = os.path.join(tempfile.gettempdir(), "claude-1000", "s", "1", "scratchpad")
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": d}), \
                mock.patch.object(ctxtree, "ollama_ask", side_effect=local):
            asked = {"type": "user", "timestamp": ts(0), "promptSource": "sdk",
                     "message": {"role": "user", "content": "Classify each pane's state " + "now " * 600}}
            tool = write_session(os.path.join(d, "aaaa1111.jsonl"), [asked, says("m1", "working", 1)])
            self.assertEqual(ctxtree.make_titles(tool, model="ollama:m", now=time.time())[1], 0)
            self.assertEqual(sent, [])  # nothing said by you, no tool call: nothing to name it by
            trial = self.stretches(os.path.join(d, "bbbb2222.jsonl"), 2, 300)
            with open(trial.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(dict(human("a trial step " + "now " * 300, 200), cwd=scratchpad)) + "\n")
            work = self.stretches(os.path.join(d, "cccc3333.jsonl"), 2, 300)
            self.assertEqual(ctxtree.titles_all([tool.path, trial.path, work.path], "ollama:m", now=time.time() + 86400),
                             (1, 2, []))
            self.assertEqual(list(ctxtree.load_titles("cccc3333")), [ctxtree.span(ep) for ep in work.episodes()])

    def test_ollama_is_asked_where_ollama_host_says_for_json_without_thinking(self):
        import http.server
        import threading
        from unittest import mock
        seen = []

        def answer(handler):
            body = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
            seen.append((handler.path, body))
            known = body["model"] == "qwen3:8b"
            reply = {"response": '{"e1": "Land PR 7"}'} if known else {"error": "model 'gone' not found"}
            handler.send_response(200 if known else 404)
            handler.end_headers()
            handler.wfile.write(json.dumps(reply).encode())
        ollama = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("Ollama", (http.server.BaseHTTPRequestHandler,), {
            "do_POST": answer, "log_message": lambda *a: None}))
        threading.Thread(target=ollama.serve_forever, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"OLLAMA_HOST": "127.0.0.1:%d" % ollama.server_address[1]}):
                out = ctxtree.ollama_ask("qwen3:8b", "an ask")
                with self.assertRaises(ConnectionError) as refused:  # a model it hasn't got: so for every ask after
                    ctxtree.ollama_ask("gone", "an ask")
        finally:
            ollama.shutdown()
            ollama.server_close()
        self.assertEqual(json.loads(out), {"result": '{"e1": "Land PR 7"}'})
        self.assertIn("404", str(refused.exception))
        self.assertEqual(seen[0][0], "/api/generate")
        self.assertEqual({k: seen[0][1][k] for k in ("model", "prompt", "stream", "think", "format")},
                         {"model": "qwen3:8b", "prompt": "an ask", "stream": False, "think": False, "format": "json"})
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "file:///etc/passwd"}), self.assertRaises(ValueError):
            ctxtree.ollama_ask("qwen3:8b", "an ask")  # a server's address only, never a file


class Codex(unittest.TestCase):
    def test_a_codex_log_reads_like_a_claude_one_and_opens_exactly(self):
        rows = [{"type": "session_meta", "timestamp": "2026-11-30T10:00:00Z",
                 "payload": {"id": "019abcde-1111-2222-3333-444455556666", "cwd": APP}},
                {"type": "turn_context", "timestamp": "2026-11-30T10:00:01Z", "payload": {"cwd": APP, "model": "gpt-5"}},
                {"type": "event_msg", "timestamp": "2026-11-30T10:00:02Z",
                 "payload": {"type": "user_message", "message": "move the billing webhooks to the new queue"}},
                {"type": "response_item", "timestamp": "2026-11-30T10:00:03Z",
                 "payload": {"type": "function_call", "id": "fc1", "call_id": "c1", "name": "shell",
                             "arguments": json.dumps({"command": ["npm", "test"]})}},
                {"type": "response_item", "timestamp": "2026-11-30T10:00:04Z",
                 "payload": {"type": "function_call_output", "call_id": "c1", "output": "12 passed"}},
                {"type": "event_msg", "timestamp": "2026-11-30T10:00:05Z",
                 "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 182000}}}},
                {"type": "response_item", "timestamp": "2026-11-30T10:00:06Z",
                 "payload": {"type": "message", "role": "assistant", "id": "m1", "content": [{"type": "output_text", "text": "Tests pass."}]}}]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rollout-2026-11-30T10-00-00-019abcde-1111-2222-3333-444455556666.jsonl")
            with open(path, "w") as f:
                f.write("\n".join(json.dumps(r) for r in rows) + "\n")
            s = ctxtree.Session(path)
            self.assertEqual((s.id[:8], s.cwd, s.window, s.model), ("019abcde", APP, 182000, "gpt-5"))
            self.assertEqual(s.turns[0].who, "you")
            self.assertIn("12 passed", ctxtree.open_node(s, "t1.1"))
            r = ctxtree.check(s)
            self.assertEqual((r["calls"], r["missing_calls"], r["unopened_results"], r["wrong_results"]), (1, 0, 0, 0))


def codex_log(path, sid, cwd, said, did, source="cli"):
    """A Codex CLI log: a person's message, a shell call and its output, and the agent's reply"""
    rows = [{"type": "session_meta", "timestamp": "2026-12-05T10:00:00Z",
             "payload": {"id": sid, "cwd": cwd, "source": source,
                         "originator": "codex_exec" if source == "exec" else "codex_cli_rs"}},
            {"type": "event_msg", "timestamp": "2026-12-05T10:00:02Z", "payload": {"type": "user_message", "message": said}},
            {"type": "response_item", "timestamp": "2026-12-05T10:00:03Z",
             "payload": {"type": "function_call", "call_id": "c1", "name": "shell",
                         "arguments": json.dumps({"command": ["npm", "test"]})}},
            {"type": "response_item", "timestamp": "2026-12-05T10:00:04Z",
             "payload": {"type": "function_call_output", "call_id": "c1", "output": "12 passed " + BIG[:3000]}},
            {"type": "response_item", "timestamp": "2026-12-05T10:00:06Z",
             "payload": {"type": "message", "role": "assistant", "id": "m1", "content": [{"type": "output_text", "text": did}]}}]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("\n".join(json.dumps(r) for r in rows) + "\n")


class Agents(unittest.TestCase):
    """One folder's history across agents: its Codex CLI sessions beside its Claude Code ones, for search and
    recall; the card, resume and the hooks keep to Claude Code's"""

    def setUp(self):
        Recall.setUp(self)  # Claude Code's sessions for APP, and private state and cache folders
        from unittest import mock
        self.codex = os.path.join(self.dir.name, "codex")
        patch = mock.patch.object(ctxtree, "CODEX", self.codex)
        patch.start()
        self.addCleanup(patch.stop)
        day = os.path.join(self.codex, "2026", "12", "05")
        self.mine = os.path.join(day, "rollout-2026-12-05T10-00-00-019abcde-1111-2222-3333-444455556666.jsonl")
        codex_log(self.mine, "019abcde-1111-2222-3333-444455556666", APP, "why does the webhook retry storm happen?",
                  "The retry storm came from the queue's visibility timeout of 30 seconds, shorter than the handler.")
        codex_log(os.path.join(day, "rollout-2026-12-05T11-00-00-019fffff-0000-0000-0000-000000000000.jsonl"),
                  "019fffff-0000-0000-0000-000000000000", "/home/me/other", "elsewhere",
                  "The visibility timeout elsewhere is unrelated.")
        self.exec_ = os.path.join(day, "rollout-2026-12-05T12-00-00-019eeeee-0000-0000-0000-000000000000.jsonl")
        codex_log(self.exec_, "019eeeee-0000-0000-0000-000000000000", APP, "run the batch",
                  "A program's run: the visibility timeout batch, never history.", source="exec")

    def test_a_folder_finds_its_own_codex_sessions_and_only_when_asked(self):
        both = ctxtree.here(APP, ctxtree.AGENTS)
        self.assertIn(self.mine, both)
        self.assertIn(self.exec_, both)                   # found (search may want it); recall leaves it out
        self.assertNotIn("019fffff", " ".join(both))      # another folder's
        self.assertTrue(all(ctxtree.agent_of(p) == "claude" for p in ctxtree.here(APP)))  # the default: Claude Code's
        self.assertEqual((ctxtree.agent_of(self.mine), ctxtree.sid_of(self.mine)[:8]), ("codex", "019abcde"))
        self.assertTrue(ctxtree.run_by_program(self.exec_))
        self.assertFalse(ctxtree.run_by_program(self.mine))

    def test_codex_workers_stay_searchable_without_crowding_out_recall(self):
        from unittest import mock
        sid = "019bedee-0000-0000-0000-000000000000"
        child = os.path.join(os.path.dirname(self.mine), "rollout-2026-12-05T12-00-01-" + sid + ".jsonl")
        codex_log(child, sid, APP, "why does the webhook retry storm happen?",
                  "The retry storm came from a visibility timeout of 700 seconds in the worker.",
                  source={"subagent": {"thread_spawn": {"parent_thread_id": "019abcde", "depth": 1}}})
        now = time.time()
        for path in ctxtree.here(APP, ctxtree.AGENTS):
            os.utime(path, (now - 30,) * 2)
        os.utime(self.mine, (now - 10,) * 2)
        os.utime(child, (now - 5,) * 2)
        args = {"folder": APP, "question": "retry storm visibility timeout"}
        with mock.patch.object(ctxtree, "RECALL_SESSIONS", 1):
            out = ctxtree.mcp_call("recall", args)
        self.assertNotIn("700 seconds", out)
        self.assertIn("30 seconds", out)
        self.assertTrue(ctxtree.run_by_program(child))
        self.assertIn("019bedee", ctxtree.mcp_call("search", {"folder": APP, "pattern": "700 seconds"}))
        self.assertIn("700 seconds", ctxtree.mcp_call("open", {"session": sid, "node": "t1"}))

    def test_recheck_an_old_index_for_worker_origins_without_changing_interactive_forks(self):
        sid = "019baaaa-0000-0000-0000-000000000000"
        peer = os.path.join(os.path.dirname(self.mine), "rollout-2026-12-05T12-00-01-" + sid + ".jsonl")
        codex_log(peer, sid, APP, "retry storm", "unrelated worker", source={"subagent": "review"})
        legacy = {peer: {"cwd": APP, "id": sid, "_file": ctxtree.history_stat(peer), "machine": False}}
        ctxtree.cache_history(os.path.join(ctxtree.state_dir(), "codex-index.json"), legacy)
        self.assertTrue(ctxtree.run_by_program(peer))
        with open(self.mine, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]
        rows[0]["payload"].update(source="vscode", forked_from_id=sid)
        with open(self.mine, "w", encoding="utf-8") as f:
            for row in rows:
                print(json.dumps(row), file=f)
        self.assertFalse(ctxtree.run_by_program(self.mine))
        self.assertIn("30 seconds", ctxtree.recall(APP, "visibility timeout retry storm"))

    def test_each_codex_log_is_read_once(self):
        from unittest import mock
        ctxtree.codex_index()
        with mock.patch.object(ctxtree, "codex_meta", side_effect=AssertionError("read again")):
            self.assertIn(self.mine, ctxtree.codex_index())
        new = os.path.join(self.codex, "2026", "12", "06", "rollout-2026-12-06T09-00-00-019ddddd-0000-0000-0000-000000000000.jsonl")
        codex_log(new, "019ddddd-0000-0000-0000-000000000000", APP, "a new one", "New.")
        self.assertIn(new, ctxtree.codex_index())           # a new log is read once it appears

    def test_recall_reaches_a_codex_sessions_work_but_not_a_programs(self):
        text = ctxtree.recall(APP, "what was the visibility timeout behind the retry storm?")
        self.assertIn("019abcde t", text)                    # the excerpt names the Codex session and node
        self.assertIn("visibility timeout of 30 seconds", text)
        self.assertIn("(1 of them Codex's)", text)
        self.assertNotIn("019eeeee", text)                   # a program's run is not history
        self.assertNotIn("unrelated", text)                  # nor another folder's
        nodes = ctxtree.session_nodes([p for p in ctxtree.here(APP, ctxtree.AGENTS) if not ctxtree.run_by_program(p)])
        self.assertTrue(any(n.startswith("019abcde ") for n, _ in nodes))  # what recall searches: the Codex session's too
        self.assertFalse(any(n.startswith("019eeeee ") for n, _ in nodes))
        self.assertIn("Nothing in this folder's sessions", ctxtree.recall(APP, "zebra quokka marmalade"))

    def test_search_labels_codex_hits_with_their_id_and_open_finds_them(self):
        hits = ctxtree.search_here(APP, "retry storm")
        self.assertIn("019abcde t1", hits)
        self.assertEqual(ctxtree.find_session("019abcde"), self.mine)
        self.assertIn("visibility timeout of 30 seconds", ctxtree.open_node(ctxtree.Session(self.mine), "t1"))

    def test_brief_decisions_are_history_but_empty_headers_do_not_take_slots(self):
        with open(self.mine, encoding="utf-8") as f:
            rows = f.readlines()
        with open(self.mine, "w", encoding="utf-8") as f:
            f.writelines([rows[0], rows[1], rows[-1]])
        self.assertLess(os.path.getsize(self.mine), 2000)
        empty = self.mine.replace("019abcde", "019ffffa")
        with open(empty, "w", encoding="utf-8") as f:
            f.write(rows[0].replace("019abcde", "019ffffa"))
        self.assertIn(self.mine, ctxtree.here(APP, ctxtree.AGENTS))
        self.assertNotIn(empty, ctxtree.here(APP, ctxtree.AGENTS))
        self.assertIn("019abcde t1", ctxtree.search_here(APP, "visibility timeout"))
        self.assertIn("30 seconds", ctxtree.recall(APP, "visibility timeout retry storm"))

    def test_updated_answer_of_the_same_size_replaces_a_warm_result(self):
        q = "visibility timeout retry storm"
        self.assertIn("30 seconds", ctxtree.recall(APP, q))
        before = os.stat(self.mine)
        with open(self.mine, "rb") as f:
            data = f.read()
        with open(self.mine, "wb") as f:
            f.write(data.replace(b"30 seconds", b"90 seconds"))
        os.utime(self.mine, (before.st_mtime + 10, before.st_mtime + 10))
        self.assertEqual(os.path.getsize(self.mine), before.st_size)
        got = ctxtree.recall(APP, q)
        self.assertIn("90 seconds", got)
        self.assertNotIn("30 seconds", got)

    def test_turn_source_time_survives_the_cache_and_never_affects_matching(self):
        q = "visibility timeout retry storm"
        for _ in range(2):
            text = ctxtree.recall(APP, q)
            match = next(line for line in text.splitlines() if "30 seconds" in line)
            self.assertIn("Codex · turn started 2026-12-05 10:00:02 UTC", match)
            self.assertIn("[019abcde t1]", match)
            self.assertNotIn("turn started", ctxtree.recall(APP, "2026-12-05 10:00:02 UTC"))

    def test_claude_ids_colliding_across_projects_are_also_openable(self):
        a = os.path.join(self.where, "face1234-aaaa-1111-2222-000000000000.jsonl")
        b = os.path.join(self.root, "other", "face1234-bbbb-1111-2222-000000000000.jsonl")
        os.makedirs(os.path.dirname(b), exist_ok=True)
        for path in (a, b):
            write_session(path, [human("turbine gauge", 0), says("m1", "Gauge pressure normal " + BIG, 1)])
        for text in (ctxtree.recall(APP, "turbine gauge pressure"), ctxtree.search_here(APP, "turbine gauge")):
            hit = next(line for line in text.splitlines() if "turbine gauge" in line)
            ref = hit.lstrip("[").split()[0]
            self.assertEqual(ctxtree.find_session(ref), a)

    def test_replacement_log_is_only_visible_in_its_current_project(self):
        q = "visibility timeout retry storm"
        self.assertIn("30 seconds", ctxtree.recall(APP, q))
        before = os.stat(self.mine)
        other = APP[:-1] + "z"
        sid = "019abcde-1111-2222-3333-444455556666"
        codex_log(self.mine, sid, other, "retry storm", "The new visibility timeout is 74 seconds.")
        os.utime(self.mine, (before.st_mtime + 10, before.st_mtime + 10))
        self.assertNotIn("74 seconds", ctxtree.recall(APP, q))
        self.assertNotIn("74 seconds", ctxtree.search_here(APP, "74 seconds"))
        self.assertIn("74 seconds", ctxtree.recall(other, q))

    def test_partial_recall_names_the_limit_even_on_a_miss(self):
        from unittest import mock
        with mock.patch.object(ctxtree, "RECALL_SESSIONS", 1):
            for question in ("zebra quokka marmalade", "visibility timeout retry storm"):
                self.assertIn("Only the newest 1 of 3", ctxtree.recall(APP, question))

    def test_codex_hits_still_open_after_a_second_session_shares_the_prefix(self):
        question = "visibility timeout retry storm"
        self.assertIn("019abcde t1", ctxtree.recall(APP, question))  # warm the first session's cache
        sid = "019abcde-1112-7333-8000-555566667777"
        peer = os.path.join(os.path.dirname(self.mine), "rollout-2026-12-05T10-00-01-" + sid + ".jsonl")
        codex_log(peer, sid, APP, "retry storm after failover", "Set the visibility timeout to 90 seconds.")
        for method, args in (("search", {"pattern": "visibility timeout"}), ("recall", {"question": question})):
            hits = ctxtree.mcp_call(method, dict(args, folder=APP)).splitlines()
            for marker, path in (("30 seconds", self.mine), ("90 seconds", peer)):
                with self.subTest(method=method, marker=marker):
                    hit = next(line for line in hits if marker in line)
                    ref, node = hit.strip("[").split()[:2]
                    self.assertEqual(ctxtree.find_session(ref), path)
                    self.assertIn(marker, ctxtree.mcp_call("open", {"session": ref, "node": node.rstrip("]")}))
        os.remove(peer)
        self.assertIn("019abcde t1", ctxtree.recall(APP, question))  # short again when unambiguous

    def test_codex_refs_account_for_sessions_outside_the_search(self):
        sid = "019abcde-9999-7333-8000-555566667777"
        other = os.path.join(os.path.dirname(self.mine), "rollout-2026-12-05T10-00-20-" + sid + ".jsonl")
        open(other, "w").close()  # a new rollout, before the first line is written, still matches open's glob
        ref = ctxtree.search_here(APP, "retry storm").split()[0]
        self.assertEqual(ctxtree.find_session(ref), self.mine)
        self.assertIn(ctxtree.sid_of(self.mine), ctxtree.recall(APP, "visibility timeout retry storm"))
        codex_log(other, sid, WORK_APP, "unrelated", "outsider", source="exec")
        ref = ctxtree.search_here(APP, "retry storm").split()[0]
        self.assertEqual(ctxtree.find_session(ref), self.mine)
        os.remove(other)
        # A Claude Code log wins a short lookup even when it is too small to appear in search.
        write_session(os.path.join(self.where, "019abcde-0000.jsonl"), [human("unrelated", 0)])
        ref = ctxtree.search_here(APP, "retry storm").split()[0]
        self.assertEqual(ctxtree.find_session(ref), self.mine)

    def test_recall_does_not_walk_the_codex_history_once_per_session(self):
        from unittest import mock
        for i in range(8):
            sid = "019abcde-1111-7333-8000-%012d" % i
            peer = os.path.join(os.path.dirname(self.mine), "rollout-2026-12-05T10-00-01-" + sid + ".jsonl")
            codex_log(peer, sid, APP, "retry storm", "hidden batch", source="exec")
        with mock.patch.object(ctxtree, "codex_index", wraps=ctxtree.codex_index) as scans:
            hits = ctxtree.recall(APP, "visibility timeout retry storm")
        self.assertIn("30 seconds", hits)
        self.assertNotIn("hidden batch", hits)
        self.assertLessEqual(scans.call_count, 2)  # discovery, then one snapshot for filtering and references

    def test_the_mcp_open_tool_finds_inside_a_node_and_search_takes_any_words(self):
        out = ctxtree.mcp_call("open", {"session": "019abcde", "node": "t1", "find": "visibility timeout", "around": 4})
        self.assertIn("…e's visibility timeout of…", out)
        self.assertIn("isn't a regular expression", ctxtree.mcp_call("search", {"pattern": "retry (storm", "folder": APP}))

    def test_recall_as_an_mcp_tool_and_a_command(self):
        import contextlib, io
        from unittest import mock
        self.assertIn("visibility timeout of 30 seconds",
                      ctxtree.mcp_call("recall", {"question": "retry storm visibility timeout?", "folder": APP}))
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(ctxtree.os, "getcwd", lambda: APP):
            ctxtree.main(["recall", "what", "caused", "the", "retry", "storm?"])  # run in the project's folder
        self.assertIn("visibility timeout of 30 seconds", out.getvalue())


class FirstRun(unittest.TestCase):
    """What a stranger sees: `ctxtree` in a folder with no sessions points at the folders that have them, or says what
    ctxtree does and the first step; `report` with nothing in its window says when the last use was"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = os.path.abspath("/home/me")
        env = mock.patch.dict(os.environ, dict({k: os.path.join(self.dir.name, k) for k in
                                                ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")},
                                               HOME=self.home, USERPROFILE=self.home))
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.root, self.codex = os.path.join(self.dir.name, "projects"), os.path.join(self.dir.name, "codex")
        for name, value in (("ROOT", self.root), ("CODEX", self.codex), ("YOU", "ctxtree")):
            p = mock.patch.object(ctxtree, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.new = os.path.join(self.home, "new")  # the empty folder it is run in
        self.now = time.time()

    def claude(self, folder, sid, days, words="x" * 3000):
        where = os.path.join(self.root, ctxtree.folder_key(folder))
        os.makedirs(where, exist_ok=True)
        path = os.path.join(where, sid + ".jsonl")
        write_session(path, [dict(human("fix the loader", 0), cwd=folder), dict(says("m1", words, 1), cwd=folder)])
        os.utime(path, (self.now - days * 86400, self.now - days * 86400))
        return path

    def codex_session(self, folder, sid, days, source="cli"):
        path = os.path.join(self.codex, "2026", "12", "05", "rollout-2026-12-05T10-00-00-%s.jsonl" % sid)
        codex_log(path, sid, folder, "why does the retry storm happen?", "The queue's timeout.", source=source)
        os.utime(path, (self.now - days * 86400, self.now - days * 86400))

    def card(self):
        from unittest import mock
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(ctxtree.os, "getcwd", lambda: self.new):
            self.assertEqual(ctxtree.main([]), 0)  # nothing to show is no error
        return out.getvalue()

    def test_with_no_history_anywhere_it_says_what_ctxtree_does_and_the_first_step(self):
        out = self.card()
        lines = out.strip().split("\n")
        self.assertTrue(lines[0].startswith("No Claude Code sessions for this folder yet, and no Claude Code or Codex "
                                            "sessions on this machine"), out)
        self.assertIn("folds a Claude Code session into a map that opens back to the exact words", out)
        self.assertIn('ctxtree recall "<a question>" finds anything said or run', out)
        self.assertIn("over MCP (ctxtree init says how to set that up)", out)
        self.assertEqual(lines[-1], "First step: use Claude Code or Codex in this folder, then run ctxtree here again.")
        self.assertTrue(3 <= len(lines) <= 6, out)
        from unittest import mock
        with mock.patch.object(ctxtree, "YOU", "npx ctxtree"):  # not installed: how to keep it
            self.assertIn("To keep it installed: pipx install ctxtree", ctxtree.first_run(self.new))

    def test_history_only_in_other_folders_lists_the_newest_five(self):
        api = os.path.join(self.home, "api")
        self.claude(api, "aaaa0001", 2)
        self.claude(api, "aaaa0002", 3)
        for i in range(4):
            self.claude(os.path.join(self.home, "p%d" % i), "bbbb000%d" % i, 5 + i)
        self.claude(os.path.join(self.home, "old"), "cccc0001", 40)
        self.claude(os.path.join(self.home, "tiny"), "dddd0001", 1, words="ok")    # empty: not counted
        self.codex_session(os.path.join(self.home, "site"), "019aaaaa-0000-0000-0000-000000000001", 0.2)
        self.codex_session(os.path.join(self.home, "batch"), "019bbbbb-0000-0000-0000-000000000002", 0.1,
                           source="exec")                                           # a program's run: not counted
        self.codex_session(self.new, "019ccccc-0000-0000-0000-000000000003", 0.3)  # this folder's own
        out = self.card()
        lines = out.strip().split("\n")
        self.assertEqual(lines[0], "No Claude Code sessions for this folder yet. Your newest sessions are in these folders:")
        rows = [x.split()[0] for x in lines[1:-2]]
        self.assertEqual(rows, ["~" + os.sep + x for x in ("site", "api", "p0", "p1", "p2")])  # five, newest first
        self.assertIn("1 Codex session, last used", lines[1])
        self.assertIn("2 sessions, last used 2 days ago", lines[2])
        for gone in ("tiny", "batch", "old", "p3", "new"):
            self.assertNotIn("~" + os.sep + gone, out)
        self.assertEqual(lines[-2], 'This folder has 1 Codex session: ctxtree recall "<a question>" finds what was said '
                                    'or run in it.')
        self.assertTrue(lines[-1].startswith("Run ctxtree in one of those folders: where Claude Code ran"), out)

    def test_a_codex_folder_counts_its_claude_code_sessions_too(self):
        site = os.path.join(self.home, "site")
        self.codex_session(site, "019aaaaa-0000-0000-0000-000000000001", 4)
        self.claude(site, "eeee0001", 1)
        [r] = ctxtree.elsewhere(self.new)
        self.assertEqual((r["claude"], r["codex"]), (1, 1))
        self.assertAlmostEqual(r["last"], self.now - 86400, delta=2)
        self.assertIn("2 sessions, 1 of them Codex's, last used", ctxtree.first_run(self.new))

    def test_report_with_only_older_use_says_when_and_the_flag_that_reaches_it(self):
        where = os.path.join(self.root, ctxtree.folder_key(os.path.join(self.home, "api")))
        os.makedirs(where)
        path = os.path.join(where, "ffff0001.jsonl")
        t = self.now - 20 * 86400 - 7200
        rows = [{"type": "assistant", "timestamp": iso(t + 60 * i), "cwd": os.path.join(self.home, "api"),
                 "message": {"id": "m%d" % i, "role": "assistant", "model": "claude-opus-5-5", "content": [],
                             "usage": {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 0,
                                       "cache_creation_input_tokens": 50000}}} for i in range(3)]
        with open(path, "w", newline="\n") as f:
            f.write("".join(json.dumps(e) + "\n" for e in rows))
        os.utime(path, (t + 3600, t + 3600))
        r = ctxtree.report(7, now=self.now)
        said = ctxtree.say_report(r)
        self.assertTrue(said.startswith("No Claude Code use in the last 7 days to report on. The last was "), said)
        self.assertIn(", 20 days ago: ctxtree report --days 21 reaches it.", said)
        self.assertGreater(ctxtree.report(21, now=self.now)["spend_usd"], 0)  # and it does
        # use in the window that cost nothing it can price: no older use to point at
        self.assertEqual(ctxtree.say_report(dict(r, last_use=self.now - 3600)),
                         "No Claude Code use in the last 7 days to report on.")

    def test_empty_report_points_to_local_recall_without_reading_codex(self):
        from unittest import mock
        with mock.patch.object(ctxtree, "recall", side_effect=AssertionError("report ran a search")), \
                mock.patch.object(ctxtree, "codex_index", side_effect=AssertionError("report scanned Codex")):
            for command in ("ctxtree", "npx ctxtree"):
                with mock.patch.object(ctxtree, "YOU", command), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(ctxtree.main(["report"]), 0)
                self.assertIn('with ' + command + ' recall "your question"', out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctxtree.main(["report", "--json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["spend_usd"], 0)
            self.assertNotIn("recall", out.getvalue())

    def test_report_with_no_use_at_all_says_what_it_shows_and_the_first_step(self):
        said = ctxtree.say_report(ctxtree.report(7, now=self.now))
        self.assertEqual(said, "ctxtree report shows how often you went back to a cold Claude Code session and what "
                               "that cost, but there is no Claude Code use on this machine yet: use Claude Code for a "
                               "while, then run it again.")


class ProjectFixture(unittest.TestCase):
    """What recall's search reaches in a made-up project's long session, public (tests/project_fixture.py): held to
    what it reaches today. A change to the ranking that reaches more raises REACHED; one that reaches fewer fails here."""
    REACHED = 19  # of 20, Dec 2026: BM25's order (today's weights summed reached 11; the weights before 0.2.11, 8)

    def test_the_search_reaches_at_least_what_it_did(self):
        import project_fixture
        with tempfile.TemporaryDirectory() as d:
            s, at = project_fixture.session(os.path.join(d, "fixture.jsonl"))
            got = project_fixture.reach(s, at)
        self.assertGreater(len(ctxtree.recall_nodes(s.turns)), 5000)  # a big history, past RECALL_NODES
        self.assertGreaterEqual(sum(hit for hit, _ in got), self.REACHED,
                                "the search reached fewer of the fixture's questions: python3 tests/project_fixture.py")


class FoldNudge(unittest.TestCase):
    """Past FOLD_NUDGE tokens the user hears once, as a turn ends, that a fold and /clear carry the session over"""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": os.path.join(self.dir.name, "state"),
                                           "XDG_CONFIG_HOME": os.path.join(self.dir.name, "config")})
        env.start()
        self.addCleanup(env.stop)
        for k in ("CTXTREE_NUDGE", "CLAUDE_CODE_ENTRYPOINT"):
            os.environ.pop(k, None)

    def session(self, sid, window):
        reply = says("m2", "Done.", 2)
        reply["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": window,
                                                                "cache_creation_input_tokens": 0, "output_tokens": 10})
        path = os.path.join(self.dir.name, sid + ".jsonl")
        write_session(path, [human("go on", 0), says("m1", "x" * 1100000, 1), reply])  # a log as big as the window
        return path

    def ended(self, path, sid):
        return ctxtree.hook({"hook_event_name": "Stop", "transcript_path": path, "session_id": sid, "cwd": APP})

    def test_a_big_window_hears_once_what_a_fold_saves(self):
        path = self.session("aaaa1111", 750000)
        said = self.ended(path, "aaaa1111")["systemMessage"]
        self.assertIn("this session's window is 750k tokens, and every message re-reads it (about $0.15", said)
        self.assertIn("/ctxtree:fold, then /clear", said)
        self.assertIn("a fresh session of about 32k tokens (about $0.01", said)  # Claude Code's start and the fold
        self.assertIsNone(self.ended(path, "aaaa1111"))  # once a session

    def test_it_stays_quiet_below_the_line_for_programs_once_folded_and_when_turned_off(self):
        self.assertIsNone(self.ended(self.session("bbbb2222", 600000), "bbbb2222"))
        path = self.session("cccc3333", 750000)
        with open(ctxtree.fold_file(APP), "w") as f:  # folded, and waiting for its /clear: no call to fold it
            json.dump({"session": "cccc3333", "path": path, "at": time.time(), "cwd": APP}, f)
        self.assertIsNone(self.ended(path, "cccc3333"))
        os.remove(ctxtree.fold_file(APP))
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
        self.assertIsNone(self.ended(path, "cccc3333"))
        del os.environ["CLAUDE_CODE_ENTRYPOINT"]
        ctxtree.config_set("nudge", "off")
        self.assertIsNone(self.ended(path, "cccc3333"))
        ctxtree.config_set("nudge", "on")
        self.assertIn("750k tokens", self.ended(path, "cccc3333")["systemMessage"])  # not told yet: it was quiet

    def test_a_session_that_folded_in_place_and_grew_big_again_hears_it(self):
        at = lambda m: ctxtree.when({"timestamp": ts(m)})
        path = self.session("ffff6666", 750000)  # its last reply, at minute 2, counted 750k tokens
        with open(ctxtree.fold_file(APP), "w") as f:  # folded for a /clear before that, and it went on in place
            json.dump({"session": "ffff6666", "path": path, "at": at(0) + 10, "cwd": APP}, f)
        ended = {"hook_event_name": "Stop", "transcript_path": path, "session_id": "ffff6666", "cwd": APP}
        self.assertIsNone(ctxtree.hook(ended, now=at(2) + 5))  # folded and waiting: no call to fold it
        ctxtree.inplace_note("ffff6666", folded=int(at(1)), tokens=20000)  # it folded in place, then grew again
        said = ctxtree.hook(ended, now=at(2) + 5)["systemMessage"]  # the fold no longer waits, so it speaks for itself
        self.assertIn("this session's window is 750k tokens", said)
        self.assertNotIn("FOLDED AND WAITING", said)

    def test_a_big_session_resumed_hears_it_too_and_a_cold_one_hears_the_cheaper_way_back(self):
        path = self.session("dddd4444", 750000)
        resume = {"hook_event_name": "SessionStart", "source": "resume", "transcript_path": path,
                  "session_id": "dddd4444", "cwd": APP}
        cold = ctxtree.hook(dict(resume, prompt_cache_likely_expired=True, context_tokens=750000))
        self.assertIn("This session is cold: 750k tokens", cold["systemMessage"])  # as before: the way back comes first
        self.assertIn("/ctxtree:fold, then /clear", ctxtree.hook(resume)["systemMessage"])
        self.assertIsNone(ctxtree.hook(resume))  # once a session
        small = self.session("eeee5555", 90000)
        self.assertIsNone(ctxtree.hook(dict(resume, transcript_path=small, session_id="eeee5555")))


class Aside(unittest.TestCase):
    """A wrong turn is set aside, not pruned: the fold, search and recall give the person's correction in its
    place, and every word of it still opens"""

    WHY = 'lockdown was the wrong idea: "we just did not want to release until 3pm"'

    def setUp(self):
        Recall.setUp(self)
        self.rows = [
            human("set up the release for the widget library", 1), says("m1", "The release path is set up.", 1),
            human("read on lockdown how does that impact us", 60),
            use("m2", "u1", "Bash", {"command": "grep -ri lockdown ."}, 60),
            result("u1", "GitHub blocks pull_request_target in public repositories", 60),
            says("m2b", "I took lockdown to mean GitHub's block on pull_request_target. It does not affect us.", 61),
            human("no, we just did not want to release until 3pm", 62), says("m3", "Understood: a pause until 15:00.", 62),
            human("what is left to do before the release?", 63), says("m4", "Two commits wait for a pull request.", 63)]
        self.path = os.path.join(self.where, "dddd4444.jsonl")
        write_session(self.path, self.rows)

    def session(self):
        return ctxtree.Session(self.path)

    def test_the_fold_gives_the_correction_in_its_place_and_every_word_still_opens(self):
        s = self.session()
        before = ctxtree.fold(s, None)[0]
        self.assertIn("I took lockdown to mean", before)
        first, last = ctxtree.set_aside(s, "t2", self.WHY, now=1796800000)
        self.assertEqual((first.node, last.node), ("t2", "t2"))
        s = self.session()
        self.assertEqual([bool(t.aside) for t in s.turns], [False, True, False, False])
        text = ctxtree.fold(s, None)[0]
        self.assertNotIn("I took lockdown to mean", text)   # the wrong answer is not carried
        self.assertNotIn("grep -ri lockdown", text)         # nor what it ran for it
        self.assertRegex(text, r"### t2 · you · Nov \d+ \d\d:\d\d · set aside")   # the hour is this machine's own
        self.assertIn("set aside Dec 0", text)              # when (the day in this machine's own time)
        self.assertIn(self.WHY, text)
        self.assertIn('It began: "read on lockdown how does that impact us"', text)
        self.assertIn("open t2", text)
        self.assertIn("Understood: a pause until 15:00.", text)   # the turns around it are as they were
        self.assertRegex(text, r"e2 · .*3 turns \(t2-t4\) · t2 set aside")   # and the map says so
        capped = ctxtree.fold(s, 2000)[0]
        self.assertIn(self.WHY, capped)
        self.assertNotIn("I took lockdown to mean", capped)
        # nothing is lost: the turn and its tool call open to every word, with the correction on top
        whole = ctxtree.open_node(s, "t2")
        self.assertIn("I took lockdown to mean GitHub's block on pull_request_target.", whole)
        self.assertIn(self.WHY, whole.splitlines()[1])
        self.assertIn("GitHub blocks pull_request_target", ctxtree.open_node(s, "t2.1"))
        self.assertIn("I took lockdown to mean", ctxtree.open_node(s, "e2"))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ctxtree.main(["check", self.path]), 0)

    def test_it_is_kept_by_where_it_is_in_the_log_and_can_be_taken_back(self):
        s = self.session()
        ctxtree.set_aside(s, "t2", self.WHY, now=1796800000)
        with open(ctxtree.aside_file(s.id), encoding="utf-8") as f:
            kept = json.load(f)
        self.assertEqual(kept, [{"lines": [s.turns[1].line, s.turns[2].line], "why": self.WHY, "at": 1796800000, "node": "t2"}])
        # a stretch of work, to its end: the last turn's end is where the log ended then
        ctxtree.set_aside(s, "e2", "all of it", now=1796800001)
        s = self.session()
        self.assertEqual([bool(t.aside) for t in s.turns], [False, True, True, True])
        self.assertEqual(s.turns[2].aside["why"], "all of it")
        self.assertEqual(s.turns[1].aside["why"], "all of it")   # the newest word on a turn is the one that holds
        self.assertRegex(ctxtree.fold(s, None)[0], r"e2 · .*3 turns \(t2-t4\) · set aside: all of it")
        with open(self.path, "a", encoding="utf-8") as f:  # the session goes on: what comes after is not set aside
            f.write(json.dumps(human("and now the next thing entirely", 64)) + "\n")
            f.write(json.dumps(says("m5", "On it.", 64)) + "\n")
        s = self.session()
        self.assertEqual([bool(t.aside) for t in s.turns], [False, True, True, True, False])
        self.assertEqual(ctxtree.take_back(s, "e2"), 2)
        self.assertFalse(any(t.aside for t in self.session().turns))
        self.assertIn("I took lockdown to mean", ctxtree.fold(self.session(), None)[0])
        self.assertEqual(ctxtree.take_back(self.session(), "t2"), 0)
        with self.assertRaises(ValueError):
            ctxtree.set_aside(self.session(), "t2.1", "a tool call alone")   # a turn or a stretch, not a call
        with self.assertRaises(ValueError):
            ctxtree.set_aside(self.session(), "t9", self.WHY)
        with self.assertRaises(ValueError):
            ctxtree.set_aside(self.session(), "t2", "  ")                    # it needs what is right instead

    def test_search_and_recall_give_the_correction_not_the_wrong_turn(self):
        ask = "what did we find out about lockdown and pull_request_target?"
        stale = ctxtree.session_nodes([self.path])                     # kept between calls, before it is set aside
        self.assertIn("I took lockdown to mean", "\n".join(ctxtree.recall_from(stale, ask)[0]))
        ctxtree.set_aside(self.session(), "t2", self.WHY, now=1796800000)
        nodes = ctxtree.session_nodes([self.path])
        self.assertEqual([n for n, _ in nodes], ["dddd4444 t1", "dddd4444 t2", "dddd4444 t3", "dddd4444 t4"])  # no t2.1
        blocks = ctxtree.recall_from(nodes, ask)[0]
        mine = [b for b in blocks if b.startswith("[dddd4444 t2] ...set aside")]   # the correction, where the turn was
        self.assertEqual(len(mine), 1)
        self.assertIn(self.WHY, mine[0])
        self.assertIn("It began: read on lockdown how does that impact us", mine[0])
        self.assertNotIn("I took lockdown to mean", "\n".join(blocks))
        self.assertNotIn("GitHub blocks", "\n".join(blocks))
        told = ctxtree.recall(APP, ask)
        self.assertIn(self.WHY, told)
        self.assertNotIn("I took lockdown to mean", told)
        hits = ctxtree.search(self.session(), "lockdown")
        self.assertTrue(hits and all(" (set aside)" in h.split(":", 1)[0] for h in hits if h.startswith("t2")))
        self.assertIn("t2 you (set aside): read on lockdown", hits[0])
        self.assertNotIn("set aside", "\n".join(ctxtree.search(self.session(), "widget")))

    def test_what_is_put_back_after_a_compaction_marks_it_and_the_export_says_it(self):
        write_session(self.path, self.rows[:6])   # the session ends on the wrong turn
        ctxtree.set_aside(self.session(), "t2", self.WHY, now=1796800000)
        s = self.session()
        block = ctxtree.standing(s, chars=10 ** 6)
        self.assertRegex(block, r"t2 \(Nov \d+ \d\d:\d\d, set aside: lockdown was the wrong idea[^)]*\): read on lockdown")
        self.assertNotIn("I took lockdown to mean", block)          # Claude's wrong answer is not quoted back
        self.assertIn("The release path is set up.", block)         # its last words that still stand are
        tree = ctxtree.export(s)
        self.assertEqual([t["aside"] for t in tree["turns"]], [None, {"why": self.WHY, "at": 1796800000}])
        self.assertEqual(tree["format"], "ctxtree/2")

    def test_the_command_sets_aside_lists_and_takes_back(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = ctxtree.main(["aside", *args])
            return code, out.getvalue()
        self.assertIn("Nothing is set aside in dddd4444", run("dddd4444")[1])
        code, out = run("dddd4444", "t2", "lockdown", "was", "the wrong idea")
        self.assertEqual(code, 0)
        self.assertIn("Set aside t2 in dddd4444", out)
        self.assertIn("lockdown was the wrong idea", out)
        self.assertIn("aside dddd4444 --back t2", out)
        self.assertRegex(run("dddd4444")[1], r"t2 \(Nov \d+ \d\d:\d\d\), set aside")
        with self.assertRaises(SystemExit) as stop:
            run("dddd4444", "t2")
        self.assertIn("say what is right instead", str(stop.exception))
        with self.assertRaises(SystemExit):
            run("dddd4444", "t77", "no such turn")
        self.assertIn("Taken back", run("dddd4444", "--back", "t2")[1])
        self.assertFalse(any(t.aside for t in self.session().turns))


class Erase(unittest.TestCase):
    """On the person's word a turn's words are taken out of the log itself, for good: each row keeps its skeleton
    and its place, so the session reads as it did around it, and every copy ctxtree can reach goes with it"""

    KEY = "sk-live-QUOKKA-7731-do-not-keep-this-token"            # what must be gone afterwards
    LONG = "The staging database password is " + KEY + ", and it was pasted here by mistake."

    def setUp(self):
        Recall.setUp(self)
        sid = "eeee5555-0000-4000-8000-000000000000"
        self.sid, self.path = sid, os.path.join(self.where, sid + ".jsonl")

        def r(e, uuid, parent=None, **more):
            return dict(e, uuid=uuid, parentUuid=parent, sessionId=sid, cwd=APP, version="2.1.340", **more)
        think = {"type": "assistant", "timestamp": ts(61), "message": {"id": "m2", "role": "assistant", "content": [
            {"type": "thinking", "thinking": "They pasted " + self.KEY + " into the chat.", "signature": "c2lnbmVk" * 12}],
            "usage": {"input_tokens": 11, "output_tokens": 7, "cache_read_input_tokens": 900}}}
        self.rows = [
            r(human("set up the release for the widget library", 1), "a1"),
            r(says("m1", "The release path is set up.", 1), "a2", "a1"),
            r(human("use this for staging: " + self.LONG, 60), "b1", "a2", promptId="p2"),
            {"type": "last-prompt", "lastPrompt": "use this for staging: " + self.LONG, "leafUuid": "b1", "sessionId": sid},
            {"type": "custom-title", "customTitle": "staging password " + self.KEY, "sessionId": sid},
            r(think, "b2", "b1"),
            r(use("m2", "u1", "Bash", {"command": "echo %s | psql && git commit -m staging" % self.KEY, "timeout": 5000}, 61),
              "b3", "b2"),
            r(result("u1", "connected with " + self.KEY + "\n[main 1a2b3c] staging", 61), "b4", "b3",
              toolUseResult={"stdout": "connected with " + self.KEY, "stderr": "", "interrupted": False},
              sourceToolAssistantUUID="b3"),
            r(use("m2", "u2", "Agent", {"description": "check the token", "prompt": "is " + self.KEY + " valid?"}, 62), "b5", "b4"),
            r(result("u2", "The subagent says the token " + self.KEY + " works.", 62), "b6", "b5"),
            {"type": "attachment", "uuid": "b7", "parentUuid": "b6", "timestamp": ts(62), "sessionId": sid,
             "attachment": {"type": "hook_success", "hookName": "PostToolUse:Bash", "stdout": "saw " + self.KEY, "exitCode": 0}},
            {"type": "system", "subtype": "turn_duration", "durationMs": 4200, "uuid": "b8", "parentUuid": "b7",
             "timestamp": ts(63), "sessionId": sid},
            r(says("m3", "Done: staging answers with that password. " + self.LONG, 63), "b9", "b8"),
            # Claude Code's record of itself, written inside the turn: its tools, a request's own tool list. Not the
            # turn's words, and a session can't be resumed without them. And one of its rows that quotes the prompt.
            {"type": "attachment", "uuid": "b10", "parentUuid": "b9", "timestamp": ts(63), "sessionId": sid, "attachment": {
                "type": "deferred_tools_delta", "added": [{"name": "Bash", "description": "Run a shell command, with care",
                                                           "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}}}]}},
            {"type": "api-request-blob", "hash": "h0", "sessionId": sid, "message": {"role": "user", "content": [
                {"type": "tool_addition", "tool": {"name": "Agent", "description": "Start a subagent for a task of its own",
                                                   "input_schema": {"type": "object"}}}]}},
            {"type": "data-flow-records", "v": 1, "sessionId": sid, "records": [
                {"from": "prompt", "to": "request", "note": "kept as typed"}, {"sample": "use this for staging: " + self.LONG}]},
            r(human("what is left to do before the release?", 64), "c1", "b9"),
            # the request that opens the next turn carries the last reply of the one before: written here, a turn later
            {"type": "api-request-blob", "hash": "h1", "sessionId": sid, "message": {"role": "assistant", "content": [
                {"type": "text", "text": "Done: staging answers with that password. " + self.LONG}]}},
            {"type": "api-request-blob", "hash": "h2", "sessionId": sid, "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "u1", "content": "connected with " + self.KEY + "\n[main 1a2b3c] staging"}]}},
            r(says("m4", "Two commits wait for a pull request.", 64), "c2", "c1"),
            r(human("say the staging line again", 65), "d1", "c2"),
            r(says("m5", "It was: " + self.LONG, 65), "d2", "d1")]
        write_session(self.path, self.rows)
        subs = os.path.join(self.path[:-len(".jsonl")], "subagents")
        os.makedirs(subs)
        self.sub = os.path.join(subs, "agent-ab12.jsonl")
        write_session(self.sub, [
            dict(human("is " + self.KEY + " valid?", 62), isSidechain=True, uuid="s1", sessionId=sid),
            dict(use("sm1", "su1", "Bash", {"command": "curl -H 'x: %s' staging" % self.KEY}, 62), isSidechain=True, uuid="s2"),
            dict(result("su1", "200 OK for " + self.KEY, 62), isSidechain=True, uuid="s3"),
            dict(says("sm2", "The token " + self.KEY + " works.", 62), isSidechain=True, uuid="s4")])
        self.meta = self.sub[:-len(".jsonl")] + ".meta.json"
        with open(self.meta, "w", encoding="utf-8") as f:
            json.dump({"toolUseId": "u2", "agentType": "general-purpose", "description": "check " + self.KEY}, f)
        self.history = os.path.join(self.dir.name, "history.jsonl")
        t2 = int(ctxtree.when(self.rows[2]) * 1000)
        with open(self.history, "w", encoding="utf-8") as f:
            for row_ in ({"display": "set up the release for the widget library", "pastedContents": {}, "project": APP,
                          "sessionId": sid, "timestamp": t2 - 3540000},
                         {"display": "use this for staging: [Pasted text #1 +1 lines]", "project": APP, "sessionId": sid,
                          "timestamp": t2 + 400, "pastedContents": {"1": {"id": 1, "type": "text", "contentHash": "feedc0de"},
                                                                    "2": {"id": 2, "type": "text", "content": self.LONG}}},
                         {"display": "use this for staging: something else", "pastedContents": {}, "project": APP,
                          "sessionId": "another-session", "timestamp": t2 + 400}):
                f.write(json.dumps(row_) + "\n")
        big = os.path.join(self.path[:-len(".jsonl")], "tool-results")   # output too big for a row: a file named for its call
        os.makedirs(big)
        self.output, self.other_output = os.path.join(big, "u1.txt"), os.path.join(big, "u9.txt")
        for name, body in ((self.output, "connected with " + self.KEY), (self.other_output, "another turn's output")):
            with open(name, "w", encoding="utf-8") as f:
                f.write(body)
        os.makedirs(os.path.join(self.dir.name, "paste-cache"))
        self.paste = os.path.join(self.dir.name, "paste-cache", "feedc0de.txt")
        with open(self.paste, "w", encoding="utf-8") as f:
            f.write(self.LONG)

    def everything(self):
        """Every byte under the folders an erase reaches: the logs, the prompt history, the paste cache, ctxtree's own"""
        out = b""
        for top, _, names in os.walk(self.dir.name):
            for name in sorted(names):
                with open(os.path.join(top, name), "rb") as f:
                    out += f.read()
        return out

    def shape(self):
        s = ctxtree.Session(self.path)
        return ([(t.n, t.who, t.line, t.commits, [(c.name, c.id, c.line) for c in t.calls()]) for t in s.turns],
                [[t.n for t in ep] for ep in s.episodes()])

    def test_it_says_what_it_would_do_and_does_nothing_without_the_yes(self):
        before = self.everything()
        plan = ctxtree.erase(ctxtree.Session(self.path), "t2", "a password pasted by mistake")
        self.assertFalse(plan["done"])
        self.assertEqual((plan["rows"], plan["copies"], plan["subagents"], plan["history"]), (10, 3, 1, 1))
        self.assertEqual(plan["also"], ["t4"])               # another turn quotes it: that one is its own to erase
        self.assertEqual(self.everything(), before)
        self.assertFalse(any(t.aside for t in ctxtree.Session(self.path).turns))
        said = ctxtree.say_erase(plan)
        self.assertIn("cannot be undone", said)
        self.assertIn("--yes", said)
        self.assertIn("t4", said)
        self.assertNotIn(self.KEY, said)

    def test_the_words_are_gone_from_every_place_and_the_session_reads_as_it_did_around_them(self):
        ctxtree.session_nodes([self.path])                                    # recall's index holds the words too
        # and so does what a version before 0.3.0 left of the session: the fill's index, the questions its bench kept
        index = ctxtree.recall_cache(self.sid)
        older = [ctxtree.recall_cache(self.sid, "fill"), os.path.join(ctxtree.state_dir(), "bench", self.sid[:8] + ".json")]
        for path in older:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                json.dump({"session": self.sid, "questions": [{"q": "which token?", "a": self.KEY}]}, f)
        self.assertTrue(os.path.exists(index))
        self.assertGreater(self.everything().count(self.KEY.encode()), 15)
        shape, size = self.shape(), os.path.getsize(self.path)
        with open(self.path, "rb") as f:
            lines = f.readlines()
        done = ctxtree.erase(ctxtree.Session(self.path), "t2", "a password pasted by mistake", yes=True, now=1796800000)
        self.assertTrue(done["done"])
        self.assertEqual((done["rows"], done["copies"], done["subagents"], done["history"]), (10, 3, 1, 1))
        # the token is left only where turn 4 quotes it, which the result names
        left = self.everything()
        self.assertEqual(left.count(self.KEY.encode()), 1)
        self.assertEqual(done["also"], ["t4"])
        with open(self.path, "rb") as f:
            now_ = f.readlines()
        self.assertEqual((os.path.getsize(self.path), len(now_)), (size, len(lines)))      # in place, line for line
        self.assertEqual([len(x) for x in now_], [len(x) for x in lines])
        for k in (0, 1, 16, 19, 20, 21):                                                    # the turns around it: byte for byte
            self.assertEqual(now_[k], lines[k])
        for k in (11, 13, 14):                              # and inside it, what Claude Code wrote about itself: its tools
            self.assertEqual(now_[k], lines[k])
        self.assertEqual(json.loads(now_[15])["records"], [{"from": "prompt", "to": "request", "note": "kept as typed"},
                                                           {"sample": "[erased]"}])   # of such a row, only its quote of the turn
        rows = [json.loads(x) for x in now_]
        self.assertEqual(rows[2]["uuid"], "b1")
        self.assertEqual((rows[2]["parentUuid"], rows[2]["promptId"], rows[2]["origin"]), ("a2", "p2", {"kind": "human"}))
        self.assertEqual(rows[2]["message"], {"role": "user", "content": "[erased]"})
        self.assertEqual(rows[3], {"type": "last-prompt", "lastPrompt": "[erased]", "leafUuid": "b1", "sessionId": self.sid})
        self.assertEqual(rows[5]["message"]["usage"], {"input_tokens": 11, "output_tokens": 7, "cache_read_input_tokens": 900})
        # a thinking block can't stay one with another's words under its signature: a block of text in its place
        self.assertEqual(rows[5]["message"]["content"], [{"type": "text", "text": "[erased]"}])
        self.assertEqual(rows[6]["message"]["content"][0], {"type": "tool_use", "id": "u1", "name": "Bash",
                                                            "input": {"command": "git commit"}})   # that it committed is kept
        self.assertEqual(rows[7]["toolUseResult"], {})
        self.assertEqual(rows[8]["message"]["content"][0]["input"], {})
        self.assertEqual(rows[11]["durationMs"], 4200)
        self.assertEqual(rows[17]["message"]["content"][0]["text"], "[erased]")              # the copy a turn later
        self.assertEqual(rows[17]["hash"], "h1")
        self.assertEqual(self.shape(), shape)                # the same turns, calls, commits and stretches of work
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ctxtree.main(["check", self.path]), 0)
        # its subagent's log and what named it
        with open(self.sub, encoding="utf-8") as f:
            sub = [json.loads(x) for x in f]
        self.assertEqual([x["uuid"] for x in sub], ["s1", "s2", "s3", "s4"])
        self.assertEqual(sub[3]["message"]["content"][0]["text"], "[erased]")
        with open(self.meta, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"toolUseId": "u2", "agentType": "general-purpose", "description": "[erased]"})
        # the prompt history: this session's prompt at that minute, not the others; and what was pasted with it
        with open(self.history, encoding="utf-8") as f:
            hist = [json.loads(x) for x in f]
        self.assertEqual(hist[0]["display"], "set up the release for the widget library")
        self.assertEqual((hist[1]["display"], hist[1]["pastedContents"], hist[1]["sessionId"]), ("[erased]", {}, self.sid))
        self.assertEqual(hist[2]["display"], "use this for staging: something else")
        self.assertFalse(os.path.exists(self.paste))
        self.assertEqual((os.path.exists(self.output), os.path.exists(self.other_output), done["outputs"]), (False, True, 1))
        # ctxtree's own: recall's index is gone (it is made again from what is left), and so is what an older version
        # kept of the session, which nothing reads now; the views say erased
        self.assertEqual([os.path.exists(path) for path in [index] + older], [False, False, False])
        s = ctxtree.Session(self.path)
        self.assertEqual(s.turns[1].aside, {"why": "a password pasted by mistake", "at": 1796800000, "erased": 1796800000})
        text = ctxtree.fold(s, None)[0]
        self.assertRegex(text, r"### t2 · you · Nov \d+ \d\d:\d\d · erased")
        self.assertIn("a password pasted by mistake", text)
        self.assertIn("Its words are gone from the log", text)
        self.assertNotIn("open t2", text)
        self.assertRegex(text, r"e2 · .*1 turn \(t2\) · 1 commit · erased: a password pasted by mistake")   # its commit still ends it
        self.assertIn("[erased]", ctxtree.open_node(s, "t2"))
        nodes = ctxtree.session_nodes([self.path])
        self.assertEqual([x for n, x in nodes if n.endswith(" t2")][0][:6], "erased")
        self.assertNotIn("t2 (", ctxtree.standing(s, chars=10 ** 6))                         # not among your latest words

    def test_it_is_refused_where_it_cannot_be_done_whole(self):
        s = ctxtree.Session(self.path)
        with self.assertRaises(ValueError):
            ctxtree.erase(s, "t2.1", "one call alone", yes=True)
        with self.assertRaises(ValueError):
            ctxtree.erase(s, "t2", "", yes=True)                      # no word on why, and not set aside before
        ctxtree.set_aside(s, "t2", "set aside earlier, with these words", now=1796800000)
        done = ctxtree.erase(ctxtree.Session(self.path), "t2", "", yes=True, now=1796800005)   # its own words stand
        self.assertEqual(ctxtree.Session(self.path).turns[1].aside["why"], "set aside earlier, with these words")
        again = ctxtree.erase(ctxtree.Session(self.path), "t2", "", yes=True)
        self.assertEqual((done["rows"], again["rows"], again["chars"]), (10, 0, 0))            # done once is done
        # the newest turn of a session still being written: not yet
        with self.assertRaises(ValueError) as stop:
            ctxtree.erase(ctxtree.Session(self.path), "t4", "the quote too", yes=True)
        self.assertIn("still being written", str(stop.exception))
        os.utime(self.path, (time.time() - 3600, time.time() - 3600))
        opening = ctxtree.write_opening(ctxtree.Session(self.path), None)       # a fold waiting for its /clear holds it
        self.assertIn(self.KEY.encode(), self.everything())
        ctxtree.erase(ctxtree.Session(self.path), "t4", "the quote too", yes=True)
        self.assertEqual(self.everything().count(self.KEY.encode()), 0)
        with open(opening, encoding="utf-8") as f:
            self.assertIn("the quote too", f.read())                            # written again, from what is left

    def test_the_command_asks_for_the_yes(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = ctxtree.main(["erase", *args])
            return code, out.getvalue()
        code, out = run(self.sid[:8], "t2", "a", "password", "pasted", "by", "mistake")
        self.assertEqual(code, 0)
        self.assertIn("cannot be undone", out)
        self.assertIn(self.KEY.encode(), self.everything())
        code, out = run(self.sid[:8], "t2", "a password pasted by mistake", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("Erased t2 in eeee5555", out)
        self.assertIn("t4", out)
        self.assertEqual(self.everything().count(self.KEY.encode()), 1)
        with self.assertRaises(SystemExit):
            run(self.sid[:8], "t9", "no such turn", "--yes")


class EraseText(unittest.TestCase):
    """On the person's word one exact text (a key, a password) is taken out of every session on the machine and of
    ctxtree's own files, wherever it spread: [erased] stands in its place, and every other word stays"""

    KEY, LONG = Erase.KEY, Erase.LONG

    def setUp(self):
        from unittest import mock
        Erase.setUp(self)  # one session that holds the key in a prompt, thinking, a command, its output, a subagent
        self.tops = ctxtree.elsewhere_tops
        env = mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.dir.name, "XDG_DATA_HOME")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDECODE", None)
        # another project's session: the key came back there in a command's output, in what Claude Code noted of the
        # project's instructions, and in the name of a branch
        self.sid2 = "ffff6666-0000-4000-8000-000000000000"
        folder2 = os.path.join(self.root, ctxtree.folder_key(WORK_APP))
        os.makedirs(os.path.join(folder2, "memory"))
        self.path2 = os.path.join(folder2, self.sid2 + ".jsonl")
        self.rows2 = [
            dict(human("why does staging refuse us?", 1), uuid="x1", sessionId=self.sid2, cwd=WORK_APP),
            {"type": "attachment", "uuid": "x2", "timestamp": ts(1), "sessionId": self.sid2, "attachment": {
                "type": "instructions", "content": "Project notes.\nSTAGING_TOKEN=%s\nNever commit it." % self.KEY}},
            dict(use("y1", "v1", "Bash", {"command": "env | grep STAGING"}, 2), uuid="x3", sessionId=self.sid2),
            dict(result("v1", "STAGING_TOKEN=" + self.KEY, 2), uuid="x4", sessionId=self.sid2,
                 gitBranch="try/" + self.KEY),
            dict(says("y2", "The token is set; the host is wrong.", 3), uuid="x5", sessionId=self.sid2),
            dict(human("<command-name>/compact</command-name>", 4), uuid="x6", sessionId=self.sid2),
            dict(human("fix the host then", 5), uuid="x7", sessionId=self.sid2),
            dict(says("y3", "Fixed.", 6), uuid="x8", sessionId=self.sid2)]
        write_session(self.path2, self.rows2)
        self.note = os.path.join(folder2, "memory", "staging.md")  # Claude Code's notes on the project
        with open(self.note, "w", encoding="utf-8") as f:
            f.write("# Staging\n\nThe token is %s (from the wiki).\n" % self.KEY)
        # ctxtree's own: an opening, the words of a turn set aside, recall's index, titles, an archive of the session
        self.opening = os.path.join(ctxtree.state_dir(), "opening-eeee5555.md")
        with open(self.opening, "w", encoding="utf-8", newline="\n") as f:  # the same bytes on every system
            f.write("## Map\n\nt2 · you: use this for staging: %s\n" % self.KEY)
        ctxtree.save_aside(self.sid, [{"lines": [3, 13], "why": "pasted %s by mistake" % self.KEY, "at": 5, "node": "t2"}])
        self.index = ctxtree.recall_cache(self.sid)
        os.makedirs(os.path.dirname(self.index))
        with open(self.index, "w", encoding="utf-8") as f:
            json.dump({"nodes": [{"node": "t2", "text": "use this for staging: " + self.KEY}]}, f)
        with open(ctxtree.titles_file(), "w", encoding="utf-8") as f:
            json.dump({self.sid: {"e1": "the staging token " + self.KEY}, "other": {"e1": "the dock badge"}}, f)
        self.archive = ctxtree.keep(self.path)[0]["archive"]
        # elsewhere: not Claude Code's logs and not ctxtree's. Named, and never changed
        self.backup = os.path.join(self.dir.name, "file-history", "ab", "env.py@v1")
        os.makedirs(os.path.dirname(self.backup))
        self.settings = os.path.join(self.dir.name, "settings.json")
        for name, body in ((self.backup, "TOKEN = '%s'\n" % self.KEY), (self.settings, json.dumps({"env": {"T": self.KEY}}))):
            with open(name, "w", encoding="utf-8") as f:
                f.write(body)
        places = mock.patch.object(ctxtree, "elsewhere_tops", return_value=[self.dir.name])
        places.start()
        self.addCleanup(places.stop)
        long_ago = time.time() - 3600  # none of it is being written now
        for path in (self.path, self.path2, self.sub):
            os.utime(path, (long_ago, long_ago))

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def reached(self):
        """Every byte erase by text may change: all under the temporary home but the two files that are elsewhere"""
        out = b""
        for top, _, names in os.walk(self.dir.name):
            for name in sorted(names):
                full = os.path.join(top, name)
                if full not in (self.backup, self.settings) and not full.endswith(".tar.gz"):
                    out += self.read(full)
        return out

    def archived(self):
        import tarfile
        with tarfile.open(self.archive, "r:gz") as tar:
            return b"".join(tar.extractfile(m).read() for m in tar if m.isfile())

    def test_without_the_yes_it_says_where_the_text_is_and_writes_nothing(self):
        before, packed = self.reached(), self.read(self.archive)
        r = ctxtree.erase_text(self.KEY)
        self.assertEqual((self.reached(), self.read(self.archive)), (before, packed))
        self.assertEqual((r["done"], r["found"]), (False, True))
        both = {x["session"]: x for x in r["sessions"]}
        self.assertEqual(sorted(both), [self.sid, self.sid2])
        self.assertEqual(both[self.sid]["nodes"], ["t2", "t3", "t4"])  # where it was pasted, and where it came back
        self.assertEqual(both[self.sid]["beside"], 3)                  # the subagent's log, what names it, the output
        self.assertEqual(both[self.sid2]["nodes"], ["t1"])
        self.assertEqual((r["thinking"], r["history"], r["archives"], r["left"]), (1, 1, 1, 1))
        self.assertEqual(r["loose"], 2)                                # the pasted text, the project's notes
        self.assertEqual(sorted(r["elsewhere"]), sorted([self.backup, self.settings]))
        said = ctxtree.say_erase_text(r)
        self.assertNotIn(self.KEY, said)                               # it never says the text itself
        self.assertIn("This would erase that text (%d characters" % len(self.KEY), said)
        self.assertIn("eeee5555", said)
        self.assertIn("t2, t3, t4", said)
        self.assertIn("change it where it was issued", said)
        self.assertIn("erase --text --yes", said)
        self.assertIn("not changed", said)

    def test_with_the_yes_the_text_is_gone_wherever_it_reaches_and_every_other_word_stays(self):
        shape = [ctxtree.erase_shape(ctxtree.Session(p)) for p in (self.path, self.path2)]
        sizes = {p: os.path.getsize(p) for p in (self.path, self.path2, self.sub, self.history, self.paste, self.output,
                                                 self.note)}
        elsewhere = (self.read(self.backup), self.read(self.settings))
        written = {p: os.path.getmtime(p) for p in (self.path, self.path2, self.sub)}
        r = ctxtree.erase_text(self.KEY, yes=True)
        self.assertTrue(r["done"])
        # an old log keeps its time: which session of a folder is the newest is told by it
        self.assertEqual({p: os.path.getmtime(p) for p in written}, written)
        key = self.KEY.encode()
        self.assertEqual(self.reached().count(key), 1)   # the one row that names it as its branch: left, and counted
        self.assertEqual(r["left"], 1)
        self.assertNotIn(key, self.archived())           # ctxtree's own archive of the session
        self.assertEqual((self.read(self.backup), self.read(self.settings)), elsewhere)  # named, and not changed
        self.assertEqual(sorted(r["elsewhere"]), sorted([self.backup, self.settings]))
        for path, size in sizes.items():                 # each file as long as it was: nothing after a row has moved
            self.assertEqual(os.path.getsize(path), size, path)
        for path, rows in ((self.path, self.rows), (self.path2, self.rows2)):
            lines = self.read(path).splitlines()
            self.assertEqual(len(lines), len(rows))
            self.assertTrue(all(isinstance(json.loads(x), dict) for x in lines))
        self.assertEqual([ctxtree.erase_shape(ctxtree.Session(p)) for p in (self.path, self.path2)], shape)
        s = ctxtree.Session(self.path)
        t2 = s.turns[1]
        self.assertEqual(t2.words, "use this for staging: The staging database password is [erased], and it was "
                                   "pasted here by mistake.")  # the rest of the message is as it was typed
        rows = [json.loads(x) for x in self.read(self.path).splitlines()]
        self.assertEqual(rows[5]["message"]["content"], [{"type": "text", "text": "[erased]"}])  # the thinking, whole
        self.assertEqual(rows[5]["message"]["usage"], self.rows[5]["message"]["usage"])
        self.assertEqual(rows[6]["message"]["content"][0]["input"],
                         {"command": "echo [erased] | psql && git commit -m staging", "timeout": 5000})
        self.assertEqual(rows[13], self.rows[13])        # Claude Code's own record of its tools: untouched
        other = [json.loads(x) for x in self.read(self.path2).splitlines()]
        self.assertEqual(other[1]["attachment"]["content"], "Project notes.\nSTAGING_TOKEN=[erased]\nNever commit it.")
        self.assertEqual(other[3]["gitBranch"], "try/" + self.KEY)
        self.assertEqual(other[3]["message"]["content"][0]["content"], "STAGING_TOKEN=[erased]")
        self.assertIn(b"200 OK for [erased]", self.read(self.sub))
        with open(self.meta, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["description"].strip(), "check [erased]")
        self.assertEqual(self.read(self.output).decode().strip(), "connected with [erased]")
        self.assertEqual(self.read(self.other_output), b"another turn's output")
        self.assertIn(b"The token is [erased]", self.read(self.note))
        history = [json.loads(x) for x in self.read(self.history).splitlines()]
        self.assertEqual(len(history), 3)
        self.assertEqual(history[2]["display"], "use this for staging: something else")
        self.assertIn("[erased]", self.read(self.paste).decode())
        self.assertEqual(self.read(self.opening), b"## Map\n\nt2 \xc2\xb7 you: use this for staging: [erased]\n")
        self.assertEqual(ctxtree.load_aside(self.sid)[0]["why"], "pasted [erased] by mistake")
        self.assertFalse(os.path.exists(self.index))     # recall's index: made again from the log when next asked
        with open(ctxtree.titles_file(), encoding="utf-8") as f:
            titles = json.load(f)
        self.assertEqual(titles[self.sid]["e1"], "the staging token [erased]")
        self.assertEqual(titles["other"], {"e1": "the dock badge"})
        said = ctxtree.say_erase_text(r)
        self.assertNotIn(self.KEY, said)
        self.assertIn("Erased that text", said)
        self.assertIn("1 row still holds it in a field that names the row", said)
        again = ctxtree.erase_text(self.KEY, yes=True)   # and a second run has nothing left to do
        self.assertEqual((again["rows"], again["files"], again["own"], again["archives"], again["history"]),
                         (0, [], [], 0, 0))
        self.assertIn("is in none of Claude Code's logs here", ctxtree.say_erase_text(again))

    def test_a_text_in_another_shape_in_the_file_is_found_as_json_writes_it(self):
        text = 'päss "wörd"\\n9'  # letters beyond ASCII, quotes, a backslash: no run of it is plain
        rows = self.rows2 + [dict(says("y4", "it is " + text + " now", 7), uuid="x9", sessionId=self.sid2)]
        with open(self.path2, "w", encoding="utf-8") as f:   # one row written with those letters escaped, one kept
            f.write("".join(json.dumps(e, ensure_ascii=(i % 2 == 0)) + "\n" for i, e in enumerate(rows)))
            f.write(json.dumps(dict(says("y5", "and again " + text, 8), uuid="x10", sessionId=self.sid2),
                               ensure_ascii=False) + "\n")
        ctxtree.save_aside(self.sid2, [{"lines": [1, 2], "why": "said " + text, "at": 5, "node": "t1"}])
        r = ctxtree.erase_text(text, yes=True)
        self.assertEqual(r["sessions"][0]["rows"], 2)
        after = [json.loads(x) for x in self.read(self.path2).splitlines()]
        self.assertEqual(after[8]["message"]["content"][0]["text"], "it is [erased] now")
        self.assertEqual(after[9]["message"]["content"][0]["text"], "and again [erased]")
        self.assertEqual(ctxtree.load_aside(self.sid2)[0]["why"], "said [erased]")

    def test_a_log_that_would_read_as_other_turns_without_the_text_is_left_and_said(self):
        before = self.read(self.path2)
        r = ctxtree.erase_text("command-name", yes=True)  # what tells a command's turn from one the person typed
        self.assertEqual(self.read(self.path2), before)
        self.assertEqual(r["refused"], [self.path2])
        self.assertIn("would read as other turns", ctxtree.say_erase_text(r))

    def test_a_short_text_is_refused_and_none_is_taken_from_the_command_line(self):
        for text in ("short", "   abc   ", ""):
            with self.assertRaises(ValueError):
                ctxtree.erase_text(text)
        before = self.reached()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stdout(io.StringIO()):
            ctxtree.main(["erase", "--text", self.KEY, "--yes"])
        self.assertIn("never given on the command line", str(stop.exception))
        self.assertEqual(self.reached(), before)

    def piped(self, argv, text):
        from unittest import mock
        stdin = mock.Mock(isatty=lambda: False, buffer=io.BytesIO(text.encode("utf-8")))
        with mock.patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(io.StringIO()) as out:
            code = ctxtree.main(argv)
        return code, out.getvalue()

    def test_the_command_takes_the_text_from_a_pipe_and_never_prints_it(self):
        before = self.reached()
        code, said = self.piped(["erase", "--text"], self.KEY + "\n")  # the line's end is the pipe's, not the text's
        self.assertEqual((code, self.reached()), (0, before))
        self.assertIn("This would erase that text", said)
        self.assertNotIn(self.KEY, said)
        code, said = self.piped(["erase", "--text", "--yes"], self.KEY + "\n")
        self.assertIn("Erased that text", said)
        self.assertNotIn(self.KEY, said)
        self.assertEqual(self.reached().count(self.KEY.encode()), 1)

    def test_at_a_prompt_the_text_is_asked_for_once_and_not_shown_and_the_run_goes_on_when_told(self):
        from unittest import mock
        for answer, gone in (("no", False), ("erase", True)):
            stdin = mock.Mock(isatty=lambda: True)
            with mock.patch.object(sys, "stdin", stdin), mock.patch("getpass.getpass", return_value=self.KEY) as asked, \
                    mock.patch("builtins.input", return_value=answer), contextlib.redirect_stdout(io.StringIO()) as out:
                ctxtree.main(["erase", "--text"])
            self.assertEqual(asked.call_count, 1)
            self.assertNotIn(self.KEY, out.getvalue())
            self.assertEqual("Erased that text" in out.getvalue(), gone)
            self.assertEqual(self.reached().count(self.KEY.encode()) == 1, gone)

    def test_runwatch_is_asked_to_forget_each_session_and_a_session_still_written_is_named(self):
        from unittest import mock
        os.utime(self.path2, None)  # written just now
        events = os.path.join(os.path.dirname(ctxtree.state_dir()), "runwatch", "events.jsonl")  # its own record
        os.makedirs(os.path.dirname(events))
        with open(events, "w", encoding="utf-8") as f:
            f.write(json.dumps({"session_id": self.sid, "last_assistant_message": "It was: " + self.KEY}) + "\n")
        self.tops_ = [self.dir.name, os.path.dirname(events)]
        with mock.patch.object(ctxtree, "runwatch_exe", return_value="/bin/runwatch"), \
                mock.patch.object(ctxtree, "elsewhere_tops", return_value=self.tops_), \
                mock.patch.object(ctxtree, "runwatch_forget", return_value=True) as forget:
            dry = ctxtree.erase_text(self.KEY)
            self.assertEqual(forget.call_count, 0)
            self.assertNotIn(events, dry["elsewhere"])  # it will be asked to forget: not called another's to deal with
            self.assertIn("would be cleared too", ctxtree.say_erase_text(dry))
            r = ctxtree.erase_text(self.KEY, yes=True)
        self.assertIn(events, r["elsewhere"])           # this runwatch forgot nothing: what it still holds is named
        self.assertEqual(sorted(c.args[0] for c in forget.call_args_list), [self.sid, self.sid2])
        self.assertEqual(r["forgot"], [self.sid, self.sid2])
        self.assertEqual(dry["running"], [self.sid2])
        said = ctxtree.say_erase_text(r)
        self.assertIn("runwatch's own record of each of those sessions is cleared too", said)
        self.assertIn("Still being written: ffff6666", said)

    def test_a_folder_elsewhere_with_a_great_many_files_is_read_only_so_far_and_named(self):
        from unittest import mock
        work = os.path.join(self.dir.name, "jobs")  # a job's working files: thousands of them on a real machine
        os.makedirs(os.path.join(work, "tmp"))
        for k in range(5):
            with open(os.path.join(work, "tmp", "f%d.log" % k), "w", encoding="utf-8") as f:
                f.write("built with %s" % self.KEY if k == 4 else "built")
        with mock.patch.object(ctxtree, "ERASE_LOOK", 3):
            r = ctxtree.erase_text(self.KEY)
        self.assertEqual(r["unread"], [work])
        self.assertEqual(sorted(r["elsewhere"]), sorted([self.backup, self.settings]))  # the others, read as before
        self.assertIn("Not read through", ctxtree.say_erase_text(r))
        whole = ctxtree.erase_text(self.KEY)
        self.assertEqual((whole["unread"], len(whole["elsewhere"])), ([], 3))

    def test_the_other_places_it_looks_in_are_claude_codes_folder_other_tools_and_the_shells(self):
        tops = self.tops()  # the list as it stands on a machine: looked in, named, never changed
        self.assertEqual(tops[0], self.dir.name)                       # the rest of Claude Code's own folder
        self.assertIn(os.path.join(os.path.dirname(ctxtree.state_dir()), "runwatch"), tops)
        self.assertIn(os.path.expanduser("~/.bash_history"), tops)


class EraseLive(unittest.TestCase):
    """An interactive session's log as Claude Code 2.1.340 writes it (the trial of 2026-12-09): the turn's rows sit
    among Claude Code's record of itself, a subagent hands back in a later turn, a background command reports later
    still, and the next prompt is typed seconds after. Only the turn's words go, wherever they went."""

    KEY = "sk-live-NUMBAT-4417-do-not-keep-this-token"            # what must be gone afterwards
    ASKED = "use this for staging: the password is " + KEY + ", pasted by mistake"
    ENV = "<system-reminder>\n# Environment\n - Primary working directory: %s\n - Platform: linux\n</system-reminder>" % APP
    RULES = ("<system-reminder>\nCodebase and user instructions are shown below.\nAlways run `make check` before a "
             "commit.\n</system-reminder>")
    SYSTEM = "You are the agent for this terminal. Keep answers short, and say what you checked before you call it done."
    HOOKED = "<system-reminder>\nUserPromptSubmit hook: rules checked for: " + ASKED + "\n</system-reminder>"
    HOOK = "python3 /home/me/.local/share/watcher/hook.py"
    REPORT = "[Subagent hand-back] The report follows:\n I ran the check. It printed:\n \n " + KEY + "\n"

    def setUp(self):
        Recall.setUp(self)
        sid = "ffff6666-0000-4000-8000-000000000000"
        self.sid, self.path = sid, os.path.join(self.where, sid + ".jsonl")
        self.late = os.path.join(self.dir.name, "claude-1000", "app", sid, "tasks", "bg77.output")   # under the temp folder
        os.makedirs(os.path.dirname(self.late))
        with open(self.late, "w", encoding="utf-8") as f:
            f.write(self.KEY + "\n")

        def r(e, uuid, parent=None, **more):
            return dict(e, uuid=uuid, parentUuid=parent, sessionId=sid, cwd=APP, version="2.1.340", **more)

        def note(kind, body, text, uuid):          # one of Claude Code's notes about the session, and how it reads
            return {"type": "attachment", "uuid": uuid, "timestamp": ts(60), "sessionId": sid,
                    "attachment": dict({"type": kind}, **body), "rendered": [{"content": text}], "renderedRole": "user"}

        def asked(rid, m):                         # its record of a request: no words, only how it was made
            return {"type": "api-request", "sessionId": sid, "id": rid, "timestamp": ts(m), "version": "2.1.340",
                    "params": {"model": "claude-haiku-5-5", "thinking": {"type": "adaptive", "display": "updates"}},
                    "tail": ["h1", "h2"], "cacheControl": [{"path": ["system"], "value": {"type": "ephemeral", "ttl": "1h"}}]}

        def stopped(uuid, m):
            return {"type": "system", "subtype": "stop_hook_summary", "hookInfos": [{"command": self.HOOK, "durationMs": 12}],
                    "uuid": uuid, "timestamp": ts(m), "sessionId": sid}
        think = {"type": "assistant", "timestamp": ts(60.05), "message": {"id": "m1", "role": "assistant", "content": [
            {"type": "thinking", "thinking": "", "signature": "c2lnbmVk" * 12}]}}
        self.rows = [
            {"type": "mode", "mode": "normal", "sessionId": sid},
            r(human(self.ASKED, 60), "a1"),                                                             # t1, line 2
            note("environment", {"snapshot": {"workingDirectory": APP, "platform": "linux"}}, self.ENV, "n1"),
            note("model", {"identity": {"modelId": "claude-haiku-5-5"}}, "<system-reminder>The model is claude-haiku-5-5.</system-reminder>", "n2"),
            note("agent_listing_delta", {"addedTypes": ["general-purpose"]}, "<system-reminder>Agents: general-purpose</system-reminder>", "n3"),
            note("instructions", {"files": [APP + "/CLAUDE.md"]}, self.RULES, "n4"),
            {"type": "attachment", "uuid": "n5", "timestamp": ts(60), "sessionId": sid, "renderedRole": "user",
             "attachment": {"type": "hook_additional_context", "hookName": "UserPromptSubmit",
                            "content": ["rules checked for: " + self.ASKED]}, "rendered": [{"content": self.HOOKED}]},
            # the first request's record: what Claude Code put before the prompt, then the prompt; and its system prompt
            {"type": "api-request-blob", "hash": "h1", "sessionId": sid, "message": {"role": "user", "content": [
                {"type": "text", "text": self.ENV}, {"type": "text", "text": self.RULES},
                {"type": "text", "text": self.HOOKED}, {"type": "text", "text": self.ASKED}]}},
            {"type": "api-request-blob", "hash": "h2", "sessionId": sid, "message": {"role": "system", "content": [
                {"type": "text", "text": self.SYSTEM}, {"type": "text", "text": "The folder is %s, on linux." % APP}],
                "output_config": {"effort": "medium"}}},
            asked("q1", 60),                                                                            # line 10
            {"type": "last-prompt", "lastPrompt": self.ASKED[:60], "leafUuid": "a1", "sessionId": sid},
            {"type": "ai-title", "aiTitle": "Staging password setup", "sessionId": sid},
            r(think, "a2", "a1", thinkingDisplay="updates", promptCacheRequested="1h",
              serverClassifierRequest="a0afd415-65ea-4afd-8580-ef20a2814a27"),
            r(use("m1", "u1", "Bash", {"command": "echo " + self.KEY, "description": "Print the staging password"}, 60.05),
              "a3", "a2", promptCacheRequested="1h", wireToolInputs={"u1": json.dumps({"command": "echo " + self.KEY})}),
            r(result("u1", self.KEY, 60.05), "a4", "a3", toolUseResult={"stdout": self.KEY, "stderr": "", "interrupted": False},
              permissionDecision={"decision": "accept", "source": "config"}),
            r(use("m1", "u3", "Bash", {"command": "sleep 300; echo " + self.KEY, "run_in_background": True,
                                       "description": "Print " + self.KEY + " late"}, 60.06), "a5", "a4"),
            r(result("u3", "Command running in background with ID: bg77. Output is being written to: %s. You will be "
                           "notified when it completes." % self.late, 60.06), "a6", "a5"),
            r(use("m1", "u2", "Agent", {"description": "check the token", "subagent_type": "general-purpose",
                                        "prompt": "is " + self.KEY + " valid?"}, 60.07), "a7", "a6"),
            r(result("u2", "Async agent launched successfully.", 60.07), "a8", "a7",                    # line 19
              toolUseResult={"isAsync": True, "status": "async_launched", "agentId": "ab12", "resolvedModel": "claude-haiku-5-5",
                             "prompt": "is " + self.KEY + " valid?"},
              serverClassifierContext={"context": {"live_cwd": APP, "platform": "linux"}}),
            r(says("m2", "The command printed " + self.KEY + ". The subagent is still running.", 60.1), "a9", "a8"),
            stopped("a10", 60.1),
            {"type": "system", "subtype": "turn_duration", "durationMs": 7222, "uuid": "a11", "timestamp": ts(60.1), "sessionId": sid},
            r(human("Reply with only the word: second", 60.2), "b1", "a11"),                            # t2, line 23
            asked("q2", 60.2),
            r(says("m3", "second", 60.2), "b2", "b1"),
            stopped("b3", 60.2),
            # what the subagent handed back, in a turn of its own; and the reply to it
            r({"type": "user", "timestamp": ts(60.25), "isMeta": True,
               "origin": {"kind": "peer", "from": "ab12", "senderTaskId": "ab12", "body": self.REPORT},
               "message": {"role": "user", "content": "Another Claude session sent a message:\n<agent-message from=\"ab12\">\n"
                                                      + self.REPORT + "</agent-message>"}}, "c1", "b2"),   # t3, line 27
            r(says("m4", "All of it: " + self.KEY + ".", 60.3), "c2", "c1"),
            r({"type": "user", "timestamp": ts(60.4), "origin": {"kind": "task-notification"}, "message": {
                "role": "user", "content": "<task-notification>\n<task-id>ab12</task-id>\n<tool-use-id>u2</tool-use-id>\n"
                "<status>completed</status>\n<summary>Agent \"check the token\" finished</summary>\n<result>valid: "
                + self.KEY + "</result>\n</task-notification>"}}, "d1", "c2"),                            # t4, line 29
            r(says("m5", "Noted.", 60.4), "d2", "d1"),
            r(human("what is left to do before the release?", 64), "e1", "d2"),                         # t5, line 31
            asked("q3", 64),
            # the background command's notice, landing while the agent worked
            {"type": "queue-operation", "operation": "enqueue", "timestamp": ts(64), "sessionId": sid,
             "content": "<task-notification>\n<task-id>bg77</task-id>\n<tool-use-id>u3</tool-use-id>\n<output-file>%s</output-file>\n"
                        "<status>completed</status>\n<summary>Background command \"Print %s late\" completed (exit code 0)"
                        "</summary>\n</task-notification>" % (self.late, self.KEY)},
            r(says("m6", "Two commits wait for a pull request.", 64), "e2", "e1"),
            # a later request's record of the turn's reply: its thinking and its call, as they were sent     (line 35)
            {"type": "api-request-blob", "hash": "h3", "sessionId": sid, "message": {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "", "signature": "c2lnbmVk" * 12},
                {"type": "tool_use", "id": "u1", "name": "Bash", "input": {"command": "echo " + self.KEY}}]}}]
        write_session(self.path, self.rows)
        subs = os.path.join(self.path[:-len(".jsonl")], "subagents")
        os.makedirs(subs)
        self.sub = os.path.join(subs, "agent-ab12.jsonl")
        write_session(self.sub, [
            dict(human("is " + self.KEY + " valid?", 60.07), isSidechain=True, uuid="s1", sessionId=sid),
            note("instructions", {"files": [APP + "/CLAUDE.md"]}, self.RULES, "s2"),
            {"type": "api-request-blob", "hash": "h9", "sessionId": sid, "message": {"role": "system", "content": [
                {"type": "text", "text": self.SYSTEM}]}},
            dict(says("sm1", "The token " + self.KEY + " works.", 60.2), isSidechain=True, uuid="s3")])
        with open(self.sub[:-len(".jsonl")] + ".meta.json", "w", encoding="utf-8") as f:
            json.dump({"toolUseId": "u2", "agentType": "general-purpose", "description": "check the token"}, f)
        self.history = os.path.join(self.dir.name, "history.jsonl")
        t1 = int(ctxtree.when(self.rows[1]) * 1000)
        with open(self.history, "w", encoding="utf-8") as f:
            for display, at in (("use this for staging: the password is [Pasted text #1 +1 lines]", t1 + 300),
                                ("Reply with only the word: second", t1 + 12200), ("/exit", t1 + 20000),
                                ("what is left to do before the release?", t1 + 30000)):   # typed while the agent worked
                f.write(json.dumps({"display": display, "pastedContents": {}, "project": APP, "sessionId": sid,
                                    "timestamp": at}) + "\n")

    def lines(self, path=None):
        with open(path or self.path, "rb") as f:
            return f.readlines()

    def test_claude_codes_own_record_of_the_session_is_left_whole(self):
        before, sub = self.lines(), self.lines(self.sub)
        done = ctxtree.erase(ctxtree.Session(self.path), "t1", "a password pasted by mistake", yes=True, now=1796800000)
        after, rows = self.lines(), [json.loads(x) for x in self.lines()]
        self.assertEqual([len(x) for x in after], [len(x) for x in before])
        # its notes about itself, its system prompt, its requests: byte for byte, and so are the turns around it
        for k in (1, 3, 4, 5, 6, 9, 10, 22, 23, 24, 25, 26, 31, 32, 34):
            self.assertEqual(after[k - 1], before[k - 1], "line %d" % k)
        # of the first request's record, only the turn's words: the prompt, and what a hook said of it
        self.assertEqual([x["text"] for x in rows[7]["message"]["content"]], [self.ENV, self.RULES, "[erased]", "[erased]"])
        self.assertEqual(rows[6]["attachment"]["content"], ["[erased]"])
        self.assertEqual(rows[34]["message"]["content"], [                    # and of a later one, the reply as it was sent
            {"type": "text", "text": "[erased]"}, {"type": "tool_use", "id": "u1", "name": "Bash", "input": {"command": "[erased]"}}])
        self.assertEqual(rows[1]["message"]["content"], "[erased]")
        self.assertEqual((rows[10]["lastPrompt"], rows[11]["aiTitle"]), ("[erased]", "[erased]"))
        # how a reply was made stays with it: these are not words
        self.assertEqual((rows[12]["thinkingDisplay"], rows[12]["promptCacheRequested"], rows[12]["serverClassifierRequest"]),
                         ("updates", "1h", "a0afd415-65ea-4afd-8580-ef20a2814a27"))
        self.assertEqual(rows[12]["message"]["content"], [{"type": "text", "text": "[erased]"}])
        self.assertEqual(rows[18]["toolUseResult"], {})
        # the subagent's log: its words, not what Claude Code told it of itself
        theirs = [json.loads(x) for x in self.lines(self.sub)]
        self.assertEqual(self.lines(self.sub)[1:3], sub[1:3])
        self.assertEqual((theirs[0]["message"]["content"], theirs[3]["message"]["content"][0]["text"]), ("[erased]", "[erased]"))
        self.assertEqual(done["subagents"], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ctxtree.main(["check", self.path]), 0)

    def test_what_came_back_later_from_its_subagent_and_its_background_command_goes_too(self):
        plan = ctxtree.erase(ctxtree.Session(self.path), "t1", "a password pasted by mistake")
        self.assertEqual((plan["later"], plan["also"]), (["t3", "t4", "t5"], ["t3"]))
        self.assertTrue(os.path.exists(self.late))
        done = ctxtree.erase(ctxtree.Session(self.path), "t1", "a password pasted by mistake", yes=True, now=1796800000)
        rows = [json.loads(x) for x in self.lines()]
        # the hand-back: its message and the copy Claude Code keeps beside it; who sent it stays
        self.assertEqual(rows[26]["message"]["content"], "[erased]")
        self.assertEqual(rows[26]["origin"], {"kind": "peer", "from": "ab12", "senderTaskId": "ab12", "body": "[erased]"})
        # the notices that its subagent and its background command ended
        self.assertEqual(rows[28]["message"]["content"], "<task-notification>[erased]</task-notification>")
        self.assertEqual(rows[28]["origin"], {"kind": "task-notification"})
        self.assertEqual(rows[32]["content"], "<task-notification>[erased]</task-notification>")
        self.assertFalse(os.path.exists(self.late))                       # and what the background command printed
        # the reply to the hand-back is that turn's own: named, and left
        self.assertEqual(rows[27]["message"]["content"][0]["text"], "All of it: " + self.KEY + ".")
        self.assertEqual(Erase.everything(self).count(self.KEY.encode()), 1)
        self.assertEqual((done["later"], done["also"]), (["t3", "t4", "t5"], ["t3"]))
        said = ctxtree.say_erase(done)
        self.assertIn("t3, t4 and t5", said)
        self.assertNotIn(self.KEY, said)
        s = ctxtree.Session(self.path)
        self.assertEqual([(t.n, t.who) for t in s.turns], [(1, "you"), (2, "you"), (3, "peer"), (4, "task"), (5, "you")])
        ctxtree.erase(s, "t3", "the reply to the hand-back", yes=True)
        self.assertEqual(Erase.everything(self).count(self.KEY.encode()), 0)

    def test_runwatch_clears_its_own_record_of_the_session_with_it(self):
        from unittest import mock
        # runwatch (an optional session watcher) keeps each turn's last reply in its own event log: asked to forget
        asked = []
        with mock.patch.object(ctxtree, "runwatch_exe", return_value="/opt/bin/runwatch"), \
                mock.patch.object(ctxtree, "runwatch_forget", side_effect=lambda sid: asked.append(sid) or True):
            plan = ctxtree.erase(ctxtree.Session(self.path), "t1", "a password pasted by mistake")
            self.assertEqual((asked, plan["watched"], plan["runwatch"]), ([], True, None))   # nothing without the yes
            self.assertIn("runwatch's own record of the session would be cleared too", ctxtree.say_erase(plan))
            done = ctxtree.erase(ctxtree.Session(self.path), "t1", "a password pasted by mistake", yes=True)
        self.assertEqual((asked, done["runwatch"]), ([self.sid], True))
        self.assertIn("runwatch's own record of the session is cleared too", ctxtree.say_erase(done))
        # one that cannot (before 1.6.4 it has no `forget`): the person is told what still holds it, and the command
        with mock.patch.object(ctxtree, "runwatch_exe", return_value="/opt/bin/runwatch"), \
                mock.patch.object(ctxtree, "runwatch_forget", return_value=False):
            done = ctxtree.erase(ctxtree.Session(self.path), "t3", "the reply to the hand-back", yes=True)
        self.assertIs(done["runwatch"], False)
        self.assertIn("runwatch forget %s" % self.sid, ctxtree.say_erase(done))
        # and without runwatch, not a word of it
        os.utime(self.path, (time.time() - 3600, time.time() - 3600))
        done = ctxtree.erase(ctxtree.Session(self.path), "t5", "the last of it", yes=True)
        self.assertEqual((done["watched"], done["runwatch"]), (False, None))
        self.assertNotIn("runwatch", ctxtree.say_erase(done))

    def test_asking_runwatch_to_forget(self):
        from unittest import mock
        ran = []

        def run(args, **more):
            ran.append(args)
            return mock.Mock(returncode=0 if args[2] == self.sid else 2)   # 2: a command it does not know, a bad id
        with mock.patch.object(ctxtree, "runwatch_exe", return_value="/opt/bin/runwatch"), \
                mock.patch.object(ctxtree.subprocess, "run", side_effect=run):
            self.assertIs(ctxtree.runwatch_forget(self.sid), True)
            self.assertIs(ctxtree.runwatch_forget("another"), False)
        self.assertEqual(ran[0], ["/opt/bin/runwatch", "forget", self.sid, "--quiet"])
        with mock.patch.object(ctxtree, "runwatch_exe", return_value="/opt/bin/runwatch"), \
                mock.patch.object(ctxtree.subprocess, "run", side_effect=OSError("gone")):
            self.assertIs(ctxtree.runwatch_forget(self.sid), False)
        self.assertIsNone(ctxtree.runwatch_forget(self.sid))               # none installed: nothing is run
        self.assertEqual(len(ran), 2)

    def test_only_its_own_line_of_the_prompt_history_goes(self):
        def shown():
            with open(self.history, encoding="utf-8") as f:
                return [json.loads(x)["display"] for x in f]
        done = ctxtree.erase(ctxtree.Session(self.path), "t1", "a password pasted by mistake", yes=True)
        self.assertEqual(done["history"], 1)                   # not the prompt typed twelve seconds later, nor /exit
        self.assertEqual(shown(), ["[erased]", "Reply with only the word: second", "/exit",
                                   "what is left to do before the release?"])
        os.utime(self.path, (time.time() - 3600, time.time() - 3600))
        done = ctxtree.erase(ctxtree.Session(self.path), "t5", "typed while the agent worked", yes=True)
        self.assertEqual(done["history"], 1)                   # by its words: it was typed minutes before its turn began
        self.assertEqual(shown(), ["[erased]", "Reply with only the word: second", "/exit", "[erased]"])


class Sources(unittest.TestCase):
    """Another agent is one Source, listed in SOURCES, as CONTRIBUTING.md says: a toy agent with a log format of its
    own is read, found by folder, labelled and told apart from a program's run"""

    def test_a_new_agent_plugs_in_as_one_source(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            logs = os.path.join(d, "toy-logs")

            class Toy(ctxtree.Source):
                name = "toy"

                def starts(self, first):
                    return first.get("toy") == "start"

                def translate(self, e, state):
                    if e.get("toy") == "start":
                        state["id"] = e["id"]
                        return None
                    if e.get("who") == "me":
                        return {"type": "user", "timestamp": e["at"], "origin": {"kind": "human"},
                                "promptSource": "typed", "message": {"role": "user", "content": e["text"]}}
                    return {"type": "assistant", "timestamp": e["at"],
                            "message": {"id": e["at"], "role": "assistant", "content": [{"type": "text", "text": e["text"]}]}}

                def owns(self, path):
                    return ctxtree.inside(path, logs)

                def in_folder(self, folder):
                    return [p for p in glob.glob(os.path.join(logs, "*.jsonl"))
                            if ctxtree.same_folder(json.loads(open(p).readline()).get("cwd"), folder)]

                def session_id(self, path):  # the same id the log gives itself, as Session reads it
                    return json.loads(open(path).readline())["id"]

                def by_program(self, path):
                    return "batch" in path

            import glob
            os.makedirs(logs)
            path = os.path.join(logs, "toy-1.jsonl")
            with open(path, "w") as f:
                for e in [{"toy": "start", "id": "toy12345-aaaa", "cwd": APP},
                          {"who": "me", "at": "2026-12-06T10:00:00Z", "text": "why is the cache cold every morning?"},
                          {"who": "bot", "at": "2026-12-06T10:00:05Z", "text": "The nightly job flushes it at 04:00. " + BIG[:3000]}]:
                    f.write(json.dumps(e) + "\n")
            with mock.patch.object(ctxtree, "SOURCES", ctxtree.SOURCES + [Toy()]):
                s = ctxtree.Session(path)
                self.assertEqual((s.id, s.turns[0].who, len(s.turns)), ("toy12345-aaaa", "you", 1))
                self.assertIn("flushes it at 04:00", ctxtree.open_node(s, "t1"))
                self.assertEqual(ctxtree.here(APP, ("toy",)), [path])
                self.assertEqual((ctxtree.agent_of(path), ctxtree.sid_of(path)), ("toy", s.id))
                self.assertFalse(ctxtree.run_by_program(path))


class Init(unittest.TestCase):
    """ctxtree init: what to set up for each agent; with --write, Codex's MCP config and the project's AGENTS.md, once"""

    def test_it_prints_until_asked_to_write_then_writes_each_once_and_keeps_what_was_there(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            codex, work = os.path.join(d, ".codex", "sessions"), os.path.join(d, "work")
            os.makedirs(codex)
            os.makedirs(work)
            config, rules = os.path.join(d, ".codex", "config.toml"), os.path.join(work, "AGENTS.md")
            with open(config, "w") as f:
                f.write('model = "gpt-5"\n')
            with open(rules, "w") as f:
                f.write("# Rules\nRun the tests.\n")
            with mock.patch.object(ctxtree, "CODEX", codex), mock.patch.object(ctxtree.shutil, "which", lambda x: None):
                said = ctxtree.init(work)
                self.assertIn("[mcp_servers.ctxtree]", said)
                self.assertIn('command = "npx"', said)              # no ctxtree or uvx on the PATH: npx runs it
                self.assertEqual(ctxtree.read_text(config), 'model = "gpt-5"\n')  # nothing written yet
                ctxtree.init(work, write=True)
                ctxtree.init(work, write=True)                       # twice: still once
                self.assertEqual(ctxtree.read_text(config).count("[mcp_servers.ctxtree]"), 1)
                self.assertTrue(ctxtree.read_text(config).startswith('model = "gpt-5"\n'))
                self.assertEqual(ctxtree.read_text(rules).count(ctxtree.AGENTS_LINE), 1)
                self.assertTrue(ctxtree.read_text(rules).startswith("# Rules\nRun the tests.\n"))
                self.assertIn("already", ctxtree.init(work))


class Releasable(unittest.TestCase):
    """main is always ready to release: what the release lane reads, and what the packages hold, checked on every push"""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def read(self, *p):
        with open(os.path.join(self.ROOT, *p), encoding="utf-8") as f:
            return f.read()

    def test_release_json_names_checks_the_lane_can_run(self):
        m = json.loads(self.read("release.json"))
        self.assertEqual((m["name"], m["remote"], m["branch"], m["tag"]), ("ctxtree", "origin", "main", "v{version}"))
        for kind in ("preflight", "after"):
            self.assertTrue(m[kind], kind + " names no checks")
            for c in m[kind]:
                self.assertTrue(c["what"].strip() and c["run"].strip(), c)
                # the lane fills in {version} and nothing else: any other {name} would reach the shell as written
                self.assertEqual(set(re.findall(r"\{([a-z_]+)\}", c["what"] + c["run"])) - {"version"}, set(), c)
        self.assertGreater(m["after_minutes"], 0)
        # the lane reads the version from package.json, which test_every_version_number_agrees ties to all the others
        self.assertIn("package.json", m["version"])

    def test_the_changelog_has_this_version(self):
        # the release lane refuses a version with no heading here, and posts this section as the GitHub release
        found = re.search(r"(?m)^## %s \(" % re.escape(ctxtree.__version__), self.read("CHANGELOG.md"))
        self.assertTrue(found, "CHANGELOG.md has no section for %s" % ctxtree.__version__)
        self.assertEqual(json.loads(self.read("release.json"))["notes"], "CHANGELOG.md")

    def test_the_packages_hold_ctxtree_and_nothing_from_the_repo_around_it(self):
        # npm: only what "files" names (npm adds package.json itself)
        self.assertEqual(sorted(json.loads(self.read("package.json"))["files"]), ["LICENSE", "README.md", "ctxtree.py"])
        # npm checks a published package against the repository that built it: the address has to be this one
        self.assertEqual(json.loads(self.read("package.json"))["repository"]["url"], "git+https://github.com/ctxtree/ctxtree.git")
        # PyPI: one module, and the folders beside it kept out of the source package
        self.assertIn('py-modules = ["ctxtree"]', self.read("pyproject.toml"))
        pruned = set(re.findall(r"^prune (\S+)", self.read("MANIFEST.in"), re.M))
        beside = {d for d in os.listdir(self.ROOT) if os.path.isdir(os.path.join(self.ROOT, d))
                  and not d.startswith(".") and d not in ("__pycache__", "build", "dist") and not d.endswith(".egg-info")}
        self.assertEqual(beside - pruned, set(), "a folder that MANIFEST.in does not keep out of the PyPI package")


class OneSession(unittest.TestCase):
    """Which session a command means when none is named. Inside a Claude Code session it is that session, for every
    command that shows or changes one; the one before it is asked for (--previous), or is what the card and resume are
    about. So a skill that reads a session, pins in it and folds it is on one session throughout."""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.dir.name, "projects")
        self.folder = os.path.join(self.root, ctxtree.folder_key(APP))
        os.makedirs(self.folder)
        env = {k: os.path.join(self.dir.name, k) for k in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")}
        patches = [mock.patch.object(ctxtree, "ROOT", self.root),
                   mock.patch.dict(os.environ, dict(env, CTXTREE_LEVEL="", CLAUDE_CODE_SESSION_ID="")),
                   mock.patch.object(ctxtree.os, "getcwd", return_value=APP)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)
        os.environ.pop("CLAUDE_PID", None)
        self.session("bbbb2222", 30, "make the dock badge count the agents")  # the session the command runs inside
        self.session("aaaa1111", 5, "rename the settings pane")               # another, written since: the newest

    def session(self, sid, minutes_ago, said):
        t = time.time() - minutes_ago * 60
        rows = [dict(human(said, 0), timestamp=iso(t - 60), cwd=APP, sessionId=sid),
                dict(says("m-pad-" + sid, "padding " * 400, 0), timestamp=iso(t - 30)),
                dict(says("m-" + sid, "Done.", 0), timestamp=iso(t))]
        path = os.path.join(self.folder, sid + ".jsonl")
        write_session(path, rows)
        os.utime(path, (t, t))
        return path

    def run_(self, *argv, **env):
        """A command's exit (or what it stopped with), what it printed, and what it said beside that"""
        from unittest import mock
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch("sys.stdin", io.StringIO("NOW: carry on with the badge\n")):
            try:
                code = ctxtree.main(list(argv))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def test_inside_a_session_every_command_means_that_session(self):
        me = {"CLAUDE_CODE_SESSION_ID": "bbbb2222"}
        code, out, err = self.run_("status", "--json", **me)
        self.assertEqual([r["session"] for r in json.loads(out)], ["bbbb2222"])
        self.assertIn("session: bbbb2222 (env", err)
        for argv in (["show"], ["open", "t1"], ["standing"], ["search", "badge"], ["export"], ["show", "--opening"]):
            code, out, err = self.run_(*argv, **me)
            self.assertIn("dock badge", out, argv)
            self.assertNotIn("settings pane", out, argv)
            self.assertIn("session: bbbb2222 (env", err, argv)
        self.assertEqual(self.run_("search", "settings", **me)[1].strip(), "nothing matches")
        code, out, err = self.run_("pin", "t1", **me)
        self.assertIn("Pinned t1 in bbbb2222", out)
        self.assertEqual((ctxtree.load_pins("bbbb2222"), ctxtree.load_pins("aaaa1111")), (["t1"], []))
        code, out, err = self.run_("fold", "--note", "-", **me)       # and the fold is of the session just read
        self.assertIn("Folded bbbb2222", out)
        self.assertIn("session: bbbb2222 (env", err)
        code, out, err = self.run_("level", **me)
        self.assertIn("(bbbb2222)", out)
        code, out, err = self.run_("check", **me)
        self.assertIn("session: bbbb2222 (env", err)

    def test_the_session_before_it_is_asked_for(self):
        me = {"CLAUDE_CODE_SESSION_ID": "bbbb2222"}
        for argv in (["show", "--previous"], ["open", "--previous", "t1"], ["search", "--previous", "settings"]):
            code, out, err = self.run_(*argv, **me)
            self.assertIn("settings pane", out, argv)
            self.assertNotIn("dock badge", out, argv)
            self.assertIn("session: aaaa1111 (previous", err, argv)
        code, out, err = self.run_("status", "--previous", "--json", **me)
        self.assertEqual([r["session"] for r in json.loads(out)], ["aaaa1111"])
        self.run_("pin", "--previous", "t1", **me)
        self.assertEqual((ctxtree.load_pins("bbbb2222"), ctxtree.load_pins("aaaa1111")), ([], ["t1"]))
        os.remove(os.path.join(self.folder, "aaaa1111.jsonl"))       # and with none before it, that is said
        code, out, err = self.run_("show", "--previous", **me)
        self.assertIn("No other", str(code))

    def test_the_card_and_resume_are_about_the_session_to_go_back_to(self):
        me = {"CLAUDE_CODE_SESSION_ID": "bbbb2222"}
        code, out, err = self.run_(**me)
        self.assertIn("(aaaa1111)", out)
        self.assertIn("before this one", out)                         # it is not this session, and says so
        self.assertNotIn("bbbb2222", out)
        code, out, err = self.run_("resume", "--dry-run", **me)       # a session can't be started again from inside itself
        self.assertTrue(os.path.exists(os.path.join(ctxtree.state_dir(), "opening-aaaa1111.md")))
        self.assertFalse(os.path.exists(os.path.join(ctxtree.state_dir(), "opening-bbbb2222.md")))
        code, out, err = self.run_()                                  # outside a session: the newest, in the old words
        self.assertIn("your last session here (aaaa1111)", out)

    def test_without_its_id_the_process_says_which_session_it_is(self):
        with open(os.path.join(ctxtree.state_dir(), "ran-4242.json"), "w", encoding="utf-8") as f:
            json.dump({"session": "bbbb2222", "at": int(time.time())}, f)
        code, out, err = self.run_("status", "--json", CLAUDE_PID="4242")
        self.assertEqual([r["session"] for r in json.loads(out)], ["bbbb2222"])
        self.assertIn("session: bbbb2222 (pid", err)
        code, out, err = self.run_("status", "--json", CLAUDE_PID="5151")  # a process nothing is noted of: the newest, and
        self.assertEqual([r["session"] for r in json.loads(out)], ["aaaa1111"])  # it says that it could not tell
        self.assertIn("session: aaaa1111 (newest", err)

    def test_a_session_with_no_log_yet_is_never_swapped_for_another_when_writing(self):
        me = {"CLAUDE_CODE_SESSION_ID": "cccc3333"}                   # as a session is before its first row is written
        for argv in (["pin", "t1"], ["fold"], ["aside", "t1", "they meant the tray"], ["erase", "t1", "a key"],
                     ["unpin", "t1"]):
            code, out, err = self.run_(*argv, **me)
            self.assertIn("cccc3333", str(code), argv)                # it stops, naming the session it could not find
            self.assertEqual(out, "", argv)
        self.assertEqual((ctxtree.load_pins("aaaa1111"), ctxtree.load_aside("aaaa1111")), ([], []))
        self.assertIsNone(ctxtree.fold_mark(APP))
        code, out, err = self.run_("show", **me)                      # reading is no harm: the newest, and said so
        self.assertIn("settings pane", out)
        self.assertIn("session: aaaa1111 (newest", err)
        self.assertIn("cccc3333", err)

    def test_outside_a_session_it_is_the_newest_and_nothing_is_said_beside(self):
        for argv in (["show"], ["status", "--json"], ["open", "t1"], ["pin", "t1"], ["fold"]):
            code, out, err = self.run_(*argv)
            self.assertEqual(err, "", argv)
            self.assertIn("aaaa1111" if argv[0] in ("status", "pin", "fold") else "settings pane", out, argv)

    def test_status_speaks_of_the_only_session_here_from_inside_it(self):
        os.remove(os.path.join(self.folder, "aaaa1111.jsonl"))
        code, out, err = self.run_("status", "--json", CLAUDE_CODE_SESSION_ID="bbbb2222")
        self.assertEqual([r["session"] for r in json.loads(out)], ["bbbb2222"])


class StaleHooks(unittest.TestCase):
    """A Claude Code reads a plugin's hooks once, as it starts, and runs for days. One that began before ctxtree's
    hooks last changed has no fold in place, and its /clear may not know what it cleared: that is said, where it can
    be acted on, and `status` gives the reason a session can't fold in place."""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.dir.name, "projects")
        self.folder = os.path.join(self.root, ctxtree.folder_key(APP))
        self.plugin = os.path.join(self.dir.name, "plugin")
        os.makedirs(self.folder)
        os.makedirs(os.path.join(self.plugin, "hooks"))
        self.now = time.time()
        self.files = [os.path.join(self.plugin, "hooks", n) for n in ("hooks.json", "register.ts")]
        for f in self.files:
            self.write(f, "as first installed", self.now - 86400)
        env = {k: os.path.join(self.dir.name, k) for k in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")}
        patches = [mock.patch.object(ctxtree, "ROOT", self.root),
                   mock.patch.dict(os.environ, dict(env, CTXTREE_LEVEL="", CLAUDE_CODE_SESSION_ID="", CTXTREE_COMPACT="fold",
                                                    CLAUDE_PLUGIN_ROOT=self.plugin, CTXTREE_NUDGE="off")),
                   mock.patch.object(ctxtree.os, "getcwd", return_value=APP)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)
        os.environ.pop("CLAUDE_PID", None)
        self.path = os.path.join(self.folder, "aaaa1111.jsonl")
        write_session(self.path, [dict(human("make the dock badge count the agents", 0), cwd=APP),
                                  says("m1", "padding " * 400, 1), says("m2", "Done.", 2)])

    def write(self, path, text, at):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        os.utime(path, (at, at))

    def began(self, **when):
        """Claude Code processes as made up here: {pid: when each began}; any other pid is not running"""
        from unittest import mock
        p = mock.patch.object(ctxtree, "process_began", lambda pid: {str(k)[1:]: v for k, v in when.items()}.get(str(pid)))
        p.start()
        self.addCleanup(p.stop)

    def start(self, source, pid, sid="aaaa1111", at=None):
        from unittest import mock
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(pid)}):
            return ctxtree.hook({"hook_event_name": "SessionStart", "source": source, "session_id": sid, "cwd": APP,
                                 "transcript_path": os.path.join(self.folder, sid + ".jsonl")}, now=at or self.now) or {}

    def test_when_a_process_began_is_read_from_the_system(self):
        began = ctxtree.process_began(os.getpid())
        self.assertIsNone(ctxtree.process_began(2 ** 22 + 12345))     # no such process
        self.assertIsNone(ctxtree.process_began("not a number"))
        if os.name == "nt":
            self.assertIsNone(began)                                  # not read on Windows: nothing is said there
        else:
            self.assertIsNotNone(began)                               # from /proc, or from ps
            self.assertLess(abs(time.time() - began), 3600)           # this very test run
            self.assertLessEqual(began, time.time() + 1)

    def test_the_hooks_changed_when_their_text_did_not_when_a_file_was_touched(self):
        first = ctxtree.hooks_changed()
        self.assertAlmostEqual(first, self.now - 86400, delta=2)
        for f in self.files:                                          # installed again, a checkout and back: same text
            os.utime(f, (self.now - 60, self.now - 60))
        self.assertEqual(ctxtree.hooks_changed(), first)
        self.write(self.files[1], "the module learned something", self.now - 30)
        self.assertAlmostEqual(ctxtree.hooks_changed(), self.now - 30, delta=2)
        with open(os.path.join(ctxtree.state_dir(), "hooks.json"), encoding="utf-8") as f:
            self.assertEqual(sorted(json.load(f)), ["at", "root", "sig"])
        old = os.path.join(self.dir.name, "plugin-before")            # an older copy, still called by a Claude Code
        os.makedirs(os.path.join(old, "hooks"))                       # that began under it: the newest is kept
        self.write(os.path.join(old, "hooks", "hooks.json"), "as it was a week ago", self.now - 7 * 86400)
        os.environ["CLAUDE_PLUGIN_ROOT"] = old
        self.assertAlmostEqual(ctxtree.hooks_changed(), self.now - 30, delta=2)
        os.environ.pop("CLAUDE_PLUGIN_ROOT")                          # a command, not a hook: what the hooks last saw
        self.assertAlmostEqual(ctxtree.hooks_changed(), self.now - 30, delta=2)

    def test_status_says_why_a_session_cannot_fold_in_place(self):
        from unittest import mock
        def why():
            r = ctxtree.status_of(self.path, "auto")
            return r["compact"], r["compact_why"]
        with mock.patch.dict(os.environ, {"CTXTREE_COMPACT": ""}):
            self.assertEqual(why(), (None, "config-off"))
        self.assertEqual(why(), (None, "not-ready"))                  # the module has not said it is loaded there
        self.began(p4242=self.now - 3 * 86400, p5151=self.now - 3600)  # one began before the hooks changed, one after
        self.start("resume", 4242)
        self.assertEqual(why(), (None, "hooks-stale"))
        ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path}, now=self.now)
        self.assertEqual(why(), ("fold", None))                       # the module spoke: it folds, whenever it began

    def test_a_session_taken_up_by_a_process_without_the_module_does_not_say_it_folds(self):
        self.began(p4242=self.now - 3 * 86400, p5151=self.now - 7200)
        ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path}, now=self.now - 3600)
        self.start("resume", 5151, at=self.now - 3600)                # where the module is loaded: both speak at the start
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], "fold")
        self.start("resume", 4242, at=self.now - 600)                 # resumed later in an old Claude Code: only the hook
        r = ctxtree.status_of(self.path, "auto")
        self.assertEqual((r["compact"], r["compact_why"], r["fold_at"]), (None, "hooks-stale", None))
        ctxtree.hook({"hook_event_name": "turn.complete", "transcript_path": self.path}, now=self.now - 300)
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], "fold")  # a turn ended and the module spoke

    def test_the_module_says_it_is_loaded_at_each_turns_end_and_in_which_process(self):
        from unittest import mock
        ctxtree.hook({"hook_event_name": "session.start", "transcript_path": self.path}, now=self.now - 500)
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "5151"}):
            ctxtree.hook({"hook_event_name": "turn.complete", "transcript_path": self.path}, now=self.now - 100)
        self.assertEqual(ctxtree.inplace("aaaa1111"), {"ready": int(self.now - 100), "pid": 5151})
        self.began(p4242=self.now - 3 * 86400, p5151=self.now - 7200)
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], "fold")  # no telling where it runs: its word stands
        self.start("resume", 5151, at=self.now - 90)                  # in the process the module spoke in
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], "fold")
        self.start("resume", 4242, at=self.now - 80)                  # taken up by another, which the module is not in
        self.assertEqual(ctxtree.status_of(self.path, "auto")["compact"], None)

    def test_an_old_claude_code_is_told_at_a_resume_a_clear_and_a_compaction(self):
        self.began(p4242=self.now - 3 * 86400, p5151=self.now - 3600)
        out = self.start("resume", 4242)
        self.assertIn("began", out["systemMessage"])
        self.assertIn("/exit, then `claude --resume aaaa1111`", out["systemMessage"])
        self.assertIn("claude --resume aaaa1111", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertNotIn("began", json.dumps(self.start("resume", 4242, at=self.now + 600)))    # said, not said again
        self.assertIn("began", self.start("clear", 4242, sid="bbbb2222", at=self.now + 7 * 3600)["systemMessage"])
        self.assertNotIn("began", json.dumps(self.start("resume", 5151)))                       # one that began since
        self.assertNotIn("began", json.dumps(self.start("startup", 4242, sid="cccc3333", at=self.now + 86400)))
        self.assertNotIn("began", json.dumps(self.start("resume", 6262)))                       # one nothing is known of

    def test_what_a_start_already_says_is_kept_beside_it(self):
        self.began(p4242=self.now - 3 * 86400)
        out = self.start("compact", 4242)
        said = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("This session was just compacted", said)        # the compaction's own word, whole
        self.assertIn("claude --resume aaaa1111", said)
        self.assertIn("began", out["systemMessage"])


class ClearLeavesATrail(unittest.TestCase):
    """After /clear the new session always knows where the work before it is, and a fold goes to the clear of the
    session it folded: each session has its own mark, which names the Claude Code process the fold was made in."""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.dir.name, "projects")
        self.folder = os.path.join(self.root, ctxtree.folder_key(APP))
        os.makedirs(self.folder)
        env = {k: os.path.join(self.dir.name, k) for k in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")}
        patches = [mock.patch.object(ctxtree, "ROOT", self.root),
                   mock.patch.dict(os.environ, dict(env, CTXTREE_LEVEL="", CLAUDE_CODE_SESSION_ID="", CTXTREE_NUDGE="off")),
                   mock.patch.object(ctxtree.os, "getcwd", return_value=APP)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)
        os.environ.pop("CLAUDE_PID", None)
        self.now = time.time()

    def session(self, sid, minutes_ago, window=20000, said="make the dock badge count the agents"):
        t = self.now - minutes_ago * 60
        reply = dict(says("m-" + sid, "Done.", 0), timestamp=iso(t))
        reply["message"].update(model="claude-opus-5-5", usage={"input_tokens": 0, "cache_read_input_tokens": window,
                                                                "cache_creation_input_tokens": 0})
        path = os.path.join(self.folder, sid + ".jsonl")
        write_session(path, [dict(human(said, 0), timestamp=iso(t - 60), cwd=APP),
                             dict(says("m-pad-" + sid, "padding " * 400, 0), timestamp=iso(t - 30)), reply])
        os.utime(path, (t, t))
        return path

    def clear(self, new="new99999", pid=None, now=None):
        from unittest import mock
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(pid)} if pid else {}):
            return ctxtree.hook({"hook_event_name": "SessionStart", "source": "clear", "session_id": new, "cwd": APP,
                                 "transcript_path": os.path.join(self.folder, new + ".jsonl")}, now=now or self.now)

    def fold(self, path, pid=None, at=None):
        from unittest import mock
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(pid)} if pid else {}):
            return ctxtree.fold_for_clear(ctxtree.Session(path), APP, now=at or self.now - 60, note="NOW: the badge")

    def test_a_clear_always_points_at_the_session_before_it(self):
        self.assertIsNone(self.clear())                               # nothing before it here: nothing to point at
        self.session("bbbb2222", 15, window=500000)                   # big, and idle a quarter of an hour
        out = self.clear()                                            # a clear that can't say which session it cleared
        note = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("bbbb2222", note)
        self.assertIn("show bbbb2222", note)
        self.assertIn("could not say which session it cleared", note)
        self.assertLess(len(note), 600)
        self.assertNotIn("systemMessage", out)                        # for Claude to have, not a line to the user
        self.session("aaaa1111", 1)                                   # a small one, cleared just now
        self.assertIn("show aaaa1111", self.clear()["hookSpecificOutput"]["additionalContext"])

    def test_the_pointer_names_the_session_cleared_where_the_process_says_which(self):
        mine = self.session("bbbb2222", 30)
        self.session("aaaa1111", 1, said="rename the settings pane")  # another terminal's, written since
        from unittest import mock
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
            ctxtree.hook({"hook_event_name": "Stop", "session_id": "bbbb2222", "transcript_path": mine, "cwd": APP})
        note = self.clear(pid=4242)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("ran /clear on session bbbb2222", note)
        self.assertNotIn("aaaa1111", note)
        self.assertNotIn("could not say", note)

    def test_each_session_keeps_its_own_fold(self):
        a, b = self.session("aaaa1111", 30), self.session("bbbb2222", 20)
        self.fold(a, at=self.now - 600)
        self.fold(b, at=self.now - 300)                               # a second session folds in the same folder
        self.assertEqual([m["session"] for m in ctxtree.fold_marks(APP)], ["bbbb2222", "aaaa1111"])
        self.assertEqual([r["session"] for r in ctxtree.folds_waiting(now=self.now)], ["bbbb2222", "aaaa1111"])
        self.fold(a, at=self.now - 100)                               # folded again: still one mark for each
        self.assertEqual([m["session"] for m in ctxtree.fold_marks(APP)], ["aaaa1111", "bbbb2222"])
        ended = {"hook_event_name": "Stop", "session_id": "bbbb2222", "transcript_path": b, "cwd": APP}
        with open(b, "a", encoding="utf-8") as f:                     # and each hears of its own, typed into after it
            f.write(json.dumps(dict(human("one more thing", 0), timestamp=iso(self.now - 10))) + "\n")
        self.assertIn("THIS SESSION IS FOLDED AND WAITING", ctxtree.hook(ended, now=self.now)["systemMessage"])

    def test_a_clear_takes_the_fold_made_in_its_own_process_and_leaves_anothers(self):
        a, b = self.session("aaaa1111", 30), self.session("bbbb2222", 20)
        self.fold(a, pid=4242, at=self.now - 600)
        self.fold(b, pid=5151, at=self.now - 300)
        self.assertEqual({m["session"]: m["pid"] for m in ctxtree.fold_marks(APP)}, {"aaaa1111": 4242, "bbbb2222": 5151})
        out = self.clear(pid=4242)                                    # this process's first hook: no note of what it ran
        self.assertTrue(out["hookSpecificOutput"]["additionalContext"].startswith("This session continues session aaaa1111"))
        self.assertEqual([m["session"] for m in ctxtree.fold_marks(APP)], ["bbbb2222"])   # the newer one waits on
        self.assertEqual(ctxtree.fold_receipts()[-1], {"from": "aaaa1111", "to": "new99999", "at": int(self.now),
                                                       "folded": int(self.now - 600), "by": "process"})
        out = self.clear(new="new77777", pid=6262)                    # another Claude Code's clear, minutes later
        self.assertNotIn("This session continues", json.dumps(out))   # a fold another process made is not its to take
        self.assertEqual([m["session"] for m in ctxtree.fold_marks(APP)], ["bbbb2222"])
        self.assertIn("A FOLDED SESSION IS WAITING HERE: bbbb2222", out["systemMessage"])

    def test_folds_says_whether_the_work_went_on_after_the_fold(self):
        a = self.session("aaaa1111", 30)
        self.fold(a, pid=4242, at=self.now - 600)
        row = ctxtree.folds_waiting(now=self.now, went=True)[0]
        self.assertEqual((row["session"], row["went_on"], row["pid"]), ("aaaa1111", False, 4242))
        with open(a, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(human("and the tray icon too", 0), timestamp=iso(self.now - 10))) + "\n")
        self.assertTrue(ctxtree.folds_waiting(now=self.now, went=True)[0]["went_on"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["folds", "--json"])
        self.assertTrue(json.loads(out.getvalue())[0]["went_on"])

    def test_went_on_is_null_where_the_log_cannot_be_read(self):
        a = self.session("aaaa1111", 30)
        self.fold(a, pid=4242, at=self.now - 600)
        os.remove(a)
        os.mkdir(a)                                                   # there, and not to be read
        row = ctxtree.folds_waiting(now=self.now, went=True)[0]
        self.assertEqual((row["session"], row["pid"]), ("aaaa1111", 4242))
        self.assertIsNone(row["went_on"])                             # not False: that says no one typed past the fold
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["folds", "--json"])
        self.assertIn('"went_on": null', out.getvalue())

    def test_went_on_reads_back_as_far_as_the_fold(self):
        a, b = self.session("aaaa1111", 30), self.session("bbbb2222", 30)
        self.fold(a, at=self.now - 600)
        self.fold(b, at=self.now - 590)
        turn = "".join(json.dumps(dict(says("m-long-%d" % i, "x" * 60000, 0), timestamp=iso(self.now - 300 + i))) + "\n"
                       for i in range(20))                            # one turn's rows: more than a megabyte
        with open(a, "a", encoding="utf-8") as f:                     # typed into after the fold, and then that turn
            f.write(json.dumps(dict(human("and the tray icon too", 0), timestamp=iso(self.now - 310))) + "\n" + turn)
        with open(b, "a", encoding="utf-8") as f:                     # the same turn with no one typing (a task's)
            f.write(turn)
        self.assertGreater(len(turn), 1 << 20)
        self.assertIsNone(ctxtree.typed_since(a, self.now - 600))     # the log's last megabyte holds no typed message
        went = {r["session"]: r["went_on"] for r in ctxtree.folds_waiting(now=self.now, went=True)}
        self.assertEqual(went, {"aaaa1111": True, "bbbb2222": False})  # read back to each fold: typed past, and not
        self.assertIsNone(ctxtree.went_on(a, self.now - 600, most=1 << 20))    # kept from reading that far: can't tell
        self.assertIsNone(ctxtree.went_on(b, self.now - 590, most=1 << 20))    # and so not "no one typed"

    def test_a_row_written_again_under_an_old_date_does_not_stand_for_the_fold(self):
        a = self.session("aaaa1111", 30)
        self.fold(a, at=self.now - 600)
        old = iso(self.now - 3000)                                    # after a compaction, rows come dated before it:
        again = [dict(human("This session is being continued from a previous one.", 0), timestamp=old, isCompactSummary=True),
                 dict(human("Base directory for this skill: /skills/fold", 0), timestamp=old, isMeta=True),
                 {"type": "attachment", "timestamp": old, "attachment": {"type": "file"}}]   # its summary, a skill, a file
        rows = [dict(human("and the tray icon too", 0), timestamp=iso(self.now - 310))] \
            + [dict(says("m-long-%d" % i, "x" * 60000, 0), timestamp=iso(self.now - 300 + i)) for i in range(20)] \
            + again + [dict(says("m-after", "On it.", 0), timestamp=iso(self.now - 200))]
        with open(a, "a", encoding="utf-8") as f:                     # typed into, a long turn, a compaction, more work
            f.write("".join(json.dumps(e) + "\n" for e in rows))
        self.assertIsNone(ctxtree.typed_since(a, self.now - 600))     # the typed message is over a megabyte back
        self.assertIs(ctxtree.went_on(a, self.now - 600), True)       # an old date after it did not stop the reading
        for n in (4, 3, 2):                                           # read from the summary on, the skill, the file:
            size = sum(len(json.dumps(e)) + 1 for e in rows[-n:]) + 10
            self.assertEqual(ctxtree.typed_back(a, self.now - 600, size), (None, False))   # none is the fold reached

    def test_went_on_counts_a_command_that_began_a_turn_and_a_message_with_a_line_break_in_it(self):
        a, b, c = self.session("aaaa1111", 30), self.session("bbbb2222", 30), self.session("cccc3333", 30)
        for path in (a, b, c):
            self.fold(path, at=self.now - 600)
        ran = '<command-message>ctxtree:sweep</command-message>\n<command-name>/ctxtree:sweep</command-name>'
        with open(a, "a", encoding="utf-8") as f:                     # a skill's command, and its turn
            f.write(json.dumps(dict(human(ran, 0), timestamp=iso(self.now - 300))) + "\n"
                    + json.dumps(dict(says("m-sweep", "Two loose ends.", 0), timestamp=iso(self.now - 290))) + "\n")
        with open(b, "a", encoding="utf-8") as f:                     # a command no reply follows: no work went on
            f.write(json.dumps(dict(human('<command-name>/model</command-name>', 0), timestamp=iso(self.now - 300))) + "\n"
                    + json.dumps(dict(human('<local-command-stdout>Set model</local-command-stdout>', 0),
                                      timestamp=iso(self.now - 299))) + "\n")
        with open(c, "a", encoding="utf-8") as f:                     # pasted words, the line separator kept as it is
            f.write(json.dumps(dict(human("look\u2028at this", 0), timestamp=iso(self.now - 300)), ensure_ascii=False) + "\n")
        went = {r["session"]: r["went_on"] for r in ctxtree.folds_waiting(now=self.now, went=True)}
        self.assertEqual(went, {"aaaa1111": True, "bbbb2222": False, "cccc3333": True})
        self.assertIsNone(ctxtree.typed_since(a, self.now - 600))     # the turn-end hook's own reading is as it was

    def test_a_sessions_status_says_whether_the_work_went_on_too(self):
        a, b = self.session("aaaa1111", 30), self.session("bbbb2222", 20)
        self.fold(a, pid=4242, at=self.now - 600)
        fold = ctxtree.status_of(a, "auto", now=self.now)["fold"]
        self.assertEqual((fold["session"], fold["went_on"], fold["pid"]), ("aaaa1111", False, 4242))
        self.assertIsNone(ctxtree.status_of(b, "auto", now=self.now)["fold"])   # another session's fold is not its own
        with open(a, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(human("and the tray icon too", 0), timestamp=iso(self.now - 10))) + "\n")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ctxtree.main(["status", "--json", "aaaa1111"])
        self.assertIs(json.loads(out.getvalue())[0]["fold"]["went_on"], True)


class Health(unittest.TestCase):
    """`ctxtree health` says, for each session a Claude Code runs on this machine, whether ctxtree is hooked up in it:
    which process runs it and whether that began before the hooks last changed, which hooks were seen there, which
    ctxtree they call against the newest on the machine, and whether it folds in place. A check reads this, and not
    ctxtree's state files."""

    def setUp(self):
        from unittest import mock
        self.dir = tempfile.TemporaryDirectory()
        self.claude = os.path.join(self.dir.name, "claude")
        self.root = os.path.join(self.claude, "projects")
        self.folder = os.path.join(self.root, ctxtree.folder_key(APP))
        self.plugin = os.path.join(self.dir.name, "plugin")
        os.makedirs(self.folder)
        os.makedirs(os.path.join(self.plugin, "hooks"))
        self.now = time.time()
        for n in ("hooks.json", "register.ts"):
            self.write(os.path.join(self.plugin, "hooks", n), "as first installed", self.now - 86400)
        env = {k: os.path.join(self.dir.name, k) for k in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")}
        patches = [mock.patch.object(ctxtree, "ROOT", self.root),
                   mock.patch.dict(os.environ, dict(env, CTXTREE_LEVEL="", CLAUDE_CODE_SESSION_ID="", CTXTREE_COMPACT="fold",
                                                    CTXTREE_FOLD_AT="", CLAUDE_PLUGIN_ROOT=self.plugin,
                                                    CTXTREE_NUDGE="off")),
                   mock.patch.object(ctxtree.os, "getcwd", return_value=APP)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)
        os.environ.pop("CLAUDE_PID", None)
        known = mock.patch.object(ctxtree, "processes_known", lambda: True)  # as on Linux and macOS, on any system
        known.start()
        self.addCleanup(known.stop)
        self.sid = "aaaa1111-0000-4000-8000-000000000001"
        self.other = "bbbb2222-0000-4000-8000-000000000002"
        self.path = os.path.join(self.folder, self.sid + ".jsonl")
        write_session(self.path, [dict(human("make the dock badge count the agents", 0), cwd=APP),
                                  says("m1", "padding " * 400, 1), says("m2", "Done.", 2)])

    def write(self, path, text, at=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if at:
            os.utime(path, (at, at))

    def began(self, **when):
        """Claude Code processes as made up here: {pid: when each began}; any other pid is not running"""
        from unittest import mock
        p = mock.patch.object(ctxtree, "process_began", lambda pid: {str(k)[1:]: v for k, v in when.items()}.get(str(pid)))
        p.start()
        self.addCleanup(p.stop)

    def listed(self, pid, sid=None, began=None, version="2.1.340"):
        """A session as Claude Code's own list of the running ones holds it (~/.claude/sessions/<pid>.json)"""
        self.write(os.path.join(self.claude, "sessions", "%d.json" % pid), json.dumps(
            {"pid": pid, "sessionId": sid or self.sid, "cwd": APP, "version": version, "kind": "interactive",
             "startedAt": int((began or self.now - 3600) * 1000)}))

    def hook(self, name, pid, sid=None, at=None, **more):
        from unittest import mock
        sid = sid or self.sid
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(pid)}):
            return ctxtree.hook(dict({"hook_event_name": name, "session_id": sid, "cwd": APP,
                                      "transcript_path": os.path.join(self.folder, sid + ".jsonl")}, **more),
                                now=at or self.now) or {}

    def installed(self, version, cached=(), listed=None, updated=None):
        """ctxtree as a marketplace install: the version switched on, those downloaded, and the marketplace's own"""
        plugins = os.path.join(self.claude, "plugins")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(updated or self.now - 7 * 86400))
        self.write(os.path.join(plugins, "installed_plugins.json"), json.dumps({"version": 2, "plugins": {
            "sawbuck-reins@sawbuck": [{"scope": "user", "version": "9.9.9", "lastUpdated": stamp}],
            "ctxtree@ctxtree": [{"scope": "user", "version": version, "lastUpdated": stamp,
                                 "installPath": os.path.join(plugins, "cache", "ctxtree", "ctxtree", version)}]}}))
        for v in (version,) + tuple(cached):
            os.makedirs(os.path.join(plugins, "cache", "ctxtree", "ctxtree", v), exist_ok=True)
        os.makedirs(os.path.join(plugins, "cache", "sawbuck", "sawbuck-reins", "9.9.9"), exist_ok=True)
        for n in ("hooks.json", "register.ts"):  # the plugin itself, as that version has it
            self.write(os.path.join(plugins, "cache", "ctxtree", "ctxtree", version, "hooks", n), "as first installed",
                       self.now - 86400)
        if listed:
            self.write(os.path.join(plugins, "marketplaces", "ctxtree", ".claude-plugin", "marketplace.json"),
                       json.dumps({"name": "ctxtree", "plugins": [{"name": "ctxtree", "version": listed}]}))
        return os.path.join(plugins, "cache", "ctxtree", "ctxtree", version)

    def test_a_live_session_says_what_runs_in_it(self):
        self.began(p901=self.now - 3600)
        self.listed(901)
        self.hook("SessionStart", 901, source="startup", at=self.now - 3500)
        self.hook("turn.complete", 901, at=self.now - 60)   # the hooks module, as a turn ends
        self.hook("Stop", 901, at=self.now - 59)            # and the classic turn-end hook
        rows = ctxtree.health(now=self.now)
        self.assertEqual([r["session"] for r in rows], [self.sid])
        r = rows[0]
        self.assertEqual((r["pid"], r["cwd"], r["claude"]), (901, APP, "2.1.340"))
        self.assertEqual((r["began"], r["hooks"]), (int(self.now - 3600), "current"))
        self.assertEqual((r["start_hook"], r["module"], r["stop_hook"]),
                         (int(self.now - 3500), int(self.now - 60), int(self.now - 59)))
        self.assertEqual((r["runs"], r["version"]), (ctxtree.__version__, ctxtree.__version__))
        self.assertEqual((r["compact"], r["compact_why"], r["config"]), ("fold", None, {"compact": "fold", "fold_at": None}))
        self.assertEqual((r["installed"], r["newest"], r["update"]), (None, None, None))  # no marketplace install here
        self.assertEqual((r["problems"], r["ok"]), ([], True))
        self.assertEqual(r["window"], ctxtree.tail(self.path)["window"])  # as the end of its log has it

    def test_an_old_claude_code_is_told_from_claude_codes_own_list_with_no_hook_ever_seen(self):
        self.began(p902=self.now - 3600)
        self.listed(902)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - 600)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["pid"], r["hooks"], r["hooks_changed"]), (902, "stale", int(self.now - 600)))
        self.assertEqual((r["start_hook"], r["stop_hook"], r["module"], r["runs"]), (None, None, None, None))
        self.assertEqual((r["compact"], r["compact_why"]), (None, "hooks-stale"))
        self.assertEqual((r["problems"], r["ok"]), (["hooks-stale"], False))

    def test_a_list_entry_whose_process_is_gone_or_was_given_to_another_is_not_a_live_session(self):
        self.began(p904=self.now - 60)                      # the number 904 now belongs to a process begun since
        self.listed(903)                                    # 903 is not running at all
        self.listed(904, began=self.now - 7200)
        self.assertEqual(ctxtree.health(now=self.now), [])
        r = ctxtree.health([self.sid], now=self.now)[0]     # asked for by name, it says so
        self.assertEqual((r["session"], r["pid"], r["problems"], r["ok"]), (self.sid, None, ["not-running"], False))

    def test_where_the_system_cant_say_which_processes_run_claude_codes_list_is_taken_at_its_word(self):
        from unittest import mock
        self.began()                                        # no process can be asked about, as on Windows
        self.listed(903, began=self.now - 7200)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - 600)
        with mock.patch.object(ctxtree, "processes_known", lambda: False):
            r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["session"], r["pid"], r["began"]), (self.sid, 903, int(self.now - 7200)))
        self.assertEqual((r["hooks"], r["problems"]), ("stale", ["hooks-stale"]))  # by when the list says it began
        self.assertEqual(ctxtree.health(now=self.now), [])  # and where it can say: 903 is not running, so not listed

    def test_a_claude_code_restarted_in_place_runs_the_hooks_it_read_then(self):
        # a Claude Code run again in the same process (2.1.340's /restart did that): the system's start time for it
        # stays, and Claude Code's own record of the session says when it started again and read its plugins' hooks
        self.began(p901=self.now - 7200)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - 3600)
        self.listed(901, began=self.now - 7200)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["hooks"], r["problems"]), ("stale", ["hooks-stale"]))
        self.assertIn("`/reload-plugins`", ctxtree.health_said(r, self.now))  # the one word that does it
        self.listed(901, began=self.now - 600)                             # restarted ten minutes ago
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["began"], r["started"]), (int(self.now - 7200), int(self.now - 600)))
        self.assertEqual((r["hooks"], r["problems"], r["ok"]), ("current", [], True))
        self.assertEqual(self.hook("SessionStart", 901, source="resume"), {})  # and it is not told to restart again
        self.assertEqual(ctxtree.status_of(self.path, "auto", now=self.now)["compact_why"], "not-ready")
        self.assertEqual(int(ctxtree.hooks_loaded(901)), int(self.now - 600))
        self.assertIsNone(ctxtree.hooks_loaded(999))                       # no such process

    def test_what_to_type_is_a_reload_and_never_a_restart_claude_code_does_not_have(self):
        # `/restart` is an "Unknown command" on Claude Code 2.1.357. `/reload-plugins` loads today's hooks there, in
        # the same session, and a command running in the background runs on: so nothing is said of /tasks
        self.began(p901=self.now - 7200)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - 3600)
        self.listed(901, began=self.now - 7200)
        line = ctxtree.restart_line(self.sid)
        self.assertTrue(line.startswith("type `/reload-plugins`"), line)   # what to type comes first
        self.assertIn("`claude --resume %s`" % self.sid, line)             # and the way where that doesn't load them
        self.installed("0.2.9", cached=("0.3.1",))                         # a newer one not switched on, as well
        said = [line, ctxtree.health_said(ctxtree.health(now=self.now)[0], self.now),
                json.dumps(self.hook("SessionStart", 901, source="resume"))]
        root = self.installed("0.2.9", cached=("99.0.0",))                 # and as a marketplace install hears it
        from unittest import mock
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_ROOT": root}):
            said.append(json.dumps(self.hook("SessionStart", 902, source="startup")))
            self.installed("99.0.0", updated=self.now - 60)                # switched on since
            said.append(json.dumps(self.hook("SessionStart", 903, source="resume")))
        self.assertIn("`/reload-plugins` in each session", said[1])        # update-waiting
        for words in said:
            self.assertIn("/reload-plugins", words)
            self.assertNotIn("/restart", words)
        here = os.path.dirname(os.path.abspath(ctxtree.__file__))
        for page in ["README.md"] + [os.path.join("plugin", "skills", k, "SKILL.md") for k in ("fold", "history", "sweep")]:
            with open(os.path.join(here, page), encoding="utf-8") as f:
                self.assertNotIn("/restart", f.read(), page)

    def reload(self, at, sid=None, said="Reloaded: 5 plugins · 14 skills · 7 agents · 2 hooks", **more):
        """A `/reload-plugins` typed in a session, as Claude Code 2.1.357 writes it in the log: the command, and what
        it printed"""
        row = {"type": "system", "subtype": "local_command", "timestamp": iso(at), "isMeta": False, "level": "info",
               "content": "<local-command-stdout>%s</local-command-stdout>" % said,
               "commandRun": {"command": "reload-plugins", "args": ""}}
        with open(os.path.join(self.folder, (sid or self.sid) + ".jsonl"), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"type": "user", "timestamp": iso(at), "message": {
                "role": "user", "content": "<command-name>/reload-plugins</command-name>"}}) + "\n")
            f.write(json.dumps(dict(row, **more), ensure_ascii=False) + "\n")

    def old_hooks(self, changed=3600):
        """A Claude Code that began two hours ago, in a session its start hook spoke for, and hooks changed since"""
        self.began(p901=self.now - 7200, p902=self.now - 7200)
        self.listed(901, began=self.now - 7200)
        self.hook("SessionStart", 901, source="startup", at=self.now - 7190)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - changed)
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], ["hooks-stale"])

    def test_a_claude_code_that_reloaded_its_plugins_runs_the_hooks_it_read_then(self):
        # the process, the session and "startedAt" all stay as they were: the row in the session's log is what tells
        self.old_hooks()
        self.reload(self.now - 600)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["began"], r["started"], r["reloaded"]),
                         (int(self.now - 7200), int(self.now - 7200), int(self.now - 600)))
        self.assertEqual((r["hooks"], r["problems"], r["ok"]), ("current", [], True))
        self.assertIn(", plugins reloaded %s" % ctxtree.stamp(r["reloaded"]), ctxtree.health_said(r, self.now))
        self.assertEqual(ctxtree.status_of(self.path, "auto", now=self.now)["compact_why"], "not-ready")
        self.assertEqual(self.hook("SessionStart", 901, source="resume"), {})  # and it is not told to reload again

    def test_a_reload_from_before_the_hooks_changed_is_not_enough(self):
        self.old_hooks()
        self.reload(self.now - 5000)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["hooks"], r["problems"], r["reloaded"]), ("stale", ["hooks-stale"], int(self.now - 5000)))
        self.assertIn("its Claude Code last reloaded its plugins before", ctxtree.health_said(r, self.now))
        self.assertIn("this Claude Code last reloaded its plugins",
                      self.hook("SessionStart", 901, source="resume")["systemMessage"])

    def test_a_reload_holds_in_the_sessions_the_process_goes_on_to(self):
        self.old_hooks()
        self.reload(self.now - 600)
        for sid, at in ((self.other, 300), ("cccc3333-0000-4000-8000-000000000003", 200)):  # two /clears: the row
            self.listed(901, sid=sid, began=self.now - 7200)                                # is in neither's own log
            self.assertNotIn("reload-plugins", json.dumps(self.hook("SessionStart", 901, sid=sid, source="clear", at=self.now - at)))
            r = ctxtree.health(now=self.now)[0]
            self.assertEqual((r["session"], r["hooks"], r["problems"]), (sid, "current", []))
        self.began(p901=self.now - 100)                     # the number goes to a later process: not its reload
        self.listed(901, began=self.now - 100)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "and once more", self.now - 50)
        self.assertEqual(ctxtree.health(now=self.now)[0]["reloaded"], None)

    def test_a_start_read_a_fraction_apart_each_time_is_not_a_reload(self):
        from unittest import mock
        asked = []                                          # macOS: `ps` tells how long ago, in whole seconds, so each
        def began(pid):                                     # look at the same process gives a slightly later start
            asked.append(pid)
            return self.now - 7200 + len(asked) / 100
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - 3600)
        self.listed(901, began=self.now - 7201)
        with mock.patch.object(ctxtree, "process_began", began):
            said = self.hook("SessionStart", 901, source="resume")["systemMessage"]
        self.assertIn("this Claude Code began", said)
        self.assertNotIn("reloaded", said)

    def test_another_claude_codes_reload_is_not_this_ones(self):
        self.old_hooks()
        self.reload(self.now - 600)                         # in 901; the session is then taken up in 902, as old
        self.hook("SessionStart", 902, source="resume", at=self.now - 300)
        r = ctxtree.health([self.sid], pid=902, now=self.now)[0]
        self.assertEqual((r["hooks"], r["problems"], r["reloaded"]), ("stale", ["hooks-stale"], None))

    def test_only_claude_codes_own_row_of_a_reload_that_ran_counts(self):
        self.old_hooks()
        row = "<local-command-stdout>Reloaded: 5 plugins</local-command-stdout>"
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:  # quoted: by you, and by a tool that read a log
            f.write(json.dumps(dict(human(row, 0), timestamp=iso(self.now - 500))) + "\n")
            f.write(json.dumps({"type": "user", "timestamp": iso(self.now - 400), "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t", "content": json.dumps({"type": "system", "content": row})}]}}) + "\n")
        self.reload(self.now - 300, said="Unknown command: /reload-plugins")
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], ["hooks-stale"])
        self.assertIsNone(ctxtree.reloaded_in(self.path, 0))
        self.assertIsNone(ctxtree.reloaded_in(self.path + ".gone", 0))
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(says("m%d" % i, "x" * 4000, 1)) + "\n" for i in range(600)))  # past one chunk
        size = os.path.getsize(self.path)
        self.reload(self.now - 200)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(says("n%d" % i, row, 1)) + "\n" for i in range(600)))
        self.assertGreater(size, 2 << 20)
        self.assertAlmostEqual(ctxtree.reloaded_in(self.path, 0), self.now - 200, delta=1)  # the quotes are passed by
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], [])

    def test_a_plugin_first_loaded_by_a_reload_is_known_from_its_first_hook(self):
        self.began(p901=self.now - 7200)                    # ctxtree was installed an hour ago, into a running chat
        self.listed(901, began=self.now - 7200)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "installed", self.now - 3600)
        self.reload(self.now - 600)
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], [])
        self.hook("Stop", 901, at=self.now - 300)           # its first hook there notes the session from now on only
        self.hook("turn.complete", 901, at=self.now - 300)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["problems"], r["reloaded"]), ([], int(self.now - 600)))

    def test_a_reload_after_the_plugin_was_updated_runs_the_new_version(self):
        self.began(p901=self.now - 7200)
        self.listed(901, began=self.now - 7200)
        self.installed("99.0.0", updated=self.now - 1800)
        self.hook("SessionStart", 901, source="startup", at=self.now - 7190)
        self.hook("Stop", 901, at=self.now - 900)           # a turn ended under the old one, and no module spoke
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["problems"], r["runs"]), (["old-version"], ctxtree.__version__))
        self.reload(self.now - 2400)                        # before the update
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], ["old-version"])
        self.reload(self.now - 600)                         # and after: no hook of the new one has run yet, so which
        r = ctxtree.health(now=self.now)[0]                 # it is isn't known, nor that its module is missing
        self.assertEqual((r["problems"], r["runs"]), ([], None))
        self.hook("Stop", 901, at=self.now - 300)           # a hook ran after the reload, and is still the old one
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["problems"], r["runs"]), (["old-version"], ctxtree.__version__))

    def test_no_log_is_read_for_a_reload_that_would_change_nothing(self):
        from unittest import mock
        self.began(p901=self.now - 3600)                    # began after the hooks last changed
        self.listed(901)
        with mock.patch.object(ctxtree, "reloaded_in", side_effect=AssertionError("read")):
            self.hook("SessionStart", 901, source="startup", at=self.now - 3500)
            self.hook("SessionStart", 901, sid=self.other, source="clear", at=self.now - 300)
            self.assertEqual(ctxtree.health(now=self.now)[0]["reloaded"], None)

    def test_a_record_from_before_the_process_began_is_not_this_claude_codes(self):
        self.began(p901=self.now - 600)                                    # the number went to a later process
        self.listed(901, began=self.now - 7200)
        self.assertEqual(int(ctxtree.hooks_loaded(901)), int(self.now - 600))  # the later of the two, always

    def test_a_restart_after_the_plugin_was_updated_runs_the_new_version(self):
        self.began(p901=self.now - 3600)
        self.listed(901, began=self.now - 60)                              # restarted a minute ago
        self.installed("0.3.1", updated=self.now - 600)
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], [])
        self.listed(901, began=self.now - 3600)                            # and one that was not
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], ["old-version"])

    def test_without_claude_codes_list_the_hooks_own_note_of_the_process_is_used(self):
        self.began(p901=self.now - 3600)
        self.hook("SessionStart", 901, source="startup", at=self.now - 3500)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["session"], r["pid"], r["claude"]), (self.sid, 901, None))
        told = ctxtree.health([self.sid[:8]], pid=905, now=self.now)[0]  # the caller knows the process better
        self.assertEqual((told["pid"], told["began"], told["start_hook"]), (905, None, None))

    def test_the_module_is_noted_where_compactions_do_not_fold_too(self):
        from unittest import mock
        self.began(p901=self.now - 3600)
        self.listed(901)
        with mock.patch.dict(os.environ, {"CTXTREE_COMPACT": ""}):
            self.assertEqual(self.hook("turn.complete", 901, at=self.now - 60), {})  # it is told nothing, as before
            r = ctxtree.health(now=self.now)[0]
            self.assertEqual((r["module"], r["compact"], r["compact_why"]), (int(self.now - 60), None, "config-off"))
            self.assertEqual((r["config"], r["problems"]), ({"compact": None, "fold_at": None}, []))  # off by choice
        self.assertEqual(ctxtree.health(now=self.now)[0]["compact"], "fold")  # switched on: it folds from here

    def test_a_turn_that_ended_with_no_word_from_the_module_is_a_problem(self):
        self.began(p901=self.now - 3600)
        self.listed(901)
        self.hook("SessionStart", 901, source="clear", at=self.now - 300)
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], [])  # no turn has ended yet: nothing to hear
        self.hook("Stop", 901, at=self.now - 30)
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["module"], r["problems"], r["compact_why"]), (None, ["no-module"], "not-ready"))
        self.hook("turn.complete", 901, at=self.now - 29)
        self.assertEqual(ctxtree.health(now=self.now)[0]["problems"], [])
        self.hook("Stop", 901, at=self.now + 900)   # a later turn the module stayed quiet at (an error ended it):
        r = ctxtree.health(now=self.now + 901)[0]   # it is loaded for as long as the process runs
        self.assertEqual((r["problems"], r["compact"]), ([], "fold"))

    def test_the_newest_ctxtree_on_the_machine_is_read_from_the_plugin_manager(self):
        self.assertEqual(ctxtree.plugin_installs(), {"name": None, "installed": None, "newest": None, "updated": None})
        self.installed("0.3.9", cached=("0.2.9", "0.3.10", "not-a-version"), updated=self.now - 500)
        self.assertEqual(ctxtree.plugin_installs(), {"name": "ctxtree@ctxtree", "installed": "0.3.9", "newest": "0.3.10",
                                                     "updated": int(self.now - 500)})  # 0.3.10 is after 0.3.9
        self.installed("0.3.9", listed="0.4.0")
        self.assertEqual(ctxtree.plugin_installs()["newest"], "0.4.0")   # the marketplace's own clone lists a newer
        self.write(os.path.join(self.claude, "plugins", "installed_plugins.json"), "{not json")
        self.assertEqual(ctxtree.plugin_installs()["installed"], None)   # unreadable: nothing is claimed

    def test_a_newer_version_downloaded_and_not_switched_on_is_a_problem_with_what_to_type(self):
        self.began(p901=self.now - 3600)
        self.listed(901)
        self.installed("0.2.9", cached=("0.3.1",))
        r = ctxtree.health(now=self.now)[0]
        self.assertEqual((r["installed"], r["newest"]), ("0.2.9", "0.3.1"))
        self.assertEqual((r["problems"], r["update"]), (["update-waiting"], "claude plugin update ctxtree@ctxtree"))

    def test_a_claude_code_that_began_before_the_plugin_was_updated_runs_the_old_version(self):
        from unittest import mock
        self.began(p901=self.now - 3600, p902=self.now - 60)
        self.listed(901)
        self.listed(902, sid=self.other, began=self.now - 60)
        write_session(os.path.join(self.folder, self.other + ".jsonl"),
                      [dict(human("another", 0), cwd=APP), says("m1", "Done.", 1)])
        self.installed("0.3.1", updated=self.now - 600)
        old, new = sorted(ctxtree.health(now=self.now), key=lambda r: r["pid"])
        self.assertEqual((old["runs"], old["problems"]), (None, ["old-version"]))  # told by when it began
        self.assertEqual((new["problems"], new["update"]), ([], None))             # began since: it runs 0.3.1
        with mock.patch.object(ctxtree, "__version__", "0.2.9"):                   # and by what its hooks say they are
            self.hook("Stop", 902, sid=self.other, at=self.now - 10)
        new = [r for r in ctxtree.health(now=self.now) if r["pid"] == 902][0]
        self.assertEqual((new["runs"], new["problems"]), ("0.2.9", ["old-version"]))

    def test_a_session_start_under_an_old_install_says_what_to_type_once_a_day(self):
        from unittest import mock
        root = self.installed("0.2.9", cached=("0.3.1",))
        self.began(p901=self.now - 5, p903=self.now - 5, p904=self.now + 90000)
        with mock.patch.object(ctxtree, "__version__", "0.2.9"), mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_ROOT": root}):
            said = self.hook("SessionStart", 901, source="startup")
            self.assertIn("ctxtree 0.3.1 is on this machine and not switched on", said["systemMessage"])
            self.assertIn("runs 0.2.9", said["systemMessage"])
            self.assertIn("`claude plugin update ctxtree@ctxtree`", said["systemMessage"])
            self.assertIn("`claude --resume %s`" % self.sid, said["systemMessage"])  # the whole id, never `claude -c`
            self.assertIn("claude plugin update ctxtree@ctxtree", said["hookSpecificOutput"]["additionalContext"])
            again = self.hook("SessionStart", 903, source="startup", at=self.now + 3600)
            self.assertNotIn("plugin update", json.dumps(again))             # once a day on a machine, not at each start
            later = self.hook("SessionStart", 904, source="startup", at=self.now + 90000)
            self.assertIn("claude plugin update ctxtree@ctxtree", later["systemMessage"])
        with mock.patch.object(ctxtree, "__version__", "0.2.9"):                 # a checkout linked in is no install:
            quiet = self.hook("SessionStart", 901, source="startup", at=self.now + 200000)  # nothing to update
            self.assertNotIn("plugin update", json.dumps(quiet))

    def test_a_session_resumed_in_a_claude_code_older_than_the_update_is_told_to_restart(self):
        from unittest import mock
        self.installed("0.3.1", updated=self.now - 600)
        root = os.path.join(self.claude, "plugins", "cache", "ctxtree", "ctxtree", "0.2.9")
        for n in ("hooks.json", "register.ts"):
            self.write(os.path.join(root, "hooks", n), "as first installed", self.now - 86400)
        self.began(p901=self.now - 3600, p902=self.now - 60)
        with mock.patch.object(ctxtree, "__version__", "0.2.9"), mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_ROOT": root}):
            said = self.hook("SessionStart", 901, source="resume")
            self.assertIn("runs ctxtree 0.2.9", said["systemMessage"])
            self.assertIn("0.3.1", said["systemMessage"])
            self.assertIn("/exit, then `claude --resume %s`" % self.sid, said["systemMessage"])
            self.assertNotIn("plugin update", json.dumps(said))                # it is switched on: a restart is all
            self.assertNotIn("0.2.9", json.dumps(self.hook("SessionStart", 901, source="resume", at=self.now + 600)))
            self.assertIn("0.2.9", json.dumps(self.hook("SessionStart", 901, source="resume", at=self.now + 7 * 3600)))

    def test_the_command_prints_it_as_json_or_as_lines(self):
        self.began(p901=self.now - 3600, p902=self.now - 3600)
        self.listed(901)
        self.hook("SessionStart", 901, source="startup", at=self.now - 3500)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["health", "--json"]), 0)
        rows = json.loads(out.getvalue())
        self.assertEqual([(r["session"], r["pid"], r["ok"]) for r in rows], [(self.sid, 901, True)])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["health", self.sid[:8], "--pid", "902", "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())[0]["pid"], 902)
        self.write(os.path.join(self.plugin, "hooks", "register.ts"), "changed since", self.now - 600)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["health"]), 1)                      # something is wrong: said, and exit 1
        self.assertIn("aaaa1111", out.getvalue())
        self.assertIn("began before ctxtree's hooks last changed", out.getvalue())
        self.assertIn("claude --resume %s" % self.sid, out.getvalue())


# A stand-in for `claude`: it notes how it was run, and answers what the test chose (answer.json)
STANDIN = '''import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "keepwarm": os.environ.get("CTXTREE_KEEPWARM"),
                        "claudecode": os.environ.get("CLAUDECODE")}) + "\\n")
with open(os.path.join(here, "answer.json"), encoding="utf-8") as f:
    answer = json.load(f)
sys.stdout.buffer.write(answer["out"].encode("utf-8"))  # as claude writes it, on Windows too (not the console's code page)
sys.exit(answer["code"])
'''


class KeepWarm(unittest.TestCase):
    """The keeper: a throwaway copy of an idle session, run after each 55 minutes of quiet, keeps its cache warm"""
    SID = "5e55a0a1-0000-4000-8000-00000000abcd"

    def setUp(self):
        from unittest import mock
        self.mock = mock
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = self.dir.name
        self.bin, self.folder = os.path.join(d, "bin"), os.path.join(d, "app")
        os.makedirs(self.bin)
        os.makedirs(self.folder)
        env = mock.patch.dict(os.environ, {k: os.path.join(d, k) for k in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")})
        env.start()
        self.addCleanup(env.stop)
        for k in ("CTXTREE_WARM", "CTXTREE_KEEPWARM"):
            os.environ.pop(k, None)
        os.environ.update({"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli"})  # the session the keeper is started in
        os.environ["PATH"] = self.bin + os.pathsep + os.environ.get("PATH", "")
        self.path = os.path.join(d, self.SID + ".jsonl")
        self.base = float(int(time.time()) - 600)  # its reply, ten minutes ago
        self.rows = []
        self.reply(0)
        self.answer(read=82000, write=400)
        script = os.path.join(self.bin, "standin.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write(STANDIN)
        if os.name == "nt":
            with open(os.path.join(self.bin, "claude.cmd"), "w", encoding="utf-8", newline="\r\n") as f:
                f.write('@"%s" "%s" %%*\n' % (sys.executable, script))
        else:
            with open(os.path.join(self.bin, "claude"), "w", encoding="utf-8", newline="\n") as f:
                f.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, script))
            os.chmod(os.path.join(self.bin, "claude"), 0o755)

    def iso(self, minutes):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(self.base + minutes * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def reply(self, m, five=False, entrypoint="cli"):
        made = {"ephemeral_5m_input_tokens": 2000} if five else {"ephemeral_1h_input_tokens": 2000}
        said = dict(human("go on", 0), timestamp=self.iso(m), cwd=self.folder, entrypoint=entrypoint, sessionId=self.SID)
        self.rows += [said, {"type": "assistant", "timestamp": self.iso(m), "cwd": self.folder, "entrypoint": entrypoint,
                             "sessionId": self.SID, "message": {
                                 "id": "r%d" % m, "role": "assistant", "model": "claude-opus-5-5",
                                 "content": [{"type": "text", "text": "done"}],
                                 "usage": {"input_tokens": 3, "cache_read_input_tokens": 80000, "cache_creation_input_tokens": 2000,
                                           "output_tokens": 50, "cache_creation": made}}}]
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(r) + "\n" for r in self.rows))

    def answer(self, read=0, write=0, code=0, out=None, first=None):
        """What the stand-in claude prints: a ping's stream, its first request's reply (it read `first` from the cache,
        or `read` where None) and the run's result (`read` and `write` the whole run's)"""
        if out is None:
            usage = lambda r: {"input_tokens": 5, "cache_read_input_tokens": r, "cache_creation_input_tokens": write,
                               "output_tokens": 2}
            out = "".join(json.dumps(e) + "\n" for e in (
                {"type": "system", "subtype": "init"},
                {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}],
                                                  "usage": usage(read if first is None else first)}},
                {"type": "result", "is_error": False, "result": "ok", "total_cost_usd": 0.02, "usage": usage(read)}))
        with open(os.path.join(self.bin, "answer.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"out": out, "code": code}, f)

    def calls(self):
        try:
            with open(os.path.join(self.bin, "calls.jsonl"), encoding="utf-8") as f:
                return [json.loads(line) for line in f]
        except OSError:
            return []

    def journal(self):
        try:
            with open(os.path.join(ctxtree.warm_dir(), "journal.jsonl"), encoding="utf-8") as f:
                return [json.loads(line) for line in f]
        except OSError:
            return []

    def pings(self):
        """The minutes after the first reply each ping was run at"""
        return [round((r["t"] - self.base) / 60) for r in self.journal() if "read" in r]

    def keeper(self, start=11, during=None, pid=None):
        clock, naps = {"t": self.base + start * 60}, []

        def sleep(s):
            naps.append(s)
            clock["t"] += s
            if during:
                during(clock["t"])
            if len(naps) > 1000:
                raise AssertionError("the keeper never stopped")
        return ctxtree.keep_warm(self.path, self.SID, now=lambda: clock["t"], sleep=sleep, pid=pid), naps

    def mark(self, pid, wake):
        with open(ctxtree.keeper_mark(self.SID), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"pid": pid, "wake": wake}, f)

    def test_pings_at_55_minutes_then_again_then_stops_at_the_deadline(self):
        why, naps = self.keeper()
        self.assertEqual(why, "deadline")
        self.assertEqual(self.pings(), [55, 110])                       # none at 165: past 2 hours after the reply
        self.assertTrue(naps and max(naps) <= ctxtree.WARM_NAP)
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        settings = os.path.join(ctxtree.warm_dir(), "ping-settings.json")
        self.assertEqual(calls[0]["argv"], ["-p", "--resume", self.SID, "--fork-session", "--no-session-persistence",
                                            "--permission-mode", "plan", "--settings", settings, "--model",
                                            "claude-opus-5-5", "--output-format", "stream-json", "--verbose",
                                            ctxtree.WARM_ASK])
        with open(settings, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"disableAllHooks": True})  # the copy runs no hooks, ctxtree's or anyone's
        self.assertEqual(os.path.realpath(calls[0]["cwd"]), os.path.realpath(self.folder))
        self.assertEqual(calls[0]["keepwarm"], "1")                     # its own hooks do nothing
        self.assertIsNone(calls[0]["claudecode"])                       # not taken for a session inside another
        ping = [r for r in self.journal() if "read" in r][0]
        self.assertEqual((ping["read"], ping["write"], ping["usd"], ping["window"], ping["session"], ping["first"]),
                         (82000, 400, 0.02, 82003, self.SID, 82000))
        self.assertEqual(self.journal()[-1]["stopped"], "deadline")
        self.assertFalse(os.path.exists(ctxtree.keeper_mark(self.SID)))  # the session is free for the next keeper

    def test_a_newer_reply_starts_the_count_over(self):
        def during(t):
            if t >= self.base + 30 * 60 and len(self.rows) == 2:
                self.reply(30)
        self.assertEqual(self.keeper(during=during)[0], "deadline")
        self.assertEqual(self.pings(), [85, 140])

    def test_a_message_sent_with_no_reply_yet_starts_the_count_over_too(self):
        def during(t):
            if t >= self.base + 50 * 60 and len(self.rows) == 2:
                self.rows.append(dict(human("and this?", 0), timestamp=self.iso(50), cwd=self.folder, entrypoint="cli"))
                with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(self.rows[-1]) + "\n")
        self.assertEqual(self.keeper(during=during)[0], "deadline")
        self.assertEqual(self.pings(), [105])                           # the deadline still counts from the reply

    def test_stops_where_the_ping_finds_the_cache_lapsed(self):
        self.answer(read=1000, write=81000)
        why = self.keeper()[0]
        self.assertTrue(why.startswith("lapsed"), why)
        self.assertEqual(self.pings(), [55])
        self.assertEqual(self.journal()[-1]["stopped"], why)

    def test_a_ping_sent_back_for_more_is_judged_by_its_first_request(self):
        # 0.3.14's copy ran the session's hooks, and a Stop hook there sent it back: its later requests read back what
        # its first wrote, so a ping whose first found the cache lapsed read twice the window and went for a hit
        with open(os.path.join(ctxtree.warm_dir(), "ping-settings.json"), "w", encoding="utf-8", newline="\n") as f:
            f.write('{"disableAllHooks": false}')                       # put right before the copy runs
        self.answer(first=1000, read=1000 + 82000 + 83000, write=82500)
        self.assertEqual(self.keeper()[0], "lapsed: the ping read 1k of 82k from the cache")
        ping = [r for r in self.journal() if "read" in r]
        self.assertEqual([(r["first"], r["read"]) for r in ping], [(1000, 166000)])
        j = ctxtree.warm_ledger(7)
        self.assertEqual((j["pings"], j["hits"], j["misses"], j["missed"][0]["read"]), (1, 0, 1, 1000))
        with open(os.path.join(ctxtree.warm_dir(), "ping-settings.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"disableAllHooks": True})
        # one whose first found it warm, sent back all the same, is a hit
        os.remove(os.path.join(ctxtree.warm_dir(), "journal.jsonl"))
        self.answer(first=82000, read=82000 + 83000, write=1200)
        self.assertEqual(self.keeper()[0], "deadline")
        self.assertEqual(self.pings(), [55, 110])

    def test_a_ping_stream_with_odd_lines_is_read_whole(self):
        # JSON.stringify leaves U+2028, U+2029 and U+0085 raw, which str.splitlines() splits at; a blank or plain line
        # between the stream's lines is passed over; a settings file that isn't UTF-8 is written again
        with open(os.path.join(ctxtree.warm_dir(), "ping-settings.json"), "wb") as f:
            f.write(b"\xff\xfe{")
        reply = {"type": "assistant", "message": {"content": [{"type": "text", "text": "o k \u0085"}],
                                                  "usage": {"cache_read_input_tokens": 1000}}}
        said = {"type": "result", "is_error": False, "result": "o k", "total_cost_usd": 0.02,
                "usage": {"input_tokens": 5, "cache_read_input_tokens": 90000, "cache_creation_input_tokens": 81000,
                          "output_tokens": 2}}
        self.answer(out="\n".join([json.dumps({"type": "system"}), "", "a plain line", json.dumps(reply, ensure_ascii=False),
                                   json.dumps(said, ensure_ascii=False), ""]))
        self.assertEqual(self.keeper()[0], "lapsed: the ping read 1k of 82k from the cache")
        self.assertEqual([(r["first"], r["read"]) for r in self.journal() if "read" in r], [(1000, 90000)])

    def test_the_journal_judges_a_ping_by_its_first_request(self):
        now, w = 1_800_000_000, 100000
        row = lambda sid, first, read: dict({"t": now, "session": sid, "read": read, "write": w, "window": w,
                                             "usd": 0.1}, **({} if first is None else {"first": first}))
        self.write_journal([row("a", 1000, 201000),                      # twice the window read; its first, a miss
                            row("b", 100000, 210000),                    # sent back after a hit: still a hit
                            row("c", None, 1000)])                       # from before `first`: by the whole run's
        j = ctxtree.warm_ledger(7, now=now)
        self.assertEqual((j["pings"], j["hits"], j["misses"]), (3, 1, 2))
        self.assertEqual([(r["session"], r["read"]) for r in j["missed"]], [("a", 1000), ("c", 1000)])

    def test_stops_where_claude_fails_or_is_not_found(self):
        self.answer(code=1, out="Error: no conversation found")
        why = self.keeper()[0]
        self.assertTrue(why.startswith("claude failed"), why)
        self.assertEqual((len(self.calls()), self.pings()), (1, []))
        empty = os.path.join(self.dir.name, "empty")
        os.makedirs(empty)
        os.environ["PATH"] = empty
        self.assertEqual(self.keeper()[0], "claude isn't on the PATH")
        self.assertEqual(len(self.calls()), 1)

    def test_a_failed_ping_says_why_in_claudes_words(self):
        # 0.3.14 journaled the output's first 200 characters, which said nothing of why (7 keepers on 12-18)
        init = {"type": "system", "subtype": "init", "tools": ["Bash"] * 100}
        said = {"type": "result", "is_error": True, "result": "Claude usage limit reached", "total_cost_usd": 0}
        self.answer(code=1, out=json.dumps(init) + "\n" + json.dumps(said) + "\n")
        self.assertEqual(self.keeper()[0], "claude failed (exit 1): Claude usage limit reached")
        self.answer(code=0, out=json.dumps(init) + "\n" + json.dumps(dict(said, result="", subtype="error_during_execution")))
        self.assertEqual(self.keeper()[0], "claude failed (exit 0): error_during_execution")
        self.answer(code=1, out=json.dumps(init) + "\nError: no conversation found\n")   # no result: its plain words
        self.assertEqual(self.keeper()[0], "claude failed (exit 1): Error: no conversation found")

    def test_a_keeper_that_wakes_after_the_cache_lapsed_does_not_ping(self):
        self.assertEqual(self.keeper(start=70)[0], "lapsed before a ping")
        self.assertEqual(self.calls(), [])

    def stale(self):
        """stale_links says 3 until unstale (not patch.stopall, which would stop setUp's patch of the environment too)"""
        self.stale_patch = self.mock.patch.object(ctxtree, "stale_links", return_value=3)
        self.stale_patch.start()

    def unstale(self):
        if getattr(self, "stale_patch", None):
            self.stale_patch.stop()
            self.stale_patch = None

    def test_never_pings(self):
        cases = (("a 5-minute cache", lambda: self.reply(0, five=True)),
                 ("not an interactive session", lambda: self.reply(0, entrypoint="sdk-cli")),
                 ("stale links after a fold", self.stale),
                 ("inside a keeper's copy", lambda: os.environ.__setitem__("CTXTREE_KEEPWARM", "1")),
                 ("off", lambda: os.environ.__setitem__("CTXTREE_WARM", "off")))
        for said, make in cases:
            with self.subTest(said), self.mock.patch.dict(os.environ):
                self.rows = []
                make()
                if not self.rows:
                    self.reply(0)
                try:
                    why = self.keeper()[0]
                finally:
                    self.unstale()
                self.assertTrue(why.startswith(said), why)
                self.assertEqual(self.calls(), [])

    def test_a_session_that_cant_be_warmed_starts_no_keeper_each_turn(self):
        event = {"hook_event_name": "Stop", "session_id": self.SID, "transcript_path": self.path, "cwd": self.folder}
        os.environ["CTXTREE_WARM"] = "2"
        with self.mock.patch.object(ctxtree, "detach") as started:
            for make, lasts in ((lambda: self.reply(0, five=True), True), (self.stale, False)):
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(ctxtree.warm_dir(), self.SID + ".never"))
                self.rows = []
                self.reply(0)
                make()
                try:
                    self.keeper()
                finally:
                    self.unstale()
                ctxtree.hook(event, now=self.base + 15 * 60)
                self.assertEqual(started.call_count, 0 if lasts else 1)     # stale links: a mend may put them right
                started.reset_mock()
            with open(os.path.join(ctxtree.warm_dir(), self.SID + ".never"), "w", encoding="utf-8") as f:
                f.write("{}")
            ctxtree.hook(event, now=time.time() + ctxtree.WARM_NEVER_FOR + 60)  # a while later it is looked at again
            self.assertEqual(started.call_count, 1)
            self.reply(0)
            with contextlib.redirect_stdout(io.StringIO()):
                ctxtree.main(["warm", self.path])                           # asked for by name: looked at afresh
            self.assertFalse(os.path.exists(os.path.join(ctxtree.warm_dir(), self.SID + ".never")))

    def test_a_let_go_during_a_ping_is_not_undone(self):
        real = ctxtree.warm_ping

        def ping(sid, seen):
            got = real(sid, seen)
            ctxtree.warm_let_go(sid)                                         # a /clear while the copy ran
            return got
        with self.mock.patch.object(ctxtree, "warm_ping", side_effect=ping):
            self.assertEqual(self.keeper()[0], "let go")
        self.assertEqual(self.pings(), [55])
        self.assertFalse(os.path.exists(ctxtree.keeper_mark(self.SID)))

    def test_stops_when_keep_warm_is_turned_off_while_it_sleeps(self):
        def during(t):
            if t >= self.base + 30 * 60:
                ctxtree.config_set("keepwarm", "off")
        self.assertEqual(self.keeper(during=during)[0], "off")
        self.assertEqual(self.calls(), [])

    def test_one_keeper_a_session(self):
        self.mark(os.getppid(), self.base + 55 * 60)                       # another keeper, alive and due to wake
        self.assertEqual(self.keeper()[0], "a keeper runs already")
        self.assertEqual(self.calls(), [])
        with open(ctxtree.keeper_mark(self.SID), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["pid"], os.getppid())             # its mark is left as it was

        def taken(t):
            if t >= self.base + 20 * 60:
                self.mark(os.getppid(), t + 3000)
        os.remove(ctxtree.keeper_mark(self.SID))
        self.assertEqual(self.keeper(during=taken)[0], "replaced")         # two started at once: one leaves at its wake
        self.assertEqual(self.calls(), [])

    def test_a_gone_keepers_mark_is_taken_over(self):
        import subprocess
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        for pid, wake in ((p.pid, self.base + 55 * 60), (os.getppid(), self.base - 3600)):  # ended; or long past its wake
            with self.subTest(pid=pid):
                self.mark(pid, wake)
                self.assertEqual(self.keeper()[0], "deadline")
        self.assertEqual(self.pings(), [55, 110, 55, 110])

    def test_the_stop_hook_starts_a_keeper(self):
        os.environ["CTXTREE_WARM"] = "2"
        event = {"hook_event_name": "Stop", "session_id": self.SID, "transcript_path": self.path, "cwd": self.folder}
        with self.mock.patch.object(ctxtree, "detach") as started:
            ctxtree.hook(event, now=self.base + 60)
            self.assertEqual(started.call_count, 1)
            argv, env = started.call_args[0][0], started.call_args[1]["env"]
            self.assertEqual(argv[1:], [os.path.abspath(ctxtree.__file__), "warm", "--keeper", "--sid", self.SID, self.path])
            self.assertNotIn("CLAUDECODE", env)
            self.mark(os.getppid(), self.base + 3600)                       # its keeper runs: no second one
            ctxtree.hook(event, now=self.base + 120)
            os.remove(ctxtree.keeper_mark(self.SID))
            ctxtree.hook(dict(event, hook_event_name="SessionStart", source="startup"), now=self.base + 120)
            os.environ["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"                # a program's run
            ctxtree.hook(event, now=self.base + 120)
            os.environ.update({"CLAUDE_CODE_ENTRYPOINT": "cli", "CTXTREE_WARM": "off"})
            ctxtree.hook(event, now=self.base + 120)
            self.assertEqual(started.call_count, 1)

    def asks_permission(self, m):
        """The turn goes on at minute m and stops at a permission prompt: its request asked for a call that has no
        result yet, as Claude Code's log ends while the prompt waits (2.1.340)"""
        usage = {"input_tokens": 3, "cache_read_input_tokens": 80000, "cache_creation_input_tokens": 2000,
                 "output_tokens": 50, "cache_creation": {"ephemeral_1h_input_tokens": 2000}}
        self.rows += [dict(human("commit it", 0), timestamp=self.iso(m), cwd=self.folder, entrypoint="cli",
                           sessionId=self.SID),
                      {"type": "assistant", "timestamp": self.iso(m), "cwd": self.folder, "entrypoint": "cli",
                       "sessionId": self.SID, "message": {
                           "id": "w%d" % m, "role": "assistant", "model": "claude-opus-5-5", "usage": usage,
                           "content": [{"type": "tool_use", "id": "t%d" % m, "name": "Bash",
                                        "input": {"command": "git commit -m x"}}]}}]
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(r) + "\n" for r in self.rows))

    def held(self, pid, sid=None):
        """A running Claude Code's record of the session it runs (sessions/<pid>.json beside its projects)"""
        root = os.path.join(self.dir.name, "claude", "projects")
        patch = self.mock.patch.object(ctxtree, "ROOT", root)
        patch.start()
        self.addCleanup(patch.stop)
        os.makedirs(os.path.join(os.path.dirname(root), "sessions"), exist_ok=True)
        with open(os.path.join(os.path.dirname(root), "sessions", "%d.json" % pid), "w", encoding="utf-8") as f:
            json.dump({"pid": pid, "sessionId": sid or self.SID, "kind": "interactive"}, f)

    def test_a_turn_waiting_at_a_permission_prompt_is_kept_warm_up_to_12_hours(self):
        # 2026-12-21: a turn sat 9 hours at a prompt, kept warm 2, and wrote 144k tokens to the cache when it went on
        self.held(os.getpid())
        self.asks_permission(5)
        self.assertTrue(ctxtree.warm_session(self.path, self.base + 6 * 60)["waiting"])
        self.assertEqual(self.keeper()[0], "deadline")
        self.assertEqual(self.pings(), list(range(60, 5 + 12 * 60 + 1, 55)))  # each 55 minutes, to 12 hours after it

    def test_a_waiting_turn_whose_claude_code_has_gone_is_kept_its_hours_alone(self):
        # its log ends on the same call, and nobody may come back to it: no record, a process gone, another session
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        nowhere = self.mock.patch.object(ctxtree, "ROOT", os.path.join(self.dir.name, "nowhere", "projects"))
        nowhere.start()
        self.addCleanup(nowhere.stop)
        for held in (None, (gone.pid, None), (os.getpid(), "6e55a0a1-0000-4000-8000-00000000abcd")):
            with self.subTest(held=held):
                if held:
                    self.held(*held)
                os.remove(self.path)
                self.rows = self.rows[:2]
                self.asks_permission(5)
                with open(os.path.join(ctxtree.warm_dir(), "journal.jsonl"), "w"):
                    pass
                self.assertEqual(self.keeper()[0], "deadline")
                self.assertEqual(self.pings(), [60, 115])
                self.assertFalse(ctxtree.warm_session(self.path, self.base + 6 * 60)["waiting"])

    def test_an_answered_prompt_counts_its_hours_from_the_reply_after_it(self):
        self.held(os.getpid())
        self.asks_permission(5)

        def answered(t):
            if t >= self.base + 200 * 60 and self.rows[-1]["type"] == "assistant" and len(self.rows) == 4:
                self.rows.append({"type": "user", "timestamp": self.iso(200), "cwd": self.folder, "entrypoint": "cli",
                                  "message": {"role": "user", "content": [
                                      {"type": "tool_result", "tool_use_id": "t5", "content": "[main 1a2b3c] x"}]}})
                self.reply(200)
        self.assertEqual(self.keeper(during=answered)[0], "deadline")
        self.assertEqual(self.pings(), [60, 115, 170, 255, 310])

    def test_the_permission_prompt_starts_a_keeper_and_says_nothing(self):
        # a keeper that stopped before the turn began: the prompt's notification starts one, and nothing is said there
        os.environ["CTXTREE_WARM"] = "2"
        event = {"hook_event_name": "Notification", "notification_type": "permission_prompt", "session_id": self.SID,
                 "transcript_path": self.path, "cwd": self.folder, "message": "Claude needs your permission"}
        with self.mock.patch.object(ctxtree, "detach") as started, self.mock.patch.object(ctxtree, "hook_says") as says:
            self.assertIsNone(ctxtree.hook(event, now=self.base + 60))
            self.assertEqual((started.call_count, says.call_count), (1, 0))
            self.assertEqual(started.call_args[0][0][2:4], ["warm", "--keeper"])
            self.mark(os.getppid(), self.base + 3600)                       # its keeper runs: no second one
            ctxtree.hook(event, now=self.base + 120)
            self.assertEqual(started.call_count, 1)

    def test_a_clear_lets_the_cleared_sessions_keeper_go(self):
        def cleared(t):
            if t >= self.base + 30 * 60 and os.path.exists(ctxtree.keeper_mark(self.SID)):
                new = os.path.join(self.dir.name, "6e55a0a1-0000-4000-8000-00000000abcd.jsonl")
                with self.mock.patch.object(ctxtree, "cleared_from", return_value=self.SID):
                    ctxtree.hook({"hook_event_name": "SessionStart", "source": "clear", "transcript_path": new,
                                  "session_id": "6e55a0a1-0000-4000-8000-00000000abcd", "cwd": self.folder}, now=t)
        self.assertEqual(self.keeper(during=cleared)[0], "let go")
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.journal()[-1]["stopped"], "let go")

    def test_the_hooks_do_nothing_in_a_keepers_copy(self):
        os.environ.update({"CTXTREE_WARM": "2", "CTXTREE_KEEPWARM": "1"})
        event = {"hook_event_name": "Stop", "session_id": self.SID, "transcript_path": self.path, "cwd": self.folder}
        with self.mock.patch.object(ctxtree, "detach") as started, self.mock.patch.object(ctxtree, "hook_says") as says:
            self.assertIsNone(ctxtree.hook(event))
            self.assertIsNone(ctxtree.hook(dict(event, hook_event_name="SessionStart", source="resume")))
        self.assertEqual((started.call_count, says.call_count), (0, 0))

    def test_warm_command(self):
        out = io.StringIO()
        with self.mock.patch.object(ctxtree, "detach") as started, contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["warm", self.path, "--hours", "1"]), 0)
        self.assertIn("Keeping 5e55a0a1 warm until", out.getvalue())
        self.assertEqual(started.call_args[0][0][-5:], ["warm", "--keeper", "--sid", self.SID, self.path])
        self.assertEqual(ctxtree.warm_hours(self.SID), 1.0)                # its own hours, whatever the default
        self.assertEqual(self.keeper()[0], "deadline")
        self.assertEqual(self.pings(), [55])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ctxtree.main(["warm", "--auto", "off"]), 0)
            self.assertEqual((ctxtree.warm_auto(), ctxtree.warm_hours("other1"), ctxtree.warm_hours(self.SID)), (0, 0, 1.0))
            self.assertEqual(ctxtree.main(["warm", "--auto", "3"]), 0)
            self.assertEqual((ctxtree.warm_auto(), ctxtree.config_get("keepwarm")), (3.0, "3"))
            os.environ["CTXTREE_WARM"] = "off"
            self.assertEqual(ctxtree.warm_auto(), 0)                       # the variable beats the saved one
            self.assertEqual(ctxtree.main(["warm", self.path, "--hours", "0"]), 0)
            self.assertEqual(ctxtree.warm_hours(self.SID), 0)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            ctxtree.main(["warm", "--auto", "soon"])

    def write_journal(self, rows, extra=""):
        with open(os.path.join(ctxtree.warm_dir(), "journal.jsonl"), "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows) + extra)

    def test_the_journal_read_against_its_break_even(self):
        now, w = 1_800_000_000, 100000
        ping = lambda days, sid, read, usd: {"t": now - days * 86400, "session": sid, "read": read, "write": w - read,
                                             "window": w, "usd": usd, "model": "claude-opus-5-5"}
        self.write_journal([ping(8, "old", 0, 9.0),                        # past the 7 days
                            ping(1, "a", 90000, 0.25),                     # read 90% of it: a hit
                            ping(1, "a", 89999, 1.5),                      # a token short: a miss
                            ping(2, "b", 100000, None)]                    # its cost unknown: 0
                           + [ping(3, "c", 1000, 1.0) for _ in range(5)]
                           + [{"t": now - 3600, "session": "a", "stopped": "deadline"},
                              {"t": now - 3600, "session": "c", "stopped": "lapsed: the ping read 1k of 100k from the cache"},
                              {"t": now - 7200, "session": "c", "stopped": "lapsed: the ping read 2k of 100k from the cache"},
                              {"t": now - 9 * 86400, "session": "old", "stopped": "off"},
                              {"session": "x", "read": 0, "window": w},     # no time: not in the days
                              {"t": now, "session": "y", "window": 0}],     # no window: not a ping
                           extra="not json\n[1, 2]\n")
        j = ctxtree.warm_ledger(7, now=now)
        self.assertEqual({k: v for k, v in j.items() if k != "missed"},
                         {"days": 7, "pings": 8, "sessions": 3, "hits": 2, "misses": 6, "usd": 6.75, "misses_usd": 6.5,
                          "stopped": {"lapsed": 2, "deadline": 1}})
        self.assertEqual(j["missed"][0], {"t": now - 86400, "session": "a", "read": 89999, "window": w, "usd": 1.5})
        self.assertEqual(len(j["missed"]), 5)                              # up to 5 listed
        self.assertEqual([ctxtree.warm_ledger(7, sid="a", now=now)[k] for k in ("pings", "hits", "misses", "stopped")],
                         [2, 1, 1, {"deadline": 1}])
        everything = ctxtree.warm_ledger(None, sid="old", now=now)
        self.assertEqual((everything["pings"], everything["misses"], everything["stopped"]), (1, 1, {"off": 1}))
        said = ctxtree.warm_ledger_lines(j)
        self.assertEqual(said[:2], ["Last 7 days: 8 pings in 3 sessions, $6.75 at list price.",
                                    "  Hits 2, misses 6 (75.0%), $6.50 of the cost on misses. A hit read 90% of the window or more."])
        self.assertEqual(said[2], "    missed %s a: read 89k of 100k, $1.50" % ctxtree.stamp(now - 86400, "%m-%d %H:%M"))
        self.assertEqual(said[7:], ["    and 1 more",
                                    "  Keep-warm breaks even at about 1 miss in 20 pings: a miss writes the whole window again.",
                                    "  Keepers stopped: lapsed 2, deadline 1."])
        os.remove(os.path.join(ctxtree.warm_dir(), "journal.jsonl"))
        self.assertEqual(ctxtree.warm_ledger_lines(ctxtree.warm_ledger(7, now=now)), ["Last 7 days: no pings."])

    def test_a_ping_is_priced_from_its_tokens_not_claudes_running_total(self):
        # a resumed run's total_cost_usd can carry the session's whole cost: 0.3.13 journaled $339.20 for a $0.15 ping
        self.answer(out=json.dumps({"type": "result", "is_error": False, "result": "ok", "total_cost_usd": 339.2,
                                    "usage": {"input_tokens": 2, "cache_read_input_tokens": 82000,
                                              "cache_creation_input_tokens": 400, "output_tokens": 4}}))
        self.assertEqual(self.keeper()[0], "deadline")
        self.assertEqual([r["usd"] for r in self.journal() if "read" in r], [339.2, 339.2])  # kept as claude said it
        p = ctxtree.prices("claude-opus-5-5")
        each = (2 * p[0] + 4 * p[1] + 82000 * p[2] + 400 * p[4]) / 1e6
        j = ctxtree.warm_ledger(7)
        self.assertEqual((j["pings"], j["hits"], j["usd"]), (2, 2, round(2 * each, 4)))
        self.assertLess(j["usd"], 0.1)
        self.assertEqual(ctxtree.warm_ledger_lines(j)[0], "Last 7 days: 2 pings in 1 session, $%.2f at list price." % (2 * each))
        # a miss is priced from its tokens too; a model with no prices, or a row short of a count, by its usd
        now, w = 1_800_000_000, 100000
        row = lambda sid, read, usd, model="claude-opus-5-5": {"t": now, "session": sid, "read": read, "write": w - read,
                                                               "input": 3, "output": 5, "window": w, "usd": usd, "model": model}
        short = dict(row("c", 0, 0.7), input=None)
        self.write_journal([row("a", 1000, 161.41), row("b", w, 0.3, "a-model-with-no-prices"), short])
        j = ctxtree.warm_ledger(7, now=now)
        miss = (3 * p[0] + 5 * p[1] + 1000 * p[2] + (w - 1000) * p[4]) / 1e6
        self.assertEqual((j["pings"], j["misses"], j["usd"], j["misses_usd"]),
                         (3, 2, round(miss + 0.3 + 0.7, 4), round(miss + 0.7, 4)))
        self.assertEqual([r["usd"] for r in j["missed"]], [round(miss, 4), 0.7])

    def test_warm_alone_shows_the_status_and_starts_nothing(self):
        now = time.time()
        self.mark(os.getppid(), now + 600)                                  # a keeper running, due in 10 minutes
        with open(ctxtree.keeper_mark("dead00"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"pid": os.getppid(), "wake": now - ctxtree.WARM_STALE - 60}, f)  # long past its wake: gone
        self.write_journal([{"t": now - 3600, "session": self.SID, "read": 82000, "window": 82003, "usd": 0.02},
                            {"t": now - 1800, "session": "other1", "read": 0, "window": 50000, "usd": 0.6},
                            {"t": now - 1700, "session": "other1", "stopped": "lapsed: the ping read 0k of 50k from the cache"}])
        out = io.StringIO()
        with self.mock.patch.object(ctxtree, "detach") as started, \
                self.mock.patch.object(ctxtree, "the_session") as resolved, \
                self.mock.patch.object(ctxtree, "find_session", side_effect=lambda s: self.path if s == self.SID else None), \
                contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["warm"]), 0)
        self.assertEqual((started.call_count, resolved.call_count), (0, 0))     # no session looked for, no keeper
        self.assertFalse(os.path.exists(os.path.join(ctxtree.warm_dir(), self.SID + ".json")))
        self.assertEqual(self.calls(), [])
        said = out.getvalue().splitlines()
        self.assertEqual(said[0], "Each session is kept warm for 2 hours after each turn, from the default. Change it "
                                  "with: %s warm --auto <hours|off>" % ctxtree.YOU)
        self.assertEqual(said[2:4], ["Keepers running now: 1", "  %s  %s  kept until %s, next wakes %s (in 10m)" % (
            self.SID[:8], ctxtree.short(self.folder), ctxtree.stamp(self.base + 2 * 3600), ctxtree.stamp(now + 600))])
        self.assertIn("Last 7 days: 2 pings in 2 sessions, $0.62 at list price.", said)
        self.assertIn("  Keep-warm breaks even at about 1 miss in 20 pings: a miss writes the whole window again.", said)
        self.assertIn("  Keepers stopped: lapsed 1.", said)
        os.environ["CTXTREE_WARM"] = "3"
        out = io.StringIO()
        with self.mock.patch.object(ctxtree, "detach") as started, contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["warm", "--json"]), 0)
        s = json.loads(out.getvalue())
        self.assertEqual((s["auto"]["hours"], s["auto"]["from"], started.call_count), (3.0, "CTXTREE_WARM", 0))
        self.assertEqual([(k["session"], k["pid"]) for k in s["keepers"]], [(self.SID, os.getppid())])
        self.assertEqual((s["journal"]["pings"], s["journal"]["misses"]), (2, 1))

    def test_warm_with_a_session_shows_its_status_and_starts_nothing(self):
        now = time.time()
        self.write_journal([{"t": now - 3600, "session": self.SID, "read": 82000, "window": 82003, "usd": 0.02},
                            {"t": now - 1800, "session": "other1", "read": 0, "window": 50000, "usd": 0.6}])
        out = io.StringIO()
        with self.mock.patch.object(ctxtree, "detach") as started, contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["warm", self.path]), 0)
            self.mark(os.getppid(), now + 600)
            with self.mock.patch.object(ctxtree, "find_session", return_value=self.path):
                self.assertEqual(ctxtree.main(["warm", self.path, "--json"]), 0)
        self.assertEqual(started.call_count, 0)
        self.assertFalse(os.path.exists(os.path.join(ctxtree.warm_dir(), self.SID + ".json")))
        said, js = out.getvalue().split("\n{", 1)
        said = said.splitlines()
        self.assertEqual(said[0], "%s in %s: no keeper runs for it now." % (self.SID[:8], ctxtree.short(self.folder)))
        self.assertIn("It is kept warm for 2 hours after each turn, as each session is (%s warm --auto)." % ctxtree.YOU, said)
        self.assertIn("Its cache is warm for 50 more minutes.", said)
        self.assertIn("In the journal: 1 ping in 1 session, $0.02 at list price.", said)  # its own pings only
        s = json.loads("{" + js)
        self.assertEqual((s["keeper"]["pid"], s["keeper"]["until"], s["hours"], s["from"], s["never"]),
                         (os.getppid(), self.base + 2 * 3600, 2.0, "default", None))

    def test_warm_hours_alone_still_keeps_this_session_warm(self):
        out = io.StringIO()
        with self.mock.patch.object(ctxtree, "detach") as started, \
                self.mock.patch.object(ctxtree, "the_session", return_value=self.path) as resolved, \
                contextlib.redirect_stdout(out):
            self.assertEqual(ctxtree.main(["warm", "--hours", "1"]), 0)
        resolved.assert_called_once_with(None, False)                       # this session, as the README says
        self.assertEqual(started.call_count, 1)
        self.assertIn("Keeping 5e55a0a1 warm until", out.getvalue())
        self.assertEqual(ctxtree.warm_own(self.SID), 1.0)

    def test_a_real_keeper_runs_detached_and_leaves_when_there_is_nothing_to_keep(self):
        self.rows = []
        self.reply(0, entrypoint="sdk-cli")
        p = ctxtree.keeper_start(self.path, self.SID)
        self.assertEqual(p.wait(timeout=60), 0)
        self.assertEqual(self.journal()[-1], dict(self.journal()[-1], session=self.SID, stopped="not an interactive session"))
        self.assertEqual(self.calls(), [])
