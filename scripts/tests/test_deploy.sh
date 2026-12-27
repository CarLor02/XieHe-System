#!/usr/bin/env bash
# 在没有 Git 元数据的临时目录模拟服务器部署，不访问守护进程或宿主机服务。
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
project="$(mktemp -d)"
trap 'rm -rf "$project"' EXIT
mkdir "$project/scripts"
cp "$root/deploy.sh" "$project"
cp "$root/scripts/docker_start_all.sh" "$project/scripts"
cd "$project"
export PATH="$project:$PATH" TRACE="$project/commands"

cat > docker <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >> "$TRACE"
[[ "$*" == "--version" || "$*" == "compose version" ]]
STUB
ln -s docker sudo
cat > scripts/compose.sh <<'STUB'
#!/usr/bin/env bash
echo "$*" >> "$TRACE"
[[ "$1" != "${FAIL_STEP:-}" ]]
STUB
chmod +x docker scripts/compose.sh

printf y | ./deploy.sh >/dev/null
grep -q '^build' "$TRACE"
grep -q '^up .*--wait' "$TRACE"
grep -q '^exec .*frontend nginx -s reload' "$TRACE"
grep -q '^exec .*frontend .*health/readiness' "$TRACE"
if grep -Eq '^(stop|down|restart|rm|docker (image|system|exec|ps))|--force-recreate' "$TRACE"; then
    echo "部署不应停止整套服务或清理宿主机" >&2
    exit 1
fi

for step in build up exec; do
    : > "$TRACE"
    if FAIL_STEP="$step" ./deploy.sh <<< yn >/dev/null; then
        echo "$step 失败时仍报告部署成功" >&2
        exit 1
    fi
    if [[ "$step" == build ]] && grep -Eq '^(up|down|stop|restart)' "$TRACE"; then
        echo "构建失败时不应操作运行中的服务" >&2
        exit 1
    fi
done
echo 'PASS: 增量发布保留运行中的服务，构建、启动和代理检查失败均返回非零'
