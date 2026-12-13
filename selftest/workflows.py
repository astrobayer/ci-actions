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
         Claude Opus 5.5, 2026-11-21; the hosted admission (section 1b)
         with Anthropic Claude Fable 5.2, 2026-12-13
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


# --- a small evaluator for GitHub Actions expressions ---------------------
# Enough of the language for the admission and runs-on expressions: literals,
# property paths, ! == != && || ( ), format(), fromJSON(). Semantics as GitHub
# documents them: && and || return an operand, not a boolean; == between
# strings is case-insensitive; a missing property is null.
_TOK = re.compile(r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>\d+(?:\.\d+)?)|(?P<op>==|!=|&&|\|\||[!(),.\[\]])"
                  r"|(?P<id>[A-Za-z_][A-Za-z0-9_-]*))")


def _tokens(src):
    pos, out = 0, []
    src = src.strip()
    while pos < len(src):
        m = _TOK.match(src, pos)
        if not m or m.end() == pos:
            raise ValueError(f"cannot read {src[pos:pos+20]!r}")
        pos = m.end()
        for kind in ("str", "num", "op", "id"):
            if m.group(kind) is not None:
                out.append((kind, m.group(kind)))
                break
    return out


def truthy(v):
    return not (v is None or v is False or v == "" or v == 0)


def _eq(a, b):
    if isinstance(a, str) and isinstance(b, str):
        return a.lower() == b.lower()
    return a == b


def evaluate(src, ctx):
    toks = _tokens(src)
    i = 0

    def peek():
        return toks[i] if i < len(toks) else (None, None)

    def take(val=None):
        nonlocal i
        t = toks[i]
        if val is not None and t[1] != val:
            raise ValueError(f"expected {val}, got {t[1]}")
        i += 1
        return t

    def primary():
        kind, val = peek()
        if val == "(":
            take("("); v = or_(); take(")"); return v
        if val == "!":
            take("!"); return not truthy(primary())
        if kind == "str":
            take(); return val[1:-1].replace("''", "'")
        if kind == "num":
            take(); return float(val)
        if kind == "id":
            take()
            if val in ("true", "false"):
                return val == "true"
            if val == "null":
                return None
            if peek()[1] == "(":
                take("("); args = []
                while peek()[1] != ")":
                    args.append(or_())
                    if peek()[1] == ",":
                        take(",")
                take(")")
                if val == "format":
                    s = args[0]
                    for k, a in enumerate(args[1:]):
                        s = s.replace("{" + str(k) + "}", "" if a is None else str(a))
                    return s
                if val == "fromJSON":
                    import json
                    return json.loads(args[0])
                raise ValueError(f"function {val} not supported")
            v = ctx.get(val)
            while peek()[1] == ".":
                take("."); _, name = take()
                v = v.get(name) if isinstance(v, dict) else None
            return v
        raise ValueError(f"unexpected {val}")

    def cmp_():
        v = primary()
        while peek()[1] in ("==", "!="):
            op = take()[1]; w = primary()
            v = _eq(v, w) if op == "==" else not _eq(v, w)
        return v

    def and_():
        v = cmp_()
        while peek()[1] == "&&":
            take(); w = cmp_()
            v = w if truthy(v) else v
        return v

    def or_():
        v = and_()
        while peek()[1] == "||":
            take(); w = and_()
            v = v if truthy(v) else w
        return v

    out = or_()
    if i != len(toks):
        raise ValueError(f"trailing {toks[i:]}")
    return out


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
    mjob = local["jobs"]["matlab"]
    check("v2: no gate job on a hosted runner", list(local["jobs"]) == ["matlab"], str(list(local["jobs"])))

    # --- 1. the admission decides as the guide says ---------------------
    cond = mjob["if"]
    check("owner is a literal in the condition", f"'{OWNER}'" in cond and "inputs.owner" not in cond, cond)
    def ctx(event="pull_request", actor=OWNER, trigger=OWNER, head=REPO, ref="refs/pull/1/merge",
            dispatch_only=False, label=""):
        return {"github": {"event_name": event, "actor": actor, "triggering_actor": trigger,
                           "repository": REPO, "ref": ref,
                           "event": {"pull_request": {"head": {"repo": {"full_name": head}}} if event == "pull_request" else None,
                                     "repository": {"default_branch": "main"}}},
                "inputs": {"dispatch-only": dispatch_only, "label": label}}
    cases = [
        ("owner's PR from a branch runs", ctx(), True),
        ("fork PR is skipped", ctx(head="someone/toolbox"), False),
        ("PR pushed by someone else is skipped", ctx(actor="someone"), False),
        ("owner's PR re-run by someone else is skipped", ctx(trigger="someone"), False),
        ("PR to a dispatch-only job is skipped", ctx(dispatch_only=True), False),
        ("manual run by the owner runs", ctx(event="workflow_dispatch", head=None), True),
        ("manual run by someone else is skipped", ctx(event="workflow_dispatch", trigger="someone"), False),
        ("dispatch-only manual run by the owner runs", ctx(event="workflow_dispatch", dispatch_only=True), True),
        ("schedule on main runs", ctx(event="schedule", ref="refs/heads/main"), True),
        ("schedule elsewhere is skipped", ctx(event="schedule", ref="refs/heads/other"), False),
        ("schedule of a dispatch-only job is skipped",
         ctx(event="schedule", ref="refs/heads/main", dispatch_only=True), False),
        ("pull_request_target is refused", ctx(event="pull_request_target"), False),
        ("push is refused", ctx(event="push"), False),
        ("workflow_run is refused", ctx(event="workflow_run"), False),
    ]
    for label, c, want in cases:
        try:
            got = truthy(evaluate(cond, c))
        except Exception as exc:  # an expression this evaluator cannot read is a failure, not a pass
            got = f"error: {exc}"
        check(f"admission: {label}", got is want, f"want {want}, got {got}")

    # --- 1b. the hosted admission (v3.0.0, CI_GUIDE D-29) -----------------
    # Developers only: a member's pull request from a fork, or the owner's
    # manual run. The owner's own branches are tested locally, not here.
    hjob = hosted["jobs"]["matlab"]
    hcond = hjob.get("if", "")
    check("hosted: the job has an admission", hcond != "", "no if:")
    check("hosted: owner is a literal, no input takes part in the admission",
          f"'{OWNER}'" in hcond and "inputs." not in hcond and "vars." not in hcond and "matrix." not in hcond, hcond)
    def hctx(event="pull_request", head="member/toolbox", assoc="MEMBER", trigger="member"):
        pr = {"head": {"repo": {"full_name": head} if head else None}, "author_association": assoc}
        return {"github": {"event_name": event, "actor": trigger, "triggering_actor": trigger, "repository": REPO,
                           "ref": "refs/pull/1/merge",
                           "event": {"pull_request": pr if event.startswith("pull_request") else None}},
                "inputs": {}}
    hcases = [
        ("a member's fork PR runs", hctx(), True),
        ("the owner's fork PR runs (a member too)", hctx(head=f"{OWNER}/toolbox", trigger=OWNER), True),
        ("the owner's PR from a branch is skipped (tested locally)", hctx(head=REPO, trigger=OWNER), False),
        ("a member's PR from a branch is skipped", hctx(head=REPO), False),
        ("an outsider's fork PR is skipped (NONE)", hctx(head="someone/toolbox", assoc="NONE", trigger="someone"), False),
        ("a first-time contributor's fork PR is skipped", hctx(head="someone/toolbox", assoc="FIRST_TIME_CONTRIBUTOR"), False),
        ("an earlier contributor's fork PR is skipped", hctx(head="someone/toolbox", assoc="CONTRIBUTOR"), False),
        ("an outside collaborator's fork PR is skipped", hctx(head="someone/toolbox", assoc="COLLABORATOR"), False),
        ("an outsider's fork PR approved and re-run by the owner is skipped",
         hctx(head="someone/toolbox", assoc="NONE", trigger=OWNER), False),
        ("a fork PR without an association is skipped", hctx(assoc=None), False),
        ("a member's PR from a deleted fork still needs the association", hctx(head=None, assoc="NONE"), False),
        ("manual run by the owner runs", hctx(event="workflow_dispatch", trigger=OWNER), True),
        ("manual run by a member is skipped", hctx(event="workflow_dispatch"), False),
        ("pull_request_target is refused", hctx(event="pull_request_target"), False),
        ("push is refused", hctx(event="push", trigger=OWNER), False),
        ("schedule is refused", hctx(event="schedule", trigger=OWNER), False),
        ("workflow_run is refused", hctx(event="workflow_run", trigger=OWNER), False),
    ]
    for label, c, want in hcases:
        try:
            got = truthy(evaluate(hcond, c))
        except Exception as exc:
            got = f"error: {exc}"
        check(f"hosted admission: {label}", got is want, f"want {want}, got {got}")
    check("hosted: runs on the matrix image only, never a self-hosted label",
          hjob["runs-on"] == "${{ matrix.os }}" and "self-hosted" not in str(hjob), str(hjob["runs-on"]))

    # --- 2. the runner labels ---------------------------------------------
    ro = mjob["runs-on"]
    inner = ro.strip()[3:-2].strip() if ro.strip().startswith("${{") else ro
    lcases = [
        ("no extra label", "", ["self-hosted", "local"]),
        ("bigmem", "bigmem", ["self-hosted", "local", "bigmem"]),
        ("pool-writer", "pool-writer", ["self-hosted", "local", "pool-writer"]),
        ("an injected list stays inside self-hosted, local", 'x", "ubuntu-latest',
         ["self-hosted", "local", "x", "ubuntu-latest"]),
    ]
    for label, value, want in lcases:
        got = evaluate(inner, ctx(label=value))
        check(f"runs-on: {label}", got == want, f"want {want}, got {got}")
        check(f"runs-on: {label} keeps self-hosted and local", isinstance(got, list) and got[:2] == ["self-hosted", "local"], str(got))
    first = mjob["steps"][0]
    allowed = re.search(r"\$allowed = @\(([^)]*)\)", first["run"])
    check("an extra label outside the four fails the first step",
          allowed is not None and sorted(x.strip(" '") for x in allowed.group(1).split(","))
          == sorted(["", "bigmem", "speed", "pool-writer", "a8"]) and "exit 1" in first["run"], first["run"][:200])

    # --- 3. the static checks ---------------------------------------------
    st = step(mjob, "Static checks")
    check("static checks run only when a script is given", st.get("if") == "inputs.script != ''", str(st.get("if")))
    prelude = st["env"]["STATIC_PRELUDE"]
    check("static checks stop at the first failing line", prelude.startswith("set -eo pipefail"), prelude)
    check("the script reaches bash through env, never interpolated",
          "${{" not in st["run"] and "${{" not in prelude, st["run"])
    check("static checks find Git's bash, not the PATH's",
          "Get-Command git" in st["run"] and "bin\\bash.exe" in st["run"] and "exit $LASTEXITCODE" in st["run"], st["run"])
    # v2.1.1: Windows PowerShell 5.1 strips embedded double quotes from a
    # native argument, so a script passed on bash's command line ran only its
    # first word. The script must reach bash as a file.
    check("the script reaches bash as a file, never on its command line",
          "& $bash -c" not in st["run"] and "WriteAllText" in st["run"] and "& $bash $file" in st["run"], st["run"])
    check("git in the script trusts the checkout (a step-local global config)",
          "$env:GIT_CONFIG_GLOBAL = $cfg" in st["run"] and "directory = " in st["run"]
          and "GITHUB_WORKSPACE" in st["run"] and st["run"].index("GIT_CONFIG_GLOBAL") < st["run"].index("& $bash $file"),
          st["run"])
    with tempfile.TemporaryDirectory() as tmp:
        for label, script, want, marker in (
                ("a passing script passes and runs to its end", "true\necho ok", 0, True),
                ("a failing middle line fails", "true\nfalse\necho after", 1, False),
                ("a failing pipe fails", "false | cat", 1, False),
                ("every line of a multi-word script runs", "x=1\ntest \"$x\" = 1\necho second", 0, True),
                ("a quoted argument stays one argument", 'set -- "a b"\ntest $# -eq 1', 0, True)):
            # the file the step writes: prelude, script, the end marker
            text = (prelude.replace("python3 --version\n", "") + "\n" + script + "\n"
                    + 'echo "static checks: the script ran to its end"' + "\n")
            f = os.path.join(tmp, "ci-static-checks.sh")
            with open(f, "w") as fh:
                fh.write(text)
            proc = subprocess.run(["bash", f], capture_output=True, text=True, cwd=tmp)
            ran = "static checks: the script ran to its end" in proc.stdout
            check(f"static checks: {label}",
                  (proc.returncode == 0) == (want == 0) and ran == marker,
                  f"exit {proc.returncode}, marker {ran}: {proc.stderr[-200:]}")

    # --- 4. structure -----------------------------------------------------
    check("local job declares no permissions of its own (inherits contents: read)",
          "permissions" not in mjob, str(mjob.get("permissions")))
    check("workflow permissions are contents: read only",
          local.get("permissions") == {"contents": "read"} and hosted.get("permissions") == {"contents": "read"},
          f"{local.get('permissions')} / {hosted.get('permissions')}")
    check("a running local job is never cancelled",
          mjob["concurrency"]["cancel-in-progress"] is False, str(mjob["concurrency"]))
    check("the local job needs nothing (no hosted job before it)", "needs" not in mjob, str(mjob.get("needs")))
    rco = mjob["steps"][[s.get("uses", "").startswith("actions/checkout") for s in mjob["steps"]].index(True)]
    check("the repository checkout takes fetch-depth from the input, default 1",
          rco["with"].get("fetch-depth") == "${{ inputs.fetch-depth }}"
          and (local.get(True) or local.get("on"))["workflow_call"]["inputs"]["fetch-depth"]["default"] == 1,
          str(rco["with"]))
    check("the pool's old name is gone", "READING_DATA_POOL:" not in open(os.path.join(WF, "matlab-local.yml")).read(), "")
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
