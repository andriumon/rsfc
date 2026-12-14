#!/bin/bash
# Run RSFC inside its Docker container.
#
# Usage: ./run_rsfc.sh [RSFC options]
#   Same options as the rsfc command (run './run_rsfc.sh --help' to list them).
#   Paths given to --local and --metadata are mounted into the container automatically.
#   Results are written to ./rsfc_output/ and ./RSFC_REPORT.md in the current directory.
#
# Image: set RSFC_IMAGE to use another image (default: rsfc-docker, built locally), e.g.
#   RSFC_IMAGE=<dockerhub-user>/rsfc:latest ./run_rsfc.sh --repo https://github.com/owner/repo
#
# Only --local and --metadata are handled here (they need a volume). Every other option is
# passed to rsfc unchanged, so its validation and error messages always match the current version.

set -e

IMAGE="${RSFC_IMAGE:-rsfc-docker}"

RSFC_ARGS=()
DOCKER_MOUNTS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --local|--local=*)
            if [[ "$1" == --local=* ]]; then LOCAL_PATH="${1#--local=}"; shift
            else LOCAL_PATH="${2:-}"; shift; [[ $# -gt 0 ]] && shift; fi
            if [ -z "$LOCAL_PATH" ] || [ ! -d "$LOCAL_PATH" ]; then
                echo "Error: '--local' must be an existing directory (got '$LOCAL_PATH')." >&2
                exit 2
            fi
            ABS_LOCAL_PATH=$(cd "$LOCAL_PATH" && pwd)
            DOCKER_MOUNTS+=(-v "$ABS_LOCAL_PATH:/rsfc/target_repo")
            RSFC_ARGS+=(--local /rsfc/target_repo)
            ;;
        --metadata|--metadata=*)
            if [[ "$1" == --metadata=* ]]; then METADATA_PATH="${1#--metadata=}"; shift
            else METADATA_PATH="${2:-}"; shift; [[ $# -gt 0 ]] && shift; fi
            if [ -z "$METADATA_PATH" ] || [ ! -f "$METADATA_PATH" ]; then
                echo "Error: '--metadata' must be an existing file (got '$METADATA_PATH')." >&2
                exit 2
            fi
            ABS_METADATA_PATH=$(cd "$(dirname "$METADATA_PATH")" && pwd)/$(basename "$METADATA_PATH")
            DOCKER_MOUNTS+=(-v "$ABS_METADATA_PATH:/rsfc/somef_metadata.json")
            RSFC_ARGS+=(--metadata /rsfc/somef_metadata.json)
            ;;
        *)
            # --repo (GitHub/GitLab URL or Zenodo DOI), -b, -v, -t, --id, --ftr, -s, --help...
            RSFC_ARGS+=("$1")
            shift
            ;;
    esac
done

if ! docker image inspect "$IMAGE" >/dev/null 2>&1 && [[ "$IMAGE" != */* ]]; then
    echo "Error: Docker image '$IMAGE' not found. Build it first with:" >&2
    echo "  docker build -t $IMAGE ." >&2
    echo "or use a published image: RSFC_IMAGE=<dockerhub-user>/rsfc:latest $0 ..." >&2
    exit 1
fi

# Outputs: rsfc_output/ (assessment JSON, SOMEF output) and RSFC_REPORT.md.
# The report file must exist before mounting it, or Docker would create a directory.
OUTPUT_DIR="$(pwd)/rsfc_output"
REPORT_FILE="$(pwd)/RSFC_REPORT.md"
mkdir -p "$OUTPUT_DIR"
touch "$REPORT_FILE"
# Don't leave an empty report behind if RSFC fails or only prints --help
trap '[ -s "$REPORT_FILE" ] || rm -f "$REPORT_FILE"' EXIT

docker run --rm \
    -v "$OUTPUT_DIR:/rsfc/rsfc_output" \
    -v "$REPORT_FILE:/rsfc/RSFC_REPORT.md" \
    "${DOCKER_MOUNTS[@]}" \
    -e PYTHONWARNINGS="ignore" \
    "$IMAGE" \
    "${RSFC_ARGS[@]}"