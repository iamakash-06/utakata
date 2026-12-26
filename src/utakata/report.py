"""Reports: plain text for a terminal, JSON for machines, Markdown for a job summary.

Everything that came from the repository (paths, hashes are safe, names are not) goes through
`safety.clean()` before it is printed. Every report carries its own definitions and window, so a
number never travels without what it means.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from utakata.analysis import AGENT, CLASSES, DAYS, MIXED, PERSON, Analysis, Group
from utakata.safety import clean
from utakata.survival import Curve, Interval

DEFINITIONS = (
    "Half-life: the time by which half the lines that landed had been rewritten or deleted on "
    "the main line (Kaplan-Meier median; lines still there at HEAD count as censored, not dead). "
    "Brackets are 95% intervals from resampling whole commits. A line is agent-written when its "
    "commit's author or a Co-authored-by trailer is a known coding agent, or it carries an agent's "
    "'Generated with' line. Blank lines, lockfiles, generated and vendored files do not count. "
    "Code moved to another file counts as rewritten. This measures one repository's history; it "
    "is not a verdict on the code."
)
GITCLEAR_NOTE = (
    "GitClear's churn is the share of lines reverted or updated less than two weeks after being "
    "authored; 'gone by 14 days' here is the nearest comparison, not the same measure."
)
SCHEMA_VERSION = 1


def date(ts: int | None) -> str:
    if ts is None:
        return "-"
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d")


def days(value: float | None) -> str:
    if value is None:
        return "not reached"
    if value < 1:
        n = round(value * 24)
        return f"{n} hour" if n == 1 else f"{n} hours"
    if value < 10:
        return f"{value:.1f} days"
    return f"{value:.0f} days"


def pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.0f}%"


def _span(interval: Interval | None, fmt) -> str:
    if interval is None:
        return ""
    return f" ({fmt(interval.low)} to {fmt(interval.high)})"


def _half_life(group: Group) -> str:
    median = group.curve.median()
    text = days(median)
    if median is None and group.curve.lines:
        text = f"not reached (over {days(group.curve.follow_up)})"
    return text


def _half_life_interval(group: Group) -> str:
    if group.interval is None or group.interval.median.low is None:
        return "-"
    iv = group.interval.median
    return f"{days(iv.low)} to {days(iv.high)}"


def _alive(group: Group, day: int) -> str:
    value = group.curve.at(day)
    if value is None:
        return "-"
    text = pct(value)
    if group.interval is not None and day in group.interval.at:
        text += _span(group.interval.at[day], pct)
    return text


def _followed(group: Group, day: int) -> str:
    return f"{group.curve.at_risk(day):,}" if group.lines else "-"


# Agent and person lines that landed this far apart (median landing) mix in how fast the
# repository itself changed over time.
APART_DAYS = 180


def verdict(a: Analysis) -> str | None:
    """One plain sentence on the gap at the latest day both curves reach, or None."""
    if a.gap is None or not a.gap.at:
        return None
    day = max(a.gap.at)
    iv = a.gap.at[day]
    if iv.low is None or iv.high is None:
        return None
    span = f"{points(iv.low)} to {points(iv.high)} points"
    if iv.low > 0:
        return (
            f"At {day} days, more agent lines than person lines are still there "
            f"(95% interval for agent minus person: {span})."
        )
    if iv.high < 0:
        return (
            f"At {day} days, fewer agent lines than person lines are still there "
            f"(95% interval for agent minus person: {span})."
        )
    return (
        f"At {day} days, the 95% interval for agent minus person ({span}) includes zero, "
        "so this history does not show a difference there."
    )


def apart(a: Analysis) -> str | None:
    """A warning when the two classes landed in different periods, or None."""
    landed = [a.groups[c].landed for c in CLASSES]
    if any(t is None for t in landed):
        return None
    first, second = (t for t in landed if t is not None)
    if abs(first - second) <= APART_DAYS * 86_400:
        return None
    return (
        f"Agent and person lines landed far apart (median {date(first)} and {date(second)}), "
        "so the comparison also measures how fast the repository changed over time; "
        "--since narrows the window."
    )


def points(share: float) -> str:
    """A difference in shares as signed percentage points, with no "-0"."""
    n = round(share * 100)
    return "0" if n == 0 else f"{n:+d}"


def _gap(a: Analysis, day: int) -> str:
    if a.gap is None or day not in a.gap.at:
        return "-"
    x, y = a.groups[AGENT].curve.at(day), a.groups[PERSON].curve.at(day)
    iv = a.gap.at[day]
    if x is None or y is None or iv.low is None or iv.high is None:
        return "-"
    return f"{points(x - y)} points ({points(iv.low)} to {points(iv.high)})"


def _killed(group: Group) -> str:
    total = sum(group.killed_by.values())
    if not total:
        return "-"
    parts = [
        f"{name} {group.killed_by[name] * 100 / total:.0f}%"
        for name in (AGENT, PERSON, MIXED)
        if group.killed_by.get(name)
    ]
    return ", ".join(parts)


def _how(group: Group) -> str:
    total = sum(group.how.values())
    if not total:
        return "-"
    return ", ".join(
        f"{name} {group.how[name] * 100 / total:.0f}%"
        for name in ("replaced", "deleted")
        if group.how.get(name)
    )


def _rows(a: Analysis) -> list[tuple[str, str, str]]:
    g = a.groups
    rows = [
        ("lines", f"{g[AGENT].lines:,}", f"{g[PERSON].lines:,}"),
        ("commits", f"{g[AGENT].commits:,}", f"{g[PERSON].commits:,}"),
        ("rewritten or deleted", _died(g[AGENT]), _died(g[PERSON])),
        ("half-life", _half_life(g[AGENT]), _half_life(g[PERSON])),
        ("  95% interval", _half_life_interval(g[AGENT]), _half_life_interval(g[PERSON])),
    ]
    for d in DAYS:
        rows.append((f"still there at {d} days", _alive(g[AGENT], d), _alive(g[PERSON], d)))
    for d in DAYS:
        rows.append((f"lines followed {d} days", _followed(g[AGENT], d), _followed(g[PERSON], d)))
    for d in sorted(a.gap.at) if a.gap else ():
        rows.append((f"agent minus person at {d} days", _gap(a, d), ""))
    rows.append(("landed (median)", date(g[AGENT].landed), date(g[PERSON].landed)))
    rows.append(("removed by", _killed(g[AGENT]), _killed(g[PERSON])))
    rows.append(("how", _how(g[AGENT]), _how(g[PERSON])))
    return rows


def _died(group: Group) -> str:
    if not group.lines:
        return "-"
    return f"{group.deaths:,} ({group.deaths * 100 / group.lines:.0f}%)"


def window(a: Analysis) -> str:
    start = date(a.since)
    if a.since is None:
        start = "the first commit"
    elif a.window_default:
        start += " (the first agent line)"
    end = date(a.until) if a.until is not None else f"HEAD ({date(a.head_time)})"
    scope = "files with lines from both" if a.same_files else "all counted files"
    if a.include:
        scope += " matching " + ", ".join(clean(g, 60) for g in a.include)
    if a.exclude:
        scope += " except " + ", ".join(clean(g, 60) for g in a.exclude)
    return f"lines that landed from {start} to {end}, in {scope}"


def chart(curves: dict[str, Curve], width: int = 60, height: int = 10) -> list[str]:
    """Both curves on one grid: a for agent, p for person, * where they meet."""
    span = max((c.follow_up for c in curves.values()), default=0.0)
    if span <= 0:
        return []
    grid = [[" "] * width for _ in range(height + 1)]
    marks = {AGENT: "a", PERSON: "p"}
    for x in range(width):
        t = span * x / (width - 1)
        for name, curve in curves.items():
            value = curve.at(t)
            if value is None:
                continue
            row = height - round(value * height)
            cell = grid[row][x]
            grid[row][x] = marks[name] if cell in (" ", marks[name]) else "*"
    lines = []
    for i, row in enumerate(grid):
        label = {0: "100%", height // 2: " 50%", height: "  0%"}.get(i, "    ")
        lines.append(f"{label} |{''.join(row).rstrip()}")
    lines.append("     +" + "-" * width)
    right = f"{span:.0f} days"
    lines.append("      0" + " " * (width - len(right) - 1) + right)
    lines.append("      a agent lines, p person lines, * both; height is the share still there")
    return lines


def text(a: Analysis) -> str:
    out = [
        "utakata: how long lines last on the main line",
        f"HEAD {a.head[:10]} ({date(a.head_time)}), {a.mainline:,} commits on the main line, "
        f"{a.merges:,} {'merge' if a.merges == 1 else 'merges'}",
        f"window: {window(a)}; {a.files:,} files",
        "",
    ]
    if not a.groups[AGENT].lines:
        out.append("No agent-written lines in the window, so there is nothing to compare.")
        out.append("")
    rows = _rows(a)
    w0 = max(len(r[0]) for r in rows)
    w1 = max(len(r[1]) for r in [*rows, ("", "agent", "")])
    out.append(f"{'':<{w0}}  {'agent':<{w1}}  person")
    out.extend(f"{label:<{w0}}  {x:<{w1}}  {y}" for label, x, y in rows)
    out.append("")
    out.extend(chart({c: a.groups[c].curve for c in CLASSES if a.groups[c].lines}))
    notes = [n for n in (verdict(a), apart(a)) if n]
    if a.skewed:
        notes.append(f"{a.skewed:,} lines had a commit clock that ran backwards; aged as zero.")
    if a.unobserved:
        notes.append(
            f"{a.unobserved:,} lines stopped being observable (file became binary, too large, "
            "excluded or a symlink); counted as censored."
        )
    if notes:
        out.append("")
        out.extend(notes)
    out += ["", DEFINITIONS, GITCLEAR_NOTE]
    return "\n".join(out) + "\n"


def _interval_json(iv: Interval | None) -> dict | None:
    return None if iv is None else {"low": iv.low, "high": iv.high}


def as_dict(a: Analysis) -> dict:
    groups = {}
    for name in CLASSES:
        g = a.groups[name]
        groups[name] = {
            "lines": g.lines,
            "commits": g.commits,
            "deaths": g.deaths,
            "half_life_days": g.curve.median(),
            "half_life_interval": _interval_json(g.interval.median if g.interval else None),
            "follow_up_days": g.curve.follow_up,
            "followed": {str(d): g.curve.at_risk(d) for d in DAYS},
            "survival": {str(d): g.curve.at(d) for d in DAYS},
            "survival_interval": {
                str(d): _interval_json(iv)
                for d, iv in (g.interval.at if g.interval else {}).items()
            },
            "landed_median": g.landed,
            "killed_by": g.killed_by,
            "how": g.how,
            "curve": [[t, s] for t, s in zip(g.curve.times, g.curve.survival, strict=True)],
        }
    return {
        "schema": SCHEMA_VERSION,
        "head": a.head,
        "head_time": a.head_time,
        "mainline_commits": a.mainline,
        "merges": a.merges,
        "window": {
            "since": a.since,
            "until": a.until,
            "default": a.window_default,
            "same_files": a.same_files,
            "include": list(a.include),
            "exclude": list(a.exclude),
        },
        "files": a.files,
        "skewed_lines": a.skewed,
        "unobserved_lines": a.unobserved,
        "resamples": next(
            (g.interval.resamples for g in a.groups.values() if g.interval is not None), 0
        ),
        "groups": groups,
        "agent_minus_person": {
            str(d): _interval_json(iv) for d, iv in (a.gap.at if a.gap else {}).items()
        },
        "notes": [n for n in (verdict(a), apart(a)) if n],
        "definitions": DEFINITIONS,
    }


def as_json(a: Analysis) -> str:
    return json.dumps(as_dict(a), indent=2) + "\n"


def markdown(a: Analysis) -> str:
    out = [
        "### utakata: how long lines last",
        "",
        f"`{a.head[:10]}`, {window(a)}.",
        "",
        "| | agent | person |",
        "|---|---|---|",
    ]
    out.extend(f"| {label} | {x} | {y} |" for label, x, y in _rows(a))
    notes = [n for n in (verdict(a), apart(a)) if n]
    out += ["", *[f"{n}\n" for n in notes], DEFINITIONS, ""]
    return "\n".join(out)


_COLOURS = {AGENT: "#c2410c", PERSON: "#1d4ed8"}
_DASH = {AGENT: "", PERSON: ' stroke-dasharray="7 4"'}


def _svg(a: Analysis, width: int = 720, height: int = 340) -> str:
    left, right, top, bottom = 52, 16, 16, 40
    plot_w, plot_h = width - left - right, height - top - bottom
    curves = {c: a.groups[c].curve for c in CLASSES if a.groups[c].lines}
    span = max((c.follow_up for c in curves.values()), default=0.0) or 1.0

    def x(day: float) -> float:
        return left + plot_w * min(day, span) / span

    def y(share: float) -> float:
        return top + plot_h * (1 - share)

    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        'aria-label="Share of lines still there, by age in days">'
    ]
    for share in (0, 0.25, 0.5, 0.75, 1):
        parts.append(
            f'<line x1="{left}" x2="{width - right}" y1="{y(share):.1f}" y2="{y(share):.1f}" '
            'stroke="#e5e7eb"/>'
            f'<text x="{left - 8}" y="{y(share) + 4:.1f}" text-anchor="end">'
            f"{share * 100:.0f}%</text>"
        )
    for i in range(5):
        day = span * i / 4
        parts.append(
            f'<text x="{x(day):.1f}" y="{height - bottom + 18}" text-anchor="middle">'
            f"{day:.0f}</text>"
        )
    parts.append(
        f'<text x="{left + plot_w / 2:.1f}" y="{height - 4}" text-anchor="middle">'
        "age in days since the line landed</text>"
    )
    for name, curve in curves.items():
        d = [f"M{x(0):.1f},{y(1):.1f}"]
        for t, s in zip(curve.times, curve.survival, strict=True):
            d.append(f"H{x(t):.1f}V{y(s):.1f}")
        d.append(f"H{x(curve.follow_up):.1f}")
        parts.append(
            f'<path d="{"".join(d)}" fill="none" stroke="{_COLOURS[name]}" stroke-width="2.5"'
            f"{_DASH[name]}/>"
        )
        median = curve.median()
        if median is not None:
            parts.append(
                f'<line x1="{x(median):.1f}" x2="{x(median):.1f}" y1="{y(0.5):.1f}" '
                f'y2="{y(0):.1f}" stroke="{_COLOURS[name]}" stroke-dasharray="2 3"/>'
            )
    parts.append("</svg>")
    return "".join(parts)


def html(a: Analysis) -> str:
    """One self-contained page: no scripts, no external requests."""
    from html import escape

    rows = "".join(
        f"<tr><th>{escape(label)}</th><td>{escape(x)}</td><td>{escape(y)}</td></tr>"
        for label, x, y in _rows(a)
    )
    notes = "".join(f"<p>{escape(n)}</p>" for n in (verdict(a), apart(a)) if n)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>utakata: {escape(a.head[:10])}</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:780px;margin:2rem auto;padding:0 1rem;
color:#111827}}
h1{{font-size:1.4rem;margin:0}} .sub{{color:#4b5563;margin:.2rem 0 1.2rem}}
svg{{width:100%;height:auto;font-size:12px;fill:#374151}}
.key span{{display:inline-block;margin-right:1.2rem}}
.key i{{display:inline-block;width:28px;height:0;border-top:3px solid;vertical-align:middle;
margin-right:.4rem}}
table{{border-collapse:collapse;width:100%;margin:1rem 0}}
th,td{{text-align:left;padding:.3rem .5rem;border-bottom:1px solid #e5e7eb;font-weight:normal}}
th{{color:#4b5563}} thead th{{font-weight:600;color:#111827}}
.small{{font-size:.85rem;color:#4b5563}}
</style></head><body>
<h1>How long lines last on the main line</h1>
<p class="sub">HEAD <code>{escape(a.head[:10])}</code> ({date(a.head_time)}),
{a.mainline:,} main-line commits. Window: {escape(window(a))}; {a.files:,} files.</p>
<p class="key"><span><i style="border-color:{_COLOURS[AGENT]}"></i>agent-written lines</span>
<span><i style="border-color:{_COLOURS[PERSON]};border-top-style:dashed"></i>
person-written lines</span>
<span class="small">dotted: half-life</span></p>
{_svg(a)}
<table><thead><tr><th></th><th>agent</th><th>person</th></tr></thead><tbody>{rows}</tbody></table>
{notes}
<p class="small">{escape(DEFINITIONS)}</p>
<p class="small">{escape(GITCLEAR_NOTE)}</p>
</body></html>
"""
