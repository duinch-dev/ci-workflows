# duinch-dev/ci-workflows

Shared, parameterized GitHub Actions reusable workflows for `nchungdev` and `duinch-*` repositories.

- **Runner-agnostic:** Every reusable workflow accepts `runs_on` (JSON array, default `'["ubuntu-latest"]'`) so the exact same workflow runs on GitHub-hosted cloud runners or Mac Mini self-hosted runners.
- **Opt-in release gate:** `.agents/release-gate.json` enforcement and release milestone/scope labeling only activate when a repo defines `.agents/release-gate.json` (or explicitly sets `default_release`).
- **Modular by design:** Language-specific build steps stay in each repository (referencing `actions/starter-workflows` as needed) while shared governance, linting, and security auditing live here.
- **Pinned actions:** All third-party actions are pinned by full 40-character commit SHA.

See [templates/WORKFLOW_CONTRACT.md](templates/WORKFLOW_CONTRACT.md) for the uniform workflow naming & trigger contract across projects.

---

## 1. `reusable-pr-metadata.yml`

Auto-assigns Conventional Commit type labels (`feat`, `fix`, `docs`, `ci`, `chore`) while preserving unmanaged labels (`e2e`, `no-spec`, etc.), and optionally syncs milestone + release scope labels when `.agents/release-gate.json` exists.

Copy-paste starter: [templates/common/pr-metadata.yml](templates/common/pr-metadata.yml).

```yaml
jobs:
  metadata:
    uses: duinch-dev/ci-workflows/.github/workflows/reusable-pr-metadata.yml@v1
    # Optional override for self-hosted repos:
    # with:
    #   runs_on: '["self-hosted", "macOS", "sivvy-ci"]'
```

---

## 2. `reusable-pr-gate.yml`

Fail-fast PR gate run before build/test jobs:
1. **Linear rebase check (`require_rebase: true`):** fails if PR branch is behind `base_ref` or contains merge commits.
2. **Feature spec check (`require_spec: true`):** requires a `Spec:` line in PR body for `feat:` PRs unless `no-spec` label is present.
3. **Release gate (`check_release_gate: true`):** enforces `.agents/release-gate.json` (anti-tamper, scope, `CODE_FREEZE`) if the file exists on `base_ref`; skips cleanly otherwise.

```yaml
jobs:
  pr-gate:
    if: github.event_name == 'pull_request' && !github.event.pull_request.draft
    uses: duinch-dev/ci-workflows/.github/workflows/reusable-pr-gate.yml@v1
    # Optional overrides:
    # with:
    #   runs_on: '["self-hosted", "macOS", "sivvy-ci"]'
    #   checkout_clean: false

  build:
    needs: [ pr-gate ]
    if: always() && (needs.pr-gate.result == 'success' || needs.pr-gate.result == 'skipped') && (github.event_name != 'pull_request' || !github.event.pull_request.draft)
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09 # v5.1.0
```

---

## 3. `reusable-workflow-lint.yml`

Runs [`actionlint`](https://github.com/rhysd/actionlint) (syntax + expression + shellcheck) and [`zizmor`](https://github.com/zizmorcore/zizmor) (security static analysis, works on private Free repos without GitHub Advanced Security).

```yaml
jobs:
  workflow-lint:
    uses: duinch-dev/ci-workflows/.github/workflows/reusable-workflow-lint.yml@v1
    # Optional overrides:
    # with:
    #   runs_on: '["self-hosted", "macOS", "sivvy-ci"]'
    #   zizmor_min_severity: medium
```

---

## Versioning & Verification

- Tag immutable releases (`v1.0.0`, `v1.1.0`) and move the floating major tag `v1` on backwards-compatible updates.
- Verify locally before pushing: `python3 -m unittest discover -s tests -v`.
