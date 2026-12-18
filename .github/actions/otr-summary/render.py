"""Render PHPUnit OTR event logs as a GitHub Actions job summary."""

import argparse
from collections import Counter
import csv
from datetime import datetime
import glob
from html import escape
from pathlib import Path
import os
from typing import NamedTuple
import xml.etree.ElementTree as ET


EVENTS = "{https://schemas.opentest4j.org/reporting/events/0.2.0}"
ICONS = {"SUCCESSFUL": "✅", "FAILED": "❌", "ERRORED": "💥", "SKIPPED": "⏭️", "ABORTED": "🛑"}
DEFECTS = {"FAILED", "ERRORED", "ABORTED"}
FAILURE_LIMIT = 20
SLOW_LIMIT = 10


class TestResult(NamedTuple):
    name: str
    status: str
    seconds: float
    detail: str


def elapsed(start, finish):
    duration = datetime.fromisoformat(finish.attrib["time"]) - datetime.fromisoformat(start.attrib["time"])
    return duration.total_seconds()


def format_time(seconds):
    if seconds is None:
        return "—"
    if seconds < 1:
        return f"{seconds * 1000:.1f}ms"
    if seconds < 60:
        return f"{seconds:.2f}s"
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes}m {seconds:02d}s"


def read_report(path):
    root = ET.parse(path).getroot()
    if root.tag != EVENTS + "events":
        raise ValueError("Expected an OTR event log")

    starts = {event.attrib["id"]: event for event in root.findall(EVENTS + "started")}
    parents = {event.get("parentId") for event in starts.values()}
    tests = []
    duration = None
    exit_code = None
    for event in root.findall(EVENTS + "finished"):
        test_id = event.attrib["id"]
        start = starts[test_id]
        if start.get("parentId") is None:
            duration = elapsed(start, event)
            outcome = event.find("./{*}attachments/{*}outcome")
            if outcome is not None:
                exit_code = outcome.get("shellExitCode")
            continue
        if test_id in parents:
            continue

        source = start.find("./{*}sources/{*}methodSource")
        name = start.attrib["name"]
        if source is not None:
            name = f"{source.attrib['className']}::{name}"
        elif not name.endswith(".phpt"):
            continue

        result = event.find("{*}result")
        if result is None:
            continue
        status = result.attrib["status"]
        message = result.find("{*}reason")
        if message is None:
            message = result.find("{*}throwable")
        detail = " ".join(" ".join(message.itertext()).split()) if message is not None else ""
        tests.append(TestResult(name, status, elapsed(start, event), detail))
    return tests, duration, exit_code


def matrix_result(counts, duration, exit_code):
    if counts["FAILED"] or counts["ERRORED"] or exit_code not in (None, "0"):
        return "❌ Failed"
    if counts["ABORTED"] or duration is None:
        return "🛑 Incomplete"
    if counts["SUCCESSFUL"]:
        return "✅ Passed"
    if counts["SKIPPED"]:
        return "⏭️ Skipped"
    return "⚪ No tests"


def markdown_cell(value):
    return escape(" ".join(value.split())).replace("|", "&#124;")


def render_details(job, tests):
    failures = [test for test in tests if test.status in DEFECTS]
    slowest = sorted(
        (test for test in tests if test.status not in DEFECTS),
        key=lambda test: test.seconds,
        reverse=True,
    )[:SLOW_LIMIT]
    if not (failures or slowest):
        return

    print(f"\n<details>\n<summary>{escape(job)} · {len(failures)} defects</summary>\n")
    for title, selected in (
        (f"Defects ({min(len(failures), FAILURE_LIMIT)} of {len(failures)})", failures[:FAILURE_LIMIT]),
        (f"Slowest other tests ({len(slowest)})", slowest),
    ):
        if not selected:
            continue
        print(f"\n**{title}**\n")
        print("| Test | Result | Time | Detail |")
        print("| --- | --- | ---: | --- |")
        for test in selected:
            icon = ICONS.get(test.status, "⚪")
            name = markdown_cell(test.name[:300])
            detail = markdown_cell(test.detail[:300])
            print(f"| <code>{name}</code> | {icon} {test.status} | {format_time(test.seconds)} | {detail} |")
    print("\n</details>")


def render(paths):
    print("## PHPUnit Open Test Report\n")
    if not paths:
        print("No PHPUnit OTR logs matched. Runners without OTR support may have published JUnit results.")
        return []

    print("| Report | Result | ⏱️ Time | ✅ Passed | ❌ Failed | 💥 Errors | ⏭️ Skipped | 🛑 Aborted |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    reports = []
    for path in paths:
        job = path.stem.removeprefix("otr-")
        try:
            tests, duration, exit_code = read_report(path)
        except (ET.ParseError, OSError, KeyError, ValueError):
            print(f"| {markdown_cell(job)} | ⚠️ Unreadable log | — | — | — | — | — | — |")
            continue
        counts = Counter(test.status for test in tests)
        cells = " | ".join(str(counts[status]) for status in ICONS)
        result = matrix_result(counts, duration, exit_code)
        print(f"| {markdown_cell(job)} | {result} | {format_time(duration)} | {cells} |")
        reports.append((job, tests))

    for job, tests in reports:
        render_details(job, tests)
    return reports


def write_csv(path, reports):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("report", "test", "status", "seconds"))
        for job, tests in reports:
            for test in tests:
                writer.writerow((job, test.name, test.status, f"{test.seconds:.6f}"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", help="Path or recursive glob for PHPUnit OTR event logs")
    parser.add_argument("--csv-path", default="", help="Optional per-test CSV output file")
    args = parser.parse_args()
    paths = sorted(Path(path) for path in glob.glob(args.reports, recursive=True) if Path(path).is_file())
    reports = render(paths)
    if args.csv_path and reports:
        write_csv(Path(args.csv_path), reports)
        if "GITHUB_OUTPUT" in os.environ:
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write(f"csv-path={args.csv_path}\n")
