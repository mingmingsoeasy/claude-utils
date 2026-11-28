"""Claude CLI 与 Desktop Code 会话分类、变换和安装测试。"""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from claude_migration.models import SessionKind, SessionMapping, SessionSource
from claude_migration.sessions import (
    build_session_mapping,
    classify_sessions,
    install_session,
    transform_desktop_metadata,
    transform_jsonl,
)


OLD_CLI_ID = "11111111-1111-4111-8111-111111111111"
NEW_CLI_ID = "22222222-2222-4222-8222-222222222222"
OLD_DESKTOP_ID = "local_33333333-3333-4333-8333-333333333333"
NEW_DESKTOP_ID = "local_44444444-4444-4444-8444-444444444444"
MESSAGE_UUID = "55555555-5555-4555-8555-555555555555"
TOOL_USE_ID = "toolu_01StableToolUse"
THINKING_SIGNATURE = "stable-thinking-signature"
TIMESTAMP = "2026-07-01T01:02:03.456Z"


# region｜Fixtures
# 1--------------------------------------------------｜'Fixtures'｜--------------------------------------------------  #
@dataclass(frozen=True)
class SessionFixture:
    """聚合一条带伴随目录和 Desktop 元数据的现实会话样本。

    Attributes:
        root: pytest 临时根目录。
        cli_root: CLI 项目会话根目录。
        project_dir: 当前会话的项目编码目录。
        jsonl: 主会话 JSONL 文件。
        companion_dir: 与 Session ID 同名的伴随目录。
        desktop_root: Desktop Code 会话元数据根目录。
        desktop_metadata: 当前会话的 `local_*.json`。
        output: 变换或安装目标目录。

    作用简述：让所有会话测试共享同一完整输入结构。
    具体逻辑：只保存路径，不在模型初始化时执行文件操作。
    算法复杂度：时间 O(1)，空间 O(1)，与固定字段数相关。
    应用场景：JSONL 受控替换、分类、伴随目录安装和 Desktop 元数据变换。
    uuid: 4E3FDF4B-4647-4A96-B4EE-353256329972
    """

    root: Path
    cli_root: Path
    project_dir: Path
    jsonl: Path
    companion_dir: Path
    desktop_root: Path
    desktop_metadata: Path
    output: Path

    def source(self, kind: SessionKind = SessionKind.DESKTOP) -> SessionSource:
        """构造当前样本的 SessionSource。

        Args:
            kind: 期望的会话界面归属。

        Returns:
            指向样本文件的 SessionSource。

        作用简述：减少测试中重复构造源模型的噪声。
        具体逻辑：Desktop 类型携带元数据路径，CLI 类型将其设为 None。
        算法复杂度：时间 O(1)，空间 O(1)，与模型固定字段数相关。
        应用场景：`install_session` 和映射构造测试。
        uuid: E5108D5D-3228-4C61-88F1-7BFC2504A360
        """
        return SessionSource(
            kind=kind,
            cli_session_id=OLD_CLI_ID,
            project_dir=self.project_dir,
            jsonl=self.jsonl,
            companion_dir=self.companion_dir,
            desktop_metadata=(
                self.desktop_metadata if kind is SessionKind.DESKTOP else None
            ),
            desktop_account_dir=(
                self.desktop_metadata.parent if kind is SessionKind.DESKTOP else None
            ),
        )

    def mapping(self, kind: SessionKind = SessionKind.DESKTOP) -> SessionMapping:
        """构造使用固定新旧 ID 和路径映射的 SessionMapping。

        Args:
            kind: 期望的会话界面归属。

        Returns:
            可复现的会话变换映射。

        作用简述：固定测试期望，避免随机 UUID 使断言不稳定。
        具体逻辑：映射项目 cwd、CLI 存储路径和 Desktop local ID。
        算法复杂度：时间 O(1)，空间 O(1)，与固定映射条目数相关。
        应用场景：主 JSONL、伴随目录和 Desktop 元数据变换。
        uuid: 3D21AF9C-3DDE-4CA1-9D73-4E5C67DA0FA8
        """
        return SessionMapping(
            kind=kind,
            old_cli_id=OLD_CLI_ID,
            new_cli_id=NEW_CLI_ID,
            old_desktop_id=(OLD_DESKTOP_ID if kind is SessionKind.DESKTOP else None),
            new_desktop_id=(NEW_DESKTOP_ID if kind is SessionKind.DESKTOP else None),
            source_project_dir=self.project_dir,
            target_project_dir=self.output,
            source_jsonl=self.jsonl,
            staging_jsonl=self.output / f"{NEW_CLI_ID}.jsonl",
            path_map={
                "/Users/old/project": "/Users/new/project",
                (
                    "/Users/old/.claude/projects/-Users-old-project/"
                    f"{OLD_CLI_ID}"
                ): (
                    "/Users/new/.claude/projects/-Users-new-project/"
                    f"{NEW_CLI_ID}"
                ),
                "/Users/old/.claude/projects/-Users-old-project": (
                    "/Users/new/.claude/projects/-Users-new-project"
                ),
            },
        )


@pytest.fixture
def session_fixture(tmp_path: Path) -> SessionFixture:
    """把版本库中的现实会话样本复制到隔离临时目录。

    Args:
        tmp_path: pytest 提供的隔离临时目录。

    Returns:
        已创建 CLI 主记录、伴随目录和 Desktop 元数据的 fixture。

    作用简述：为会话变换测试提供可写且互不干扰的文件树。
    具体逻辑：复制固定 JSON/JSONL，创建 tool-results 和 Subagent JSONL。
    算法复杂度：时间 O(n)，空间 O(n)，n 为固定样本文件字节数。
    应用场景：本模块所有测试。
    uuid: 70CE3D2E-3865-4E44-93D0-8FEAD7982537
    """
    fixture_root = Path(__file__).parent / "fixtures/session"
    cli_root = tmp_path / "cli-sessions/projects"
    project_dir = cli_root / "-Users-old-project"
    project_dir.mkdir(parents=True)
    jsonl = project_dir / f"{OLD_CLI_ID}.jsonl"
    shutil.copy2(fixture_root / "cli-session.jsonl", jsonl)

    companion_dir = project_dir / OLD_CLI_ID
    (companion_dir / "tool-results").mkdir(parents=True)
    (companion_dir / "tool-results/result.txt").write_text(
        "tool result",
        encoding="utf-8",
    )
    (companion_dir / "subagents").mkdir()
    (companion_dir / "subagents/agent-example.jsonl").write_text(
        json.dumps({"sessionId": OLD_CLI_ID, "type": "assistant"}) + "\n",
        encoding="utf-8",
    )

    desktop_root = tmp_path / "desktop-code-sessions"
    desktop_account_dir = desktop_root / "old-account/old-org"
    desktop_account_dir.mkdir(parents=True)
    desktop_metadata = desktop_account_dir / f"{OLD_DESKTOP_ID}.json"
    shutil.copy2(fixture_root / "desktop-session.json", desktop_metadata)

    return SessionFixture(
        root=tmp_path,
        cli_root=cli_root,
        project_dir=project_dir,
        jsonl=jsonl,
        companion_dir=companion_dir,
        desktop_root=desktop_root,
        desktop_metadata=desktop_metadata,
        output=tmp_path / "target-project",
    )


# endregion｜Fixtures
#
#
#
#
# region｜CLI session transform
# 1--------------------------------------------------｜'CLI session transform'｜--------------------------------------------------  #
def test_cli_session_changes_only_session_id_and_controlled_paths(
    session_fixture: SessionFixture,
) -> None:
    """验证 JSONL 只变换主 Session ID 和审核路径前缀。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：保护消息图、工具配对、Thinking signature、时间和正文。
    具体逻辑：变换 JSONL 后逐字段检查新主键与所有应保持字段。
    算法复杂度：时间 O(n)，空间 O(n)，n 为样本 JSONL 字节数。
    应用场景：CLI 与 Desktop Code 历史会话 ID 重建。
    uuid: E854B93D-0929-4233-A78D-85F711522A38
    """
    mapping = session_fixture.mapping()
    output = session_fixture.output / f"{mapping.new_cli_id}.jsonl"

    transform_jsonl(session_fixture.jsonl, output, mapping)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]

    assert {row["sessionId"] for row in rows} == {NEW_CLI_ID}
    assert rows[0]["uuid"] == MESSAGE_UUID
    assert rows[0]["timestamp"] == TIMESTAMP
    assert OLD_CLI_ID in rows[0]["message"]["content"]
    assert rows[1]["message"]["content"][0]["signature"] == THINKING_SIGNATURE
    assert rows[1]["message"]["content"][1]["id"] == TOOL_USE_ID
    assert rows[2]["message"]["content"][0]["tool_use_id"] == TOOL_USE_ID
    assert rows[1]["persistedOutputPath"].startswith(
        "/Users/new/.claude/projects/-Users-new-project"
    )
    assert rows[1]["message"]["content"][1]["input"]["file_path"] == (
        "/Users/new/project/README.md"
    )
    assert rows[1]["similarPath"] == "/Users/old/projectile/README.md"


def test_companion_parent_directory_is_renamed_with_session(
    session_fixture: SessionFixture,
) -> None:
    """验证伴随目录随 CLI Session ID 重命名并转换 Subagent JSONL。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：保持 tool-results 和 Subagent 记录与新会话主键一致。
    具体逻辑：安装会话后检查新目录、旧目录缺失和子记录 Session ID。
    算法复杂度：时间 O(n)，空间 O(n)，n 为伴随目录总字节数。
    应用场景：恢复 CLI `/resume` 与 Desktop Code 的底层 CLI 数据。
    uuid: 4880C715-820A-45BA-82EC-C9C1F9F68088
    """
    mapping = session_fixture.mapping()

    install_session(session_fixture.source(), session_fixture.output, mapping)

    assert (
        session_fixture.output
        / NEW_CLI_ID
        / "tool-results/result.txt"
    ).is_file()
    assert not (session_fixture.output / OLD_CLI_ID).exists()
    subagent = session_fixture.output / NEW_CLI_ID / "subagents/agent-example.jsonl"
    assert json.loads(subagent.read_text(encoding="utf-8"))["sessionId"] == NEW_CLI_ID


def test_generated_mapping_rewrites_logical_companion_path(
    session_fixture: SessionFixture,
) -> None:
    """验证计划生成的映射会改写目标项目下的旧 Session 伴随路径。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：避免 `persistedOutputPath` 在伴随目录改名后仍指向旧 Session ID。
    具体逻辑：写入目标项目逻辑路径，生成随机映射并安装，再检查引用与文件位置一致。
    算法复杂度：时间 O(n)，空间 O(n)，n 为样本会话与伴随文件总字节数。
    应用场景：账号迁移从备份 staging 恢复到同一系统用户目录。
    uuid: 2AF2A915-3883-428D-B75C-4AAC5D964B16
    """
    logical_output = (
        session_fixture.output
        / OLD_CLI_ID
        / "tool-results/result.txt"
    )
    session_fixture.jsonl.write_text(
        json.dumps(
            {
                "type": "assistant",
                "sessionId": OLD_CLI_ID,
                "persistedOutputPath": str(logical_output),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    mapping = build_session_mapping(
        session_fixture.source(),
        session_fixture.output,
        session_fixture.root / "staging",
    )

    install_session(session_fixture.source(), session_fixture.output, mapping)

    restored = json.loads(
        (session_fixture.output / f"{mapping.new_cli_id}.jsonl").read_text(
            encoding="utf-8"
        )
    )
    expected = (
        session_fixture.output
        / mapping.new_cli_id
        / "tool-results/result.txt"
    )
    assert restored["persistedOutputPath"] == str(expected)
    assert expected.is_file()


# endregion｜CLI session transform
#
#
#
#
# region｜Classification and Desktop metadata
# 1--------------------------------------------------｜'Classification and Desktop metadata'｜--------------------------------------------------  #
def test_pure_cli_session_has_no_desktop_operation(
    session_fixture: SessionFixture,
) -> None:
    """验证无 Desktop 元数据的会话保持纯 CLI 归属。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：防止账号迁移流程把纯 CLI 历史塞入 Desktop 侧边栏。
    具体逻辑：使用空 Desktop 根分类，检查类型和元数据路径。
    算法复杂度：时间 O(f)，空间 O(f)，f 为 CLI JSONL 文件数。
    应用场景：恢复计划生成时的界面边界判断。
    uuid: 8545A4F2-894D-4975-B4FC-A6911D75DD8F
    """
    sources = classify_sessions(
        session_fixture.cli_root,
        session_fixture.root / "empty-desktop",
    )

    assert len(sources) == 1
    assert sources[0].kind is SessionKind.CLI
    assert sources[0].desktop_metadata is None


def test_desktop_session_is_linked_by_cli_session_id(
    session_fixture: SessionFixture,
) -> None:
    """验证 Desktop 元数据通过 cliSessionId 关联底层 JSONL。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：避免依赖文件顺序或标题猜测 Desktop 会话归属。
    具体逻辑：分类完整树并检查 Desktop 类型、元数据和账号目录。
    算法复杂度：时间 O(f + d)，空间 O(f + d)，对应 CLI 与 Desktop 文件数。
    应用场景：Desktop Code 侧边栏会话恢复计划。
    uuid: 3D8A1F80-A7D5-437A-B54F-D477C54BC4A9
    """
    sources = classify_sessions(session_fixture.cli_root, session_fixture.desktop_root)

    assert len(sources) == 1
    assert sources[0].kind is SessionKind.DESKTOP
    assert sources[0].desktop_metadata == session_fixture.desktop_metadata
    assert sources[0].desktop_account_dir == session_fixture.desktop_metadata.parent


def test_desktop_metadata_uses_new_local_and_cli_ids(
    session_fixture: SessionFixture,
) -> None:
    """验证 Desktop 元数据重建本地 ID、关联新 CLI ID并清空远端桥接状态。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：最小化旧账号/远端会话状态进入新账号侧边栏的机会。
    具体逻辑：变换固定元数据并断言新主键、保留标题时间、清空两类远端字段。
    算法复杂度：时间 O(k)，空间 O(k)，k 为元数据字段数。
    应用场景：Desktop Code 会话离线恢复。
    uuid: FC9A4205-B155-497A-B486-A52FC4B3C29A
    """
    transformed = transform_desktop_metadata(
        session_fixture.desktop_metadata,
        session_fixture.mapping(),
    )

    assert transformed["sessionId"] == NEW_DESKTOP_ID
    assert transformed["cliSessionId"] == NEW_CLI_ID
    assert transformed["title"] == "历史会话"
    assert transformed["createdAt"] == TIMESTAMP
    assert transformed["remoteMcpServersConfig"] == []
    assert transformed["bridgeSessionIds"] == []


def test_desktop_bridge_ids_change_only_when_every_id_is_mapped(
    session_fixture: SessionFixture,
) -> None:
    """验证 bridgeSessionIds 仅在同批映射完整时保留关系。

    Args:
        session_fixture: 完整会话样本。

    Returns:
        None。

    作用简述：兼顾同批 Desktop 会话桥接关系与旧账号引用清理。
    具体逻辑：提供完整单项 bridge 映射并检查输出使用新 ID。
    算法复杂度：时间 O(b)，空间 O(b)，b 为 bridge ID 数。
    应用场景：多条相关 Desktop Code 会话批量恢复。
    uuid: 48CA77DB-6BD1-470F-81A5-C09FB28FA87
    """
    transformed = transform_desktop_metadata(
        session_fixture.desktop_metadata,
        session_fixture.mapping(),
        bridge_id_map={"local_unmapped": "local_mapped"},
    )

    assert transformed["bridgeSessionIds"] == ["local_mapped"]


# endregion｜Classification and Desktop metadata
