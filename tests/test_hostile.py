"""Repositories are written by strangers: odd paths, links, giant lines and fake objects."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from conftest import AGENT, GitRepo, real_git
from test_replay import run

from utakata.git import GitError, Repo
from utakata.replay import replay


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


def _promisor(path: Path, marker: Path) -> None:
    """Make a repository a partial clone whose lazy fetch would run a planted ssh command."""
    git = real_git()
    for key, value in (
        ("core.repositoryformatversion", "1"),
        ("extensions.partialClone", "origin"),
        ("remote.origin.url", "ssh://example.invalid/x"),
        ("remote.origin.promisor", "true"),
        ("core.sshCommand", f"sh -c 'touch {marker}; exit 1' --"),
    ):
        subprocess.run([git, "--git-dir", str(path), "config", key, value], check=True)


def _drop_a_blob(git_dir: Path, oid: str) -> None:
    (git_dir / "objects" / oid[:2] / oid[2:]).unlink()


def test_a_partial_clone_never_fetches_a_missing_object(repo: GitRepo, tmp_path: Path) -> None:
    repo.commit({"a.py": "one\ntwo\n"})
    repo.commit({"a.py": "one\nthree\n"})
    marker = tmp_path / "pwned"
    _promisor(repo.path / ".git", marker)
    _drop_a_blob(repo.path / ".git", repo.git("rev-parse", "HEAD:a.py").strip())
    with Repo(repo.path, git=real_git()) as r, pytest.raises(GitError):
        replay(r, r.resolve("HEAD"))
    assert not marker.exists()


def test_a_bare_repository_inside_a_working_tree_is_refused(repo: GitRepo, tmp_path: Path) -> None:
    inner = tmp_path / "inner"
    GitRepo(inner).commit({"a.py": "x\n"})
    bare = repo.path / "sub"
    subprocess.run([real_git(), "clone", "-q", "--bare", str(inner), str(bare)], check=True)
    marker = tmp_path / "pwned"
    _promisor(bare, marker)
    with Repo(bare, git=real_git()) as r, pytest.raises(GitError):
        r.resolve("HEAD")
    assert not marker.exists()


def test_git_gets_none_of_the_callers_secrets(repo: GitRepo, monkeypatch) -> None:
    from utakata.git import _env

    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("GIT_DIR", "/elsewhere")
    env = _env()
    assert "GITHUB_TOKEN" not in env and "GIT_DIR" not in env
    assert env["GIT_NO_LAZY_FETCH"] == "1" and "PATH" in env


def test_blame_ignore_revs_from_config_are_cleared_or_explained(repo: GitRepo) -> None:
    repo.commit({"a.py": "base\n"})
    repo.git("checkout", "-q", "-b", "side")
    side = repo.commit({"b.py": "agent\n"}, author=AGENT)
    repo.git("checkout", "-q", "main")
    repo.commit({"c.py": "c\n"})
    repo.git("merge", "-q", "--no-ff", "--no-edit", "side")
    (repo.path / ".ignore-revs").write_text(f"{side}\n")
    repo.git("config", "blame.ignoreRevsFile", ".ignore-revs")
    records, _ = run(repo)
    assert any(r.origin == side for r in records)  # the listed revision still gets its line
    repo.git("config", "blame.ignoreRevsFile", ".missing")
    with pytest.raises(GitError, match="ignoreRevsFile"):
        run(repo)


def test_a_parent_line_after_the_author_is_not_a_parent(repo: GitRepo) -> None:
    first = repo.commit({"a.py": "x\n"})
    tree = repo.git("rev-parse", "HEAD^{tree}").strip()
    raw = (
        f"tree {tree}\nauthor A <a@x> 1 +0000\ncommitter A <a@x> 1 +0000\n"
        f"parent {first}\nparent \xff\n\nodd\n"
    )
    odd = (
        subprocess.run(
            [
                real_git(),
                "-C",
                str(repo.path),
                "hash-object",
                "-t",
                "commit",
                "--literally",
                "-w",
                "--stdin",
            ],
            input=raw.encode("latin-1"),
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )
    with Repo(repo.path) as r:
        commit = r.commit(odd)
    assert commit.parents == ()


def test_an_oversized_change_is_never_diffed(repo: GitRepo, monkeypatch) -> None:
    repo.commit({"a.py": "small\n"})
    repo.commit({"a.py": "small\n" + "x\n" * 300_000})
    sizes: list[int] = []
    original = Repo.run

    def recording(self, *args, **kw):
        out = original(self, *args, **kw)
        sizes.append(len(out))
        return out

    monkeypatch.setattr(Repo, "run", recording)
    records, _ = run(repo, max_blob=64 * 1024)
    assert [r.how for r in records] == ["unobserved"]
    assert max(sizes) < 10_000
