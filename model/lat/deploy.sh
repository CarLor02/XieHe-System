#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../scripts/deployment.sh"
deploy_model "$SCRIPT_DIR" 8002 spine-scoliosis-api
