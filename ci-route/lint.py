#!/usr/bin/env python3
"""lint.py - workflow hygiene that the routing decision depends on.

WHY IT EXISTS
  route.py decides where a MATLAB job may run. That decision is worth
  nothing if a workflow file next to it still says `runs-on: [self-hosted]`
  literally, or listens to a trigger that hands a fork the base repository's
  secrets. Both mistakes are one line long and invisible in review among
  three hundred lines of comments. This file finds them mechanically.

WHAT IT IS NOT
  Not a security control. It reads the workflow files of the commit under
  test, and a pull request can edit those. The controls are the organisation
  and repository settings in docs/CI_GUIDE.md section 3; this is the check
  that the repository's own files agree with them, so drift is red rather
  than discovered.

RULES
  W1  A job selects the self-hosted runner literally (`runs-on:` or a matrix
      `os:` naming self-hosted) instead of through needs.route.outputs.
      Exempt: a job of a reusable workflow (its only trigger workflow_call)
      whose own `if:` admits by triggering_actor - the shape of
      matlab-local.yml v2, where the admission is that condition.
  W2  The workflow listens to pull_request_target, issue_comment or
      workflow_run: triggers that run with the base repository's write token
      and secrets on behalf of somebody else's code.
  W3  A job takes its runner from needs.route.outputs but does not list
      `route` in its needs - the expression would be empty.

USAGE
  python3 lint.py <workflow-dir-or-files...>    exit 0 clean, 1 findings

Created: 2026-11-13
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5.5, 2026-11-13
"""
from __future__ import annotations

import pathlib
import re
import sys

FORBIDDEN_TRIGGERS = ("pull_request_target", "issue_comment", "workflow_run")


def _strip_comment(line: str) -> str:
    # A '#' starts a comment unless it sits inside quotes; workflow values in
    # this organisation never quote a '#', so the simple cut is sufficient.
    out, quote = [], None
    for ch in line:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#":
            break
        out.append(ch)
    return "".join(out).rstrip()


def _jobs(lines):
    """Yield (job_id, [body lines]) for the top-level `jobs:` mapping."""
    in_jobs, job, body, indent = False, None, [], None
    for raw in lines:
        line = _strip_comment(raw)
        if not line.strip():
            continue
        lead = len(line) - len(line.lstrip())
        if lead == 0:
            if job:
                yield job, body
                job, body = None, []
            in_jobs = line.startswith("jobs:")
            continue
        if not in_jobs:
            continue
        if indent is None:
            indent = lead
        if lead == indent and line.strip().endswith(":"):
            if job:
                yield job, body
            job, body = line.strip()[:-1], []
        elif job:
            body.append(line)
    if job:
        yield job, body


def findings(path) -> set:
    p = pathlib.Path(path)
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return {f"{p.name}: unreadable: {exc}"}
    out = set()
    text = "\n".join(_strip_comment(l) for l in lines)
    # W2: any forbidden trigger as a key under `on:` (or inline list).
    for trig in FORBIDDEN_TRIGGERS:
        if re.search(rf"(^|[\s\[,]){trig}\s*[:\],]|^\s*-\s*{trig}\s*$|"
                     rf"^on:\s*{trig}\s*$", text, re.M):
            out.add(f"{p.name}: W2 trigger '{trig}'")
    on_block = re.search(r"^on:\s*\n((?:[ \t]+.*\n?)*)", text + "\n", re.M)
    triggers = re.findall(r"^  (\w[\w-]*)\s*:", on_block.group(1), re.M) if on_block else []
    reusable = triggers == ["workflow_call"]
    for job, body in _jobs(lines):
        joined = "\n".join(body)
        literal = re.search(r"^\s*(runs-on|os)\s*:.*self-hosted", joined, re.M) or \
            re.search(r"^\s*-\s*self-hosted\s*$", joined, re.M)
        admitted = reusable and re.search(r"^\s*if\s*:", joined, re.M) and \
            "github.triggering_actor ==" in joined
        if literal and not admitted:
            out.add(f"{p.name}: W1 job '{job}' selects self-hosted literally")
        if "needs.route.outputs" in joined:
            m = re.search(r"^\s*needs\s*:\s*(.*)$", joined, re.M)
            listed = m.group(1) if m else ""
            if not re.search(r"(^|[\[\s,])route([\]\s,]|$)", listed):
                out.add(f"{p.name}: W3 job '{job}' reads needs.route.outputs "
                        "without needing route")
    return out


def lint(targets) -> set:
    out = set()
    for t in targets:
        t = pathlib.Path(t)
        files = sorted(list(t.glob("*.yml")) + list(t.glob("*.yaml"))) \
            if t.is_dir() else [t]
        for f in files:
            out |= findings(f)
    return out


def main(argv=None) -> int:
    args = (argv if argv is not None else sys.argv[1:]) or [".github/workflows"]
    found = sorted(lint(args))
    for f in found:
        print(f"::error title=ci-route lint::{f}")
    print(f"ci-route lint: {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
