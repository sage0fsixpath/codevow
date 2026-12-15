# GitHub Actions

Codevow ships a composite action at the repository root (`action.yml`).

```yaml
permissions:
  contents: read
steps:
  - uses: actions/checkout@<sha>
    with: {persist-credentials: false}
  - uses: sage0fsixpath/codevow@main   # pin a release tag or commit SHA once one exists
    with:
      config: codevow.yaml
```

What it does: installs Codevow, restores cached SDK environments, runs `codevow run`, exports
JUnit / Markdown / SARIF, writes the Markdown summary to the job summary, uploads the results
directory as an artifact, optionally uploads SARIF to code scanning, and fails the step with the
engine's exit code when the release policy says so.

| Input | Default | |
|---|---|---|
| `config` | required | path to `codevow.yaml` |
| `baseline-run` | `""` | results dir of a base-branch run; enables `policy.block_new_only` |
| `output-dir` | `codevow-results` | must not be hidden (artifact upload skips hidden dirs) |
| `python-version` | `3.12` | |
| `fail-on-policy` | `true` | `false` to only report |
| `upload-artifact` / `artifact-name` | `true` / `codevow-report` | |
| `upload-sarif` | `false` | job needs `security-events: write` |

Outputs: `decision`, `exit-code`, `results-dir`.

A full pull-request workflow that runs the base branch first and only blocks on regressions the PR
introduces: [integrations/github/examples/codevow-pull-request.yml](../integrations/github/examples/codevow-pull-request.yml).

## Security notes
- Codevow executes your SDK code. Use `pull_request`, never `pull_request_target`, so PR code runs
  with a read-only token and no secrets.
- All third-party actions are pinned to commit SHAs. Inputs reach shell scripts only through
  environment variables, so a malicious input cannot inject shell code.
- The default token permission needed is `contents: read`.
- Other CI systems: run `codevow run` and `codevow export`; the exit codes are the integration.
