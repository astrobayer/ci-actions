#!/usr/bin/env python3
"""run.py - fault injection for the audit, the generator and the release,
and one source-hygiene check over this repository's own Python.

WHY THIS FILE EXISTS
  A check nobody has seen fail is not evidence. Every rule in
  matlab-audit/audit.py, the drift detection in matlab-docs/generate.py and
  every refusal in release/nextversion.py is planted with exactly one defect
  here; the rule must fire on it, and the
  healthy tree must stay silent. Two "independent" gates in this organisation
  once checked different lists under similar names - naming which instrument
  establishes a claim, and proving it fires, is the only defence.

WHAT IT ASSERTS, PER INJECTION
  The EXACT set of rules that fire, not merely that the expected one is
  among them. A rule that fires on the wrong defect is as bad as one that
  does not fire at all, and a coupling between two checks - a planted error
  identifier moves the generated catalogue too - is stated here rather than
  discovered later.

USAGE
  python3 selftest/run.py [--verbose]

  Exit code 0 = every injection behaved, 1 = at least one did not.

Created: 2026-09-20
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5, 2026-09-20
"""
from __future__ import annotations

import argparse
import json
import os
import re
import pathlib
import shutil
import subprocess
import sys
import tempfile
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HEALTHY = os.path.join(HERE, "fixtures", "healthy")
TODAY = "2026-09-20"          # frozen, so a future footer date stays future


# --- tiny mutation helpers -----------------------------------------------

def read(tree: str, rel: str) -> str:
    with open(os.path.join(tree, rel), encoding="utf-8") as fh:
        return fh.read()


def write(tree: str, rel: str, text: str) -> None:
    full = os.path.join(tree, rel)
    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def edit(tree: str, rel: str, old: str, new: str) -> None:
    text = read(tree, rel)
    if old not in text:
        raise AssertionError(f"injection target not found in {rel}: {old!r}")
    write(tree, rel, text.replace(old, new, 1))


def drop_lines(tree: str, rel: str, pattern: str, count: int = 1) -> None:
    out, dropped = [], 0
    for line in read(tree, rel).split("\n"):
        if dropped < count and re.search(pattern, line):
            dropped += 1
            continue
        out.append(line)
    if dropped != count:
        raise AssertionError(f"injection dropped {dropped} of {count} lines "
                             f"matching {pattern!r} in {rel}")
    write(tree, rel, "\n".join(out))


def patch_config(tree: str, rel: str, fn) -> None:
    cfg = json.loads(read(tree, rel))
    fn(cfg)
    write(tree, rel, json.dumps(cfg, indent=2) + "\n")


# --- the two instruments --------------------------------------------------

def run_audit(tree: str) -> set:
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "matlab-audit", "audit.py"),
         "--root", tree, "--config", os.path.join(tree, "matlab-audit.json"),
         "--today", TODAY, "--json"],
        capture_output=True, text=True)
    if proc.returncode == 2:
        return {"CONFIG-ERROR"}
    return {f["rule"] for f in json.loads(proc.stdout)["findings"]}


def run_docs(tree: str) -> set:
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "matlab-docs", "generate.py"),
         "--root", tree, "--config", os.path.join(tree, "matlab-docs.json"),
         "--check"], capture_output=True, text=True)
    if proc.returncode == 2:
        return {"CONFIG-ERROR"}
    return {m.group(1) for m in
            re.finditer(r"^(\S+): \[D1\]", proc.stdout, re.M)}


def run_notes(body: str) -> str:
    """The BODY section of the notes generated for a PR whose body is BODY.

    Driven through the real entry point, with a real event payload, because
    what this pins is what a consumer's release actually writes.
    """
    with tempfile.TemporaryDirectory() as tmp:
        event = os.path.join(tmp, "event.json")
        with open(event, "w", encoding="utf-8") as fh:
            json.dump({"pull_request": {"title": "T", "number": 7,
                                        "html_url": "u", "body": body}}, fh)
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "release", "notes.py"),
             "--version", "v1.1.0", "--previous", "v1.0.0", "--bump", "minor",
             "--event", event, "--repo-url", "R"],
            capture_output=True, text=True)
    if proc.returncode != 0:
        return f"EXIT-{proc.returncode}"
    # title, blank, the "A minor release" line, blank; then the body; then a
    # blank and the changelog line.
    lines = proc.stdout.split("\n")
    start, end = 4, len(lines)
    while end > start and (not lines[end - 1].strip()
                           or lines[end - 1].startswith("Full changelog:")):
        end -= 1
    return "\n".join(lines[start:end]).strip()


def run_release(labels, tags) -> object:
    """Return the decision as a dict, or "REFUSED" when it exits 2.

    release/nextversion.py takes the tags on stdin precisely so it can be
    driven from here without a repository.
    """
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "release", "nextversion.py"),
         "--labels-json", json.dumps(labels)],
        input="\n".join(tags), capture_output=True, text=True)
    if proc.returncode == 2:
        return "REFUSED"
    if proc.returncode != 0:
        return f"EXIT-{proc.returncode}"
    out = dict(line.split("=", 1) for line in proc.stdout.split("\n") if "=" in line)
    return {k: v for k, v in out.items() if k in ("bump", "version")}


def run_release_file(contents: str, tags, pattern=None) -> object:
    """Drive the file mode over a version file written for this case."""
    with tempfile.TemporaryDirectory() as box:
        path = os.path.join(box, "Contents.m")
        if contents is not None:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(contents)
        cmd = [sys.executable,
               os.path.join(ROOT, "release", "nextversion.py"),
               "--version-file", path]
        if pattern:
            cmd += ["--version-pattern", pattern]
        proc = subprocess.run(cmd, input="\n".join(tags),
                              capture_output=True, text=True)
    if proc.returncode == 2:
        return "REFUSED"
    if proc.returncode != 0:
        return f"EXIT-{proc.returncode}"
    out = dict(line.split("=", 1) for line in proc.stdout.split("\n") if "=" in line)
    return {k: v for k, v in out.items() if k in ("bump", "version")}


def compile_warnings(paths) -> set:
    """Files whose compilation warns. Returns {"<name>: <reason>"}.

    WHY BOTH WARNING CLASSES
      An invalid escape sequence in a non-raw string is a SyntaxWarning from
      Python 3.12 and only a DeprecationWarning before it. ci-actions' own
      runner has 3.11, GitHub's ubuntu-latest has 3.12+, so filtering only
      SyntaxWarning would check nothing here and everything there - which is
      exactly how v1.3.0 shipped a nextversion.py that warned on every single
      run in every consumer's release job, measured in gracefoReading on
      2026-09-20. A check that cannot fire on the machine that runs it is not
      a check.
    """
    out = set()
    for path in sorted(paths):
        text = pathlib.Path(path).read_text(encoding="utf-8")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                compile(text, str(path), "exec")
            except SyntaxError as exc:
                out.add(f"{os.path.basename(path)}: SyntaxError: {exc.msg}")
                continue
        for w in caught:
            if issubclass(w.category, (SyntaxWarning, DeprecationWarning)):
                out.add(f"{os.path.basename(path)}: {w.message}")
    return out


def sources() -> list:
    return [p for p in pathlib.Path(ROOT).glob("*/*.py")
            if "fixtures" not in p.parts]


def label_findings(path) -> set:
    """What is wrong with a labels file. Empty set = nothing.

    The workflow that consumes this runs `gh label create --force` once per
    entry, on the runner, with no dry run - so a colour GitHub rejects, a
    duplicate name or an empty description is a red job and a half-applied
    set. Every one of them is visible here, for free, before the push.
    """
    out = set()
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        entries = data["labels"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {f"unreadable: {exc}"}
    seen = set()
    for e in entries:
        name = e.get("name", "")
        if not name:
            out.add("an entry with no name")
            continue
        if name in seen:
            out.add(f"{name}: named twice")
        seen.add(name)
        colour = e.get("color", "")
        if not re.fullmatch(r"[0-9a-f]{6}", colour or ""):
            out.add(f"{name}: {colour!r} is not six lower-case hex digits")
        if not (e.get("description") or "").strip():
            out.add(f"{name}: no description")
    return out


def workflow_findings(path) -> set:
    """Whether a workflow that checks out can still read the repository.

    DECLARING A permissions BLOCK REPLACES THE DEFAULT TOKEN SCOPES; it does
    not add to them. So `permissions: issues: write` leaves GITHUB_TOKEN with
    no contents access, and actions/checkout then fails with
    `remote: Repository not found.` - the message a token without contents
    access is shown, which reads like the repository is gone. labels.yml
    shipped that way and died on its first run.

    THE RULE IS DELIBERATELY NARROW: a file that declares NO permissions block
    is not a finding, because the default token already carries contents:
    read. Only a file that declares one AND checks out has to say contents.
    """
    try:
        lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return {f"unreadable: {exc}"}
    blocks, granted, i = 0, False, 0
    while i < len(lines):
        m = re.match(r"^(\s*)permissions:\s*(.*?)\s*$", lines[i])
        if not m:
            i += 1
            continue
        blocks += 1
        indent, inline = len(m.group(1)), m.group(2)
        if inline and not inline.startswith("#"):
            # A scalar (read-all, write-all, {}) or an inline mapping.
            if inline in ("read-all", "write-all") or "contents" in inline:
                granted = True
            i += 1
            continue
        i += 1
        while i < len(lines):
            line = lines[i]
            if not line.strip() or line.lstrip().startswith("#"):
                i += 1
                continue
            if len(line) - len(line.lstrip()) <= indent:
                break
            if re.match(r"^\s*contents\s*:", line):
                granted = True
            i += 1
    if not blocks:
        return set()
    if not re.search(r"uses:\s*actions/checkout", "\n".join(lines)):
        return set()
    if granted:
        return set()
    return {f"{pathlib.Path(path).name}: declares permissions and checks out, "
            "but grants no contents"}

SCALE = "+demoToolbox/scaleSeries.m"
HELPER = "+demoToolbox/+internal/checkFinite.m"

# --- audit injections -----------------------------------------------------
# (rule set expected, name, what is planted)

AUDIT_INJECTIONS = [
    ({"A0"}, "file no profile covers",
     lambda t: write(t, "+demoToolbox/+extra/orphan.m",
                     read(t, HELPER))),
    ({"A1"}, "help block removed",
     lambda t: write(t, HELPER,
                     "function checkFinite(x, factor)\n    disp(x + factor);\nend\n")),
    ({"A2"}, "mandatory section REFERENCES removed",
     lambda t: (drop_lines(t, SCALE, r"^%   REFERENCES$"),
                drop_lines(t, SCALE, r"^%     None\. The function makes"))),
    ({"A3"}, "footer version disagrees with Contents.m",
     lambda t: edit(t, SCALE, "demoToolbox v0.1.0 |", "demoToolbox v9.9.9 |")),
    ({"A4"}, "footer date in the future",
     lambda t: edit(t, SCALE, "| 2026-09-20 11:00", "| 2099-01-01 11:00")),
    ({"A5", "A10"}, "identifier documented that nothing raises or names",
     lambda t: edit(t, SCALE,
                    "%       demoToolbox:scaleSeries:empty      - x holds no samples.",
                    "%       demoToolbox:scaleSeries:empty      - x holds no samples.\n"
                    "%       demoToolbox:scaleSeries:neverRaised - nothing raises this.")),
    ({"A6"}, "identifier raised that nothing documents",
     lambda t: edit(t, SCALE, "    y = x * factor;",
                    "    if factor == 0\n"
                    "        error(\"demoToolbox:scaleSeries:undocumented\", \"no.\");\n"
                    "    end\n    y = x * factor;")),
    ({"A7", "A10"}, "identifier without the toolbox prefix",
     lambda t: (edit(t, SCALE, "demoToolbox:scaleSeries:notFinite",
                     "wrongPrefix:scaleSeries:notFinite"),
                edit(t, HELPER, "demoToolbox:scaleSeries:notFinite",
                     "wrongPrefix:scaleSeries:notFinite"))),
    ({"A8"}, "INPUTS entry without its (size)",
     lambda t: edit(t, SCALE, "%     x       (1,:) double   same as y",
                    "%     x       double   same as y")),
    ({"A9", "A10"}, "documented identifier not under a cause heading",
     lambda t: drop_lines(t, SCALE, r"^%     Input geometry:$")),
    ({"A10"}, "catalogue edited by hand",
     lambda t: write(t, "docs/errorIdentifiers.md",
                     read(t, "docs/errorIdentifiers.md") + "\nstale row\n")),
    ({"A11"}, "exemption that no longer hides anything",
     lambda t: patch_config(t, "matlab-audit.json", lambda c: c.setdefault(
         "exemptions", []).append(
             {"file": SCALE, "rule": "A2",
              "reason": "planted by the self-test: nothing to hide"}))),
    (set(), "an exemption with a reason silences its own finding",
     lambda t: (drop_lines(t, SCALE, r"^%   REFERENCES$"),
                drop_lines(t, SCALE, r"^%     None\. The function makes"),
                patch_config(t, "matlab-audit.json", lambda c: c.setdefault(
                    "exemptions", []).append(
                        {"file": SCALE, "rule": "A2",
                         "reason": "planted by the self-test: REFERENCES is "
                                   "removed on purpose"})))),
    ({"CONFIG-ERROR"}, "exemption without a reason refuses to run",
     lambda t: patch_config(t, "matlab-audit.json", lambda c: c.setdefault(
         "exemptions", []).append({"file": SCALE, "rule": "A2"}))),
    ({"CONFIG-ERROR"}, "version authority that does not hold a version",
     lambda t: edit(t, "+demoToolbox/Contents.m", "% Version 0.1.0",
                    "% version withheld")),
]

# --- generator injections -------------------------------------------------

DOCS_INJECTIONS = [
    ({"html/demoToolbox.scaleSeries.html"}, "help text edited, page not",
     lambda t: edit(t, SCALE, "Multiplies a finite series",
                    "Multiplies a finite series, differently now,")),
    ({"html/index.html"}, "a generated page deleted",
     lambda t: os.remove(os.path.join(t, "html", "index.html"))),
    ({"html/demoToolbox.scaleSeries.html", "tests/TestHelpExamples.m"},
     "an EXAMPLE added but the executed-documentation class not regenerated",
     lambda t: edit(t, SCALE,
                    "%     y = demoToolbox.scaleSeries([1 2 3], 2);",
                    "%     y = demoToolbox.scaleSeries([1 2 3], 2);\n"
                    "%\n"
                    "%     % Scale by a half.\n"
                    "%     y = demoToolbox.scaleSeries([1 2 3], 0.5);")),
    ({"html/demoToolbox.scaleSeries.html", "html/errorIdentifiers.html"},
     "an identifier renamed in the help block only",
     lambda t: edit(t, SCALE, "demoToolbox:scaleSeries:empty      -",
                    "demoToolbox:scaleSeries:noSamples  -")),
]

# --- release injections ---------------------------------------------------
# The decision is a pure function of the labels and the existing tags, so
# each case is stated in full rather than planted into a tree.

TAGS = ["v1.0.0", "v1.1.0"]
MESSY = ["v1.1.0", "V2.2.1", "r2-baseline", "v1.0", "build-2026.09.20"]

RELEASE_INJECTIONS = [
    ({"bump": "patch", "version": "v1.1.1"}, "patch from v1.1.0",
     ["version:patch"], TAGS),
    ({"bump": "minor", "version": "v1.2.0"}, "minor from v1.1.0",
     ["version:minor"], TAGS),
    ({"bump": "major", "version": "v2.0.0"}, "major from v1.1.0",
     ["version:major"], TAGS),
    ({"bump": "none", "version": ""}, "version:none cuts no release",
     ["version:none", "documentation"], TAGS),
    ({"bump": "minor", "version": "v1.2.0"}, "other labels are ignored",
     ["size:small", "version:minor", "documentation"], TAGS),
    ("REFUSED", "no version label at all", ["documentation"], TAGS),
    ("REFUSED", "two version labels", ["version:patch", "version:major"], TAGS),
    ("REFUSED", "a version label nobody defined", ["version:huge"], TAGS),
    ({"bump": "patch", "version": "v2.3.5"},
     "the base is the highest version, not the one this branch grew from",
     ["version:patch"], ["v1.1.0", "v2.3.4"]),
    ({"bump": "patch", "version": "v1.10.1"},
     "v1.10.0 outranks v1.9.0: the fields are numbers, not text",
     ["version:patch"], ["v1.9.0", "v1.10.0"]),
    ("REFUSED", "labels that are not a JSON array", None, TAGS),
    ({"bump": "patch", "version": "v0.0.1"}, "first patch, no tags yet",
     ["version:patch"], []),
    ({"bump": "minor", "version": "v0.1.0"}, "first minor, no tags yet",
     ["version:minor"], []),
    ({"bump": "major", "version": "v1.0.0"}, "first major, no tags yet",
     ["version:major"], []),
    ({"bump": "patch", "version": "v1.1.1"},
     "a capital V, a baseline name and a two-field tag are not versions",
     ["version:patch"], MESSY),
]

# --- release injections, file mode -----------------------------------------
# The toolboxes bump inside the pull request, so the file is the authority and
# nothing here computes a number: it only asks whether a tag for it exists.

GOOD = "% myToolbox - a fixture\n% Version 0.2.0  2026-09-20\n"

RELEASE_FILE_INJECTIONS = [
    ({"bump": "file", "version": "v0.2.0"},
     "the file states a version nothing has tagged yet",
     GOOD, ["v0.1.0"], None),
    ({"bump": "none", "version": ""},
     "the version is already tagged: most merges release nothing",
     GOOD, ["v0.1.0", "v0.2.0"], None),
    ("REFUSED", "an UNTAGGED version below the newest tag: a bump backwards",
     "% Version 0.2.5\n", ["v0.2.0", "v0.3.0"], None),
    ({"bump": "none", "version": ""},
     "a version file that lags its newest tag, as referenceSystem's does, "
     "is not an error on every merge",
     GOOD, ["v0.2.0", "v0.3.0"], None),
    ("REFUSED", "no version file at all", None, ["v0.1.0"], None),
    ("REFUSED", "the file does not match the pattern",
     "% myToolbox\n% no version line here\n", ["v0.1.0"], None),
    ("REFUSED", "the file states something that is not MAJOR.MINOR.PATCH",
     "% Version 0.2\n", ["v0.1.0"], None),
    ({"bump": "file", "version": "v3.1.4"},
     "a repository whose version lives under another pattern",
     'VERSION = "3.1.4";\n', ["v3.1.3"], r'^VERSION = "(\d+\.\d+\.\d+)"'),
]



# --- routing: every rule of ci-route/route.py, and the lint --------------
# (expected runner, name, context). "none" means refused. Each row plants
# exactly one condition; the healthy rows prove the rule stays silent.

sys.path.insert(0, os.path.join(ROOT, "ci-route"))
import route as _route  # noqa: E402
import lint as _lint    # noqa: E402

_PUB = {"event": "pull_request", "private": "false", "actor": "matweigelt",
        "triggering_actor": "matweigelt", "repository": "astrobayer/x",
        "pr_head_repo": "astrobayer/x", "author_permission": "admin"}
_MEMBER = dict(_PUB, actor="colleague", triggering_actor="colleague",
               author_permission="write")
_PRIV = dict(_PUB, private="true")

ROUTE_CASES = [
    ("a8", "public, owner's pull request -> A8 (default policy a8)", _PUB),
    ("hosted", "public, member's pull request -> hosted", _MEMBER),
    ("a8", "private, member's pull request -> A8 (R-4)",
     dict(_PRIV, actor="colleague", triggering_actor="colleague",
          author_permission="write")),
    ("none", "R-1 pull_request_target refused",
     dict(_PUB, event="pull_request_target")),
    ("none", "R-1 issue_comment refused", dict(_PUB, event="issue_comment")),
    ("none", "R-2 pull request from a fork refused",
     dict(_PUB, pr_head_repo="stranger/x")),
    ("none", "R-2 pull request with no head repository refused",
     dict(_PUB, pr_head_repo="")),
    ("none", "R-3 author with read access refused",
     dict(_MEMBER, author_permission="read")),
    ("none", "R-3 permission lookup failed (empty) refused - fail closed",
     dict(_MEMBER, author_permission="")),
    ("none", "R-4 private + policy hosted refused",
     dict(_PRIV, policy="hosted")),
    ("none", "R-4 private + request hosted refused",
     dict(_PRIV, event="workflow_dispatch", request="hosted")),
    ("hosted", "R-5 re-run by the owner of a member's run stays hosted",
     dict(_MEMBER, triggering_actor="matweigelt")),
    ("hosted", "R-5 member re-running the owner's run stays hosted",
     dict(_PUB, triggering_actor="colleague")),
    ("hosted", "R-5 allow-list is exact, not a prefix",
     dict(_PUB, actor="matweigelt2", triggering_actor="matweigelt2")),
    ("a8", "R-5 allow-list is case-insensitive",
     dict(_PUB, actor="MatWeigelt", triggering_actor="MATWEIGELT")),
    ("a8", "R-5 allow-list input replaces the default",
     dict(_MEMBER, users="colleague, matweigelt")),
    ("hosted", "R-6 policy hosted keeps the owner off A8",
     dict(_PUB, policy="hosted")),
    ("hosted", "R-6 policy balanced: pull request -> hosted",
     dict(_PUB, policy="balanced")),
    ("a8", "R-6 policy balanced: push to main -> A8",
     dict(_PUB, policy="balanced", event="push")),
    ("none", "R-6 policy a8-only refuses a member",
     dict(_MEMBER, policy="a8-only")),
    ("a8", "R-6 policy a8-only admits the owner",
     dict(_PUB, policy="a8-only")),
    ("none", "R-6 unknown policy refused, not defaulted",
     dict(_PUB, policy="fast")),
    ("none", "R-7 member requesting a8 refused",
     dict(_MEMBER, event="workflow_dispatch", request="a8")),
    ("hosted", "R-7 owner requesting hosted gets hosted",
     dict(_PUB, event="workflow_dispatch", request="hosted")),
    ("none", "R-7 unknown request refused", dict(_PUB, request="gpu")),
    ("a8", "schedule by the owner -> A8", dict(_PUB, event="schedule")),
    ("none", "R-4 visibility missing from the payload refused, not 'public'",
     dict(_PUB, private="")),
]

# (expected findings, name, workflow text)
_GOOD_FLOW = """name: ci
on:
  pull_request:
  push:
    branches: [main]
jobs:
  route:
    runs-on: ubuntu-latest
    steps:
      - run: echo route
  matlab:
    needs: [audit, route]
    runs-on: ${{ fromJSON(needs.route.outputs.runs-on) }}   # self-hosted via route
    steps:
      - run: echo ok
"""
LINT_CASES = [
    (set(), "a routed workflow is silent (comment naming self-hosted ignored)",
     _GOOD_FLOW),
    ({"W1"}, "runs-on list naming self-hosted",
     _GOOD_FLOW.replace("${{ fromJSON(needs.route.outputs.runs-on) }}",
                        "[self-hosted, Windows]")),
    ({"W1"}, "matrix os naming self-hosted",
     _GOOD_FLOW.replace("    steps:\n      - run: echo ok",
                        "    strategy:\n      matrix:\n        os: [self-hosted]\n"
                        "    steps:\n      - run: echo ok")),
    ({"W2"}, "pull_request_target trigger",
     _GOOD_FLOW.replace("  pull_request:\n", "  pull_request_target:\n")),
    ({"W2"}, "workflow_run trigger",
     _GOOD_FLOW.replace("  pull_request:\n", "  workflow_run:\n")),
    ({"W3"}, "route outputs read without needing route",
     _GOOD_FLOW.replace("needs: [audit, route]", "needs: [audit]")),
    (set(), "a reusable workflow admitting by triggering_actor may name self-hosted",
     "name: shared\non:\n  workflow_call:\n    inputs: {}\njobs:\n  matlab:\n"
     "    if: github.triggering_actor == 'matweigelt'\n"
     "    runs-on: ${{ fromJSON('[\"self-hosted\", \"local\"]') }}\n    steps:\n      - run: echo ok\n"),
    ({"W1"}, "the same job without its admission condition",
     "name: shared\non:\n  workflow_call:\n    inputs: {}\njobs:\n  matlab:\n"
     "    runs-on: ${{ fromJSON('[\"self-hosted\", \"local\"]') }}\n    steps:\n      - run: echo ok\n"),
    ({"W1"}, "the same job in a workflow a pull request triggers",
     "name: shared\non:\n  workflow_call:\n  pull_request:\njobs:\n  matlab:\n"
     "    if: github.triggering_actor == 'matweigelt'\n"
     "    runs-on: ${{ fromJSON('[\"self-hosted\", \"local\"]') }}\n    steps:\n      - run: echo ok\n"),
    (set(), "a job named 'runAllTests (self-hosted)' is not a selection",
     _GOOD_FLOW.replace("  matlab:\n", "  matlab:\n    name: runAllTests (self-hosted)\n")),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)
    failures, checks = [], 0

    def show(value) -> str:
        """A set of rules reads best sorted; a decision reads best as it is."""
        if isinstance(value, (set, frozenset)):
            return str(sorted(value)) if value else "silent"
        if isinstance(value, dict):
            return ", ".join(f"{k}={v!r}" for k, v in sorted(value.items()))
        return str(value)

    def report(ok: str, name: str, got, want) -> None:
        nonlocal checks
        checks += 1
        if got != want:
            failures.append(f"{ok}: {name}: got {show(got)}, "
                            f"expected {show(want)}")
            print(f"  FAIL  {ok}: {name}: got {show(got)}, "
                  f"expected {show(want)}")
        elif args.verbose:
            print(f"  ok    {ok}: {name}: {show(got)}")

    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, "healthy")
        shutil.copytree(HEALTHY, base)
        print("source hygiene")
        report("source", "this repository's own Python compiles without a "
               "warning", compile_warnings(sources()), set())
        planted = os.path.join(tmp, "planted.py")
        with open(planted, "w", encoding="utf-8") as fh:
            fh.write('"""A docstring quoting a regex: \\d+ without the r."""\n')
        # The WORDING of this SyntaxWarning is the interpreter's, not ours:
        # Python 3.12 says "invalid escape sequence '\d'", the interpreter on
        # the runner image of 2026-11 says '"\d" is an invalid escape
        # sequence...'. Asserting the text made this check fail on a runner
        # upgrade with nothing wrong (selftest run on 2026-11-13). What is
        # asserted is the fact: exactly one warning, about the \d escape.
        got = compile_warnings([planted])
        report("source", "an invalid escape in a non-raw string is caught",
               {"invalid escape \\d" for w in got
                if "invalid escape sequence" in w and "\\d" in w}
               if len(got) == 1 else got,
               {"invalid escape \\d"})
        raw = os.path.join(tmp, "rawok.py")
        with open(raw, "w", encoding="utf-8") as fh:
            fh.write('r"""A docstring quoting a regex: \\d+ with the r."""\n')
        report("source", "a raw string quoting the same regex is not a finding",
               compile_warnings([raw]), set())

        labels = os.path.join(ROOT, ".github", "labels.json")
        report("labels", "this repository's own labels file is usable",
               label_findings(labels), set())
        for name, entry, want in (
            ("a colour GitHub would reject",
             {"name": "a", "color": "xyz", "description": "d"},
             {"a: 'xyz' is not six lower-case hex digits"}),
            ("a colour with a leading #",
             {"name": "a", "color": "#0e8a16", "description": "d"},
             {"a: '#0e8a16' is not six lower-case hex digits"}),
            ("a label with no description",
             {"name": "a", "color": "0e8a16", "description": "  "},
             {"a: no description"}),
        ):
            planted = os.path.join(tmp, "labels.json")
            with open(planted, "w", encoding="utf-8") as fh:
                json.dump({"labels": [entry]}, fh)
            report("labels", name, label_findings(planted), want)
        planted = os.path.join(tmp, "dup.json")
        with open(planted, "w", encoding="utf-8") as fh:
            json.dump({"labels": [{"name": "a", "color": "0e8a16", "description": "d"},
                                  {"name": "a", "color": "b60205", "description": "e"}]}, fh)
        report("labels", "the same label named twice", label_findings(planted),
               {"a: named twice"})

        flow = os.path.join(ROOT, ".github", "workflows")
        own = set()
        for name in sorted(os.listdir(flow)):
            own |= workflow_findings(os.path.join(flow, name))
        report("workflows", "every workflow in this repository can read it",
               own, set())
        caught = {"w.yml: declares permissions and checks out, but grants no "
                  "contents"}
        for name, body, want in (
            ("a permissions block that forgets contents",
             "permissions:\n  issues: write\n", caught),
            ("the same block with contents: read",
             "permissions:\n  contents: read\n  issues: write\n", set()),
            ("no permissions block at all, so the default applies",
             "", set()),
            ("permissions: read-all", "permissions: read-all\n", set()),
            ("permissions: {} beside a checkout", "permissions: {}\n", caught),
        ):
            planted = os.path.join(tmp, "w.yml")
            with open(planted, "w", encoding="utf-8") as fh:
                fh.write("name: w\non: push\n" + body
                         + "jobs:\n  j:\n    steps:\n"
                           "      - uses: actions/checkout@abc # v6\n")
            report("workflows", name, workflow_findings(planted), want)
        planted = os.path.join(tmp, "w.yml")
        with open(planted, "w", encoding="utf-8") as fh:
            fh.write("name: w\non: push\npermissions:\n  issues: write\n"
                     "jobs:\n  j:\n    steps:\n      - run: gh label list\n")
        report("workflows", "a workflow that never checks out needs nothing",
               workflow_findings(planted), set())

        for name, body, want in (
            ("a reviewer-directed opening blockquote is dropped",
             "> WARN: merging this creates a tag.\n\nStep 2 of 2.\n\ntext",
             "Step 2 of 2.\n\ntext"),
            ("a blockquote further down is kept, it quotes the evidence",
             "It refused:\n\n> release: refused - below the newest tag\n\nso the file moves.",
             "It refused:\n\n> release: refused - below the newest tag\n\nso the file moves."),
            ("a body with no blockquote is untouched",
             "## What\n\ntext", "## What\n\ntext"),
            ("a body that is ONLY a note to the reviewer leaves no body",
             "> nothing but a note to the reviewer", ""),
            ("one line above the quotation keeps it, the rule is positional",
             "Context first.\n\n> then a quotation that belongs",
             "Context first.\n\n> then a quotation that belongs"),
        ):
            report("notes", name, run_notes(body), want)

        print("\nhealthy tree (nothing planted)")
        report("audit", "stays silent", run_audit(base), set())
        report("docs", "stays in sync", run_docs(base), set())

        print(f"\naudit: {len(AUDIT_INJECTIONS)} injections")
        for i, (want, name, mutate) in enumerate(AUDIT_INJECTIONS):
            tree = os.path.join(tmp, f"audit{i}")
            shutil.copytree(HEALTHY, tree)
            mutate(tree)
            report("audit", name, run_audit(tree), want)

        print(f"\ndocs: {len(DOCS_INJECTIONS)} injections")
        for i, (want, name, mutate) in enumerate(DOCS_INJECTIONS):
            tree = os.path.join(tmp, f"docs{i}")
            shutil.copytree(HEALTHY, tree)
            mutate(tree)
            report("docs", name, run_docs(tree), want)

        print(f"\nrelease: {len(RELEASE_INJECTIONS)} injections")
        for want, name, labels, tags in RELEASE_INJECTIONS:
            if labels is None:                       # malformed input case
                proc = subprocess.run(
                    [sys.executable,
                     os.path.join(ROOT, "release", "nextversion.py"),
                     "--labels-json", "version:patch"],
                    input="", capture_output=True, text=True)
                got = "REFUSED" if proc.returncode == 2 else f"EXIT-{proc.returncode}"
            else:
                got = run_release(labels, tags)
            report("release", name, got, want)

        print(f"\nrelease, file mode: {len(RELEASE_FILE_INJECTIONS)} injections")
        for want, name, contents, tags, pattern in RELEASE_FILE_INJECTIONS:
            report("release", name, run_release_file(contents, tags, pattern),
                   want)


        print(f"\nrouting: {len(ROUTE_CASES)} decisions")
        for want, name, ctx in ROUTE_CASES:
            report("route", name, _route.decide(ctx)["runner"], want)
        for name, ctx in (("a refusal is marked refused", dict(_PUB, event="issue_comment")),):
            report("route", name, _route.decide(ctx)["refused"], True)
        report("route", "a8 runs-on is the label list",
               json.loads(_route.decide(_PUB)["runs_on"]), ["self-hosted", "Windows"])
        report("route", "hosted runs-on defaults to windows-latest",
               json.loads(_route.decide(_MEMBER)["runs_on"]), "windows-latest")

        print(f"\nworkflow lint: {len(LINT_CASES)} injections")
        for want, name, text in LINT_CASES:
            planted = os.path.join(tmp, "flow.yml")
            with open(planted, "w", encoding="utf-8") as fh:
                fh.write(text)
            got = {f.split(": ")[1].split()[0] for f in _lint.findings(planted)}
            report("lint", name, got, want)
        report("lint", "this repository's own workflows are clean",
               _lint.lint([os.path.join(ROOT, ".github", "workflows")]), set())
        report("lint", "the template workflow is clean",
               _lint.lint([os.path.join(ROOT, "templates")]), set())

    print(f"\nselftest: {checks} check(s), "
          + ("all behaved" if not failures else f"{len(failures)} failed"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
