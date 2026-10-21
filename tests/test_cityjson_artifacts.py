from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_release import (
    ExcludedCase,
    ReleaseError,
    ResolvedCase,
    build_licenses,
    build_release_document,
    build_suites,
    expected_payload_names,
    render_release_text,
    resolve_acquired_case,
    resolve_cases,
    resolve_repo_case,
    safe_case_id,
    stage_payload,
    validate_release_document,
    verify_staged_payload,
)
from scripts.cityjson_artifacts import (
    ArtifactError,
    describe_artifact,
    sha256_directory,
    split_feature_files,
)
from scripts.corpus_cases import CaseRecord

HEADER = {
    "type": "CityJSON",
    "version": "2.0",
    "CityObjects": {},
    "vertices": [],
    "metadata": {
        "referenceSystem": "https://example.com/crs",
        "geographicalExtent": [0, 0, 0, 10, 10, 10],
    },
}
FEATURE = {
    "type": "CityJSONFeature",
    "id": "building-a",
    "CityObjects": {
        "building-a": {
            "type": "Building",
            "children": ["building-a-part"],
            "attributes": {"name": "A"},
            "geometry": [{"type": "MultiSurface", "lod": "0", "boundaries": []}],
        },
        "building-a-part": {
            "type": "BuildingPart",
            "parents": ["building-a"],
            "geometry": [
                {
                    "type": "Solid",
                    "lod": "2.2",
                    "boundaries": [],
                    "semantics": {"surfaces": [{"type": "RoofSurface"}]},
                }
            ],
        },
    },
    "vertices": [[0, 0, 0], [1, 0, 0]],
}


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")


def write_jsonl(path: Path, *payloads: object) -> None:
    path.write_text(
        "".join(json.dumps(payload) + "\n" for payload in payloads),
        encoding="utf-8",
    )


class DescribeArtifactTest(unittest.TestCase):
    def test_cityjson_summary_counts_root_objects(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sample.city.json"
            document = dict(HEADER)
            document["CityObjects"] = FEATURE["CityObjects"]
            document["vertices"] = FEATURE["vertices"]
            write_json(path, document)

            summary = describe_artifact(path, "cityjson")["summary"]

        self.assertEqual(summary["feature_count"], 1)
        self.assertEqual(summary["cityobject_count"], 2)
        self.assertEqual(
            summary["cityobject_types"], {"Building": 1, "BuildingPart": 1}
        )
        self.assertEqual(summary["vertex_count"], 2)
        self.assertEqual(summary["geometry_types"], ["MultiSurface", "Solid"])
        self.assertEqual(summary["lods"], ["0", "2.2"])
        self.assertEqual(summary["semantic_surface_types"], ["RoofSurface"])
        self.assertEqual(summary["attribute_keys"], ["name"])

    def test_jsonl_summary_aggregates_feature_packages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sample.city.jsonl"
            second_feature = dict(FEATURE)
            second_feature["id"] = "building-b"
            write_jsonl(path, HEADER, FEATURE, second_feature)

            summary = describe_artifact(path, "jsonl")["summary"]

        self.assertEqual(summary["feature_count"], 2)
        self.assertEqual(summary["cityobject_count"], 4)
        self.assertEqual(summary["vertex_count"], 4)

    def test_jsonl_rejects_missing_metadata_header(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sample.city.jsonl"
            write_jsonl(path, FEATURE)

            with self.assertRaisesRegex(ArtifactError, "CityJSON object"):
                describe_artifact(path, "jsonl")


class SplitFeatureFilesTest(unittest.TestCase):
    def test_split_writes_metadata_and_feature_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "sample.city.jsonl"
            destination = root / "feature-files"
            write_jsonl(source, HEADER, FEATURE)

            split_feature_files(source, destination)
            summary = describe_artifact(destination, "feature-files")["summary"]

            self.assertTrue((destination / "metadata.json").exists())
            self.assertTrue(
                (destination / "features" / "building-a.city.jsonl").exists()
            )
            self.assertEqual(summary["feature_count"], 1)
            self.assertEqual(summary["cityobject_count"], 2)

    def test_split_rejects_duplicate_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "sample.city.jsonl"
            write_jsonl(source, HEADER, FEATURE, FEATURE)

            with self.assertRaisesRegex(ArtifactError, "duplicate feature id"):
                split_feature_files(source, root / "feature-files")

    def test_split_rejects_unsafe_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "sample.city.jsonl"
            feature = dict(FEATURE)
            feature["id"] = "../outside"
            write_jsonl(source, HEADER, feature)

            with self.assertRaisesRegex(ArtifactError, "unsafe feature id"):
                split_feature_files(source, root / "feature-files")

    def test_directory_hash_is_deterministic(self) -> None:
        with (
            tempfile.TemporaryDirectory() as first_dir,
            tempfile.TemporaryDirectory() as second_dir,
        ):
            first = Path(first_dir)
            second = Path(second_dir)
            (first / "nested").mkdir()
            (second / "nested").mkdir()
            (first / "nested" / "b").write_text("two", encoding="utf-8")
            (first / "a").write_text("one", encoding="utf-8")
            (second / "a").write_text("one", encoding="utf-8")
            (second / "nested" / "b").write_text("two", encoding="utf-8")

            self.assertEqual(sha256_directory(first), sha256_directory(second))


def make_case_data(case_id: str, **overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "id": case_id,
        "layer": "conformance",
        "artifact_mode": "checked-in",
        "representation": "cityjson",
        "description": f"Case {case_id}.",
        "cityjson_version": "2.0",
        "source_kind": "synthetic",
        "geometry_kind": "dummy",
        "family": "core",
        "assertions": [],
    }
    data.update(overrides)
    return data


def make_record(
    root: Path,
    case_id: str,
    case_data: dict[str, object],
    acquisition: dict[str, object] | None = None,
) -> CaseRecord:
    case_dir = root / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    write_json(case_dir / "case.json", case_data)
    write_json(case_dir / "invariants.json", {"id": case_id})
    if acquisition is not None:
        write_json(case_dir / "acquisition.json", acquisition)
    return CaseRecord(
        case_dir=case_dir,
        case_path=case_dir / "case.json",
        invariants_path=case_dir / "invariants.json",
        case_data=case_data,
        invariants_data={"id": case_id},
        readme_path=None,
    )


def make_resolved(
    case_id: str,
    layer: str,
    license_id: str = "CC-BY-4.0",
    attribution: str = "corpus",
) -> ResolvedCase:
    record = CaseRecord(
        case_dir=Path(case_id),
        case_path=Path(case_id),
        invariants_path=Path(case_id),
        case_data=make_case_data(case_id, layer=layer),
        invariants_data={},
        readme_path=None,
    )
    return ResolvedCase(
        record=record,
        artifact=Path("README.md"),
        artifact_name="README.md",
        license_id=license_id,
        attribution=attribution,
        recipe=None,
    )


def make_acquisition_output(
    validation_role: str,
    redistributable: bool = True,
) -> dict[str, object]:
    return {
        "producer": "test",
        "derivation": "acquired",
        "validation_role": validation_role,
        "representation": "cityjson",
        "redistributable": redistributable,
        "license": "CC-BY-4.0",
        "attribution": "upstream",
        "path": "README.md",
    }


def make_release_document() -> dict[str, object]:
    return {
        "schema_version": 1,
        "version": "1.2.0",
        "source": {"git_tag": "v1.2.0", "git_commit": "0" * 40},
        "created_at": "2026-01-01T00:00:00Z",
        "status": "complete",
        "index": {
            "path": ".geodepot/index.geojson",
            "sha256": "0" * 64,
            "byte_size": 16,
        },
        "generator": {
            "name": "cityjson-corpus",
            "version": "1.2.0",
            "commit": "0" * 40,
        },
        "tools": {"geodepot": "1.0.9", "cjval": "0.9.0", "cjio": "0.10.1"},
        "counts": {"cases": 2, "archives": 2, "archive_bytes": 10},
        "licenses": [
            {
                "license": "CC-BY-4.0",
                "attribution": "corpus",
                "cases": ["a_case", "b_case"],
            }
        ],
        "cases": {
            "a_case": {
                "casespec": "a_case/payload",
                "layer": "conformance",
                "artifact_mode": "checked-in",
                "representation": "cityjson",
                "description": "Case a.",
                "cityjson_version": "2.0",
                "source_kind": "synthetic",
                "geometry_kind": "dummy",
                "family": "core",
                "assertions": [],
                "invariant": "invariants.json",
                "artifact": "artifact/README.md",
            },
            "b_case": {
                "casespec": "b_case/payload",
                "layer": "workload",
                "artifact_mode": "generated",
                "representation": "cityjson",
                "description": "Case b.",
                "cityjson_version": "2.0",
                "source_kind": "synthetic",
                "geometry_kind": "dummy",
                "family": "core",
                "assertions": [],
                "invariant": "invariants.json",
                "artifact": "artifact/README.md",
            },
        },
        "suites": {
            "correctness": ["a_case"],
            "workloads": ["b_case"],
            "all": ["a_case", "b_case"],
        },
        "excluded_cases": [],
    }


class SafeCaseIdTest(unittest.TestCase):
    def test_accepts_lowercase_identifiers(self) -> None:
        self.assertEqual(safe_case_id("io_3dbag_jsonl"), "io_3dbag_jsonl")

    def test_rejects_unsafe_identifiers(self) -> None:
        for case_id in ("", "UpperCase", "1starts", "has-dash", "has/slash", "a.b"):
            with self.assertRaisesRegex(ReleaseError, "unsafe case id"):
                safe_case_id(case_id)


class ResolveRepoCaseTest(unittest.TestCase):
    def test_checked_in_case_resolves_source_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "a_case",
                make_case_data("a_case", artifact_paths={"source": "README.md"}),
            )

            resolved = resolve_repo_case(record)

        self.assertEqual(resolved.casespec, "a_case/payload")
        self.assertEqual(resolved.artifact_name, "README.md")
        self.assertEqual(resolved.recipe, None)
        self.assertEqual(resolved.license_id, "CC-BY-4.0")

    def test_generated_case_requires_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "b_case",
                make_case_data(
                    "b_case",
                    artifact_mode="generated",
                    artifact_paths={"generated": "README.md"},
                ),
            )

            with self.assertRaisesRegex(ReleaseError, "artifact_paths.profile"):
                resolve_repo_case(record)

    def test_missing_artifact_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "a_case",
                make_case_data(
                    "a_case", artifact_paths={"source": "missing/file.json"}
                ),
            )

            with self.assertRaisesRegex(ReleaseError, "missing artifact"):
                resolve_repo_case(record)


class ResolveAcquiredCaseTest(unittest.TestCase):
    def test_canonical_redistributable_output_is_included(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "c_case",
                make_case_data("c_case", artifact_mode="acquired"),
                acquisition={
                    "version": 3,
                    "outputs": [make_acquisition_output("canonical")],
                },
            )

            resolved = resolve_acquired_case(record)

        self.assertIsInstance(resolved, ResolvedCase)
        assert isinstance(resolved, ResolvedCase)
        self.assertEqual(resolved.casespec, "c_case/payload")
        self.assertEqual(resolved.recipe, "acquisition.json")
        self.assertEqual(resolved.license_id, "CC-BY-4.0")
        self.assertEqual(resolved.attribution, "upstream")

    def test_benchmark_only_output_is_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "c_case",
                make_case_data("c_case", artifact_mode="acquired"),
                acquisition={
                    "version": 3,
                    "outputs": [make_acquisition_output("benchmark-only")],
                },
            )

            resolved = resolve_acquired_case(record)

        self.assertIsInstance(resolved, ExcludedCase)
        assert isinstance(resolved, ExcludedCase)
        self.assertEqual(resolved.case_id, "c_case")
        self.assertIn("canonical outputs", resolved.reason)

    def test_non_redistributable_output_is_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "c_case",
                make_case_data("c_case", artifact_mode="acquired"),
                acquisition={
                    "version": 3,
                    "outputs": [
                        make_acquisition_output("canonical", redistributable=False)
                    ],
                },
            )

            resolved = resolve_acquired_case(record)

        self.assertIsInstance(resolved, ExcludedCase)
        assert isinstance(resolved, ExcludedCase)
        self.assertEqual(resolved.reason, "canonical output is not redistributable")

    def test_multiple_canonical_outputs_are_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            record = make_record(
                Path(temp_dir),
                "c_case",
                make_case_data("c_case", artifact_mode="acquired"),
                acquisition={
                    "version": 3,
                    "outputs": [
                        make_acquisition_output("canonical"),
                        make_acquisition_output("canonical"),
                    ],
                },
            )

            resolved = resolve_acquired_case(record)

        self.assertIsInstance(resolved, ExcludedCase)


class ResolveCasesTest(unittest.TestCase):
    def test_partitions_and_sorts_cases(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            records = [
                make_record(
                    root,
                    "z_case",
                    make_case_data("z_case", artifact_paths={"source": "README.md"}),
                ),
                make_record(
                    root,
                    "a_case",
                    make_case_data(
                        "a_case",
                        artifact_mode="generated",
                        artifact_paths={
                            "generated": "README.md",
                            "profile": "justfile",
                        },
                    ),
                ),
                make_record(
                    root,
                    "m_case",
                    make_case_data("m_case", artifact_mode="acquired"),
                    acquisition={
                        "version": 3,
                        "outputs": [make_acquisition_output("benchmark-only")],
                    },
                ),
            ]

            included, excluded = resolve_cases(records)

        self.assertEqual([case.case_id for case in included], ["a_case", "z_case"])
        self.assertEqual([case.case_id for case in excluded], ["m_case"])

    def test_duplicate_case_ids_fail(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            records = [
                make_record(
                    root,
                    "a_case",
                    make_case_data("a_case", artifact_paths={"source": "README.md"}),
                ),
                make_record(
                    root,
                    "a_case",
                    make_case_data("a_case", artifact_paths={"source": "README.md"}),
                ),
            ]

            with self.assertRaisesRegex(ReleaseError, "duplicate case id"):
                resolve_cases(records)


class SuiteAndLicenseTest(unittest.TestCase):
    def test_suites_are_built_mechanically(self) -> None:
        included = [
            make_resolved("conf_case", "conformance"),
            make_resolved("inv_case", "invalid"),
            make_resolved("ops_case", "operation"),
            make_resolved("load_case", "workload"),
        ]

        suites = build_suites(included)

        self.assertEqual(
            suites["correctness"], ["conf_case", "inv_case", "ops_case"]
        )
        self.assertEqual(suites["workloads"], ["load_case"])
        self.assertEqual(
            suites["all"], ["conf_case", "inv_case", "load_case", "ops_case"]
        )

    def test_licenses_group_by_license_and_attribution(self) -> None:
        included = [
            make_resolved("a_case", "conformance"),
            make_resolved("b_case", "workload", attribution="other"),
            make_resolved("c_case", "conformance", attribution="other"),
        ]

        licenses = build_licenses(included)

        self.assertEqual(
            licenses,
            [
                {
                    "license": "CC-BY-4.0",
                    "attribution": "corpus",
                    "cases": ["a_case"],
                },
                {
                    "license": "CC-BY-4.0",
                    "attribution": "other",
                    "cases": ["b_case", "c_case"],
                },
            ],
        )


class PayloadTest(unittest.TestCase):
    def test_expected_payload_names_follow_recipe(self) -> None:
        checked_in = make_resolved("a_case", "conformance")
        generated = ResolvedCase(
            record=checked_in.record,
            artifact=Path("README.md"),
            artifact_name="README.md",
            license_id="CC-BY-4.0",
            attribution="corpus",
            recipe="profile.json",
        )

        self.assertEqual(
            expected_payload_names(checked_in),
            {"case.json", "invariants.json", "artifact/README.md"},
        )
        self.assertEqual(
            expected_payload_names(generated),
            {"case.json", "invariants.json", "profile.json", "artifact/README.md"},
        )

    def test_staged_payload_matches_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            record = make_record(
                root,
                "a_case",
                make_case_data("a_case", artifact_paths={"source": "README.md"}),
            )
            case = resolve_repo_case(record)
            staging = root / "staging"

            payload_dir = stage_payload(case, staging)
            verify_staged_payload(case, payload_dir)

            self.assertTrue((payload_dir / "case.json").is_file())
            self.assertTrue((payload_dir / "invariants.json").is_file())
            self.assertTrue((payload_dir / "artifact" / "README.md").is_file())

            (payload_dir / "extra.txt").write_text("extra", encoding="utf-8")
            with self.assertRaisesRegex(ReleaseError, "unexpected payload content"):
                verify_staged_payload(case, payload_dir)


class ReleaseDocumentTest(unittest.TestCase):
    def test_build_release_document_reports_totals(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir)
            index = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "case_name": "a_case",
                            "data_name": "payload",
                            "archive_size": 100,
                        },
                    },
                    {
                        "type": "Feature",
                        "properties": {
                            "case_name": "b_case",
                            "data_name": "payload",
                            "archive_size": 50,
                        },
                    },
                ],
            }
            (output / ".geodepot").mkdir()
            write_json(output / ".geodepot" / "index.geojson", index)
            included = [
                make_resolved("a_case", "conformance"),
                make_resolved("b_case", "workload"),
            ]

            document = build_release_document(
                version="1.2.0",
                git_tag="v1.2.0",
                git_commit="0" * 40,
                output=output,
                tools={"geodepot": "1.0.9", "cjval": "0.9.0", "cjio": "0.10.1"},
                included=included,
                excluded=[ExcludedCase("m_case", "benchmark-only output")],
            )

            validate_release_document(document)

        self.assertEqual(
            document["counts"], {"cases": 2, "archives": 2, "archive_bytes": 150}
        )
        self.assertEqual(document["excluded_cases"], [{"id": "m_case", "reason": "benchmark-only output"}])

    def test_validate_release_document_rejects_broken_documents(self) -> None:
        def check(document: dict[str, object]) -> None:
            with self.assertRaises(ReleaseError):
                validate_release_document(document)

        wrong_counts = make_release_document()
        wrong_counts["counts"] = {"cases": 3, "archives": 2, "archive_bytes": 10}
        check(wrong_counts)

        wrong_union = make_release_document()
        wrong_union["suites"] = {
            "correctness": ["a_case"],
            "workloads": ["b_case"],
            "all": ["a_case"],
        }
        check(wrong_union)

        unknown_suite_case = make_release_document()
        unknown_suite_case["suites"] = {
            "correctness": ["a_case", "ghost_case"],
            "workloads": ["b_case"],
            "all": ["a_case", "b_case", "ghost_case"],
        }
        check(unknown_suite_case)

        uncovered_license = make_release_document()
        uncovered_license["licenses"] = [
            {
                "license": "CC-BY-4.0",
                "attribution": "corpus",
                "cases": ["a_case"],
            }
        ]
        check(uncovered_license)

        duplicate_license = make_release_document()
        duplicate_license["licenses"] = [
            {
                "license": "CC-BY-4.0",
                "attribution": "corpus",
                "cases": ["a_case", "b_case"],
            },
            {
                "license": "CC-BY-4.0",
                "attribution": "other",
                "cases": ["b_case"],
            },
        ]
        check(duplicate_license)

    def test_render_release_text_is_stable(self) -> None:
        document = make_release_document()

        text = render_release_text(document)

        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(json.loads(text), document)
        self.assertEqual(render_release_text(document), text)
        self.assertEqual(text.count('"cases": {'), 1)


if __name__ == "__main__":
    unittest.main()
