# utakata: design

## Problem

When agents write a large share of a codebase, a natural question is whether that code lasts. A line that is rewritten a week after it lands was either a draft, a mistake, or code nobody could build on. If agent-written lines are rewritten much sooner than person-written lines in the same repository, that is a cost the "lines written" numbers do not show. If they last as long, that is worth knowing too.

The name is from the opening of the Hojoki (1212): the bubbles (utakata, うたかた) that form on still water and vanish, never staying long. The question is how long agent code stays.

Three things already exist, and none answers this:

- **git-of-theseus** (Erik Bernhardsson, 2016, `github.com/erikbern/git-of-theseus`, post "The half-life of code & the ship of Theseus") plots the share of a commit's lines still present after x years, aggregated over all commits, with Kaplan-Meier. It does not split lines by who or what wrote them.
- **GitClear's churn reports** (from "Coding on Copilot", 2024) define churn as "the percentage of lines that are reverted or updated less than two weeks after being authored" and compare years (2020 to 2023 against a 2024 projection). They do not attribute individual lines to an agent or a person; the AI effect is read from the change over time.
- **Code Lifespan Survival Analysis** (Gurov, arXiv 2606.04993, 2026) models when TypeScript lines are deleted across 120 repositories with Cox models. It finds repository identity is the largest predictor of a line's life and does not look at authorship by agents.

`unread` (in this lab) asks whether anyone read agent-written code; `thalaiyatti` asks whether reviews of it were fast enough to be reading. utakata asks how long that code lives once it lands, against person-written code from the same repository and the same window, using the same rules for telling the two apart.

## Who it is for

- Teams deciding how far to lean on agents, who want a number from their own history rather than an industry average.
- Researchers on developer cognition (Akash's thread: when AI writes most of the code, understanding gaps compound). A churn number per line is the missing measurement next to unread's "nobody read it" and thalaiyatti's "nobody had time to".
- Akash, for a talk: one command on a public repository's history that prints two survival curves and a half-life for each.

## How it works

1. **Walk the main line.** utakata walks the first-parent history from the oldest commit to `HEAD`. The first-parent line is what was on the main branch, in order, so a line's birth is when it landed there and its death is when the main branch stopped having it.
2. **Replay every change.** For each commit it keeps, for every tracked file, the list of lines in order, each with its origin commit and landing time. Each changed file is diffed from its old blob to its new blob (`git diff -U0`, whitespace ignored by default), and each hunk removes the old lines (they die, killed by that commit) and inserts the new ones (they are born). Renames are followed (`-M`), so a renamed file keeps its lines.
3. **Attribute births.** A line added by an ordinary commit is that commit's. A line added by a merge commit came from the merged branch, so `git blame` at the merge names the commit that wrote it. That commit's author, `Co-authored-by` trailers and message decide agent or person, with the identity rules shared with `unread` and `thalaiyatti` ("Devin AI" is an agent, "Devin Smith" is a person).
4. **Survival.** Every counted line becomes one record: origin commit, class (agent or person), age at death, or age at `HEAD` if it is still there (right-censored). Kaplan-Meier gives a survival curve per class; the half-life is the median survival time, "not reached" when more than half are still alive at the end of the follow-up.
5. **Uncertainty.** Lines from one commit live and die together, so they are not independent. Confidence intervals come from a bootstrap that resamples whole origin commits.
6. **Fair comparison.** By default only lines that landed after the first agent line (in the paths being measured) are compared, so person lines from years before agents arrived do not set the baseline. That window still runs to `HEAD` for both classes, so the report prints each class's median landing date and warns when they are more than 180 days apart: one early agent commit would otherwise let the person baseline span years. `--since` narrows it, and `--same-files` keeps only files where both classes had lines born, because some files are rewritten constantly whoever writes them.
7. **The gap.** The difference in the share still there (agent minus person) gets its own bootstrap interval, each class resampled on its own commits. Two separate 95% intervals that overlap do not show there is no difference, so the report never reasons from overlap; its one-sentence verdict comes from the interval of the difference at the latest day both curves reach (90 days, else 14).

## Approaches considered

**A. Replay first-parent diffs (chosen).** One pass over history, an exact death commit for every line, and the killer's identity, which gives a second result for free: who rewrites agent code. Merges cost one blame per changed file. Moves between files count as a death and a birth (see limits).

**B. `git blame` at sampled snapshots, like git-of-theseus.** Simple and follows copies and moves with `-C`, but deaths are only known to the nearest snapshot, the killer is unknown, and blaming every changed file at every snapshot is slow on large repositories. Kept in mind as a check: on the demo, the two should agree to within a snapshot.

**C. Line content matching across all of history.** Track a line by its text and call it alive while the same text exists anywhere. Survives moves, but a common line ("return None", "}") would never die, and two identical lines cannot be told apart.

## Decisions

| Decision | Choice | Why |
| --- | --- | --- |
| Clock | Committer time of first-parent commits; birth is landing time | Age should be time on the main line. Author dates on rebased or squashed commits can be weeks older than the landing. Negative ages (clock skew) are clamped to zero and counted in the report. |
| End of follow-up | `HEAD`'s committer time, not the wall clock | The same repository at the same `HEAD` gives the same numbers on any day. |
| Whitespace | Ignored by default (`git diff -w`); `--count-whitespace` to count it | Re-indenting a block is not rewriting it. A formatter that changes line breaks still counts (known false alarm). |
| Which lines count | Non-blank lines in files that are not lockfiles, generated or vendored (rules from `thalaiyatti`), not symlinks or submodules, and not binary | A lockfile regenerated daily would dominate both curves. |
| A file that can no longer be read (turned binary, over the size cap, a symlink) | Its lines are censored at that commit, not killed | We stopped seeing them; we did not see them die. |
| Merge commits | Births via `git blame -w` at the merge; the killer is the class of the merged branch's commits (agent, person or mixed) | The merge commit's author merged the work; they did not write it. |
| Statistic | Kaplan-Meier median, plus survival at 14, 30, 90 and 365 days | Right-censoring is the whole problem: agent lines are newer, so a raw "share deleted" would make them look longer-lived. 14 days lets a reader set the number beside GitClear's, with their definition printed alongside. |
| Uncertainty | Bootstrap over origin commits (200 resamples by default, fixed seed) | A 2,000-line agent commit deleted in one go is one event, not 2,000. |
| The headline sentence | The bootstrap interval of agent minus person at 90 days (14 if the follow-up is shorter) | Comparing two intervals for overlap is a far stricter test than it looks, and a first version of the report said "does not separate them" on overlap alone (found in review). |
| Baseline window | From the first agent line's landing, unless `--since` is given | Comparing 2026 agent lines with 2019 person lines would measure the repository's age. |
| Runtime dependencies | None; git and the Python standard library | Runs anywhere Python and git do, and has no supply chain. |

## Sharp edges

- **utakata runs git on repositories it did not make.** Read-only commands do not run hooks, but a repository's own config can still make git start a program:
  - a `textconv` filter or external diff on diff and blame: every diff runs with `--no-ext-diff --no-textconv`, blame with `--no-textconv`;
  - `core.fsmonitor`: forced off;
  - a partial clone's lazy fetch of a missing object, which runs the repository's `core.sshCommand` or an `ext::` URL: `GIT_NO_LAZY_FETCH=1` and `protocol.allow=never`. Found in review: before this, a promisor config with one blob deleted ran a planted command;
  - a bare repository hidden inside a cloned working tree, whose config git would use if `--repo` pointed into it: `safe.bareRepository=explicit`, so bare repositories are refused;
  - `blame.ignoreRevsFile`, which shifts who wrote a line: cleared with an empty `--ignore-revs-file`.

  The system and global git config are not read (`GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL` set to an empty file), and git gets only `PATH`, `HOME` and the temporary-folder variables from the caller's environment, so a token in CI cannot reach anything git starts. Each of these has a test that writes a marker file or checks the environment.
- **Paths, names and messages are text from strangers.** Anything that reaches a terminal goes through `safety.clean()`, which replaces control characters and escape sequences.
- **Huge files and lines.** Blobs over 2 MiB are not read; their lines are censored. Each commit's patches come from one git call with `core.bigFileThreshold` set to the same cap, so git calls an oversized file binary instead of diffing it (found in review: a 170 MB file was diffed and held in memory before this). A commit's patch output is still held whole, so a commit that changes many files just under the cap uses memory in proportion.
- **A demo is not a finding.** `utakata demo` builds an invented repository designed to show two different curves. The README says so, and the report on it says so.
- **A number is not a verdict.** Faster rewriting can mean prototypes, generated tests or exploratory work as well as poor code. Every report prints the definitions and the comparison window, and the README lists what the number cannot tell apart.

## Known false alarms (counted as dying, but the code was not rewritten)

- Code moved to another file (only renames are followed).
- A formatter that rewraps lines.
- A revert, then a revert of the revert: the restored lines are new births.

## Known misses

- Agent work without attribution counts as a person's.
- A squash commit with an agent trailer marks every line in it as agent-written, including the person's.
- Lines rewritten on a branch that was never merged, or history rewritten by a force push, are invisible.
- Backdated or skewed committer clocks distort ages (negative ages are clamped and counted).
- A merge's lines are found by diffing the main line before and after the merge. When a file repeats a line ("return x", "}"), that diff can line up differently from blame's own per-commit diffs, and the repeated line is credited to another commit, possibly of the other class. Fuzzing 300 random histories with merges found this in 23, each for one or two lines.

Each of these has a test, named in the README.
