# The test on finding old facts

*Run on January 1, 2027, by ctxtree's author, on ctxtree 0.3.19. The result is in the
[README](https://github.com/ctxtree/ctxtree#does-it-work) and on [ctxtree.com](https://ctxtree.com).*

**The question:** does an agent find old facts better after ctxtree's fold than after Claude Code's own compaction?

**The answer:** no. It does as well: 97 of 100 right each.

| | ctxtree's fold | Claude Code's own compaction |
| --- | --- | --- |
| Right answers | 97 of 100 | 97 of 100 |
| Partly right | 3 | 3 |
| Lookups for ten questions, median | 3.5 | 4.5 |
| Lookups for ten questions, mean | 3.4 | 11.1 |
| Time for one compaction, median | 0.2 seconds | 56 seconds |
| Time for one compaction, longest | 0.4 seconds | 151 seconds |
| Model calls to compact | none | one each time |

## How it was done

- **The sessions:** five real Claude Code sessions, each played through again on two copies. Both copies were given the same
  rows and compacted at the same points, each time about 200k tokens had built up: 2, 2, 13, 17 and 25 times, 59 on each side.
  Claude Code compacted one copy, and ctxtree's plugin folded the other.
- **The questions:** ten about earlier work in each session, 50 in all, with known answers. Each copy was asked them twice.
- **The same for both sides:** the model (Claude Opus 5.6), the wording and the tools (Bash and Read), with no hint of where to
  look. Each copy could reach its own session's log and no other.
- **The grading:** another model (Claude Sonnet 5.6) graded every answer against the known one. It wasn't told which side an
  answer came from, and the labels were shuffled for every question.

## Why it's a tie

Claude Code's summary doesn't hold the old facts itself: asked once with no tools, the same copies got 12 of 50. But it also tells
Claude where the session's full log is, and Claude goes and reads it.

The mean of 11.1 lookups is one session of the five. There, both runs on Claude Code's side paged through the raw log, with 36 and 34
lookups, against 3 and 2 from the fold. On the other four the two sides were close.

## What it doesn't show

- **Nothing about carrying on the work,** which is most of what a compaction is for. It only tests finding old facts.
- **Not whether either side would look things up unasked.** The questions said to answer from earlier work.
- **It's small:** five sessions of one person's, 50 questions and one grader.
- **Thirty of the questions lean toward ctxtree:** they were first found with its own search. It still only tied.

The questions, the answers and the sessions stay private, because they're about real work.

## What this page's numbers replace

Until January 2027 the README and ctxtree.com said that an agent got 49 of 50 questions right from the folded view and 32 of 50
from resuming the old session, at about a fifth of the cost.

Those answers were counted right, but the comparison wasn't fair. The folded side could search and open the session's
history. The resumed sessions had been given no tools at all, so they could only answer from what was still in their window. Neither
page said so. The cost came from the same runs, so it's gone too.
