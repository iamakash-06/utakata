"""Turn replayed line records into the comparison: agent lines against person lines.

Each record's origin commit decides its class with the shared identity rules. The comparison
window starts at the first agent line to land, unless the caller sets one, so person lines from
before agents arrived do not set the baseline. With `same_files`, only files where both classes
had lines born in the window count, because some files are rewritten whoever writes them.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

from utakata.attribution import Rules, reason
from utakata.git import Repo
from utakata.replay import Record, Replay
from utakata.survival import (
    Bootstrap,
    Counts,
    Curve,
    Difference,
    bootstrap,
    difference,
    hours,
    kaplan_meier,
)

AGENT = "agent"
PERSON = "person"
MIXED = "mixed"
CLASSES = (AGENT, PERSON)
DAYS = (14, 30, 90, 365)
BOOTSTRAP_DAYS = (14, 90)


@dataclass(frozen=True)
class Group:
    name: str
    lines: int
    commits: int
    deaths: int
    curve: Curve
    interval: Bootstrap | None
    killed_by: dict[str, int]  # class of the commit that removed the line -> lines
    how: dict[str, int]  # replaced, deleted
    landed: int | None  # median landing time of the group's lines
    clusters: tuple[Counts, ...] = ()


@dataclass(frozen=True)
class Analysis:
    head: str
    head_time: int
    mainline: int
    merges: int
    since: int | None
    until: int | None
    window_default: bool
    same_files: bool
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    files: int
    groups: dict[str, Group]
    skewed: int  # lines whose clock ran backwards, clamped to zero age
    unobserved: int  # lines censored because their file became unreadable
    gap: Difference | None = None  # agent minus person
    agent_reasons: dict[str, int] = field(default_factory=dict)


class Classifier:
    """Agent or person for a commit, and for the commit that removed a line."""

    def __init__(self, repo: Repo, rules: Rules) -> None:
        self.repo = repo
        self.rules = rules
        self._cls: dict[str, str] = {}
        self._killer: dict[str, str] = {}
        self.reasons: Counter[str] = Counter()

    def of(self, sha: str) -> str:
        cached = self._cls.get(sha)
        if cached is not None:
            return cached
        why = reason(self.repo.commit(sha), self.rules)
        result = AGENT if why else PERSON
        if why:
            self.reasons[why.split(" ")[0]] += 1
        self._cls[sha] = result
        return result

    def killer(self, sha: str) -> str:
        """A merge removes lines on behalf of the branch it merged: agent, person or mixed."""
        cached = self._killer.get(sha)
        if cached is not None:
            return cached
        if len(self.repo.commit(sha).parents) > 1:
            side = {self.of(c) for c in self.repo.side_commits(sha)}
            result = side.pop() if len(side) == 1 else (MIXED if side else self.of(sha))
        else:
            result = self.of(sha)
        self._killer[sha] = result
        return result


def _group(name: str, records: list[Record], classify: Classifier, resamples: int, seed: int):
    clusters: dict[str, Counter[tuple[int, bool]]] = defaultdict(Counter)
    killed: Counter[str] = Counter()
    how: Counter[str] = Counter()
    for rec in records:
        age, _ = hours(rec.born, rec.ended)
        clusters[rec.origin][(age, rec.died)] += 1
        if rec.died and rec.killer is not None:
            killed[classify.killer(rec.killer)] += 1
            how[rec.how] += 1
    merged: Counter[tuple[int, bool]] = Counter()
    for cluster in clusters.values():
        merged.update(cluster)
    ordered: list[Counts] = [clusters[k] for k in sorted(clusters)]
    births = sorted(r.born for r in records)
    return Group(
        name=name,
        lines=len(records),
        commits=len(clusters),
        deaths=sum(1 for r in records if r.died),
        curve=kaplan_meier(merged),
        interval=bootstrap(ordered, BOOTSTRAP_DAYS, resamples, seed),
        killed_by=dict(killed),
        how=dict(how),
        landed=births[len(births) // 2] if births else None,
        clusters=tuple(ordered),
    )


def analyse(
    replayed: Replay,
    repo: Repo,
    rules: Rules | None = None,
    *,
    since: int | None = None,
    until: int | None = None,
    same_files: bool = False,
    include: Sequence[str] = (),
    exclude: Sequence[str] = (),
    resamples: int = 200,
    seed: int = 0,
) -> Analysis:
    classify = Classifier(repo, rules or Rules.default())
    by_class: dict[str, list[Record]] = {c: [] for c in CLASSES}
    for rec in replayed.records:
        by_class[classify.of(rec.origin)].append(rec)

    def in_scope(rec: Record) -> bool:
        if include and not any(fnmatchcase(rec.path, g) for g in include):
            return False
        return not any(fnmatchcase(rec.path, g) for g in exclude)

    for c in CLASSES:
        by_class[c] = [r for r in by_class[c] if in_scope(r)]
    window_default = since is None
    if since is None and by_class[AGENT]:
        since = min(r.born for r in by_class[AGENT])
    for c in CLASSES:
        by_class[c] = [
            r
            for r in by_class[c]
            if (since is None or r.born >= since) and (until is None or r.born <= until)
        ]
    if same_files:
        paths = {c: {r.path for r in by_class[c]} for c in CLASSES}
        shared = paths[AGENT] & paths[PERSON]
        for c in CLASSES:
            by_class[c] = [r for r in by_class[c] if r.path in shared]
    kept = [r for c in CLASSES for r in by_class[c]]
    groups = {c: _group(c, by_class[c], classify, resamples, seed) for c in CLASSES}
    return Analysis(
        head=replayed.head,
        head_time=replayed.head_time,
        mainline=len(replayed.mainline),
        merges=replayed.merges,
        since=since,
        until=until,
        window_default=window_default,
        same_files=same_files,
        include=tuple(include),
        exclude=tuple(exclude),
        files=len({r.path for r in kept}),
        groups=groups,
        skewed=sum(1 for r in kept if r.ended < r.born),
        unobserved=sum(1 for r in kept if r.how == "unobserved"),
        gap=difference(
            groups[AGENT].clusters, groups[PERSON].clusters, BOOTSTRAP_DAYS, resamples, seed + 1
        ),
        agent_reasons=dict(classify.reasons),
    )
