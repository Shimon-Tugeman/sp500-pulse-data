"""Make sure data/latest.json holds the most recent US close before the dashboard is rebuilt.

GitHub runs scheduled jobs on a best-effort basis and can start them many hours late.
This script checks the date in the data; if the last finished trading day is missing,
it starts the "Nightly market data" job itself, waits for it, and pulls the result.

Usage: python3 scripts/ensure_fresh.py      (run from the repository folder; needs the gh CLI)
"""
import datetime as dt
import json
import os
import subprocess
import sys
import time

REPO = "Shimon-Tugeman/sp500-pulse-data"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "latest.json")


def gh(*args):
    return subprocess.run(["gh", "api", *args], check=True, capture_output=True, text=True).stdout


def last_trading_day(now):
    """Latest weekday whose New York close (taken as 21:15 UTC, safe in summer and winter) has passed."""
    d = now.date() if now.hour * 60 + now.minute >= 21 * 60 + 15 else now.date() - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def as_of():
    # take the newest data file from GitHub without touching any other local file
    subprocess.run(["git", "-C", ROOT, "fetch", "-q", "--depth", "1", "origin", "main"], check=True)
    subprocess.run(["git", "-C", ROOT, "checkout", "-q", "FETCH_HEAD", "--", "data/latest.json"], check=True)
    return json.load(open(DATA))["asOf"]


def main():
    now = dt.datetime.now(dt.timezone.utc)
    want, have = last_trading_day(now), as_of()
    print(f"data as of {have}; latest finished trading day {want}")
    if have >= want:
        print("FRESH")
        return
    # A run may already be going (GitHub's own late schedule); otherwise start one.
    runs = json.loads(gh(f"repos/{REPO}/actions/workflows/nightly.yml/runs?per_page=1"))["workflow_runs"]
    if not runs or runs[0]["status"] == "completed":
        gh("-X", "POST", f"repos/{REPO}/actions/workflows/nightly.yml/dispatches", "-f", "ref=main")
        print("started the data job")
        time.sleep(20)
    for _ in range(90):  # up to 30 minutes
        run = json.loads(gh(f"repos/{REPO}/actions/workflows/nightly.yml/runs?per_page=1"))["workflow_runs"][0]
        if run["status"] == "completed":
            break
        time.sleep(20)
    print(f"data job finished: {run['conclusion']} (run {run['id']})")
    have = as_of()
    print(f"data now as of {have}")
    print("FRESH" if have >= want else "STILL_OLD (market holiday, or the data job failed)")
    if run["conclusion"] != "success":
        sys.exit(1)


if __name__ == "__main__":
    main()
