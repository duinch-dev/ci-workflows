# Workflow Contract (All Stacks)

Every repository adopting `duinch-dev/ci-workflows@v1` follows this uniform contract so agents, developers, and automation (e.g. Telegram CI control plane) interact with every project predictably:

| File | Purpose | Triggers | Runner Default | Production Gate |
|---|---|---|---|---|
| `pr-metadata.yml` | Auto Conventional Commit labels + optional release milestone | `pull_request` | `ubuntu-latest` (or self-hosted override) | No |
| `ci.yml` | Fail-fast `reusable-pr-gate@v1` → compile, lint, unit tests | `pull_request` (skip draft + docs), `workflow_dispatch` | Stack-appropriate cloud runner (or self-hosted for private heavy repos) | No |
| `e2e.yml` *(optional)* | On-demand full build + E2E suite (serialized) | `workflow_dispatch`, PR label `e2e` | Dedicated E2E runner | No |
| `staging.yml` *(server)* | Deploy/update staging environment | `push` (`main`), `workflow_dispatch` | Staging runner | No |
| `release.yml` *(optional)* | Build signed release / publish GitHub Release | `push` (release tag), `workflow_dispatch` (`version` without `v` for mobile) | Release runner | Yes (`environment: store` or release env) |
| `deploy.yml` *(server/ops)* | Install or roll back an existing GitHub Release tag | `workflow_call`, `workflow_dispatch` (`tag`, `environment`) | Target runner | Yes (`environment: production` / `mac-mini`) |

## Mandatory Hygiene Rules
1. Declare explicit least-privilege `permissions:` on every workflow.
2. Declare `concurrency:` (`cancel-in-progress: true` for PR CI; `false` for serialized E2E/staging/release/deploy).
3. Declare `timeout-minutes:` on every job.
4. Pin all third-party actions by full 40-character commit SHA.
5. Never run public repository PRs on self-hosted runners.
