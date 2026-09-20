# `matlab-docs` — the shared documentation generator (C-03)

One generator for the MATLAB toolboxes of this organisation, reading the same
help blocks the shared audit reads, through the same parser
([`lib/matlabhelp.py`](../lib/matlabhelp.py)). A section the audit demands and
a section a page renders are therefore the same section by construction, not
two definitions that agree today.

It needs `python3` and nothing else.

## What it generates

| output | from |
|---|---|
| `<output>/<qualified name>.html` | one reference page per help block |
| `<output>/index.html` | the product page and its function table |
| `<output>/errorIdentifiers.html` | every documented identifier, linked to the page that documents it |
| `<output>/helptoc.xml` | the help browser's table of contents |
| `<output>/buildSearchDatabase.m` | the MATLAB that builds the search database |
| `<infoXml>` | the product descriptor at the repository root |
| `<testClass.path>` | `TestHelpExamples`: every EXAMPLE, executed |

## Three things it does deliberately

**The search database is not built here.** `builddocsearchdb` is a MATLAB
function; there is no licence-free equivalent and no documented format to
write by hand. The generator writes the script, the repository's MATLAB gate
runs it. A job without MATLAB claiming to have built a search database would
be a claim nothing measured.

**`--check` is the default, `--write` is a person's command.** The job that
regenerates and the job that verifies are one job. A generator running in
write mode inside CI would commit over the drift it is there to report.

**Nothing carries a generation timestamp.** Staleness is decided by content:
the only way the output changes is that the help text changed. Bump the
version first, then regenerate, then read the diff of the bodies — a correct
stamp over a stale body has shipped in this organisation before.

## Executed documentation

Every EXAMPLE becomes one test method, tagged as the configuration says
(`contract` by default), calling a local function that holds the example
code verbatim. An example is required to run **without raising and without
warning**: a new warning identifier is a gate failure everywhere else here,
and an example is not exempt. An example that must warn is named in
`exampleExclude` with a reason; without a reason the generator refuses to
run, because documentation nothing runs is the state this was built to end.

The generated class is itself audited. Give it a profile with
`"footer": "off"` — its provenance is the generator plus the help blocks, and
the `--check` run is what proves it current. `matlab-audit`'s
`examples/timeSeriesPreparation.json` shows the profile.

## The configuration

JSON, by convention `.github/matlab-docs.json`.

| key | meaning |
|---|---|
| `toolbox`, `summary` | product page heading and lead paragraph |
| `version.file`, `version.pattern` | the same one version authority the audit reads |
| `sources`, `exclude` | where the help blocks are |
| `pages` | globs of the files that get a reference page; omit for all of `sources` |
| `entries` | `template` or `labelled`, as in the audit |
| `output` | folder for the generated HTML, e.g. `html` |
| `infoXml` | path of the product descriptor, e.g. `info.xml` |
| `matlabRelease` | the release named in `info.xml` |
| `testClass.path`, `testClass.tags` | where the executed-documentation class goes, and its tags |
| `exampleExclude` | `[{name, reason}]`; **`reason` is mandatory** |

## Running it

In CI:

```yaml
- uses: astrobayer/ci-actions/matlab-docs@v1.1.0
  with:
    config: .github/matlab-docs.json
```

Locally, after changing a help block:

```bash
git clone --depth 1 --branch v1.1.0 \
    https://github.com/astrobayer/ci-actions /tmp/ci-actions
python3 /tmp/ci-actions/matlab-docs/generate.py \
    --config .github/matlab-docs.json --write
git diff -- html/ info.xml tests/TestHelpExamples.m
```

Pin the same tag the workflow pins, or the two runs are about different code.

## What it does not do yet, measured

- It renders **no PDF**. gracefoReading builds one with `docsrc/generate_guide.py`
  and keeps it; nothing here replaces that, and C-03 does not ask for it.
- It writes **one layout**. The pages are plain and self-contained; there is
  no theme, no MathWorks page furniture and no cross-toolbox navigation.
- sigtools' hand-made pages are replaced at **X-02**, not here.

---

Created: 2026-09-20
Author: Developed by Matthias Weigelt with the help of Anthropic
Claude Opus 5, 2026-09-20
