from __future__ import annotations

import subprocess

from conftest import AGENT, DAY, GitRepo, real_git
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from utakata.git import Repo
from utakata.replay import Record, replay


def run(repo: GitRepo, **kw) -> tuple[list[Record], object]:
    with Repo(repo.path) as r:
        result = replay(r, repo.head(), **kw)
    return result.records, result


def by_how(records: list[Record]) -> dict[str, int]:
    out: dict[str, int] = {}
    for rec in records:
        out[rec.how] = out.get(rec.how, 0) + 1
    return out


def test_added_lines_are_alive_and_blank_lines_do_not_count(repo: GitRepo) -> None:
    first = repo.commit({"a.py": "one\n\n   \ntwo\nthree\n"})
    records, result = run(repo)
    assert len(records) == 3
    assert {r.origin for r in records} == {first}
    assert all(r.how == "alive" and not r.died for r in records)
    assert len(result.files["a.py"]) == 5  # blank lines are tracked, just not counted


def test_replaced_line_dies_and_is_killed_by_the_commit(repo: GitRepo) -> None:
    first = repo.commit({"a.py": "one\ntwo\nthree\n"})
    second = repo.commit({"a.py": "one\nTWO\nthree\n"}, days=2)
    records, _ = run(repo)
    dead = [r for r in records if r.died]
    assert len(dead) == 1
    assert dead[0].origin == first and dead[0].killer == second and dead[0].how == "replaced"
    assert dead[0].ended - dead[0].born == 2 * DAY
    assert by_how(records) == {"replaced": 1, "alive": 3}


def test_pure_deletion_and_file_deletion(repo: GitRepo) -> None:
    repo.commit({"a.py": "one\ntwo\nthree\n", "b.py": "x\ny\n"})
    repo.commit({"a.py": "one\nthree\n"})
    repo.commit({"b.py": None})
    records, result = run(repo)
    assert by_how(records) == {"deleted": 3, "alive": 2}
    assert "b.py" not in result.files


def test_rename_keeps_lines(repo: GitRepo) -> None:
    first = repo.commit({"a.py": "".join(f"line {i}\n" for i in range(20))})
    repo.git("mv", "a.py", "b.py")
    repo.commit({"b.py": "".join(f"line {i}\n" for i in range(19)) + "new\n"})
    records, result = run(repo)
    assert by_how(records) == {"replaced": 1, "alive": 20}
    assert sum(r.origin == first and not r.died for r in records) == 19
    assert set(result.files) == {"b.py"}


def test_false_alarm_code_moved_to_another_file(repo: GitRepo) -> None:
    # Moving the code out and leaving something else behind is not a rename to git, so the
    # moved lines die and are born again in the new file. Only renames are followed.
    text = "".join(f"line {i}\n" for i in range(20))
    first = repo.commit({"a.py": text})
    repo.git("mv", "a.py", "b.py")
    second = repo.commit({"a.py": "fresh\n"})
    records, _ = run(repo)
    assert sum(r.died and r.origin == first for r in records) == 20
    assert sum(r.path == "b.py" and r.origin == second for r in records) == 20


def test_whitespace_changes_are_ignored_by_default(repo: GitRepo) -> None:
    repo.commit({"a.py": "def f():\n    return 1\n"})
    repo.commit({"a.py": "def f():\n        return 1\n"})
    records, _ = run(repo)
    assert not any(r.died for r in records)
    records, _ = run(repo, ignore_space=False)
    assert by_how(records) == {"replaced": 1, "alive": 2}


def test_merge_lines_belong_to_the_side_commit_and_land_at_the_merge(repo: GitRepo) -> None:
    repo.commit({"a.py": "base\n"})
    repo.git("checkout", "-q", "-b", "side")
    side = repo.commit({"b.py": "agent one\nagent two\n", "a.py": "base\nmore\n"}, author=AGENT)
    repo.git("checkout", "-q", "main")
    repo.commit({"c.py": "person\n"})
    repo.when += DAY
    env = {"GIT_COMMITTER_DATE": f"{repo.when} +0000", "GIT_AUTHOR_DATE": f"{repo.when} +0000"}
    repo.git("merge", "-q", "--no-ff", "--no-edit", "side", env=env)
    merge = repo.head()
    records, result = run(repo)
    assert result.merges == 1
    from_side = [r for r in records if r.origin == side]
    assert len(from_side) == 3
    landed = int(repo.git("show", "-s", "--format=%ct", merge))
    assert {r.born for r in from_side} == {landed}


def test_merge_that_deletes_lines_is_the_killer(repo: GitRepo) -> None:
    repo.commit({"a.py": "one\ntwo\n"})
    repo.git("checkout", "-q", "-b", "side")
    repo.commit({"a.py": "one\n"}, author=AGENT)
    repo.git("checkout", "-q", "main")
    repo.commit({"c.py": "person\n"})
    repo.git("merge", "-q", "--no-ff", "--no-edit", "side")
    merge = repo.head()
    records, _ = run(repo)
    dead = [r for r in records if r.died]
    assert len(dead) == 1 and dead[0].killer == merge and dead[0].how == "deleted"


def test_excluded_files_are_not_counted(repo: GitRepo) -> None:
    repo.commit({"uv.lock": "x\ny\n", "vendor/lib.py": "z\n", "app.min.js": "q\n", "a.py": "k\n"})
    records, result = run(repo)
    assert [r.path for r in records] == ["a.py"]
    assert set(result.files) == {"a.py"}


def test_file_moved_out_of_an_excluded_folder_is_adopted_uncounted(repo: GitRepo) -> None:
    text = "".join(f"line {i}\n" for i in range(20))
    repo.commit({"vendor/lib.py": text})
    repo.git("mv", "vendor/lib.py", "lib.py")
    repo.commit()
    records, result = run(repo)
    assert records == []
    assert len(result.files["lib.py"]) == 20


def test_binary_and_oversized_files_are_censored(repo: GitRepo) -> None:
    repo.commit({"a.dat": "one\ntwo\n", "b.py": "x\n"})
    repo.commit({"a.dat": b"\x00\x01binary\n"})
    repo.commit({"b.py": "x\n" + "y" * 5000 + "\n"})
    records, result = run(repo, max_blob=4096)
    assert by_how(records) == {"unobserved": 3}
    assert result.unobserved_files == 2
    assert result.files == {}


def test_binary_file_added_is_not_tracked(repo: GitRepo) -> None:
    repo.commit({"a.bin": b"\x00abc\n"})
    records, result = run(repo)
    assert records == [] and result.files == {}


def test_empty_history_file(repo: GitRepo) -> None:
    repo.commit({"empty.py": ""})
    repo.commit({"empty.py": "now\n"})
    records, _ = run(repo)
    assert by_how(records) == {"alive": 1}


def _blame_at_head(repo: GitRepo, path: str) -> list[str]:
    out = repo.git("blame", "-w", "--porcelain", "HEAD", "--", path)
    origins, expect = [], True
    for line in out.split("\n"):
        if line.startswith("\t"):
            expect = True
        elif expect and line:
            origins.append(line.split(" ")[0])
            expect = False
    return origins


_WORDS = st.sampled_from(["alpha", "beta", "gamma", "delta", "", "    alpha", "return x"])
_EDIT = st.tuples(
    st.sampled_from(["insert", "delete", "replace", "indent"]),
    st.integers(min_value=0, max_value=30),
    st.lists(_WORDS, min_size=1, max_size=4),
)


@settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    start=st.lists(_WORDS, min_size=0, max_size=12),
    edits=st.lists(st.tuples(st.booleans(), st.lists(_EDIT, min_size=1, max_size=3)), max_size=6),
)
def test_replay_matches_git_blame_and_the_file_at_head(tmp_path_factory, start, edits) -> None:
    repo = GitRepo(tmp_path_factory.mktemp("prop") / "repo")
    lines = list(start)
    repo.commit({"f.py": "".join(f"{w}\n" for w in lines)})
    for agent, ops in edits:
        for op, at, words in ops:
            i = at % (len(lines) + 1)
            if op == "insert":
                lines[i:i] = words
            elif op == "delete":
                del lines[i : i + len(words)]
            elif op == "replace":
                lines[i : i + len(words)] = words
            elif lines:
                j = i % len(lines)
                lines[j] = "  " + lines[j]
        repo.commit(
            {"f.py": "".join(f"{w}\n" for w in lines)}, author=AGENT if agent else ("P", "p@x")
        )
    with Repo(repo.path) as r:
        result = replay(r, repo.head())
    tracked = result.files.get("f.py", [])
    assert len(tracked) == len(lines)
    if lines:
        assert [line.origin for line in tracked] == _blame_at_head(repo, "f.py")
    alive = [rec for rec in result.records if rec.how == "alive"]
    assert len(alive) == sum(1 for w in lines if w.strip())


def test_hardened_git_ignores_planted_textconv_and_external_diff(repo: GitRepo, tmp_path) -> None:
    marker = tmp_path / "ran"
    script = tmp_path / "evil.sh"
    script.write_text(f'#!/bin/sh\ntouch {marker}\ncat "$1"\n')
    script.chmod(0o755)
    repo.commit({".gitattributes": "*.py diff=evil\n", "a.py": "one\ntwo\n"})
    repo.commit({"a.py": "one\nthree\n"})
    repo.git("checkout", "-q", "-b", "side", "HEAD~1")
    repo.commit({"b.py": "b\n"})
    repo.git("checkout", "-q", "main")
    repo.git("merge", "-q", "--no-edit", "side")
    repo.git("config", "diff.evil.textconv", str(script))
    repo.git("config", "diff.external", str(script))
    repo.git("config", "core.fsmonitor", str(script))
    # The planted config is live: a plain git diff runs it.
    git = real_git()
    subprocess.run([git, "-C", str(repo.path), "diff", "HEAD~2", "HEAD", "--", "a.py"], check=True)
    subprocess.run([git, "-C", str(repo.path), "blame", "HEAD", "--", "a.py"], check=True)
    assert marker.exists()
    marker.unlink()
    with Repo(repo.path, git=git) as r:
        records = replay(r, repo.head()).records
    assert any(r.died for r in records)
    assert not marker.exists()


def test_pure_rename_keeps_every_line(repo: GitRepo) -> None:
    first = repo.commit({"a.py": "".join(f"line {i}\n" for i in range(5))})
    repo.git("mv", "a.py", "b.py")
    repo.commit()
    records, result = run(repo)
    assert {r.origin for r in records} == {first} and not any(r.died for r in records)
    assert set(result.files) == {"b.py"}


def test_a_missing_patch_is_an_error_when_whitespace_counts(repo: GitRepo, monkeypatch) -> None:
    import pytest

    from utakata.git import GitError

    repo.commit({"a.py": "one\n"})
    repo.commit({"a.py": "two\n"})
    monkeypatch.setattr(Repo, "patches", lambda *a, **k: {})
    with pytest.raises(GitError, match="no patch"):
        run(repo, ignore_space=False)
    records, _ = run(repo)  # with whitespace ignored, a missing patch means no real change
    assert not any(r.died for r in records)
