"""Render PHPUnit OTR event logs as a GitHub Actions job summary."""

from collections import Counter
from html import escape
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


EVENTS = "{https://schemas.opentest4j.org/reporting/events/0.2.0}"
STATUSES = ("SUCCESSFUL", "FAILED", "ERRORED", "SKIPPED", "ABORTED")
FAILURE_LIMIT = 20


def read_report(path):
    root = ET.parse(path).getroot()
    if root.tag != EVENTS + "events":
        raise ValueError("Expected an OTR event log")

    starts = {event.attrib["id"]: event for event in root.findall(EVENTS + "started")}
    parents = {event.get("parentId") for event in starts.values()}
    counts = Counter()
    failures = []
    for event in root.findall(EVENTS + "finished"):
        test_id = event.attrib["id"]
        start = starts[test_id]
        if test_id in parents or start.get("parentId") is None:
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
        counts[status] += 1
        if status in ("FAILED", "ERRORED", "ABORTED") and len(failures) < FAILURE_LIMIT:
            message = result.find("{*}reason")
            if message is None:
                message = result.find("{*}throwable")
            detail = " ".join(" ".join(message.itertext()).split()) if message is not None else ""
            failures.append((name, status, detail[:300]))
    return counts, failures


def render(directory):
    print("## PHPUnit Open Test Report\n")
    print("| Matrix job | Passed | Failed | Errors | Skipped | Aborted |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    failures = []
    missing = []
    for artifact in sorted(directory.glob("test-results-*")):
        name = artifact.name.removeprefix("test-results-")
        path = artifact / f"otr-{name}.xml"
        if not path.is_file():
            missing.append(f"{name} (no OTR log)")
            continue
        try:
            counts, results = read_report(path)
        except (ET.ParseError, KeyError, ValueError):
            missing.append(f"{name} (unreadable OTR log)")
            continue
        print(f"| {escape(name)} | " + " | ".join(str(counts[status]) for status in STATUSES) + " |")
        failures.extend((name, *result) for result in results[:max(0, FAILURE_LIMIT - len(failures))])

    if failures:
        print(f"\n### Failed, errored, or aborted tests (up to {FAILURE_LIMIT})\n")
        for job, name, status, message in failures:
            detail = f" — {escape(message)}" if message else ""
            print(f"- {escape(job)} · {escape(name)} · {status}{detail}")

    if missing:
        print("\nUnavailable: " + ", ".join(escape(name) for name in missing) + ".")
    elif not any(directory.glob("test-results-*")):
        print("\nNo test artifacts were available.")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
