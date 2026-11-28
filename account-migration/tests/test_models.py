"""Claude 迁移数据契约的单元测试。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from claude_migration.models import FileRecord, MigrationManifest, RestorePlan


# region｜Schema validation
# 1--------------------------------------------------｜'Schema validation'｜--------------------------------------------------  #
def test_manifest_rejects_unknown_schema_version() -> None:
    """验证 manifest 拒绝未支持的 schema 版本。

    Args:
        None。

    Returns:
        None。

    作用简述：锁定迁移包的 fail-closed 版本策略。
    具体逻辑：用 schema 99 构造 manifest，断言 Pydantic 报错指向 schema_version。
    算法复杂度：时间 O(1)，空间 O(1)，与固定测试字段数相关。
    应用场景：防止新版或未知备份结构被旧迁移器误处理。
    uuid: D057AF7A-88C6-4691-B4B6-28D2AEECA6E7
    """
    with pytest.raises(ValidationError, match="schema_version"):
        MigrationManifest.model_validate(
            {
                "schema_version": 99,
                "created_at": "2026-08-07T00:00:00Z",
                "source_home": "/Users/source",
                "files": [],
                "warnings": [],
            }
        )


# endregion｜Schema validation
#
#
#
#
# region｜File record integrity
# 1--------------------------------------------------｜'File record integrity'｜--------------------------------------------------  #
@pytest.mark.parametrize(
    "relative_path",
    [Path("/tmp/escape"), Path("../escape"), Path("safe/../escape")],
)
def test_file_record_rejects_paths_outside_backup_root(relative_path: Path) -> None:
    """验证备份文件记录拒绝绝对路径和父目录跳转。

    Args:
        relative_path: 可能逃出备份包根目录的测试路径。

    Returns:
        None。

    作用简述：锁定 FileRecord 的路径边界，防止恢复时越界读取。
    具体逻辑：分别传入绝对路径和含 `..` 的相对路径，断言模型验证失败。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：不可信或被篡改的 manifest 进入 plan 前的结构校验。
    uuid: CA39547E-B0F1-4ED1-9F85-2AE05794922E
    """
    with pytest.raises(ValidationError, match="relative_path"):
        FileRecord(
            relative_path=relative_path,
            kind="file",
            size=0,
            sha256="0" * 64,
            mode=0o600,
        )


def test_file_record_rejects_invalid_hash_and_link_state() -> None:
    """验证文件哈希格式与软链接目标状态一致。

    Args:
        None。

    Returns:
        None。

    作用简述：避免 manifest 包含无法校验的哈希或不完整软链接记录。
    具体逻辑：依次构造非 SHA-256 文本、缺失目标的软链接和含目标的普通文件。
    算法复杂度：时间 O(1)，空间 O(1)，与固定测试数据量相关。
    应用场景：备份导出后完整性验证与恢复前的 fail-closed 检查。
    uuid: DACA752B-B01B-490F-A30C-4502FB1C7226
    """
    with pytest.raises(ValidationError, match="sha256"):
        FileRecord(
            relative_path=Path("config/settings.json"),
            kind="file",
            size=0,
            sha256="not-a-sha256",
            mode=0o600,
        )

    with pytest.raises(ValidationError, match="link_target"):
        FileRecord(
            relative_path=Path("config/skills/example"),
            kind="symlink",
            size=0,
            sha256="0" * 64,
            mode=0o700,
        )

    with pytest.raises(ValidationError, match="link_target"):
        FileRecord(
            relative_path=Path("config/settings.json"),
            kind="file",
            size=0,
            sha256="0" * 64,
            mode=0o600,
            link_target="../settings.json",
        )


# endregion｜File record integrity
#
#
#
#
# region｜Stable plan hash
# 1--------------------------------------------------｜'Stable plan hash'｜--------------------------------------------------  #
def test_restore_plan_hash_is_stable(tmp_path: Path) -> None:
    """验证同一恢复计划重复计算得到相同哈希。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        None。

    作用简述：锁定 restore 写入门禁依赖的稳定 SHA-256。
    具体逻辑：构造空操作计划，连续计算两次并比较结果。
    算法复杂度：时间 O(n)，空间 O(n)，n 为序列化计划的字节数。
    应用场景：防止用户审核后的计划在 restore 前被替换。
    uuid: 6CF1A5A2-2890-433D-982D-4B5783B46C98
    """
    plan = RestorePlan.model_validate(
        {
            "schema_version": 1,
            "backup_root": str(tmp_path / "Claude Backup"),
            "target_home": str(tmp_path / "target"),
            "target_desktop_root": str(tmp_path / "Claude"),
            "path_map": {},
            "sessions": [],
            "operations": [],
            "blocked": [],
        }
    )

    assert plan.sha256() == plan.sha256()


# endregion｜Stable plan hash
