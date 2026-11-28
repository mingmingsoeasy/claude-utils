"""Claude 账号迁移 export→plan→restore→verify→rollback 端到端测试。"""

import json
from pathlib import Path

import pytest

from claude_migration.account_cli import main
from claude_migration.exporter import tree_hashes


# region｜End-to-end migration
# 1--------------------------------------------------｜'End-to-end migration'｜--------------------------------------------------  #
def test_full_cycle_restores_original_interfaces_then_rolls_back(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证配置、纯 CLI、Desktop Code 的完整恢复与回滚。

    Args:
        tmp_path: pytest 提供的隔离临时目录。
        capsys: pytest 标准输出捕获 fixture。
        monkeypatch: pytest 运行时替换工具。

    Returns:
        None。

    作用简述：从用户视角证明两类会话保持原界面，配置保留新账号身份且可撤销。
    具体逻辑：依次调用六个 CLI 模式中的 export/plan/restore/verify/rollback 并检查文件树。
    算法复杂度：时间 O(n)，空间 O(n)，n 为完整合成迁移数据总字节数。
    应用场景：第三子技能发布前的主路径验收。
    uuid: 46D776C6-4A80-4E9A-A4A2-80D400B13105
    """
    source_home, source_desktop, target_home, target_desktop = (
        _full_migration_environment(tmp_path)
    )
    initial_target_hashes = tree_hashes(target_home)

    assert main(
        [
            "export",
            "--source-home",
            str(source_home),
            "--desktop-root",
            str(source_desktop),
            "--output-parent",
            str(tmp_path / "exports"),
        ]
    ) == 0
    backup = Path(json.loads(capsys.readouterr().out)["backupPath"])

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
    assert tree_hashes(target_home) == initial_target_hashes

    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )
    assert main(
        [
            "restore",
            "--plan",
            plan_output["planPath"],
            "--confirm-plan-sha256",
            plan_output["planSha256"],
        ]
    ) == 0
    restore_output = json.loads(capsys.readouterr().out)
    receipt_path = Path(restore_output["receiptPath"])

    restored_settings = (target_home / ".claude/settings.json").read_text(
        encoding="utf-8"
    )
    restored_claude_json = (target_home / ".claude.json").read_text(
        encoding="utf-8"
    )
    restored_desktop_config = (target_desktop / "config.json").read_text(
        encoding="utf-8"
    )
    restored_jsonl = sorted((target_home / ".claude/projects/-tmp-project").glob("*.jsonl"))
    restored_desktop_metadata = sorted(
        (target_desktop / "claude-code-sessions/new-account/new-org").glob(
            "local_*.json"
        )
    )
    assert '"theme":"source"' in restored_settings
    assert "new-machine" in restored_claude_json
    assert "new-account" in restored_claude_json
    assert "restored-mcp" in restored_claude_json
    assert "new-desktop-token" in restored_desktop_config
    assert "zh-CN" in restored_desktop_config
    assert len(restored_jsonl) == 2
    assert len(restored_desktop_metadata) == 1

    assert main(["verify", "--receipt", str(receipt_path)]) == 0
    verify_output = json.loads(capsys.readouterr().out)
    assert verify_output["ok"] is True

    assert main(
        [
            "rollback",
            "--receipt",
            str(receipt_path),
            "--confirm-receipt-sha256",
            restore_output["receiptSha256"],
        ]
    ) == 0
    capsys.readouterr()
    assert tree_hashes(target_home) == initial_target_hashes


def _full_migration_environment(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path]:
    """创建同时含纯 CLI 与 Desktop Code 会话的现实迁移环境。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        源 Home、源 Desktop、目标 Home、目标 Desktop 四元组。

    作用简述：让 E2E 覆盖配置、MCP、Desktop 偏好和两种历史界面。
    具体逻辑：创建两个 CLI JSONL，仅为其中一个创建旧 Desktop local 元数据，并准备新账号目录。
    算法复杂度：时间 O(n)，空间 O(n)，n 为固定合成数据字节数。
    应用场景：第三子技能完整迁移闭环测试。
    uuid: 33D9E5E3-C9BF-49CD-9F10-D1C7B1AC1BE1
    """
    source_home = tmp_path / "source-home"
    source_claude = source_home / ".claude"
    project = source_claude / "projects/-tmp-project"
    project.mkdir(parents=True)
    (source_claude / "settings.json").write_text(
        '{"theme":"source"}\n',
        encoding="utf-8",
    )
    pure_cli_id = "11111111-1111-4111-8111-111111111111"
    desktop_cli_id = "22222222-2222-4222-8222-222222222222"
    for session_id, title in (
        (pure_cli_id, "pure-cli"),
        (desktop_cli_id, "desktop-code"),
    ):
        (project / f"{session_id}.jsonl").write_text(
            json.dumps(
                {
                    "type": "user",
                    "sessionId": session_id,
                    "message": {"role": "user", "content": title},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (project / session_id / "tool-results").mkdir(parents=True)
        (project / session_id / "tool-results/result.txt").write_text(
            title,
            encoding="utf-8",
        )
    (source_home / ".claude.json").write_text(
        '{"mcpServers":{"restored-mcp":{"command":"restored"}}}\n',
        encoding="utf-8",
    )

    source_desktop = source_home / "Library/Application Support/Claude"
    old_account_dir = source_desktop / "claude-code-sessions/old-account/old-org"
    old_account_dir.mkdir(parents=True)
    old_local_id = "local_33333333-3333-4333-8333-333333333333"
    (old_account_dir / f"{old_local_id}.json").write_text(
        json.dumps(
            {
                "sessionId": old_local_id,
                "cliSessionId": desktop_cli_id,
                "title": "desktop-code",
                "remoteMcpServersConfig": [],
                "bridgeSessionIds": [],
            }
        ),
        encoding="utf-8",
    )
    (source_desktop / "config.json").write_text(
        '{"locale":"zh-CN","userThemeMode":"dark"}\n',
        encoding="utf-8",
    )

    target_home = tmp_path / "target-home"
    target_claude = target_home / ".claude"
    target_claude.mkdir(parents=True)
    (target_claude / "settings.json").write_text(
        '{"theme":"target"}\n',
        encoding="utf-8",
    )
    (target_home / ".claude.json").write_text(
        (
            '{"machineID":"new-machine",'
            '"oauthAccount":{"accountUuid":"new-account"},'
            '"mcpServers":{"current":{"command":"current"}}}\n'
        ),
        encoding="utf-8",
    )
    target_desktop = target_home / "Library/Application Support/Claude"
    new_account_dir = target_desktop / "claude-code-sessions/new-account/new-org"
    new_account_dir.mkdir(parents=True)
    (target_desktop / "config.json").write_text(
        '{"locale":"en-US","oauthToken":"new-desktop-token"}\n',
        encoding="utf-8",
    )
    return source_home, source_desktop, target_home, target_desktop


# endregion｜End-to-end migration
