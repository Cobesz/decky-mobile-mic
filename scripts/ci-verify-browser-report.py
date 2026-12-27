#!/usr/bin/env python3
"""Fail package CI if either required browser did not run cleanly."""

import argparse
import json
from pathlib import Path

REQUIRED_PROJECTS = {"chromium", "mobile-webkit"}


def verify(report):
    seen = set()

    def check_suite(suite):
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                if (test["status"] != "expected" or test["expectedStatus"] != "passed"
                        or [attempt["status"] for attempt in test["results"]] != ["passed"]):
                    raise ValueError(f"{test['projectName']}: did not pass on first attempt: {spec['title']}")
                seen.add(test["projectName"])
        for child in suite.get("suites", []):
            check_suite(child)

    if report["errors"]:
        raise ValueError("Playwright reported global errors")
    for suite in report["suites"]:
        check_suite(suite)
    if not REQUIRED_PROJECTS <= seen:
        raise ValueError("Required projects did not run: " + ", ".join(sorted(REQUIRED_PROJECTS - seen)))
    return sorted(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print("Packaged E2E passed without skips or retries: " + ", ".join(verify(json.loads(args.report.read_text()))))
