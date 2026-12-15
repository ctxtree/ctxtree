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

