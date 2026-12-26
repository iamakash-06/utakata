from __future__ import annotations

from conftest import AGENT, DAY, PERSON, GitRepo

from utakata.analysis import MIXED, analyse
from utakata.attribution import Rules
from utakata.git import Repo
from utakata.replay import replay

COPILOT = ("Copilot", "198982749+Copilot@users.noreply.github.com")


def measure(repo: GitRepo, **kw):
    with Repo(repo.path) as r:
        return analyse(replay(r, repo.head()), r, kw.pop("rules", None), resamples=20, **kw)


def lines(prefix: str, n: int) -> str:
    return "".join(f"{prefix} {i}\n" for i in range(n))


def test_window_starts_at_the_first_agent_line(repo: GitRepo) -> None:
    repo.commit({"old.py": lines("old", 10)})
    repo.commit({"agent.py": lines("a", 4)}, author=AGENT, days=30)
    repo.commit({"new.py": lines("new", 3)})
    result = measure(repo)
    assert result.window_default
    assert result.groups["agent"].lines == 4
    assert result.groups["person"].lines == 3  # the old file landed before agents arrived
    everything = measure(repo, since=0)
    assert everything.groups["person"].lines == 13 and not everything.window_default


def test_until_and_no_agents(repo: GitRepo) -> None:
    repo.commit({"a.py": lines("a", 3)})
    first = repo.when
    repo.commit({"b.py": lines("b", 3)}, days=5)
    result = measure(repo, until=first)
    assert result.since is None
    assert result.groups["person"].lines == 3 and result.groups["agent"].lines == 0


def test_same_files_keeps_only_shared_files(repo: GitRepo) -> None:
    repo.commit({"shared.py": lines("p", 3), "solo.py": lines("s", 5)})
    repo.commit({"shared.py": lines("p", 3) + lines("a", 2), "bot.py": "x\n"}, author=AGENT)
    result = measure(repo, since=0, same_files=True)
    assert result.groups["agent"].lines == 2
    assert result.groups["person"].lines == 3
    assert result.files == 1


def test_killer_classes_and_how(repo: GitRepo) -> None:
    repo.commit({"a.py": lines("a", 6)}, author=AGENT)
    repo.commit({"a.py": lines("a", 4) + "changed\n"}, author=PERSON, days=2)
    repo.commit({"a.py": "changed\n"}, author=AGENT, days=2)
    group = measure(repo).groups["agent"]
    assert group.killed_by == {"person": 2, "agent": 4}
    assert group.how == {"replaced": 2, "deleted": 4}
    assert group.curve.median() == 4.0  # half the six lines had gone by day 4


def test_a_merge_kills_as_its_branch(repo: GitRepo) -> None:
    repo.commit({"a.py": lines("a", 4)})
    repo.git("checkout", "-q", "-b", "side")
    repo.commit({"a.py": lines("a", 2)}, author=AGENT)
    repo.commit({"b.py": "b\n"}, author=PERSON)
    repo.git("checkout", "-q", "main")
    repo.commit({"c.py": "c\n"})
    repo.git("merge", "-q", "--no-ff", "--no-edit", "side")
    result = measure(repo, since=0)
    assert result.groups["person"].killed_by == {MIXED: 2}


def test_extra_agent_authors_and_reasons(repo: GitRepo) -> None:
    repo.commit({"a.py": "x\n"}, author=("Build Bot", "bot@corp.example"))
    repo.commit({"b.py": "y\n"}, author=COPILOT)
    result = measure(repo, since=0, rules=Rules(extra_authors=("bot@corp.example",)))
    assert result.groups["agent"].lines == 2
    assert result.agent_reasons == {"author": 2}


def test_clock_skew_is_clamped_and_counted(repo: GitRepo) -> None:
    repo.commit({"a.py": "one\ntwo\n"}, author=AGENT)
    repo.commit({"a.py": "one\nthree\n"}, at=repo.when - 10 * DAY)  # a clock in the past
    result = measure(repo)
    assert result.skewed == 2  # the line it replaced, and the one still there at HEAD
    assert result.groups["agent"].curve.times == (0.0,)


def test_unobserved_lines_are_counted(repo: GitRepo) -> None:
    repo.commit({"a.py": "one\ntwo\n"}, author=AGENT)
    repo.commit({"a.py": b"\x00binary"})
    result = measure(repo)
    assert result.unobserved == 2
    assert result.groups["agent"].deaths == 0


def test_include_and_exclude_globs(repo: GitRepo) -> None:
    repo.commit({"src/a.py": "x\ny\n", "docs/b.md": "d\n", "src/gen/c.py": "c\n"}, author=AGENT)
    result = measure(repo, include=["src/*"], exclude=["src/gen/*"])
    assert result.groups["agent"].lines == 2 and result.files == 1
    assert result.include == ("src/*",) and result.exclude == ("src/gen/*",)


def test_default_window_starts_at_the_first_agent_line_in_scope(repo: GitRepo) -> None:
    repo.commit({"docs/a.md": "agent notes\n"}, author=AGENT)
    repo.commit({"src/old.py": "old\n"}, days=10)
    repo.commit({"src/new.py": "new\n", "src/bot.py": "bot\n"}, author=AGENT, days=10)
    result = measure(repo, include=["src/*"])
    assert result.groups["person"].lines == 0  # src/old.py landed before agents wrote in src
