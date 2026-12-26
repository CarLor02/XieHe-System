#!/usr/bin/env bash
set -euo pipefail
umask 077
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="$project_dir/backend"
exec uv run --project "$project_dir/backend" --frozen --group storage-migration python -m scripts.online_backup "$@"
