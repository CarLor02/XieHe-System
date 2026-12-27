"""统一的本地备份、状态和隔离恢复入口。"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path

from botocore.exceptions import ClientError

from . import binlog, objects, snapshots
from .mysql import Position
from .vault import (
    DEFAULT_ENV,
    Failure,
    Vault,
    open_vault,
    read,
    require,
    save,
    settings,
    utc,
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in {
        "init": "初始化空备份目录",
        "check": "检查依赖及生产源",
        "run": "全量快照、日志、对象、配置和恢复验证",
        "archive": "轮转并归档日志",
        "copy": "只增量复制对象",
        "list": "列出成功快照",
    }.items():
        commands.add_parser(name, help=help_text)
    status_parser = commands.add_parser("status", help="本地健康检查")
    status_parser.add_argument(
        "--push", action="store_true", help="将检查结果发送给本机 Uptime Kuma"
    )
    verify = commands.add_parser("verify", help="隔离导入与校验")
    verify.add_argument("--id")
    verify.add_argument("--deep", action="store_true", help="额外解密全部对象")
    events = commands.add_parser("events", help="解密输出日志事件（敏感）")
    events.add_argument("file")
    restore = commands.add_parser("restore", help="保留新建的断网 MySQL 沙箱")
    restore.add_argument("--id")
    scope = restore.add_mutually_exclusive_group()
    scope.add_argument(
        "--database-only",
        action="store_true",
        help="仅抢救数据库，跳过对象验证并禁止上传",
    )
    scope.add_argument("--target-env", type=Path, help="显式恢复至独立 S3 端点的配置")
    mode = restore.add_mutually_exclusive_group()
    mode.add_argument("--at", help="带时区的 ISO 8601 时间，精度为秒")
    mode.add_argument("--stop", help="误操作事务的 binlog.序号:位置，须另选 --id")
    config = commands.add_parser("config", help="导出明文配置 tar 至新文件")
    config.add_argument("--id")
    config.add_argument("--output", required=True, type=Path)
    extract = commands.add_parser("extract", help="提取单个对象及元数据至新目录")
    extract.add_argument("--bucket", required=True)
    extract.add_argument("--key", required=True)
    extract.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def status(vault: Vault) -> None:
    entries = snapshots.snapshots(vault)
    require(entries, "尚无有效快照")
    first, latest = entries[0], entries[-1]
    archive = read(vault.root / "archive.json")
    copy = read(vault.root / "objects.json")
    through = datetime.fromtimestamp(archive["through"], UTC)
    print(f"可用空间 {vault.space() // 1024**2} MiB，联合快照 {len(entries)} 份")
    print(f"基线 {first.id}，最近全量 {latest.id}，过期缺失 {latest.expired_missing}")
    print(f"日志 {archive['last']}，截至 {through.isoformat()}")
    print(
        f"对象扫描开始 {copy['started']}，共 {copy['total']} 个，新增 {copy['added']}"
    )
    for name in binlog.interval(Position.parse(first.position).file, archive["last"]):
        binlog.validate(vault, name)
    for item in entries:
        snapshots.check_files(vault, item, deep=False)
    for job in vault.root.glob("job-*.json"):
        require(read(job)["ok"], f"{job.stem} 上次执行失败或中断")
    for name, when, hours in (
        ("全量", latest.dumped, 26),
        ("日志", through, 2),
        ("对象", datetime.fromisoformat(copy["started"]), 2),
    ):
        require(
            timedelta(0) <= utc() - when < timedelta(hours=hours),
            f"{name}过期或时钟异常",
        )
    print("本地检查通过，深度校验请使用 verify --deep")


def restore(vault: Vault, args: argparse.Namespace) -> None:
    at = datetime.fromisoformat(args.at) if args.at else None
    if at:
        require(
            at.tzinfo is not None and not at.microsecond, "--at 必须带时区且精确到秒"
        )
    stop = Position.parse(args.stop) if args.stop else None
    require(not stop or args.id, "按位置回放必须提供 --id")
    snapshots.recover(
        vault,
        snapshots.select(vault, args.id, at),
        keep=True,
        at=at,
        stop=stop,
        target=args.target_env,
        database_only=args.database_only,
    )


def execute(vault: Vault, args: argparse.Namespace) -> None:
    action = args.action
    if action == "init":
        print(f"备份目录已初始化 {vault.root}")
    elif action == "check":
        snapshots.check(vault)
    elif action == "list":
        for item in snapshots.snapshots(vault):
            print(
                item.id,
                item.position,
                item.revision,
                item.commit,
                item.references,
                item.expired_missing,
            )
    elif action == "status":
        status(vault)
    elif action == "restore":
        restore(vault, args)
    elif action == "events":
        binlog.inspect_log(vault, args.file)
    elif action == "config":
        snapshots.export_config(vault, snapshots.select(vault, args.id), args.output)
    elif action == "extract":
        folder = objects.location(vault, args.bucket, args.key)
        args.output.mkdir(mode=0o700)
        objects.extract(vault, folder, args.output)
    else:
        scheduled(vault, args)


def scheduled(vault: Vault, args: argparse.Namespace) -> None:
    action = args.action
    state = vault.root / f"job-{action}.json"
    save(state, {"ok": False, "started": utc().isoformat()})
    if action == "run":
        snapshots.run(vault)
    elif action == "archive":
        snapshots.archive(vault)
    elif action == "copy":
        snapshots.check_source(vault)
        objects.copy_objects(vault)
    elif action == "verify":
        snapshots.verify(vault, snapshots.select(vault, args.id), args.deep)
    save(state, {"ok": True, "finished": utc().isoformat()})


def run(args: argparse.Namespace) -> int:
    try:
        with open_vault(args.env_file, initialize=args.action == "init") as vault:
            execute(vault, args)
    except Failure as exc:
        print(f"失败 {exc}", file=sys.stderr)
    except ClientError as exc:
        print(
            f"S3 {exc.operation_name} 失败 {exc.response['Error'].get('Code')}",
            file=sys.stderr,
        )
    except subprocess.CalledProcessError as exc:
        print(f"{exc.cmd[0]} 退出码 {exc.returncode}", file=sys.stderr)
    except KeyError as exc:
        print(f"缺失配置或字段 {exc}", file=sys.stderr)
    except Exception as exc:
        # SDK、校验器和 OS 错误可能包含历史文件名或患者信息。
        print(
            f"{args.action} 失败 {type(exc).__name__}，请检查依赖、参数及备份文件",
            file=sys.stderr,
        )
    else:
        return 0
    return 1


def push_status(env: Path, healthy: bool) -> None:
    # 只按本机地址直连，不经过代理或跟随重定向。丢弃管理页示例中的 status、msg 等参数。
    match = re.fullmatch(
        r"http://(?:127\.0\.0\.1|localhost):([0-9]{1,5})(/api/push/[A-Za-z0-9_-]+)(?:\?.*)?",
        settings(env).get("KUMA_PUSH_URL", ""),
    )
    if not match or not 1 <= int(match[1]) <= 65535:
        raise Failure("请检查备份配置中的本机 KUMA_PUSH_URL")
    query = "status=up&msg=backup_ok" if healthy else "status=down&msg=backup_failed"
    connection = HTTPConnection("127.0.0.1", int(match[1]), timeout=5)
    try:
        connection.request("GET", f"{match[2]}?{query}")
        response = connection.getresponse()
        require(response.status == 200, f"Kuma 上报失败，HTTP {response.status}")
        result = json.loads(response.read(4096))
        require(
            isinstance(result, dict) and result.get("ok") is True, "Kuma 未确认上报"
        )
    finally:
        connection.close()


def main() -> int:
    os.umask(0o077)
    args = arguments()
    code = run(args)
    if args.action == "status" and args.push:
        # 释放备份锁后再发心跳。挂载、密钥或校验失败也要告警，送达不能掩盖检查失败。
        try:
            push_status(args.env_file, code == 0)
        except Failure as exc:
            print(exc, file=sys.stderr)
            return 1
        except Exception as exc:
            # 异常或响应正文可能包含 Push 令牌。
            print(f"Kuma 上报失败 {type(exc).__name__}", file=sys.stderr)
            return 1
        print("Kuma 已接收备份检查结果")
    return code


if __name__ == "__main__":
    sys.exit(main())
