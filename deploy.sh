#!/bin/bash

################################################################################
# XieHe Medical System - 一键部署脚本
# 
# 功能: 
#   1. 拉取最新代码
#   2. 构建前后端Docker镜像
#   3. 启动所有服务
#   4. 健康检查
#
# 使用方法:
#   chmod +x deploy.sh
#   ./deploy.sh
#
# 作者: XieHe Medical System
# 创建时间: 2025-12-15
################################################################################

set -e  # 遇到错误立即退出

# ==================== 颜色定义 ====================
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# ==================== 配置参数 ====================
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
GIT_BRANCH="main"
COMPOSE_WRAPPER="${PROJECT_DIR}/scripts/compose.sh"
# 部署前的明文配置副本与加密在线备份分开，避免占用首次初始化所需的空目录。
BACKUP_DIR="${PROJECT_DIR}/.deployment-backups/deploy_$(date +%Y%m%d_%H%M%S)"

compose() {
    "$COMPOSE_WRAPPER" "$@"
}

# ==================== 辅助函数 ====================
print_header() {
    echo ""
    echo -e "${CYAN}========================================${NC}"
    echo -e "${CYAN}  $1${NC}"
    echo -e "${CYAN}========================================${NC}"
    echo ""
}

print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

print_info() {
    echo -e "${BLUE}ℹ️  $1${NC}"
}

print_step() {
    echo -e "${PURPLE}➜ $1${NC}"
}

# ==================== 环境检查 ====================
check_environment() {
    print_header "环境检查"
    
    # 检查Docker
    if ! command -v docker &> /dev/null; then
        print_error "Docker未安装，请先安装Docker"
        exit 1
    fi
    print_success "Docker已安装: $(docker --version)"
    
    # 检查Docker Compose
    if ! docker compose version &> /dev/null; then
        print_error "Docker Compose未安装"
        exit 1
    fi
    print_success "Docker Compose已安装"

    if [ ! -x "$COMPOSE_WRAPPER" ]; then
        print_error "Compose封装脚本不可执行: $COMPOSE_WRAPPER"
        exit 1
    fi
    print_success "Compose封装脚本可用"
    
    # 检查Git
    if ! command -v git &> /dev/null; then
        print_error "Git未安装"
        exit 1
    fi
    print_success "Git已安装: $(git --version)"
    
    # 检查磁盘空间
    available_space=$(df -h "$PROJECT_DIR" | awk 'NR==2 {print $4}')
    print_info "可用磁盘空间: $available_space"
}

# ==================== 备份当前部署 ====================
backup_current_deployment() {
    print_header "备份当前部署"
    
    if [ -d "$PROJECT_DIR/.git" ]; then
        print_step "创建备份目录: $BACKUP_DIR"
        (umask 077 && mkdir -p "$BACKUP_DIR")
        
        # 备份环境文件
        mkdir -p "$BACKUP_DIR/dotenv"
        found_env=false
        for env_file in "$PROJECT_DIR"/dotenv/.env.*; do
            if [ ! -f "$env_file" ] || [[ "$env_file" == *.example ]]; then
                continue
            fi
            cp "$env_file" "$BACKUP_DIR/dotenv/$(basename "$env_file").backup"
            found_env=true
        done
        if [ "$found_env" = true ]; then
            print_success "已备份 dotenv 环境文件"
        else
            print_warning "未找到本地 dotenv 环境文件"
        fi
        
        if [ -f "$PROJECT_DIR/frontend/.env.local" ]; then
            cp "$PROJECT_DIR/frontend/.env.local" "$BACKUP_DIR/.env.local.backup"
            print_success "已备份 frontend/.env.local 文件"
        fi
        
        # 记录当前Git提交
        cd "$PROJECT_DIR"
        git rev-parse HEAD > "$BACKUP_DIR/git_commit.txt"
        print_success "已记录当前Git提交"
    else
        print_warning "未检测到Git仓库，跳过备份"
    fi
}

# ==================== 拉取最新代码 ====================
pull_latest_code() {
    print_header "拉取最新代码"
    
    cd "$PROJECT_DIR"
    
    # 检查是否有未提交的更改
    if [ -d ".git" ]; then
        if ! git diff-index --quiet HEAD --; then
            print_warning "检测到未提交的更改"
            read -p "是否要暂存这些更改并继续? (y/n) " -n 1 -r
            echo
            if [[ $REPLY =~ ^[Yy]$ ]]; then
                git stash save "Auto-stash before deploy $(date +%Y%m%d_%H%M%S)"
                print_success "已暂存本地更改"
            else
                print_error "部署已取消"
                exit 1
            fi
        fi
        
        # 拉取最新代码
        print_step "从远程仓库拉取最新代码..."
        git fetch origin
        git checkout "$GIT_BRANCH"
        git pull origin "$GIT_BRANCH"
        print_success "代码已更新到最新版本"
        
        # 显示最新提交信息
        print_info "最新提交信息:"
        git log -1 --pretty=format:"%h - %an, %ar : %s" | sed 's/^/  /'
        echo ""
    else
        print_warning "未检测到Git仓库，跳过代码拉取"
    fi
}

# ==================== 显示日志 ====================
show_logs() {
    print_header "服务日志"
    
    cd "$PROJECT_DIR"
    
    print_info "显示最近的服务日志（按Ctrl+C退出）..."
    echo ""
    sleep 2
    compose logs --tail=50 -f
}

# ==================== 部署摘要 ====================
print_summary() {
    print_header "部署完成"
    
    echo -e "${GREEN}🎉 部署成功！${NC}"
    echo ""
    echo -e "${CYAN}常用命令:${NC}"
    echo -e "  ${YELLOW}查看日志:${NC}   ./scripts/compose.sh logs -f"
    echo -e "  ${YELLOW}停止服务:${NC}   ./scripts/compose.sh down"
    echo -e "  ${YELLOW}重启服务:${NC}   ./scripts/compose.sh restart"
    echo -e "  ${YELLOW}查看状态:${NC}   ./scripts/compose.sh ps"
    echo ""
    
    if [ -d "$BACKUP_DIR" ]; then
        echo -e "${CYAN}备份目录:${NC} $BACKUP_DIR"
        echo ""
    fi
}

# ==================== 主流程 ====================
main() {
    
    echo -e "${CYAN}"
    echo "╔════════════════════════════════════════════════════════════╗"
    echo "║                                                            ║"
    echo "║          XieHe Medical System - 一键部署脚本               ║"
    echo "║                                                            ║"
    echo "║          协和医疗影像诊断系统 v1.0                         ║"
    echo "║                                                            ║"
    echo "╚════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
    echo ""
    
    # 确认部署
    read -p "确认开始部署? (y/n) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_error "部署已取消"
        exit 1
    fi
    
    # 执行部署流程
    check_environment
    backup_current_deployment
    pull_latest_code
    "$PROJECT_DIR/scripts/docker_start_all.sh"
    print_summary
    
    # 询问是否查看日志
    echo ""
    read -p "是否查看实时日志? (y/n) " -n 1 -r || return 0
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        show_logs
    fi
}

# ==================== 错误处理 ====================
trap 'print_error "部署过程中发生错误，请检查日志"; exit 1' ERR

# ==================== 执行主流程 ====================
main "$@"
