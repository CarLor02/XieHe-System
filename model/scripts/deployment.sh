#!/bin/bash

# Shared by source-build and tar-image deployment entrypoints.
wait_for_model_container() {
    local container_name="$1"
    local deadline=$((SECONDS + 120))
    local snapshot status health restarts

    while (( SECONDS < deadline )); do
        if ! snapshot=$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.RestartCount}}' "$container_name"); then
            break
        fi
        read -r status health restarts <<< "$snapshot"
        if [[ "$status" == "exited" || "$status" == "dead" || "$status" == "restarting" || "$restarts" != "0" ]]; then
            echo "Container failed during startup: $snapshot" >&2
            break
        fi
        if [[ "$status" == "running" && "$health" == "healthy" ]]; then
            docker ps --filter "name=^/${container_name}$" --format '{{.Names}}: {{.Status}}'
            return 0
        fi
        sleep 2
    done

    echo "Model service did not become healthy within 120 seconds: $container_name" >&2
    docker logs --tail 100 "$container_name" >&2 || true
    return 1
}

# 仅供独立模型主机使用。主系统通过 Compose 管理，模型端不读取主系统的凭据。
deploy_model() {
    local service_dir="$1" internal_port="$2" default_name="$3"
    if [[ -f "$service_dir/.env.build" ]]; then
        source "$service_dir/.env.build"
    fi
    : "${IMAGE_NAME:?请配置模型镜像名}"
    : "${STORAGE_AI_ENDPOINT:?请配置与后端相同的模型取图地址}"

    local build_args=(--add-host=host.docker.internal:host-gateway)
    if [[ -n "${PROXY_PORT:-}" ]]; then
        local proxy="${PROXY_HOST:-host.docker.internal}:$PROXY_PORT"
        build_args+=(
            --build-arg "HTTP_PROXY=http://$proxy"
            --build-arg "HTTPS_PROXY=http://$proxy"
            --build-arg "ALL_PROXY=socks5://$proxy"
            --build-arg "NO_PROXY=localhost,127.0.0.1,.local"
        )
    fi

    docker build "${build_args[@]}" -f "$service_dir/Dockerfile" -t "$IMAGE_NAME" "$service_dir/.."
    run_model_container "$IMAGE_NAME" "${CONTAINER_NAME:-$default_name}" "${PORT:-$internal_port}" "$internal_port"
}

run_model_container() {
    local image="$1" name="$2" port="$3" internal_port="$4"
    : "${STORAGE_AI_ENDPOINT:?请配置与后端相同的模型取图地址}"

    # 构建或导入完成，确认镜像具备健康检查后才替换旧容器。
    if [[ "$(docker image inspect --format '{{if .Config.Healthcheck}}{{index .Config.Healthcheck.Test 0}}{{end}}' "$image")" != CMD* ]]; then
        echo "镜像不存在或未配置健康检查 $image" >&2
        return 1
    fi
    if docker container inspect "$name" >/dev/null 2>&1; then
        docker stop "$name"
        docker rm "$name"
    fi
    docker run -d --name "$name" -p "$port:$internal_port" --restart unless-stopped \
        --log-driver local --log-opt max-size=20m --log-opt max-file=5 --log-opt compress=true \
        -e "STORAGE_AI_ENDPOINT=$STORAGE_AI_ENDPOINT" \
        -e "IMAGE_FILE_BUCKET=${IMAGE_FILE_BUCKET:-medical-image-files}" "$image"
    wait_for_model_container "$name"
}
