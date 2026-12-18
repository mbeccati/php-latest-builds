"""Render PHPUnit OTR event logs as a GitHub Actions job summary."""

from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


EVENTS = "{https://schemas.opentest4j.org/reporting/events/0.2.0}"
STATUSES = ("SUCCESSFUL", "FAILED", "ERRORED", "SKIPPED", "ABORTED")
FAILURE_LIMIT = 20


def elapsed(start, finish):
    duration = datetime.fromisoformat(finish.attrib["time"]) - datetime.fromisoformat(start.attrib["time"])
    seconds = duration.total_seconds()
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
    counts = Counter()
    failures = []
    duration = "—"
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
        counts[status] += 1
        if status in ("FAILED", "ERRORED", "ABORTED") and len(failures) < FAILURE_LIMIT:
            message = result.find("{*}reason")
            if message is None:
                message = result.find("{*}throwable")
            detail = " ".join(" ".join(message.itertext()).split()) if message is not None else ""
            failures.append((name, status, elapsed(start, event), detail[:300]))
    return counts, failures, duration, exit_code


def render(directory):
    print("## PHPUnit Open Test Report\n")
    print("| Matrix job | Result | ⏱️ Time | ✅ Passed | ❌ Failed | 💥 Errors | ⏭️ Skipped | 🛑 Aborted |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    failures = []
    artifacts = sorted(directory.glob("test-results-*"))
    for artifact in artifacts:
        name = artifact.name.removeprefix("test-results-")
        path = artifact / f"otr-{name}.xml"
        if not path.is_file():
            print(f"| {escape(name)} | ⚪ No OTR log | — | — | — | — | — | — |")
            continue
        try:
            counts, results, duration, exit_code = read_report(path)
        except (ET.ParseError, KeyError, ValueError):
            print(f"| {escape(name)} | ⚠️ Unreadable log | — | — | — | — | — | — |")
            continue
        if counts["FAILED"] or counts["ERRORED"] or exit_code not in (None, "0"):
            result = "❌ Failed"
        elif counts["ABORTED"] or duration == "—":
            result = "🛑 Incomplete"
        elif counts["SUCCESSFUL"]:
            result = "✅ Passed"
        elif counts["SKIPPED"]:
            result = "⏭️ Skipped"
        else:
            result = "⚪ No tests"
        cells = " | ".join(str(counts[status]) for status in STATUSES)
        print(f"| {escape(name)} | {result} | {duration} | {cells} |")
        failures.extend((name, *result) for result in results[:max(0, FAILURE_LIMIT - len(failures))])

    if failures:
        print(f"\n### Failed, errored, or aborted tests (up to {FAILURE_LIMIT})\n")
        icons = {"FAILED": "❌", "ERRORED": "💥", "ABORTED": "🛑"}
        for job, name, status, duration, message in failures:
            detail = f" — {escape(message)}" if message else ""
            print(f"- {icons[status]} <code>{escape(name)}</code> · {escape(job)} · {duration}{detail}")

    if not artifacts:
        print("\nNo test artifacts were available.")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
