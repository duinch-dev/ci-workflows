# duinch-dev/ci-workflows

Shared, parameterized GitHub Actions reusable workflows for `nchungdev` and `duinch-*` repositories.

- **Zero hardcoded runner assumptions:** Every reusable workflow accepts `runs_on` (JSON array, default `'["ubuntu-latest"]'`) so the exact same workflow runs on GitHub-hosted cloud runners or Mac Mini self-hosted runners.
- **Opt-in release gate:** `.agents/release-gate.json` enforcement and release milestone/scope labeling only activate when a repo defines `.agents/release-gate.json` (or explicitly sets `default_release`).
- **Pinned third-party actions:** `actions/checkout` pinned by full commit SHA (`v7.0.1`, native Node 24).

---

## 1. `reusable-pr-metadata.yml`

Auto-assigns Conventional Commit type labels (`feat`, `fix`, `docs`, `ci`, `chore`) while preserving unmanaged labels (`e2e`, `no-spec`, etc.), and optionally syncs milestone + release scope labels when `.agents/release-gate.json` exists.

### Caller example (`.github/workflows/pr-metadata.yml`)

```yaml
name: PR Metadata

on:
  pull_request:
    types: [ opened, edited, reopened, ready_for_review, converted_to_draft ]

permissions:
  contents: read
  issues: write
  pull-requests: write

concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  metadata:
    uses: duinch-dev/ci-workflows/.github/workflows/reusable-pr-metadata.yml@v1
    # Optional: override runner for self-hosted repos (defaults to ["ubuntu-latest"])
    # with:
    #   runs_on: '["self-hosted", "macOS", "sivvy-ci"]'
```

---

## 2. `reusable-pr-gate.yml`

Fail-fast PR gate run before build/test jobs:
1. **Linear rebase check (`require_rebase: true`):** fails if PR branch is behind `base_ref` or contains merge commits.
2. **Feature spec check (`require_spec: true`):** requires a `Spec:` line in PR body for `feat:` PRs unless `no-spec` label is present.
3. **Release gate (`check_release_gate: true`):** enforces `.agents/release-gate.json` (anti-tamper, scope, `CODE_FREEZE`) if the file exists on `base_ref`; skips cleanly otherwise.

### Caller example inside `.github/workflows/ci.yml`

```yaml
name: CI

on:
  pull_request:
    branches: [ main ]
    types: [ opened, synchronize, reopened, ready_for_review, edited, labeled, unlabeled ]
    paths-ignore: [ '**/*.md', 'docs/**' ]
  workflow_dispatch:

permissions:
  contents: read
  pull-requests: read

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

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
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      # ... project-specific lint / test / build steps ...
```

---

## Versioning

- Tag immutable releases (`v1.0.0`, `v1.1.0`) and move the major tag `v1` on backwards-compatible updates.
- Always run `python3 -m unittest discover -s tests -v` before pushing.
