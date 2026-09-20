# `matlab-audit` — the shared static audit (C-01)

One audit for the MATLAB toolboxes of this organisation, driven by a
per-repository configuration file. It needs `python3` and nothing else: no
MATLAB, no licence, no network, no third-party package.

## What it checks, and why each check is there

| rule | fires when | why it exists |
|---|---|---|
| `A0` | a file no profile in the configuration covers | A file nothing examined is not clean, it is unexamined. Silence about it would read as a pass. |
| `A1` | a file has no help block | — |
| `A2` | a mandatory section, or the `See also` line, is missing | The section list is the repository's, not this action's. |
| `A3` | the provenance footer is missing, or its toolbox or version is not the one authority | A stamp that is merely present proves nothing. A page in this organisation once carried a correct version and a body twenty-one revisions old. |
| `A4` | a footer date is unreadable or in the future | Clock and record disagreeing. |
| `A5` | ERRORS documents an identifier nothing in the tree names | The other half of A6. Either half alone passes a help block that lies. |
| `A6` | the body raises an identifier nothing in the tree documents | See **Identifier agreement** below. |
| `A7` | an identifier lacks the configured prefix or the shape `<pkg>:<function>:<reason>` | — |
| `A8` | an INPUTS/OUTPUTS/OPTIONS entry does not parse in the profile's style | An entry that cannot be parsed cannot be rendered either, so the generated page would silently lose it. |
| `A9` | a documented identifier is not under a cause heading | CONCEPT 9.1: ERRORS grouped by cause. |
| `A10` | the generated error-identifier catalogue and the help blocks disagree | — |
| `A11` | an exemption never fired | A stale exemption hides the next real finding of its kind. |

A configuration that cannot be read, or a version authority that holds no
version, exits **2**. That is not a pass and must not be treated as one.

Every rule is fault-injected in `selftest/run.py`: it fires on a planted
defect and the healthy tree stays silent. Measured 2026-09-20: 21 checks,
all behaved.

## Identifier agreement is tree-wide, and that was measured

`A6` asks whether the tree documents an identifier, not whether *this file*
does. gracefoReading's internal parsers raise the identifiers of the public
function that calls them — three of them in
`+gracefoReading/+internal/parseDataSection.m`, measured 2026-09-20 — and
those belong in the public function's ERRORS, where a user looking them up
will find them. A per-file rule would call correct practice a defect.

`A5` asks whether anything in the tree *names* the identifier as a string
literal, not whether it raises it: an identifier handed to a helper is raised
by delegation, and `MATLAB:*` identifiers come from the `arguments` block.

## The configuration

JSON, by convention `.github/matlab-audit.json`. `--config` is an ordinary
path from the working directory; `--root` says where the tree to audit is, and
the two are independent. Two worked examples are in
[`examples/`](examples), and they are not worth the same:

- `gracefoReading.json` is **measured** — it reproduces that repository's
  current verdict over its 36 files (below).
- `timeSeriesPreparation.json` is a **proposal for X-00b**, never run,
  because that repository holds no code yet. It states the layout CONCEPT 3.2
  describes; the session that builds the skeleton adjusts it to what it
  actually creates and is the first to measure it.

| key | meaning |
|---|---|
| `toolbox` | the name the footer must carry |
| `version.file`, `version.pattern` | the **one** version authority; the pattern's first group is the version (`VERSIONING.md`: `Contents.m` is the source) |
| `sources` | folders and files to audit; folders are walked for `*.m` |
| `exclude` | path globs to leave out |
| `identifierPrefix` | every identifier must start with `<prefix>:` |
| `catalogue` | path of the generated error-identifier catalogue, checked on every run and written with `--write-catalogue` |
| `profiles` | see below |
| `exemptions` | `{file, rule, reason}`; **`reason` is mandatory** — an exemption without a stated reason is a silent disabling of a check, and the audit refuses to run |

A **profile** is matched against a file by path glob, first match wins:

| key | default | meaning |
|---|---|---|
| `match` | `["**/*.m"]` | path globs; `**` crosses folders, `*` does not |
| `sections` | the CONCEPT 9.1 list | mandatory sections; `"EXAMPLE\|EXAMPLES"` accepts either spelling |
| `optionsSection` | `"OPTIONS"` | demanded only when the signature has an `options` argument; `null` to never demand it |
| `entries` | `"template"` | `template` = `name (size) type units description`; `labelled` = `name - type, size`; `off` |
| `footer` | `"provenance"` | `provenance` = `<toolbox> v<x.y.z> \| <YYYY-MM-DD HH:MM> (<zone>) \| <model>`; `labelled` = `Toolbox:`/`Created:`/`Updated:`/`Author:`; `off` |
| `errorGroups` | `true` | require a cause heading above each identifier |
| `identifiers` | `true` | check identifier agreement at all |
| `warnings` | `false` | treat a WARNINGS section and `warning()` calls the same way |
| `seeAlso` | `true` | require the `See also` line |
| `skip` | `false` | matched and deliberately not audited (`Contents.m`) |

Two footer styles exist because two were measured: the one the new
repositories adopt (Q5) and the one gracefoReading has carried since
2026-08. A style is chosen, never guessed — guessing would let a malformed
footer pass as the other style.

## Adopting it in an existing repository

C-01 requires each existing repository to switch in its own pull request and
to **reproduce its current audit verdict**. The way to do that is to write a
configuration until the verdict matches, and to change no help block in the
same pull request. It has been done once already, as the evidence that the
switch is a configuration change and not a rewrite:

```
$ python3 matlab-audit/audit.py --root ../gracefoReading \
      --config matlab-audit/examples/gracefoReading.json
audit: 36 file(s) at version 1.0.2 - clean
```

against gracefoReading `fe40f3f`, which its own `docsrc/auditHelp.py` reports
as `AUDIT: clean - 36 help blocks conform to the standard`. Same files, same
verdict.

## Running it

In CI:

```yaml
- uses: astrobayer/ci-actions/matlab-audit@v1.1.0
  with:
    config: .github/matlab-audit.json
```

Locally, before a push — the audit lives in this repository, so a working
copy of it is what a session runs:

```bash
git clone --depth 1 --branch v1.1.0 \
    https://github.com/astrobayer/ci-actions /tmp/ci-actions
python3 /tmp/ci-actions/matlab-audit/audit.py --config .github/matlab-audit.json
python3 /tmp/ci-actions/matlab-audit/audit.py --config .github/matlab-audit.json \
    --write-catalogue          # after changing a documented identifier
```

Pin the same tag the workflow pins, or the local verdict and the CI verdict
are verdicts about different code.

---

Created: 2026-09-20
Author: Developed by Matthias Weigelt with the help of Anthropic
Claude Opus 5, 2026-09-20
