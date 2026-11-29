"""gitstat — turn a git repo's history into readable activity stats.

Reads `git log` (no extra dependencies, no network) and reports:
total commits and date range, contributors ranked by commits,
commits by weekday and by hour, most-changed files, busiest day,
and the longest streak of consecutive days with at least one commit.

The log is parsed from `git log` output in a machine-friendly format:
each commit header is one record separated by %x1e, fields separated
by %x1f, followed by its --numstat lines (added / removed / path).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Header: <hash> <author name> <author email> <ISO date> <subject>
# Records are separated by \x1e, fields by \x1f.
LOG_FORMAT = "%x1e%H%x1f%an%x1f%ae%x1f%aI%x1f%s"


@dataclass
class FileChange:
    path: str
    added: int
    removed: int


@dataclass
class Commit:
    sha: str
    author_name: str
    author_email: str
    when: datetime
    subject: str
    files: list = field(default_factory=list)


def parse_log(text: str) -> list:
    """Parse `git log` output (LOG_FORMAT + --numstat) into Commits.

    Binary files show '-' for added/removed in --numstat; those count
    as 0 lines but still count as a touched file.
    """
    commits = []
    for record in text.split("\x1e"):
        record = record.strip("\n")
        if not record.strip():
            continue
        lines = record.split("\n")
        header = lines[0].split("\x1f")
        if len(header) != 5:
            continue
        sha, name, email, iso_date, subject = header
        try:
            when = datetime.fromisoformat(iso_date)
        except ValueError:
            continue
        files = []
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            added_s, removed_s, path = parts
            try:
                added = 0 if added_s == "-" else int(added_s)
                removed = 0 if removed_s == "-" else int(removed_s)
            except ValueError:
                continue
            files.append(FileChange(path=path, added=added, removed=removed))
        commits.append(
            Commit(sha=sha, author_name=name, author_email=email,
                   when=when, subject=subject, files=files)
        )
    return commits


def longest_streak(days: set) -> int:
    """Longest run of consecutive calendar days present in `days`."""
    if not days:
        return 0
    best = run = 1
    ordered = sorted(days)
    for prev, cur in zip(ordered, ordered[1:]):
        if cur - prev == timedelta(days=1):
            run += 1
            best = max(best, run)
        else:
            run = 1
    return best


def collect_stats(commits: list, top_n: int = 10) -> dict:
    """Aggregate a list of Commits into a stats dict."""
    if not commits:
        return {"total_commits": 0}

    contributors: dict = {}
    by_weekday: Counter = Counter()
    by_hour: Counter = Counter()
    file_touches: Counter = Counter()
    file_lines: Counter = Counter()
    by_day: Counter = Counter()
    total_added = total_removed = 0

    for c in commits:
        key = (c.author_name, c.author_email)
        entry = contributors.setdefault(
            key, {"name": c.author_name, "email": c.author_email,
                  "commits": 0, "added": 0, "removed": 0})
        entry["commits"] += 1
        by_weekday[c.when.weekday()] += 1
        by_hour[c.when.hour] += 1
        by_day[c.when.date()] += 1
        for f in c.files:
            entry["added"] += f.added
            entry["removed"] += f.removed
            total_added += f.added
            total_removed += f.removed
            file_touches[f.path] += 1
            file_lines[f.path] += f.added + f.removed

    dates = sorted(by_day)
    busiest_day, busiest_count = by_day.most_common(1)[0]
    ranked = sorted(contributors.values(),
                    key=lambda e: (-e["commits"], e["name"]))
    return {
        "total_commits": len(commits),
        "first_commit": min(c.when for c in commits).date().isoformat(),
        "last_commit": max(c.when for c in commits).date().isoformat(),
        "active_days": len(by_day),
        "avg_commits_per_active_day": round(len(commits) / len(by_day), 2),
        "total_lines_added": total_added,
        "total_lines_removed": total_removed,
        "longest_streak_days": longest_streak(set(by_day)),
        "busiest_day": {"date": busiest_day.isoformat(),
                        "commits": busiest_count},
        "contributors": ranked,
        "by_weekday": {WEEKDAYS[i]: by_weekday.get(i, 0) for i in range(7)},
        "by_hour": {str(h): by_hour.get(h, 0) for h in range(24)},
        "top_files_by_commits": [
            {"path": p, "commits": n}
            for p, n in file_touches.most_common(top_n)
        ],
        "top_files_by_lines_changed": [
            {"path": p, "lines_changed": n}
            for p, n in file_lines.most_common(top_n)
        ],
    }


def run_git_log(repo: str, since: str | None, until: str | None,
                author: str | None) -> str:
    """Run git log in `repo` and return its stdout. Raises on failure."""
    cmd = ["git", "-C", repo, "log",
           f"--pretty=format:{LOG_FORMAT}", "--numstat", "--date=iso-strict"]
    if since:
        cmd.append(f"--since={since}")
    if until:
        cmd.append(f"--until={until}")
    if author:
        cmd.append(f"--author={author}")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise RuntimeError("git is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        raise RuntimeError("git log timed out (repo too large?)")
    if proc.returncode != 0:
        detail = proc.stderr.strip().splitlines()
        raise RuntimeError(detail[0] if detail else "git log failed")
    return proc.stdout


def _bar(count: int, scale: int) -> str:
    return "#" * count if scale <= 0 else "#" * round(count / scale)


def format_text(stats: dict, repo: str) -> str:
    """Render the stats dict as a human-readable report."""
    if stats.get("total_commits", 0) == 0:
        return f"gitstat: no commits found in {repo}\n"
    lines = [
        f"Repository: {repo}",
        f"Commits:    {stats['total_commits']} "
        f"({stats['first_commit']} → {stats['last_commit']})",
        f"Active days: {stats['active_days']} "
        f"(avg {stats['avg_commits_per_active_day']} commits/active day)",
        f"Lines:      +{stats['total_lines_added']} "
        f"/ -{stats['total_lines_removed']}",
        f"Longest streak: {stats['longest_streak_days']} day(s)",
        f"Busiest day:   {stats['busiest_day']['date']} "
        f"({stats['busiest_day']['commits']} commits)",
        "",
        "Contributors:",
    ]
    for c in stats["contributors"]:
        lines.append(
            f"  {c['commits']:>5}  {c['name']} <{c['email']}> "
            f"(+{c['added']}/-{c['removed']})")
    lines.append("")
    lines.append("Commits by weekday:")
    peak = max(stats["by_weekday"].values()) or 1
    for day in WEEKDAYS:
        n = stats["by_weekday"][day]
        lines.append(f"  {day} {n:>5}  {_bar(n, peak / 40)}")
    lines.append("")
    lines.append("Commits by hour (local time of commit):")
    peak_h = max(stats["by_hour"].values()) or 1
    for h in range(24):
        n = stats["by_hour"][str(h)]
        if n:
            lines.append(f"  {h:02d}:00 {n:>5}  {_bar(n, peak_h / 40)}")
    lines.append("")
    lines.append("Most-changed files (by commits touching them):")
    for f in stats["top_files_by_commits"]:
        lines.append(f"  {f['commits']:>5}  {f['path']}")
    lines.append("")
    lines.append("Most-changed files (by lines changed):")
    for f in stats["top_files_by_lines_changed"]:
        lines.append(f"  {f['lines_changed']:>5}  {f['path']}")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gitstat",
        description="Report activity stats for a git repository.")
    p.add_argument("repo", nargs="?", default=".",
                   help="path to the git repository (default: current directory)")
    p.add_argument("--since", metavar="DATE",
                   help="only commits on/after DATE (YYYY-MM-DD)")
    p.add_argument("--until", metavar="DATE",
                   help="only commits on/before DATE (YYYY-MM-DD)")
    p.add_argument("--author", metavar="PATTERN",
                   help="only commits whose author matches PATTERN (git log --author)")
    p.add_argument("--top", type=int, default=10, metavar="N",
                   help="how many files to list in the top-file tables (default 10)")
    p.add_argument("--json", action="store_true",
                   help="print machine-readable JSON instead of the text report")
    return p


def main(argv: list | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.top < 1:
        print("gitstat: --top must be at least 1", file=sys.stderr)
        return 2
    try:
        raw = run_git_log(args.repo, args.since, args.until, args.author)
    except RuntimeError as exc:
        print(f"gitstat: {exc}", file=sys.stderr)
        return 2
    commits = parse_log(raw)
    stats = collect_stats(commits, top_n=args.top)
    if args.json:
        print(json.dumps(stats, indent=2))
    else:
        print(format_text(stats, args.repo), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
