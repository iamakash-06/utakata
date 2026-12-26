# utakata

How long does agent-written code live?

utakata replays a git repository's main line, follows every line from the commit that landed it to the commit that rewrote or deleted it, and draws two survival curves: one for agent-written lines and one for person-written lines that landed in the same window. It prints a half-life for each, with a 95% interval, the gap between them, and who rewrote the lines that died.

The name is from the opening of the Hojoki (1212): utakata (うたかた) are the bubbles on still water that form and vanish, never staying long.

It only reads. It needs git and Python, no model, no service and no network.

On three public repositories (aider, fastmcp, the MCP python-sdk), agent and person lines mostly lasted about as long over their first 90 days. Two windows separate: in fastmcp's Python lines landed since June 2026, 16 points fewer agent lines were still there at 90 days (95% interval -28 to -2), and in aider's Python files that both wrote in, 6 points more were (+2 to +10). Details and caveats: `docs/RUNS.md`, 26 December 2026.

## Quickstart (two minutes, offline)

Needs git, Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```sh
git clone -b build/utakata https://github.com/iamakash-06/studio-lab && cd studio-lab/projects/utakata
uv sync
uv run utakata demo /tmp/chai        # an invented tea stall's order system
uv run utakata measure --repo /tmp/chai
uv run utakata measure --repo /tmp/chai --format html > chai.html
```

The demo is invented: the people, the code and the dates are made up, and it is built so that the two curves differ. It shows the report; nothing in it is a finding. On it, agent lines have a half-life of 40 days and person lines are not halfway gone after 128.

## On a real repository

```sh
uv run utakata measure --repo path/to/clone --include '*.py'
```

Use a full clone (not `--depth`), because the first-parent history is the measurement. In the recorded runs (`docs/RUNS.md`) a repository with about 5,800 main-line commits took under a minute.

| Option | What it does |
|---|---|
| `--since DAY`, `--until DAY` | Only lines that landed in this window (YYYY-MM-DD, UTC). By default the window starts at the first agent line, so person lines from before agents arrived do not set the baseline. |
| `--include GLOB`, `--exclude GLOB` | Only lines born in matching paths (`*` also matches `/`). Repeatable. |
| `--same-files` | Only files where both agent and person lines were born in the window. Some files are rewritten constantly, whoever writes them. |
| `--count-whitespace` | Count whitespace-only edits as rewrites (ignored by default). |
| `--agent-author NAME_OR_EMAIL` | Also count commits by this exact author as agent-written, for teams whose agents commit under their own account. |
| `--resamples N`, `--seed S` | Bootstrap resamples (default 200) and seed (default 0). |
| `--format text\|json\|markdown\|html` | The HTML page is one file with both curves as SVG, no scripts and no external requests. |

`utakata agents` lists the main-line commits that count as agent-written, and why.

## What the numbers mean

- **landed**: when the line reached the main line (the first-parent commit that added it, or the merge that brought it in). Ages run on main-line committer time, up to `HEAD`'s time, so the same `HEAD` gives the same numbers on any day.
- **rewritten or deleted**: the line is gone from the file on the main line. A changed line counts as replaced; a removed one as deleted. Renamed files keep their lines.
- **half-life**: the Kaplan-Meier median, the age by which half the lines had gone. Lines still there at `HEAD` are censored, not dead, which matters because agent lines are newer. "Not reached" means more than half were still there at the end of the longest follow-up.
- **95% interval**: from resampling whole commits, because lines from one commit live and die together.
- **agent minus person at N days**: the gap in the share still there, in percentage points, with its own 95% interval. The report's one-sentence verdict comes from this interval, never from whether two separate intervals overlap.
- **landed (median)**: when each class's lines typically landed. When the two are more than 180 days apart the report warns that the comparison also measures how fast the repository changed over time; `--since` narrows the window.
- **lines followed N days**: how many lines the point at N days rests on. A curve far out to the right can rest on a few hundred lines.
- **removed by**: the class of the commit that removed the line. A merge counts as the branch it merged (agent, person, or mixed).

A line is agent-written when its commit's author or a `Co-authored-by` trailer is a known coding agent (Claude, Copilot, Cursor, Devin, Codex, Jules, Aider and others, also with a model in brackets such as `aider (gpt-5)`), or the message carries an agent's "Generated with" line. People who share a name with an agent ("Devin Smith") do not count. These rules are the same as in `unread` and `thalaiyatti`, so the three tools agree. Blank lines, lockfiles, generated and vendored files, symlinks, submodules, binary files and blobs over 2 MiB are not counted.

GitClear's churn is "the percentage of lines that are reverted or updated less than two weeks after being authored", measured across many companies by year. "Still there at 14 days" is the nearest number here; it is not the same measure.

## Known false alarms (counted as rewritten, but the code was not)

- **Code moved to another file.** Only renames are followed. Test: `test_false_alarm_code_moved_to_another_file`.
- **A formatter that rewraps lines.** Whitespace inside a line is ignored, line breaks are not. Test: `test_false_alarm_formatter_rewraps_lines`.
- **A revert, then a revert of the revert.** The restored lines are the reverter's. Test: `test_false_alarm_revert_of_a_revert`.

## Known misses (not counted, or counted for the wrong side)

- **Agent work without attribution** counts as a person's. Test: `test_miss_agent_work_without_attribution`.
- **A squash commit with an agent trailer** makes every line in it agent-written, including the person's. Test: `test_miss_squash_with_agent_trailer_marks_every_line`.
- **Lines rewritten on a branch that was never merged**, and history rewritten by a force push, are invisible. Test: `test_miss_lines_on_an_unmerged_branch`.
- **Backdated or skewed clocks.** A death before its birth is aged zero and counted in the report. Test: `test_miss_backdated_clock_shortens_a_life`.
- **Repeated lines at a merge.** A merge's lines are found by diffing the main line across the merge; where a file repeats a line, that can credit the line to a different commit than blame would. Fuzzing found it in 23 of 300 random histories, one or two lines each. Test: `test_miss_merge_alignment_can_credit_the_wrong_commit`.

A faster half-life is not by itself worse code: prototypes, generated tests and exploratory work are meant to be rewritten. utakata measures one repository's history and says so in every report.

## Safety

utakata runs git on repositories it did not make, so a repository's own config must not be able to start a program. Every git call ignores the system and global config, turns `core.fsmonitor` off, runs diff and blame with no external diff command and no textconv filter, never fetches a missing object (a partial clone's lazy fetch runs the repository's `core.sshCommand`), refuses bare repositories (one hidden inside a clone would bring its own config), and gets only `PATH`, `HOME` and the temporary-folder variables from your environment, so a token cannot reach anything git starts. Each has a test that plants the config and checks that no marker file appears (`tests/test_replay.py`, `tests/test_hostile.py`). Point `--repo` at a working tree. Text from the repository reaches the terminal only after control characters are escaped, and the HTML report escapes everything and allows no scripts.

## Development

```sh
uv sync --all-groups
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run ty check src
```

Design: [`docs/DESIGN.md`](docs/DESIGN.md). Plan: [`PLAN.md`](PLAN.md). Real runs: [`docs/RUNS.md`](docs/RUNS.md). Walkthrough: [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md).

MIT licence.
