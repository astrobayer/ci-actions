#!/usr/bin/env python3
r"""nextversion.py - decide the next version, from a label or from a version file.

TWO MODES, BECAUSE THE VERSION LIVES IN TWO DIFFERENT PLACES
  --labels-json    ci-actions: the TAGS are the version authority, so the
                   label says which of the three this release is and the
                   next number is computed from the newest tag.
  --version-file   every toolbox: `Contents.m` is the version authority, and
                   every help footer, CITATION.cff and CHANGELOG heading is
                   checked against it by the shared audit. So nothing here
                   decides a number - the file already states it, and this
                   only asks whether a tag for it exists yet.

  A label in file mode would be a SECOND authority for one fact, which is
  the thing VERSIONING.md and R1 forbid: two places that can disagree. So
  the modes are mutually exclusive, and file mode takes no label at all.

WHAT IT DECIDES, AND WHAT IT REFUSES TO DECIDE
  A merged pull request carries exactly one `version:` label - patch, minor,
  major or none - and this script turns that plus the existing tags into the
  next version. It decides nothing else. In particular it never guesses:

    - no `version:` label   -> refuses (exit 2)
    - more than one         -> refuses
    - one nobody defined    -> refuses

  "Default to patch" is the tempting fourth case and it is the one that must
  not exist. A version field that advances because nobody said otherwise is
  the revision counter VERSIONING.md was written to abolish, and a tag is
  immutable: a wrong one cannot be taken back. Refuse, report, or proceed -
  never degrade silently.

WHAT IT DELIBERATELY DOES NOT GUARD
  An earlier draft refused when the computed tag already existed. The
  fault injection for that rule could not be made to fire, and the reason is
  structural: the base is the HIGHEST existing version, so a bump of it is
  always greater than every tag there is. The guard was decoration, and a
  check that cannot fail is worse than none - it reads like protection.
  The real protection sits where the collision could actually happen: `git
  push` refuses to move an existing tag ref, the tag ruleset blocks a forced
  one, and `concurrency: release` keeps two merges from racing for the same
  number.

WHY LABELS AND NOT COMMIT TYPES
  GUIDE section 1 already mandates `<type>: <summary>` commits, so `feat:`
  and `fix:` are there to read. But a batch pull request - one commit per work
  package, which is this organisation's standing rule - mixes feat, fix, docs
  and record in one merge, and no mapping from that set to one version is
  honest. The label is the author's statement of which of the three this is,
  made at the moment they know.

WHY THE TAGS COME IN ON STDIN
  So this file can be fault-injected without a repository. The workflow pipes
  `git tag --list`; selftest/run.py pipes whatever case it is planting.

USAGE
  (this docstring is raw - note the r before its opening quotes - because it
  quotes a regex. Without it, the \d below is an invalid escape sequence, which
  Python 3.12 reports as a SyntaxWarning on every single run. Measured in
  gracefoReading's release job on 2026-09-20, after v1.3.0 had already shipped
  it, and not caught here because Python 3.11 only deprecates it.)

  git tag --list | python3 release/nextversion.py --labels-json '["version:minor"]'
  git tag --list | python3 release/nextversion.py \
      --version-file +NonGravForces/Contents.m \
      --version-pattern '^% Version (\d+\.\d+\.\d+)'

  Prints `bump=`, `version=` and `previous=` lines, which the workflow appends
  to $GITHUB_OUTPUT. Exit 0 = decided (including bump=none), 2 = refused.

Created: 2026-09-20
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5, 2026-09-20
"""
from __future__ import annotations

import argparse
import json
import re
import sys

PREFIX = "version:"
BUMPS = ("major", "minor", "patch", "none")
# Only vX.Y.Z counts. referenceSystem carries a `V2.2.1` with a capital V and
# lsqvce an `r2-baseline`; a tag that does not match is not a version of this
# repository and must not become the base of the next one.
SEMVER = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


class Refused(Exception):
    pass


def chosen_bump(labels: list) -> str:
    picked = sorted({l[len(PREFIX):].strip().lower() for l in labels
                     if l.lower().startswith(PREFIX)})
    if not picked:
        raise Refused(
            "the merged pull request carries no 'version:' label. Add exactly "
            "one of " + ", ".join(PREFIX + b for b in BUMPS)
            + " and re-run. Nothing is assumed here: a tag cannot be taken "
              "back once pushed.")
    if len(picked) > 1:
        raise Refused(
            "the merged pull request carries more than one 'version:' label ("
            + ", ".join(PREFIX + p for p in picked)
            + "). Exactly one says what this release is.")
    bump = picked[0]
    if bump not in BUMPS:
        raise Refused(f"unknown version label {PREFIX + bump!r}; expected one "
                      "of " + ", ".join(PREFIX + b for b in BUMPS))
    return bump


def newest(tags: list) -> tuple:
    """The highest vX.Y.Z among the tags, or (0, 0, 0) when there is none."""
    found = [tuple(int(g) for g in m.groups())
             for m in (SEMVER.match(t.strip()) for t in tags) if m]
    return max(found) if found else (0, 0, 0)


def bumped(current: tuple, bump: str) -> tuple:
    major, minor, patch = current
    if bump == "major":
        return (major + 1, 0, 0)
    if bump == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def from_file(path: str, pattern: str, tags: list) -> dict:
    """Decide from the version a file already states.

    Nothing is computed. The file is the authority; this only asks whether
    that version has a tag yet, which is the honest question when the bump
    happened inside the pull request.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        raise Refused(f"version authority {path} unreadable: {exc}")
    m = re.search(pattern, text, re.M)
    if not m:
        raise Refused(f"{path} does not match {pattern!r}; nothing else may "
                      "stand in for the version authority")
    stated = m.group(1).strip()
    sm = SEMVER.match(stated if stated.startswith("v") else "v" + stated)
    if not sm:
        raise Refused(f"{path} states {stated!r}, which is not MAJOR.MINOR.PATCH")
    version = "v%d.%d.%d" % tuple(int(g) for g in sm.groups())
    current = newest(tags)
    previous = "v%d.%d.%d" % current if any(current) else ""
    if version in {t.strip() for t in tags}:
        # The ordinary case: most merges do not touch the version. This is
        # checked BEFORE the backwards guard below, and the order matters:
        # referenceSystem's Contents.m reads 2.1.244 while its newest tag is
        # V2.2.1, a recorded anomaly that is not going to be repaired because
        # tags are never moved. Refusing there would make its CI red on every
        # merge forever, for a state nobody intends to change.
        return {"bump": "none", "version": "", "previous": previous}
    if tuple(int(g) for g in sm.groups()) < current:
        raise Refused(
            f"{path} states {version}, which is BELOW the newest tag "
            f"{previous}. Tags are never moved, so a version cannot go "
            "backwards; either the file was reverted by mistake or the tag "
            "does not belong to this history.")
    return {"bump": "file", "version": version, "previous": previous}


def decide(labels: list, tags: list) -> dict:
    bump = chosen_bump(labels)
    current = newest(tags)
    previous = "v%d.%d.%d" % current if any(current) else ""
    if bump == "none":
        return {"bump": "none", "version": "", "previous": previous}
    version = "v%d.%d.%d" % bumped(current, bump)
    return {"bump": bump, "version": version, "previous": previous}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--labels-json",
                      help="the pull request's labels, as a JSON array of "
                           "names (tags are the version authority)")
    mode.add_argument("--version-file",
                      help="the file that states the version (the file is the "
                           "authority; no label is read)")
    ap.add_argument("--version-pattern", default=r"^% Version (\d+\.\d+\.\d+)",
                    help="regex whose first group is the version "
                         "(default: %(default)s)")
    args = ap.parse_args(argv)
    tags_in = [line for line in sys.stdin.read().split("\n") if line.strip()]
    if args.version_file:
        try:
            out = from_file(args.version_file, args.version_pattern, tags_in)
        except Refused as exc:
            print(f"release: refused - {exc}", file=sys.stderr)
            return 2
        for key in ("bump", "version", "previous"):
            print(f"{key}={out[key]}")
        return 0
    try:
        labels = json.loads(args.labels_json)
        if not isinstance(labels, list):
            raise ValueError("not a JSON array")
        labels = [str(x) for x in labels]
    except ValueError as exc:
        print(f"release: --labels-json is not a JSON array of names: {exc}",
              file=sys.stderr)
        return 2
    try:
        out = decide(labels, tags_in)
    except Refused as exc:
        print(f"release: refused - {exc}", file=sys.stderr)
        return 2
    for key in ("bump", "version", "previous"):
        print(f"{key}={out[key]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
