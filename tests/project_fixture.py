"""A made-up project's long session, public, for testing what recall's search reaches. Twenty facts of the kinds people ask
about later (what failed and why, a number from a command's output, a decision and its reason, a file or a name),
each beside a look-alike decoy with other values, in about 3,000 turns and tool calls of routine work that use the
same common words. The questions ask in other words, keeping only the names and numbers people really use.

  python3 tests/project_fixture.py     which questions the search reaches, and which it misses

The test suite holds the search to what it reaches here today (test_ctxtree.ProjectFixture): a change to how it
ranks that reaches fewer fails it; one that reaches more raises the bar."""
import json, os, random, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ctxtree  # noqa: E402

# (the fact, its look-alike, the question, its answer)
FACTS = [
    ("The 1.4.0 publish failed: npm answered E401 because the automation token had expired. I rotated it in the "
     "registry settings and the rerun went through.",
     "The 1.3.0 publish failed: the lockfile had drifted from package.json, so npm ci refused. Regenerated the lockfile "
     "and it passed.",
     "Why did publishing version 1.4.0 fail the first time?", "the npm automation token had expired (E401)"),
    ("migration 0042_add_invoice_index finished in 11m 04s on staging. That's too slow for a deploy window, so the "
     "index build moves to 0043, run concurrently.",
     "migration 0041_add_due_date finished in 1m 52s on staging.",
     "How long did the invoice index migration take on staging?", "11 minutes 4 seconds"),
    ("Going with Redis Streams for the job queue rather than SQS: SQS's visibility timeout kept redelivering long "
     "renders while they were still running.",
     "Keeping Postgres LISTEN/NOTIFY for cache invalidation; it's only a few events a minute.",
     "What did we choose over SQS for background jobs, and what was wrong with SQS?",
     "Redis Streams; SQS's visibility timeout redelivered long renders still running"),
    ("The flaky one is tests/test_billing_webhooks.py::test_retry_backoff: it sleeps on the wall clock, so a loaded CI "
     "runner pushes it past its 2-second budget. Switched it to a fake clock.",
     "tests/test_billing_export.py::test_csv_header was failing because of a column rename, not flakiness.",
     "Which webhook test kept failing now and then, and what was the cause?",
     "test_retry_backoff; it slept on the wall clock and slow runners pushed it past 2 seconds"),
    ("Lighthouse on the landing page: Performance 62. The hero image is 2.8 MB; converting it to AVIF brings it to 91.",
     "Lighthouse on /pricing: Performance 88.",
     "What Lighthouse performance score did the landing page get before the hero image was converted?", "62"),
    ("Noted: pnpm, not yarn, in this repo from now on.",
     "The docs site still builds with yarn 1 for now; it's a separate repo.",
     "What did I say about yarn in this repo?", "use pnpm instead of yarn"),
    ("Staging now deploys to eu-west-3 (Paris), after the capacity errors in eu-central-1.",
     "Production stays in us-east-1.",
     "Which region did staging move to after the capacity errors?", "eu-west-3 (Paris)"),
    ("The api image is 1.21 GB. A multi-stage build brings it to 184 MB.",
     "The worker image is 412 MB and fine as it is.",
     "How big was the api Docker image before the multi-stage build?", "1.21 GB"),
    ("Pinned sharp to 0.32.6: 0.33.0 dropped the prebuilt binary for linux-arm64 musl, which broke the Alpine build.",
     "Pinned eslint to 8.57 until the flat config migration.",
     "Why is sharp held back on an older release?",
     "0.33.0 dropped the linux-arm64 musl prebuilt binary and broke the Alpine build"),
    ("The public API's rate limit is 120 requests a minute per key, with a burst of 40: agreed after the scraper "
     "incident.",
     "The admin API has no rate limit; it sits behind the VPN.",
     "What per-key rate limit did we settle on for the public API?", "120 a minute, burst 40"),
    ("git bisect: first bad commit is 7f3a9c2 (refactor: inline currency formatting). It rounds each line instead of "
     "the total.",
     "a1b2c3d fixed the timezone bug in the export.",
     "Which commit brought in the rounding bug in invoice totals?", "7f3a9c2"),
    ("New pods failed to connect: Postgres max_connections is 100, and the pool opened 25 per pod across 5 pods. "
     "PgBouncer in transaction mode now.",
     "Redis maxclients is 10000, nowhere near the limit.",
     "Why were new pods failing to connect to the database?",
     "the pool opened 25 connections per pod across 5 pods, past max_connections of 100"),
    ("The CSP blocked the Stripe iframe until frame-src included https://js.stripe.com; added it.",
     "img-src needed the CDN's domain for the product photos.",
     "What did the content security policy need for the payment iframe?", "frame-src https://js.stripe.com"),
    ("Sentry was sampling at 1.0 and the quota ran out on the 9th; tracesSampleRate is 0.2 now.",
     "LogRocket records 10% of sessions.",
     "What did we lower Sentry's trace sampling to after the quota ran out?", "0.2"),
    ("The new_checkout flag is on for 10% of EU users only; the full rollout waits on the tax review.",
     "The dark_mode flag is at 100%.",
     "What share of users get the new checkout flag, and what holds up the rest?", "10% of EU users; the tax review"),
    ("The nightly backup runs at 02:30 UTC and keeps 14 dailies and 8 weeklies.",
     "Application logs are kept for 30 days.",
     "How many weekly backups do we keep?", "8"),
    ("Next 15 broke the middleware: cookies() is async now, so auth.ts awaits it.",
     "The Next 14.2 upgrade changed nothing for us.",
     "What broke in the middleware with the Next 15 upgrade?", "cookies() became async"),
    ("The memory leak was the Intl.NumberFormat cache keyed by locale and currency, never cleared: the heap grew 40 MB "
     "an hour.",
     "The CPU spike was the PDF renderer, not a leak.",
     "What was leaking memory, and how fast did the heap grow?", "an Intl.NumberFormat cache never cleared; 40 MB an hour"),
    ("CI went from 14 minutes to 6 after caching the Playwright browsers and sharding e2e four ways.",
     "The lint job takes 40 seconds.",
     "How much faster did CI get after the Playwright change?", "from 14 minutes to 6"),
    ("No GraphQL: the three clients all want the same four resources, and REST with ETags covers the caching.",
     "tRPC came up for the admin panel only.",
     "Why did we decide against GraphQL?", "three clients want the same four resources; REST with ETags covers it"),
]

ASKS = ["run the tests", "check the lint", "look at the logs", "continue", "go on", "fix that", "what's failing?",
        "deploy to staging", "check the migration status", "rebuild the image", "update the deps", "commit it",
        "open a PR", "check CI", "publish a beta", "look at the flag config", "check the backup job", "profile it"]
SAYS = ["Running the suite.", "All green.", "Looking at the handler.", "One test fails; reading it.", "Fixed and rerun.",
        "The deploy finished.", "The migration check passed.", "The image built.", "CI is still running.",
        "Committed.", "The PR is open.", "Nothing new in the logs.", "The flag config is unchanged.",
        "The backup job ran.", "Publishing the beta.", "Reading the error."]
FILES = ["src/api/handlers.ts", "src/billing/invoice.ts", "src/queue/worker.ts", "tests/test_api.py", "Dockerfile",
         "package.json", "src/auth/session.ts", "infra/staging.tf", "src/flags.ts", "scripts/backup.sh"]
WORDS = ("const value return import function export test error request response invoice billing queue job deploy "
         "staging image commit publish migration flag backup rate limit token cache build version config handler "
         "client server user session check run fail pass log metric region pod database connection").split()


def rows(seed=7):
    """The session's log entries, in Claude Code's shape: routine work, with each fact and each decoy in a turn of
    its own. Returns (entries, the turn number of each fact)."""
    rng = random.Random(seed)
    out, at, turn, m = [], {}, 0, 0
    # the names the questions ask by come up in routine work too, as in a real session: Sentry, sharp, staging, 1.4.0
    echoes = sorted({t for _, _, q, _ in FACTS for t in ctxtree.recall_terms(q)})

    def stamp():
        return "2026-11-%02dT%02d:%02d:00.000Z" % (10 + m // 1440, (m // 60) % 24, m % 60)

    def person(text):
        nonlocal turn, m
        turn, m = turn + 1, m + 2
        out.append({"type": "user", "timestamp": stamp(), "origin": {"kind": "human"}, "promptSource": "typed",
                    "message": {"role": "user", "content": text}})

    def agent(mid, content):
        out.append({"type": "assistant", "timestamp": stamp(), "message": {"id": mid, "role": "assistant",
                                                                         "content": content}})

    def routine():
        person(rng.choice(ASKS))
        mid = "m%d" % turn
        agent(mid, [{"type": "text", "text": rng.choice(SAYS)}])
        for k in range(rng.randint(2, 5)):
            uid = "u%d_%d" % (turn, k)
            if rng.random() < 0.5:
                name, args = "Bash", {"command": rng.choice(["npm test", "pytest -q", "npm run lint", "git status",
                                                             "docker build .", "make deploy-staging"])}
                body = "%d passed, %d skipped in %.1fs\n" % (rng.randint(50, 400), rng.randint(0, 9), rng.random() * 20)
            else:
                name, args = "Read", {"file_path": "/work/app/" + rng.choice(FILES)}
                body = ""
            words = [rng.choice(WORDS) for _ in range(rng.randint(40, 120))] + (rng.sample(echoes, rng.randint(0, 2)) if rng.random() < 0.5 else [])
            rng.shuffle(words)
            body += " ".join(words)
            agent(mid, [{"type": "tool_use", "id": uid, "name": name, "input": args}])
            out.append({"type": "user", "timestamp": stamp(), "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": uid, "content": body}]}})

    def said(text, i):
        person(rng.choice(["what did you find?", "and?", "go on", "check that"]))
        agent("f%d" % turn, [{"type": "text", "text": text}])
        if i is not None:
            at[i] = turn

    plan = []
    for i in range(len(FACTS)):
        plan += [("fact", i), ("decoy", i)]
    rng.shuffle(plan)
    for kind, i in plan:
        for _ in range(rng.randint(25, 40)):
            routine()
        said(FACTS[i][0] if kind == "fact" else FACTS[i][1], i if kind == "fact" else None)
    for _ in range(30):
        routine()
    return out, at


def session(path, seed=7):
    """The made-up session written to `path`: (the Session, the turn number of each fact)"""
    entries, at = rows(seed)
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(e) + "\n" for e in entries))
    return ctxtree.Session(path), at


def reach(s, at):
    """For each question: (did the search reach its fact's turn, the turns its excerpts came from)"""
    nodes = ctxtree.recall_nodes(s.turns)
    out = []
    for i, (_, _, q, _) in enumerate(FACTS):
        blocks, _ = ctxtree.recall_from(nodes, q)
        turns = [int(m.group(1)) for m in (re.match(r"\[t(\d+)", b) for b in blocks) if m]
        out.append((at[i] in turns, turns))
    return out


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        s, at = session(os.path.join(d, "fixture.jsonl"))
        got = reach(s, at)
    print("%d turns, %d nodes" % (len(s.turns), len(ctxtree.recall_nodes(s.turns))))
    for (hit, _), (_, _, q, _) in zip(got, FACTS):
        print("%s  %s" % ("reached" if hit else "MISSED ", q))
    print("the search reached %d of %d" % (sum(h for h, _ in got), len(got)))
