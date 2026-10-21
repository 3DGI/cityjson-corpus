#!/usr/bin/env bash

set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
corpus_path="${repo_dir}/catalog/cases.json"
schema_path="${CJFAKE_MANIFEST_SCHEMA:-${repo_dir}/schemas/cityjson-fake-manifest.schema.json}"
cityjson_fake_cargo="${CJFAKE_CARGO_MANIFEST:-${repo_dir}/../cityjson-rs/crates/cityjson-fake/Cargo.toml}"
output_dir="${CORPUS_GENERATED_DIR:-${repo_dir}/artifacts/generated}"

for tool in jq cargo; do
  if ! command -v "${tool}" >/dev/null 2>&1; then
    echo "missing required tool: ${tool}" >&2
    exit 1
  fi
done

if [[ ! -f "${corpus_path}" ]]; then
  echo "missing corpus catalog: ${corpus_path}" >&2
  exit 1
fi

if [[ ! -f "${schema_path}" ]]; then
  echo "missing manifest schema: ${schema_path}" >&2
  exit 1
fi

if [[ ! -f "${cityjson_fake_cargo}" ]]; then
  echo "missing cityjson-fake Cargo manifest: ${cityjson_fake_cargo}" >&2
  exit 1
fi

uv run python "${repo_dir}/scripts/render_case_catalog.py" --check

missing_profiles="$(jq -r '[.cases[] | select(.artifact_mode == "generated" and (.artifact_paths.profile == null or .artifact_paths.profile == ""))] | length' "${corpus_path}")"
if [[ "${missing_profiles}" != "0" ]]; then
  echo "generated cases without a profile fixture: ${missing_profiles}" >&2
  exit 1
fi

rm -rf "${output_dir}"
mkdir -p "${output_dir}"

while IFS=$'\t' read -r case_id profile_path; do
  [[ -n "${case_id}" ]] || continue
  [[ -n "${profile_path}" ]] || continue

  case_profile_path="${repo_dir}/${profile_path}"
  if [[ ! -f "${case_profile_path}" ]]; then
    echo "missing profile fixture for ${case_id}: ${profile_path}" >&2
    exit 1
  fi

  cargo run --quiet --manifest-path "${cityjson_fake_cargo}" --features cli -- \
    --manifest "${case_profile_path}" \
    --schema "${schema_path}" \
    --output "${output_dir}/${case_id}.city.json"
done < <(jq -r '.cases[] | select(.artifact_mode == "generated") | [.id, .artifact_paths.profile] | @tsv' "${corpus_path}")

echo "wrote ${output_dir}"
