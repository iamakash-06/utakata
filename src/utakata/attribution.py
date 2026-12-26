"""Decide whether a commit was written by a coding agent.

Only what the commit itself says counts: its author, its trailers and its message. The identity
rules are copied from `unread` (projects/unread/src/unread/attribution.py on build/unread,
25 Dec 2026), as `thalaiyatti` also does, so the three tools agree on who is an agent: "Devin AI"
is an agent and "Devin Smith" is a person. Change them in all three places.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from utakata.git import Commit

# First words of the display names coding agents use as an author or co-author.
AGENT_NAMES = (
    "claude",
    "copilot",
    "cursor",
    "devin",
    "codex",
    "gemini",
    "aider",
    "jules",
    "windsurf",
    "cline",
    "amp",
    "openhands",
    "sweep",
)
# Words that may follow an agent's name in its display name ("Claude Opus 4.5", "Devin AI").
# Anything else ("Devin Smith") means a person who shares the name.
_NAME_SUFFIXES = frozenset(
    {
        "ai",
        "agent",
        "code",
        "bot",
        "assist",
        "assistant",
        "opus",
        "sonnet",
        "haiku",
        "fable",
        "coding",
        "swe",
        "cli",
    }
)
_AGENT_EMAILS = frozenset(
    {
        "noreply@anthropic.com",
        "cursoragent@cursor.com",
        "amp@ampcode.com",
        "openhands@all-hands.dev",
        # aider's own co-author addresses.
        "aider@aider.chat",
        "noreply@aider.chat",
        "noreply@aider.dev",
    }
)
# A trailing bracketed model name: "aider (gpt-5)", "Claude Opus 4.6 (1M context)".
_BRACKETED = re.compile(r"^(?P<base>.*?\S)\s*\([^()]*\)\s*$")

# Bracket text that reads as a model rather than pronouns or a team: "gpt-5", "o3", "sonnet",
# "1M context". "she/her", "QA" and "Platform team" do not.
_MODEL_WORDS = frozenset(
    {
        "gpt",
        "sonnet",
        "opus",
        "haiku",
        "fable",
        "gemini",
        "claude",
        "codex",
        "context",
        "llama",
        "deepseek",
        "mistral",
        "qwen",
        "grok",
    }
)


def _looks_like_model(text: str) -> bool:
    if re.search(r"[0-9]", text):
        return True
    return any(w in _MODEL_WORDS for w in re.split(r"[^a-z]+", text.lower()))


_TRAILER = re.compile(r"^co-authored-by:\s*(?P<who>.+)$", re.IGNORECASE | re.MULTILINE)
_IDENTITY = re.compile(r"^(?P<name>[^<]*?)\s*(?:<(?P<email>[^>]*)>)?\s*$")
# The line agents add to a message, on its own line: "🤖 Generated with [Claude Code](...)".
_GENERATED = re.compile(
    r"^\W{0,3}generated (?:with|by) \[?(?:claude code|codex|cursor|copilot)\b",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class Rules:
    """How to recognise an agent commit. `default()` covers the common signals."""

    agent_names: tuple[str, ...] = AGENT_NAMES
    extra_authors: tuple[str, ...] = ()  # exact author emails or names that are agents
    message_patterns: tuple[str, ...] = ()  # regexes matched against the whole message
    agent_commits: frozenset[str] = field(default_factory=frozenset)  # hash prefixes
    _compiled: tuple[re.Pattern[str], ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        compiled = tuple(re.compile(p, re.IGNORECASE | re.MULTILINE) for p in self.message_patterns)
        object.__setattr__(self, "_compiled", compiled)

    @classmethod
    def default(cls) -> Rules:
        return cls()


def is_agent_identity(name: str, email: str, names: tuple[str, ...] = AGENT_NAMES) -> bool:
    """True for the identities agents commit or co-author under, and not for people.

    Matches a known agent email, a bot account named after an agent, or a display name that is
    an agent's name optionally followed by model words or a model in brackets. "Devin AI" and
    "aider (gpt-5)" count; "Devin Smith", "Devin Smith (QA)" and "Jules (she/her)" do not.
    """
    email = email.strip().lower()
    if email in _AGENT_EMAILS:
        return True
    account = f"{name} {email}".lower()
    if "[bot]" in account:
        return any(agent in re.split(r"[^a-z0-9]+", account) for agent in names)
    bracketed = _BRACKETED.match(name)
    if bracketed:
        # An agent's name followed only by a model in brackets is the agent ("aider (gpt-5)"),
        # but not a person's first name with pronouns or a team ("Jules (she/her)").
        base = re.findall(r"[a-z0-9.]+", bracketed["base"].lower())
        model = name[len(bracketed["base"]) :]
        if len(base) == 1 and base[0] in names and _looks_like_model(model):
            return True
        name = bracketed["base"]
    words = re.findall(r"[a-z0-9.]+", name.lower())
    if not words or words[0] not in names:
        return False
    if len(words) == 1:
        # A bare "Devin" or "Claude" could be a person, unless it is GitHub's account address
        # for that agent ("...+Copilot@users.noreply.github.com").
        local, _, domain = email.partition("@")
        return domain == "users.noreply.github.com" and local.split("+")[-1] == words[0]
    return all(w in _NAME_SUFFIXES or re.fullmatch(r"[0-9.]+", w) for w in words[1:])


def reason(commit: Commit, rules: Rules) -> str | None:
    """Why `commit` counts as agent-written, or None if it does not."""
    if any(commit.sha.startswith(prefix) for prefix in rules.agent_commits):
        return "listed in config"
    if commit.author_email in rules.extra_authors or commit.author_name in rules.extra_authors:
        return f"author {commit.author_name}"
    if is_agent_identity(commit.author_name, commit.author_email, rules.agent_names):
        return f"author {commit.author_name}"
    if commit.author_name.lower().endswith("(aider)"):
        return "aider author"
    for match in _TRAILER.finditer(commit.message):
        who = _IDENTITY.match(match.group("who").strip())
        if who and is_agent_identity(who["name"], who["email"] or "", rules.agent_names):
            return f"co-author {who['name']}"
    if _GENERATED.search(commit.message):
        return "generated-with line"
    for pattern in rules._compiled:
        if pattern.search(commit.message):
            return f"message matches {pattern.pattern}"
    return None


def agent_commits(commits: list[Commit], rules: Rules) -> dict[str, str]:
    """Map each agent commit's hash to the reason it counts."""
    found = {}
    for commit in commits:
        why = reason(commit, rules)
        if why is not None:
            found[commit.sha] = why
    return found
