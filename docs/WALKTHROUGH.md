# utakata: walkthrough

> A survival analysis of a git history: how long agent-written lines last on the main line before they are rewritten or deleted, against person-written lines from the same window.

## 1. Why this exists

"Agents wrote 40% of our code" counts lines when they land. Nobody counts how long they stay. A line rewritten a week after it lands was a draft, a mistake or something nobody could build on; a line that is still there a year later is load-bearing. If agent lines die much sooner, the "lines written" number overstates what agents contribute and hides a cost: someone had to rewrite them.

Three things come close and none answers it:

- **git-of-theseus** (Erik Bernhardsson, 2016) draws Kaplan-Meier curves of the share of a commit's lines still present after x years, but never splits lines by who or what wrote them.
- **GitClear's churn reports** (from "Coding on Copilot", 2024) count lines "reverted or updated less than two weeks after being authored" and compare years, reading the AI effect from the change over time. They do not attribute a line to an agent or a person.
- **Code Lifespan Survival Analysis** (Gurov, arXiv 2606.04993, 2026) models TypeScript line deletion with Cox models and finds the repository is the strongest predictor. It does not look at agent authorship.

utakata does the per-line version: every line, the commit that landed it, whether that commit was an agent's, and the commit that removed it. It is the third tool in Akash's developer cognition set: `unread` (agent code nobody read), `thalaiyatti` (reviews too fast to be reading), and utakata (agent code that does not last).

The name is from the opening of the Hojoki (1212): utakata are the bubbles on still water that form and vanish, never staying long.

## 2. Try it in two minutes

```sh
git clone -b build/utakata https://github.com/iamakash-06/studio-lab && cd studio-lab/projects/utakata
uv sync
uv run utakata demo /tmp/chai
uv run utakata measure --repo /tmp/chai
uv run utakata measure --repo /tmp/chai --format html > chai.html
```

The demo is an invented tea stall's order system (made-up people, code and dates, built so the curves differ). You should see agent lines with a half-life of 40 days, person lines not halfway gone after 128 days, and the verdict "At 90 days, fewer agent lines than person lines are still there (95% interval for agent minus person: -72 to -19 points)". On a real repository, add `--include '*.py'` to measure code only.

What the real runs found (`docs/RUNS.md`, 26 December 2026, aider, fastmcp and the MCP python-sdk): in most windows the gap at 90 days includes zero, so agent and person lines last about as long over the first three months. The half-lives look far apart (fastmcp 231 against 500 days) but rest on few long-followed agent lines, and agent lines landed months later than person lines. Two windows do separate: fastmcp's Python lines landed since June 2026, where 16 points fewer agent lines were still there at 90 days (-28 to -2) and agents removed 86% of their own dead lines; and aider's Python files that both wrote in, where 6 points more agent lines were still there (+2 to +10).

## 3. Architecture

```mermaid
flowchart LR
  CLI[cli.py] --> G[git.py<br/>hardened runner]
  CLI --> R[replay.py<br/>line lists per file]
  R --> G
  R --> X[exclude.py<br/>what counts]
  CLI --> A[analysis.py<br/>classes, window, groups]
  A --> T[attribution.py<br/>agent or person]
  A --> S[survival.py<br/>Kaplan-Meier, bootstrap]
  CLI --> P[report.py<br/>text, JSON, Markdown, HTML]
  P --> C[safety.py<br/>clean]
  G -->|argument lists only| GIT[(git)]
```

- **git.py** is the only module that runs git. It hardens every call (no system or global config, no fsmonitor, no external diff or textconv, no lazy fetch, no bare repositories, a minimal environment) and parses git's output: raw diffs, patches, blame and commit objects through one long-lived `cat-file --batch`.
- **replay.py** walks the first-parent history and keeps, for every tracked file, the list of its lines with their origin commit and landing time. It turns history into `Record`s: one per counted line, with its birth, its death or censoring, and its killer.
- **exclude.py** decides what counts: no lockfiles, generated or vendored paths (rules copied from `thalaiyatti`), no symlinks or submodules, no blank lines.
- **attribution.py** is copied from `unread`: a commit is an agent's when its author or a `Co-authored-by` trailer is a known agent identity, or it has a "Generated with" line.
- **analysis.py** classifies each record, sets the comparison window, applies the path filters and builds one `Group` per class, plus the bootstrap interval for the gap.
- **survival.py** is pure statistics: Kaplan-Meier from counts, the median, lines at risk, and two bootstraps that resample whole commits.
- **report.py** renders the same `Analysis` four ways, and owns the verdict and the landing-date warning.

## 4. Data flow

```mermaid
sequenceDiagram
  participant C as cli measure
  participant G as git
  participant R as replay
  participant A as analysis
  participant S as survival
  C->>G: resolve HEAD, refuse shallow clones
  C->>R: replay(HEAD)
  loop each first-parent commit, oldest first
    R->>G: diff-tree --raw -M (what changed)
    R->>G: diff-tree -p -U0 -w (all patches in one call)
    R->>R: apply hunks: removed lines die, added lines are born
    R->>G: blame at merges (who wrote the merged lines)
  end
  R-->>C: records (born, ended, died, killer)
  C->>A: analyse(records)
  A->>A: agent or person per origin commit, window, globs
  A->>S: Kaplan-Meier per class, bootstrap per class and for the gap
  A-->>C: Analysis
  C->>C: report as text, JSON, Markdown or HTML
```

The main path: for each main-line commit, git lists the changed files and their old and new blob ids. Files that were deleted kill their lines. Files that are added are read from the object store and every line is born. Modified and renamed files get their hunks from the commit's single patch call, paired by blob ids, and the hunks are applied in order: the old lines in a hunk die (replaced if the hunk adds lines, deleted if not) and the new lines are born. At a merge, the new lines' positions go to `git blame` so they belong to the commit on the merged branch that wrote them, while their landing time stays the merge's. At the end every surviving line is censored at `HEAD`'s time.

The failure paths: a file that turns binary, over 2 MiB, a symlink or an excluded path is censored (we stopped seeing its lines, we did not see them die). A shallow clone, a bare repository, a missing object or a missing `blame.ignoreRevsFile` stops the run with one plain error and exit code 2, never a traceback and never a fetch.

## 5. Code tour (reading order)

| # | File | Why it exists | What to notice |
|---|---|---|---|
| 1 | `src/utakata/git.py` | Every git call and every parser | `_SAFE` and `_env()`: the hardening list. `patches()` pairs hunks to files by blob ids, so paths never need parsing. `parse_blame()` only reads a header at the start of an entry. |
| 2 | `src/utakata/exclude.py` | What counts | The same path rules as `thalaiyatti`. |
| 3 | `src/utakata/replay.py` | History to records | `_patch()`: a hunk with `old_count` 0 inserts after line `old_start`, otherwise it replaces from `old_start`. `commit()` takes every old file out before applying anything. Adopted files (moved in from an excluded path, or text again after being binary) are tracked but never counted. |
| 4 | `src/utakata/attribution.py` | Agent or person | Unchanged from `unread`, so the three tools agree. |
| 5 | `src/utakata/survival.py` | The statistics | Times are binned to the hour. Ties: deaths before censoring. `difference()` resamples each class on its own commits and returns the interval of the gap. |
| 6 | `src/utakata/analysis.py` | The comparison | The default window starts at the first agent line in scope. A merge kills as its branch: agent, person or mixed. |
| 7 | `src/utakata/report.py` | Four formats | `verdict()` reasons only from the gap's interval. `apart()` warns when the classes' median landing dates are over 180 days apart. |
| 8 | `src/utakata/demo.py` | The invented repository | Fixed dates, so the demo's numbers are the same everywhere (a test checks). |
| 9 | `tests/test_replay.py` | The core oracle | The property test replays random edit histories and checks every line's origin against `git blame -w`. |
| 10 | `tests/test_hostile.py`, `tests/test_known_limits.py` | Strangers' repositories, and honesty | Each planted config writes a marker if git runs it. Each known false alarm and miss in the README has its test. |

## 6. Decisions

| Decision | Options considered | Chosen | Why it won | Trade-off accepted |
|---|---|---|---|---|
| How to follow lines | Replay first-parent diffs; blame at snapshots (git-of-theseus); match line text across history | Replay | Exact death commit and the killer's identity, in one pass | Code moved between files counts as a death |
| Clock | Author time; committer time; wall clock | Main-line committer time, ending at `HEAD` | Age should be time on the main line, and the same `HEAD` should give the same numbers any day | Skewed clocks are clamped and counted, not fixed |
| Statistic | Share deleted; share deleted within 14 days; Kaplan-Meier | Kaplan-Meier median plus fixed days | Agent lines are newer; ignoring censoring would make them look longer-lived | A median far out rests on few lines, so the report prints lines followed |
| Uncertainty | None; per-line bootstrap; per-commit bootstrap | Per commit | A big commit deleted in one go is one event | Wider intervals |
| Headline sentence | Overlap of two intervals; interval of the gap | Interval of the gap | Overlap is far too strict a test (the review caught the first version doing it) | The verdict is about one day (90, else 14), not the whole curve |
| Baseline window | Whole history; from the first agent line; matched months | From the first agent line in scope, with a landing-date warning | Simple, and the warning says when it is not enough | Long-running repositories still mix eras unless `--since` is used |
| Patches | One `git diff` per file; one patch call per commit | One call per commit, paired by blob ids | 26 s to 12 s on 1,000 commits | A commit's patch output is held in memory |
| Dependencies | numpy, lifelines; none | None | Nothing to audit, nothing to install but git and Python | Kaplan-Meier is written by hand, so it is property-tested against a brute-force version |

## 7. Considered and rejected

- **Cox models with covariates** (file, language, size), as in CLSA. More power, but a coefficient is hard to defend on stage and hard to check by hand. Kaplan-Meier per class, with filters, is something an audience can follow.
- **Copy detection (`-C`) everywhere.** It would stop moves counting as deaths, but at the cost of a much slower diff and false matches on boilerplate. Planned instead as a targeted check at death commits (PLAN 4.1).
- **Reading the agent share from commit counts.** One agent commit of 2,000 generated lines and one person commit of three lines are not comparable; lines are the unit.
- **Using the wall clock as the end of follow-up.** Results would change every day with no new commits.

## 8. Testing and security

`uv run pytest` runs 127 tests with 98% coverage; CI runs lint, format, type checks and the tests on Python 3.12 and 3.13, then builds the demo and measures it.

- **Property tests:** replay against `git blame -w` on random edit histories; Kaplan-Meier against a brute-force product-limit estimate; lines at risk against a direct count; the curve never rises and the median is where it crosses a half.
- **Integration tests:** real git repositories built in temporary folders, with fixed dates, merges, renames, binary files, symlinks and submodules.
- **Hostile inputs:** a symlink, control characters and newlines in paths, an oversized line, a planted textconv, external diff and fsmonitor, a partial clone whose lazy fetch would run a planted ssh command, a bare repository inside a clone, `blame.ignoreRevsFile`, a forged `parent` header, a caller's token in the environment.
- **Independent review** after the tests passed found ten issues. The high one: a partial clone (or a bare repository hidden inside a fresh clone) could make git fetch a missing object and run the repository's own `core.sshCommand`. Now refused three ways, each tested. Medium: oversized files were still diffed and held in memory (now git's big-file threshold stops the diff); the verdict reasoned from overlapping intervals (now from the gap's own interval); the docs said "same months" when the window only starts at the first agent line (now a landing-date warning). Low: blame read the repository's ignore-revs list; a stray `parent` header was read as a parent; the id check allowed a trailing newline; CI tested one Python version; a fuzz run found repeated lines at merges credited to another commit (documented and pinned). Not verified: that the pinned action SHAs match their tags.

## 9. Known limits and next steps

- Moves between files, formatter rewraps and reverts of reverts count as deaths (false alarms). Agent work without attribution, squash commits with an agent trailer, unmerged branches and skewed clocks are misses. Repeated lines at merges can be credited to another commit. Each has a test.
- A half-life far out on the curve rests on few lines; read "lines followed" beside it.
- The window starts at the first agent line and runs to `HEAD` for both classes. In the recorded runs agent lines are much newer than person lines, which the report flags.
- Memory grows with the lines alive at once and with one commit's patch output.
- Next: follow moves at death commits (4.1), per-directory curves (4.2), a job-summary example (4.3).

## 10. How to extend it

- **A new agent identity:** add it in `attribution.py` here and in `unread` and `thalaiyatti` together, with a test in `tests/test_attribution.py`.
- **A new report field:** compute it in `analysis.py` (on `Group` or `Analysis`), render it in each format in `report.py`, and add it to `tests/report.schema.json`.
- **Follow moves:** at a death in `replay._patch`, collect the dead lines' text, and after the commit look for the same lines born in another file in the same commit; link them instead of recording a death.

## 11. Explain it back

1. **Why can't you just compare the share of agent lines deleted against the share of person lines deleted?**
   <details><summary>Answer</summary>Agent lines are newer, so fewer of them have had time to die. Lines still alive are censored: Kaplan-Meier uses how long each was watched, so new lines count for exactly as long as they were seen.</details>
2. **Why resample commits rather than lines for the intervals?**
   <details><summary>Answer</summary>Lines from one commit are born together and often die together. Treating 2,000 lines deleted in one commit as 2,000 independent events would make the intervals far too narrow.</details>
3. **A merge brings in 50 lines. Who wrote them, and when were they born?**
   <details><summary>Answer</summary>Blame at the merge names the commit on the merged branch that wrote each line, which decides agent or person. Their birth is the merge's time, because that is when they landed on the main line.</details>
4. **What could a hostile repository do to utakata, and what stops it?**
   <details><summary>Answer</summary>Its config could name a textconv filter, an external diff, an fsmonitor hook, or a lazy fetch that runs its ssh command. Every call turns those off, refuses bare repositories and passes git almost none of the caller's environment. Its text is escaped before it reaches a terminal or the HTML page.</details>
5. **The report says agent lines have a half-life of 231 days and person lines 500. Can you say agent code is rewritten twice as fast?**
   <details><summary>Answer</summary>Not from that alone. Read the gap's interval (it may include zero), the lines followed at those ages (the tail can be thin), and the landing dates (if agent lines are much newer, the comparison also measures how the repository changed over time).</details>

## Glossary

- **Main line**: the first-parent history from `HEAD` back, what was on the main branch in order.
- **Landed**: reached the main line.
- **Censored**: still alive when we stopped watching (at `HEAD`, or when the file became unreadable).
- **Kaplan-Meier**: an estimate of the share still alive at each age that uses censored lines for as long as they were seen.
- **Half-life**: the Kaplan-Meier median.
- **Bootstrap**: re-running the estimate on resamples of the data to see how much it moves.
- **Points**: percentage points; a gap of -5 points means 5% fewer agent lines than person lines still there.
