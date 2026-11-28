"""Claude 恢复计划、原子写入、校验与回滚测试。"""

from dataclasses import dataclass
from pathlib import Path

import pytest

from claude_migration.exporter import export_backup, sha256_file, tree_hashes
from claude_migration.models import PlannedOperation, RestorePlan
from claude_migration.restorer import (
    MigrationBlocked,
    PlanHashMismatch,
    apply_restore,
    build_restore_plan,
    rollback_restore,
    validate_restore_plan,
    verify_restore,
)


# region｜Fixtures
# 1--------------------------------------------------｜'Fixtures'｜--------------------------------------------------  #
@dataclass(frozen=True)
class RestoreFixture:
    """聚合一次通用文件恢复所需的源、目标与计划路径。

    Attributes:
        root: pytest 临时根目录。
        backup_root: 模拟迁移包根目录。
        source: 已暂存的恢复源文件。
        target_home: 新账号 Home。
        target: 会被覆盖的 Claude 配置文件。
        desktop_root: 新账号 Claude Desktop 数据目录。

    作用简述：为计划门禁、恢复、验证和回滚测试提供稳定输入。
    具体逻辑：只保存 fixture 构造阶段创建的路径。
    算法复杂度：时间 O(1)，空间 O(1)，与固定字段数相关。
    应用场景：本模块所有恢复链路测试。
    uuid: 09861EBB-F6F2-4328-9DE8-2840657DD8A0
    """

    root: Path
    backup_root: Path
    source: Path
    target_home: Path
    target: Path
    desktop_root: Path

    def plan(
        self,
        *,
        blocked: list[str] | None = None,
        target: Path | None = None,
    ) -> RestorePlan:
        """构造一项可执行或指定阻断项的 RestorePlan。

        Args:
            blocked: 计划的显式阻断项。
            target: 覆盖默认配置文件的操作目标。

        Returns:
            使用真实源哈希的 RestorePlan。

        作用简述：减少测试对恢复计划模型的重复组装。
        具体逻辑：以 fixture 源文件创建单项 copy 操作并填入目标根目录。
        算法复杂度：时间 O(n)，空间 O(1)，n 为源文件字节数。
        应用场景：哈希门禁、恢复、验证和回滚测试。
        uuid: B7562F33-0E6E-4C6E-A8DE-146472B842D1
        """
        operation_target = target or self.target
        return RestorePlan(
            backup_root=self.backup_root,
            target_home=self.target_home,
            target_desktop_root=self.desktop_root,
            path_map={},
            sessions=[],
            operations=[
                PlannedOperation(
                    action="copy",
                    source=self.source,
                    target=operation_target,
                    expected_sha256=sha256_file(self.source),
                    reason="恢复测试配置",
                )
            ],
            blocked=blocked or [],
        )


@pytest.fixture
def restore_fixture(tmp_path: Path) -> RestoreFixture:
    """创建含旧目标和新暂存文件的隔离恢复环境。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        已写入恢复前后内容的 RestoreFixture。

    作用简述：提供可比较哈希且不会触碰真实 Claude 数据的文件树。
    具体逻辑：创建备份 staging、新账号 `.claude` 和空 Desktop 根目录。
    算法复杂度：时间 O(1)，空间 O(1)，与固定测试字节数相关。
    应用场景：本模块所有测试。
    uuid: 3F44F4C8-3043-456A-BDBB-B9EA90DD0DD6
    """
    backup_root = tmp_path / "backup"
    source = backup_root / "migration-staging/plan/settings.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"theme":"restored"}\n', encoding="utf-8")

    target_home = tmp_path / "target-home"
    target = target_home / ".claude/settings.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"theme":"current"}\n', encoding="utf-8")
    desktop_root = target_home / "Library/Application Support/Claude"
    desktop_root.mkdir(parents=True)
    return RestoreFixture(
        root=tmp_path,
        backup_root=backup_root,
        source=source,
        target_home=target_home,
        target=target,
        desktop_root=desktop_root,
    )


# endregion｜Fixtures
#
#
#
#
# region｜Plan gates
# 1--------------------------------------------------｜'Plan gates'｜--------------------------------------------------  #
def test_restore_refuses_changed_or_blocked_plan(
    restore_fixture: RestoreFixture,
) -> None:
    """验证 blocked 计划和错误确认哈希都不能写入。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：锁定用户审核计划与实际执行计划的一致性门禁。
    具体逻辑：分别执行 blocked 计划和错误哈希，检查异常与目标未变。
    算法复杂度：时间 O(n)，空间 O(n)，n 为计划序列化字节数。
    应用场景：`restore --confirm-plan-sha256`。
    uuid: 0A1B28B2-4B27-4C73-B0BF-C37938939DFF
    """
    original = restore_fixture.target.read_text(encoding="utf-8")
    blocked = restore_fixture.plan(blocked=["/config/settings.json:/oauth"])
    with pytest.raises(MigrationBlocked, match="blocked"):
        apply_restore(blocked, blocked.sha256())

    clean = restore_fixture.plan()
    with pytest.raises(PlanHashMismatch):
        apply_restore(clean, "0" * 64)
    assert restore_fixture.target.read_text(encoding="utf-8") == original


def test_validation_rejects_targets_outside_declared_roots(
    restore_fixture: RestoreFixture,
) -> None:
    """验证恢复操作目标不得越出 target Home 或 Desktop 根目录。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：防止被篡改的计划写入任意本地路径。
    具体逻辑：构造外部目标并检查 ValidationReport 返回错误。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：执行恢复计划前的路径边界验证。
    uuid: 294EA5D1-6F86-489A-A1CA-AC0323646D51
    """
    plan = restore_fixture.plan(target=restore_fixture.root / "outside.json")

    report = validate_restore_plan(plan)

    assert not report.ok
    assert any("目标路径越界" in error for error in report.errors)


def test_validation_rejects_create_when_target_already_exists(
    restore_fixture: RestoreFixture,
) -> None:
    """验证 create 操作永不覆盖已存在目标。

    Args:
        restore_fixture: 已含现有配置目标的隔离恢复环境。

    Returns:
        None。

    作用简述：落实 create 与 copy 的不同语义并消除目标覆盖风险。
    具体逻辑：把现有目标声明为 create，检查计划验证在 apply 前失败。
    算法复杂度：时间 O(n)，空间 O(1)，n 为源文件字节数。
    应用场景：Desktop 新会话索引与首次创建配置的原子写入门禁。
    uuid: 38DF291E-7E1A-45DD-91C1-5D99F3CA20EF
    """
    plan = restore_fixture.plan()
    plan.operations[0].action = "create"

    report = validate_restore_plan(plan)

    assert not report.ok
    assert any("创建目标已存在" in error for error in report.errors)


def test_desktop_write_requires_closed_app(
    restore_fixture: RestoreFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Desktop 运行时只阻止实际写入，不影响计划模型。

    Args:
        restore_fixture: 隔离恢复环境。
        monkeypatch: pytest 运行时替换工具。

    Returns:
        None。

    作用简述：避免 Claude Desktop 与迁移器并发覆盖会话元数据。
    具体逻辑：把运行检测固定为 True，并执行目标位于 Desktop 根的计划。
    算法复杂度：时间 O(n)，空间 O(n)，n 为计划字节数。
    应用场景：Desktop Code 会话与偏好实际恢复。
    uuid: E07619BB-FBCE-4EF0-8D72-730097846515
    """
    desktop_target = restore_fixture.desktop_root / "config.json"
    plan = restore_fixture.plan(target=desktop_target)
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: True,
    )

    with pytest.raises(MigrationBlocked, match="Claude Desktop"):
        apply_restore(plan, plan.sha256())


# endregion｜Plan gates
#
#
#
#
# region｜Plan building
# 1--------------------------------------------------｜'Plan building'｜--------------------------------------------------  #
def test_build_plan_stages_config_and_keeps_cli_session_out_of_desktop(
    tmp_path: Path,
) -> None:
    """验证真实导出包能生成配置合并和纯 CLI 会话恢复计划。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        None。

    作用简述：覆盖 export 到 plan 的边界并检查新账号身份保留。
    具体逻辑：构造旧 Home、导出、创建新 Home，生成 plan 后检查 staging 与界面归属。
    算法复杂度：时间 O(n)，空间 O(n)，n 为合成备份与暂存总字节数。
    应用场景：CLI 命令 plan 和端到端迁移的上游验证。
    uuid: C0F65762-2F5D-4FD0-8062-8FA80E665B58
    """
    old_home = tmp_path / "old-home"
    old_claude = old_home / ".claude"
    project = old_claude / "projects/-tmp-project"
    project.mkdir(parents=True)
    session_id = "11111111-1111-4111-8111-111111111111"
    (old_claude / "settings.json").write_text(
        '{"maxTokens":4096,"theme":"old"}\n',
        encoding="utf-8",
    )
    (project / f"{session_id}.jsonl").write_text(
        '{"type":"user","sessionId":"11111111-1111-4111-8111-111111111111"}\n',
        encoding="utf-8",
    )
    (project / session_id / "tool-results").mkdir(parents=True)
    (project / session_id / "tool-results/result.txt").write_text(
        "result",
        encoding="utf-8",
    )
    (old_home / ".claude.json").write_text(
        '{"mcpServers":{"restored":{"command":"restored"}}}\n',
        encoding="utf-8",
    )
    old_desktop = old_home / "Library/Application Support/Claude"
    old_desktop.mkdir(parents=True)
    backup = export_backup(old_home, old_desktop, tmp_path / "exports")

    new_home = tmp_path / "new-home"
    new_home.mkdir()
    (new_home / ".claude.json").write_text(
        '{"machineID":"new-machine","oauthAccount":{"accountUuid":"new-account"},"mcpServers":{"current":{"command":"current"}}}\n',
        encoding="utf-8",
    )
    new_desktop = new_home / "Library/Application Support/Claude"
    new_desktop.mkdir(parents=True)

    plan = build_restore_plan(backup, new_home, new_desktop, {})

    assert plan.blocked == []
    assert len(plan.sessions) == 1
    assert plan.sessions[0].kind.value == "cli"
    assert not any("claude-code-sessions" in operation.target.parts for operation in plan.operations)
    assert any(operation.target == new_home / ".claude/settings.json" for operation in plan.operations)
    mcp_operation = next(
        operation
        for operation in plan.operations
        if operation.target == new_home / ".claude.json"
    )
    assert mcp_operation.source is not None
    staged_mcp = mcp_operation.source.read_text(encoding="utf-8")
    assert "new-machine" not in staged_mcp
    assert "new-account" not in staged_mcp
    assert "restored" in staged_mcp
    assert (plan.sessions[0].staging_jsonl).is_file()
    plan_root = plan.sessions[0].staging_jsonl.parents[3]
    assert (plan_root / "restore-plan.json").is_file()
    assert (plan_root / "restore-plan.sha256").read_text(encoding="utf-8").strip() == (
        plan.sha256()
    )
    assert validate_restore_plan(plan).ok
    receipt = apply_restore(plan, plan.sha256())
    merged_mcp = (new_home / ".claude.json").read_text(encoding="utf-8")
    assert "new-machine" in merged_mcp
    assert "new-account" in merged_mcp
    assert "restored" in merged_mcp
    assert verify_restore(receipt).ok
    rollback_restore(receipt, receipt.sha256())


def test_build_plan_blocks_payload_missing_from_manifest(tmp_path: Path) -> None:
    """验证备份包中未被 manifest 记录的注入文件会阻止恢复。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        None。

    作用简述：防止攻击者在导出后向配置白名单目录追加未校验文件。
    具体逻辑：导出最小备份，注入额外设置文件，再生成计划检查 blocked。
    算法复杂度：时间 O(n)，空间 O(f)，n 为备份总字节数，f 为文件数。
    应用场景：恢复计划生成前的迁移包完整性门禁。
    uuid: 3E02703B-484B-4A25-89DE-A073245F24A8
    """
    old_home = tmp_path / "old-home"
    old_claude = old_home / ".claude"
    old_claude.mkdir(parents=True)
    (old_claude / "settings.json").write_text("{}\n", encoding="utf-8")
    old_desktop = old_home / "Library/Application Support/Claude"
    old_desktop.mkdir(parents=True)
    backup = export_backup(old_home, old_desktop, tmp_path / "exports")
    (backup / "config/claude/injected.json").write_text(
        '{"oauth":"old"}\n',
        encoding="utf-8",
    )
    new_home = tmp_path / "new-home"
    new_home.mkdir()
    new_desktop = new_home / "Library/Application Support/Claude"
    new_desktop.mkdir(parents=True)

    plan = build_restore_plan(backup, new_home, new_desktop, {})

    assert any("manifest 未记录文件" in item for item in plan.blocked)
    assert not validate_restore_plan(plan).ok


def test_build_plan_targets_current_desktop_account_directory(tmp_path: Path) -> None:
    """验证旧 Desktop Code 会话只计划写入新账号 account/org 目录。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        None。

    作用简述：防止恢复时重建或继续使用旧账号 UUID/组织 UUID 目录。
    具体逻辑：导出一条 Desktop 会话，在新目录生成 plan 并检查目标和元数据新主键。
    算法复杂度：时间 O(n)，空间 O(n)，n 为合成备份与 staging 总字节数。
    应用场景：Desktop Code 侧边栏历史迁移。
    uuid: 9252416D-C4EB-4A67-81CF-87D86E47B989
    """
    old_home = tmp_path / "old-home"
    project = old_home / ".claude/projects/-tmp-project"
    project.mkdir(parents=True)
    cli_id = "11111111-1111-4111-8111-111111111111"
    (project / f"{cli_id}.jsonl").write_text(
        f'{{"type":"user","sessionId":"{cli_id}"}}\n',
        encoding="utf-8",
    )
    old_desktop = old_home / "Library/Application Support/Claude"
    old_account_dir = old_desktop / "claude-code-sessions/old-account/old-org"
    old_account_dir.mkdir(parents=True)
    old_local_id = "local_33333333-3333-4333-8333-333333333333"
    (old_account_dir / f"{old_local_id}.json").write_text(
        (
            "{"
            f'"sessionId":"{old_local_id}",'
            f'"cliSessionId":"{cli_id}",'
            '"title":"history","remoteMcpServersConfig":[{"name":"old"}],'
            '"bridgeSessionIds":[]}'
        ),
        encoding="utf-8",
    )
    backup = export_backup(old_home, old_desktop, tmp_path / "exports")

    new_home = tmp_path / "new-home"
    new_home.mkdir()
    new_desktop = new_home / "Library/Application Support/Claude"
    new_account_dir = new_desktop / "claude-code-sessions/new-account/new-org"
    new_account_dir.mkdir(parents=True)

    plan = build_restore_plan(backup, new_home, new_desktop, {})

    assert plan.blocked == []
    assert len(plan.sessions) == 1
    assert plan.sessions[0].kind.value == "desktop"
    metadata_operation = next(
        operation
        for operation in plan.operations
        if operation.target.name.startswith("local_")
        and operation.target.suffix == ".json"
    )
    assert metadata_operation.target.parent == new_account_dir
    assert "old-account" not in str(metadata_operation.target)
    assert metadata_operation.source is not None
    transformed = metadata_operation.source.read_text(encoding="utf-8")
    assert plan.sessions[0].new_cli_id in transformed
    assert plan.sessions[0].new_desktop_id in transformed
    assert '"remoteMcpServersConfig": []' in transformed
    assert validate_restore_plan(plan).ok


def test_desktop_merge_patch_does_not_persist_new_account_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Desktop plan 补丁不落盘新 Token，执行时仍保留该 Token。

    Args:
        tmp_path: pytest 提供的隔离临时目录。
        monkeypatch: pytest 运行时替换工具。

    Returns:
        None。

    作用简述：防止旧迁移包 staging 同时保存新旧账号关联数据。
    具体逻辑：导出旧 UI 偏好，为带新 Token 的目标生成 plan，检查补丁并执行/回滚。
    算法复杂度：时间 O(n)，空间 O(n)，n 为偏好、计划和回滚文件总字节数。
    应用场景：Desktop D01-D04 字段级恢复。
    uuid: 2B99F03D-7CA3-446F-987B-F11DB6FDB25C
    """
    old_home = tmp_path / "old-home"
    old_desktop = old_home / "Library/Application Support/Claude"
    old_desktop.mkdir(parents=True)
    (old_desktop / "config.json").write_text(
        '{"locale":"zh-CN","userThemeMode":"dark"}\n',
        encoding="utf-8",
    )
    backup = export_backup(old_home, old_desktop, tmp_path / "exports")

    new_home = tmp_path / "new-home"
    new_home.mkdir()
    new_desktop = new_home / "Library/Application Support/Claude"
    new_desktop.mkdir(parents=True)
    target_config = new_desktop / "config.json"
    target_config.write_text(
        '{"locale":"en-US","oauthToken":"new-account-token"}\n',
        encoding="utf-8",
    )
    plan = build_restore_plan(backup, new_home, new_desktop, {})
    operation = next(
        item for item in plan.operations if item.target == target_config
    )

    assert operation.action == "merge"
    assert operation.source is not None
    patch_text = operation.source.read_text(encoding="utf-8")
    assert "new-account-token" not in patch_text
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )
    receipt = apply_restore(plan, plan.sha256())
    restored = target_config.read_text(encoding="utf-8")
    assert "new-account-token" in restored
    assert "zh-CN" in restored
    assert "dark" in restored
    rollback_restore(receipt, receipt.sha256())
    assert target_config.read_text(encoding="utf-8") == (
        '{"locale":"en-US","oauthToken":"new-account-token"}\n'
    )


# endregion｜Plan building
#
#
#
#
# region｜Restore and rollback
# 1--------------------------------------------------｜'Restore and rollback'｜--------------------------------------------------  #
def test_restore_verify_and_rollback_restore_target_hashes(
    restore_fixture: RestoreFixture,
) -> None:
    """验证恢复、校验和确认回滚形成完整闭环。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：证明目标可写入新内容并精确恢复到原始哈希。
    具体逻辑：记录 Home 哈希，apply、verify，再以回执哈希 rollback 后比较。
    算法复杂度：时间 O(n)，空间 O(n)，n 为目标与备份总字节数。
    应用场景：账号配置与会话批量恢复后的验收和撤销。
    uuid: 5872332D-4DE9-4872-823D-3F46288D1DF5
    """
    before = tree_hashes(restore_fixture.target_home)
    plan = restore_fixture.plan()

    receipt = apply_restore(plan, plan.sha256())

    assert restore_fixture.target.read_text(encoding="utf-8") == (
        '{"theme":"restored"}\n'
    )
    assert verify_restore(receipt).ok
    rollback_restore(receipt, receipt.sha256())
    assert tree_hashes(restore_fixture.target_home) == before


def test_rollback_removes_target_that_did_not_exist_before(
    restore_fixture: RestoreFixture,
) -> None:
    """验证回滚会移除恢复前不存在的新文件。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：使 create/copy 操作的回滚不仅覆盖旧文件，也恢复缺失状态。
    具体逻辑：对不存在目标执行恢复，再确认回滚后路径消失。
    算法复杂度：时间 O(n)，空间 O(n)，n 为源文件字节数。
    应用场景：首次恢复 CLAUDE.md、技能或历史会话。
    uuid: 23840236-C2B7-47C9-AB6B-E13F64387DA9
    """
    target = restore_fixture.target_home / ".claude/new-file.json"
    plan = restore_fixture.plan(target=target)
    receipt = apply_restore(plan, plan.sha256())

    assert target.is_file()
    rollback_restore(receipt, receipt.sha256())
    assert not target.exists()


def test_restore_and_rollback_preserve_symlink_node_semantics(
    restore_fixture: RestoreFixture,
) -> None:
    """验证指向根目录外的软链接按节点恢复且可安全回滚。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：避免路径边界检查跟随最终链接后错误阻止合法节点回滚。
    具体逻辑：以外部绝对目标创建源链接，恢复到 Home 内，再回滚为缺失状态。
    算法复杂度：时间 O(p)，空间 O(p)，p 为链接目标文本长度。
    应用场景：`~/.claude/skills` 等用户配置中的软链接迁移。
    uuid: 566598DC-CFC7-4618-B2DF-F470C0887CC4
    """
    symlink_source = restore_fixture.backup_root / "migration-staging/plan/link"
    symlink_source.symlink_to("/opt/shared-skill")
    target = restore_fixture.target_home / ".claude/skills/shared"
    plan = RestorePlan(
        backup_root=restore_fixture.backup_root,
        target_home=restore_fixture.target_home,
        target_desktop_root=restore_fixture.desktop_root,
        path_map={},
        sessions=[],
        operations=[
            PlannedOperation(
                action="create",
                source=symlink_source,
                target=target,
                expected_sha256=sha256_file(symlink_source),
                reason="恢复技能软链接",
            )
        ],
        blocked=[],
    )

    receipt = apply_restore(plan, plan.sha256())

    assert target.is_symlink()
    assert target.readlink() == Path("/opt/shared-skill")
    rollback_restore(receipt, receipt.sha256())
    assert not target.exists() and not target.is_symlink()


def test_rollback_refuses_modified_post_restore_target(
    restore_fixture: RestoreFixture,
) -> None:
    """验证恢复后又被修改的目标不会被静默回滚覆盖。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：保护恢复后产生的新用户变更。
    具体逻辑：apply 后修改目标，rollback 应因 after 哈希不匹配而停止。
    算法复杂度：时间 O(n)，空间 O(1)，n 为目标文件字节数。
    应用场景：用户延迟执行 rollback 时的冲突检测。
    uuid: E40ACBF6-0F9D-4EA0-B1D8-D621366E6239
    """
    plan = restore_fixture.plan()
    receipt = apply_restore(plan, plan.sha256())
    restore_fixture.target.write_text("new user change\n", encoding="utf-8")

    with pytest.raises(MigrationBlocked, match="恢复后又被修改"):
        rollback_restore(receipt, receipt.sha256())


def test_rollback_rejects_unsafe_backup_root_even_with_matching_receipt_hash(
    restore_fixture: RestoreFixture,
) -> None:
    """验证重新签名的恶意回执也不能扩大删除或覆盖范围。

    Args:
        restore_fixture: 隔离恢复环境。

    Returns:
        None。

    作用简述：保护回滚的 `rmtree` 与目标恢复不受任意路径注入。
    具体逻辑：apply 后篡改 target_backup_root，按新内容算哈希仍应被结构门禁拒绝。
    算法复杂度：时间 O(p)，空间 O(p)，p 为回执路径分段数。
    应用场景：从磁盘加载 rollback receipt 时的破坏性操作保护。
    uuid: F2DA92DF-2D57-4C79-8A69-70C51E629104
    """
    plan = restore_fixture.plan()
    receipt = apply_restore(plan, plan.sha256())
    unsafe = receipt.model_copy(
        update={"target_backup_root": restore_fixture.root / "unsafe"}
    )

    with pytest.raises(MigrationBlocked, match="安全目录结构"):
        rollback_restore(unsafe, unsafe.sha256())


# endregion｜Restore and rollback
