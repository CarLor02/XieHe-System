#!/bin/bash
################################################################################
# XieHe Medical System - 单机局域网部署脚本 (deploy_pc.sh)
#
# 单机默认运行 AP 和 LAT。独立部署或无权重开发时，在 dotenv/.env.runtime 中设 COMPOSE_PROFILES=。
# 主系统通过 scripts/compose.sh 统一管理服务
#
# 用法:
#   chmod +x deploy_pc.sh
#   ./deploy_pc.sh [OPTIONS]
#
# 选项:
#   --ip <IP>          手动指定局域网 IP（默认自动检测）
#   --update-ip        仅更新 IP（不重新部署），IP 变化时使用
#   --branch <branch>  Git 分支（默认 main）
#   --skip-pull        跳过 git pull
#   --rebuild          强制重新构建所有镜像（不使用缓存）
#   --reset-env        重新生成所有 dotenv 配置文件
#   -y, --yes          跳过确认提示
#   -h, --help         显示帮助
#
# 示例:
#   ./deploy_pc.sh --skip-pull             # 使用当前代码部署，先准备模型权重
#   COMPOSE_PROFILES= ./deploy_pc.sh --skip-pull  # 首次生成不含本地模型的配置
#   ./deploy_pc.sh --update-ip             # 服务器 IP 变更后只更新配置
################################################################################

set -euo pipefail



# ==================== 固定密码配置 ====================
# 如果设置为固定值，则使用固定密码；留空则生成随机密码
FIXED_MYSQL_PASSWORD="xiehe_mysql_2024"
FIXED_MINIO_PASSWORD="xiehe_minio_2024"
# ====================================================

# ==================== 颜色 ====================
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; PURPLE='\033[0;35m'; CYAN='\033[0;36m'; NC='\033[0m'

# ==================== 默认参数 ====================
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
GIT_BRANCH="main"
MANUAL_IP=""
SKIP_PULL=0
REBUILD=0
RESET_ENV=0
AUTO_YES=0
UPDATE_IP=0

# ==================== 解析参数 ====================
while [[ $# -gt 0 ]]; do
    case "$1" in
        --ip)        MANUAL_IP="$2"; shift 2 ;;
        --update-ip) UPDATE_IP=1; shift ;;
        --branch)    GIT_BRANCH="$2"; shift 2 ;;
        --skip-pull) SKIP_PULL=1; shift ;;
        --rebuild)   REBUILD=1; shift ;;
        --reset-env) RESET_ENV=1; shift ;;
        -y|--yes)    AUTO_YES=1; shift ;;
        -h|--help)
            sed -n '3,/^#####/p' "$0"
            exit 0 ;;
        *) echo -e "${RED}未知参数: $1${NC}"; exit 1 ;;
    esac
done

# ==================== 辅助函数 ====================
print_header()  { echo ""; echo -e "${CYAN}==============================${NC}"; echo -e "${CYAN}  $1${NC}"; echo -e "${CYAN}==============================${NC}"; echo ""; }
print_success() { echo -e "${GREEN}✅ $1${NC}"; }
print_error()   { echo -e "${RED}❌ $1${NC}"; }
print_warning() { echo -e "${YELLOW}⚠️  $1${NC}"; }
print_info()    { echo -e "${BLUE}ℹ️  $1${NC}"; }
print_step()    { echo -e "${PURPLE}➜ $1${NC}"; }

confirm() {
    if [ "$AUTO_YES" = "1" ]; then return 0; fi
    read -p "$1 (y/n) " -n 1 -r; echo
    [[ $REPLY =~ ^[Yy]$ ]]
}

generate_secret() {
    python3 -c "import secrets; print(secrets.token_hex(32))" 2>/dev/null \
        || openssl rand -hex 32 2>/dev/null \
        || cat /dev/urandom | LC_ALL=C tr -dc 'a-f0-9' | head -c 64
}

detect_lan_ip() {
    # 优先选非 127.x、非 docker0 的第一个 IPv4
    ip route get 8.8.8.8 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}' | head -1 \
        || hostname -I 2>/dev/null | awk '{print $1}' \
        || echo "127.0.0.1"
}

# ==================== 检测局域网 IP ====================
if [ -n "$MANUAL_IP" ]; then
    LAN_IP="$MANUAL_IP"
else
    LAN_IP="$(detect_lan_ip)"
fi

# ==================== 环境检查 ====================
check_environment() {
    print_header "环境检查"
    command -v docker &>/dev/null || { print_error "Docker 未安装"; exit 1; }
    print_success "Docker: $(docker --version)"
    docker compose version &>/dev/null || { print_error "Docker Compose 插件未安装"; exit 1; }
    print_success "Docker Compose: $(docker compose version --short)"
    command -v git &>/dev/null || { print_error "Git 未安装"; exit 1; }
    print_success "Git: $(git --version)"
    print_info "局域网 IP: ${CYAN}${LAN_IP}${NC}"
    print_info "可用磁盘: $(df -h "$PROJECT_DIR" | awk 'NR==2{print $4}')"
}

# ==================== 拉取代码 ====================
# 策略：强制对齐远端，不保留任何本地改动。
# 用 fetch + reset --hard 而不是 pull，避免 index 损坏或本地文件不一致导致卡死。
# 注意：untracked 文件（如模型权重 .pt）不会被删除。
pull_latest_code() {
    print_header "拉取最新代码"
    cd "$PROJECT_DIR"
    [ ! -d ".git" ] && { print_warning "非 Git 仓库，跳过拉取"; return; }

    print_step "fetch 远端..."
    git fetch origin

    print_step "切换到分支 $GIT_BRANCH..."
    git checkout "$GIT_BRANCH" 2>/dev/null || git checkout -b "$GIT_BRANCH" "origin/$GIT_BRANCH"

    print_step "强制对齐远端（丢弃所有本地改动）..."
    git reset --hard "origin/$GIT_BRANCH"

    print_success "代码已更新: $(git log -1 --pretty='%h - %s')"
}

# ==================== 生成 dotenv 文件 ====================
generate_dotenv_files() {
    print_header "生成配置文件"
    DOTENV_DIR="$PROJECT_DIR/dotenv"
    mkdir -p "$DOTENV_DIR"
    umask 077

    write_if_missing() {
        local file="$DOTENV_DIR/$1"
        if [ -f "$file" ] && [ "$RESET_ENV" = "0" ]; then
            print_info "已存在，跳过: dotenv/$1"
            return
        fi
        [ -f "$file" ] && print_warning "重置: dotenv/$1"
        cat > "$file"
        print_success "已生成: dotenv/$1"
    }

    ensure_env_value() {
        local file="$DOTENV_DIR/$1"
        local key="$2"
        local value="$3"
        if ! grep -q "^${key}=" "$file"; then
            printf '\n%s=%s\n' "$key" "$value" >> "$file"
            print_info "已补充: dotenv/$1 -> $key"
        fi
    }

    # --- 生成各类密钥 ---
    # MySQL 密码：优先使用固定密码，否则检测容器或生成随机密码
    if [ -n "$FIXED_MYSQL_PASSWORD" ]; then
        DB_PASSWORD="$FIXED_MYSQL_PASSWORD"
        MYSQL_ROOT_PASSWORD="$FIXED_MYSQL_PASSWORD"
        print_info "使用预设 MySQL 凭据"
    elif grep -Fxq medical_mysql < <(docker ps --format '{{.Names}}'); then
        OLD_DB_PASSWORD=$(docker exec medical_mysql printenv MYSQL_ROOT_PASSWORD 2>/dev/null || echo "")
        if [ -n "$OLD_DB_PASSWORD" ]; then
            DB_PASSWORD="$OLD_DB_PASSWORD"
            MYSQL_ROOT_PASSWORD="$OLD_DB_PASSWORD"
            print_info "检测到运行中的 MySQL 容器，保留现有密码（避免数据丢失）"
        else
            DB_PASSWORD="$(generate_secret | head -c 24)"
            MYSQL_ROOT_PASSWORD="${DB_PASSWORD}"
            print_warning "MySQL 容器运行中但无法读取密码，生成新密码"
        fi
    else
        DB_PASSWORD="$(generate_secret | head -c 24)"
        MYSQL_ROOT_PASSWORD="${DB_PASSWORD}"
        print_info "未检测到运行中的 MySQL 容器，生成新密码"
    fi

    # MinIO 密码：优先使用固定密码，否则检测容器或生成随机密码
    if [ -n "$FIXED_MINIO_PASSWORD" ]; then
        MINIO_USER="minioadmin"
        MINIO_PASSWORD="$FIXED_MINIO_PASSWORD"
        print_info "使用预设 MinIO 凭据"
    elif grep -Fxq medical_minio < <(docker ps --format '{{.Names}}'); then
        OLD_MINIO_USER=$(docker exec medical_minio printenv MINIO_ROOT_USER 2>/dev/null || echo "")
        OLD_MINIO_PASSWORD=$(docker exec medical_minio printenv MINIO_ROOT_PASSWORD 2>/dev/null || echo "")
        if [ -n "$OLD_MINIO_USER" ] && [ -n "$OLD_MINIO_PASSWORD" ]; then
            MINIO_USER="$OLD_MINIO_USER"
            MINIO_PASSWORD="$OLD_MINIO_PASSWORD"
            print_info "检测到运行中的 MinIO 容器，保留现有凭据"
        else
            MINIO_USER="minioadmin"
            MINIO_PASSWORD="$(generate_secret | head -c 20)"
            print_warning "MinIO 容器运行中但无法读取凭据，生成新凭据"
        fi
    else
        MINIO_USER="minioadmin"
        MINIO_PASSWORD="$(generate_secret | head -c 20)"
        print_info "未检测到运行中的 MinIO 容器，生成新凭据"
    fi

    # 已有配置在非重置部署时沿用，新环境生成独立应用凭据。
    JWT_SECRET="$(generate_secret)"
    local app_key app_secret
    app_key="xiehe-$(generate_secret | head -c 12)"
    app_secret="$(generate_secret | head -c 40)"

    # 已配置的外接模型沿用原地址。新环境默认用 Compose 服务名，显式空值关闭本地模型。
    local profiles="${COMPOSE_PROFILES-ai}"
    local ap_url="" lat_url=""
    if [[ ",$profiles," == *,ai,* ]]; then
        ap_url="http://ai-ap:8001/api/measurement"
        lat_url="http://ai-lat:8002/api/measurement"
    fi

    # --- .env.runtime ---
    write_if_missing ".env.runtime" <<EOF
COMPOSE_PROFILES=$profiles
ENVIRONMENT=production
DEBUG=false
DEBUG_SQL=false
PYTHONPATH=/app
MAX_UPLOAD_SIZE=104857600
LOG_LEVEL=INFO
LOG_FORMAT=json

# Go 模块代理（国内网络必须，proxy.golang.org 被拦截）
BUILD_GOPROXY=https://goproxy.cn,direct
BUILD_GOSUMDB=off

# Python pip 镜像（国内网络必须）
BUILD_PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
BUILD_PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn

# apt-get 镜像（加速 Debian/Ubuntu 系统依赖安装，用于 backend）
BUILD_APT_MIRROR=mirrors.tuna.tsinghua.edu.cn
# apk 镜像（加速 Alpine 系统依赖安装，用于 frontend/nginx）
BUILD_APK_MIRROR=mirrors.tuna.tsinghua.edu.cn

# 如需 HTTP 代理（科学上网）可在此配置：
# BUILD_HTTP_PROXY=http://${LAN_IP}:7890
# BUILD_HTTPS_PROXY=http://${LAN_IP}:7890
EOF

    # --- .env.ports ---
    write_if_missing ".env.ports" <<EOF
BACKEND_PORT_BIND=0.0.0.0:8080:8080
FRONTEND_PORT_BIND=0.0.0.0:3030:3000
MYSQL_PORT_BIND=127.0.0.1:3306:3306
REDIS_PORT_BIND=127.0.0.1:6380:6379
MINIO_API_PORT_BIND=0.0.0.0:9000:9000
MINIO_CONSOLE_PORT_BIND=127.0.0.1:9001:9001
RUSTFS_API_PORT_BIND=127.0.0.1:9100:9000
RUSTFS_CONSOLE_PORT_BIND=127.0.0.1:9101:9001
EOF

    # --- .env.database ---
    write_if_missing ".env.database" <<EOF
DB_HOST=mysql
DB_PORT=3306
DB_USER=root
DB_PASSWORD=${DB_PASSWORD}
DB_NAME=medical_imaging_system
MYSQL_ROOT_PASSWORD=${MYSQL_ROOT_PASSWORD}
MYSQL_DATABASE=medical_imaging_system
MYSQL_CHARACTER_SET_SERVER=utf8mb4
MYSQL_COLLATION_SERVER=utf8mb4_0900_ai_ci
DATABASE_URL=mysql+pymysql://root:${DB_PASSWORD}@mysql:3306/medical_imaging_system
TEST_DATABASE_URL=mysql+pymysql://root:${DB_PASSWORD}@mysql:3306/medical_imaging_system_test
EOF

    # --- .env.redis ---
    write_if_missing ".env.redis" <<EOF
REDIS_STATE_URL=redis://redis:6379/0
REDIS_TIMEOUT=5
REDIS_STATE_POOL_SIZE=20
EOF
    ensure_env_value ".env.redis" "REDIS_STATE_URL" "redis://redis:6379/0"

    # --- .env.minio ---
    write_if_missing ".env.minio" <<EOF
MINIO_ROOT_USER=${MINIO_USER}
MINIO_ROOT_PASSWORD=${MINIO_PASSWORD}
MINIO_REGION=us-east-1
MINIO_PUBLIC_ENDPOINT=http://${LAN_IP}:9000
EOF

    # --- .env.rustfs：并行验证实例，不复用 MinIO 凭据 ---
    write_if_missing ".env.rustfs" <<EOF
RUSTFS_ACCESS_KEY=xiehe-rustfs
RUSTFS_SECRET_KEY=$(generate_secret)
EOF

    # --- .env.kafka ---
    write_if_missing ".env.kafka" <<EOF
KAFKA_IMAGE_TAG=4.2.0
KAFKA_NODE_ID=1
KAFKA_NUM_PARTITIONS=4
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
AI_TASK_KAFKA_TOPIC=medical.image-ai.predict.v1
AI_TASK_KAFKA_GROUP_ID=medical-image-ai-worker-v1
AI_TASK_KAFKA_PARTITIONS=4
EOF

    # --- .env.storage ---
    write_if_missing ".env.storage" <<EOF
STORAGE_ACCESS_KEY=${app_key}
STORAGE_SECRET_KEY=${app_secret}
STORAGE_ENDPOINT=http://minio:9000
STORAGE_AI_ENDPOINT=http://frontend:3000
STORAGE_READ_TIMEOUT=30
IMAGE_FILE_BUCKET=medical-image-files
USER_AVATAR_BUCKET=medical-user-avatars
EOF
    # 已有部署只补缺失的应用凭据，避免重启时轮换账号导致已签发的链接失效。
    ensure_env_value ".env.storage" "STORAGE_ACCESS_KEY" "$app_key"
    ensure_env_value ".env.storage" "STORAGE_SECRET_KEY" "$app_secret"
    ensure_env_value ".env.storage" "STORAGE_ENDPOINT" "http://minio:9000"
    ensure_env_value ".env.storage" "STORAGE_AI_ENDPOINT" "http://frontend:3000"
    chmod 600 "$DOTENV_DIR/.env.storage"

    # --- .env.concurrency ---
    write_if_missing ".env.concurrency" <<EOF
AI_OBJECT_CONCURRENCY_LIMIT=50
BATCH_PRESIGN_CONCURRENCY_LIMIT=100
AI_WORKER_CONCURRENCY=2
BATCH_IMPORT_MAX_FILES=200
EOF

    # --- .env.backend ---
    write_if_missing ".env.backend" <<EOF
JWT_SECRET_KEY=${JWT_SECRET}
FORWARDED_ALLOW_IPS=*
BACKEND_CORS_ORIGINS=http://${LAN_IP}:3030,http://localhost:3030
AI_AP_MEASUREMENT_OBJECT_URL=$ap_url
AI_LAT_MEASUREMENT_OBJECT_URL=$lat_url
EOF

    write_if_missing ".env.frontend" <<EOF
NEXT_PUBLIC_API_URL=http://${LAN_IP}:8080
NEXT_PUBLIC_API_BASE_URL=http://${LAN_IP}:8080
NEXT_PUBLIC_API_VERSION=v1
# 同步数据模块：文件索引服务地址（运行在扫描机器上，IP 与本机不同时需手动修改）
NEXT_PUBLIC_SYNC_SERVICE_URL=http://${LAN_IP}:9000
EOF
}

# ==================== compose 封装 ====================
COMPOSE_WRAPPER="$PROJECT_DIR/scripts/compose.sh"

main_compose() {
    XIEHE_COMPOSE_USE_EXAMPLES=0 "$COMPOSE_WRAPPER" "$@"
}

# ==================== 构建镜像 ====================
build_docker_images() {
    print_header "构建 Docker 镜像"
    cd "$PROJECT_DIR"
    local build_args=()
    [ "$REBUILD" = "1" ] && build_args+=(--no-cache)

    # 启用 BuildKit 获得更好的缓存支持（npm/go module cache mount）
    # 不指定 --pull 时默认行为是 missing（本地有就用本地，没有才拉取）
    export DOCKER_BUILDKIT=1
    export COMPOSE_DOCKER_CLI_BUILD=1

    print_step "构建已启用的 Compose 服务..."
    main_compose build "${build_args[@]}" --build-arg BUILDKIT_INLINE_CACHE=1
}

start_services() {
    print_header "启动服务并等待健康检查"
    # 构建成功后只更新发生变化的容器，保留已有数据服务。
    if ! main_compose up -d --wait --wait-timeout 240; then
        main_compose ps -a
        print_error "启动失败，请检查对应服务日志"
        exit 1
    fi
    # 仅后端重建时容器地址可能变化，Nginx 需重新解析上游服务名。
    main_compose exec -T frontend nginx -s reload
    main_compose ps -a
}

# ==================== 更新局域网 IP ====================
update_ip_config() {
    print_header "更新局域网 IP 配置"
    DOTENV_DIR="$PROJECT_DIR/dotenv"

    if [ ! -f "$DOTENV_DIR/.env.frontend" ]; then
        print_error "dotenv/.env.frontend 不存在，请先完整部署: ./deploy_pc.sh"
        exit 1
    fi

    # 从前端配置读取旧 IP
    local old_ip
    old_ip=$(grep "NEXT_PUBLIC_API_URL" "$DOTENV_DIR/.env.frontend" 2>/dev/null \
        | grep -oE '[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+' | head -1)

    if [ -z "$old_ip" ]; then
        print_error "无法从 dotenv/.env.frontend 读取旧 IP"
        exit 1
    fi

    if [ "$old_ip" = "$LAN_IP" ]; then
        print_success "IP 未变化 (${LAN_IP})，无需更新"
        return 0
    fi

    print_info "旧 IP: ${YELLOW}${old_ip}${NC}  →  新 IP: ${CYAN}${LAN_IP}${NC}"
    confirm "确认更新 IP？" || { print_error "已取消"; exit 1; }

    # 替换各 dotenv 文件中的 IP（只改 IP，不动密码）
    for f in "$DOTENV_DIR/.env.frontend" "$DOTENV_DIR/.env.backend" "$DOTENV_DIR/.env.minio"; do
        [ -f "$f" ] && sed -i "s/${old_ip}/${LAN_IP}/g" "$f" \
            && print_success "已更新: $(basename "$f")"
    done
    sed -i "/^STORAGE_AI_ENDPOINT=/s/${old_ip}/${LAN_IP}/g" "$DOTENV_DIR/.env.storage"

    # 前端 IP 编译进了静态文件，必须重建
    print_step "重建前端镜像（IP 已编译进静态文件）..."
    main_compose build frontend || { print_error "前端重建失败"; exit 1; }

    print_step "重启后端、AI Worker 和前端..."
    main_compose up -d --wait --wait-timeout 240 --force-recreate backend ai-worker frontend || { print_error "服务重启失败"; exit 1; }
    print_success "IP 更新完成！"
    echo ""
    echo -e "  ${GREEN}前端：${NC} http://${LAN_IP}:3030"
    echo -e "  ${GREEN}后端：${NC} http://${LAN_IP}:8080"
    echo ""
    echo -e "${YELLOW}提示：如有手动启动的 AI 服务，请用新 IP 重新启动。${NC}"
}

# ==================== 部署摘要 ====================
print_summary() {
    print_header "🎉 部署完成"
    echo -e "${CYAN}访问地址：${NC}"
    echo -e "  ${GREEN}前端应用：${NC}    http://${LAN_IP}:3030"
    echo -e "  ${GREEN}后端 API：${NC}    http://${LAN_IP}:8080"
    echo -e "  ${GREEN}API 文档：${NC}    http://${LAN_IP}:8080/docs"
    echo -e "  ${GREEN}MinIO 控制台：${NC} http://localhost:9001   (仅本机访问)"
    echo ""
    echo -e "${CYAN}常用命令：${NC}"
    echo -e "  ${YELLOW}查看日志：${NC}   ./scripts/compose.sh logs -f"
    echo -e "  ${YELLOW}停止服务：${NC}   ./scripts/compose.sh down"
    echo -e "  ${YELLOW}重启服务：${NC}   ./scripts/compose.sh restart"
    echo -e "  ${YELLOW}查看状态：${NC}   ./scripts/compose.sh ps"
    echo ""
    echo -e "${CYAN}配置文件位于：${NC} ${PROJECT_DIR}/dotenv/"
    echo -e "${YELLOW}提示：首次生成的密码保存在 dotenv/ 目录，请妥善保管。${NC}"
    echo ""
    echo -e "  ${YELLOW}更新局域网 IP：${NC} ./deploy_pc.sh --update-ip"
}

# ==================== 主流程 ====================
main() {
    if [[ -t 1 ]]; then clear; fi
    echo -e "${CYAN}"
    echo "╔══════════════════════════════════════════════════════════╗"
    echo "║     XieHe Medical System - 单机局域网部署 (PC模式)        ║"
    echo "╚══════════════════════════════════════════════════════════╝"
    echo -e "${NC}"

    # --update-ip 模式：只更新 IP 和重建前端，不重部署
    if [ "$UPDATE_IP" = "1" ]; then
        echo -e "  模式:    ${YELLOW}仅更新局域网 IP${NC}"
        echo -e "  新 IP:   ${CYAN}${LAN_IP}${NC}"
        echo ""
        update_ip_config
        return 0
    fi

    echo -e "  局域网 IP:  ${CYAN}${LAN_IP}${NC}"
    echo -e "  Git 分支:   ${GIT_BRANCH}"
    echo -e "  强制重建:   $([ "$REBUILD" = "1" ] && echo "${YELLOW}是${NC}" || echo "否")"
    echo ""

    confirm "确认开始部署？" || { print_error "部署已取消"; exit 1; }

    check_environment
    [ "$SKIP_PULL" = "0" ] && pull_latest_code
    generate_dotenv_files
    # 首次编译 MinIO 需要下载 Go 模块，构建失败时保留正在运行的服务。
    build_docker_images
    start_services
    print_summary

    echo ""
    if [[ "$AUTO_YES" != "1" ]] && confirm "是否查看实时日志？"; then
        main_compose logs --tail=50 -f
    fi
}

trap 'print_error "部署中断，请检查错误信息"; exit 1' ERR

main "$@"
