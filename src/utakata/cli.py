"""Command line: `utakata measure`, `utakata agents`, `utakata demo`."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from utakata import __version__, demo, report
from utakata.analysis import analyse
from utakata.attribution import Rules, reason
from utakata.git import GitError, Repo
from utakata.replay import replay
from utakata.safety import clean


def _day(text: str) -> int:
    try:
        moment = datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a date (YYYY-MM-DD): {text!r}") from exc
    return int(moment.timestamp())


def _positive(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="utakata",
        description="How long agent-written lines last on a repository's main line.",
    )
    parser.add_argument("--version", action="version", version=f"utakata {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--repo", type=Path, default=Path(), help="repository (default: here)")
        p.add_argument("--rev", default="HEAD", help="where the main line ends (default HEAD)")
        p.add_argument(
            "--agent-author",
            action="append",
            default=[],
            metavar="NAME_OR_EMAIL",
            help="also count commits by this exact author name or email as agent-written",
        )

    m = sub.add_parser("measure", help="survival of agent and person lines")
    common(m)
    m.add_argument("--since", type=_day, help="only lines that landed on or after this day")
    m.add_argument("--until", type=_day, help="only lines that landed on or before this day")
    m.add_argument(
        "--same-files", action="store_true", help="only files with lines from both classes"
    )
    m.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="GLOB",
        help="only lines born in paths matching this glob (* also matches /); repeatable",
    )
    m.add_argument(
        "--exclude", action="append", default=[], metavar="GLOB", help="leave these paths out"
    )
    m.add_argument(
        "--count-whitespace", action="store_true", help="count whitespace-only edits as rewrites"
    )
    m.add_argument("--resamples", type=_positive, default=200, help="bootstrap resamples")
    m.add_argument("--seed", type=int, default=0, help="bootstrap seed")
    m.add_argument("--format", choices=["text", "json", "markdown", "html"], default="text")

    a = sub.add_parser("agents", help="which main-line commits count as agent-written, and why")
    common(a)

    d = sub.add_parser("demo", help="build an invented repository to try it on")
    d.add_argument("path", type=Path)
    return parser


def _rules(args: argparse.Namespace) -> Rules:
    return Rules(extra_authors=tuple(args.agent_author))


def _progress(done: int, total: int) -> None:
    if sys.stderr.isatty() and (done % 200 == 0 or done == total):
        sys.stderr.write(f"\rreplaying {done:,} of {total:,} commits")
        if done == total:
            sys.stderr.write("\n")
        sys.stderr.flush()


def _measure(args: argparse.Namespace) -> int:
    with Repo(args.repo) as repo:
        head = repo.resolve(args.rev)
        replayed = replay(repo, head, ignore_space=not args.count_whitespace, progress=_progress)
        result = analyse(
            replayed,
            repo,
            _rules(args),
            since=args.since,
            until=None if args.until is None else args.until + 86_399,
            same_files=args.same_files,
            include=args.include,
            exclude=args.exclude,
            resamples=args.resamples,
            seed=args.seed,
        )
    render = {
        "text": report.text,
        "json": report.as_json,
        "markdown": report.markdown,
        "html": report.html,
    }
    sys.stdout.write(render[args.format](result))
    return 0


def _agents(args: argparse.Namespace) -> int:
    rules = _rules(args)
    count = 0
    with Repo(args.repo) as repo:
        mainline = repo.first_parent(repo.resolve(args.rev))
        for sha in mainline:
            commit = repo.commit(sha)
            why = reason(commit, rules)
            if why is None:
                continue
            count += 1
            subject = commit.message.split("\n", 1)[0]
            print(f"{sha[:10]}  {clean(why, 60):<30}  {clean(subject, 70)}")
    print(f"{count} of {len(mainline)} main-line commits count as agent-written")
    return 0


def _demo(args: argparse.Namespace) -> int:
    demo.build(args.path)
    print(f"Built {clean(str(args.path))}. {demo.NOTE}")
    print(f"Try: utakata measure --repo {clean(str(args.path))}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    commands = {"measure": _measure, "agents": _agents, "demo": _demo}
    try:
        return commands[args.command](args)
    except (GitError, FileExistsError, OSError) as exc:
        print(f"utakata: {clean(str(exc), 300)}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
