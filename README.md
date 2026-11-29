# gitstat — Git Repository Activity Stats

A dependency-free Python CLI that turns a git repo's history into a readable
activity report: **who commits, when they commit, what changes most, and how
long the streaks run**. Built for the everyday question *"how active has this
repo actually been?"* — checking a side project's momentum, seeing when a
team really works, or finding the files that churn the most.

Pure Python standard library. No dependencies, no network — it just reads
`git log`.

## Install

```bash
git clone https://github.com/ujjwalbhatiaa/gitstat.git
cd gitstat
pip install .
```

Or run it straight from the checkout, no install needed:

```bash
python -m gitstat /path/to/repo
```

## Usage

```bash
# Stats for the repo in the current directory
gitstat

# Stats for another repo
gitstat ~/projects/tiny-redis

# Only commits since a date, machine-readable output
gitstat . --since 2026-11-01 --json

# Only one author's commits, top 5 files instead of 10
gitstat . --author "Ujjwal" --top 5
```

## Example output

```
$ gitstat .
Repository: .
Commits:    42 (2026-10-03 → 2026-11-28)
Active days: 31 (avg 1.35 commits/active day)
Lines:      +1843 / -512
Longest streak: 6 day(s)
Busiest day:   2026-11-14 (5 commits)

Contributors:
      38  Ujjwal Bhatia <ujjwalbhatia001@gmail.com> (+1790/-480)
       4  Ada Lovelace <ada@example.com> (+53/-32)

Commits by weekday:
  Mon     8  ####
  Tue     6  ###
  Wed     9  #####
  Thu     5  ###
  Fri     7  ####
  Sat     4  ##
  Sun     3  ##

Commits by hour (local time of commit):
  09:00     6  ###
  14:00     5  ##

Most-changed files (by commits touching them):
     12  gitstat/cli.py
      9  README.md

Most-changed files (by lines changed):
    420  gitstat/cli.py
    180  tests/test_gitstat.py
```

## What it reports

- **Totals** — commit count, first/last commit, active days, average
  commits per active day, lines added/removed.
- **Contributors** — ranked by commit count, with lines added/removed each.
- **Commits by weekday and by hour** — when the work actually happens
  (hours use each commit's own local time).
- **Most-changed files** — by number of commits touching them and by lines
  changed, so hotspots stand out.
- **Longest streak** — most consecutive days with at least one commit.
- **Busiest day** — the single most active date.

## Options

| Flag | Meaning |
| ---- | ------- |
| `repo` | Path to the repository (default: current directory) |
| `--since DATE` | Only commits on/after `DATE` (`YYYY-MM-DD`) |
| `--until DATE` | Only commits on/before `DATE` |
| `--author PATTERN` | Only commits whose author matches `PATTERN` |
| `--top N` | Files listed in each top-file table (default 10) |
| `--json` | Print machine-readable JSON instead of the text report |

Exit code is `0` on success, `2` when the path is not a git repository,
git is missing, or the arguments are invalid.

## Tests

```bash
pip install pytest
python -m pytest tests/ -q
```

Tests cover log parsing (including binary files and malformed records),
streak math, aggregation, and an end-to-end run against a real temporary
git repository.
