"""Each known false alarm and miss in the README, pinned by a test so a fix shows up."""

from __future__ import annotations

from conftest import AGENT, DAY, PERSON, GitRepo
from test_analysis import measure


def code(n: int, prefix: str = "x") -> str:
    return "".join(f"{prefix}{i} = call({i}, other={i})\n" for i in range(n))


def test_false_alarm_formatter_rewraps_lines(repo: GitRepo) -> None:
    repo.commit({"a.py": "value = call(1, other=2)\n"}, author=AGENT)
    repo.commit({"a.py": "value = call(\n    1, other=2\n)\n"}, author=PERSON)
    agent = measure(repo).groups["agent"]
    assert agent.deaths == 1  # nothing was rewritten, but the line is gone


def test_false_alarm_revert_of_a_revert(repo: GitRepo) -> None:
    repo.commit({"a.py": code(4)}, author=AGENT)
    first = repo.head()
    repo.git("revert", "--no-edit", first)
    repo.git("revert", "--no-edit", "HEAD")
    result = measure(repo, since=0)
    assert result.groups["agent"].deaths == 4  # the restored lines are the reverter's
    assert result.groups["person"].lines == 4


def test_miss_agent_work_without_attribution(repo: GitRepo) -> None:
    repo.commit({"a.py": code(5)}, "Add parser")  # written by an agent, committed plainly
    result = measure(repo, since=0)
    assert result.groups["agent"].lines == 0 and result.groups["person"].lines == 5


def test_miss_squash_with_agent_trailer_marks_every_line(repo: GitRepo) -> None:
    # A person wrote half of this squashed change; the trailer makes all of it agent-written.
    repo.commit(
        {"a.py": code(3, "mine") + code(3, "agent")},
        "Add parser\n\nCo-authored-by: Claude <noreply@anthropic.com>",
    )
    result = measure(repo)
    assert result.groups["agent"].lines == 6 and result.groups["person"].lines == 0


def test_miss_lines_on_an_unmerged_branch(repo: GitRepo) -> None:
    repo.commit({"a.py": code(2)}, author=AGENT)
    repo.git("checkout", "-q", "-b", "draft")
    repo.commit({"a.py": code(1)}, author=PERSON)
    repo.git("checkout", "-q", "main")
    assert measure(repo).groups["agent"].deaths == 0


def test_miss_backdated_clock_shortens_a_life(repo: GitRepo) -> None:
    repo.commit({"a.py": code(2)}, author=AGENT)
    repo.commit({"a.py": code(1)}, at=repo.when - 3 * DAY)
    result = measure(repo)
    assert result.skewed >= 1
    assert result.groups["agent"].curve.times == (0.0,)  # aged zero, not -3 days
