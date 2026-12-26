"""Replay the main line and record when every line was born and when it died.

For each first-parent commit, every changed file is diffed from its old blob to its new blob and
the hunks are applied to the file's list of lines: removed lines die (killed by that commit),
added lines are born. A line's birth is the commit that landed it on the main line; for a merge,
`git blame` at the merge names the commit on the merged branch that wrote it. Lines in a file
utakata can no longer read (a symlink, a binary or oversized blob, an excluded path) are
censored, not killed: we stopped seeing them, we did not see them die.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from utakata.exclude import counts, excluded_reason, is_regular
from utakata.git import MAX_BLOB, Change, GitError, Hunk, Repo, split_lines


@dataclass(slots=True)
class Line:
    origin: str  # commit that wrote the line
    born: int  # landing time on the main line, Unix seconds
    path: str  # path when it was born
    counted: bool


@dataclass(frozen=True, slots=True)
class Record:
    """One counted line: when it landed, and when it died or stopped being observed."""

    origin: str
    path: str
    born: int
    ended: int
    died: bool
    killer: str | None  # the main-line commit that removed it
    how: str  # replaced, deleted, alive (still at HEAD) or unobserved


@dataclass
class Replay:
    head: str
    head_time: int
    mainline: list[str]
    records: list[Record] = field(default_factory=list)
    files: dict[str, list[Line]] = field(default_factory=dict)  # tracked files at HEAD
    merges: int = 0
    unobserved_files: int = 0


def is_binary(data: bytes) -> bool:
    """git's own test: a NUL byte in the first 8000 bytes."""
    return b"\0" in data[:8000]


class _Replayer:
    def __init__(self, repo: Repo, ignore_space: bool, max_blob: int) -> None:
        self.repo = repo
        self.ignore_space = ignore_space
        self.max_blob = max_blob
        self.files: dict[str, list[Line]] = {}
        self.records: list[Record] = []
        self.unobserved_files = 0
        self.patches: dict[tuple[str, str], list[Hunk] | None] = {}

    def _end(self, lines: list[Line], at: int, *, died: bool, killer: str | None, how: str):
        for line in lines:
            if line.counted:
                self.records.append(
                    Record(line.origin, line.path, line.born, at, died, killer, how)
                )

    def _censor(self, lines: list[Line] | None, at: int) -> None:
        if lines:
            self.unobserved_files += 1
            self._end(lines, at, died=False, killer=None, how="unobserved")

    def commit(self, sha: str, parent: str | None, merge: bool, at: int) -> None:
        changes = self.repo.changes(parent, sha)
        self.patches = self.repo.patches(
            parent, sha, ignore_space=self.ignore_space, max_blob=self.max_blob
        )
        # Take every old file out first, so a new file at a renamed file's old path in the same
        # commit cannot be mistaken for the renamed file.
        olds = [None if c.status == "A" else self.files.pop(c.old_path, None) for c in changes]
        blame: list[tuple[str, list[tuple[int, int]], list[Line]]] = []
        for change, old in zip(changes, olds, strict=True):
            born = self._apply(change, old, sha, at)
            if merge and born is not None and born[1]:
                blame.append((change.new_path, born[0], born[1]))
        for path, ranges, lines in blame:
            origins = self.repo.blame(sha, path, ranges)
            positions = [n for start, end in ranges for n in range(start, end + 1)]
            for n, line in zip(positions, lines, strict=True):
                line.origin = origins.get(n, sha)

    def _readable(self, change: Change) -> bool:
        return is_regular(change.new_mode) and excluded_reason(change.new_path) is None

    def _apply(
        self, change: Change, old: list[Line] | None, sha: str, at: int
    ) -> tuple[list[tuple[int, int]], list[Line]] | None:
        """Apply one file change; return the new lines' positions and lines, for blame."""
        if change.status == "D":
            if old:
                self._end(old, at, died=True, killer=sha, how="deleted")
            return None
        if not self._readable(change):
            self._censor(old, at)
            return None
        if old is not None and change.old_oid == change.new_oid:
            self.files[change.new_path] = old
            return None
        if self.repo.size(change.new_oid) > self.max_blob:
            self._censor(old, at)
            return None
        if old is None:
            return self._add(change, sha, at)
        pair = (change.old_oid, change.new_oid)
        if pair not in self.patches and not self.ignore_space:
            raise GitError(f"git gave no patch for {change.new_path}")
        hunks = self.patches.get(pair, [])
        if hunks is None:
            self._censor(old, at)
            return None
        lines, ranges, born = self._patch(old, hunks, change.new_path, sha, at)
        self.files[change.new_path] = lines
        return ranges, born

    def _add(self, change: Change, sha: str, at: int) -> tuple[list[tuple[int, int]], list[Line]]:
        data = self.repo.blob(change.new_oid, self.max_blob)
        if data is None or is_binary(data):
            return [], []
        # A file that existed but was not tracked (excluded path, oversized, binary) is adopted:
        # its lines are followed from here, but their birth is unknown, so they do not count.
        adopted = change.status in ("M", "R")
        lines = [
            Line(sha, at, change.new_path, not adopted and counts(text))
            for text in split_lines(data)
        ]
        self.files[change.new_path] = lines
        if adopted or not lines:
            return [], []
        return [(1, len(lines))], lines

    def _patch(
        self, old: list[Line], hunks: list[Hunk], path: str, sha: str, at: int
    ) -> tuple[list[Line], list[tuple[int, int]], list[Line]]:
        result: list[Line] = []
        ranges: list[tuple[int, int]] = []
        born: list[Line] = []
        pos = 0
        for hunk in hunks:
            if len(hunk.added) != hunk.new_count:
                raise GitError(f"hunk at line {hunk.new_start} of {path} does not add up")
            cut = hunk.old_start - 1 if hunk.old_count else hunk.old_start
            if cut < pos or cut + hunk.old_count > len(old):
                raise GitError(f"hunk at line {hunk.old_start} of {path} is out of range")
            result.extend(old[pos:cut])
            how = "replaced" if hunk.new_count else "deleted"
            self._end(old[cut : cut + hunk.old_count], at, died=True, killer=sha, how=how)
            pos = cut + hunk.old_count
            new = [Line(sha, at, path, counts(text)) for text in hunk.added]
            if new:
                ranges.append((hunk.new_start, hunk.new_start + hunk.new_count - 1))
                born.extend(new)
            result.extend(new)
        result.extend(old[pos:])
        return result, ranges, born


def replay(
    repo: Repo,
    head: str,
    *,
    ignore_space: bool = True,
    max_blob: int = MAX_BLOB,
    progress: Callable[[int, int], None] | None = None,
) -> Replay:
    """Replay the first-parent history up to `head`."""
    mainline = repo.first_parent(head)
    worker = _Replayer(repo, ignore_space, max_blob)
    merges = 0
    head_time = 0
    for i, sha in enumerate(mainline):
        commit = repo.commit(sha)
        parent = commit.parents[0] if commit.parents else None
        merge = len(commit.parents) > 1
        merges += merge
        worker.commit(sha, parent, merge, commit.committed_at)
        head_time = commit.committed_at
        if progress is not None:
            progress(i + 1, len(mainline))
    for lines in worker.files.values():
        worker._end(lines, head_time, died=False, killer=None, how="alive")
    return Replay(
        head=mainline[-1] if mainline else head,
        head_time=head_time,
        mainline=mainline,
        records=worker.records,
        files=worker.files,
        merges=merges,
        unobserved_files=worker.unobserved_files,
    )
