from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from conftest import AGENT, GitRepo

from utakata import report
from utakata.cli import main
from utakata.survival import Curve

SCHEMA = json.loads((Path(__file__).parent / "report.schema.json").read_text())


@pytest.fixture(scope="module")
def chai(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("demo") / "chai"
    assert main(["demo", str(path)]) == 0
    return path


def test_demo_text_report(chai: Path, capsys) -> None:
    assert main(["measure", "--repo", str(chai), "--resamples", "50"]) == 0
    out = capsys.readouterr().out
    assert "the first agent line" in out
    assert "half-life" in out and "95% interval" in out
    assert "a agent lines, p person lines" in out
    assert report.DEFINITIONS in out and "GitClear" in out


def test_demo_is_the_same_every_time(tmp_path: Path, chai: Path, capsys) -> None:
    other = tmp_path / "again"
    main(["demo", str(other)])
    capsys.readouterr()
    main(["measure", "--repo", str(chai), "--format", "json", "--resamples", "20"])
    one = json.loads(capsys.readouterr().out)
    main(["measure", "--repo", str(other), "--format", "json", "--resamples", "20"])
    two = json.loads(capsys.readouterr().out)
    assert one == two


def test_json_matches_schema(chai: Path, capsys) -> None:
    assert main(["measure", "--repo", str(chai), "--format", "json", "--resamples", "20"]) == 0
    data = json.loads(capsys.readouterr().out)
    jsonschema.validate(data, SCHEMA)
    assert data["groups"]["agent"]["lines"] > data["groups"]["person"]["lines"]
    assert data["window"]["default"] is True


def test_markdown(chai: Path, capsys) -> None:
    assert main(["measure", "--repo", str(chai), "--format", "markdown", "--resamples", "0"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("### utakata") and "| half-life |" in out


def test_options_change_the_window(chai: Path, capsys) -> None:
    main(
        [
            "measure",
            "--repo",
            str(chai),
            "--format",
            "json",
            "--resamples",
            "0",
            "--since",
            "2026-01-01",
            "--until",
            "2026-03-01",
            "--same-files",
            "--include",
            "chai/*",
            "--exclude",
            "\x1b[2J*",
        ]
    )
    data = json.loads(capsys.readouterr().out)
    assert data["window"]["same_files"] is True and data["window"]["default"] is False
    assert data["window"]["until"] == 1772409599


def test_agents_lists_commits(chai: Path, capsys) -> None:
    assert main(["agents", "--repo", str(chai)]) == 0
    out = capsys.readouterr().out
    assert "co-author Claude" in out
    assert out.strip().endswith("main-line commits count as agent-written")


def test_agents_output_is_cleaned(repo: GitRepo, capsys) -> None:
    repo.commit(
        {"a.py": "x\n"},
        "Fix \x1b[2J\x1b]0;pwned\x07 it",
        author=("Claude\x1b[31m", "noreply@anthropic.com"),
    )
    assert main(["agents", "--repo", str(repo.path)]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\x07" not in out
    assert "\\x1b" in out


def test_errors_exit_two(tmp_path: Path, capsys) -> None:
    assert main(["measure", "--repo", str(tmp_path)]) == 2
    assert "utakata:" in capsys.readouterr().err
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("x")
    assert main(["demo", str(tmp_path / "full")]) == 2
    with pytest.raises(SystemExit):
        main(["measure", "--since", "yesterday"])
    with pytest.raises(SystemExit):
        main(["measure", "--resamples", "-1"])


def test_bad_revision_is_refused(chai: Path, capsys) -> None:
    assert main(["measure", "--repo", str(chai), "--rev=--output=/tmp/x"]) == 2


def test_no_agents_report(repo: GitRepo, capsys) -> None:
    repo.commit({"a.py": "x\n"})
    assert main(["measure", "--repo", str(repo.path)]) == 0
    assert "No agent-written lines" in capsys.readouterr().out


def test_chart_and_formatting() -> None:
    assert report.chart({}) == []
    agent = Curve((1.0,), (0.0,), 2, 2, 10.0)
    person = Curve((), (), 2, 0, 10.0)
    lines = report.chart({"agent": agent, "person": person}, width=11, height=4)
    assert lines[0].startswith("100% |*")
    assert "a" in lines[4]
    assert report.days(0.04) == "1 hour" and report.days(0.5) == "12 hours"
    assert report.days(3.25) == "3.2 days" and report.days(41.6) == "42 days"
    assert report.pct(None) == "-" and report.date(None) == "-"


def test_skew_and_unobserved_notes(repo: GitRepo, capsys) -> None:
    repo.commit({"a.py": "one\ntwo\n", "b.py": "b\n"}, author=AGENT)
    repo.commit({"a.py": "one\nthree\n"}, at=repo.when - 86_400)
    repo.commit({"b.py": b"\x00"})
    main(["measure", "--repo", str(repo.path), "--resamples", "5"])
    out = capsys.readouterr().out
    assert "clock that ran backwards" in out and "stopped being observable" in out


def test_globs_in_the_window_line_are_cleaned(chai: Path, capsys) -> None:
    main(["measure", "--repo", str(chai), "--resamples", "0", "--include", "\x1b]0;x\x07*"])
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\\x1b" in out


def test_html_is_self_contained_and_escaped(chai: Path, capsys) -> None:
    glob = "<script>alert(1)</script>*"
    assert (
        main(
            [
                "measure",
                "--repo",
                str(chai),
                "--format",
                "html",
                "--resamples",
                "20",
                "--exclude",
                glob,
            ]
        )
        == 0
    )
    page = capsys.readouterr().out
    assert page.startswith("<!doctype html>") and "<svg" in page and '<path d="M' in page
    assert "<script" not in page and "&lt;script&gt;" in page
    assert "src=" not in page and "http://" not in page and "https://" not in page
    assert "default-src 'none'" in page


def test_verdict_and_apart_sentences() -> None:
    from dataclasses import replace

    from utakata.analysis import Analysis, Group
    from utakata.survival import Difference, Interval

    curve = Curve((), (), 1, 0, 100.0)
    group = Group("agent", 1, 1, 0, curve, None, {}, {}, 0)
    base = Analysis(
        "a" * 40,
        0,
        1,
        0,
        None,
        None,
        True,
        False,
        (),
        (),
        1,
        {"agent": group, "person": replace(group, name="person")},
        0,
        0,
    )
    assert report.verdict(base) is None and report.apart(base) is None
    gap = lambda lo, hi: Difference(10, {90: Interval(lo, hi)}, None)  # noqa: E731
    assert "more agent lines" in report.verdict(replace(base, gap=gap(0.01, 0.2)))
    assert "fewer agent lines" in report.verdict(replace(base, gap=gap(-0.2, -0.01)))
    assert "includes zero" in report.verdict(replace(base, gap=gap(-0.2, 0.1)))
    far = replace(
        base,
        groups={"agent": replace(group, landed=400 * 86_400), "person": replace(group, landed=0)},
    )
    assert "landed far apart" in report.apart(far)


def test_points_never_prints_minus_zero() -> None:
    assert report.points(-0.003) == "0" and report.points(0.04) == "+4"
    assert report.points(-0.126) == "-13"
