#!/usr/bin/env python3
"""audit.py - the shared static audit of the astrobayer MATLAB toolboxes (C-01).

WHAT IT CHECKS, AND WHY EACH CHECK EXISTS

  A0  Every audited file is covered by a profile. A file no profile matches is
      not "clean", it is unexamined; silence about it would be read as a pass.
  A1  A help block exists at all.
  A2  Every mandatory section of the profile is present, and the "See also"
      line with it. OPTIONS is demanded only when the signature has one.
  A3  The provenance footer exists and its toolbox and version equal the one
      authority (CONCEPT 9.1, Q5; VERSIONING.md: Contents.m is the source).
      A stamp that is merely present proves nothing - a shipped page in this
      organisation once carried a correct version and help text twenty-one
      revisions old.
  A4  No footer date lies in the future: clock and record disagreeing.
  A5  Every identifier documented under ERRORS is named somewhere in the
      audited tree. Delegated raising counts, so the test is "named", not
      "raised here".
  A6  Every identifier the body raises is documented somewhere in the tree.
      Both directions, because either half alone passes a help block that
      lies. The test is tree-wide and not per file, because delegation is
      real here: gracefoReading's internal parsers raise the identifiers of
      the public function that calls them - three of them in
      +gracefoReading/+internal/parseDataSection.m, measured 2026-09-20 - and
      those belong in the public function's ERRORS, not in the helper's.
  A7  Every identifier carries the configured prefix and the three-part shape
      <pkg>:<function>:<reason>.
  A8  INPUTS/OUTPUTS/OPTIONS entries parse in the profile's style. An entry
      that cannot be parsed cannot be rendered either, so the generated page
      would silently lose it.
  A9  Documented identifiers sit under a cause heading (CONCEPT 9.1: ERRORS
      grouped by cause).
  A10 The generated error-identifier catalogue matches the committed one.
  A11 No exemption is stale. An exemption whose rule no longer fires hides the
      next real finding of the same kind.

  Each rule is fault-injected in selftest/run.py: it fires on a planted defect
  and stays silent on a healthy tree. A check its own injection does not fire
  is not a check.

WHAT IT DOES NOT DO
  It does not need MATLAB, a licence or a network. It is the static half of
  the gate; the MATLAB gate of each repository remains the other half.

CONFIGURATION
  Per repository, a JSON file (by convention .github/matlab-audit.json). See
  matlab-audit/README.md for the schema and a worked example. Nothing is
  guessed from the tree: a repository states its layout or the audit refuses
  to run.

USAGE
  python3 audit.py --config .github/matlab-audit.json [--root .]
                   [--write-catalogue] [--json] [--today YYYY-MM-DD]

  Exit code 0 = clean, 1 = findings, 2 = the configuration or the tree could
  not be read (which is never a pass).

Created: 2026-09-20
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5, 2026-09-20
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "lib"))
import matlabhelp as M                                    # noqa: E402

RULES = {
    "A0": "no profile covers this file",
    "A1": "no help block",
    "A2": "mandatory help section missing",
    "A3": "provenance footer missing or disagreeing with the version authority",
    "A4": "footer date not readable or in the future",
    "A5": "documented identifier that nothing in the tree names",
    "A6": "raised identifier that ERRORS does not document",
    "A7": "identifier without the configured prefix or the three-part shape",
    "A8": "INPUTS/OUTPUTS/OPTIONS entry that does not parse",
    "A9": "documented identifier not under a cause heading",
    "A10": "error-identifier catalogue out of date",
    "A11": "exemption that never fired",
}

DEFAULT_PROFILE = {
    "name": "default",
    "match": ["**/*.m"],
    "sections": ["SYNTAX", "DESCRIPTION", "INPUTS", "OUTPUTS", "ACCURACY",
                 "ERRORS", "EXAMPLE", "LIMITATIONS", "REFERENCES"],
    "optionsSection": "OPTIONS",
    "entries": "template",
    "footer": "provenance",
    "errorGroups": True,
    "identifiers": True,
    "warnings": False,
    "seeAlso": True,
    "skip": False,
}


class ConfigError(Exception):
    pass


# --- globbing -------------------------------------------------------------

def glob_re(pattern: str):
    """Translate a path glob into a regex. '**' crosses separators, '*' does not."""
    out, i = ["^"], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append(r"(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(r".*")
            i += 2
        elif c == "*":
            out.append(r"[^/]*")
            i += 1
        elif c == "?":
            out.append(r"[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    out.append("$")
    return re.compile("".join(out))


def matches(path: str, patterns) -> bool:
    return any(glob_re(p).match(path) for p in patterns or [])


# --- configuration --------------------------------------------------------

def load_config(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc}")
    except ValueError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}")
    for key in ("toolbox", "version", "sources"):
        if key not in cfg:
            raise ConfigError(f"{path}: mandatory key '{key}' missing")
    for ex in cfg.get("exemptions", []):
        if not ex.get("reason"):
            raise ConfigError(
                f"{path}: exemption {ex!r} carries no reason. An exemption "
                "without a stated reason is a silent disabling of a check.")
        if ex.get("rule") not in RULES:
            raise ConfigError(f"{path}: exemption names unknown rule "
                              f"{ex.get('rule')!r}")
    profiles = []
    for p in cfg.get("profiles", [DEFAULT_PROFILE]):
        merged = dict(DEFAULT_PROFILE)
        merged.update(p)
        if merged["entries"] not in ("template", "labelled", "off"):
            raise ConfigError(f"{path}: unknown entry style "
                              f"{merged['entries']!r}")
        if merged["footer"] not in ("provenance", "labelled", "off"):
            raise ConfigError(f"{path}: unknown footer style "
                              f"{merged['footer']!r}")
        profiles.append(merged)
    cfg["profiles"] = profiles
    return cfg


def read_version(root: str, spec: dict) -> str:
    """The single version authority, read from the file that holds it."""
    path = os.path.join(root, spec["file"])
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        raise ConfigError(f"version authority {spec['file']} unreadable: {exc}")
    m = re.search(spec["pattern"], text, re.M)
    if not m:
        raise ConfigError(
            f"version authority {spec['file']} does not match "
            f"{spec['pattern']!r}; nothing else may stand in for it")
    return m.group(1)


# --- the audit ------------------------------------------------------------

class Finding(dict):
    def __init__(self, rule, path, message, line=None):
        super().__init__(rule=rule, file=path, line=line, message=message)


def collect(root: str, cfg: dict) -> list:
    files, exclude = [], cfg.get("exclude", [])
    for src in cfg["sources"]:
        base = os.path.join(root, src)
        if os.path.isfile(base) and base.endswith(".m"):
            files.append(os.path.relpath(base, root).replace(os.sep, "/"))
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames.sort()
            for fn in sorted(filenames):
                if not fn.endswith(".m"):
                    continue
                rel = os.path.relpath(os.path.join(dirpath, fn), root)
                files.append(rel.replace(os.sep, "/"))
    files = sorted(set(f for f in files if not matches(f, exclude)))
    return files


def profile_for(rel: str, profiles: list):
    for p in profiles:
        if matches(rel, p["match"]):
            return p
    return None


def documented_in(root: str, rel: str) -> list:
    """Every identifier one file documents, whatever its profile."""
    src = M.read(os.path.join(root, rel))
    sections = src.sections()
    docs, _ = M.parse_errors(sections.get("ERRORS", []))
    wdocs, _ = M.parse_errors(sections.get("WARNINGS", []))
    return docs + wdocs


def audit_file(root: str, rel: str, prof: dict, cfg: dict, version: str,
               today: dt.date, tree_named: set, tree_documented: set) -> tuple:
    """Return (findings, documented) for one file."""
    out, documented = [], []
    src = M.read(os.path.join(root, rel))
    if not src.help_lines:
        return [Finding("A1", rel, "no help block")], documented
    sections = src.sections()

    # --- sections -------------------------------------------------------
    required = list(prof["sections"])
    if prof.get("optionsSection") and re.search(r"\boptions\b", src.signature):
        required.append(prof["optionsSection"])
    for spec in required:
        if not any(alt.strip() in sections for alt in spec.split("|")):
            out.append(Finding("A2", rel, f"mandatory section {spec} missing"))
    if prof["seeAlso"] and not src.has_see_also():
        out.append(Finding("A2", rel, "mandatory 'See also' line missing"))

    # --- footer ---------------------------------------------------------
    if prof["footer"] != "off":
        foot = M.parse_footer(src, prof["footer"])
        if foot is None:
            out.append(Finding("A3", rel, f"no {prof['footer']} footer"))
        else:
            for no, text in foot.malformed:
                out.append(Finding("A3", rel, f"unreadable footer line {text!r}",
                                   no))
            if foot.toolbox and foot.toolbox != cfg["toolbox"]:
                out.append(Finding("A3", rel,
                                   f"footer toolbox {foot.toolbox!r} is not "
                                   f"{cfg['toolbox']!r}", foot.line))
            if foot.version and foot.version != version \
                    and not version.startswith(foot.version + "."):
                out.append(Finding("A3", rel,
                                   f"footer version {foot.version} is not the "
                                   f"authority {version}", foot.line))
            if not foot.toolbox:
                out.append(Finding("A3", rel, "footer names no toolbox and "
                                   "version", foot.line))
            if prof["footer"] == "provenance" and not foot.model:
                out.append(Finding("A3", rel, "footer names no model (Q5)",
                                   foot.line))
            if not foot.dates:
                out.append(Finding("A4", rel, "footer carries no date",
                                   foot.line))
            for label, value, no in foot.dates:
                try:
                    when = dt.date.fromisoformat(value)
                except ValueError:
                    out.append(Finding("A4", rel,
                                       f"{label} date {value!r} is not "
                                       "YYYY-MM-DD", no))
                    continue
                if when > today:
                    out.append(Finding("A4", rel,
                                       f"{label} date {value} is in the "
                                       f"future (today is {today})", no))

    # --- entries --------------------------------------------------------
    if prof["entries"] != "off":
        names = ["INPUTS", "INPUT", "OUTPUTS", "OUTPUT"]
        if prof.get("optionsSection"):
            names.append(prof["optionsSection"])
        for sec in names:
            rows = sections.get(sec)
            if not rows:
                continue
            entries, bad = M.parse_entries(rows, prof["entries"])
            for no, text in bad:
                out.append(Finding("A8", rel,
                                   f"{sec} entry does not parse in the "
                                   f"{prof['entries']} style: {text!r}", no))
            if not entries and not bad and not M.is_none_section(rows):
                out.append(Finding("A8", rel,
                                   f"{sec} has no entry and does not say "
                                   "(none)"))

    # --- identifiers ----------------------------------------------------
    if prof["identifiers"]:
        docs, ungrouped = M.parse_errors(sections.get("ERRORS", []))
        raised = src.raised()
        if prof["warnings"]:
            wdocs, wungrouped = M.parse_errors(sections.get("WARNINGS", []))
            docs, ungrouped = docs + wdocs, ungrouped + wungrouped
            raised = raised | src.warned()
        documented = [(d, rel) for d in docs]
        ids = {d.ident for d in docs}
        for d in docs:
            if d.ident.startswith("MATLAB:"):
                continue
            if d.ident not in tree_named:
                out.append(Finding("A5", rel,
                                   f"ERRORS documents {d.ident!r} but nothing "
                                   "in the audited tree names it", d.line))
        for ident in sorted(raised - ids - tree_documented):
            no = next((n for n, t in src.body if ident in t), None)
            out.append(Finding("A6", rel,
                               f"body raises {ident!r} but it is not "
                               "documented", no))
        prefix = cfg.get("identifierPrefix")
        for ident in sorted(ids | raised):
            if ident.startswith("MATLAB:"):
                continue
            if prefix and not ident.startswith(prefix + ":"):
                out.append(Finding("A7", rel,
                                   f"identifier {ident!r} does not start with "
                                   f"{prefix + ':'!r}"))
            elif len(ident.split(":")) != 3:
                out.append(Finding("A7", rel,
                                   f"identifier {ident!r} is not "
                                   "<pkg>:<function>:<reason>"))
        if prof["errorGroups"]:
            for no, ident in ungrouped:
                out.append(Finding("A9", rel,
                                   f"{ident!r} is not under a cause heading",
                                   no))
    return out, documented


def catalogue_text(toolbox: str, version: str, rows: list) -> str:
    """The generated error-identifier catalogue, deterministic by construction."""
    head = [
        f"# Error identifiers - {toolbox} v{version}",
        "",
        "Generated by `ci-actions/matlab-audit`; do not edit by hand.",
        "Regenerate with the audit's `--write-catalogue`. The audit fails when",
        "this file and the help blocks disagree.",
        "",
        "| identifier | documented in | cause | condition |",
        "|---|---|---|---|",
    ]
    for ident, rel, cause, cond in rows:
        cell = lambda s: s.replace("|", "\\|").strip()       # noqa: E731
        head.append(f"| `{ident}` | `{rel}` | {cell(cause) or '-'} "
                    f"| {cell(cond) or '-'} |")
    head.append("")
    head.append(f"{len(rows)} identifier(s).")
    head.append("")
    return "\n".join(head)


def run(root: str, cfg_path: str, write_catalogue: bool, today: dt.date) -> tuple:
    cfg = load_config(cfg_path)
    version = read_version(root, cfg["version"])
    files = collect(root, cfg)
    findings, documented, used = [], [], set()

    # Pass 1: every identifier the whole tree names as a string literal, so a
    # documented-as-propagating identifier resolves across files.
    tree_named, tree_documented = set(), set()
    for rel in files:
        tree_named |= M.read(os.path.join(root, rel)).named()
        tree_documented |= {d.ident for d in documented_in(root, rel)}

    for rel in files:
        prof = profile_for(rel, cfg["profiles"])
        if prof is None:
            findings.append(Finding("A0", rel, "no profile in the "
                                    "configuration covers this file"))
            continue
        if prof.get("skip"):
            continue
        f, d = audit_file(root, rel, prof, cfg, version, today, tree_named,
                          tree_documented)
        findings.extend(f)
        documented.extend(d)

    rows = sorted({(d.ident, rel, d.cause, d.condition) for d, rel in documented})
    cat_path = cfg.get("catalogue")
    if cat_path:
        text = catalogue_text(cfg["toolbox"], version, rows)
        full = os.path.join(root, cat_path)
        if write_catalogue:
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        else:
            try:
                with open(full, encoding="utf-8") as fh:
                    have = fh.read()
            except OSError:
                have = None
            if have != text:
                findings.append(Finding(
                    "A10", cat_path,
                    "catalogue does not match the help blocks"
                    if have is not None else "catalogue file is missing"))

    # Exemptions are applied last, so a stale one is visible.
    kept = []
    for f in findings:
        hit = None
        for i, ex in enumerate(cfg.get("exemptions", [])):
            if ex["rule"] == f["rule"] and matches(f["file"], [ex["file"]]):
                hit = i
                break
        if hit is None:
            kept.append(f)
        else:
            used.add(hit)
    for i, ex in enumerate(cfg.get("exemptions", [])):
        if i not in used:
            kept.append(Finding("A11", ex["file"],
                                f"exemption for {ex['rule']} never fired; the "
                                "check it hides now passes"))
    return kept, len(files), version


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True,
                    help="per-repository configuration (JSON)")
    ap.add_argument("--root", default=".", help="repository root")
    ap.add_argument("--write-catalogue", action="store_true",
                    help="write the error-identifier catalogue instead of "
                         "checking it")
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--today", help="override the clock (YYYY-MM-DD), for the "
                                    "self-tests")
    args = ap.parse_args(argv)
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    cfg_path = args.config
    try:
        findings, nfiles, version = run(args.root, cfg_path,
                                        args.write_catalogue, today)
    except ConfigError as exc:
        print(f"audit: {exc}", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps({"files": nfiles, "version": version,
                          "findings": findings}, indent=2))
    else:
        for f in sorted(findings, key=lambda x: (x["file"], x["line"] or 0,
                                                 x["rule"])):
            where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            print(f"{where}: [{f['rule']}] {f['message']}")
        verdict = "clean" if not findings else f"{len(findings)} finding(s)"
        print(f"audit: {nfiles} file(s) at version {version} - {verdict}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
