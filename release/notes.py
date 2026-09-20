#!/usr/bin/env python3
"""notes.py - build the tag message and release notes from the merged PR.

WHY IT READS THE EVENT PAYLOAD AND NOT EIGHT INPUTS
  A composite action cannot see `github.event` the way a workflow can, and
  passing the title, body, number, url, merge sha and merger as inputs would
  be six chances to wire one wrong. GITHUB_EVENT_PATH is the same payload the
  workflow reads, so the action reads it directly.

WHY THE TEXT NEVER REACHES A SHELL
  A pull request title and body are text somebody else wrote. They are read
  from the JSON here and written to a file; nothing is interpolated into a
  command line, where a backtick or a $( would be executed.

USAGE
  python3 release/notes.py --version v1.2.0 --previous v1.1.0 --bump minor \\
      [--event <path>] [--repo-url https://github.com/owner/repo]

Created: 2026-09-20
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5, 2026-09-20
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def build(pr: dict, version: str, previous: str, bump: str,
          repo_url: str) -> str:
    title = (pr.get("title") or version).strip()
    number, url = pr.get("number"), pr.get("html_url", "")
    out = [title, ""]
    if number:
        out.append(f"A {bump} release, merged from #{number}: {url}".rstrip())
        out.append("")
    body = (pr.get("body") or "").strip()
    if body:
        out += [body, ""]
    if previous and repo_url:
        out.append(f"Full changelog: {repo_url}/compare/{previous}...{version}")
    return "\n".join(out).rstrip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", required=True)
    ap.add_argument("--previous", default="")
    ap.add_argument("--bump", default="")
    ap.add_argument("--event", default=os.environ.get("GITHUB_EVENT_PATH", ""))
    ap.add_argument("--repo-url", default="")
    args = ap.parse_args(argv)
    pr = {}
    if args.event:
        try:
            with open(args.event, encoding="utf-8") as fh:
                pr = json.load(fh).get("pull_request") or {}
        except (OSError, ValueError) as exc:
            print(f"notes: cannot read the event payload {args.event}: {exc}",
                  file=sys.stderr)
            return 2
    sys.stdout.write(build(pr, args.version, args.previous, args.bump,
                           args.repo_url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
