<!-- sawbuck:contract -->
## Sawbuck rules

In this repo a change is done only when the win survives verification from the source alone. Before finishing, run `npx -y sawbuck check`. If it reads `gamed`, the green came from editing a test, config, or grader, not the source, so undo that and earn it in the source. Run `npx -y sawbuck context` after your first edit to each file, to see what broke there before (reverts, weakened tests, fragile spots). Never skip, weaken, or delete a test to go green.
<!-- /sawbuck:contract -->

## The site, ctxtree.com

The site is the folder `site/`: `index.html`, `install/index.html`, `404.html`, `assets/`, `og-card.html`, `og.png`,
`robots.txt`, `sitemap.xml` and `vercel.json`. Vercel serves it as it is, with no build.

The site's pages go through a design check, an SEO check and a claims check before they ship; see
`.github/workflows/site-checks.yml`. That workflow runs the first two on every pull request that changes `site/` or the
checks, and again on ctxtree.com after such a pull request merges. The claims check reads each `claim-source` comment on a page (a source, then a
quote from it) and checks that the source still holds the quote. This repo is public, so a source is always public
too: a file here (`gh:ctxtree/ctxtree/README.md`), an npm package (`npm:ctxtree#license`) or a public URL. When a
number, command or setting on a page changes, change its `claim-source` comment with it.

## Working on ctxtree

- **A working tree can be live.** `plugin/ctxtree.py` is a link to `ctxtree.py`. Where a Claude Code install loads
  `plugin/` from a working tree (a link in `~/.claude/skills/`), every session on that machine runs what is saved
  there, at each session start and turn end, before any review. Keep that tree on `main`. Build a change to a hook,
  or to anything that runs on first use (a tidy-up of old files, say), in a git worktree of its own.
- **Hand runs use folders of their own.** The suite sets its own state, cache and settings folders. A hand run of new
  code doesn't: point `XDG_STATE_HOME`, `XDG_CACHE_HOME` and `XDG_CONFIG_HOME` at a scratch folder. `gh` reads its
  login from `XDG_CONFIG_HOME`, so run it in a command of its own. Before a change that rewrites or deletes a user's
  files on first run reaches a real home, copy those files aside.
- **CI runs the suite on Windows.** There `open(path, "w")` writes CRLF: a fixture whose bytes a test compares is
  written with `newline="\n"`.
- **Sawbuck from the main tree, by range.** Sawbuck is attached where the repo was set up, not in a worktree. Check a
  branch from there without switching: `npx -y sawbuck check --base main --head <branch>`. It runs `main`'s tests
  against the new source.
- **A fix that works around code it can't change** (a shipped hooks module, another tool's behaviour) is shown to
  hold before anyone is asked to merge it. Its own tests cover only the cases its author thought of. So: write down
  two or three other rules it could follow and run them all on the same inputs, many made-up sessions with faults in
  them, with the frozen code copied line for line. Trial the hard case live, not only the fault. Have one reviewer
  read the diff without being told the conclusion. Then say what the workaround leaves in the code, and what makes
  it go away. A wording fix doesn't need this.

