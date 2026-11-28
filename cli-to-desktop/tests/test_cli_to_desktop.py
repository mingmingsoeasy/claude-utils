"""验证纯 CLI 会话选择与 Desktop 离线转换计划。"""

import json
import shutil
from pathlib import Path

import pytest

from claude_cli_to_desktop.cli import (
    CliToDesktopRequest,
    build_cli_to_desktop_plan,
    find_current_desktop_target,
    inspect_cli_session,
    install_cli_to_desktop,
    list_cli_candidates,
    verify_cli_to_desktop,
)
from claude_migration.exporter import tree_hashes
from claude_migration.models import RestorePlan, RestoreReceipt
from claude_migration.restorer import MigrationBlocked, rollback_restore


# region｜Fixture
# 1--------------------------------------------------｜'Fixture'｜--------------------------------------------------  #
class ConversionFixture:
    """构造一条纯 CLI 会话和一个当前 Desktop 账号目录。

    Attributes:
        home: 合成用户 Home。
        cli_root: 合成 `~/.claude/projects`。
        desktop_root: 合成 Desktop 会话根目录。
        desktop_account_dir: 唯一账号/组织目标目录。
        project_dir: CLI 编码项目目录。
        session_id: 被选择的纯 CLI Session ID。
        jsonl: 会话正文路径。
        template: 当前账号 Desktop 模板路径。
        plan_root: 离线计划暂存根目录。

    作用简述：为选择、阻断和计划测试提供接近真实目录结构的数据。
    具体逻辑：写入多类 JSONL 记录与脱敏 Desktop 模板，不共享生产路径。
    算法复杂度：时间 O(n)，空间 O(n)，n 为合成 fixture 字节数。
    应用场景：`test_cli_to_desktop` 的全部离线测试。
    uuid: C19CF9C8-C3AC-4479-8460-C7E38EF12A19
    """

    def __init__(self, root: Path) -> None:
        """初始化转换 fixture。

        Args:
            root: pytest 临时目录。

        Returns:
            None。

        作用简述：建立 CLI、Desktop 与 plan 三个隔离目录。
        具体逻辑：创建目录并写入一条有摘要和两轮用户消息的 JSONL。
        算法复杂度：时间 O(n)，空间 O(n)，n 为 fixture 字节数。
        应用场景：pytest fixture `conversion_fixture`。
        uuid: D0F63819-8142-4B8A-88AB-81BBEA3A1F4D
        """
        self.home = root / "home"
        self.cli_root = self.home / ".claude/projects"
        self.desktop_root = self.home / "Library/Application Support/Claude/claude-code-sessions"
        self.desktop_account_dir = self.desktop_root / "current-account/current-org"
        self.project_dir = self.cli_root / "-tmp-project"
        self.session_id = "11111111-1111-4111-8111-111111111111"
        self.jsonl = self.project_dir / f"{self.session_id}.jsonl"
        self.template = self.desktop_account_dir / "local_template.json"
        self.plan_root = root / "plans"
        self.project_dir.mkdir(parents=True)
        self.desktop_account_dir.mkdir(parents=True)
        self._write_jsonl()
        source_template = (
            Path(__file__).parent / "fixtures/desktop/current-template.json"
        )
        shutil.copy2(source_template, self.template)

    def _write_jsonl(self) -> None:
        """写入覆盖标题和轮次统计的合成 JSONL。

        Args:
            None。

        Returns:
            None。

        作用简述：模拟真实 Claude CLI 会话的顶层记录结构。
        具体逻辑：依次写入用户、助手、摘要和列表文本用户记录。
        算法复杂度：时间 O(n)，空间 O(n)，n 为记录序列化字节数。
        应用场景：CLI 会话 inspect 和 title 回退测试。
        uuid: BC44B8CF-B675-4F49-AB5E-468867727C9D
        """
        records: list[dict[str, object]] = [
            {
                "type": "user",
                "sessionId": self.session_id,
                "cwd": "/tmp/project",
                "timestamp": "2026-08-07T01:00:00.000Z",
                "message": {"role": "user", "content": "First user prompt"},
            },
            {
                "type": "assistant",
                "sessionId": self.session_id,
                "cwd": "/tmp/project",
                "timestamp": "2026-08-07T01:01:00.000Z",
                "message": {"role": "assistant", "content": []},
            },
            {
                "type": "summary",
                "sessionId": self.session_id,
                "summary": "Latest useful summary",
            },
            {
                "type": "user",
                "sessionId": self.session_id,
                "cwd": "/tmp/project",
                "timestamp": "2026-08-07T01:02:00.000Z",
                "message": {
                    "role": "user",
                    "content": [{"type": "text", "text": "Second prompt"}],
                },
            },
        ]
        payload = "".join(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )
        self.jsonl.write_text(payload, encoding="utf-8")

    def add_desktop_metadata_for_selected_session(self) -> None:
        """新增一份引用所选 CLI Session 的 Desktop 元数据。

        Args:
            None。

        Returns:
            None。

        作用简述：构造“会话已经在侧边栏可见”的冲突场景。
        具体逻辑：复制模板对象并精确覆盖 cliSessionId。
        算法复杂度：时间 O(n)，空间 O(n)，n 为模板字节数。
        应用场景：重复转换阻断测试。
        uuid: B1FF0CEB-8144-48CA-A7B9-7CD736FB8F29
        """
        data = json.loads(self.template.read_text(encoding="utf-8"))
        data["cliSessionId"] = self.session_id
        path = self.desktop_account_dir / "local_existing.json"
        path.write_text(json.dumps(data), encoding="utf-8")

    def add_desktop_metadata_with_selected_local_id(self) -> None:
        """新增一份 local Session UUID 等于候选文件名的 Desktop 元数据。

        Args:
            None。

        Returns:
            None。

        作用简述：模拟 Desktop fork 暂存 JSONL 与 local UUID 同名的实测结构。
        具体逻辑：覆盖 sessionId 为 `local_<候选ID>`，保留不同 cliSessionId。
        算法复杂度：时间 O(n)，空间 O(n)，n 为模板字节数。
        应用场景：纯 CLI 候选误分类回归测试。
        uuid: F5209998-37AB-4757-A4CF-323F37378DE0
        """
        data = json.loads(self.template.read_text(encoding="utf-8"))
        data["sessionId"] = f"local_{self.session_id}"
        path = self.desktop_account_dir / f"local_{self.session_id}.json"
        path.write_text(json.dumps(data), encoding="utf-8")

    def add_second_account_directory(self) -> None:
        """新增第二个可用 Desktop 账号/组织目录。

        Args:
            None。

        Returns:
            None。

        作用简述：构造不能自动推断当前账号目标的场景。
        具体逻辑：创建第二层目录并复制一份当前 schema 模板。
        算法复杂度：时间 O(n)，空间 O(n)，n 为模板字节数。
        应用场景：显式目标选择门禁测试。
        uuid: E9D3F6A5-1679-455A-8E67-E457E602D891
        """
        target = self.desktop_root / "other-account/other-org"
        target.mkdir(parents=True)
        shutil.copy2(self.template, target / "local_other.json")

    def request(self) -> CliToDesktopRequest:
        """生成当前 fixture 的转换请求。

        Args:
            None。

        Returns:
            含精确 Session、模板、目标和暂存路径的请求。

        作用简述：集中保持各计划测试参数一致。
        具体逻辑：将 fixture 路径装配为 Pydantic 请求对象。
        算法复杂度：时间 O(1)，空间 O(1)，与固定字段数相关。
        应用场景：`build_cli_to_desktop_plan` 测试。
        uuid: 2DA33A21-E45D-4883-926E-E6E1D67D09E3
        """
        return CliToDesktopRequest(
            cli_root=self.cli_root,
            desktop_root=self.desktop_root,
            session_id=self.session_id,
            template=self.template,
            desktop_account_dir=self.desktop_account_dir,
            plan_root=self.plan_root,
        )

    def plan(self) -> RestorePlan:
        """生成当前 fixture 的离线转换计划。

        Args:
            None。

        Returns:
            可供安装测试使用的 RestorePlan。

        作用简述：减少安装、验证与回滚测试的重复准备代码。
        具体逻辑：直接把 `request()` 结果传给计划构建器。
        算法复杂度：时间 O(n)，空间 O(n)，n 为 fixture 数据字节数。
        应用场景：Task 3 安装链路单元测试。
        uuid: A45B75B5-FD3D-4526-B8A8-556123822067
        """
        return build_cli_to_desktop_plan(self.request())

    def install(self) -> RestoreReceipt:
        """生成并安装当前 fixture 的 Desktop 索引。

        Args:
            None。

        Returns:
            安装器返回的 RestoreReceipt。

        作用简述：为 verify 与 rollback 测试建立已写入状态。
        具体逻辑：生成 plan，并以其稳定 SHA-256 调用安装器。
        算法复杂度：时间 O(n)，空间 O(n)，n 为 CLI 树和元数据字节数。
        应用场景：验证失败和精确回滚测试。
        uuid: C929DC59-0AE9-4239-B246-AEABFEC7D600
        """
        plan = self.plan()
        return install_cli_to_desktop(plan, plan.sha256())


@pytest.fixture
def conversion_fixture(tmp_path: Path) -> ConversionFixture:
    """创建隔离的 CLI → Desktop 转换 fixture。

    Args:
        tmp_path: pytest 临时目录。

    Returns:
        已准备好会话和模板的 ConversionFixture。

    作用简述：为每项测试提供全新文件树。
    具体逻辑：用 tmp_path 初始化一次 ConversionFixture。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 fixture 字节数。
    应用场景：全部转换服务单元测试。
    uuid: 938DE8F9-8E04-4C99-876C-AF6D91F2B627
    """
    return ConversionFixture(tmp_path)


# endregion｜Fixture
#
#
#
#
# region｜Inspection and planning
# 1--------------------------------------------------｜'Inspection and planning'｜--------------------------------------------------  #
def test_inspect_rejects_session_already_visible_in_desktop(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证已存在 Desktop 索引的 CLI 会话不能重复转换。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：防止侧边栏出现同一 CLI Session 的重复条目。
    具体逻辑：先写入冲突元数据，再期待 inspect 抛出阻断异常。
    算法复杂度：时间 O(n)，空间 O(n)，n 为元数据文件总字节数。
    应用场景：离线转换会话选择门禁。
    uuid: 25615BE0-254E-4F8F-901A-5C04F18DAB4B
    """
    conversion_fixture.add_desktop_metadata_for_selected_session()
    with pytest.raises(MigrationBlocked, match="already visible"):
        inspect_cli_session(
            conversion_fixture.cli_root,
            conversion_fixture.desktop_account_dir,
            conversion_fixture.session_id,
        )


def test_candidate_list_excludes_sessions_already_visible_in_desktop(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证候选清单只显示尚无 Desktop 索引的 CLI 会话。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：让用户先从纯 CLI 会话中精确选择，而不会重复转换。
    具体逻辑：比较写入冲突元数据前后的候选 Session ID 集合。
    算法复杂度：时间 O(f + d)，空间 O(f + d)，f 为 JSONL 数、d 为元数据数。
    应用场景：无 `--session-id` 的 inspect 候选盘点。
    uuid: 6797136B-F3C2-49DE-BB09-6A8FD8C9C1B9
    """
    candidates = list_cli_candidates(
        conversion_fixture.cli_root,
        conversion_fixture.desktop_account_dir,
    )
    assert [candidate.session_id for candidate in candidates] == [
        conversion_fixture.session_id
    ]

    conversion_fixture.add_desktop_metadata_for_selected_session()

    assert list_cli_candidates(
        conversion_fixture.cli_root,
        conversion_fixture.desktop_account_dir,
    ) == []


def test_candidate_list_excludes_jsonl_named_by_desktop_local_id(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证与 Desktop local UUID 同名的 JSONL 不被当成纯 CLI。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：覆盖 Desktop fork 数据中 local ID 与 cliSessionId 不同的实测结构。
    具体逻辑：新增 local ID 匹配元数据后，候选清单必须排除该文件。
    算法复杂度：时间 O(f + d)，空间 O(f + d)，f 为 JSONL 数、d 为元数据数。
    应用场景：纯 CLI 候选分类门禁。
    uuid: 5CA59A95-862B-41C8-8F2F-937799A761CB
    """
    conversion_fixture.add_desktop_metadata_with_selected_local_id()

    assert list_cli_candidates(
        conversion_fixture.cli_root,
        conversion_fixture.desktop_account_dir,
    ) == []


def test_inspect_preserves_fork_records_with_historical_session_ids(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证 fork JSONL 内历史 Session ID 不阻止只读引用。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：允许 Claude 自身生成的 fork 历史继续由原文件名 Session 引用。
    具体逻辑：改写一条记录的内嵌 sessionId，inspect 仍按文件名选择且不改正文。
    算法复杂度：时间 O(n)，空间 O(n)，n 为合成 JSONL 字节数。
    应用场景：包含原会话历史的 fork 转换。
    uuid: 3B8163CF-7071-41BA-81F3-8260E12AD50E
    """
    records = [
        json.loads(line)
        for line in conversion_fixture.jsonl.read_text(encoding="utf-8").splitlines()
    ]
    records[0]["sessionId"] = "22222222-2222-4222-8222-222222222222"
    records.append(
        {
            "type": "custom-title",
            "sessionId": conversion_fixture.session_id,
            "customTitle": "Forked session title",
        }
    )
    conversion_fixture.jsonl.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )

    inspection = inspect_cli_session(
        conversion_fixture.cli_root,
        conversion_fixture.desktop_account_dir,
        conversion_fixture.session_id,
    )

    assert inspection.session_id == conversion_fixture.session_id
    assert inspection.title == "Forked session title"
    assert inspection.source_sha256


def test_inspect_extracts_latest_summary_and_turn_statistics(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证 inspect 从 JSONL 提取稳定的标题、时间和轮次。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：确保 Desktop 元数据只依赖现有 CLI 正文统计。
    具体逻辑：检查最新摘要、两轮用户消息、cwd 与毫秒时间戳。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 JSONL 字节数。
    应用场景：转换计划的元数据来源验证。
    uuid: 3031C972-69B0-452D-AC26-229FE09E6CC2
    """
    inspection = inspect_cli_session(
        conversion_fixture.cli_root,
        conversion_fixture.desktop_account_dir,
        conversion_fixture.session_id,
    )

    assert inspection.jsonl == conversion_fixture.jsonl.resolve()
    assert inspection.cwd == Path("/tmp/project")
    assert inspection.title == "Latest useful summary"
    assert inspection.completed_turns == 2
    assert inspection.created_at == 1_786_064_400_000
    assert inspection.last_activity_at == 1_786_064_520_000


def test_plan_references_existing_jsonl_without_copy_operation(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证计划只创建一个 Desktop 元数据文件。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：保证 CLI JSONL 正文不被复制、移动或改写。
    具体逻辑：检查唯一操作的 source/target 和计划上下文哈希。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 JSONL 与模板字节数。
    应用场景：离线转换最小写入边界测试。
    uuid: A38CB5C1-AB59-4F60-B414-C078068CE79D
    """
    plan = build_cli_to_desktop_plan(conversion_fixture.request())

    assert all(
        operation.target != conversion_fixture.jsonl for operation in plan.operations
    )
    assert len(plan.operations) == 1
    assert plan.operations[0].target.parent == conversion_fixture.desktop_account_dir.resolve()
    assert plan.operations[0].target.name.startswith("local_")
    assert plan.operations[0].target.suffix == ".json"
    assert (plan.backup_root / "conversion-context.json").is_file()
    assert (plan.backup_root / "restore-plan.json").is_file()


def test_multiple_account_targets_require_explicit_selection(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证多个 Desktop 目标时禁止自动猜测账号目录。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：防止把新索引写入错误账号或组织目录。
    具体逻辑：添加第二个目标并期待未指定目录时抛出阻断异常。
    算法复杂度：时间 O(d)，空间 O(d)，d 为账号/组织目录数。
    应用场景：当前 Desktop 目标发现门禁。
    uuid: C8EB430C-0521-4988-B0B5-A89BA4E5FBD3
    """
    conversion_fixture.add_second_account_directory()
    with pytest.raises(MigrationBlocked, match="explicit target"):
        find_current_desktop_target(conversion_fixture.desktop_root, None)


def test_inspect_rejects_non_uuid_session_id(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证 Session ID 不能包含路径分段或非 UUID 文本。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：阻止 Session 参数改变 glob 的目录边界。
    具体逻辑：传入父目录分段并期待在任何文件匹配前停止。
    算法复杂度：时间 O(k)，空间 O(k)，k 为输入字符串长度。
    应用场景：inspect 和 plan 的路径注入门禁。
    uuid: 44170CC1-F0BA-4AE2-A3EB-A978892D712D
    """
    with pytest.raises(MigrationBlocked, match="canonical UUID"):
        inspect_cli_session(
            conversion_fixture.cli_root,
            conversion_fixture.desktop_account_dir,
            "../../outside",
        )


def test_plan_rejects_staging_inside_source_or_desktop_tree(
    conversion_fixture: ConversionFixture,
) -> None:
    """验证 plan 暂存不能写进 CLI 或 Desktop 数据树。

    Args:
        conversion_fixture: 合成转换目录。

    Returns:
        None。

    作用简述：保持 plan 阶段对会话源与 Desktop 目标只读。
    具体逻辑：分别把 plan_root 指向两棵受保护目录并期待阻断。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：离线 dry-run 的写入边界测试。
    uuid: 1823803C-715A-4D8D-9875-C4E4876BA587
    """
    source_request = conversion_fixture.request().model_copy(
        update={"plan_root": conversion_fixture.cli_root}
    )
    desktop_request = conversion_fixture.request().model_copy(
        update={"plan_root": conversion_fixture.desktop_root}
    )

    with pytest.raises(MigrationBlocked, match="plan root"):
        build_cli_to_desktop_plan(source_request)
    with pytest.raises(MigrationBlocked, match="plan root"):
        build_cli_to_desktop_plan(desktop_request)


# endregion｜Inspection and planning


#
#
#
#
# region｜Install, verify and rollback
# 1--------------------------------------------------｜'Install, verify and rollback'｜--------------------------------------------------  #
def test_install_does_not_modify_cli_tree(
    conversion_fixture: ConversionFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证离线安装只写入 Desktop 元数据。

    Args:
        conversion_fixture: 合成转换目录。
        monkeypatch: pytest 属性替换工具。

    Returns:
        None。

    作用简述：把 CLI 项目树哈希作为转换器不变式。
    具体逻辑：关闭进程门禁模拟，比较安装前后整棵 CLI 树哈希。
    算法复杂度：时间 O(n)，空间 O(f)，n 为 CLI 总字节数、f 为文件数。
    应用场景：安装器最小写入范围测试。
    uuid: 90848D48-C716-4A7E-84C9-4DC8AC6039DF
    """
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )
    before = tree_hashes(conversion_fixture.cli_root)
    plan = conversion_fixture.plan()

    receipt = install_cli_to_desktop(plan, plan.sha256())

    assert tree_hashes(conversion_fixture.cli_root) == before
    assert receipt.operations[0].target.is_file()


def test_install_rejects_changed_cli_source(
    conversion_fixture: ConversionFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 plan 后变化的 CLI JSONL 会阻止安装。

    Args:
        conversion_fixture: 合成转换目录。
        monkeypatch: pytest 属性替换工具。

    Returns:
        None。

    作用简述：防止用户确认的计划引用已变化的会话正文。
    具体逻辑：生成计划后追加一行，再期待安装器在写入前停止。
    算法复杂度：时间 O(n)，空间 O(f)，n 为 CLI 总字节数、f 为文件数。
    应用场景：离线 install 源版本门禁。
    uuid: 36EDFD6B-C28E-4D16-95F7-3FE5D1690BD4
    """
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )
    plan = conversion_fixture.plan()
    with conversion_fixture.jsonl.open("a", encoding="utf-8") as stream:
        stream.write("{}\n")

    with pytest.raises(MigrationBlocked, match="CLI source changed"):
        install_cli_to_desktop(plan, plan.sha256())
    assert not plan.operations[0].target.exists()


def test_install_requires_desktop_to_be_closed(
    conversion_fixture: ConversionFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Desktop 运行时实际写入被阻止。

    Args:
        conversion_fixture: 合成转换目录。
        monkeypatch: pytest 属性替换工具。

    Returns:
        None。

    作用简述：避免 Desktop 与转换器并发写同一元数据目录。
    具体逻辑：模拟 Claude 进程存在，期待共享恢复器阻断且目标不存在。
    算法复杂度：时间 O(n)，空间 O(f)，n 为预检字节数、f 为 CLI 文件数。
    应用场景：install 进程门禁测试。
    uuid: 45266B89-B7F6-4AC5-9F58-65473AFB25A2
    """
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: True,
    )
    plan = conversion_fixture.plan()

    with pytest.raises(MigrationBlocked, match="Desktop"):
        install_cli_to_desktop(plan, plan.sha256())
    assert not plan.operations[0].target.exists()


def test_verify_detects_missing_jsonl(
    conversion_fixture: ConversionFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Desktop 索引指向的 JSONL 缺失会导致校验失败。

    Args:
        conversion_fixture: 合成转换目录。
        monkeypatch: pytest 属性替换工具。

    Returns:
        None。

    作用简述：避免把孤儿 Desktop 元数据报告为成功转换。
    具体逻辑：安装后删除原 JSONL，检查报告含 cliSessionId 关联错误。
    算法复杂度：时间 O(n)，空间 O(f)，n 为元数据字节数、f 为 CLI 文件数。
    应用场景：机器 verify 的源引用测试。
    uuid: 34AB1997-5752-414B-818D-EF90F5C88246
    """
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )
    receipt = conversion_fixture.install()
    conversion_fixture.jsonl.unlink()

    report = verify_cli_to_desktop(receipt)

    assert not report.ok
    assert "cliSessionId" in "\n".join(report.errors)


def test_conversion_rollback_removes_only_created_metadata(
    conversion_fixture: ConversionFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证回滚只移除新建的 Desktop 元数据。

    Args:
        conversion_fixture: 合成转换目录。
        monkeypatch: pytest 属性替换工具。

    Returns:
        None。

    作用简述：确保回滚恢复转换前 Desktop 目录且不触碰 CLI 树。
    具体逻辑：记录两棵树，安装后按回执哈希回滚并逐项比较。
    算法复杂度：时间 O(n + d)，空间 O(f)，n/d 为两棵树字节数、f 为文件数。
    应用场景：验收失败后的精确撤销测试。
    uuid: 0E8700EA-E6FC-44F8-97D4-96BA3E534965
    """
    monkeypatch.setattr(
        "claude_migration.restorer.is_claude_desktop_running",
        lambda: False,
    )
    existing_desktop = tree_hashes(conversion_fixture.desktop_account_dir)
    existing_cli = tree_hashes(conversion_fixture.cli_root)
    receipt = conversion_fixture.install()

    rollback_restore(receipt, receipt.sha256())

    assert tree_hashes(conversion_fixture.desktop_account_dir) == existing_desktop
    assert tree_hashes(conversion_fixture.cli_root) == existing_cli


# endregion｜Install, verify and rollback
