#!/usr/bin/env bash
# 沿用主系统的服务列表和健康检查，避免遗漏模型和后台 Worker。
set -euo pipefail

COMPOSE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/compose.sh"
"$COMPOSE" build
"$COMPOSE" up -d --wait --wait-timeout 240
"$COMPOSE" exec -T frontend nginx -s reload
"$COMPOSE" ps -a
