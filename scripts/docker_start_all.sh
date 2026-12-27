#!/usr/bin/env bash
set -euo pipefail

COMPOSE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/compose.sh"
# 所有镜像构建成功后再增量更新，构建失败时保留原服务。
"$COMPOSE" build "$@"
if ! "$COMPOSE" up -d --wait --wait-timeout 240; then
    "$COMPOSE" ps -a
    exit 1
fi

# 后端或对象存储单独重建时地址可能改变，前端需重新解析上游服务名。
"$COMPOSE" exec -T frontend nginx -s reload
"$COMPOSE" exec -T frontend curl --noproxy '*' -fsS --max-time 10 --retry 5 --retry-delay 2 \
    -o /dev/null http://127.0.0.1:3000/api/v1/health/readiness
"$COMPOSE" ps -a
