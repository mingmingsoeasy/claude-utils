"""验证 CLI → Desktop 命令行的完整离线链路。"""

import json
from pathlib import Path

import pytest

from claude_cli_to_desktop.cli import main
from claude_migration.exporter import tree_hashes
from test_cli_to_desktop import ConversionFixture


# region｜End-to-end workflow
# 1--------------------------------------------------｜'End-to-end workflow'｜--------------------------------------------------  #
def test_plan_install_verify_and_rollback_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证五命令离线链路可安装、校验并恢复原状。

    Args:
        tmp_path: pytest 临时目录。
        monkeypatch: pytest 属性替换工具。
        capsys: pytest 标准输出捕获工具。

    Returns:
        None。

    作用简述：模拟用户从 plan 到 rollback 的完整操作。
    具体逻辑：调用 CLI main，传递前一步返回的 plan/receipt 路径和哈希。
    算法复杂度：时间 O(n + d)，空间 O(f)，n/d 为 CLI 与 Desktop 数据量、f 为文件数。
    应用场景：第四子技能自动化发布门禁。
    uuid: 8D9C8E78-2A02-4ABF-A1C0-8DF729BB9F17
    """
    fixture = ConversionFixture(tmp_path)
    before_cli = tree_hashes(fixture.cli_root)
    before_desktop = tree_hashes(fixture.desktop_account_dir)
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )

    plan_code = main(
        [
            "plan",
            "--session-id",
            fixture.session_id,
            "--template",
            str(fixture.template),
            "--cli-root",
            str(fixture.cli_root),
            "--desktop-root",
            str(fixture.desktop_root),
            "--desktop-account-dir",
            str(fixture.desktop_account_dir),
            "--plan-root",
            str(fixture.plan_root),
        ]
    )
    plan_output = json.loads(capsys.readouterr().out)
    assert plan_code == 0

    install_code = main(
        [
            "install",
            "--plan",
            plan_output["planPath"],
            "--confirm-plan-sha256",
            plan_output["planSha256"],
        ]
    )
    install_output = json.loads(capsys.readouterr().out)
    assert install_code == 0
    assert tree_hashes(fixture.cli_root) == before_cli

    verify_code = main(["verify", "--receipt", install_output["receiptPath"]])
    verify_output = json.loads(capsys.readouterr().out)
    assert verify_code == 0
    assert verify_output["ok"] is True

    rollback_code = main(
        [
            "rollback",
            "--receipt",
            install_output["receiptPath"],
            "--confirm-receipt-sha256",
            install_output["receiptSha256"],
        ]
    )
    rollback_output = json.loads(capsys.readouterr().out)
    assert rollback_code == 0
    assert rollback_output == {"rolledBack": True}
    assert tree_hashes(fixture.desktop_account_dir) == before_desktop
    assert tree_hashes(fixture.cli_root) == before_cli


# endregion｜End-to-end workflow
