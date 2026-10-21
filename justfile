set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

_default:
    @just --list

# Format Python files with ruff.
fmt:
    uvx --from ruff ruff format .

# Lint Python, validate the case tree and catalog sync, and run cjval.
lint:
    @echo "{{BOLD}}Linting Python files...{{NORMAL}}"
    @uvx --from ruff ruff check .
    @echo "{{BOLD}}Validating case tree...{{NORMAL}}"
    @uv run python ./scripts/validate_case_layout.py
    just cjval

# Run repository helper unit tests.
test:
    uv run python -m unittest discover -s tests -v

# Run cjval on all conformance cases.
cjval:
    @echo "{{BOLD}}Running cjval on conformance cases...{{NORMAL}}"
    @status=0; while IFS= read -r -d '' file; do basename="$(basename "$file")"; output="$(cjval -q -e schemas/cityjson/noise.ext.json "$file" 2>&1)"; printf "%s %s\n" "$output" "$basename"; case "$output" in *"❌ File is invalid"*) status=1 ;; esac; done < <(find cases/conformance/v2_0 -type f -name '*.city.json' -print0); exit "$status"

# Rewrite catalog/cases.json from cases/.
sync-catalog:
    uv run python ./scripts/render_case_catalog.py

# Materialize every generated case into artifacts/generated/.
generate-data:
    ./scripts/generate_data.sh
    just _cjval-generated

[private]
_cjval-generated:
    @echo "{{BOLD}}Running cjval on generated workload cases...{{NORMAL}}"
    @status=0; while IFS= read -r -d '' file; do basename="$(basename "$file")"; output="$(cjval -q "$file" 2>&1)"; printf "%s %s\n" "$output" "$basename"; case "$output" in *"❌ File is invalid"*) status=1 ;; esac; done < <(find artifacts/generated -type f -name '*.city.json' -print0); exit "$status"

# Download the published 3DBAG layouts and compact operation fixture into artifacts/acquired/
acquire-3dbag:
    ./scripts/acquire_3dbag.sh

# Download the published Basisvoorziening 3D tile into artifacts/acquired/.
acquire-basisvoorziening-3d:
    uv run python ./scripts/acquire_basisvoorziening_3d.py

# Build a complete release snapshot for VERSION into OUTPUT.
build-release VERSION OUTPUT:
    @echo "{{BOLD}}Validating case tree...{{NORMAL}}"
    @uv run python ./scripts/validate_case_layout.py
    @echo "{{BOLD}}Materializing generated and acquired artifacts...{{NORMAL}}"
    just generate-data
    just acquire-3dbag
    just acquire-basisvoorziening-3d
    @echo "{{BOLD}}Building release snapshot...{{NORMAL}}"
    uv run python ./scripts/build_release.py --version {{VERSION}} --output {{OUTPUT}}

# Remove generated case data, acquired artifacts, generated docs pages, and the built site.
clean:
    rm -rf artifacts/generated
    rm -rf artifacts/acquired
    rm -f catalog/cases.json
    rm -rf docs/artifacts docs/cases docs/catalog docs/pipelines docs/reference docs/repository docs/schemas
    rm -rf site

# Start a local ProperDocs dev server.
docs-serve:
    uv run properdocs serve -o

# Build the MkDocs site.
docs-build:
    uv run properdocs build
