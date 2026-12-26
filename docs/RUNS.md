# Runs

Real runs of `utakata`, with the exact command and what it printed. The invented demo is not a run.

## 2026-12-26: three public repositories where people and agents both commit

Each repository was cloned with its full history on 26 December 2026 (UTC) and measured with no `--agent-author`, so only commit metadata decides what an agent wrote. Commands ran in `projects/utakata` with `uv run utakata measure --repo <clone> ...`, `uv` 0.11.32 and git 2.43.0, on the cloud machine that built the project, with 200 resamples and seed 0. Timings are for one whole run, replay included.

| Repository | Head | Main-line commits | Merges | Time (all files) |
|---|---|---:|---:|---:|
| `Aider-AI/aider` | `5dc9490bb3` (22 May 2026) | 5,775 | 254 | 36 s |
| `PrefectHQ/fastmcp` | `45c67f35d4` (25 Dec 2026) | 3,779 | 584 | 37 s |
| `modelcontextprotocol/python-sdk` | `528341bdd3` (23 Dec 2026) | 1,019 | 85 | 11 s |

### Results

"Gap at 90 days" is agent minus person in the share still there, with its 95% interval, in percentage points. A gap whose interval includes zero shows no difference.

| Run | Agent lines | Person lines | Half-life, agent | Half-life, person | Still there at 90 days (agent, person) | Gap at 90 days |
|---|---:|---:|---|---|---|---|
| aider, all files | 29,632 | 99,531 | not reached | not reached | 80%, 72% | +8 (-5 to +20) |
| aider, `*.py` | 19,724 | 9,313 | not reached | not reached | 81%, 77% | +4 (-3 to +9) |
| aider, `*.py --same-files` | 17,179 | 8,700 | not reached | not reached | 83%, 77% | **+6 (+2 to +10)** |
| fastmcp, all files | 208,026 | 580,584 | 231 days | 500 days | 70%, 75% | -5 (-16 to +5) |
| fastmcp, `*.py` | 154,997 | 329,357 | 231 days | not reached | 73%, 78% | -5 (-12 to +4) |
| fastmcp, `*.py --same-files` | 106,272 | 215,891 | 231 days | not reached | 77%, 78% | -1 (-8 to +6) |
| fastmcp, `*.py --since 2026-06-01` | 115,588 | 111,092 | not reached | not reached | 69%, 85% | **-16 (-28 to -2)** |
| python-sdk, all files | 64,937 | 270,818 | 208 days | 416 days | 83%, 88% | -5 (-17 to +4) |
| python-sdk, `*.py` | 36,460 | 160,414 | 222 days | 476 days | 85%, 86% | -1 (-13 to +5) |
| python-sdk, `*.py --same-files` | 14,124 | 90,787 | 224 days | 636 days | 82%, 85% | -3 (-13 to +6) |
| python-sdk, `*.py --since 2026-06-01` | 31,992 | 87,560 | 166 days | not reached | 93%, 90% | +3 (-1 to +11) |

### What it shows, and what it does not

- **In most windows the gap at 90 days includes zero.** Agent and person lines in these three histories last about as long over the first three months.
- **The half-lives look further apart than they are.** fastmcp's 231 against 500 days and python-sdk's 208 against 416 rest on few agent lines followed that long: 8,102 agent lines followed 365 days in fastmcp (of 208,026), 2,065 in python-sdk (of 64,937). Their intervals run from about 170 days to "not reached".
- **Agent lines are much newer.** Median landing dates: fastmcp agent 10 November 2026 against person 3 March 2026; python-sdk agent 18 December 2026 against person 26 June 2026. The report warns about this for fastmcp and for python-sdk in `*.py` (more than 180 days apart), so the default window also measures how fast each repository changed over time.
- **fastmcp, lines landed since 1 June 2026 (`*.py`):** at 90 days, 16 points fewer agent lines than person lines are still there (interval -28 to -2). This is the one window where agent lines go noticeably sooner, and agent commits removed 86% of the agent lines that died in it: agents mostly rewrote their own recent work.
- **aider, Python files both wrote in:** at 90 days, 6 points more agent lines than person lines are still there (+2 to +10). aider commits its own edits under its user's name with "(aider)" added: 961 main-line commits since June 2024 are "Paul Gauthier (aider)". So "agent" there is mostly one person working through an agent, which may not carry over to other teams (an inference, not measured).
- Who removes agent lines: agent commits removed 46% (aider), 53% (fastmcp) and 39% (python-sdk) of the agent lines that died, all files.

### Commands and output

```
$ utakata measure --repo fastmcp --include '*.py' --since 2026-06-01
window: lines that landed from 2026-06-01 to HEAD (2026-12-25), in all counted files matching *.py; 1,261 files
                               agent                            person
lines                          115,588                          111,092
commits                        470                              785
rewritten or deleted           24,260 (21%)                     15,653 (14%)
half-life                      not reached (over 184 days)      not reached (over 205 days)
agent minus person at 14 days  -5 points (-11 to +2)
agent minus person at 90 days  -16 points (-28 to -2)
At 90 days, fewer agent lines than person lines are still there (95% interval for agent minus person: -28 to -2 points).

$ utakata measure --repo aider --include '*.py' --same-files
window: lines that landed from 2024-06-22 (the first agent line) to HEAD (2026-05-22), in files with lines from both matching *.py; 93 files
                               agent                             person
lines                          17,179                            8,700
commits                        1,983                             1,458
rewritten or deleted           3,374 (20%)                       2,811 (32%)
still there at 90 days         83% (81% to 85%)                  77% (73% to 79%)
still there at 365 days        80%                               68%
agent minus person at 90 days  +6 points (+2 to +10)
removed by                     agent 48%, person 30%, mixed 22%  agent 23%, person 37%, mixed 40%
At 90 days, more agent lines than person lines are still there (95% interval for agent minus person: +2 to +10 points).

$ utakata measure --repo fastmcp
window: lines that landed from 2025-04-23 (the first agent line) to HEAD (2026-12-25), in all counted files; 3,669 files
half-life                      231 days                         500 days
  95% interval                 168 days to not reached          302 days to not reached
lines followed 365 days        8,102                            61,688
agent minus person at 90 days  -5 points (-16 to +5)
landed (median)                2026-11-10                       2026-03-03
Agent and person lines landed far apart (median 2026-11-10 and 2026-03-03), so the comparison also measures how fast the repository changed over time; --since narrows the window.
```

Rows are trimmed to the ones quoted above; each command prints the full table, the chart and the definitions.

**Recheck before quoting.** These runs use utakata's own attribution rules, which miss agent work committed without a trailer and count a squashed pull request with an agent trailer as wholly agent-written (README, known misses). Rerun on the day before putting a number on a slide.
