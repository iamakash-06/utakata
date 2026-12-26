"""The only module that runs git. Every call is an argument list, never a shell string.

utakata runs git on repositories it did not make, so every call is hardened: the system and
global config are not read, `core.fsmonitor` is off, diff and blame never run an external diff
command or a textconv filter, git never fetches a missing object (a partial clone's lazy fetch
would run the repository's own `core.sshCommand`), a bare repository hidden inside a working
tree is never used, and git gets only the few environment variables it needs, so a token in the
caller's environment cannot reach anything git starts.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

# Blobs larger than this are not read; their lines are censored (see replay.py).
MAX_BLOB = 2 * 1024 * 1024
_SHA = re.compile(rb"[0-9a-f]{40}|[0-9a-f]{64}")
_HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_IDENT = re.compile(r"^(?P<name>.*?) <(?P<email>[^>]*)> (?P<time>-?\d+)(?: [+-]\d{4})?$")
_SAFE = (
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.quotepath=off",
    "-c",
    "diff.external=",
    "-c",
    "log.showSignature=false",
    "-c",
    "protocol.allow=never",
    "-c",
    "safe.bareRepository=explicit",
)
# Only these pass through from the caller's environment.
_KEEP = ("PATH", "HOME", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "GIT_EXEC_PATH")


class GitError(RuntimeError):
    """git failed, or the input could not be a revision."""


@dataclass(frozen=True, slots=True)
class Commit:
    sha: str
    parents: tuple[str, ...]
    author_name: str
    author_email: str
    committed_at: int  # Unix seconds, committer time
    message: str


@dataclass(frozen=True, slots=True)
class Change:
    """One entry of `git diff-tree --raw`: a file added, deleted, modified, renamed or retyped."""

    status: str  # A, D, M, R, T
    old_mode: str
    new_mode: str
    old_oid: str
    new_oid: str
    old_path: str
    new_path: str


@dataclass(frozen=True, slots=True)
class Hunk:
    """Lines `old_start..old_start+old_count-1` replaced by the new lines at `new_start`."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    added: tuple[bytes, ...]  # the new lines, without their "+"


def _env() -> dict[str, str]:
    env = {k: os.environ[k] for k in _KEEP if k in os.environ}
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "LC_ALL": "C",
        }
    )
    return env


class Repo:
    def __init__(self, path: Path, git: str | None = None) -> None:
        git = git or shutil.which("git")
        if git is None:
            raise GitError("git is not installed")
        self._git = git
        self.path = path
        self._env = _env()
        self._cat: subprocess.Popen[bytes] | None = None
        self._check: subprocess.Popen[bytes] | None = None
        self._commits: dict[str, Commit] = {}

    # -- running -----------------------------------------------------------------------------

    def _argv(self, *args: str) -> list[str]:
        return [self._git, "-C", str(self.path), *_SAFE, *args]

    def run(self, *args: str, env: dict[str, str] | None = None) -> bytes:
        try:
            done = subprocess.run(  # noqa: S603  argument list, revisions checked by resolve()
                self._argv(*args),
                capture_output=True,
                check=False,
                timeout=600,
                env={**self._env, **(env or {})},
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitError(f"git {args[0]} could not run: {exc}") from exc
        if done.returncode != 0:
            detail = done.stderr.decode("utf-8", "replace").strip().splitlines()
            raise GitError(f"git {args[0]} failed: {detail[-1] if detail else 'no output'}")
        return done.stdout

    def close(self) -> None:
        for proc in (self._cat, self._check):
            if proc is not None:
                if proc.stdin:
                    proc.stdin.close()
                proc.wait(timeout=10)
        self._cat = self._check = None

    def __enter__(self) -> Repo:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- revisions ---------------------------------------------------------------------------

    def resolve(self, rev: str) -> str:
        """The full commit hash for `rev`, refusing anything that looks like an option."""
        if not rev or rev.startswith("-"):
            raise GitError(f"not a revision: {rev!r}")
        out = self.run("rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
        return out.decode().strip()

    def first_parent(self, head: str) -> list[str]:
        """The main line from the oldest commit to `head`. A shallow clone is refused."""
        if self.run("rev-parse", "--is-shallow-repository").strip() == b"true":
            raise GitError("this is a shallow clone; utakata needs the full history")
        out = self.run("rev-list", "--first-parent", "--reverse", head)
        return out.decode().split()

    def side_commits(self, merge: str) -> list[str]:
        """Commits a merge brought in: reachable from the merge but not from its first parent."""
        out = self.run("rev-list", "--no-merges", f"^{merge}^1", merge)
        return [sha for sha in out.decode().split() if sha != merge]

    # -- objects -----------------------------------------------------------------------------

    def _object(self, oid: str, limit: int | None = None) -> tuple[str, bytes | None]:
        """Read one object through a long-lived `cat-file --batch`; None if over `limit`."""
        if self._cat is None:
            self._cat = subprocess.Popen(  # noqa: S603  fixed argument list
                self._argv("cat-file", "--batch"),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=self._env,
            )
        cat = self._cat
        if cat.stdin is None or cat.stdout is None:  # pragma: no cover  always piped above
            raise GitError("git cat-file has no pipes")
        if not _SHA.fullmatch(oid.encode()):
            raise GitError(f"not an object id: {oid!r}")
        cat.stdin.write(oid.encode() + b"\n")
        cat.stdin.flush()
        header = cat.stdout.readline().split()
        if len(header) != 3:
            raise GitError(f"object {oid} is missing")
        kind, size = header[1].decode(), int(header[2])
        if limit is not None and size > limit:
            remaining = size + 1
            while remaining:
                chunk = cat.stdout.read(min(remaining, 1 << 20))
                if not chunk:
                    raise GitError("git cat-file stopped mid-object")
                remaining -= len(chunk)
            return kind, None
        data = cat.stdout.read(size)
        cat.stdout.read(1)
        return kind, data

    def size(self, oid: str) -> int:
        """An object's size in bytes, without reading it."""
        if not _SHA.fullmatch(oid.encode()):
            raise GitError(f"not an object id: {oid!r}")
        if self._check is None:
            self._check = subprocess.Popen(  # noqa: S603  fixed argument list
                self._argv("cat-file", "--batch-check"),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=self._env,
            )
        check = self._check
        if check.stdin is None or check.stdout is None:  # pragma: no cover  always piped above
            raise GitError("git cat-file has no pipes")
        check.stdin.write(oid.encode() + b"\n")
        check.stdin.flush()
        header = check.stdout.readline().split()
        if len(header) != 3:
            raise GitError(f"object {oid} is missing")
        return int(header[2])

    def blob(self, oid: str, limit: int = MAX_BLOB) -> bytes | None:
        """A blob's bytes, or None if it is larger than `limit`."""
        kind, data = self._object(oid, limit)
        if kind != "blob":
            raise GitError(f"{oid} is a {kind}, not a blob")
        return data

    def commit(self, sha: str) -> Commit:
        cached = self._commits.get(sha)
        if cached is not None:
            return cached
        kind, data = self._object(sha)
        if kind != "commit" or data is None:
            raise GitError(f"{sha} is not a commit")
        parsed = parse_commit(sha, data)
        self._commits[sha] = parsed
        return parsed

    # -- diffs -------------------------------------------------------------------------------

    def changes(self, parent: str | None, commit: str) -> list[Change]:
        """What changed on the main line at `commit`, with renames found."""
        if parent is None:
            args = ("diff-tree", "-r", "-z", "--raw", "--root", commit)
        else:
            args = ("diff-tree", "-r", "-z", "--raw", "-M", parent, commit)
        return parse_raw(self.run(*args))

    def patches(
        self,
        parent: str | None,
        commit: str,
        *,
        ignore_space: bool = True,
        max_blob: int = MAX_BLOB,
    ) -> dict[tuple[str, str], list[Hunk] | None]:
        """Hunks for every modified or renamed file at `commit`, keyed by (old oid, new oid).

        One git call per commit rather than one per file. A pair git leaves out had only
        whitespace changes (with `ignore_space`); None means git called the change binary.
        """
        if parent is None:
            return {}
        # Above core.bigFileThreshold git calls a file binary without diffing it, so an
        # oversized blob is never diffed or held in memory.
        args = ["-c", f"core.bigFileThreshold={max_blob}"]
        args += ["diff-tree", "-r", "-p", "-U0", "-M", "--full-index", "--diff-filter=MR"]
        args += ["--no-color", "--no-ext-diff", "--no-textconv"]
        if ignore_space:
            args.append("-w")
        return parse_patch(self.run(*args, parent, commit))

    def blame(self, commit: str, path: str, ranges: list[tuple[int, int]]) -> dict[int, str]:
        """Origin commit of each line in `ranges` (1-based, inclusive) of `path` at `commit`."""
        if not ranges:
            return {}
        # An empty --ignore-revs-file clears any list the repository's config sets, so a
        # repository cannot shift who wrote a line by listing revisions for blame to skip.
        args = ["blame", "--porcelain", "-w", "--no-textconv", "--ignore-revs-file="]
        for start, end in ranges:
            args += ["-L", f"{start},{end}"]
        try:
            return parse_blame(self.run(*args, commit, "--", path))
        except GitError as exc:
            if "object name list" in str(exc):
                raise GitError(
                    "this repository's git config names a blame.ignoreRevsFile that does not "
                    "exist; create the file or remove the setting"
                ) from exc
            raise


# -- parsers (pure, tested directly) ---------------------------------------------------------


def _decode(raw: bytes) -> str:
    return raw.decode("utf-8", "replace")


def parse_commit(sha: str, data: bytes) -> Commit:
    head, _, body = data.partition(b"\n\n")
    parents: list[str] = []
    author = ("", "")
    committed = 0
    in_parents = True
    for line in head.split(b"\n"):
        key, _, value = line.partition(b" ")
        if key == b"parent" and in_parents:
            # git reads parents only straight after the tree line; a later one is ignored.
            parents.append(value.decode("ascii", "replace"))
            continue
        if key != b"tree":
            in_parents = False
        if key == b"parent":
            continue
        elif key in (b"author", b"committer"):
            match = _IDENT.match(_decode(value))
            if match is None:
                continue
            if key == b"author":
                author = (match["name"], match["email"])
            else:
                committed = int(match["time"])
    return Commit(sha, tuple(parents), author[0], author[1], committed, _decode(body))


def parse_raw(out: bytes) -> list[Change]:
    """Parse `git diff-tree -r -z --raw` output."""
    fields = out.split(b"\0")
    changes = []
    i = 0
    while i < len(fields) and fields[i]:
        meta = fields[i]
        if _SHA.fullmatch(meta):  # diff-tree --root prints the commit id first
            i += 1
            continue
        parts = meta.lstrip(b":").split(b" ")
        if len(parts) != 5:
            raise GitError(f"unexpected diff-tree line: {meta[:80]!r}")
        old_mode, new_mode, old_oid, new_oid, status = (p.decode() for p in parts)
        kind = status[0]
        old_path = fields[i + 1].decode("utf-8", "surrogateescape")
        if kind in "RC":
            new_path = fields[i + 2].decode("utf-8", "surrogateescape")
            i += 3
        else:
            new_path = old_path
            i += 2
        changes.append(Change(kind, old_mode, new_mode, old_oid, new_oid, old_path, new_path))
    return changes


_INDEX = re.compile(rb"^index ([0-9a-f]+)\.\.([0-9a-f]+)")


def parse_patch(out: bytes) -> dict[tuple[str, str], list[Hunk] | None]:
    """Split `git diff-tree -p --full-index` output into hunks per (old oid, new oid)."""
    result: dict[tuple[str, str], list[Hunk] | None] = {}
    section: list[bytes] = []

    def flush() -> None:
        pair = None
        for line in section:
            if line.startswith(b"@@"):
                break
            match = _INDEX.match(line)
            if match:
                pair = (match[1].decode(), match[2].decode())
        if pair is not None:
            result[pair] = parse_hunks(b"\n".join(section))

    for line in _lines(out):
        if line.startswith(b"diff --git "):
            flush()
            section = []
        section.append(line)
    flush()
    return result


def parse_hunks(out: bytes) -> list[Hunk] | None:
    hunks: list[Hunk] = []
    current: tuple[int, int, int, int] | None = None
    added: list[bytes] = []
    for line in _lines(out):
        if line.startswith(b"@@"):
            if current is not None:
                hunks.append(Hunk(*current, tuple(added)))
            match = _HUNK.match(line)
            if match is None:
                raise GitError(f"unexpected hunk header: {line[:80]!r}")
            a, b, c, d = match.groups()
            current = (int(a), 1 if b is None else int(b), int(c), 1 if d is None else int(d))
            added = []
        elif current is None:
            if line.startswith(b"Binary files ") or line.startswith(b"GIT binary patch"):
                return None
        elif line.startswith(b"+"):
            added.append(line[1:])
    if current is not None:
        hunks.append(Hunk(*current, tuple(added)))
    return hunks


def parse_blame(out: bytes) -> dict[int, str]:
    """Map each final line number to its origin commit from `git blame --porcelain`.

    Each line's entry is a header (`<sha> <orig> <final> [<count>]`), then metadata, then the
    line itself after a tab. Only the first line of an entry is a header, so a metadata line that
    happens to look like one (`previous <sha> 12` for a file named 12) is never read as one.
    """
    origins: dict[int, str] = {}
    expect_header = True
    for line in _lines(out):
        if line.startswith(b"\t"):
            expect_header = True
            continue
        if not expect_header or not line:
            continue
        expect_header = False
        parts = line.split(b" ")
        if len(parts) not in (3, 4) or not _SHA.fullmatch(parts[0]) or not parts[2].isdigit():
            raise GitError(f"unexpected blame header: {line[:80]!r}")
        origins[int(parts[2])] = parts[0].decode()
    return origins


def _lines(out: bytes) -> Iterator[bytes]:
    yield from out.split(b"\n")


def split_lines(data: bytes) -> list[bytes]:
    """A file's lines as git counts them: a final line without a newline still counts."""
    if not data:
        return []
    lines = data.split(b"\n")
    if data.endswith(b"\n"):
        lines.pop()
    return lines
