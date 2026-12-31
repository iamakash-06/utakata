Last reviewed: 77604df

# utakata: plan

Started 25 December 2026 as round four idea 6, when Akash asked to keep building until his usage runs out. It extends his developer cognition thread: `unread` measures agent code nobody read, `thalaiyatti` measures reviews too fast to be reading, and utakata measures how long agent code lives once it lands.

Goal: on stage, run `utakata measure --repo aider` on a public repository's full history and show two survival curves, agent lines and person lines from the same window, each with a half-life and a confidence interval, then show who rewrote the agent lines that died.
Design: `docs/DESIGN.md`. Test: `uv run pytest`.

Rules for every task: write the failing test first, then `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run ty check src` must all pass. No runtime dependencies.

## Milestone 1: replay, attribution and survival

- [x] [core] 1.1 Project skeleton: `pyproject.toml` (uv, ruff, ty, pytest, hypothesis), `src/utakata/`, MIT licence, both CI workflows
- [x] [core] 1.2 Git runner (`git.py`): hardened environment and flags, first-parent walk with metadata, raw diff per commit, blob diff hunks, blob reads with a size cap, blame for merges
  Each commit's patches come from one `diff-tree -p` call, paired to raw entries by old and new blob id, which cut a 1,000-commit replay from about 26 s to 12 s.
- [x] [core] 1.3 Attribution (`attribution.py`): identity rules copied from `unread`, so the three tools agree
- [x] [core] 1.4 Exclusions (`exclude.py`): lockfiles, generated and vendored paths from `thalaiyatti`, plus symlinks, submodules, binary and oversized blobs
- [x] [core] 1.5 Replay (`replay.py`): per-file line lists, hunks applied, renames followed, merges attributed by blame, unreadable files censored; property test that replaying any sequence of edits leaves the tracked lines equal to the file at `HEAD`
  The property test compares every line's origin with `git blame -w` at HEAD. Merges are outside it: see the merge alignment miss.
- [x] [core] 1.6 Hostile input tests: a symlink, control characters in a path and an author, an oversized line, a planted textconv and external diff in the repository's config, a forged future commit date
  In this cloud workspace `git` on PATH is a wrapper that already strips repository programs, so the hardening test runs the real binary.
- [x] [core] 1.7 Survival (`survival.py`): Kaplan-Meier, median, survival at fixed days; property tests against a brute-force estimator
- [x] [core] 1.8 Report (`report.py`): text with an ASCII curve, the window, definitions and the clamped-clock count; `safety.clean()` on everything from the repository
- [x] [core] 1.9 Demo (`demo.py`): an invented repository with dated agent and person commits, including a merge
- [x] [core] 1.10 CLI: `utakata measure`, `utakata agents`, `utakata demo PATH`
- [x] [core] 1.11 README with a quickstart on the demo, and the known false alarms and misses, each with a test

## Milestone 2: a fair comparison

- [x] [core] 2.1 Bootstrap over origin commits for the median and survival at 14 and 90 days, seeded
- [x] [core] 2.2 Window: from the first agent line by default, `--since` and `--until` to override
  Review moved the default window's start to the first agent line in the paths being measured.
- [x] [core] 2.3 `--same-files`: only files where both classes had lines born in the window
- [x] [core] 2.4 Who killed it: deaths of each class split by the class of the commit that removed them, and replaced against deleted
- [x] [routine] 2.5 `--format json` with a schema test, and `--format markdown` for a job summary (after: 1.8)
  Built with 1.8 by the main builder.
- [x] [core] 2.6 `--format html`: one self-contained page with both curves as SVG, no scripts, no external requests
- [x] [core] 2.8 `--include` and `--exclude` globs, so a run can measure code only
- [x] [core] 2.9 Interval for the gap (agent minus person) and a warning when the two classes landed far apart
  Added after review: the first headline sentence reasoned from two intervals overlapping.
- [x] [core] 2.7 Real runs on three public repositories where people and agents both commit, recorded in `docs/RUNS.md` with head, command and timing

## Milestone 3: release

- [x] [core] 3.1 Security pass: sharp edges, dependency risks, full diff review
  No runtime dependencies; test and lint dependencies pinned with hashes in uv.lock. Folded into the review below.
- [x] [core] 3.2 Independent review and fixes, each with a test
  10 findings after the tests passed. Fixed with tests: a partial clone's lazy fetch and a bare repository inside a clone could run a planted ssh command (high); oversized files were diffed and held in memory; the verdict reasoned from overlapping intervals; the window wording overclaimed "same months"; blame read the repository's ignore-revs list; a stray `parent` header after the author was read as a parent; `_SHA` accepted a trailing newline. Documented with a pinned test: repeated lines at a merge can be credited to another commit (23 of 300 fuzzed histories). CI now tests Python 3.12 and 3.13.
  Not verified: that the pinned action SHAs match their tags (this session cannot read the actions repositories).
- [x] [core] 3.3 Walkthrough: `docs/WALKTHROUGH.md` and `docs/walkthrough.html`

## Next

- [ ] [core] 4.1 Follow code moved between files (blame `-C` at the death commit) so a move is not a death
- [ ] [core] 4.2 Per-language and per-directory curves
- [ ] [routine] 4.3 A GitHub Actions example that writes the markdown report to the job summary (after: 2.5)

## Needs Akash

- The independent review was skipped at Akash's call on 31 December 2026.
- Whether to quote the fastmcp and aider results in a talk, after a rerun on the day (docs/RUNS.md).
