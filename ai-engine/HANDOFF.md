# SENTRA AI Engine source handoff

## Receiver setup

Start at the root of the received source tree. Install Python 3.13.7 x64 first. If the Windows launcher cannot find it, use the full path of a verified Python 3.13.7 executable in place of `py -3.13`.

```powershell
Set-Location .\ai-engine
py -3.13 --version
py -3.13 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python --version
& $python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -r requirements-dev.txt -c constraints-win-py313.txt
& $python -m pip --disable-pip-version-check check
& $python -B verify_handoff.py
```

For service installation without the test tools, use `requirements.txt` with the same constraints. Use the [pilot startup commands](README.md#pornirea-pilotului-local) from the current `ai-engine` directory. They read the deployment token and approved event IDs and set loopback, port 8010, strict pilot mode, rules-only operation and explicit request limits in the current PowerShell session. Check `GET http://127.0.0.1:8010/health` for `rules-0.3`. `POST /analyze`, `POST /dispatch` and, since contract 0.3.0, `POST /summary`, `POST /simulate` and `POST /crowd` require bearer authentication. M2 retains manual reporting and SOS, stores all original messages and treats proposals as advisory.

`requirements.txt` declares FastAPI, Pydantic and Uvicorn plus the existing NumPy and sklearn research dependencies. The rules-only startup imports neither ML package. `requirements-dev.txt` adds HTTPX, jsonschema and pytest. `requirements-embedding.txt` declares the disabled embedding experiment's optional ONNX Runtime and tokenizers. Internal routing, deduplication, summaries, crowd and Digital Twin have no public M3 endpoint. Classifiers and the LLM provider stay disabled. Vision is optional. Its synthetic regression tests can be run after installing the existing `requirements-vision.txt` in a separate test environment and invoking `python -B verify_handoff.py --include-vision`. Licensed model files are unnecessary for these tests.

The constraints record resolved versions for Windows x64/Python 3.13.7. They are not a wheel-hash lock or a guarantee of future index availability. Shared OpenAPI 0.3.0 documents the pilot URL, authentication, event scope, 408/413/503 and omits the unused 409; the integration contract is `docs/contracts/ai-integration.md`. The contract acceptance tests are core tests. Live loopback acceptance starts its own temporary service and is run separately with `python -B tests/live/pilot_acceptance.py --evidence-dir <empty directory>`. The reception deadline bounds body reads. It cannot stop synchronous CPU work. M2 and ingress still own caller, transport and connection limits.

## File custody

[publication-manifest.tsv](publication-manifest.tsv) names every proposed file. Runtime and configuration groups cover startup, policy and the reviewed internal modules. Dependency and handoff groups reproduce setup and regression verification. The tests use shared contract and synthetic mock files already in Git, listed as `shared-fixture` for rehearsal only. Keep those files at their existing relative paths. The aggregate-report group preserves remediation evidence. Optional source includes the vision tooling and import dependencies used by forecast and risk tests. It carries no authorization to run research commands. The public vision manifest template contains placeholders only.

Keep all datasets, protected families and derived material, private vision data, model weights, activation records, secrets, virtual environments, caches, logs, temporary files and workstation runtimes out of the handoff. Historical report trees and NLP dataset or training utilities omitted from the manifest need separate review before any publication. Links in the original README to archived research may require those local records.

## Integration verification and integrity

On the contract release, use the reviewed manifest at the integration revision. It includes the
exact nine `docs/contracts` inputs, two contract validator files in `scripts/`, and the backend OpenAPI.
Core `verify_handoff.py` requires those paths and the contract acceptance test modules.
Missing inputs or unapproved additions fail before pytest. Use the same `--include-vision` option
for synthetic vision coverage. No dataset or model weights are part of either selection.

The integration release records a separate external snapshot with repository-relative paths, SHA-256
of committed bytes, Git blob IDs and the source and base revisions. Check out the exact manifest
paths and verify those blobs and checkout normalization before comparing any working-tree bytes.
Keep the snapshot and its SHA-256 with the release evidence. No prior snapshot is replaced.

For the OpenAPI check, from the repository root use an isolated Python environment and run:

```powershell
python -m pip install -r scripts/requirements.txt
python -B scripts/validate_contracts.py
python -B docs/contracts/m2-consumer/check_fixtures.py
```

The reference checker validates fixture expectations. Group B requires running the fixtures against
the M2 consumer implementation. Group C exercises the actual integrated M2 and M3 services.

## Historical source handoff integrity snapshot (ca40eaf)

The procedure below applies to the original 92-file source handoff and its paired snapshot at
`ca40eaf827f122560ab7145f00d2d950397a5649`. Use the manifest and verifier from that revision for the historical checks.

Approval binds to one reviewed state, not to the manifest name. After the final review, a snapshot file is generated outside the repository, so it never hashes itself. It is a tab-separated file with the header `scope`, `sha256`, `path`. It holds one row per manifest path: the 92 `ai-engine` files, including `publication-manifest.tsv`, and the 13 `shared` fixtures under a separate scope for reproducibility. Hash only manifest paths and never any other file. The reviewer keeps the snapshot and records the SHA-256 of the snapshot file itself at approval.

Run this from the repository root immediately before the staging commands below. It stops on a missing, modified, duplicated or unexpected path, and on a snapshot that is not the one approved.

```powershell
$snapshot = '<path of the external snapshot file>'
$approvedSnapshotSha256 = '<SHA-256 of the snapshot recorded at approval>'
if ((Get-FileHash -LiteralPath $snapshot -Algorithm SHA256).Hash -ne $approvedSnapshotSha256) { throw 'Snapshot is not the approved one.' }
$snap = @(Import-Csv -LiteralPath $snapshot -Delimiter "`t")
$rows = @(Import-Csv -LiteralPath 'ai-engine/publication-manifest.tsv' -Delimiter "`t")
$listed = @($rows | ForEach-Object { $_.path })
$recorded = @($snap | ForEach-Object { $_.path })
if ($listed.Count -ne $recorded.Count -or ($recorded | Group-Object | Where-Object Count -gt 1)) { throw 'Duplicate or extra path.' }
if (Compare-Object -CaseSensitive $listed $recorded) { throw 'The manifest differs from the approved snapshot.' }
foreach ($entry in $snap) {
    if ($entry.path -notmatch '^(ai-engine|shared)/[A-Za-z0-9_./-]+$' -or $entry.path -match '(?:^|/)\.\.(?:/|$)') { throw "Unsafe path: $($entry.path)" }
    if ($entry.scope -cne $entry.path.Split('/')[0]) { throw "Wrong scope: $($entry.path)" }
    if (!(Test-Path -LiteralPath $entry.path -PathType Leaf)) { throw "Missing: $($entry.path)" }
    if ((Get-FileHash -LiteralPath $entry.path -Algorithm SHA256).Hash -ne $entry.sha256.ToUpperInvariant()) { throw "Modified: $($entry.path)" }
}
```

Any failure means an approved file changed. Review the change, repeat the source-only verification, generate a new snapshot and obtain a new approval. Never edit a snapshot to make it pass. The shared fixtures must already be tracked and unmodified, so a hash difference there also stops the release. These checks add to, and do not replace, the clean-index and exact-allowlist staging checks.

## Publication procedure after explicit authorization

From the repository root, review each proposed path and staged diff. Require a clear index before staging this release. The following commands are for the authorized publication session.

```powershell
$rows = Import-Csv -LiteralPath 'ai-engine/publication-manifest.tsv' -Delimiter "`t"
$approved = @($rows | Where-Object { $_.path -clike 'ai-engine/*' } | ForEach-Object { $_.path })
if (!$approved.Count -or ($approved | Where-Object { $_ -notmatch '^ai-engine/[A-Za-z0-9_./-]+$' -or $_ -match '(?:^|/)\.\.(?:/|$)' })) {
    throw 'Invalid allowlist.'
}
if ($approved | Where-Object { $_ -match '/(?:data|models|\.venv|__pycache__|ollama-models|ollama-runtime)/|/ml_activation\.json$|\.(?:jsonl|csv|onnx|joblib|gguf|zip|pkl|pickle|jpg|jpeg|png)$' }) {
    throw 'The allowlist contains a prohibited path.'
}
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) { throw 'Review the existing index separately before publication.' }
git add -- @approved
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
$outside = @($approved | ForEach-Object { ":(exclude,literal)$_" })
git diff --cached --quiet -- . @outside
if ($LASTEXITCODE -ne 0) { throw 'The index contains changes beyond the allowlist.' }
git diff --cached --name-status -- @approved
git diff --cached --check -- @approved
if ($LASTEXITCODE -ne 0) { throw 'Fix staged whitespace or conflict markers before review.' }
```

Read only the allowlisted staged diff. Verify that only intended text files appear and that no staged content embeds secrets, protected data or binary assets. After review and explicit authorization, create the commit with `git commit -m "Prepare SENTRA AI Engine source handoff"`. Record its exact commit ID.

Verify that commit in a separate, clean worktree containing only the reviewed paths. This avoids populating other project or local data folders. Run receiver setup, the core suite and the 8010 smoke there.

```powershell
$commit = git rev-parse HEAD
$clean = Join-Path ([System.IO.Path]::GetTempPath()) ('sentra-release-' + [guid]::NewGuid().ToString('N'))
git worktree add --detach --no-checkout "$clean" "$commit"
if ($LASTEXITCODE -ne 0) { throw 'Could not create clean verification worktree.' }
$rows | ForEach-Object { '/' + $_.path } | git -C "$clean" sparse-checkout set --no-cone --stdin
if ($LASTEXITCODE -ne 0) { throw 'Could not install the checkout allowlist.' }
git -C "$clean" checkout --detach "$commit"
if ($LASTEXITCODE -ne 0) { throw 'Could not check out the approved commit.' }
Set-Location "$clean"
```

Push `feature/ai-engine` only after a successful clean-checkout verification and separate user authorization.
