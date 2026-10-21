# CityJSON Corpus Distribution: Implementation Plan

## Summary

Publish every redistributable checked-in, generated, and acquired corpus case
as an immutable snapshot using Geodepot's existing repository layout. Use the
existing scripts, `just`, and GitHub Actions; do not introduce Dagster or
another orchestration framework.

The corpus remains the source of case definitions, profiles, invariants,
provenance, and release metadata. Geodepot is the artifact distribution layer:
its verified index is the single source of artifact integrity, using SHA-256
for both source content and stored archives. The corpus release manifest adds
snapshot identity, suites, licensing, and provenance without duplicating
per-artifact hashes.

The distribution contract deliberately does not preserve the ignored
correctness and benchmark indexes or any earlier release layout.

## Current State

The repository currently renders `artifacts/correctness-index.json` and
`artifacts/benchmark-index.json` from `scripts/render_correctness_index.py`
and `scripts/generate_data.sh`, keeps `pipelines/README.md`, and runs
lint-only CI. There is no release schema, release builder, or publication
workflow. This plan replaces the two ignored indexes with `release.json` as
the only distribution index.

## Snapshot And Release Contract

Preserve the current Geodepot repository layout exactly:

```text
<release-root>/
├── release.json
├── cityjson-corpus.lock
└── .geodepot/
    ├── index.geojson
    └── cases/<case-id>/payload.tar
```

The lock file's `remote` identifies `<release-root>`. The consumer reads
`release.json` there and the unchanged Geodepot repository below
`<release-root>/.geodepot`. Do not relocate archives, publish
`.geodepot/config.json`, or introduce a corpus-specific Geodepot layout.

The consumer lock contract is:

```json
{
  "version": "1.2.0",
  "remote": "https://data.3dgi.xyz/corpora/cityjson/releases/v1.2.0",
  "index_sha256": "<64 lowercase hex characters>"
}
```

The version provides human meaning; the digest provides immutable identity.
Consumers pin both and never use a mutable discovery channel in reproducible
CI.

Replace acquisition-output `published` flags with these required fields:

- `redistributable`: whether the bytes may be included in a corpus release.
- `license`: SPDX license identifier.
- `attribution`: required attribution text.

Use `CC-BY-4.0` for the current 3DBAG and Basisvoorziening artifacts and retain
their derivation metadata so modified, subset, merged, exported, or
materialized artifacts are identifiable. The official upstream terms permit
redistribution with attribution:

- [3DBAG copyright and license](https://docs.3dbag.nl/en/copyright/)
- [PDOK 3D Basisvoorziening API metadata](https://api.pdok.nl/kadaster/3d-basisvoorziening/ogc/v1?f=html&lang=en)

Package one Geodepot case per corpus case ID, with one directory data item
named `payload`:

```text
payload/
├── case.json
├── invariants.json
├── profile.json or acquisition.json   # when applicable
└── artifact/<file-or-directory>
```

Add `schemas/release.schema.json` with release schema version 1. Define
`release.json` to contain:

- Corpus semantic version, source Git tag, and source commit.
- Creation timestamp and `status: "complete"`.
- SHA-256 and byte size of `.geodepot/index.geojson`.
- Pinned generator name, version, and commit plus Geodepot, `cjval`, and `cjio`
  versions.
- Case count, archive count, and aggregate archive bytes.
- License and attribution records.
- A case map containing each case's Geodepot casespec and resolved metadata,
  invariant, and artifact paths. Archive paths and integrity values are read
  from the verified Geodepot index.
- `correctness`, `workloads`, and `all` suite arrays.
- Excluded acquired cases and the reason for each exclusion.

Geodepot records `data_sha256`, `data_size`, `archive_sha256`, and
`archive_size` for every data item. The corpus and Geodepot use the same
directory digest definition: sorted UTF-8 relative POSIX paths, each prefixed
by its eight-byte big-endian path length and followed by its eight-byte
big-endian file size and file bytes. Symlinks and special files are rejected.

Build suites mechanically:

- `correctness`: every included conformance, invalid, and operation case.
- `workloads`: every included workload case.
- `all`: the union of the preceding suites.

Generated and checked-in cases are included under the repository data license.
An acquired case is included only when exactly one canonical output exists and
is explicitly redistributable. Other acquired cases remain in source metadata,
are omitted from all release suites, and are recorded under `excluded_cases`.

## Build And Simplification

Add one standard-library Python release builder that reuses the existing case
loading and artifact-description functions. It must:

1. Validate that the requested version matches `pyproject.toml` and, when
   present, the current `vMAJOR.MINOR.PATCH` tag.
2. Load the authoring catalog and resolve exactly one canonical artifact for
   every included case:
   - `artifact_paths.source` for checked-in cases.
   - `artifact_paths.generated` for generated cases.
   - The generated acquisition-manifest output containing the case ID for
     acquired cases.
3. Assemble each clean payload from an allowlist: case metadata, invariants,
   the applicable generation/acquisition recipe, and the resolved artifact.
4. Invoke `geodepot init` and `geodepot add` to add every payload as
   `<case-id>/payload`, using checked subprocess calls and no shell command
   construction.
5. Run `geodepot check`, verify that every index item has SHA-256 and size
   metadata, independently verify the index SHA-256, construct and validate
   `release.json`, and emit the consumer lock file.
6. Fail on unsafe case IDs, missing or ambiguous artifacts, extra payload
   files, missing licenses/attribution, inconsistent counts, a missing archive,
   or an incomplete Geodepot index.

Add one public entry point:

```text
just build-release VERSION=<semver> OUTPUT=<directory>
```

It runs source validation, materializes all generated and acquired artifacts,
builds the snapshot, and validates the result.

Simplify the existing build surface at the same time:

- Change generation to select every case with
  `artifact_mode == "generated"`, including the generated conformance case,
  rather than only workload profiles.
- Keep the separate 3DBAG and Basisvoorziening acquisition implementations,
  but emit the new redistribution, license, and attribution fields in their
  generated manifests.
- Retain `catalog/cases.json` as the authoring and documentation catalog.
- Remove the ignored `artifacts/correctness-index.json` and
  `artifacts/benchmark-index.json` contracts, their renderer and generation
  logic, related clean rules and documentation, and the redundant
  `pipelines/README.md`. `release.json` becomes the only distribution index.
- Update the independent-use and data-generation documentation around the
  payload layout, the three suites, consumer lock files, and
  `geodepot-get prepare`.

## Publication Workflow

Add a production workflow triggered only by protected tags matching
`vMAJOR.MINOR.PATCH` after validation inside the job.

The workflow must:

1. Use a non-cancelling concurrency group scoped to the release tag and a
   protected production GitHub environment.
2. Verify that the tag agrees with the corpus version.
3. Pin the `cityjson-rs`/`cityjson-fake` commit, Geodepot release,
   `geodepot-api` binary release, `cjval`, and `cjio` rather than resolving
   `latest`.
4. Run the existing lint and unit tests, acquire all current redistributable
   data, generate all profiles, build the complete snapshot, and verify every
   local archive and manifest.
5. Upload the complete tree through SSH to a unique
   `_staging/<version>-<run-id>` directory. Read the deploy host, user,
   filesystem root, public base URL, and dedicated SSH key from the production
   environment.
6. Create a temporary lock targeting the staging HTTPS URL and run
   `geodepot-get prepare --suite all` from an empty cache. Promotion is
   forbidden unless this retrieves and verifies the complete release.
7. Check that `releases/v<version>` does not exist, atomically rename staging
   to that path, recursively remove write permission, and verify the public
   final `release.json`.
8. Create a GitHub release containing `release.json`, the consumer lock file,
   and checksums. Do not duplicate the corpus archives on GitHub.

The SSH key must be dedicated to corpus publication and restricted on the
server to the staging and release directories. A maintainer's personal key or
an interactive shell is not acceptable.

## Consumer Integration

Consumer repositories run one setup step before tests:

```text
geodepot-get prepare \
  --lock cityjson-corpus.lock \
  --suite correctness \
  --cache "$CI_CACHE/cityjson-corpus"
```

The command prints the prepared root path; existing tests then read normal
filesystem paths and do not link Geodepot into every test or invoke
`cityjson-fake`. Recommended suites are `correctness` for ordinary CI and
`workloads` or `all` for benchmark runs. First run downloads the selected
suite; later runs reuse the verified cache; offline mode fails clearly when
required content is absent. Developers can override the resolved root with a
local corpus build when authoring cases. Corpus-dependent tests should not
silently skip in CI.

## Test Plan

Prefer adapting `tests/test_cityjson_artifacts.py` over adding test files.

- Extend it to cover artifact resolution for all three modes, generated
  conformance selection, redistribution exclusion, suite construction,
  release totals, Geodepot casespec mapping, and stable manifest rendering.
- Adapt case-layout validation to enforce safe Geodepot-compatible case IDs,
  explicit acquired-data licensing and attribution, and exactly one canonical
  distributable output for every included acquired case.
- Update ordinary CI to run the existing unit tests in addition to linting.
- Use the publication workflow's staged `prepare --suite all` as the required
  end-to-end acceptance test.
- Acceptance requires all three suites to resolve from the same lock, a second
  prepare to reuse the cache, an offline prepare to succeed afterward, and
  publication of an existing semantic version to fail.

Do not add corpus tests for Geodepot's hash implementation. The release builder
only needs to prove that it requires and consumes the SHA-256 index metadata.

## Deferred Work

Defer mutable `channels/latest.json`, signatures, pull-request previews, cache
pruning, self-hosted runners, and automated backup management. Retention and
backups remain server-operational prerequisites. Changing case bytes,
profiles, invariants, or case membership requires a new corpus version;
removal from a newer release must not remove a case from older snapshots.

## Assumptions

- Geodepot's canonical per-data archive layout remains unchanged. Its index
  made one deliberate breaking cleanup from SHA-1 to SHA-256 without a format
  version or compatibility layer.
- The first release includes every currently redistributable case. Both current
  acquired datasets qualify under CC BY 4.0 once their attribution metadata is
  corrected.
- The 3DGI file server supports public HTTPS reads, restricted SSH writes,
  atomic same-filesystem rename, and read-only release permissions.
- Consumers pin immutable version URLs and index SHA-256 values; they never use
  a mutable discovery channel in reproducible CI.
- Existing uncommitted workspace changes are user-owned and must not be reset
  or overwritten.
- Dagster is intentionally not introduced because the repository already has a
  small script-based build and no Dagster project or runtime requirement.
