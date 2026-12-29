# Wormation plugin release Action

Start with a Hello World template repository for
[Rust](https://github.com/wormation/plugin-hello-rust),
[JavaScript](https://github.com/wormation/plugin-hello-javascript) or
[Python](https://github.com/wormation/plugin-hello-python).
Commit the source, `manifest.toml`, `build.sh`, tests and `.github/workflows/release.yml`:

```yaml
name: Release Wormation plugin
on:
  push:
    tags: ['v*']
permissions:
  contents: write
jobs:
  release:
    uses: wormation/plugin-release-action/.github/workflows/release.yml@9b0c3c1fb42ccf97a184667d561070cfa7dda8db # v1.23.0
```

For `id = "my-format"` and `version = "1.2.0"`, run `git tag v1.2.0` and
`git push origin v1.2.0`. Use canonical SemVer without build metadata. Check
the job summary for the release, `my-format-1.2.0.wormation-plugin` and SHA-256
hashes. Upload the asset under **Admin settings → Plugins**. Add the repository
topic `wormation-plugin` for public discovery. Private releases stay private:
share the downloaded asset manually. The workflow never commits `dist/` or
changes settings. Bump and commit the manifest before the next tag. A suffix
like `-rc.1` creates a prerelease. Existing nodes pin package version and
component hash, independently of bundle hash, Action revision and source commit.

## Read-only CI

Use Ubuntu 24.04 with `permissions: {contents: read}` and these steps:

```yaml
steps:
  - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    with:
      persist-credentials: false
  - uses: wormation/plugin-release-action@9b0c3c1fb42ccf97a184667d561070cfa7dda8db # v1.23.0
    id: plugin
    with:
      working-directory: .
      language: auto
```

Both entry points accept these inputs. Choose `rust`, `javascript` or `python`
if multiple entry points exist. The build Action runs `sh build.sh`, requires
`plugin.wasm`, runs `python3 check.py` if present and calls `plugin pack`.
Read `steps.plugin.outputs` keys `package-id`, `version`, `bundle-path`,
`bundle-sha256` and `component-sha256`. No release is created by this Action alone.

For a data-only provider, set `credential_provider = true` and `kinds = []`.
Use `language: auto` or `provider`. The action skips the guest build and packs
the manifest without a component. `component-sha256` is the canonical provider
contract digest returned by the host. A consumer declaring `requires_provider`
must include the matching provider manifest as `provider.toml` beside its
own manifest. The host resolves and verifies the exact dependency pin.

## Trust and retries

Only the reusable workflow independently checks the artifact with the tenant
host (`Catalog::prepare`) in a fresh read-only job. Only the publisher gets
write access, without caller checkout. Protect release tags and review caller
workflows. Bundles are unsigned. For signature-required tenants use a separate
trusted signing pipeline; keep private keys out of builds.

Enable Actions and allow the reusable workflow and `contents: write` in repository
and organization policy. Rerun failed jobs within the one-day artifact lifetime.
The publisher checks the tag and exact bytes, resumes an empty matching draft
or recognizes an identical published asset. Inspect incomplete uploads in Releases;
remove an incomplete draft manually only after checking ownership. For moved
tags, conflicting assets or changed builds, publish a new version.

## Compatibility and maintenance

The examples pin v1.23.0 by commit for prebuilt tools. Update both CI and
release pins together. The `v1` compatibility alias can lag specific releases.
The v1.23.0 host and WIT come from Wormation commit `7277522d7d3ff24fe8fd6e67620975de7e6d08ff`
(locked Cargo build, SDK 0.2.0).

Release action v1.23.0 uses the [attested v0.79.0 tools](https://github.com/wormation/plugin-release-action/releases/tag/tools-0.79.0-1)
for packing and independent verification. An OAuth credential can declare
up to 15 additional fixed GET paths in `lookup.additional`. List the eligible
access options for each path and grant each field lookup separately.
Follow the [v0.79.0 migration notes](https://github.com/wormation/wormation/blob/v0.79.0/docker/migrations/v0.79.0.md)
and verify that every worker advertises `host:plugin-oauth-permissions-v5`
before enabling a plugin with multiple paths. Existing single-path lookups
keep their requirements.

Use Wormation v0.29.0 or later for
`paged-reads`, JSON code templates or `xc-token` credentials.
Use v0.30.0 or later for `extended-pages` and `random-hex`.
Use v0.31.0 or later for `required-http-credential` and `http-body-10m`.
Use v0.32.0 or later for consumers binding only a subset of a provider's types.
The `forgejo-api`, `gitlab-api`, `github-api` and `download-envelope` requirements
need hosts with scoped forge and download support (newer than v0.32.0).
The `http-alternative` requirement needs a host supporting separately
approved HTTP credentials for fixed-origin OAuth consumers (v0.33.0).
The `signed-response` operation requires a newer host with durable prompt support.
`binary-upload-form-data` and `binary-upload-raw` require the pinned host
or a successor with plan 315 on the server and every worker. Review each
format alongside `binary-upload` for the installed kind.
For `dependent-choices` use the pinned host or a successor with plan 317 A.
Release action v1.22.0 uses the [attested v0.78.0 tools](https://github.com/wormation/plugin-release-action/releases/tag/tools-0.78.0-1)
for packing and independent verification. It accepts `oauth1` credential types
and scoped lookups that list several connection types. Upgrade the server,
editor and all workers to v0.78.0+ before installing packages that use either.

Since v1.21.0 the action accepts column mapping lookups,
`a1Header`, plugin-owned OAuth types with selectable `permissions`, OAuth
lookups and `consumer_hosts`. Upgrade the server, editor and all workers to
v0.77.0+ before installing packages that use them. The shared `google`
provider is retired: packing it or a plugin that pins it fails. Move those
plugins to their own Google credential, or keep an older action pin.

To use SDK 0.11.0 execution
metadata, set `executionMetadata: true` and declare `expressions` in the
descriptor. Include `expressions` and `execution-metadata` in the manifest.
Upgrade the server, editor and all workers to v0.73.0+ first. This toolchain
rejects `approval` and `signed-response`. Migrate those operations to
review links and the built-in Approval node.

For remote fields, the verifier compares `lookup:<profile>:<field>[:<parent>]`
and `choices:<field>` against the compiled descriptor. Each `choices:<field>`
requires a matching `lookups` declaration on a protocol 0.3.0 kind.
For a fixed `publicHost` on a credential-free kind, the picker needs no
workflow HTTP grant. Public lookups require Wormation v0.71.0+ on the
packer, independent verifier, server, editor and all workers. Both jobs
support them since v1.19.0. SDK v0.10.0 validates public lookup declarations.
For connection-backed declarations, include `http` and upgrade the server and every worker to v0.62.0 or later
before installation. Scoped alternatives and bracketed parameters require
v0.67.0+ on the packer, independent verifier, server, editor and workers.
Four distinct lookup parents require v0.68.0+ across those same tools and
services. Count optional and selector fields even when their values are omitted.
Each alternative requires its own `choices:<key>` even when it shares a
target field with another route. Both WIT worlds remain unchanged.
Grant each lookup separately; test manual entry with that grant disabled.
OAuth types with `token_path` require v0.70.0+ on the packer, independent
verifier, server and every worker. Older pins reject the manifest.
Protected HTTP profiles require plan 316 on all servers and workers.
The verifier checks the `protected-input`, `protected-capture` and
`protected-consume` operations derived from each compiled descriptor.
Scoped Forgejo groups additionally require `protected-forgejo-v2` and
the applicable grants, including `protected-read` for worker projections
and `protected-forgejo-sign` for federation. Check mixed-worker rejection
and signature verification on the installed component before rollout.
Test the installed version with dedicated credentials before rollout.
Upgrade servers, workers and the editor before using dependent selects.
Protocol 0.3 requires compatible servers
and workers plus cluster activation; Wormation v0.27.0 supports only the
older protocol. The packer and verifier accept `wormation:node@0.3.0`,
`wormation:node@0.2.0`,
legacy `rustmation:node@0.2.0`, plugin-defined credential manifests, the
destination options `tenant_hosts` (v0.18.0) and `hosts_from_credentials`
(v0.19.0), package and node icons (v0.20.0) and connection credentials
(connection fields, `expose`, `service_url`, OAuth 2 client credentials and
several bindings per kind, v0.22.0). Use a compatible [SDK](https://github.com/wormation/plugin-sdk),
jco 1.43.0 and componentize-py 0.26.0. JavaScript and Python projects without
`wit/node.wit` commit its lowercase SHA-256 in `sdk-wit.sha256` (`wit-v3/node.wit` for protocol 0.3.0) and verify the
installed SDK against that digest in `build.sh`. Caller scripts control guest
dependencies; commit lockfiles. See `action.yml`, `tools.json`, `install_tools.py`
and `source-host.sh` for the pinned tools and sources.
Run `python3 -m unittest -v`, `shellcheck host.sh source-host.sh` and `actionlint`. Commit
changes to tooling first, then update the workflow's internal SHA pins together.
Test all three template releases (`plugin-hello-rust`, `plugin-hello-javascript`
and `plugin-hello-python`) before advancing `v1`. Start an isolated Wormation
server with a worker, a fresh tenant and the checkout's buf CLI.
Set `TEST_WORMATION_TOKEN` to a test admin session token and authenticate `gh`.
For each project run `python3 check_release.py OWNER/REPO v1.3.0 --wormation
../wormation --url http://127.0.0.1:8080`. This downloads the single asset,
checks its identity, uploads and enables the package and executes a draft.
Discard the test tenant afterwards. The shared discovery examples in
`fixtures/releases.json` cover stable and prerelease metadata. Also test the
current offline Hello v2 releases. MIT licensed.

## Prebuilt tools and recovery

On GitHub-hosted Ubuntu 24.04 x64, each job downloads its own tools with no
token or cache. `tools.json` pins the host CLI, WIT files and independent
verifier. `install_tools.py` pins the upstream Linux wasm-tools archive.
The installer checks archive size and SHA-256, accepts only the expected files
and checks each file before adding binaries to PATH. Rust guests still build
from source. Other systems retain the locked build in `source-host.sh`.

If GitHub is unavailable, retry the failed job within artifact retention.
Stop on a digest failure. Check the URL, action SHA and producer provenance.
If necessary restore the previous CI and release workflow pins together on
a new commit. Never replace a tool asset, change a published plugin tag or
bypass verification.

Keep the release workflow on the default branch before tagging. If GitHub
refuses draft creation, check `contents: write`, the remote tag and whether
the tagged workflow changes reached the default branch. After addressing the
cause, rerun only failed jobs to preserve the verified artifact. Independent
JavaScript and Python guest builds can produce different component bytes.
Always compare the actual artifact digest before retrying publication.

### Refreshing tools

1. Review the core commit, Rust version, verifier and build recipe. Update
   the `produce` revision in `source-host.sh` first. Consumer builds and
   verification use the reviewed `tools.json` host on every platform until
   the new manifest is adopted. Push a fresh signed `tools-<host version>-<revision>`
   tag on the reviewed commit. `tools.yml` builds the CLI and verifier, checks
   locked license coverage, includes notices and exercises the stripped
   binaries on another runner. A separate job attests and publishes the
   archives and `tools.json` without changing Latest.
2. Download all three assets into an empty directory. Verify **each** with
   `gh attestation verify FILE -R wormation/plugin-release-action --signer-workflow
   wormation/plugin-release-action/.github/workflows/tools.yml --source-digest COMMIT
   --deny-self-hosted-runners`. Match the host, recipe, verifier, SDK, WIT,
   lockfile and target to the reviewed sources. Test clean extraction and
   compare fixture packages and digests against the source build before adopting
   the manifest. Keep old downloads available to pinned consumers.
3. Pin all three internal references in `release.yml` to the reviewed tooling
   commit. Exercise the resulting reusable workflow by its **new** commit SHA
   in isolated caller repositories. Publish a new version only after testing.

### Measuring releases

Use **Measure plugin publication** on a completed public caller run, or run
`python3 measure.py OWNER/REPO RUN_ID` with read access to that caller.
The result separates time to publication, workflow duration, runner seconds
for the three release jobs and scheduling gaps (including caller prerequisites).
Guest timings are diagnostic only. Compare clean first attempts at matching
versions and sources in separate test repositories. Do not mix retries or
already published tags into first-publication measurements.

On December 24, 2026, ten matched Capacities releases in private GitHub
repositories took a median **82 s** from run creation to publication on
v1.15.0, versus **1,378 s** on v1.14.0. Nearest-rank p90 was 91 s versus
1,543 s. All ten pairs produced identical bundles. Both groups used fresh
Ubuntu 24.04 x64 runners on the same image, with different batch schedules.
The [public Capacities 2.1.0 release](https://github.com/wormation/plugin-capacities/actions/runs/51666785330)
took 760 s on v1.14.0. Runner capacity and additional caller jobs affect
end-to-end times. The [shared tool build](https://github.com/wormation/plugin-release-action/actions/runs/51670510629)
took 522 s once for this tool revision.
