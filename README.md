# ci-actions

Composite GitHub Actions shared by the MATLAB toolboxes of the
`astrobayer` organisation.

| Action | Purpose |
|---|---|
| `ci-route` | Decides where a MATLAB job may run (the organisation's self-hosted runner, a GitHub-hosted runner, or nowhere): members with write access only, no forks, no unsafe triggers. Never fails itself; a refusal turns the MATLAB job red with the rule that decided. |
| `matlab-setup` | Makes MATLAB available on the chosen runner: probe on the self-hosted runner, `matlab-actions/setup-matlab` on a GitHub-hosted runner, or a red step quoting the refusal. |
| `matlab-probe` | Proves MATLAB is callable on a self-hosted runner (kept for older pins). |
| `matlab-audit` | Static audit of MATLAB help blocks and error identifiers (no MATLAB needed). |
| `matlab-docs` | Generates HTML reference pages from help blocks and detects drift. |
| `matlab-release` | Creates the annotated tag and GitHub release for a merged pull request. |

## Shared workflows

| Workflow | Purpose |
|---|---|
| `.github/workflows/matlab-hosted.yml` | The MATLAB suite on GitHub's hosted runners (Ubuntu and Windows), split into parallel shards; public repositories only. Since v3.0.0 admitted by a condition GitHub evaluates without a runner: only a pull request from a fork whose author is a member of the organisation, and the owner's manual runs; the owner's own branches are tested by `matlab-local.yml`. Its checks must not be required checks (a skipped matrix job never reports its expanded names). |
| `.github/workflows/matlab-local.yml` | The MATLAB job on the organisation's local machines, admitted by a condition GitHub evaluates without a runner: only the owner's own branches, the owner's manual runs and the schedule reach them. Optional static gates (`script`, bash) before MATLAB in the same job; one extra label `bigmem`, `speed`, `pool-writer` or `a8`. The only workflow the runner group admits. v2.0.0 dropped the hosted `gate` job, the `paths` filter (use the caller's `on.pull_request.paths`), the `labels` list (now `label`) and the `READING_DATA_POOL` export. v3.1.0 adds `records-only`: on a pull request whose files changed since the last commit on which the same job ran MATLAB green are all records (patterns such as `HANDOVER.md`, `CHANGELOG.md`), the static checks run and MATLAB does not; the job still reports. Opt-in; the caller grants `actions: read`. v3.1.1: the check works in private repositories too (it was refused with 403 there and MATLAB always ran). |

Called with `uses: astrobayer/ci-actions/.github/workflows/<file>@<tag>`;
each file's header shows a complete call. The concept behind them is the
organisation's CI guide (kept privately, part A).

## Using an action

Pin an **immutable tag**, never a branch or a moving tag:

```yaml
- uses: astrobayer/ci-actions/matlab-setup@v1.4.0
```

Tags in this repository are protected: they cannot be moved or deleted.
A new behaviour is a new tag; a consumer moves to it by editing its pin in
a reviewed pull request. Third-party actions inside these actions are
pinned to full commit SHAs.

## Versioning

`MAJOR.MINOR.PATCH`: MAJOR breaks an input, output or documented
behaviour; MINOR adds an action or an input; PATCH fixes. Every merged
pull request carries exactly one label `version:major|minor|patch|none`,
and the release workflow tags the merge commit accordingly.

## Contributing

Changes come only from members of the organisation, through pull
requests, reviewed by the code owner. Pull requests from outside the
organisation are not accepted.

## Self-tests

`python3 selftest/run.py` runs every check of these actions against
planted defects (fault injection) and healthy fixtures; CI runs it on every
pull request.

## History

This public repository starts from an export of the organisation's
private development history: one commit per released tag, with internal
planning documents removed. Tag contents are otherwise unchanged.

## License

MIT, see [LICENSE](LICENSE).

Developed by Matthias Weigelt with the help of Anthropic Claude.
