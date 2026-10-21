#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

if __package__:
    from .cityjson_artifacts import (
        directory_size,
        sha256_directory,
        sha256_file,
    )
    from .corpus_cases import (
        CATALOG_PATH,
        CORRECTNESS_LAYERS,
        ROOT,
        CaseRecord,
        load_case_records,
        load_json_object,
        render_catalog_text,
    )
else:
    from cityjson_artifacts import directory_size, sha256_directory, sha256_file
    from corpus_cases import (
        CATALOG_PATH,
        CORRECTNESS_LAYERS,
        ROOT,
        CaseRecord,
        load_case_records,
        load_json_object,
        render_catalog_text,
    )

try:
    from jsonschema import Draft202012Validator
except ImportError as exc:  # pragma: no cover
    raise SystemExit(f"jsonschema is required: {exc}") from exc


RELEASE_SCHEMA_PATH = ROOT / "schemas" / "release.schema.json"
PYPROJECT_PATH = ROOT / "pyproject.toml"
DEFAULT_REMOTE_TEMPLATE = (
    "https://data.3dgi.xyz/corpora/cityjson/releases/v{version}"
)
REPO_LICENSE = "CC-BY-4.0"
REPO_ATTRIBUTION = (
    "CityJSON corpus by the 3D Geoinformation group, TU Delft, licensed under "
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)."
)
SEMVER_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
TAG_PATTERN = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")
CASE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class ReleaseError(RuntimeError):
    pass


@dataclass(frozen=True)
class ResolvedCase:
    record: CaseRecord
    artifact: Path
    artifact_name: str
    license_id: str
    attribution: str
    recipe: str | None

    @property
    def case_id(self) -> str:
        return self.record.case_id

    @property
    def casespec(self) -> str:
        return f"{self.case_id}/payload"


@dataclass(frozen=True)
class ExcludedCase:
    case_id: str
    reason: str


@dataclass(frozen=True)
class ToolBinaries:
    geodepot: str
    cjval: str
    cjio: str

    @classmethod
    def from_env(cls) -> ToolBinaries:
        return cls(
            geodepot=os.environ.get("GEODEPOT_BIN", "geodepot"),
            cjval=os.environ.get("CJVAL_BIN", "cjval"),
            cjio=os.environ.get("CJIO_BIN", "cjio"),
        )


def require_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ReleaseError(f"{label} must be a non-empty string")
    return value


def safe_case_id(case_id: str) -> str:
    if not CASE_ID_PATTERN.match(case_id):
        raise ReleaseError(f"unsafe case id for Geodepot: {case_id!r}")
    return case_id


def read_corpus_version() -> str:
    with PYPROJECT_PATH.open("rb") as handle:
        document = tomllib.load(handle)
    project = document.get("project")
    if not isinstance(project, dict):
        raise ReleaseError(f"missing [project] table in {PYPROJECT_PATH}")
    return require_text(project.get("version"), f"project version in {PYPROJECT_PATH}")


def run_git(*arguments: str) -> str:
    process = subprocess.run(
        ["git", "-C", str(ROOT), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        raise ReleaseError(
            f"git {' '.join(arguments)} failed: {process.stderr.strip()}"
        )
    return process.stdout.strip()


def resolve_git_state(version: str) -> tuple[str | None, str]:
    commit = run_git("rev-parse", "HEAD")
    if not re.match(r"^[0-9a-f]{40}$", commit):
        raise ReleaseError(f"unexpected git commit hash: {commit!r}")

    tags = [
        tag
        for tag in run_git("tag", "--points-at", "HEAD").splitlines()
        if TAG_PATTERN.match(tag)
    ]
    if not tags:
        return None, commit

    expected = f"v{version}"
    if expected not in tags:
        raise ReleaseError(
            f"HEAD carries version tag(s) {tags} but the requested version is {version}"
        )
    return expected, commit


def check_catalog(records: list[CaseRecord]) -> None:
    if not CATALOG_PATH.exists():
        raise ReleaseError(f"missing catalog file: {CATALOG_PATH}")
    current = CATALOG_PATH.read_text(encoding="utf-8")
    if current != render_catalog_text(records):
        raise ReleaseError(
            "catalog/cases.json is out of date; run `uv run python ./scripts/render_case_catalog.py`"
        )


def load_acquisition(record: CaseRecord) -> dict[str, object]:
    acquisition_path = record.case_dir / "acquisition.json"
    if not acquisition_path.exists():
        raise ReleaseError(f"missing acquisition manifest: {acquisition_path}")
    return load_json_object(acquisition_path)


def resolve_acquired_case(record: CaseRecord) -> ResolvedCase | ExcludedCase:
    case_id = safe_case_id(record.case_id)
    acquisition = load_acquisition(record)
    outputs = acquisition.get("outputs")
    if not isinstance(outputs, list):
        raise ReleaseError(f"acquisition outputs must be an array: {case_id}")

    canonical = [
        output
        for output in outputs
        if isinstance(output, dict)
        and output.get("validation_role") == "canonical"
    ]
    if len(canonical) != 1:
        return ExcludedCase(
            case_id,
            f"acquisition declares {len(canonical)} canonical outputs; "
            "exactly one is required",
        )

    output = canonical[0]
    if output.get("redistributable") is not True:
        return ExcludedCase(case_id, "canonical output is not redistributable")

    license_id = require_text(
        output.get("license"), f"{case_id} canonical output license"
    )
    attribution = require_text(
        output.get("attribution"), f"{case_id} canonical output attribution"
    )
    artifact_rel = require_text(
        output.get("path"), f"{case_id} canonical output path"
    )
    artifact = ROOT / artifact_rel
    if not artifact.exists():
        raise ReleaseError(f"missing acquired artifact for {case_id}: {artifact}")

    return ResolvedCase(
        record=record,
        artifact=artifact,
        artifact_name=artifact.name,
        license_id=license_id,
        attribution=attribution,
        recipe="acquisition.json",
    )


def resolve_repo_case(record: CaseRecord) -> ResolvedCase:
    case_id = safe_case_id(record.case_id)
    paths = record.artifact_paths
    mode = record.case_data.get("artifact_mode")

    if mode == "checked-in":
        key = "source"
        recipe = None
    elif mode == "generated":
        key = "generated"
        recipe = "profile.json"
    else:
        raise ReleaseError(f"unsupported artifact mode for {case_id}: {mode!r}")

    artifact_rel = paths.get(key)
    if not artifact_rel:
        raise ReleaseError(f"missing artifact_paths.{key} for {case_id}")
    artifact = ROOT / artifact_rel
    if not artifact.exists():
        raise ReleaseError(f"missing artifact for {case_id}: {artifact}")

    if mode == "generated":
        profile_rel = paths.get("profile")
        if not profile_rel:
            raise ReleaseError(f"missing artifact_paths.profile for {case_id}")
        profile = ROOT / profile_rel
        if not profile.exists():
            raise ReleaseError(f"missing generation profile for {case_id}: {profile}")

    return ResolvedCase(
        record=record,
        artifact=artifact,
        artifact_name=artifact.name,
        license_id=REPO_LICENSE,
        attribution=REPO_ATTRIBUTION,
        recipe=recipe,
    )


def resolve_cases(
    records: list[CaseRecord],
) -> tuple[list[ResolvedCase], list[ExcludedCase]]:
    included: list[ResolvedCase] = []
    excluded: list[ExcludedCase] = []
    seen: set[str] = set()

    for record in records:
        case_id = safe_case_id(record.case_id)
        if case_id in seen:
            raise ReleaseError(f"duplicate case id: {case_id}")
        seen.add(case_id)

        if record.case_data.get("artifact_mode") == "acquired":
            resolved = resolve_acquired_case(record)
            if isinstance(resolved, ExcludedCase):
                excluded.append(resolved)
            else:
                included.append(resolved)
        else:
            included.append(resolve_repo_case(record))

    included.sort(key=lambda case: case.case_id)
    excluded.sort(key=lambda case: case.case_id)
    return included, excluded


def copy_payload_entry(source: Path, destination: Path) -> None:
    if source.is_symlink():
        raise ReleaseError(f"refusing to copy symlink: {source}")
    if source.is_dir():
        shutil.copytree(source, destination, symlinks=False)
        for path in destination.rglob("*"):
            if path.is_symlink():
                raise ReleaseError(f"refusing to copy symlink: {source}")
        return
    if not source.is_file():
        raise ReleaseError(f"refusing to copy special file: {source}")
    shutil.copy2(source, destination)


def stage_payload(case: ResolvedCase, staging_root: Path) -> Path:
    payload_dir = staging_root / case.case_id / "payload"
    payload_dir.mkdir(parents=True)
    copy_payload_entry(case.record.case_path, payload_dir / "case.json")
    copy_payload_entry(case.record.invariants_path, payload_dir / "invariants.json")

    if case.recipe == "profile.json":
        profile_rel = case.record.artifact_paths.get("profile")
        if not profile_rel:
            raise ReleaseError(f"missing profile path for {case.case_id}")
        copy_payload_entry(ROOT / profile_rel, payload_dir / "profile.json")
    elif case.recipe == "acquisition.json":
        copy_payload_entry(
            case.record.case_dir / "acquisition.json",
            payload_dir / "acquisition.json",
        )

    artifact_dir = payload_dir / "artifact"
    artifact_dir.mkdir()
    copy_payload_entry(case.artifact, artifact_dir / case.artifact_name)
    return payload_dir


def expected_payload_names(case: ResolvedCase) -> set[str]:
    names = {"case.json", "invariants.json", f"artifact/{case.artifact_name}"}
    if case.recipe is not None:
        names.add(case.recipe)
    return names


def verify_staged_payload(case: ResolvedCase, payload_dir: Path) -> None:
    actual = {
        path.relative_to(payload_dir).as_posix()
        for path in payload_dir.rglob("*")
        if path.is_file() or path.is_symlink()
    }
    expected = expected_payload_names(case)
    if actual != expected:
        raise ReleaseError(
            f"unexpected payload content for {case.case_id}: "
            f"extra={sorted(actual - expected)} missing={sorted(expected - actual)}"
        )


def run_tool(command: list[str], cwd: Path) -> str:
    process = subprocess.run(
        command,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        raise ReleaseError(
            f"command failed ({' '.join(command)}): {process.stderr.strip()}"
        )
    return process.stdout


def tool_version(binary: str) -> str:
    output = run_tool([binary, "--version"], ROOT)
    first_line = output.strip().splitlines()[0]
    match = re.search(r"v?([0-9]+\.[0-9]+(?:\.[0-9]+)?)", first_line)
    if match is None:
        raise ReleaseError(f"cannot parse version of {binary}: {first_line!r}")
    return match.group(1)


def load_index(output: Path) -> dict[str, dict[str, object]]:
    index_path = output / ".geodepot" / "index.geojson"
    if not index_path.exists():
        raise ReleaseError(f"missing Geodepot index: {index_path}")
    index = load_json_object(index_path)
    features = index.get("features")
    if not isinstance(features, list):
        raise ReleaseError(f"Geodepot index has no features array: {index_path}")

    items: dict[str, dict[str, object]] = {}
    for feature in features:
        if not isinstance(feature, dict):
            raise ReleaseError(f"invalid index feature in {index_path}")
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            raise ReleaseError(f"index feature without properties in {index_path}")
        case_name = properties.get("case_name")
        data_name = properties.get("data_name")
        if data_name != "payload":
            raise ReleaseError(
                f"unexpected data item name {data_name!r} for case {case_name!r}"
            )
        if case_name in items:
            raise ReleaseError(f"duplicate index entry for case {case_name!r}")
        items[str(case_name)] = properties
    return items


def verify_index(
    output: Path,
    included: list[ResolvedCase],
    staged_payloads: dict[str, Path],
) -> dict[str, dict[str, object]]:
    items = load_index(output)
    expected = {case.case_id for case in included}
    actual = set(items)
    if actual != expected:
        raise ReleaseError(
            f"index case set mismatch: extra={sorted(actual - expected)} "
            f"missing={sorted(expected - actual)}"
        )

    for case in included:
        properties = items[case.case_id]
        data_sha256 = properties.get("data_sha256")
        archive_sha256 = properties.get("archive_sha256")
        if not isinstance(data_sha256, str) or not SHA256_PATTERN.match(data_sha256):
            raise ReleaseError(f"invalid data_sha256 for {case.case_id}: {data_sha256!r}")
        if not isinstance(archive_sha256, str) or not SHA256_PATTERN.match(
            archive_sha256
        ):
            raise ReleaseError(
                f"invalid archive_sha256 for {case.case_id}: {archive_sha256!r}"
            )

        data_size = properties.get("data_size")
        archive_size = properties.get("archive_size")
        if not isinstance(data_size, int) or isinstance(data_size, bool):
            raise ReleaseError(f"invalid data_size for {case.case_id}: {data_size!r}")
        if not isinstance(archive_size, int) or isinstance(archive_size, bool):
            raise ReleaseError(
                f"invalid archive_size for {case.case_id}: {archive_size!r}"
            )

        archive = output / ".geodepot" / "cases" / case.case_id / "payload.tar"
        if not archive.is_file():
            raise ReleaseError(f"missing payload archive for {case.case_id}: {archive}")
        if sha256_file(archive) != archive_sha256:
            raise ReleaseError(f"archive digest mismatch for {case.case_id}")
        if archive.stat().st_size != archive_size:
            raise ReleaseError(f"archive size mismatch for {case.case_id}")

        payload_dir = staged_payloads[case.case_id]
        if sha256_directory(payload_dir) != data_sha256:
            raise ReleaseError(f"payload digest mismatch for {case.case_id}")
        if directory_size(payload_dir) != data_size:
            raise ReleaseError(f"payload size mismatch for {case.case_id}")

    return items


def build_suites(included: list[ResolvedCase]) -> dict[str, list[str]]:
    correctness = sorted(
        case.case_id
        for case in included
        if case.record.case_data.get("layer") in CORRECTNESS_LAYERS
    )
    workloads = sorted(
        case.case_id
        for case in included
        if case.record.case_data.get("layer") == "workload"
    )
    return {
        "correctness": correctness,
        "workloads": workloads,
        "all": sorted(set(correctness) | set(workloads)),
    }


def build_licenses(included: list[ResolvedCase]) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str], list[str]] = {}
    for case in included:
        grouped.setdefault((case.license_id, case.attribution), []).append(
            case.case_id
        )
    return [
        {
            "license": license_id,
            "attribution": attribution,
            "cases": sorted(cases),
        }
        for (license_id, attribution), cases in sorted(grouped.items())
    ]


def build_case_record(case: ResolvedCase) -> dict[str, object]:
    data = case.record.case_data
    cityjson_version = data.get("cityjson_version")
    return {
        "casespec": case.casespec,
        "layer": require_text(data.get("layer"), f"layer for {case.case_id}"),
        "artifact_mode": require_text(
            data.get("artifact_mode"), f"artifact_mode for {case.case_id}"
        ),
        "representation": require_text(
            data.get("representation"), f"representation for {case.case_id}"
        ),
        "description": require_text(
            data.get("description"), f"description for {case.case_id}"
        ),
        "cityjson_version": (
            cityjson_version if isinstance(cityjson_version, str) else None
        ),
        "source_kind": require_text(
            data.get("source_kind"), f"source_kind for {case.case_id}"
        ),
        "geometry_kind": require_text(
            data.get("geometry_kind"), f"geometry_kind for {case.case_id}"
        ),
        "family": require_text(data.get("family"), f"family for {case.case_id}"),
        "assertions": [
            require_text(assertion, f"assertion for {case.case_id}")
            for assertion in data.get("assertions", [])
        ],
        "invariant": "invariants.json",
        "artifact": f"artifact/{case.artifact_name}",
    }


def build_release_document(
    *,
    version: str,
    git_tag: str | None,
    git_commit: str,
    output: Path,
    tools: dict[str, str],
    included: list[ResolvedCase],
    excluded: list[ExcludedCase],
) -> dict[str, object]:
    index_path = output / ".geodepot" / "index.geojson"
    items = load_index(output)
    archive_bytes = sum(
        int(properties["archive_size"])  # type: ignore[arg-type]
        for properties in items.values()
    )

    return {
        "schema_version": 1,
        "version": version,
        "source": {"git_tag": git_tag, "git_commit": git_commit},
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "complete",
        "index": {
            "path": ".geodepot/index.geojson",
            "sha256": sha256_file(index_path),
            "byte_size": index_path.stat().st_size,
        },
        "generator": {
            "name": "cityjson-corpus",
            "version": read_corpus_version(),
            "commit": git_commit,
        },
        "tools": tools,
        "counts": {
            "cases": len(included),
            "archives": len(items),
            "archive_bytes": archive_bytes,
        },
        "licenses": build_licenses(included),
        "cases": {
            case.case_id: build_case_record(case) for case in included
        },
        "suites": build_suites(included),
        "excluded_cases": [
            {"id": item.case_id, "reason": item.reason} for item in excluded
        ],
    }


def validate_release_document(document: dict[str, object]) -> None:
    schema = json.loads(RELEASE_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(document)

    cases = document["cases"]
    assert isinstance(cases, dict)
    counts = document["counts"]
    assert isinstance(counts, dict)
    suites = document["suites"]
    assert isinstance(suites, dict)

    if counts["cases"] != len(cases):
        raise ReleaseError("counts.cases does not match the case map")
    if counts["archives"] != len(cases):
        raise ReleaseError("counts.archives does not match the case map")

    suite_union = sorted(
        set(suites["correctness"]) | set(suites["workloads"])  # type: ignore[operator]
    )
    if suites["all"] != suite_union:  # type: ignore[typeddict-item]
        raise ReleaseError("suites.all is not the union of the other suites")
    for name in ("correctness", "workloads", "all"):
        for case_id in suites[name]:  # type: ignore[index]
            if case_id not in cases:
                raise ReleaseError(f"suite {name} references unknown case {case_id}")

    licensed: set[str] = set()
    for record in document["licenses"]:  # type: ignore[union-attr]
        for case_id in record["cases"]:  # type: ignore[index]
            if case_id not in cases:
                raise ReleaseError(f"license record references unknown case {case_id}")
            if case_id in licensed:
                raise ReleaseError(f"case {case_id} appears in multiple license records")
            licensed.add(case_id)
    if licensed != set(cases):
        raise ReleaseError("license records do not cover every included case")


def render_release_text(document: dict[str, object]) -> str:
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def build_snapshot(
    *,
    version: str,
    output: Path,
    remote: str,
    binaries: ToolBinaries,
) -> dict[str, object]:
    corpus_version = read_corpus_version()
    if version != corpus_version:
        raise ReleaseError(
            f"requested version {version} does not match corpus version {corpus_version}"
        )
    if not SEMVER_PATTERN.match(version):
        raise ReleaseError(f"version is not a semantic version: {version!r}")

    if output.exists() and any(output.iterdir()):
        raise ReleaseError(f"output directory is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)

    git_tag, git_commit = resolve_git_state(version)
    records = load_case_records()
    check_catalog(records)
    included, excluded = resolve_cases(records)

    staging_root = Path(
        tempfile.mkdtemp(dir=output.parent, prefix=".build-release-")
    )
    try:
        staged_payloads: dict[str, Path] = {}
        for case in included:
            payload_dir = stage_payload(case, staging_root)
            verify_staged_payload(case, payload_dir)
            staged_payloads[case.case_id] = payload_dir

        run_tool([binaries.geodepot, "init"], cwd=output)
        for case in included:
            run_tool(
                [
                    binaries.geodepot,
                    "add",
                    case.casespec,
                    str(staged_payloads[case.case_id]),
                    "--as-data",
                    "--license",
                    case.license_id,
                    "--description",
                    require_text(
                        case.record.case_data.get("description"),
                        f"description for {case.case_id}",
                    ),
                ],
                cwd=output,
            )
        run_tool([binaries.geodepot, "check"], cwd=output)

        verify_index(output, included, staged_payloads)

        tools = {
            "geodepot": tool_version(binaries.geodepot),
            "cjval": tool_version(binaries.cjval),
            "cjio": tool_version(binaries.cjio),
        }
        document = build_release_document(
            version=version,
            git_tag=git_tag,
            git_commit=git_commit,
            output=output,
            tools=tools,
            included=included,
            excluded=excluded,
        )
        validate_release_document(document)

        (output / "release.json").write_text(
            render_release_text(document), encoding="utf-8"
        )
        lock = {
            "version": version,
            "remote": remote,
            "index_sha256": document["index"]["sha256"],  # type: ignore[index]
        }
        (output / "cityjson-corpus.lock").write_text(
            json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return document
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build an immutable Geodepot-based corpus release snapshot."
    )
    parser.add_argument("--version", required=True, help="Corpus semantic version.")
    parser.add_argument(
        "--output", required=True, type=Path, help="Release root directory to create."
    )
    parser.add_argument(
        "--remote",
        default=None,
        help="Public release root URL recorded in the consumer lock file.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    remote = args.remote or DEFAULT_REMOTE_TEMPLATE.format(version=args.version)
    output = args.output
    if output.exists() and output.is_file():
        raise ReleaseError(f"output path is a file: {output}")

    document = build_snapshot(
        version=args.version,
        output=output,
        remote=remote,
        binaries=ToolBinaries.from_env(),
    )
    index = document["index"]
    assert isinstance(index, dict)
    print(f"built release {document['version']} at {output}")
    print(f"index sha256: {index['sha256']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReleaseError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
