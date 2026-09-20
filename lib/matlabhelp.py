#!/usr/bin/env python3
"""matlabhelp.py - parse a MATLAB help block into a structure.

WHY THIS IS ONE MODULE AND NOT TWO
  The shared audit (C-01) decides whether a help block conforms; the shared
  generator (C-03) renders the same block into HTML. Before this file the
  organisation had three generators and two parsers, so "what the help text
  says" had several answers. One parser means a section the audit demands
  and a section the generator renders are the same section by construction,
  not by agreement.

WHAT IT DOES NOT DO
  It does not judge. Every check lives in matlab-audit/audit.py, every
  rendering decision in matlab-docs/generate.py. This file only reports what
  is written, including what is malformed, so both callers see the same
  source of truth.

TWO ENTRY STYLES, BECAUSE TWO WERE MEASURED
  - "template": the CONCEPT 9.1 form, used by the new repositories
        name   (size) type   units description
  - "labelled": the form gracefoReading has carried since 2026-08
        name - type, size
  A style is chosen per profile in the repository's configuration, never
  guessed from the text: guessing would make a malformed entry look like the
  other style and pass.

Created: 2026-09-20
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5, 2026-09-20
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# --- file structure -------------------------------------------------------

FUNCTION_RE = re.compile(r"^\s*function\b(.*)$")
CLASSDEF_RE = re.compile(r"^\s*classdef\b(.*)$")
COMMENT_RE = re.compile(r"^\s*%(.*)$")

# A heading is an all-capitals word run on its own line, indented 1-4 columns
# inside the comment.  "ACCURACY AND LIMITATIONS" and "See also" are both
# real headings in this organisation, so both forms are recognised.
HEADING_RE = re.compile(r"^ {1,4}([A-Z][A-Z0-9 /-]{2,})\s*$")
SEEALSO_RE = re.compile(r"^ {1,4}See also\b\s*(.*)$", re.IGNORECASE)
H1_RE = re.compile(r"^%([A-Za-z][\w.]*)\s{2}(.*)$")

# An identifier has at least three colon-separated parts: <pkg>:<fn>:<reason>.
IDENT = r"[A-Za-z]\w*(?::[A-Za-z]\w*){2,}"
IDENT_RE = re.compile(r"\b(" + IDENT + r")\b")
RAISED_RE = re.compile(
    r"(?:\berror|\bMException|\bthrowAsCaller|\bmexErrMsgIdAndTxt)\s*\(\s*"
    r"[\"'](" + IDENT + r")[\"']")
ASSERT_RE = re.compile(r"\bassert\s*\([^;]*?,\s*[\"'](" + IDENT + r")[\"']")
WARN_RE = re.compile(r"\bwarning\s*\(\s*[\"'](" + IDENT + r")[\"']")
NAMED_RE = re.compile(r"[\"'](" + IDENT + r")[\"']")

# --- footers --------------------------------------------------------------

# Q5, for the new repositories: toolbox and version, date and time, model.
PROVENANCE_FOOTER_RE = re.compile(
    r"^\s*(?P<toolbox>[\w.+-]+)\s+v(?P<version>\d+\.\d+(?:\.\d+)?)\s*\|\s*"
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+(?P<time>\d{2}:\d{2})"
    r"(?:\s*\((?P<zone>[^)]*)\))?\s*\|\s*(?P<model>.+?)\s*$")
# The form gracefoReading carries today, so that repository can adopt the
# shared audit without rewriting 36 help blocks in the same pull request.
LABELLED_KEY_RE = re.compile(
    r"^\s*(Toolbox|Created|Updated|Author):\s*(.+?)\s*$")
LABELLED_TOOLBOX_RE = re.compile(
    r"^(?P<toolbox>[\w.+-]+)\s+v(?P<version>\d+\.\d+(?:\.\d+)?)\s*$")
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


@dataclass
class Entry:
    """One INPUTS/OUTPUTS/OPTIONS row."""
    name: str
    size: str = ""
    type: str = ""
    default: str = ""
    desc: str = ""
    line: int = 0


@dataclass
class ErrorDoc:
    """One documented error or warning identifier."""
    ident: str
    cause: str = ""
    condition: str = ""
    line: int = 0


@dataclass
class Example:
    caption: str = ""
    code: str = ""


@dataclass
class Source:
    """One .m file, as far as its help block and body can be read."""
    path: str
    name: str
    kind: str                      # function | classdef | script
    signature: str
    help_lines: list = field(default_factory=list)   # (lineno, text-after-%)
    body: list = field(default_factory=list)         # (lineno, raw)

    # -- sections ---------------------------------------------------------
    def sections(self) -> dict:
        """{'SYNTAX': [(lineno, text)], ...}; 'See also' is not a section."""
        out, current = {}, None
        for no, text in self.help_lines:
            m = HEADING_RE.match(text)
            if m:
                current = m.group(1).strip()
                out.setdefault(current, [])
                continue
            if SEEALSO_RE.match(text):
                current = None
                continue
            if current is not None:
                out[current].append((no, text))
        return {k: _trim(v) for k, v in out.items()}

    def see_also(self) -> list:
        for no, text in self.help_lines:
            m = SEEALSO_RE.match(text)
            if m:
                names = m.group(1).rstrip(". ")
                return [s.strip() for s in re.split(r",\s*", names) if s.strip()]
        return []

    def has_see_also(self) -> bool:
        return any(SEEALSO_RE.match(t) for _, t in self.help_lines)

    def h1(self) -> tuple:
        """(name, purpose) from the H1 line, or ('', '')."""
        if not self.help_lines:
            return "", ""
        raw = "%" + self.help_lines[0][1]
        m = H1_RE.match(raw)
        return (m.group(1), m.group(2).strip()) if m else ("", "")

    # -- body -------------------------------------------------------------
    def code_text(self) -> str:
        """Body with whole-line comments dropped, for identifier scanning."""
        keep = []
        for _, raw in self.body:
            if COMMENT_RE.match(raw):
                continue
            keep.append(raw)
        return "\n".join(keep)

    def raised(self) -> set:
        text = self.code_text()
        return set(RAISED_RE.findall(text)) | set(ASSERT_RE.findall(text))

    def warned(self) -> set:
        return set(WARN_RE.findall(self.code_text()))

    def named(self) -> set:
        """Every identifier the body names as a string literal.

        An identifier can be raised by delegation - handed to a helper as a
        string - so "the body names it" is the honest test for documented but
        never raised.
        """
        return set(NAMED_RE.findall(self.code_text()))


def _trim(rows: list) -> list:
    while rows and not rows[0][1].strip():
        rows.pop(0)
    while rows and not rows[-1][1].strip():
        rows.pop()
    return rows


def read(path: str) -> Source:
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    return parse(text, path)


def parse(text: str, path: str = "<string>") -> Source:
    lines = text.split("\n")
    kind, start, signature = "script", 0, ""
    for i, line in enumerate(lines):
        m = FUNCTION_RE.match(line) or CLASSDEF_RE.match(line)
        if m:
            kind = "function" if FUNCTION_RE.match(line) else "classdef"
            # A declaration may continue over several lines with "..."; the
            # help block starts after the last of them. Measured on
            # gracefoReading: two internal functions wrap their signature, and
            # a parser that stops at the first line reports "no help block" for
            # a file whose help block is complete.
            signature, j = "", i
            while True:
                part = (FUNCTION_RE.match(lines[j]) or
                        CLASSDEF_RE.match(lines[j]))
                text_j = part.group(1) if part else lines[j]
                stripped = text_j.split("%", 1)[0].rstrip()
                signature += " " + stripped.rstrip(".")
                if not stripped.endswith("..."):
                    break
                j += 1
                if j >= len(lines):
                    break
            signature, start = signature.strip(), j + 1
            break
        if line.strip() and not COMMENT_RE.match(line):
            break
    if kind == "script":
        start = 0
    help_lines, j = [], start
    while j < len(lines):
        m = COMMENT_RE.match(lines[j])
        if not m:
            break
        help_lines.append((j + 1, m.group(1)))
        j += 1
    body = [(k + 1, lines[k]) for k in range(j, len(lines))]
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    if name.endswith(".m"):
        name = name[:-2]
    return Source(path=path, name=name, kind=kind, signature=signature,
                  help_lines=help_lines, body=body)


# --- section bodies -------------------------------------------------------

TEMPLATE_ENTRY_RE = re.compile(
    r"^(?P<indent> +)(?P<name>'?[A-Za-z_]\w*'?)\s+"
    r"\((?P<size>[^)]*)\)\s+"
    r"(?P<type>[A-Za-z]\w*(?:\s*\|\s*[A-Za-z]\w*)*)"
    r"(?:\s+\[(?P<default>[^\]]*)\])?"
    r"\s*(?P<desc>.*)$")
LABELLED_ENTRY_RE = re.compile(
    r"^(?P<indent> +)(?P<name>'?[A-Za-z_][\w.]*'?)\s+-\s+(?P<rest>.+)$")


def entry_indent(rows: list) -> int:
    """Column at which entries start: the shallowest non-blank line."""
    depths = [len(t) - len(t.lstrip()) for _, t in rows if t.strip()]
    return min(depths) if depths else 0


def is_none_section(rows: list) -> bool:
    return any("(none)" in t for _, t in rows)


def parse_entries(rows: list, style: str) -> tuple:
    """Return (entries, malformed_lines).

    A line at the entry indent must be an entry; anything deeper is a
    continuation of the entry above it. Nothing is inferred from the text.
    """
    if not rows or is_none_section(rows):
        return [], []
    indent = entry_indent(rows)
    pattern = TEMPLATE_ENTRY_RE if style == "template" else LABELLED_ENTRY_RE
    out, bad, cur = [], [], None
    for no, text in rows:
        if not text.strip():
            continue
        depth = len(text) - len(text.lstrip())
        if depth > indent:
            if cur is not None:
                cur.desc = (cur.desc + " " + text.strip()).strip()
            continue
        m = pattern.match(text)
        if not m:
            bad.append((no, text.strip()))
            cur = None
            continue
        if style == "template":
            cur = Entry(name=m.group("name"), size=m.group("size").strip(),
                        type=re.sub(r"\s+", "", m.group("type")),
                        default=(m.group("default") or "").strip(),
                        desc=m.group("desc").strip(), line=no)
        else:
            rest = m.group("rest").strip()
            typ, _, size = rest.rpartition(",")
            cur = Entry(name=m.group("name"), size=size.strip(),
                        type=(typ or rest).strip(), line=no)
        out.append(cur)
    for e in out:
        e.desc = re.sub(r"\s+", " ", e.desc).strip()
        m = re.search(r"Default:\s*(.+?)\s*$", e.desc)
        if m and not e.default:
            e.default = m.group(1).rstrip(".")
    return out, bad


def parse_errors(rows: list) -> tuple:
    """Return (documented, ungrouped_lines) from an ERRORS/WARNINGS section.

    The template groups identifiers by cause:

        Input geometry:
          pkg:fn:sizeMismatch   - numel(a) differs from numel(b).

    A heading is a line ending in a colon that carries no identifier.
    """
    out, bad, cause, cur = [], [], "", None
    for no, text in rows:
        if not text.strip():
            continue
        ids = IDENT_RE.findall(text)
        if not ids and text.rstrip().endswith(":"):
            cause = text.strip().rstrip(":")
            cur = None
            continue
        if ids:
            cond = text.split(ids[0], 1)[1].lstrip()
            cond = re.sub(r"^[-–]\s*", "", cond).strip()
            cur = ErrorDoc(ident=ids[0], cause=cause, condition=cond, line=no)
            out.append(cur)
            if not cause:
                bad.append((no, ids[0]))
            continue
        if cur is not None:
            cur.condition = (cur.condition + " " + text.strip()).strip()
    return out, bad


def parse_examples(rows: list) -> list:
    """Split an EXAMPLE section into caption/code blocks.

    A comment line introduces a block; the code lines below it belong to it.
    """
    blocks, cur = [], None
    indent = entry_indent(rows)
    for _, text in rows:
        s = text[indent:] if len(text) > indent else text.strip()
        if not s.strip():
            if cur and cur.code:
                cur = None
            continue
        if s.lstrip().startswith("%"):
            caption = s.lstrip()[1:].strip()
            if cur is None or cur.code:
                cur = Example(caption=caption)
                blocks.append(cur)
            else:
                cur.caption = (cur.caption + " " + caption).strip()
            continue
        if cur is None:
            cur = Example()
            blocks.append(cur)
        cur.code = (cur.code + "\n" + s.rstrip()) if cur.code else s.rstrip()
    return [b for b in blocks if b.code.strip()]


def paragraphs(rows: list) -> list:
    out, buf = [], []
    for _, text in rows:
        if not text.strip():
            if buf:
                out.append(" ".join(buf))
                buf = []
        else:
            buf.append(text.strip())
    if buf:
        out.append(" ".join(buf))
    return out


def lines_of(rows: list) -> list:
    indent = entry_indent(rows)
    return [t[indent:].rstrip() if len(t) > indent else t.strip()
            for _, t in rows]


# --- footer ---------------------------------------------------------------

@dataclass
class Footer:
    style: str
    toolbox: str = ""
    version: str = ""
    dates: list = field(default_factory=list)   # (label, YYYY-MM-DD, lineno)
    time: str = ""
    model: str = ""
    author: str = ""
    line: int = 0
    malformed: list = field(default_factory=list)


def parse_footer(src: Source, style: str):
    """Return a Footer, or None when the file carries none."""
    if style == "provenance":
        for no, text in src.help_lines:
            m = PROVENANCE_FOOTER_RE.match(text)
            if m:
                return Footer(style=style, toolbox=m.group("toolbox"),
                              version=m.group("version"),
                              dates=[("stamp", m.group("date"), no)],
                              time=m.group("time"), model=m.group("model").strip(),
                              line=no)
        return None
    found, foot = False, Footer(style=style)
    for no, text in src.help_lines:
        m = LABELLED_KEY_RE.match(text)
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        found = True
        foot.line = foot.line or no
        if key == "Toolbox":
            t = LABELLED_TOOLBOX_RE.match(value)
            if t:
                foot.toolbox, foot.version = t.group("toolbox"), t.group("version")
            else:
                foot.malformed.append((no, value))
        elif key == "Author":
            foot.author = value
        else:
            d = DATE_RE.match(value)
            if d:
                foot.dates.append((key, d.group(1), no))
            else:
                foot.malformed.append((no, value))
    return foot if found else None
