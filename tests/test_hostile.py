"""Repositories are written by strangers: odd paths, links, giant lines and fake objects."""

from __future__ import annotations

from conftest import GitRepo
from test_replay import run


def test_symlink_is_never_read_and_a_file_turned_symlink_is_censored(repo: GitRepo) -> None:
    (repo.path / "link.py").symlink_to("/etc/passwd")
    repo.git("add", "link.py")
    repo.commit({"a.py": "one\ntwo\n"})
    (repo.path / "a.py").unlink()
    (repo.path / "a.py").symlink_to("link.py")
    repo.git("add", "a.py")
    repo.commit()
    records, result = run(repo)
    assert {r.how for r in records} == {"unobserved"}
    assert result.files == {}


def test_control_characters_and_newlines_in_paths(repo: GitRepo) -> None:
    name = "we\x1bird\nname\t.py"
    repo.commit({name: "one\ntwo\n"})
    repo.commit({name: "one\nTWO\n"})
    records, result = run(repo)
    assert {r.path for r in records} == {name}
    assert [r.how for r in records if r.died] == ["replaced"]
    assert set(result.files) == {name}


def test_an_oversized_line_is_not_read(repo: GitRepo) -> None:
    repo.commit({"a.py": "small\n"})
    repo.commit({"a.py": "small\n" + "x" * (3 * 1024 * 1024) + "\n", "b.py": "fine\n"})
    records, result = run(repo)
    assert [r.how for r in records if r.path == "a.py"] == ["unobserved"]
    assert "a.py" not in result.files and "b.py" in result.files


def test_a_submodule_entry_is_ignored(repo: GitRepo) -> None:
    sha = repo.commit({"a.py": "x\n"})
    repo.git("update-index", "--add", "--cacheinfo", f"160000,{sha},vendored-sub")
    repo.commit()
    records, result = run(repo)
    assert {r.path for r in records} == {"a.py"}
    assert set(result.files) == {"a.py"}


def test_a_file_that_becomes_text_again_is_adopted_without_counting(repo: GitRepo) -> None:
    repo.commit({"a.txt": b"\x00\x00"})
    repo.commit({"a.txt": "now text\n"})
    records, result = run(repo)
    assert records == []
    assert len(result.files["a.txt"]) == 1
