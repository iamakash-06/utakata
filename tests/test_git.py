from __future__ import annotations

from pathlib import Path

import pytest
from conftest import GitRepo

from utakata.git import (
    GitError,
    Repo,
    parse_blame,
    parse_commit,
    parse_hunks,
    parse_raw,
    split_lines,
)

SHA = "a" * 40
SHB = "b" * 40


def test_parse_commit_reads_parents_author_and_committer_time() -> None:
    data = (
        f"tree {SHA}\nparent {SHA}\nparent {SHB}\n"
        "author Asha Rao <asha@example.com> 1700000000 +0530\n"
        "committer Bot <bot@example.com> 1700000500 +0000\n\nSubject\n\nBody\n"
    ).encode()
    commit = parse_commit("c" * 40, data)
    assert commit.parents == (SHA, SHB)
    assert (commit.author_name, commit.author_email) == ("Asha Rao", "asha@example.com")
    assert commit.committed_at == 1700000500
    assert commit.message == "Subject\n\nBody\n"


def test_parse_commit_survives_bad_bytes_and_a_forged_header_in_the_body() -> None:
    data = (
        b"tree " + SHA.encode() + b"\nauthor \xff\x1b[31mEve <e@x> 5 +0000\n"
        b"committer Eve <e@x> 9 +0000\n\nparent " + SHB.encode() + b"\n"
    )
    commit = parse_commit("c" * 40, data)
    assert commit.parents == ()  # a "parent" line in the message is not a header
    assert "\x1b" in commit.author_name  # kept as is; the report cleans it
    assert commit.committed_at == 9


def test_parse_raw_handles_renames_and_odd_paths() -> None:
    out = (
        b":100644 100644 " + SHA.encode() + b" " + SHB.encode() + b" M\0a b.py\0"
        b":100644 100644 " + SHA.encode() + b" " + SHA.encode() + b" R100\0old\nname\0new\tname\0"
        b":000000 120000 " + b"0" * 40 + b" " + SHB.encode() + b" A\0link\0"
    )
    changes = parse_raw(out)
    assert [(c.status, c.old_path, c.new_path) for c in changes] == [
        ("M", "a b.py", "a b.py"),
        ("R", "old\nname", "new\tname"),
        ("A", "link", "link"),
    ]
    assert changes[2].new_mode == "120000"


def test_parse_raw_skips_the_root_commit_id_and_refuses_garbage() -> None:
    out = SHA.encode() + b"\0:000000 100644 " + b"0" * 40 + b" " + SHB.encode() + b" A\0f\0"
    assert [c.new_path for c in parse_raw(out)] == ["f"]
    with pytest.raises(GitError):
        parse_raw(b":bogus\0f\0")


def test_parse_hunks_counts_and_binary() -> None:
    out = (
        b"diff --git a/x b/y\nindex 1..2\n--- a/x\n+++ b/y\n@@ -1 +1,2 @@\n-a\n+b\n+c\n"
        b"@@ -5,0 +7 @@\n+d\n\\ No newline at end of file\n"
    )
    hunks = parse_hunks(out)
    assert hunks is not None
    assert [(h.old_start, h.old_count, h.new_start, h.new_count) for h in hunks] == [
        (1, 1, 1, 2),
        (5, 0, 7, 1),
    ]
    assert hunks[0].added == (b"b", b"c")
    assert parse_hunks(b"diff --git a/x b/y\nBinary files a/x and b/y differ\n") is None
    with pytest.raises(GitError):
        parse_hunks(b"@@ nonsense @@\n")


def test_parse_hunks_does_not_read_a_plus_line_before_any_hunk() -> None:
    assert parse_hunks(b"+++ b/x\n+not a line\n") == []


def test_parse_blame_ignores_metadata_that_looks_like_a_header() -> None:
    out = (
        f"{SHA} 1 1 2\nauthor A\nprevious {SHB} 2\nfilename 2\n\tone\n"
        f"{SHA} 2 2\n\ttwo\n{SHB} 9 3 1\nfilename x\n\tthree\n"
    ).encode()
    assert parse_blame(out) == {1: SHA, 2: SHA, 3: SHB}
    with pytest.raises(GitError):
        parse_blame(b"not a header\n\tx\n")


def test_split_lines_matches_git() -> None:
    assert split_lines(b"") == []
    assert split_lines(b"a\nb\n") == [b"a", b"b"]
    assert split_lines(b"a\nb") == [b"a", b"b"]
    assert split_lines(b"\n") == [b""]


def test_resolve_refuses_options_and_missing_revisions(repo: GitRepo) -> None:
    sha = repo.commit({"a.py": "x\n"})
    with Repo(repo.path) as r:
        assert r.resolve("HEAD") == sha
        for bad in ("--output=/tmp/x", "", "nope"):
            with pytest.raises(GitError):
                r.resolve(bad)


def test_objects_and_size_cap(repo: GitRepo) -> None:
    repo.commit({"big.txt": "x" * 5000, "small.txt": "hi\n"})
    with Repo(repo.path) as r:
        tree = r.run("ls-tree", "HEAD").decode().split("\n")
        oids = {line.split("\t")[1]: line.split()[2] for line in tree if line}
        assert r.blob(oids["big.txt"], limit=100) is None
        assert r.blob(oids["small.txt"]) == b"hi\n"  # the stream is still in step after a skip
        assert r.size(oids["big.txt"]) == 5000
        with pytest.raises(GitError):
            r.blob(r.resolve("HEAD"))
        with pytest.raises(GitError):
            r.size("not-an-id")
        with pytest.raises(GitError):
            r.blob("c" * 40)
        with pytest.raises(GitError):
            r.commit(oids["small.txt"])


def test_run_reports_git_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(GitError, match="failed"):
        Repo(tmp_path).run("rev-parse", "HEAD")
    monkeypatch.setattr("utakata.git.shutil.which", lambda _: None)
    with pytest.raises(GitError, match="not installed"):
        Repo(tmp_path)


def test_side_commits_of_a_merge(repo: GitRepo) -> None:
    repo.commit({"a.py": "x\n"})
    repo.git("checkout", "-q", "-b", "side")
    one = repo.commit({"b.py": "y\n"})
    two = repo.commit({"b.py": "z\n"})
    repo.git("checkout", "-q", "main")
    repo.commit({"c.py": "w\n"})
    repo.git("merge", "-q", "--no-edit", "side")
    with Repo(repo.path) as r:
        assert set(r.side_commits(repo.head())) == {one, two}


def test_shallow_clones_are_refused(repo: GitRepo, tmp_path: Path) -> None:
    repo.commit({"a.py": "x\n"})
    repo.commit({"a.py": "y\n"})
    shallow = tmp_path / "shallow"
    repo.git("clone", "-q", "--depth", "1", f"file://{repo.path}", str(shallow))
    with Repo(shallow) as r, pytest.raises(GitError, match="shallow"):
        r.first_parent(r.resolve("HEAD"))
