"""Claude 迁移包只读盘点与安全导出测试。"""

import json
from pathlib import Path

import pytest

from claude_migration.exporter import export_backup, sha256_file
from claude_migration.models import MigrationManifest


# region｜Fixtures
# 1--------------------------------------------------｜'Fixtures'｜--------------------------------------------------  #
@pytest.fixture
def fake_home(tmp_path: Path) -> Path:
    """创建同时包含可迁移数据与运行状态的临时 Home。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        已构造 Claude Code 和 Claude Desktop 样本的 Home 路径。

    作用简述：为导出器提供接近真实目录布局的可重复输入。
    具体逻辑：创建配置、软链接、CLI JSONL、伴随目录、Desktop 元数据和应排除运行目录。
    算法复杂度：时间 O(n)，空间 O(n)，n 为固定样本文件字节数。
    应用场景：导出白名单、软链接和 manifest 完整性测试。
    uuid: 7A9799D0-785F-4550-A5BF-FA591AA27A0D
    """
    home = tmp_path / "home"
    claude = home / ".claude"
    project = claude / "projects/-tmp-project"
    session_id = "11111111-1111-4111-8111-111111111111"

    (claude / "skills").mkdir(parents=True)
    (claude / "skills/target").mkdir()
    (claude / "skills/target/SKILL.md").write_text("# Example\n", encoding="utf-8")
    (claude / "skills/example").symlink_to("target")
    (claude / "settings.json").write_text('{"statusLine":{"type":"command"}}', encoding="utf-8")
    (claude / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
    (claude / "statusline-command.sh").write_text("#!/bin/sh\nprintf ok\n", encoding="utf-8")

    project.mkdir(parents=True)
    (project / f"{session_id}.jsonl").write_text(
        json.dumps({"type": "user", "sessionId": session_id}) + "\n",
        encoding="utf-8",
    )
    (project / session_id / "tool-results").mkdir(parents=True)
    (project / session_id / "tool-results/result.txt").write_text("result", encoding="utf-8")
    (project / "memory").mkdir()
    (project / "memory/MEMORY.md").write_text("# Memory\n", encoding="utf-8")
    (claude / "file-history" / session_id).mkdir(parents=True)
    (claude / "file-history" / session_id / "snapshot.txt").write_text("before", encoding="utf-8")

    for runtime_dir in ("telemetry", "session-env", "jobs", "tasks", "security"):
        (claude / runtime_dir).mkdir()
        (claude / runtime_dir / "state.json").write_text("{}", encoding="utf-8")

    (claude / "plugins").mkdir()
    (claude / "plugins/installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    "example@official": [{"installPath": "/private/cache/example"}],
                },
            }
        ),
        encoding="utf-8",
    )
    (claude / "plugins/known_marketplaces.json").write_text(
        json.dumps({"official": {"installLocation": "/private/cache/market"}}),
        encoding="utf-8",
    )
    (claude / "plugins/cache").mkdir()
    (claude / "plugins/cache/payload.txt").write_text("do-not-copy", encoding="utf-8")

    (home / ".claude.json").write_text(
        json.dumps(
            {
                "machineID": "old-machine",
                "oauthAccount": {"accountUuid": "old-account"},
                "mcpServers": {
                    "codegraph": {"command": "codegraph", "args": ["serve", "--mcp"]}
                },
                "projects": {
                    "/tmp/project": {
                        "mcpServers": {"local": {"command": "local-mcp"}},
                        "hasTrustDialogAccepted": True,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    desktop = home / "Library/Application Support/Claude"
    desktop_session = desktop / "claude-code-sessions/old-account/old-org"
    desktop_session.mkdir(parents=True)
    (desktop_session / "local_22222222-2222-4222-8222-222222222222.json").write_text(
        json.dumps({"sessionId": "local_22222222-2222-4222-8222-222222222222", "cliSessionId": session_id}),
        encoding="utf-8",
    )
    (desktop_session / "account-state.json").write_text(
        json.dumps({"accountUuid": "old-account"}),
        encoding="utf-8",
    )
    (desktop / "config.json").write_text(
        json.dumps({"locale": "zh-CN", "userThemeMode": "dark", "oauth:tokenCache": "secret"}),
        encoding="utf-8",
    )
    (desktop / "window-state.json").write_text(
        json.dumps({"width": 1200, "height": 800, "isMaximized": False}),
        encoding="utf-8",
    )
    (desktop / "claude_desktop_config.json").write_text(
        json.dumps(
            {
                "preferences": {
                    "menuBarEnabled": True,
                    "sidebarMode": "expanded",
                    "bypassPermissionsOptInByAccount": {"old-account": True},
                }
            }
        ),
        encoding="utf-8",
    )
    (desktop / "Preferences").write_text(
        json.dumps({"spellcheck": {"dictionaries": ["en-US"]}, "electron": {"media": {"deviceId": "old"}}}),
        encoding="utf-8",
    )
    (desktop / "Cookies").write_text("do-not-copy", encoding="utf-8")

    return home


# endregion｜Fixtures
#
#
#
#
# region｜Backup layout
# 1--------------------------------------------------｜'Backup layout'｜--------------------------------------------------  #
def test_export_preserves_symlink_and_excludes_runtime_state(fake_home: Path) -> None:
    """验证导出包保留软链接且排除运行状态。

    Args:
        fake_home: 包含合成 Claude 数据的临时 Home。

    Returns:
        None。

    作用简述：锁定备份包命名、链接语义和黑名单排除。
    具体逻辑：执行 export，检查 backup 名称、skills 软链接、会话伴随文件和运行目录。
    算法复杂度：时间 O(n)，空间 O(n)，n 为导出文件总字节数。
    应用场景：账号清理前的安全导出回归测试。
    uuid: 89BBF5B6-28A7-4C32-96F1-AF83349CD0BF
    """
    desktop_root = fake_home / "Library/Application Support/Claude"
    backup = export_backup(fake_home, desktop_root, fake_home / "Desktop/Claude Backup")

    assert "backup" in backup.name
    assert (backup / "config/claude/skills/example").is_symlink()
    assert (backup / "cli-sessions/projects/-tmp-project/11111111-1111-4111-8111-111111111111/tool-results/result.txt").is_file()
    assert not (backup / "config/claude/telemetry").exists()
    assert not (backup / "config/claude/jobs").exists()
    assert not (backup / "config/claude/plugins/cache").exists()
    assert not (backup / "desktop-preferences/Cookies").exists()
    assert not (
        backup / "desktop-code-sessions/old-account/old-org/account-state.json"
    ).exists()


def test_manifest_hash_matches_every_exported_file(fake_home: Path) -> None:
    """验证 manifest 中每个哈希都能从导出文件重算。

    Args:
        fake_home: 包含合成 Claude 数据的临时 Home。

    Returns:
        None。

    作用简述：验证备份包在原子改名前已完成逐文件完整性校验。
    具体逻辑：解析 manifest，对普通文件与软链接重算 SHA-256 并逐项比较。
    算法复杂度：时间 O(n)，空间 O(c)，n 为导出总字节数，c 为哈希读取块大小。
    应用场景：备份包交付前和恢复计划生成前的完整性检查。
    uuid: E69867B0-AE87-4977-A84F-BAEC1BC85D14
    """
    backup = export_backup(
        fake_home,
        fake_home / "Library/Application Support/Claude",
        fake_home / "backup-output",
    )
    manifest = MigrationManifest.model_validate_json(
        (backup / "manifest.json").read_text(encoding="utf-8")
    )

    for record in manifest.files:
        assert record.sha256 == sha256_file(backup / record.relative_path)


def test_export_sanitizes_identity_and_desktop_preferences(fake_home: Path) -> None:
    """验证导出包不携带账号身份与 Desktop 凭证字段。

    Args:
        fake_home: 包含合成身份、MCP 和 Desktop 配置的临时 Home。

    Returns:
        None。

    作用简述：锁定 `~/.claude.json` 和 Desktop 偏好的字段级导出边界。
    具体逻辑：导出后检查只有 MCP 与允许的 UI 字段，且插件只保留 ID 清单。
    算法复杂度：时间 O(k)，空间 O(k)，k 为配置字段总数。
    应用场景：账号切换时的身份最小化与插件可重装清单导出。
    uuid: E5464371-8906-4EE2-9F59-72440DA1A6EE
    """
    backup = export_backup(
        fake_home,
        fake_home / "Library/Application Support/Claude",
        fake_home / "safe-output",
    )
    mcp = json.loads((backup / "config/mcp.json").read_text(encoding="utf-8"))
    desktop_config = json.loads(
        (backup / "desktop-preferences/config.json").read_text(encoding="utf-8")
    )
    desktop_preferences = json.loads(
        (backup / "desktop-preferences/claude_desktop_config.json").read_text(encoding="utf-8")
    )
    plugins = json.loads((backup / "config/plugins.json").read_text(encoding="utf-8"))

    assert set(mcp) == {"mcpServers", "projectMcpServers", "manualFields"}
    assert "machineID" not in json.dumps(mcp)
    assert "oauthAccount" not in json.dumps(mcp)
    assert desktop_config == {"locale": "zh-CN", "userThemeMode": "dark"}
    assert desktop_preferences == {
        "preferences": {"menuBarEnabled": True, "sidebarMode": "expanded"}
    }
    assert plugins == {
        "schemaVersion": 1,
        "installedPluginIds": ["example@official"],
        "marketplaceNames": ["official"],
    }


# endregion｜Backup layout
