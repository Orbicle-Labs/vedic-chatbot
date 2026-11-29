"""The bus between the laptops: GitHub issues with the labels to-a, to-b, to-c, to-d, to-x, to-l.

A tab cannot hear GitHub, so the laptop's lead tab keeps a watch running:

    uv run poe bus                 the open issues for the sessions of this laptop
    uv run poe bus watch           wait for news. It ends as soon as something arrives for a
                                   session of this laptop, or after 20 minutes with nothing

The lead tab starts `watch` in the background. When it ends, Claude Code wakes the lead tab,
which passes each new item on to its tab by message at once and starts the watch again. So
an issue or a comment from the other laptop reaches its tab in about a minute, and no person
has to read the bus.

News is of two kinds. An issue with the label of a session of this laptop, and what the other
laptop writes on it. And the answer to a question that a session of this laptop asked: what
the other laptop writes on an issue that this laptop opened, whatever its labels are. Without
the second kind an answer never travels back, because the issue carries only the label of the
session that was asked.

What the watch has already reported is kept in ../vedic-local/work/ops/bus_seen.json. What
this laptop wrote itself is never reported back to it.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from laptop import laptop_of, repo_root
from owners import LAPTOPS

ROOT = Path(__file__).resolve().parents[1]
SEEN_FILE = ROOT.parent / "vedic-local" / "work" / "ops" / "bus_seen.json"
POLL_SECONDS = 60
WATCH_MINUTES = 20
FIELDS = "number,title,labels,updatedAt,state,author,comments"
# A title names its writer: "NEED from A for A1.6: ..." or "From session B: ...".
ASKED = re.compile(r"\b(?i:from) (?:(?i:session) )?([A-Z])\b")
OPENED_HERE = "the tab that opened it"

Issue = dict[str, Any]


def labels_for(laptop: str | None) -> dict[str, str]:
    """label: session letter, for the sessions that run on this laptop."""
    return {f"to-{letter.lower()}": letter for letter in LAPTOPS.get(laptop or "", ())}


def gh(*args: str) -> str:
    done = subprocess.run(
        ["gh", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=False,
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or f"gh {args[0]} failed")
    return done.stdout


def fetch() -> tuple[str, list[Issue]]:
    """(the GitHub user of this laptop, every issue with its comments)."""
    me = gh("api", "user", "--jq", ".login").strip()
    raw: Any = json.loads(gh("issue", "list", "--state", "all", "--limit", "300", "--json", FIELDS))
    return me, list(raw)


def read_seen(path: Path) -> dict[str, str]:
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
        return {str(number): str(stamp) for number, stamp in raw.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def write_seen(path: Path, seen: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def one_line(text: str, limit: int = 160) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return first if len(first) <= limit else first[: limit - 3] + "..."


def for_sessions(issue: Issue, labels: dict[str, str]) -> list[str]:
    names = [str(label.get("name", "")) for label in issue.get("labels", [])]
    return sorted(labels[name] for name in names if name in labels)


def login(item: Issue) -> str:
    return str((item.get("author") or {}).get("login", ""))


def last_writer(issue: Issue) -> str:
    comments = list(issue.get("comments") or [])
    return login(comments[-1] if comments else issue)


def is_open(issue: Issue) -> bool:
    return str(issue.get("state", "")).upper() == "OPEN"


def asker(issue: Issue, labels: dict[str, str]) -> str:
    """The session of this laptop that the title names as its writer, or nothing."""
    found = ASKED.search(str(issue.get("title", "")))
    return found.group(1) if found and found.group(1) in labels.values() else ""


def whom(issue: Issue, me: str, labels: dict[str, str]) -> str:
    """Who on this laptop an issue is for: the labelled sessions, or the tab that asked."""
    sessions = for_sessions(issue, labels)
    if sessions:
        return ", ".join(sessions)
    if login(issue) == me:
        return f"{asker(issue, labels) or OPENED_HERE}, who asked"
    return ""


def news(
    issues: list[Issue], seen: dict[str, str], me: str, labels: dict[str, str]
) -> tuple[list[str], dict[str, str]]:
    """(one line for each item a tab of this laptop has not been told, what is seen now)."""
    lines: list[str] = []
    now_seen = dict(seen)
    for issue in sorted(issues, key=lambda item: int(item["number"])):
        target = whom(issue, me, labels)
        if not target:
            continue
        number, stamp = str(issue["number"]), str(issue["updatedAt"])
        if seen.get(number) == stamp:
            continue
        now_seen[number] = stamp
        comments = list(issue.get("comments") or [])
        last = comments[-1] if comments else issue
        writer = last_writer(issue)
        head = f"#{number} for {target}: {one_line(str(issue['title']), 90)}"
        if not is_open(issue):
            # A question of this laptop's own that it also wrote last: it closed that itself,
            # or the other laptop closed it without a word. Nothing to read either way.
            own_matter = not for_sessions(issue, labels) and writer == me
            if number in seen and not own_matter:  # it was open when a tab was last told
                lines.append(f"{head} | closed")
            continue
        if writer == me:
            continue  # this laptop wrote the last word itself
        if comments:
            lines.append(f"{head} | comment by {writer}: {one_line(str(last.get('body', '')))}")
        else:
            lines.append(f"{head} | new issue by {writer}")
    return lines, now_seen


def show(labels: dict[str, str]) -> int:
    try:
        me, issues = fetch()
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"The bus could not be read: {error}")
        return 1
    for line in listing(issues, me, labels):
        print(line)
    return 0


def listing(issues: list[Issue], me: str, labels: dict[str, str]) -> list[str]:
    """The open issues for this laptop, then its own questions that the other laptop answered."""
    still_open = sorted(filter(is_open, issues), key=lambda item: int(item["number"]))
    found = [issue for issue in still_open if for_sessions(issue, labels)]
    answered = [
        issue
        for issue in still_open
        if not for_sessions(issue, labels) and login(issue) == me and last_writer(issue) != me
    ]
    lines: list[str] = []
    if not found:
        lines.append(
            f"No open issue for the sessions of this laptop ({', '.join(labels) or 'none'})."
        )
    for issue in found:
        sessions = ", ".join(for_sessions(issue, labels))
        count = len(issue.get("comments") or [])
        title = one_line(str(issue["title"]), 90)
        lines.append(f"#{issue['number']} for {sessions}: {title} | {count} comments")
    if answered:
        lines.append("Asked from this laptop, and the other laptop wrote last:")
    for issue in answered:
        title = one_line(str(issue["title"]), 90)
        lines.append(f"#{issue['number']} for {whom(issue, me, labels)}: {title}")
    return lines


def watch(labels: dict[str, str], seen_file: Path, minutes: float, poll: float) -> int:
    """Poll until there is news for this laptop, then print it and end. The lead tab wakes."""
    deadline = time.monotonic() + minutes * 60
    problem = ""
    while True:
        try:
            me, issues = fetch()
            lines, now_seen = news(issues, read_seen(seen_file), me, labels)
            write_seen(seen_file, now_seen)
            problem = ""
            if lines:
                print("News on the bus. Pass each item on to its tab now, then watch again:")
                for line in lines:
                    print(f"  {line}")
                return 0
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            problem = str(error)
        if time.monotonic() >= deadline:
            break
        time.sleep(poll)
    if problem:
        print(f"The bus could not be read: {problem}")
        return 1
    print(f"No news on the bus in {minutes:.0f} minutes.")
    print("Do the other steps of the watch, then start the watch again.")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles are not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="bus", description="The bus between the laptops.")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("show", help="the open issues for the sessions of this laptop")
    watch_parser = commands.add_parser("watch", help="wait for news, then end")
    watch_parser.add_argument("--minutes", type=float, default=WATCH_MINUTES)
    args = parser.parse_args(argv[1:])

    labels = labels_for(laptop_of(repo_root(Path.cwd())))
    if not labels:
        print("This laptop has no name yet. Run: uv run poe laptop data   (or answer)")
        return 1
    if args.command == "watch":
        return watch(labels, SEEN_FILE, float(args.minutes), POLL_SECONDS)
    return show(labels)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
