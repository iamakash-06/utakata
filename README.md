# utakata

[![ci](https://github.com/iamakash-06/utakata/actions/workflows/ci.yml/badge.svg)](https://github.com/iamakash-06/utakata/actions/workflows/ci.yml)

**How long does agent-written code live?**

`utakata` replays a git repository's main line, follows every line from the commit that landed it
to the commit that rewrote or deleted it, and draws two survival curves: one for agent-written
lines, one for person-written lines that landed in the same window. You get a half-life for each,
a 95% interval, the gap between them, and who rewrote the lines that died.

It only reads. Git and Python, no model, no service, no network.

The name is from the opening of the Hojoki (1212): utakata (うたかた) are the bubbles on still water
that form and vanish, never staying long.

## What it looks like

![Share of lines still there by age, agent against person, fastmcp Python lines landed since 1 June 2026](docs/fastmcp-since-june-2026.svg)

`PrefectHQ/fastmcp`, Python lines that landed from 1 June to 25 December 2026. At 90 days, 69% of
agent lines were still there against 85% of person lines: 16 points fewer (95% interval -28 to -2).
Agent commits removed 86% of the agent lines that died, so the agents were mostly rewriting their
own recent work. This is the one window in the recorded runs where agent lines go noticeably
sooner; in most others the two curves sit close together.

## How it works

```mermaid
flowchart LR
    A["main line<br/>first-parent commits"] --> B["replay each commit's diff"]
    B --> C["a line is born<br/>agent or person, by its commit"]
    C --> D{"still there<br/>at HEAD?"}
    D -->|no| E["died: age = death - birth<br/>rewritten or deleted, and by whom"]
    D -->|yes| F["censored: alive so far,<br/>not counted as dead"]
    E --> G["Kaplan-Meier curve<br/>per class"]
    F --> G
    G --> H["half-life, share still there<br/>at 14, 30, 90, 365 days"]
    G --> I["gap at N days, 95% interval<br/>from resampling whole commits"]
    H --> R["report: text, json,<br/>markdown or html"]
    I --> R
```

Censoring matters because agent lines are newer. A line that landed last week and is still there
has not survived a year; it just has not been around long enough to say.

A line is agent-written when its commit's author or a `Co-authored-by` trailer is a known coding
agent (Claude, Copilot, Cursor, Devin, Codex, Jules, Aider and others), or the message carries an
agent's "Generated with" line. People who share a name with an agent ("Devin Smith") do not count.

## Try it in two minutes (offline)

Needs git, Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/iamakash-06/utakata && cd utakata
uv sync
uv run utakata demo /tmp/chai        # an invented tea stall's order system
uv run utakata measure --repo /tmp/chai
uv run utakata measure --repo /tmp/chai --format html > chai.html
```

The demo is made up (the people, the code and the dates) and built so the two curves differ. It
shows the report; nothing in it is a finding. Trimmed:

```
$ utakata measure --repo /tmp/chai
                               agent                      person
lines                          210                        55
rewritten or deleted           110 (52%)                  4 (7%)
half-life                      40 days                    not reached (over 128 days)
still there at 90 days         48% (27% to 82%)           100% (100% to 100%)
agent minus person at 90 days  -52 points (-72 to -19)
removed by                     agent 55%, person 45%      person 100%

100% |*ppppppppppppppppppppppppppppppppppppppppppppppppppppppp
     |
     | aa
     |   a
     |
 50% |    aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
     |
     |
     |
     |
  0% |
     +------------------------------------------------------------
      0                                                   135 days
      a agent lines, p person lines, * both; height is the share still there
```

The HTML version is one file with both curves as SVG, no scripts and no external requests.

## On real repositories

Full-history clones on 26 December 2026, with utakata's default rules. "Gap at 90 days" is agent
minus person in the share still there, with its 95% interval. A gap whose interval includes zero
shows no difference.

| Repository and window | Still there at 90 days (agent, person) | Gap at 90 days |
|---|---|---|
| aider, all files | 80%, 72% | +8 (-5 to +20) |
| aider, Python files both wrote in | 83%, 77% | **+6 (+2 to +10)** |
| fastmcp, all files | 70%, 75% | -5 (-16 to +5) |
| fastmcp, Python, landed since 1 June 2026 | 69%, 85% | **-16 (-28 to -2)** |
| python-sdk, all files | 83%, 88% | -5 (-17 to +4) |
| python-sdk, Python, landed since 1 June 2026 | 93%, 90% | +3 (-1 to +11) |

Mostly, agent and person lines lasted about as long over their first 90 days. The aider result
comes with a catch: aider commits its own edits under its user's name with "(aider)" added, so
"agent" there is mostly one person working through an agent. Every run, with commands, heads and
caveats: [`docs/RUNS.md`](docs/RUNS.md). Rerun on the day before putting a number on a slide.

## On your repository

```sh
uv run utakata measure --repo path/to/clone --include '*.py'
```

Use a full clone (not `--depth`), because the first-parent history is the measurement.

| Option | What it does |
|---|---|
| `--since DAY`, `--until DAY` | Only lines that landed in this window (YYYY-MM-DD, UTC). By default the window starts at the first agent line, so person lines from before agents arrived do not set the baseline. |
| `--include GLOB`, `--exclude GLOB` | Only lines born in matching paths (`*` also matches `/`). Repeatable. |
| `--same-files` | Only files where both agent and person lines were born in the window. Some files are rewritten constantly, whoever writes them. |
| `--count-whitespace` | Count whitespace-only edits as rewrites (ignored by default). |
| `--agent-author NAME_OR_EMAIL` | Also count commits by this exact author as agent-written, for teams whose agents commit under their own account. |
| `--resamples N`, `--seed S` | Bootstrap resamples (default 200) and seed (default 0). |
| `--format text\|json\|markdown\|html` | Output format. |

`utakata agents` lists the main-line commits that count as agent-written, and why.

## What the numbers mean

| Term | Meaning |
|---|---|
| **landed** | When the line reached the main line (the first-parent commit that added it, or the merge that brought it in). Ages run on main-line committer time, up to `HEAD`'s time, so the same `HEAD` gives the same numbers on any day. |
| **rewritten or deleted** | The line is gone from the file on the main line. A changed line counts as replaced; a removed one as deleted. Renamed files keep their lines. |
| **half-life** | The Kaplan-Meier median: the age by which half the lines had gone. "Not reached" means more than half were still there at the end of the longest follow-up. |
| **95% interval** | From resampling whole commits, because lines from one commit live and die together. |
| **agent minus person at N days** | The gap in the share still there, in percentage points, with its own 95% interval. The report's one-sentence verdict comes from this interval, never from whether two separate intervals overlap. |
| **landed (median)** | When each class's lines typically landed. When the two are more than 180 days apart the report warns that the comparison also measures how fast the repository changed over time; `--since` narrows the window. |
| **lines followed N days** | How many lines the point at N days rests on. A curve far out to the right can rest on a few hundred lines. |
| **removed by** | The class of the commit that removed the line. A merge counts as the branch it merged (agent, person, or mixed). |

Blank lines, lockfiles, generated and vendored files, symlinks, submodules, binary files and blobs
over 2 MiB are not counted. The attribution rules are the same as in
[`unread`](https://github.com/iamakash-06/unread), so the two tools agree on what an agent wrote.

GitClear's churn is "the percentage of lines that are reverted or updated less than two weeks after
being authored". "Still there at 14 days" is the nearest number here; it is not the same measure.

A faster half-life is not by itself worse code: prototypes, generated tests and exploratory work
are meant to be rewritten. utakata measures one repository's history and says so in every report.

<details>
<summary><b>Known false alarms</b> (counted as rewritten, but the code was not)</summary>

- **Code moved to another file.** Only renames are followed. Test: `test_false_alarm_code_moved_to_another_file`.
- **A formatter that rewraps lines.** Whitespace inside a line is ignored, line breaks are not. Test: `test_false_alarm_formatter_rewraps_lines`.
- **A revert, then a revert of the revert.** The restored lines are the reverter's. Test: `test_false_alarm_revert_of_a_revert`.

</details>

<details>
<summary><b>Known misses</b> (not counted, or counted for the wrong side)</summary>

- **Agent work without attribution** counts as a person's. Test: `test_miss_agent_work_without_attribution`.
- **A squash commit with an agent trailer** makes every line in it agent-written, including the person's. Test: `test_miss_squash_with_agent_trailer_marks_every_line`.
- **Lines rewritten on a branch that was never merged**, and history rewritten by a force push, are invisible. Test: `test_miss_lines_on_an_unmerged_branch`.
- **Backdated or skewed clocks.** A death before its birth is aged zero and counted in the report. Test: `test_miss_backdated_clock_shortens_a_life`.
- **Repeated lines at a merge.** A merge's lines are found by diffing the main line across the merge; where a file repeats a line, that can credit the line to a different commit than blame would. Fuzzing found it in 23 of 300 random histories, one or two lines each. Test: `test_miss_merge_alignment_can_credit_the_wrong_commit`.

</details>

<details>
<summary><b>Safety</b> (it runs git on repositories it did not make)</summary>

A repository's own config must not be able to start a program. Every git call ignores the system
and global config, turns `core.fsmonitor` off, runs diff and blame with no external diff command
and no textconv filter, never fetches a missing object (a partial clone's lazy fetch runs the
repository's `core.sshCommand`), refuses bare repositories (one hidden inside a clone would bring
its own config), and gets only `PATH`, `HOME` and the temporary-folder variables from your
environment, so a token cannot reach anything git starts. Each has a test that plants the config
and checks that no marker file appears (`tests/test_replay.py`, `tests/test_hostile.py`). Point
`--repo` at a working tree. Text from the repository reaches the terminal only after control
characters are escaped, and the HTML report escapes everything and allows no scripts.

</details>

## Development

```sh
uv sync --all-groups
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run ty check src
```

## More

- Walkthrough of how it is built: [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md)
- Design and the alternatives considered: [`docs/DESIGN.md`](docs/DESIGN.md)
- Real runs, with commands and output: [`docs/RUNS.md`](docs/RUNS.md)

MIT licence.
