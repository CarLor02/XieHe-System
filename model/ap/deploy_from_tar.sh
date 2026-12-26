#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../scripts/deployment.sh"

docker load -i spine-analysis-api.tar
run_model_container spine-analysis-api:latest spine-api 8001 8001
