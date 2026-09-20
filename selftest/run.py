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
        report("source", "an invalid escape in a non-raw string is caught",
               {s.split(": ", 1)[1] for s in compile_warnings([planted])},
               {"invalid escape sequence '\\d'"})
        raw = os.path.join(tmp, "rawok.py")
        with open(raw, "w", encoding="utf-8") as fh:
            fh.write('r"""A docstring quoting a regex: \\d+ with the r."""\n')
        report("source", "a raw string quoting the same regex is not a finding",
               compile_warnings([raw]), set())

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

    print(f"\nselftest: {checks} check(s), "
          + ("all behaved" if not failures else f"{len(failures)} failed"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
