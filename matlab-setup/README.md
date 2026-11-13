# matlab-setup

One step that makes MATLAB available on whatever runner `ci-route` chose.

| `runner` | What happens |
|---|---|
| `a8` | MATLAB is installed and licensed on A8; the step proves it is callable (what `matlab-probe` did). |
| `hosted` | `matlab-actions/setup-matlab` (SHA-pinned, v3.1.0) installs MATLAB - licensed by MathWorks for **public** repositories - plus `products`, then the same probe. |
| `none` / empty | Fails with the routing reason. This is what makes a refused run red. |

```yaml
- uses: astrobayer/ci-actions/matlab-setup@v1.4.0
  timeout-minutes: 15
  with:
    runner:   ${{ needs.route.outputs.runner }}
    reason:   ${{ needs.route.outputs.reason }}
    products: ${{ vars.CI_MATLAB_PRODUCTS }}
```

Inputs: `runner` (required), `reason`, `release` (hosted; default latest),
`products` (hosted; space-separated), `cache` (hosted; default true).
See [`docs/CI_GUIDE.md`](../docs/CI_GUIDE.md).
