"""Build an invented repository to try utakata on: a tea stall's order system.

Everything in it is made up: the people, the code and the dates. It is built so that the two
curves differ (agent lines get reworked sooner, mostly by their own follow-up commits), which
makes it a demonstration of the report, never a finding about agents.
"""

from __future__ import annotations

from pathlib import Path

from utakata.git import Repo

START = 1_767_571_200  # 5 January 2026, 00:00 UTC
DAY = 86_400
MEENA = ("Meena Iyer", "meena@chai.example")
RAVI = ("Ravi Kumar", "ravi@chai.example")
TRAILER = "\n\nCo-authored-by: Claude <noreply@anthropic.com>"
NOTE = "Invented demo data: the people, code and dates are made up. Nothing in it is a finding."


def _block(name: str, n: int, tag: str = "") -> list[str]:
    return [f"{name}_{i}{tag} = {i}  # {name} step {i}" for i in range(n)]


class _Builder:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.files: dict[str, list[str]] = {}
        self.repo = Repo(path)
        self.repo.run("init", "-q", "-b", "main")

    def _write(self) -> None:
        for name, lines in self.files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("".join(f"{line}\n" for line in lines))

    def commit(self, day: float, who: tuple[str, str], message: str, agent: bool = False) -> None:
        self._write()
        self.repo.run("add", "-A")
        when = f"{START + int(day * DAY)} +0530"
        env = {
            "GIT_AUTHOR_NAME": who[0],
            "GIT_AUTHOR_EMAIL": who[1],
            "GIT_COMMITTER_NAME": who[0],
            "GIT_COMMITTER_EMAIL": who[1],
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when,
        }
        body = message + (TRAILER if agent else "")
        self.repo.run("commit", "-q", "--no-gpg-sign", "--allow-empty", "-m", body, env=env)

    def replace(self, name: str, start: int, count: int, tag: str) -> None:
        lines = self.files[name]
        lines[start : start + count] = [
            f"{line.split(' ')[0]}{tag} = 0  # reworked" for line in lines[start : start + count]
        ]

    def delete(self, name: str, start: int, count: int) -> None:
        del self.files[name][start : start + count]


def build(path: Path) -> None:
    """Create the demo repository at `path`, which must not exist or be an empty folder."""
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise FileExistsError(f"{path} exists and is not an empty folder")
    path.mkdir(parents=True, exist_ok=True)
    b = _Builder(path)
    b.files["README.md"] = ["# chai", "", NOTE]
    b.files["chai/menu.py"] = _block("menu", 40)
    b.commit(0, MEENA, "Start the menu")
    b.files["chai/stock.py"] = _block("stock", 30)
    b.commit(3, RAVI, "Track milk and leaf stock")
    b.files["chai/prices.py"] = _block("price", 30)
    b.commit(9, MEENA, "Add prices")

    # Agents arrive on day 40.
    b.files["chai/orders.py"] = _block("order", 50)
    b.commit(40, MEENA, "Add order queue", agent=True)
    b.replace("chai/orders.py", 10, 20, "_v2")
    b.commit(41.5, MEENA, "Fix order totals and retries", agent=True)
    b.replace("chai/orders.py", 30, 15, "_v3")
    b.commit(47, RAVI, "Simplify order states")

    b.repo.run("checkout", "-q", "-b", "daily-report")
    b.files["chai/report.py"] = _block("report", 40)
    b.commit(50, RAVI, "Add daily sales report", agent=True)
    b.replace("chai/report.py", 0, 10, "_v2")
    b.commit(50.5, RAVI, "Handle days with no sales", agent=True)
    b.repo.run("checkout", "-q", "main")
    branch_files = dict(b.files)
    b.files = {k: list(v) for k, v in branch_files.items() if k != "chai/report.py"}
    b.files["chai/menu.py"] = [*b.files["chai/menu.py"], *_block("special", 5)]
    b.commit(51, MEENA, "Add the monsoon special")
    when = f"{START + 52 * DAY} +0530"
    b.repo.run(
        "merge",
        "-q",
        "--no-ff",
        "--no-gpg-sign",
        "-m",
        "Merge daily report",
        "daily-report",
        env={
            "GIT_AUTHOR_NAME": MEENA[0],
            "GIT_AUTHOR_EMAIL": MEENA[1],
            "GIT_COMMITTER_NAME": MEENA[0],
            "GIT_COMMITTER_EMAIL": MEENA[1],
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when,
        },
    )
    b.files["chai/report.py"] = (path / "chai/report.py").read_text().splitlines()
    b.delete("chai/report.py", 15, 25)
    b.commit(60, MEENA, "Drop report columns nobody reads")

    b.files["tests/test_orders.py"] = _block("check", 40)
    b.commit(70, RAVI, "Add order tests", agent=True)
    b.replace("tests/test_orders.py", 0, 20, "_v2")
    b.commit(72, RAVI, "Make order tests deterministic", agent=True)

    b.replace("tests/test_orders.py", 20, 12, "_v3")
    b.commit(76, RAVI, "Cover refunds in order tests", agent=True)
    b.replace("chai/orders.py", 0, 8, "_v4")
    b.commit(80, MEENA, "Batch orders by table", agent=True)

    b.files["chai/menu.py"] = [*b.files["chai/menu.py"], *_block("combo", 20)]
    b.commit(100, MEENA, "Add combos", agent=True)
    b.replace("chai/menu.py", 45, 10, "_v2")
    b.commit(104, MEENA, "Price combos by size")
    b.replace("chai/stock.py", 0, 10, "_v2")
    b.commit(110, RAVI, "Count stock in litres")
    b.replace("chai/prices.py", 0, 5, "_v2")
    b.commit(150, MEENA, "Raise ginger tea price")
    b.replace("chai/menu.py", 0, 6, "_v2")
    b.commit(170, RAVI, "Rename menu items for the new board")
    b.replace("chai/orders.py", 34, 4, "_v5")
    b.commit(175, RAVI, "Show waiting time on orders")
    b.repo.close()
