#!/usr/bin/env bash
# 从最终部署目录执行，服务固定使用这里的代码和工具路径。
set -euo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
backup="$project_dir/scripts/backup/backup.sh"
units=/etc/systemd/system
render_only=false
if [[ $# == 2 && "$1" == --render ]]; then
  units="$2"
  render_only=true
  mkdir -p "$units"
elif [[ $# != 0 || $EUID != 0 ]]; then
  echo '以 root 执行 install.sh，或使用 install.sh --render 目录预览单元' >&2
  exit 1
fi

tool_path=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
for name in uv mysqlbinlog age age-keygen docker git zstd; do
  executable="$(type -P "$name")" || { echo "找不到 $name" >&2; exit 1; }
  tool_path="$(dirname "$executable"):$tool_path"
done
if [[ ! "$project_dir" =~ ^/[A-Za-z0-9_./-]+$ || ! "$tool_path" =~ ^/[A-Za-z0-9_./:-]+$ ]]; then
  echo '请使用不含空格和特殊字符的部署及工具路径' >&2
  exit 1
fi
if ! "$render_only"; then
  "$backup" check
  "$backup" status
fi

timers=()
write_job() {
  local name="xiehe-online-$1" calendar="$2" action="$3"
  local timeout=infinity
  local requirements="Requires=docker.service
RequiresMountsFor=/srv/xiehe-system/backups"
  if [[ "$1" == status ]]; then
    # 挂载失败也要上报。等待长备份持有的锁时，给下一轮检查留出时间。
    requirements=""
    timeout=50min
  else
    timers+=("$name.timer")
  fi
  cat > "$units/$name.service" <<EOF
[Unit]
Description=XieHe online backup ($1)
After=docker.service
$requirements

[Service]
Type=oneshot
WorkingDirectory=$project_dir
Environment=PATH=$tool_path
ExecStart=$backup $action
UMask=0077
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=6
TimeoutStartSec=$timeout
EOF
  cat > "$units/$name.timer" <<EOF
[Unit]
Description=Schedule XieHe online backup ($1)

[Timer]
OnCalendar=$calendar
Persistent=true
AccuracySec=1min

[Install]
WantedBy=timers.target
EOF
}

write_job full '*-*-* 02:00:00' run
write_job binlog '*-*-* *:10:00' archive
write_job objects '*-*-* *:20:00' copy
write_job verify 'Sun *-*-* 04:30:00' 'verify --deep'
# 只安装单元，配置并验证本机 Push 后由管理员单独启用。
write_job status '*-*-* *:40:00' 'status --push'
if ! "$render_only"; then
  systemctl daemon-reload
  systemctl enable --now "${timers[@]}"
  systemctl list-timers --all 'xiehe-online-*'
fi
