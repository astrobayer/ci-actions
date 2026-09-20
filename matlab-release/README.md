# `matlab-release` — tag and release on merge (shared)

One release mechanism for the repositories of this organisation. The trigger
stays in each repository — GitHub has no way to put `on:` in an action — but
everything after it is here, so a consumer's workflow is about fifteen lines
and holds no logic.

It needs `python3` and the `gh` CLI, both present on `ubuntu-latest`.

## Two modes, because the version lives in two different places

| mode | authority | who decides |
|---|---|---|
| `label` | the **tags** | the pull request's `version:` label; the next number is computed from the newest tag |
| `file` | the **version file** | nobody here. `Contents.m` already states the number; this only asks whether a tag for it exists |

`ci-actions` uses `label`: it has no version file, and GUIDE §2 names its
tags as the version source.

**Every toolbox uses `file`**, and not by preference. The number lives in
`Contents.m`, and every help footer, `CITATION.cff` and CHANGELOG heading is
checked against it by `matlab-audit`'s `A3` rule. A label saying the version
too would be a *second authority for one fact* — the thing `VERSIONING.md`
and R1 forbid. So in `file` mode the bump happens inside the pull request,
where the audit verifies the agreement, and this action only tags what the
file already says.

## Adopting it in a toolbox

```yaml
name: release

on:
  pull_request:
    types: [closed]

permissions:
  contents: write

concurrency:
  group: release

jobs:
  release:
    if: github.event.pull_request.merged == true
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803 # v6
        with:
          fetch-depth: 0
      - uses: astrobayer/ci-actions/matlab-release@v1.3.0
        with:
          mode: file
          version-file: +myToolbox/Contents.m
```

Pin an immutable tag, never a moving one — see the root `README.md`.

After adopting it, a release is: bump `Contents.m` in the pull request that
earns it, regenerate the documentation so the audit stays clean, merge. The
tag and the release appear by themselves. A merge that does not touch the
version releases nothing and says so.

## Inputs

| input | default | meaning |
|---|---|---|
| `mode` | `label` | `label` or `file` |
| `version-file` | — | required when `mode: file` |
| `version-pattern` | `^% Version (\d+\.\d+\.\d+)` | regex whose first group is the version |
| `github-token` | `github.token` | needs `contents: write` on the job |
| `python` | `python3` | interpreter |

Outputs `version` and `bump`; `bump` is `none` when nothing was released.

## Four things it does deliberately

**It fetches the tags itself.** Both modes are decided against the tags that
exist, and a checkout without them is *silently* wrong rather than loudly
wrong: with no tags, `label` mode computes `v0.0.1` and `file` mode
re-releases a version that is already tagged. Measured while building this,
against a shallow clone. So the action fetches them rather than trusting the
caller's `fetch-depth`.

**The tag is annotated, and created before the release.** Creating a release
for a tag that does not exist makes GitHub create the tag — lightweight. That
is exactly how `ci-actions` `v1.1.0` became a lightweight tag on 2026-09-20,
where `VERSIONING.md` requires an annotated one. So: `git tag -a`, push, read
it back with `git ls-remote`, then `gh release create --verify-tag`, which
fails rather than inventing a tag of its own.

**It refuses rather than guesses.** No `version:` label, two of them, one
nobody defined, a version file that cannot be read or does not match its
pattern, or an untagged version *below* the newest tag — all fail the job.
"Default to patch" is the tempting case that must not exist.

**A version file that lags its newest tag is not an error.**
`referenceSystem`'s `Contents.m` reads `2.1.244` while its newest tag is
`V2.2.1` — a recorded anomaly that will not be repaired, because tags are
never moved. `file` mode checks "already tagged" *before* "below the newest",
so that repository releases nothing on an ordinary merge instead of going red
forever.

## Every refusal has been seen to fire

`selftest/run.py` plants each case and requires the matching refusal or
decision. Measured 2026-09-20: **44 checks, all behaved**, 23 of them this
action's decision — including that `v1.10.0` outranks `v1.9.0`, that
`V2.2.1`, `r2-baseline` and `v1.0` are not versions, and both mode-`file`
cases above.

One defect the injection found in an earlier draft: a rule refusing when the
computed tag already existed *could not be made to fire*, because in `label`
mode the base is the highest existing version, so a bump of it always exceeds
every tag. It was removed rather than kept as decoration. The collision guard
that remains is real: `git push` refuses to move a tag ref, the tag ruleset
blocks a forced one, and `concurrency: release` stops two merges racing.

---

Created: 2026-09-20
Author: Developed by Matthias Weigelt with the help of Anthropic
Claude Opus 5, 2026-09-20
