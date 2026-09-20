#!/usr/bin/env python3
"""generate.py - the shared documentation generator (C-03).

WHAT IT MAKES, FROM THE HELP BLOCKS AND NOTHING ELSE
  <output>/<qualified name>.html   one reference page per documented function
  <output>/index.html              the product page, with the function table
  <output>/helptoc.xml             the MATLAB help browser's table of contents
  <output>/errorIdentifiers.html   the error-identifier catalogue, rendered
  <output>/buildSearchDatabase.m   the one line of MATLAB that builds the
                                   search database (see BELOW)
  <info.xml>                       the product descriptor at the repository root
  <test class>                     testHelpExamples: every EXAMPLE, executed

WHY ONE GENERATOR
  Three existed - gracefoReading's docsrc/generate_docs.py, NonGravForces'
  tools/buildDocs.py, referenceSystem.buildDocumentation - plus sigtools'
  hand-written pages, which are a second authority by construction. They
  render four help styles into four layouts, so a rule fixed in one reaches
  one repository. This one shares its parser with the shared audit, so a
  section the audit demands and a section a page renders are the same
  section, not two agreeing definitions.

THE SEARCH DATABASE NEEDS MATLAB, AND THIS FILE DOES NOT HAVE IT
  builddocsearchdb is a MATLAB function; there is no licence-free equivalent
  and no documented format to write by hand. So the generator writes the
  script that builds it and the repository's MATLAB gate runs it. Saying
  "search database: done" from a job without MATLAB would be a claim nothing
  measured.

STALENESS IS DECIDED BY CONTENT
  --check regenerates into a temporary folder and compares byte for byte.
  A page whose version stamp is current and whose body is twenty-one
  revisions old has happened in this organisation; a stamp is not content.
  Nothing generated here carries a generation timestamp, so the only way the
  output changes is that the help text changed.

USAGE
  python3 generate.py --config .github/matlab-docs.json [--root .]
                      [--check | --write]

  Exit code 0 = in sync (or written), 1 = drift, 2 = the configuration or the
  tree could not be read.

Created: 2026-09-20
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5, 2026-09-20
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, os.pardir, "lib"))
sys.path.insert(0, os.path.join(HERE, os.pardir, "matlab-audit"))
import matlabhelp as M                                    # noqa: E402
from audit import ConfigError, collect, glob_re, matches, read_version  # noqa: E402,F401

STYLE = """\
body { font-family: Helvetica, Arial, sans-serif; margin: 2em auto;
       max-width: 52em; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 1.6em; border-bottom: 1px solid #ccc; padding-bottom: .3em; }
h2 { font-size: 1.1em; margin-top: 1.8em; text-transform: uppercase;
     letter-spacing: .06em; color: #444; }
pre { background: #f5f5f5; padding: .7em 1em; overflow-x: auto; }
code { font-family: Consolas, Menlo, monospace; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ddd; padding: .35em .6em; vertical-align: top;
         text-align: left; font-size: .95em; }
th { background: #f0f0f0; }
.footer { margin-top: 3em; border-top: 1px solid #ccc; padding-top: .6em;
          color: #666; font-size: .85em; }
"""


def e(text: str) -> str:
    return html.escape(text or "", quote=True)


def page(title: str, body: str, footer: str) -> str:
    return (f"<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
            f"<meta charset=\"utf-8\"/>\n<title>{e(title)}</title>\n"
            f"<style>\n{STYLE}</style>\n</head>\n<body>\n{body}"
            f"<p class=\"footer\">{e(footer)}</p>\n</body>\n</html>\n")


def qualified(rel: str) -> str:
    """'+demoToolbox/+internal/checkFinite.m' -> 'demoToolbox.internal.checkFinite'."""
    parts = rel.replace("\\", "/").split("/")
    out = [p[1:] if p.startswith("+") else p for p in parts]
    out[-1] = out[-1][:-2] if out[-1].endswith(".m") else out[-1]
    return ".".join(out)


def table(headers: list, rows: list) -> str:
    if not rows:
        return ""
    out = ["<table>", "<tr>" + "".join(f"<th>{e(h)}</th>" for h in headers) + "</tr>"]
    for r in rows:
        out.append("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>")
    out.append("</table>")
    return "\n".join(out) + "\n"


def entry_rows(entries: list) -> list:
    rows = []
    for a in entries:
        rows.append([f"<code>{e(a.name)}</code>", e(a.size) or "&mdash;",
                     f"<code>{e(a.type)}</code>" if a.type else "&mdash;",
                     e(a.default) or "&mdash;", e(a.desc)])
    return rows


def render_function(rel: str, src: M.Source, cfg: dict, version: str) -> str:
    name = qualified(rel)
    _, purpose = src.h1()
    sec = src.sections()
    style = cfg.get("entries", "template")
    out = [f"<h1>{e(name)}</h1>\n<p>{e(purpose)}</p>\n"]

    if sec.get("SYNTAX"):
        out.append("<h2>Syntax</h2>\n<pre><code>"
                   + e("\n".join(M.lines_of(sec["SYNTAX"]))) + "</code></pre>\n")
    if sec.get("DESCRIPTION"):
        out.append("<h2>Description</h2>\n")
        for para in M.paragraphs(sec["DESCRIPTION"]):
            out.append(f"<p>{e(para)}</p>\n")

    for label, keys in (("Inputs", ("INPUTS", "INPUT")),
                        ("Options", ("OPTIONS",)),
                        ("Outputs", ("OUTPUTS", "OUTPUT"))):
        rows = next((sec[k] for k in keys if sec.get(k)), None)
        if rows is None:
            continue
        if M.is_none_section(rows):
            out.append(f"<h2>{label}</h2>\n<p>(none)</p>\n")
            continue
        entries, _ = M.parse_entries(rows, style)
        out.append(f"<h2>{label}</h2>\n"
                   + table(["name", "size", "type", "default", "description"],
                           entry_rows(entries)))

    for label, key in (("Accuracy", "ACCURACY"),
                       ("Accuracy and limitations", "ACCURACY AND LIMITATIONS")):
        if sec.get(key):
            out.append(f"<h2>{label}</h2>\n")
            for para in M.paragraphs(sec[key]):
                out.append(f"<p>{e(para)}</p>\n")

    for label, key in (("Errors", "ERRORS"), ("Warnings", "WARNINGS")):
        if not sec.get(key):
            continue
        docs, _ = M.parse_errors(sec[key])
        out.append(f"<h2>{label}</h2>\n")
        if docs:
            out.append(table(["identifier", "cause", "condition"],
                             [[f"<code>{e(d.ident)}</code>", e(d.cause) or "&mdash;",
                               e(d.condition)] for d in docs]))
        else:
            for para in M.paragraphs(sec[key]):
                out.append(f"<p>{e(para)}</p>\n")

    examples = next((sec[k] for k in ("EXAMPLE", "EXAMPLES") if sec.get(k)), None)
    if examples:
        out.append("<h2>Example</h2>\n")
        for ex in M.parse_examples(examples):
            if ex.caption:
                out.append(f"<p>{e(ex.caption)}</p>\n")
            out.append(f"<pre><code>{e(ex.code)}</code></pre>\n")

    for label, key in (("Limitations", "LIMITATIONS"),
                       ("References", "REFERENCES")):
        if sec.get(key):
            out.append(f"<h2>{label}</h2>\n")
            for para in M.paragraphs(sec[key]):
                out.append(f"<p>{e(para)}</p>\n")

    also = src.see_also()
    if also:
        links = ", ".join(f"<code>{e(a)}</code>" for a in also)
        out.append(f"<h2>See also</h2>\n<p>{links}</p>\n")

    return page(name, "".join(out),
                f"{cfg['toolbox']} v{version} - generated from the help block of "
                f"{rel} by ci-actions/matlab-docs. Do not edit.")


def render_index(cfg: dict, version: str, pages: list) -> str:
    rows = [[f"<a href=\"{e(q)}.html\"><code>{e(q)}</code></a>", e(purpose)]
            for q, purpose, _ in pages]
    body = (f"<h1>{e(cfg['toolbox'])} Toolbox</h1>\n"
            f"<p>{e(cfg.get('summary', ''))}</p>\n"
            "<h2>Functions</h2>\n" + table(["function", "purpose"], rows)
            + "<h2>Reference</h2>\n<p><a href=\"errorIdentifiers.html\">"
              "Error identifiers</a></p>\n")
    return page(f"{cfg['toolbox']} Toolbox", body,
                f"{cfg['toolbox']} v{version} - generated by "
                f"ci-actions/matlab-docs. Do not edit.")


def render_errors(cfg: dict, version: str, rows: list) -> str:
    body = ("<h1>Error identifiers</h1>\n"
            "<p>Every identifier documented in a help block of this toolbox. "
            "The shared audit requires this list and the help blocks to "
            "agree in both directions.</p>\n"
            + table(["identifier", "documented in", "cause", "condition"],
                    [[f"<code>{e(i)}</code>",
                      f"<a href=\"{e(qualified(r))}.html\"><code>"
                      f"{e(qualified(r))}</code></a>",
                      e(c) or "&mdash;", e(cond)] for i, r, c, cond in rows]))
    return page(f"{cfg['toolbox']} error identifiers", body,
                f"{cfg['toolbox']} v{version} - generated by "
                f"ci-actions/matlab-docs. Do not edit.")


def render_helptoc(cfg: dict, pages: list) -> str:
    out = ["<?xml version=\"1.0\" encoding=\"utf-8\"?>", "<toc version=\"2.0\">",
           f"    <tocitem target=\"index.html\">{e(cfg['toolbox'])} Toolbox"]
    for q, _, _ in pages:
        out.append(f"        <tocitem target=\"{e(q)}.html\">{e(q)}</tocitem>")
    out.append("        <tocitem target=\"errorIdentifiers.html\">"
               "Error identifiers</tocitem>")
    out.append("    </tocitem>")
    out.append("</toc>")
    return "\n".join(out) + "\n"


def render_info_xml(cfg: dict) -> str:
    return ("<productinfo xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\"\n"
            "    xsi:noNamespaceSchemaLocation=\"optional\">\n"
            f"    <matlabrelease>{e(cfg['matlabRelease'])}</matlabrelease>\n"
            f"    <name>{e(cfg['toolbox'])}</name>\n"
            "    <type>toolbox</type>\n"
            "    <icon></icon>\n"
            f"    <help_location>{e(cfg['output'])}</help_location>\n"
            "</productinfo>\n")


def render_search_script(cfg: dict) -> str:
    return f"""function buildSearchDatabase()
%BUILDSEARCHDATABASE  Build the help search database of {cfg['toolbox']}.
%
%   DESCRIPTION
%     Generated by ci-actions/matlab-docs; do not edit. builddocsearchdb is a
%     MATLAB function, so the search database cannot be produced by the
%     documentation job, which has no MATLAB. The MATLAB gate of this
%     repository calls this script instead, and the database it writes is a
%     build product, not a source file.
%
%   COVERAGE
%     Not a test. It is called by the repository's MATLAB gate.

    here = fileparts(mfilename('fullpath'));
    builddocsearchdb(here);
    fprintf('{cfg['toolbox']}: search database built in %s\\n', here);
end
"""


def render_test_class(cfg: dict, version: str, cases: list) -> str:
    spec = cfg["testClass"]
    cls = os.path.splitext(os.path.basename(spec["path"]))[0]
    tags = ", ".join(f"'{t}'" for t in spec.get("tags", ["contract"]))
    head = [
        f"classdef {cls} < matlab.unittest.TestCase",
        f"%{cls.upper()}  Runs every EXAMPLE in the help blocks of "
        f"{cfg['toolbox']}.",
        "%",
        "%   DESCRIPTION",
        "%     Generated by ci-actions/matlab-docs from the help blocks; do not",
        "%     edit. Executed documentation: an EXAMPLE that no longer runs is a",
        "%     failing test, not a stale paragraph nobody reads. Each example is",
        "%     required to run without raising and without warning; an example",
        "%     that must warn is excluded by name, with a reason, in the",
        "%     generator's configuration.",
        "%",
        "%   COVERAGE",
        f"%     {tags} - every documented EXAMPLE of "
        f"{cfg['toolbox']} v{version} runs.",
        "",
        f"    methods (Test, TestTags = {{{tags}}})",
    ]
    body, locals_ = [], []
    for fn, k, caption, code in cases:
        slug = fn.replace(".", "_")
        method = f"{slug}_example{k}"
        helper = f"example_{slug}_{k}"
        body += [
            f"        function {method}(testCase)",
            f"            % EXAMPLE {k} of {fn}"
            + (f": {caption}" if caption else ""),
            f"            testCase.verifyWarningFree(@() {helper}(), ...",
            f"                \"EXAMPLE {k} of {fn} did not run cleanly.\");",
            "        end",
            "",
        ]
        locals_ += [f"function {helper}()  %#ok<DEFNU>",
                    f"% EXAMPLE {k} of {fn}, verbatim from its help block."]
        locals_ += ["    " + line for line in code.split("\n")]
        locals_ += ["end", ""]
    if body and not body[-1]:
        body.pop()
    tail = ["    end", "end", ""]
    return "\n".join(head + body + tail + locals_).rstrip("\n") + "\n"


# --- driving --------------------------------------------------------------

def build(root: str, cfg: dict) -> dict:
    """Return {relative path: content} for everything this generator owns."""
    version = read_version(root, cfg["version"])
    files = collect(root, cfg)
    out, pages, cat_rows, cases = {}, [], set(), []
    excluded = {x["name"]: x["reason"] for x in cfg.get("exampleExclude", [])}

    for rel in files:
        if cfg.get("pages") and not matches(rel, cfg["pages"]):
            continue
        src = M.read(os.path.join(root, rel))
        if not src.help_lines or src.kind == "script":
            continue
        name = qualified(rel)
        _, purpose = src.h1()
        sec = src.sections()
        out[f"{cfg['output']}/{name}.html"] = render_function(rel, src, cfg,
                                                              version)
        pages.append((name, purpose, rel))
        for key in ("ERRORS", "WARNINGS"):
            for d in M.parse_errors(sec.get(key, []))[0]:
                cat_rows.add((d.ident, rel, d.cause, d.condition))
        if cfg.get("testClass") and name not in excluded:
            rows = next((sec[k] for k in ("EXAMPLE", "EXAMPLES") if sec.get(k)),
                        None)
            for k, ex in enumerate(M.parse_examples(rows or []), start=1):
                cases.append((name, k, ex.caption, ex.code))

    pages.sort()
    rows = sorted(cat_rows)
    out[f"{cfg['output']}/index.html"] = render_index(cfg, version, pages)
    out[f"{cfg['output']}/errorIdentifiers.html"] = render_errors(cfg, version,
                                                                  rows)
    out[f"{cfg['output']}/helptoc.xml"] = render_helptoc(cfg, pages)
    out[f"{cfg['output']}/buildSearchDatabase.m"] = render_search_script(cfg)
    out[cfg.get("infoXml", "info.xml")] = render_info_xml(cfg)
    if cfg.get("testClass"):
        out[cfg["testClass"]["path"]] = render_test_class(cfg, version, cases)
    return out


def load_config(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc}")
    except ValueError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}")
    for key in ("toolbox", "version", "sources", "output", "matlabRelease"):
        if key not in cfg:
            raise ConfigError(f"{path}: mandatory key '{key}' missing")
    for x in cfg.get("exampleExclude", []):
        if not x.get("reason"):
            raise ConfigError(
                f"{path}: exampleExclude {x!r} carries no reason. An example "
                "removed from the suite without a stated reason is "
                "documentation nothing runs.")
    return cfg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--root", default=".")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true",
                       help="fail when the tree differs from the generated "
                            "output (the default)")
    group.add_argument("--write", action="store_true",
                       help="write the generated output into the tree")
    args = ap.parse_args(argv)
    cfg_path = args.config
    try:
        cfg = load_config(cfg_path)
        produced = build(args.root, cfg)
    except ConfigError as exc:
        print(f"docs: {exc}", file=sys.stderr)
        return 2

    if args.write:
        for rel, text in sorted(produced.items()):
            full = os.path.join(args.root, rel)
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        print(f"docs: {len(produced)} file(s) written")
        return 0

    drift = []
    for rel, text in sorted(produced.items()):
        full = os.path.join(args.root, rel)
        try:
            with open(full, encoding="utf-8", newline="") as fh:
                have = fh.read().replace("\r\n", "\n")
        except OSError:
            drift.append((rel, "missing"))
            continue
        if have != text:
            drift.append((rel, "differs from the help blocks"))
    for rel, why in drift:
        print(f"{rel}: [D1] {why}")
    print(f"docs: {len(produced)} generated file(s) - "
          + ("in sync" if not drift else f"{len(drift)} out of date"))
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
