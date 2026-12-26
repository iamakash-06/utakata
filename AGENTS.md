# utakata: notes for the next agent

Repo-wide rules are in the lab root `AGENTS.md`. This file is project-specific.

## What this is

A survival analysis of lines in a git repository: how long agent-written lines last on the main line before they are rewritten or deleted, against person-written lines from the same window. Design: `docs/DESIGN.md`. Tasks: `PLAN.md`.

## Commands

- Install: `uv sync --all-groups`
- Test: `uv run pytest`
- Lint: `uv run ruff check . && uv run ruff format --check .`
- Types: `uv run ty check src`

## Rules for this project

- The runtime has no dependencies: git and the Python standard library only.
- Every git call goes through `git.run()`, which sets the hardened environment. Never call `subprocess` on git anywhere else.
- Text from a repository (paths, names, messages) reaches a terminal only through `safety.clean()`.
- The identity rules in `attribution.py` are copied from `unread`. Change them there and here together.
- A result is a measurement of one repository's history, never a verdict on agents. Reports print their definitions and window.
- No claims about a real repository until its run is recorded in `docs/RUNS.md` with the head commit and command.
- British English in prose.

## Status

- 25 Dec 2026: design and plan written.
- 26 Dec 2026: milestones 1 and 2 built; independent review found 10 issues, all fixed or documented with tests; runs on aider, fastmcp and python-sdk recorded in docs/RUNS.md; walkthrough written. Open: section Next in PLAN.md.
