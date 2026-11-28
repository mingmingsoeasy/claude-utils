"""验证 Claude Desktop Code 会话元数据契约。"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from claude_cli_to_desktop.desktop_schema import (
    DesktopSessionMetadata,
    build_desktop_metadata,
    inspect_desktop_template,
)


# region｜Fixtures
# 1--------------------------------------------------｜'Fixtures'｜--------------------------------------------------  #
@pytest.fixture
def template_path() -> Path:
    """返回脱敏的当前版本 Desktop 元数据模板路径。

    Args:
        None。

    Returns:
        测试 fixture 的绝对路径。

    作用简述：集中提供 schema 测试使用的真实字段集合。
    具体逻辑：以当前测试文件为基准拼接 fixture 路径。
    算法复杂度：时间 O(1)，空间 O(1)，与固定路径分段数相关。
    应用场景：Desktop 元数据解析、检查与生成测试。
    uuid: 5D815FF8-8323-4A6A-BD11-53C7337A56D8
    """
    return Path(__file__).parent / "fixtures/desktop/current-template.json"


@pytest.fixture
def template_data(template_path: Path) -> dict[str, object]:
    """读取脱敏 Desktop 元数据 fixture。

    Args:
        template_path: fixture 的绝对路径。

    Returns:
        已解析的 JSON 对象。

    作用简述：为字段拒绝测试提供可修改的模板对象。
    具体逻辑：读取 UTF-8 JSON，并断言顶层为对象。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 fixture 字节数。
    应用场景：未知字段、身份字段和结构差异测试。
    uuid: 3194F089-09C2-4413-A55D-6CFF624310F5
    """
    value = json.loads(template_path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


# endregion｜Fixtures
#
#
#
#
# region｜Strict schema
# 1--------------------------------------------------｜'Strict schema'｜--------------------------------------------------  #
def test_template_rejects_unknown_or_identity_fields(
    template_data: dict[str, object],
) -> None:
    """验证未知字段和账号身份字段均被拒绝。

    Args:
        template_data: 当前版本脱敏模板对象。

    Returns:
        None。

    作用简述：确保 Desktop schema 漂移或身份字段不会被静默复制。
    具体逻辑：分别加入 oauthAccount 与未知字段并期待 Pydantic 失败。
    算法复杂度：时间 O(n)，空间 O(n)，n 为模板字段数。
    应用场景：离线转换的 fail-closed 契约测试。
    uuid: EFD5D31C-B468-4B53-885B-5718380A39CA
    """
    with pytest.raises(ValidationError):
        DesktopSessionMetadata.model_validate(template_data | {"oauthAccount": {}})
    with pytest.raises(ValidationError):
        DesktopSessionMetadata.model_validate(
            template_data | {"newInternalField": True}
        )


def test_inspect_reports_schema_difference_without_values(
    template_path: Path,
    tmp_path: Path,
) -> None:
    """验证模板检查只报告字段位置，不泄露字段值。

    Args:
        template_path: 当前版本脱敏模板路径。
        tmp_path: pytest 临时目录。

    Returns:
        None。

    作用简述：让未知 schema 进入 blocked 且报告不包含敏感值。
    具体逻辑：写入含未知字段的副本并检查错误文本。
    算法复杂度：时间 O(n)，空间 O(n)，n 为模板字节数。
    应用场景：用户选择离线模式前的模板检查。
    uuid: 773B4B00-CEEB-4509-B6D0-D8E27EA66778
    """
    data = json.loads(template_path.read_text(encoding="utf-8"))
    data["newInternalField"] = "must-not-leak"
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(data), encoding="utf-8")

    report = inspect_desktop_template(changed)

    assert not report.ok
    assert "newInternalField" in "\n".join(report.errors)
    assert "must-not-leak" not in "\n".join(report.errors)


# endregion｜Strict schema
#
#
#
#
# region｜Safe generation
# 1--------------------------------------------------｜'Safe generation'｜--------------------------------------------------  #
def test_new_metadata_clears_session_specific_state(template_path: Path) -> None:
    """验证生成的新索引不继承模板的会话状态。

    Args:
        template_path: 当前版本脱敏模板路径。

    Returns:
        None。

    作用简述：避免把模板 Session 的桥接、权限与执行状态带到 CLI 会话。
    具体逻辑：构造新元数据并断言所有会话态字段为空或缺失。
    算法复杂度：时间 O(n)，空间 O(n)，n 为模板字段数。
    应用场景：CLI 会话建立 Desktop 本地索引。
    uuid: C2581CEE-44E6-4416-8F39-26C529DA9FF8
    """
    template = DesktopSessionMetadata.model_validate_json(
        template_path.read_text(encoding="utf-8")
    )

    metadata = build_desktop_metadata(
        template=template,
        cli_session_id="11111111-1111-4111-8111-111111111111",
        cwd=Path("/tmp/project"),
        title="Imported CLI session",
        created_at=1_700_000_000_000,
        last_activity_at=1_700_000_001_000,
        completed_turns=3,
    )

    assert metadata.session_id.startswith("local_")
    assert metadata.cli_session_id == "11111111-1111-4111-8111-111111111111"
    assert metadata.remote_mcp_servers_config == []
    assert metadata.bridge_session_ids == []
    assert metadata.always_allowed_reasons == []
    assert metadata.session_permission_updates == []
    assert metadata.spawn_seed == {}
    assert metadata.session_settings is None
    assert metadata.written_branches is None
    assert metadata.prompt_suggestion is None
    assert metadata.error is None
    assert metadata.error_at is None
    assert metadata.forked_from_session_id is None


def test_new_metadata_keeps_only_template_preferences(template_path: Path) -> None:
    """验证新元数据只复用当前账号模板的显示与权限偏好。

    Args:
        template_path: 当前版本脱敏模板路径。

    Returns:
        None。

    作用简述：确认模型、推理强度和权限模式来自当前账号模板。
    具体逻辑：比较允许复制的稳定偏好并检查新会话时间字段。
    算法复杂度：时间 O(n)，空间 O(n)，n 为模板字段数。
    应用场景：离线转换的最小继承策略。
    uuid: AFB928BC-AAD3-4016-BE8F-B72B11D89E8C
    """
    template = DesktopSessionMetadata.model_validate_json(
        template_path.read_text(encoding="utf-8")
    )

    metadata = build_desktop_metadata(
        template=template,
        cli_session_id="11111111-1111-4111-8111-111111111111",
        cwd=Path("/tmp/project"),
        title="Imported CLI session",
        created_at=1_700_000_000_000,
        last_activity_at=1_700_000_001_000,
        completed_turns=3,
    )

    assert metadata.model == template.model
    assert metadata.effort == template.effort
    assert metadata.permission_mode == template.permission_mode
    assert metadata.chrome_permission_mode == template.chrome_permission_mode
    assert metadata.title_source == template.title_source
    assert metadata.created_at == 1_700_000_000_000
    assert metadata.last_activity_at == 1_700_000_001_000
    assert metadata.last_focused_at == 1_700_000_001_000


# endregion｜Safe generation
