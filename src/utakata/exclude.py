"""Which files' lines count.

A lockfile regenerated on every dependency bump would dominate both survival curves, so
lockfiles, generated files and vendored code are left out. The path rules are copied from
`thalaiyatti` (projects/thalaiyatti/src/thalaiyatti/exclude.py on build/thalaiyatti, 25 Dec 2026)
so the tools agree on what counts. Only regular files are read: symlinks and submodules are not
code anyone wrote line by line.
"""

from __future__ import annotations

from pathlib import PurePosixPath

LOCKFILES = frozenset(
    {
        "package-lock.json",
        "npm-shrinkwrap.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "bun.lock",
        "bun.lockb",
        "uv.lock",
        "poetry.lock",
        "Pipfile.lock",
        "pdm.lock",
        "Cargo.lock",
        "go.sum",
        "Gemfile.lock",
        "composer.lock",
        "mix.lock",
        "Podfile.lock",
        "packages.lock.json",
        "flake.lock",
        "pubspec.lock",
        "gradle.lockfile",
    }
)
GENERATED_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".js.map",
    ".css.map",
    ".pb.go",
    "_pb2.py",
    "_pb2.pyi",
    "_pb2_grpc.py",
    ".pb.cc",
    ".pb.h",
    ".g.dart",
    ".freezed.dart",
    ".snap",
)
GENERATED_DIRS = frozenset({"__snapshots__", "dist", "__generated__"})
VENDORED_DIRS = frozenset({"vendor", "node_modules", "third_party", "_vendor"})
REGULAR_MODES = frozenset({"100644", "100755"})


def excluded_reason(path: str) -> str | None:
    """Why lines in this path do not count, or None if they do."""
    parts = PurePosixPath(path)
    folders = set(parts.parts[:-1])
    if parts.name in LOCKFILES:
        return "lockfile"
    if folders & VENDORED_DIRS:
        return "vendored"
    if folders & GENERATED_DIRS or ".generated." in parts.name:
        return "generated"
    if parts.name.endswith(GENERATED_SUFFIXES):
        return "generated"
    return None


def is_regular(mode: str) -> bool:
    """A regular file, as opposed to a symlink (120000), a submodule (160000) or nothing."""
    return mode in REGULAR_MODES


def counts(line: bytes) -> bool:
    """Blank lines are kept for alignment but not counted."""
    return bool(line.strip())
