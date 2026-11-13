# ci-route

Decides, once per run, where the MATLAB job may execute: on the self-hosted
runner **A8**, on a **GitHub-hosted** runner, or **not at all** - and why.

- Rules R-1...R-7: `route.py` (the authority), explained in
  [`docs/CI_GUIDE.md`](../docs/CI_GUIDE.md) section 2.
- Lint W1...W3: `lint.py`, section 2.2.
- Both are fault-injected in `selftest/run.py`.

```yaml
route:
  runs-on: ubuntu-latest
  timeout-minutes: 5
  permissions: { contents: read }
  outputs:
    runner:  ${{ steps.route.outputs.runner }}
    runs-on: ${{ steps.route.outputs.runs-on }}
    reason:  ${{ steps.route.outputs.reason }}
  steps:
    - id: route
      uses: astrobayer/ci-actions/ci-route@v1.4.0
      with:
        policy:  ${{ vars.CI_MATLAB_RUNNER }}
        request: ${{ github.event.inputs.runner }}
```

| Input | Default | Meaning |
|---|---|---|
| `policy` | `a8` | `a8`, `balanced`, `hosted`, `a8-only` (section 2.3) |
| `request` | empty | per-run `auto`/`a8`/`hosted`; narrows, never widens |
| `users` | `matweigelt` | logins allowed on A8 from public repositories |
| `a8-labels` | `self-hosted,Windows` | labels selecting A8 |
| `hosted` | `windows-latest` | hosted image for public repositories |
| `lint` | `true` | run W1-W3 and refuse on findings |

| Output | Values |
|---|---|
| `runner` | `a8`, `hosted`, `none` |
| `runs-on` | JSON for `fromJSON()` |
| `trusted` | `true` / `false` |
| `refused` | `true` / `false` |
| `reason` | the rule that decided |

**The job never fails.** A refusal is `runner=none`; `matlab-setup` turns it
red inside the required MATLAB job. A failing `needs:` job would *skip* that
job, and a skipped job passes a required check.
