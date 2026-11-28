"""Claude 账号迁移 audit/export/plan/restore/verify/rollback 命令行入口。"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from claude_migration.exporter import audit_source, export_backup
from claude_migration.models import RestorePlan, RestoreReceipt
from claude_migration.restorer import (
    MigrationBlocked,
    PlanHashMismatch,
    apply_restore,
    build_restore_plan,
    rollback_restore,
    verify_restore,
)


# region｜Public CLI entry point
# 1--------------------------------------------------｜'Public CLI entry point'｜--------------------------------------------------  #
def main(argv: Sequence[str] | None = None) -> int:
    """解析并执行 Claude 账号迁移命令。

    Args:
        argv: 不含程序名的参数序列；None 时读取 `sys.argv[1:]`。

    Returns:
        成功为 0，blocked、哈希不匹配或数据错误为 2。

    作用简述：为第三子技能提供稳定的六模式本地执行接口。
    具体逻辑：argparse 解析后分派处理器，预期安全异常转换为不含秘密值的 stderr JSON。
    算法复杂度：时间 O(n)，空间 O(n)，n 由具体子命令处理的数据量决定。
    应用场景：`claude-account-migration` console script 和自动化测试。
    uuid: 6B1480BC-07CD-4711-9D6A-1A072257FB36
    """
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    try:
        return _dispatch(arguments)
    except (MigrationBlocked, PlanHashMismatch, OSError, ValueError) as error:
        _print_json(
            {
                "error": type(error).__name__,
                "message": str(error),
            },
            stream=sys.stderr,
        )
        return 2


def _build_parser() -> argparse.ArgumentParser:
    """构建含六个固定子命令的 argparse 解析器。

    Args:
        None。

    Returns:
        已配置所有路径和确认哈希参数的 ArgumentParser。

    作用简述：集中定义公开 CLI 契约和帮助文本。
    具体逻辑：创建 required subparsers，并为每个命令添加计划规定的参数。
    算法复杂度：时间 O(1)，空间 O(1)，子命令和参数数量固定。
    应用场景：`main` 参数解析和 `--help` 输出。
    uuid: 041A7BCC-6DC0-4DC5-B1D3-FB0AAC6C1D06
    """
    parser = argparse.ArgumentParser(
        prog="claude-account-migration",
        description="安全导出、计划、恢复、验证和回滚 Claude 本地数据。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    audit = subparsers.add_parser("audit", help="只读盘点迁移源数据")
    _add_source_arguments(audit)

    export = subparsers.add_parser("export", help="生成带 manifest 的安全备份")
    _add_source_arguments(export)
    export.add_argument("--output-parent", type=Path, required=True)

    plan = subparsers.add_parser("plan", help="在备份 staging 中生成恢复计划")
    plan.add_argument("--backup", type=Path, required=True)
    plan.add_argument("--target-home", type=Path, required=True)
    plan.add_argument("--target-desktop-root", type=Path, required=True)
    plan.add_argument("--path-map", default="{}", help="旧路径到新路径的 JSON 对象")

    restore = subparsers.add_parser("restore", help="确认计划哈希后执行恢复")
    restore.add_argument("--plan", type=Path, required=True)
    restore.add_argument("--confirm-plan-sha256", required=True)

    verify = subparsers.add_parser("verify", help="按回执校验恢复结果")
    verify.add_argument("--receipt", type=Path, required=True)

    rollback = subparsers.add_parser("rollback", help="确认回执哈希后撤销恢复")
    rollback.add_argument("--receipt", type=Path, required=True)
    rollback.add_argument("--confirm-receipt-sha256", required=True)
    return parser


def _add_source_arguments(parser: argparse.ArgumentParser) -> None:
    """向 audit/export 解析器添加共用源路径参数。

    Args:
        parser: 待修改的子命令解析器。

    Returns:
        None。

    作用简述：保证 audit 与 export 使用完全相同的源目录语义。
    具体逻辑：添加必填 Path 类型的 source-home 和 desktop-root 参数。
    算法复杂度：时间 O(1)，空间 O(1)，参数数量固定。
    应用场景：`_build_parser` 创建两个源数据子命令。
    uuid: F4FD5A4E-7191-43D2-BAF6-F5709B2A5C5B
    """
    parser.add_argument("--source-home", type=Path, required=True)
    parser.add_argument("--desktop-root", type=Path, required=True)


# endregion｜Public CLI entry point
#
#
#
#
# region｜Command dispatch
# 1--------------------------------------------------｜'Command dispatch'｜--------------------------------------------------  #
def _dispatch(arguments: argparse.Namespace) -> int:
    """把已解析参数分派给对应子命令处理器。

    Args:
        arguments: argparse 生成的 Namespace。

    Returns:
        子命令处理器的退出码。

    Raises:
        ValueError: command 不属于固定六种模式时抛出。

    作用简述：保持 main 的异常边界简洁，并使各模式可单独测试。
    具体逻辑：按 command 字符串从固定映射取处理器并调用。
    算法复杂度：时间 O(1)，空间 O(1)，命令数量固定。
    应用场景：`main` 完成 argparse 后。
    uuid: 77EF54CE-A3EA-4031-9DE3-4C818344C7DA
    """
    handlers = {
        "audit": _handle_audit,
        "export": _handle_export,
        "plan": _handle_plan,
        "restore": _handle_restore,
        "verify": _handle_verify,
        "rollback": _handle_rollback,
    }
    handler = handlers.get(arguments.command)
    if handler is None:
        raise ValueError(f"未知命令：{arguments.command}")
    return handler(arguments)


def _handle_audit(arguments: argparse.Namespace) -> int:
    """执行只读源数据审计并输出结构化报告。

    Args:
        arguments: 含 source_home 与 desktop_root 的参数。

    Returns:
        无 blocked 为 0，否则为 2。

    作用简述：在导出前展示包含、排除、告警和阻止项。
    具体逻辑：调用 audit_source，并以 JSON 模式输出 Pydantic 报告。
    算法复杂度：时间 O(f)，空间 O(f)，f 为策略检查路径数。
    应用场景：账号退出后的第一步只读盘点。
    uuid: 948BFE00-BC8E-423A-A0F0-736FB5B6C6F4
    """
    report = audit_source(arguments.source_home, arguments.desktop_root)
    _print_json(report.model_dump(mode="json"))
    return 0 if not report.blocked else 2


def _handle_export(arguments: argparse.Namespace) -> int:
    """执行安全导出并只输出最终备份路径。

    Args:
        arguments: 含源目录和 output_parent 的参数。

    Returns:
        导出成功为 0。

    作用简述：向技能返回不含配置值的备份定位信息。
    具体逻辑：调用 export_backup，输出 backupPath JSON。
    算法复杂度：时间 O(n)，空间 O(f)，n 为导出总字节数，f 为文件数。
    应用场景：账号清理前生成迁移包。
    uuid: C99F3F2A-2510-4001-B23A-E1E9B7662242
    """
    backup = export_backup(
        arguments.source_home,
        arguments.desktop_root,
        arguments.output_parent,
    )
    _print_json({"backupPath": str(backup)})
    return 0


def _handle_plan(arguments: argparse.Namespace) -> int:
    """生成恢复计划并输出路径、哈希和阻止项数量。

    Args:
        arguments: 含备份、目标目录和 path-map JSON 的参数。

    Returns:
        无 blocked 为 0，否则为 2。

    作用简述：提供不修改新账号目标的可审核计划入口。
    具体逻辑：解析路径映射，调用 build_restore_plan，再定位同哈希 plan 文件。
    算法复杂度：时间 O(n)，空间 O(f)，n 为备份/暂存字节数，f 为文件数。
    应用场景：新账号登录后的 dry-run 阶段。
    uuid: 87F23B21-FD45-4A8F-B739-A3BFA8345A60
    """
    path_map = _parse_path_map(arguments.path_map)
    plan = build_restore_plan(
        arguments.backup,
        arguments.target_home,
        arguments.target_desktop_root,
        path_map,
    )
    plan_path = _find_plan_path(plan.backup_root, plan.sha256())
    _print_json(
        {
            "planPath": str(plan_path),
            "diffPath": str(plan_path.parent / "reports/diff.md"),
            "planSha256": plan.sha256(),
            "operationCount": len(plan.operations),
            "sessionCount": len(plan.sessions),
            "blockedCount": len(plan.blocked),
        }
    )
    return 0 if not plan.blocked else 2


def _handle_restore(arguments: argparse.Namespace) -> int:
    """加载计划、确认哈希、执行恢复并持久化回执。

    Args:
        arguments: 含 plan 路径和确认 SHA-256 的参数。

    Returns:
        恢复成功为 0。

    作用简述：让 verify/rollback 获得目标侧私有回执文件。
    具体逻辑：解析 plan、执行恢复并写回执；回执持久化失败时立即按内存回执自动回滚。
    算法复杂度：时间 O(n)，空间 O(f)，n 为恢复总字节数，f 为操作数。
    应用场景：用户审核 diff 并关闭 Desktop 后的实际恢复。
    uuid: B05D9A67-EA2A-4A98-B762-87BECC7A048F
    """
    plan = RestorePlan.model_validate_json(
        arguments.plan.read_text(encoding="utf-8")
    )
    receipt = apply_restore(plan, arguments.confirm_plan_sha256)
    receipt_path = receipt.target_backup_root / "restore-receipt.json"
    try:
        receipt_path.write_text(receipt.model_dump_json(indent=2), encoding="utf-8")
        os.chmod(receipt_path, 0o600)
    except OSError:
        rollback_restore(receipt, receipt.sha256())
        raise
    _print_json(
        {
            "receiptPath": str(receipt_path),
            "receiptSha256": receipt.sha256(),
            "operationCount": len(receipt.operations),
        }
    )
    return 0


def _handle_verify(arguments: argparse.Namespace) -> int:
    """加载回执并输出机器校验结果。

    Args:
        arguments: 含 receipt 路径的参数。

    Returns:
        校验通过为 0，否则为 2。

    作用简述：在 CLI `/resume` 与 Desktop UI 验收前确认文件级不变式。
    具体逻辑：Pydantic 解析回执，调用 verify_restore 并输出报告 JSON。
    算法复杂度：时间 O(n)，空间 O(f)，n 为恢复目标字节数，f 为操作数。
    应用场景：restore 后和决定是否 rollback 前。
    uuid: D488885E-BA65-468E-AFA8-CE43AA462F8A
    """
    receipt = _load_receipt(arguments.receipt)
    report = verify_restore(receipt)
    _print_json(report.model_dump(mode="json"))
    return 0 if report.ok else 2


def _handle_rollback(arguments: argparse.Namespace) -> int:
    """加载回执并在确认哈希后撤销恢复。

    Args:
        arguments: 含 receipt 路径和确认 SHA-256 的参数。

    Returns:
        回滚成功为 0。

    作用简述：恢复新账号迁移前状态并清理本次私有目标备份。
    具体逻辑：先在内存加载回执，再调用 rollback_restore；回执文件随备份目录一并删除。
    算法复杂度：时间 O(n)，空间 O(f)，n 为回滚文件字节数，f 为操作数。
    应用场景：机器或 UI 验收失败后的撤销。
    uuid: 44D3ED98-6A4C-4E81-833A-6C1EF1FC9914
    """
    receipt = _load_receipt(arguments.receipt)
    rollback_restore(receipt, arguments.confirm_receipt_sha256)
    _print_json({"rolledBack": True})
    return 0


# endregion｜Command dispatch
#
#
#
#
# region｜CLI helpers
# 1--------------------------------------------------｜'CLI helpers'｜--------------------------------------------------  #
def _parse_path_map(raw: str) -> dict[str, str]:
    """解析并验证 path-map JSON 对象。

    Args:
        raw: 命令行传入的 JSON 字符串。

    Returns:
        字符串键和值组成的路径映射。

    Raises:
        ValueError: JSON 不是对象或任一键值不是字符串时抛出。

    作用简述：防止路径变换器接收隐式类型或复杂结构。
    具体逻辑：json.loads 后检查 dict，并验证所有键值均为 str。
    算法复杂度：时间 O(p)，空间 O(p)，p 为映射条目数。
    应用场景：plan 子命令参数校验。
    uuid: 0A0D50D4-8ED0-4F7E-8187-EF17DF4B1F1C
    """
    value = json.loads(raw)
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(item, str)
        for key, item in value.items()
    ):
        raise ValueError("--path-map 必须是字符串到字符串的 JSON 对象")
    return value


def _find_plan_path(backup_root: Path, plan_sha256: str) -> Path:
    """按稳定哈希定位刚生成的 restore-plan.json。

    Args:
        backup_root: 当前迁移包根目录。
        plan_sha256: RestorePlan 稳定哈希。

    Returns:
        唯一匹配哈希文件同目录下的 restore-plan.json。

    Raises:
        ValueError: 没有或存在多个匹配计划时抛出。

    作用简述：避免从会话数量或目录修改时间猜测 plan ID。
    具体逻辑：扫描一级 staging 哈希文件，内容精确匹配后要求唯一。
    算法复杂度：时间 O(p)，空间 O(p)，p 为历史 plan 数量。
    应用场景：plan 命令返回可供 restore 使用的本地路径。
    uuid: 5CD551B9-76C5-49E7-A080-1C0B19D08E46
    """
    matches = [
        path.parent / "restore-plan.json"
        for path in (backup_root / "migration-staging").glob(
            "*/restore-plan.sha256"
        )
        if path.read_text(encoding="utf-8").strip() == plan_sha256
    ]
    if len(matches) != 1:
        raise ValueError("无法唯一定位恢复计划文件")
    return matches[0]


def _load_receipt(path: Path) -> RestoreReceipt:
    """从私有目标备份目录加载并验证恢复回执。

    Args:
        path: restore 命令返回的 receipt 文件路径。

    Returns:
        Pydantic 验证通过的 RestoreReceipt。

    作用简述：统一 verify 和 rollback 的回执输入。
    具体逻辑：UTF-8 读取后调用 `RestoreReceipt.model_validate_json`。
    算法复杂度：时间 O(n)，空间 O(n)，n 为回执 JSON 字节数。
    应用场景：verify 与 rollback 子命令。
    uuid: A0409405-6609-4F87-936A-9FADBC18E90F
    """
    return RestoreReceipt.model_validate_json(path.read_text(encoding="utf-8"))


def _print_json(
    value: Any,
    *,
    stream: TextIO | None = None,
) -> None:
    """以稳定中文友好格式输出一份 JSON。

    Args:
        value: JSON 可序列化值。
        stream: 目标文本流；None 时在调用时读取当前 stdout。

    Returns:
        None。

    作用简述：保证 CLI 输出可供技能和测试可靠解析。
    具体逻辑：ensure_ascii=False、键排序、两空格缩进后调用 print。
    算法复杂度：时间 O(n log n)，空间 O(n)，n 为输出 JSON 节点数。
    应用场景：所有子命令成功结果和 main 捕获的安全错误。
    uuid: F1EF60D4-5638-44FB-BFC9-74040AA01813
    """
    print(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True),
        file=stream or sys.stdout,
    )


# endregion｜CLI helpers
