from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

PERSON = ("Asha Rao", "asha@example.com")
AGENT = ("Claude", "noreply@anthropic.com")
DAY = 86_400
START = 1_750_000_000  # 15 June 2025


def real_git() -> str:
    """The git binary itself, skipping any wrapper script earlier on PATH."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(folder) / "git"
        try:
            if candidate.is_file() and candidate.read_bytes()[:4] == b"\x7fELF":
                return str(candidate)
        except OSError:
            continue
    found = shutil.which("git")
    assert found is not None
    return found


class GitRepo:
    """A throwaway repository with full control over authors and dates."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir(parents=True, exist_ok=True)
        self.when = START
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", PERSON[0])
        self.git("config", "user.email", PERSON[1])
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args: str, env: dict[str, str] | None = None) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.path), *args],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, **(env or {})},
        )
        return done.stdout

    def write(self, files: dict[str, str | bytes | None]) -> None:
        for name, text in files.items():
            target = self.path / name
            if text is None:
                self.git("rm", "-q", "--", name)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                target.write_bytes(text)
            else:
                target.write_text(text)
            self.git("add", "--", name)

    def commit(
        self,
        files: dict[str, str | bytes | None] | None = None,
        message: str = "Change code",
        *,
        author: tuple[str, str] = PERSON,
        days: float = 1,
        at: int | None = None,
    ) -> str:
        if files:
            self.write(files)
        self.when = at if at is not None else self.when + int(days * DAY)
        date = f"{self.when} +0000"
        env = {
            "GIT_AUTHOR_NAME": author[0],
            "GIT_AUTHOR_EMAIL": author[1],
            "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_DATE": date,
        }
        self.git("commit", "-q", "--allow-empty", "-m", message, env=env)
        return self.head()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> GitRepo:
    return GitRepo(tmp_path / "repo")
