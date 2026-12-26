Last reviewed: none yet

# utakata: plan

Started 25 December 2026 as round four idea 6, when Akash asked to keep building until his usage runs out. It extends his developer cognition thread: `unread` measures agent code nobody read, `thalaiyatti` measures reviews too fast to be reading, and utakata measures how long agent code lives once it lands.

Goal: on stage, run `utakata measure --repo aider` on a public repository's full history and show two survival curves, agent lines and person lines from the same months, each with a half-life and a confidence interval, then show who rewrote the agent lines that died.
Design: `docs/DESIGN.md`. Test: `uv run pytest`.

Rules for every task: write the failing test first, then `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run ty check src` must all pass. No runtime dependencies.

## Milestone 1: replay, attribution and survival

- [ ] [core] 1.1 Project skeleton: `pyproject.toml` (uv, ruff, ty, pytest, hypothesis), `src/utakata/`, MIT licence, both CI workflows
- [ ] [core] 1.2 Git runner (`git.py`): hardened environment and flags, first-parent walk with metadata, raw diff per commit, blob diff hunks, blob reads with a size cap, blame for merges
- [ ] [core] 1.3 Attribution (`attribution.py`): identity rules copied from `unread`, so the three tools agree
- [ ] [core] 1.4 Exclusions (`exclude.py`): lockfiles, generated and vendored paths from `thalaiyatti`, plus symlinks, submodules, binary and oversized blobs
- [ ] [core] 1.5 Replay (`replay.py`): per-file line lists, hunks applied, renames followed, merges attributed by blame, unreadable files censored; property test that replaying any sequence of edits leaves the tracked lines equal to the file at `HEAD`
- [ ] [core] 1.6 Hostile input tests: a symlink, control characters in a path and an author, an oversized line, a planted textconv and external diff in the repository's config, a forged future commit date
- [ ] [core] 1.7 Survival (`survival.py`): Kaplan-Meier, median, survival at fixed days; property tests against a brute-force estimator
- [ ] [core] 1.8 Report (`report.py`): text with an ASCII curve, the window, definitions and the clamped-clock count; `safety.clean()` on everything from the repository
- [ ] [core] 1.9 Demo (`demo.py`): an invented repository with dated agent and person commits, including a merge
- [ ] [core] 1.10 CLI: `utakata measure`, `utakata agents`, `utakata demo PATH`
- [ ] [core] 1.11 README with a quickstart on the demo, and the known false alarms and misses, each with a test

## Milestone 2: a fair comparison

- [ ] [core] 2.1 Bootstrap over origin commits for the median and survival at 14 and 90 days, seeded
- [ ] [core] 2.2 Window: from the first agent line by default, `--since` and `--until` to override
- [ ] [core] 2.3 `--same-files`: only files where both classes had lines born in the window
- [ ] [core] 2.4 Who killed it: deaths of each class split by the class of the commit that removed them, and replaced against deleted
- [ ] [routine] 2.5 `--format json` with a schema test, and `--format markdown` for a job summary (after: 1.8)
- [ ] [core] 2.6 `--format html`: one self-contained page with both curves as SVG, no scripts, no external requests
- [ ] [core] 2.7 Real runs on three public repositories where people and agents both commit, recorded in `docs/RUNS.md` with head, command and timing

## Milestone 3: release

- [ ] [core] 3.1 Security pass: sharp edges, dependency risks, full diff review
- [ ] [core] 3.2 Independent review and fixes, each with a test
- [ ] [core] 3.3 Walkthrough: `docs/WALKTHROUGH.md` and `docs/walkthrough.html`

## Next

- [ ] [core] 4.1 Follow code moved between files (blame `-C` at the death commit) so a move is not a death
- [ ] [core] 4.2 Per-language and per-directory curves
- [ ] [routine] 4.3 A GitHub Actions example that writes the markdown report to the job summary (after: 2.5)

## Needs Akash

- His Antigravity review before graduation (lab/ANTIGRAVITY.md).
