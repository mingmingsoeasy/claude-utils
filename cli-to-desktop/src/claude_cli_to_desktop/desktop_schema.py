"""Claude Desktop Code 会话元数据的严格版本契约。"""

import json
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from claude_migration.restorer import scan_forbidden_fields


# region｜Schema models
# 1--------------------------------------------------｜'Schema models'｜--------------------------------------------------  #
class DesktopSessionMetadata(BaseModel):
    """描述当前支持的 Claude Desktop Code 本地会话元数据。

    Attributes:
        session_id: Desktop 使用的 `local_UUID`。
        cli_session_id: 被 Desktop 引用的 CLI Session ID。
        cwd: 会话当前工作目录。
        origin_cwd: 会话初始工作目录。
        last_focused_at: Desktop 最后聚焦时间，毫秒时间戳。
        created_at: 会话创建时间，毫秒时间戳。
        last_activity_at: 会话最后活动时间，毫秒时间戳。
        model: 当前账号模板的模型偏好。
        effort: 当前账号模板的推理强度偏好。
        is_archived: 会话是否归档。
        title: Desktop 侧边栏标题。
        title_source: 标题生成来源。
        permission_mode: Claude Code 权限模式。
        remote_mcp_servers_config: 当前会话远程 MCP 状态。
        chrome_permission_mode: Chrome 权限模式。
        prompt_suggestion: Desktop 提示建议。
        completed_turns: 已完成的顶层用户轮次数。
        bridge_session_ids: Desktop 桥接会话标识。
        always_allowed_reasons: 当前会话永久允许原因。
        session_permission_updates: 当前会话权限更新。
        classifier_summary_enabled: 是否启用分类摘要。
        report_findings_card: 是否显示发现报告卡片。
        spawn_seed: 当前会话派生种子。
        session_settings: 当前会话临时设置。
        written_branches: 当前会话写入的 Git 分支。
        forked_from_session_id: 被分叉会话标识。
        error: 会话错误文本。
        error_at: 错误产生时间。

    作用简述：锁定实测 Desktop 元数据字段集并拒绝未知字段。
    具体逻辑：字段通过显式 alias 对齐 JSON，已观察到的版本可选字段允许缺失。
    算法复杂度：时间 O(f)，空间 O(f)，f 为元数据字段数。
    应用场景：模板检查、离线元数据生成和安装后验证。
    uuid: 7F4D927E-4755-43B9-B506-839115B7A9F6
    """

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        strict=True,
    )

    session_id: str = Field(alias="sessionId", pattern=r"^local_[0-9a-f-]{36}$")
    cli_session_id: str = Field(alias="cliSessionId", min_length=1)
    cwd: str = Field(min_length=1)
    origin_cwd: str = Field(alias="originCwd", min_length=1)
    last_focused_at: int = Field(alias="lastFocusedAt", ge=0)
    created_at: int = Field(alias="createdAt", ge=0)
    last_activity_at: int = Field(alias="lastActivityAt", ge=0)
    model: str = Field(min_length=1)
    effort: str = Field(min_length=1)
    is_archived: bool = Field(alias="isArchived")
    title: str | None = None
    title_source: str | None = Field(default=None, alias="titleSource")
    permission_mode: str = Field(alias="permissionMode", min_length=1)
    remote_mcp_servers_config: list[object] = Field(
        alias="remoteMcpServersConfig"
    )
    chrome_permission_mode: str = Field(alias="chromePermissionMode", min_length=1)
    prompt_suggestion: str | None = Field(default=None, alias="promptSuggestion")
    completed_turns: int = Field(alias="completedTurns", ge=0)
    bridge_session_ids: list[object] = Field(
        default_factory=list,
        alias="bridgeSessionIds",
    )
    always_allowed_reasons: list[object] = Field(alias="alwaysAllowedReasons")
    session_permission_updates: list[object] = Field(alias="sessionPermissionUpdates")
    classifier_summary_enabled: bool = Field(alias="classifierSummaryEnabled")
    report_findings_card: bool = Field(alias="reportFindingsCard")
    spawn_seed: dict[str, object] = Field(alias="spawnSeed")
    session_settings: dict[str, object] | None = Field(
        default=None,
        alias="sessionSettings",
    )
    written_branches: list[object] | None = Field(
        default=None,
        alias="writtenBranches",
    )
    forked_from_session_id: str | None = Field(
        default=None,
        alias="forkedFromSessionId",
    )
    error: str | None = None
    error_at: int | None = Field(default=None, alias="errorAt", ge=0)


class DesktopTemplateReport(BaseModel):
    """记录 Desktop 元数据模板的结构检查结果。

    Attributes:
        ok: 模板是否符合当前支持的 schema。
        path: 被检查的模板路径。
        fields: 模板实际顶层字段名。
        errors: 不含字段值的阻止项。

    作用简述：在离线转换前向用户展示 schema 兼容性。
    具体逻辑：只保存路径、字段名和 Pydantic 错误类型，不保存配置值。
    算法复杂度：时间 O(f)，空间 O(f)，f 为模板字段数。
    应用场景：`claude-cli-to-desktop inspect` 和 plan 门禁。
    uuid: DB5A8494-C865-45C4-8E50-607DD7EF7FF6
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    path: Path
    fields: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


# endregion｜Schema models
#
#
#
#
# region｜Template inspection
# 1--------------------------------------------------｜'Template inspection'｜--------------------------------------------------  #
def inspect_desktop_template(path: Path) -> DesktopTemplateReport:
    """检查一份当前账号 Desktop 元数据模板。

    Args:
        path: 待检查的 `local_UUID.json`。

    Returns:
        仅含结构位置、不含字段值的检查报告。

    作用简述：遇到身份字段、未知字段、缺失字段或错误类型时停止离线模式。
    具体逻辑：解析 JSON 对象，扫描禁止字段，再以严格 Pydantic 模型验证。
    算法复杂度：时间 O(n)，空间 O(n)，n 为模板 JSON 节点数。
    应用场景：离线 plan 前锁定当前 Desktop 版本契约。
    uuid: 5DE1FE7A-37F6-4902-A849-E9C58A307936
    """
    resolved = path.expanduser().resolve()
    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DesktopTemplateReport(
            ok=False,
            path=resolved,
            errors=["模板不存在、不可读或不是有效 JSON"],
        )
    if not isinstance(raw, dict):
        return DesktopTemplateReport(
            ok=False,
            path=resolved,
            errors=["模板顶层必须是 JSON 对象"],
        )

    fields = sorted(str(key) for key in raw)
    errors = [f"禁止字段：{pointer}" for pointer in scan_forbidden_fields(raw)]
    try:
        DesktopSessionMetadata.model_validate(raw)
    except ValidationError as exc:
        errors.extend(_validation_error_locations(exc))
    return DesktopTemplateReport(
        ok=not errors,
        path=resolved,
        fields=fields,
        errors=sorted(set(errors)),
    )


def _validation_error_locations(exc: ValidationError) -> list[str]:
    """把 Pydantic 错误转为不包含输入值的字段位置。

    Args:
        exc: 模板结构验证异常。

    Returns:
        每项仅包含字段位置和错误类型的文本。

    作用简述：报告 schema 差异而不把敏感字段值写进终端或文件。
    具体逻辑：读取 errors(include_input=False)，拼接 loc 与 type。
    算法复杂度：时间 O(e * p)，空间 O(e)，e 为错误数，p 为位置深度。
    应用场景：`inspect_desktop_template` 的错误脱敏。
    uuid: 5CA33298-3B24-4764-B445-1D638C62B6F3
    """
    errors: list[str] = []
    for issue in exc.errors(include_url=False, include_context=False, include_input=False):
        location = "/".join(str(part) for part in issue["loc"])
        errors.append(f"schema 字段 {location or '/'}：{issue['type']}")
    return errors


# endregion｜Template inspection
#
#
#
#
# region｜Metadata generation
# 1--------------------------------------------------｜'Metadata generation'｜--------------------------------------------------  #
def build_desktop_metadata(
    *,
    template: DesktopSessionMetadata,
    cli_session_id: str,
    cwd: Path,
    title: str,
    created_at: int,
    last_activity_at: int,
    completed_turns: int,
) -> DesktopSessionMetadata:
    """由当前账号模板生成最小的新 Desktop 会话索引。

    Args:
        template: 已通过严格 schema 检查的当前账号元数据。
        cli_session_id: 现有纯 CLI Session ID。
        cwd: CLI 会话工作目录。
        title: 从 CLI JSONL 提取的侧边栏标题。
        created_at: CLI 会话最早时间，毫秒时间戳。
        last_activity_at: CLI 会话最晚时间，毫秒时间戳。
        completed_turns: 顶层用户轮次数。

    Returns:
        使用新 Desktop ID、保留原 CLI ID 且清空会话态的元数据。

    作用简述：只复用当前账号的模型、推理与权限偏好。
    具体逻辑：新建 local UUID，写入 CLI 统计，所有桥接/权限/派生状态置空。
    算法复杂度：时间 O(1)，空间 O(1)，与固定字段数相关。
    应用场景：离线 CLI → Desktop 转换计划生成。
    uuid: 7FE03A7E-6358-43CB-8458-C8D4CC9B0CD7
    """
    project_path = str(cwd.expanduser().resolve())
    return DesktopSessionMetadata(
        sessionId=f"local_{uuid4()}",
        cliSessionId=cli_session_id,
        cwd=project_path,
        originCwd=project_path,
        lastFocusedAt=last_activity_at,
        createdAt=created_at,
        lastActivityAt=last_activity_at,
        model=template.model,
        effort=template.effort,
        isArchived=False,
        title=title,
        titleSource=template.title_source or "auto",
        permissionMode=template.permission_mode,
        remoteMcpServersConfig=[],
        chromePermissionMode=template.chrome_permission_mode,
        completedTurns=completed_turns,
        bridgeSessionIds=[],
        alwaysAllowedReasons=[],
        sessionPermissionUpdates=[],
        classifierSummaryEnabled=template.classifier_summary_enabled,
        reportFindingsCard=template.report_findings_card,
        spawnSeed={},
    )


# endregion｜Metadata generation
