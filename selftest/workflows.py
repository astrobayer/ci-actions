#!/usr/bin/env python3
"""workflows.py - fault injection for the shared workflows matlab-local.yml
and matlab-hosted.yml.

WHY THIS FILE EXISTS
  The gate of matlab-local.yml is the lock that decides who reaches the
  organisation's local machines (CI_GUIDE A.6, lock 1). A lock nobody has
  seen refuse is not evidence. This file runs the gate's own shell script,
  the path filter and the label builder, EXTRACTED FROM THE WORKFLOW FILE
  (not copies of them), against every case the guide names, and asserts the
  decision. It also asserts the structural properties a reviewer would
  otherwise have to re-read on every change: the owner is a literal, the
  local job holds no writing permission, a running local job is never
  cancelled, third-party actions are pinned to a commit.

USAGE
  python3 selftest/workflows.py [--verbose]
  Exit code 0 = every case behaved, 1 = at least one did not.

Created: 2026-11-21
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5.5, 2026-11-21
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, ".github", "workflows")
OWNER = "matweigelt"
REPO = "astrobayer/toolbox"


def load(name: str) -> dict:
    with open(os.path.join(WF, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def step(job: dict, name: str) -> dict:
    for s in job["steps"]:
        if s.get("name") == name:
            return s
    raise KeyError(name)


def run_script(script: str, env: dict, shell: list[str]) -> dict:
    """Run a step's script with env, return what it wrote to GITHUB_OUTPUT."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out")
        open(out, "w").close()
        full = dict(os.environ, GITHUB_OUTPUT=out, RUNNER_TEMP=tmp, **env)
        proc = subprocess.run(shell + [script] if shell[0] != "bash" else ["bash", "-c", script],
                              env=full, capture_output=True, text=True)
        if proc.returncode != 0:
            return {"_exit": str(proc.returncode), "_stdout": proc.stdout + proc.stderr}
        vals = {}
        for line in open(out):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                vals[k] = v
        vals["_stdout"] = proc.stdout
        return vals


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    failures: list[str] = []

    def check(label: str, ok: bool, detail: str = "") -> None:
        if not ok:
            failures.append(f"{label}: {detail}")
        if args.verbose or not ok:
            print(("ok   " if ok else "FAIL ") + label + (f"  [{detail}]" if detail and not ok else ""))

    local = load("matlab-local.yml")
    hosted = load("matlab-hosted.yml")
    gate = local["jobs"]["gate"]
    decide = step(gate, "Decide")

    # --- 1. the gate decides as the guide says -------------------------
    base = dict(step_env := {k: v for k, v in decide["env"].items() if k == "OWNER"})
    check("owner is a literal, not an input", step_env.get("OWNER") == OWNER, str(step_env))
    pr = dict(base, EVENT="pull_request", ACTOR=OWNER, TRIGGER=OWNER, REPO=REPO,
              HEAD_REPO=REPO, REF="refs/pull/1/merge", DEFAULT_REF="refs/heads/main",
              DISPATCH_ONLY="false")
    cases = [
        ("owner's PR from a branch runs", pr, "true"),
        ("fork PR is skipped", dict(pr, HEAD_REPO="someone/toolbox"), "false"),
        ("PR pushed by someone else is skipped", dict(pr, ACTOR="someone"), "false"),
        ("owner's PR re-run by someone else is skipped", dict(pr, TRIGGER="someone"), "false"),
        ("PR to a dispatch-only job is skipped", dict(pr, DISPATCH_ONLY="true"), "false"),
        ("manual run by the owner runs", dict(pr, EVENT="workflow_dispatch", HEAD_REPO=""), "true"),
        ("manual run by someone else is skipped",
         dict(pr, EVENT="workflow_dispatch", HEAD_REPO="", TRIGGER="someone"), "false"),
        ("dispatch-only manual run by the owner runs",
         dict(pr, EVENT="workflow_dispatch", HEAD_REPO="", DISPATCH_ONLY="true"), "true"),
        ("schedule on main runs", dict(pr, EVENT="schedule", HEAD_REPO="", REF="refs/heads/main"), "true"),
        ("schedule elsewhere is skipped",
         dict(pr, EVENT="schedule", HEAD_REPO="", REF="refs/heads/other"), "false"),
        ("schedule of a dispatch-only job is skipped",
         dict(pr, EVENT="schedule", HEAD_REPO="", REF="refs/heads/main", DISPATCH_ONLY="true"), "false"),
        ("pull_request_target is refused", dict(pr, EVENT="pull_request_target"), "false"),
        ("push is refused", dict(pr, EVENT="push"), "false"),
        ("workflow_run is refused", dict(pr, EVENT="workflow_run"), "false"),
    ]
    for label, env, want in cases:
        got = run_script(decide["run"], env, ["bash"])
        check(f"gate: {label}", got.get("run") == want, f"want {want}, got {got}")

    # --- 2. the path filter ---------------------------------------------
    filt = step(gate, "Filter")
    py = filt["run"].split("<<'PY'\n", 1)[1].rsplit("PY", 1)[0]
    with tempfile.TemporaryDirectory() as tmp:
        changed = os.path.join(tmp, "changed.txt")
        fcases = [
            ("a matching file runs", "+pkg/**\nci/*.m", ["+pkg/sub/readL1b.m", "README.md"], "true"),
            ("no matching file skips", "+pkg/**", ["README.md", "docs/x.html"], "false"),
            ("an empty change list skips", "+pkg/**", [], "false"),
            ("a pattern with blanks and empty lines works", "  \n  ci/*.m  \n", ["ci/runCI.m"], "true"),
        ]
        for label, pats, files, want in fcases:
            with open(changed, "w") as fh:
                fh.write("\n".join(files) + ("\n" if files else ""))
            got = run_script(py, {"PATTERNS": pats, "CHANGED": changed}, ["python3", "-c"])
            check(f"filter: {label}", got.get("run") == want, f"want {want}, got {got}")

    # --- 3. the label builder -------------------------------------------
    lab = step(gate, "Labels")
    py = lab["run"].split("<<'PY'\n", 1)[1].rsplit("PY", 1)[0]
    lcases = [
        ("no extra label", "[]", '["self-hosted", "local"]'),
        ("bigmem", '["bigmem"]', '["self-hosted", "local", "bigmem"]'),
        ("pool-writer and a8", '["pool-writer", "a8"]', '["self-hosted", "local", "pool-writer", "a8"]'),
        ("an unknown label is refused", '["ubuntu-latest"]', None),
        ("a non-list is refused", '"bigmem"', None),
    ]
    for label, value, want in lcases:
        got = run_script(py, {"LABELS": value}, ["python3", "-c"])
        if want is None:
            check(f"labels: {label}", "_exit" in got, f"accepted: {got}")
        else:
            check(f"labels: {label}", got.get("runs-on") == want, f"want {want}, got {got}")

    # --- 4. structure -----------------------------------------------------
    mjob = local["jobs"]["matlab"]
    check("local job declares no permissions of its own (inherits contents: read)",
          "permissions" not in mjob, str(mjob.get("permissions")))
    check("workflow permissions are contents: read only",
          local.get("permissions") == {"contents": "read"} and hosted.get("permissions") == {"contents": "read"},
          f"{local.get('permissions')} / {hosted.get('permissions')}")
    check("gate may read pull requests and nothing more",
          gate.get("permissions") == {"contents": "read", "pull-requests": "read"}, str(gate.get("permissions")))
    check("a running local job is never cancelled",
          mjob["concurrency"]["cancel-in-progress"] is False, str(mjob["concurrency"]))
    check("the local job waits for the gate and its decision",
          mjob["needs"] == "gate" and "needs.gate.outputs.run == 'true'" in mjob["if"], mjob.get("if", ""))
    check("the local job runs only on self-hosted, local (+ allowed labels)",
          mjob["runs-on"] == "${{ fromJSON(needs.gate.outputs.runs-on) }}", str(mjob["runs-on"]))
    for name, wf in (("matlab-local", local), ("matlab-hosted", hosted)):
        on = wf.get(True) or wf.get("on")
        check(f"{name} is only callable", list(on) == ["workflow_call"], str(list(on)))
        text = open(os.path.join(WF, f"{name}.yml"), encoding="utf-8").read()
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        for m in re.finditer(r"uses:\s*([\w.-]+/[\w.-]+)(?:/[\w./-]+)?@(\S+)", code):
            check(f"{name}: {m.group(1)} pinned to a commit",
                  re.fullmatch(r"[0-9a-f]{40}", m.group(2)) is not None, m.group(2))
        check(f"{name}: every checkout drops its credentials",
              text.count("actions/checkout@") == text.count("persist-credentials: false"),
              f"{text.count('actions/checkout@')} checkouts")
        check(f"{name}: no pull_request_target", "pull_request_target" not in text.split("\nname:", 1)[1]
              .replace("pull_request_target is", ""), "")

    print(f"{'OK' if not failures else 'FAILED'}: "
          f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
