"""Tests for gitstat — parsing, aggregation, and end-to-end behaviour."""

import json
import os
import subprocess
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gitstat.cli import (  # noqa: E402
    collect_stats,
    format_text,
    longest_streak,
    main,
    parse_log,
)

# Two commits by two authors, with numstat lines. \x1e separates records,
# \x1f separates header fields — the same format gitstat asks git for.
SAMPLE_LOG = (
    "abc123\x1fAda Lovelace\x1fada@example.com\x1f2026-11-20T09:15:00-07:00"
    "\x1fAdd parser\n"
    "10\t2\tgitstat/cli.py\n"
    "3\t0\tREADME.md\n"
    "\x1e"
    "def456\x1fGrace Hopper\x1fgrace@example.com\x1f2026-11-21T14:30:00-07:00"
    "\x1fFix tests\n"
    "1\t1\tgitstat/cli.py\n"
    "-\t-\tpicture.png\n"
    "\x1e"
    "ghi789\x1fAda Lovelace\x1fada@example.com\x1f2026-11-21T18:00:00-07:00"
    "\x1fDocs\n"
    "5\t0\tREADME.md\n"
)


def test_parse_log_splits_records_and_fields():
    commits = parse_log(SAMPLE_LOG)
    assert len(commits) == 3
    assert commits[0].author_name == "Ada Lovelace"
    assert commits[0].author_email == "ada@example.com"
    assert commits[0].subject == "Add parser"
    assert commits[0].when.weekday() == 4  # 2026-11-20 is a Friday
    assert len(commits[0].files) == 2
    assert commits[0].files[0].path == "gitstat/cli.py"
    assert commits[0].files[0].added == 10
    assert commits[0].files[0].removed == 2


def test_parse_log_binary_files_count_as_zero_lines():
    commits = parse_log(SAMPLE_LOG)
    binary = commits[1].files[1]
    assert binary.path == "picture.png"
    assert binary.added == 0 and binary.removed == 0


def test_parse_log_ignores_empty_and_malformed_records():
    assert parse_log("") == []
    assert parse_log("\x1e\n\x1e") == []
    assert parse_log("not-a-header\n") == []


def test_longest_streak():
    assert longest_streak(set()) == 0
    assert longest_streak({date(2026, 11, 20)}) == 1
    assert longest_streak({date(2026, 11, 20), date(2026, 11, 21),
                           date(2026, 11, 23)}) == 2
    assert longest_streak({date(2026, 11, 20), date(2026, 11, 21),
                           date(2026, 11, 22), date(2026, 11, 23)}) == 4


def test_collect_stats_totals_and_contributors():
    stats = collect_stats(parse_log(SAMPLE_LOG))
    assert stats["total_commits"] == 3
    assert stats["first_commit"] == "2026-11-20"
    assert stats["last_commit"] == "2026-11-21"
    assert stats["active_days"] == 2
    assert stats["total_lines_added"] == 19
    assert stats["total_lines_removed"] == 3
    assert stats["longest_streak_days"] == 2
    assert stats["busiest_day"] == {"date": "2026-11-21", "commits": 2}
    names = [c["name"] for c in stats["contributors"]]
    assert names == ["Ada Lovelace", "Grace Hopper"]  # ranked by commits
    ada = stats["contributors"][0]
    assert ada["commits"] == 2 and ada["added"] == 18 and ada["removed"] == 2
    assert stats["by_weekday"]["Fri"] == 1
    assert stats["by_weekday"]["Sat"] == 2
    assert stats["by_hour"]["9"] == 1
    assert stats["by_hour"]["14"] == 1
    assert stats["top_files_by_commits"][0] == {
        "path": "gitstat/cli.py", "commits": 2}
    assert stats["top_files_by_lines_changed"][0] == {
        "path": "gitstat/cli.py", "lines_changed": 14}


def test_collect_stats_empty():
    stats = collect_stats([])
    assert stats == {"total_commits": 0}
    assert "no commits found" in format_text(stats, ".")


def test_format_text_mentions_key_numbers():
    text = format_text(collect_stats(parse_log(SAMPLE_LOG)), "myrepo")
    assert "Commits:    3" in text
    assert "Ada Lovelace" in text
    assert "Longest streak: 2 day(s)" in text
    assert "gitstat/cli.py" in text


def test_main_rejects_non_repo(capsys):
    assert main(["/nonexistent-path-xyz"]) == 2
    assert "gitstat:" in capsys.readouterr().err


def test_main_end_to_end_on_real_repo(tmp_path, capsys):
    repo = tmp_path / "demo"
    repo.mkdir()
    env = dict(os.environ, GIT_AUTHOR_DATE="2026-11-20T09:00:00-07:00",
               GIT_COMMITTER_DATE="2026-11-20T09:00:00-07:00")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Tester"],
                   check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email",
                    "tester@example.com"], check=True)
    (repo / "a.txt").write_text("hello\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "first"],
                   check=True, env=env)
    (repo / "a.txt").write_text("hello\nworld\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "second"],
                   check=True, env=env)

    assert main([str(repo), "--json"]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["total_commits"] == 2
    assert stats["contributors"][0]["name"] == "Tester"
    assert stats["total_lines_added"] == 2  # "hello" then "world" added
    assert stats["longest_streak_days"] == 1

    assert main([str(repo), "--since", "2026-11-21"]) == 0
    assert "no commits found" in capsys.readouterr().out
