"""验证 cleanup-audit 清理前必须生成可供账号迁移使用的备份包。"""

from pathlib import Path


SKILL_ROOT = Path(__file__).parents[1]


# region｜Cleanup backup contract
# 1--------------------------------------------------｜'Cleanup backup contract'｜--------------------------------------------------  #
def test_cleanup_runs_account_migration_audit_and_export_before_delete() -> None:
    """验证清理流程从独立账户迁移项目执行 audit 与 export。

    Args:
        None。

    Returns:
        None。

    作用简述：锁定删除前唯一受支持的迁移备份入口。
    具体逻辑：读取技能 SOP，检查项目目录、两个命令、备份父目录和失败停止条件。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 SKILL.md 字节数。
    应用场景：cleanup-audit 技能发布前的静态契约门禁。
    uuid: 5E535459-3BC7-40B5-BB11-4371C2979BA0
    """
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

    required_fragments = (
        'account_migration_dir="$HOME/.skills-manager/skills/agent/claude-utils/account-migration"',
        'cd "$account_migration_dir"',
        "claude-account-migration audit",
        "claude-account-migration export",
        '--output-parent "$HOME/Desktop/Claude Backup"',
        "任一 audit、export 或 manifest 校验失败都停止删除",
    )
    assert all(fragment in skill for fragment in required_fragments)


def test_cleanup_does_not_fall_back_to_raw_directory_copy() -> None:
    """验证迁移导出失败后不能降级为不可恢复契约的 raw copy。

    Args:
        None。

    Returns:
        None。

    作用简述：避免旧复制命令绕过 manifest 和迁移矩阵。
    具体逻辑：拒绝旧 fallback 文案和直接复制整个 ~/.claude 的命令。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 SKILL.md 字节数。
    应用场景：清理动作的不可逆数据保护门禁。
    uuid: 82119A16-FDD5-4202-802F-BE6BE4A8CE01
    """
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

    assert "只有第三技能不可用时，才回退" not in skill
    assert 'backup_dir "$HOME/.claude"' not in skill


def test_cleanup_readme_lists_all_migratable_backup_categories() -> None:
    """验证备份说明覆盖通用账号迁移方案的全部类别。

    Args:
        None。

    Returns:
        None。

    作用简述：让执行者明确迁移包不是只有插件或聊天记录。
    具体逻辑：检查 README 存在并列出配置、MCP、插件、两类会话和 Desktop 偏好。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 README.md 字节数。
    应用场景：cleanup-audit 备份范围的文档契约测试。
    uuid: 15717D29-8794-4955-9059-B8E57AB916D0
    """
    readme_path = SKILL_ROOT / "README.md"
    assert readme_path.is_file()
    readme = readme_path.read_text(encoding="utf-8")

    required_categories = (
        "settings.json",
        "CLAUDE.md",
        "MCP",
        "插件",
        "纯 CLI 会话",
        "Desktop Code 会话",
        "D01–D04",
    )
    assert all(category in readme for category in required_categories)


# endregion｜Cleanup backup contract
