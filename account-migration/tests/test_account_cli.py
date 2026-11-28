"""Claude 账号迁移命令行只读计划与写入门禁测试。"""

import json
from pathlib import Path

import pytest

from claude_migration.account_cli import main
from claude_migration.exporter import export_backup, tree_hashes


# region｜CLI plan gates
# 1--------------------------------------------------｜'CLI plan gates'｜--------------------------------------------------  #
def test_plan_command_never_writes_target(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证 plan 命令只写备份 staging，不修改新账号目标。

    Args:
        tmp_path: pytest 提供的隔离临时目录。
        capsys: pytest 标准输出捕获 fixture。

    Returns:
        None。

    作用简述：锁定 dry-run 与实际 restore 的写入边界。
    具体逻辑：生成最小备份，记录目标哈希，执行 main(plan) 后再次比较。
    算法复杂度：时间 O(n)，空间 O(f)，n 为备份字节数，f 为目标文件数。
    应用场景：用户审核恢复计划和 diff。
    uuid: D3972F3C-923D-467F-8AC5-0130992F234A
    """
    backup, target_home, target_desktop = _minimal_migration_environment(tmp_path)
    before = tree_hashes(target_home)

    result = main(
        [
            "plan",
            "--backup",
            str(backup),
            "--target-home",
            str(target_home),
            "--target-desktop-root",
            str(target_desktop),
            "--path-map",
            "{}",
        ]
    )

    assert result == 0
    assert tree_hashes(target_home) == before
    output = json.loads(capsys.readouterr().out)
    assert Path(output["planPath"]).is_file()
    assert len(output["planSha256"]) == 64


def test_restore_command_rejects_wrong_plan_hash(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证 CLI restore 的错误确认哈希不能修改目标。

    Args:
        tmp_path: pytest 提供的隔离临时目录。
        capsys: pytest 标准输出捕获 fixture。

    Returns:
        None。

    作用简述：保证 shell 命令也不能绕过计划哈希门禁。
    具体逻辑：先生成 plan，清空捕获，再用全零哈希 restore 并比较目标哈希。
    算法复杂度：时间 O(n)，空间 O(f)，n 为计划字节数，f 为目标文件数。
    应用场景：`claude-account-migration restore`。
    uuid: 7D00D222-03A9-4C8D-8383-0FDC57201367
    """
    backup, target_home, target_desktop = _minimal_migration_environment(tmp_path)
    assert main(
        [
            "plan",
            "--backup",
            str(backup),
            "--target-home",
            str(target_home),
            "--target-desktop-root",
            str(target_desktop),
            "--path-map",
            "{}",
        ]
    ) == 0
    plan_output = json.loads(capsys.readouterr().out)
    before = tree_hashes(target_home)

    result = main(
        [
            "restore",
            "--plan",
            plan_output["planPath"],
            "--confirm-plan-sha256",
            "0" * 64,
        ]
    )

    assert result == 2
    assert tree_hashes(target_home) == before


def _minimal_migration_environment(tmp_path: Path) -> tuple[Path, Path, Path]:
    """创建 CLI 测试使用的最小导出包和新账号目标。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        `(backup, target_home, target_desktop_root)` 三元组。

    作用简述：复用真实 exporter，避免 CLI 测试伪造不完整 manifest。
    具体逻辑：创建安全 settings 和新账号当前配置，再执行 export_backup。
    算法复杂度：时间 O(n)，空间 O(n)，n 为最小备份字节数。
    应用场景：plan 只读和 restore 哈希门禁测试。
    uuid: 82737AE6-6C6D-422F-9422-E4E0448AB011
    """
    source_home = tmp_path / "source-home"
    source_claude = source_home / ".claude"
    source_claude.mkdir(parents=True)
    (source_claude / "settings.json").write_text(
        '{"theme":"source"}\n',
        encoding="utf-8",
    )
    source_desktop = source_home / "Library/Application Support/Claude"
    source_desktop.mkdir(parents=True)
    backup = export_backup(source_home, source_desktop, tmp_path / "exports")

    target_home = tmp_path / "target-home"
    target_claude = target_home / ".claude"
    target_claude.mkdir(parents=True)
    (target_claude / "settings.json").write_text(
        '{"theme":"target"}\n',
        encoding="utf-8",
    )
    target_desktop = target_home / "Library/Application Support/Claude"
    target_desktop.mkdir(parents=True)
    return backup, target_home, target_desktop


# endregion｜CLI plan gates
