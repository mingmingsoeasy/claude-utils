"""纯 Claude CLI 会话到 Desktop Code 索引的离线转换服务。"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from claude_migration import restorer as restore_services
from claude_cli_to_desktop.desktop_schema import (
    DesktopSessionMetadata,
    build_desktop_metadata,
    inspect_desktop_template,
)
from claude_migration.exporter import sha256_file, tree_hashes
from claude_migration.models import (
    PlannedOperation,
    RestorePlan,
    RestoreReceipt,
    VerificationReport,
)
from claude_migration.restorer import (
    MigrationBlocked,
    PlanHashMismatch,
    apply_restore,
    rollback_restore,
)


# region｜Conversion contracts
# 1--------------------------------------------------｜'Conversion contracts'｜--------------------------------------------------  #
class CliSessionInspection(BaseModel):
    """记录一条纯 CLI 会话的无正文统计结果。

    Attributes:
        session_id: 用户精确选择的 CLI Session ID。
        jsonl: 唯一匹配的 JSONL 路径。
        cwd: JSONL 中的会话工作目录。
        created_at: 最早活动时间，毫秒时间戳。
        last_activity_at: 最晚活动时间，毫秒时间戳。
        completed_turns: 非 sidechain、非 meta 的用户轮次数。
        title: 最新自定义标题、摘要或首条用户纯文本生成的标题。
        source_sha256: 原 JSONL 的 SHA-256。

    作用简述：为 Desktop 元数据生成提供最小、可验证的 CLI 会话信息。
    具体逻辑：不保存正文，只保留路径、统计、标题和哈希。
    算法复杂度：时间 O(f)，空间 O(f)，f 为固定字段数。
    应用场景：inspect 输出、转换计划和安装前源哈希检查。
    uuid: 4A70C301-2929-4D18-941B-2FD89AA05B68
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str
    jsonl: Path
    cwd: Path
    created_at: int = Field(ge=0)
    last_activity_at: int = Field(ge=0)
    completed_turns: int = Field(ge=0)
    title: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CliSessionCandidate(BaseModel):
    """记录一条尚未建立 Desktop 索引的纯 CLI 会话候选。

    Attributes:
        session_id: JSONL 文件名中的规范 UUID。
        jsonl: 会话 JSONL 的绝对路径。
        project_dir: JSONL 所在的项目编码目录。

    作用简述：在不读取对话正文的情况下让用户精确选择待转换会话。
    具体逻辑：只保存文件名、路径和项目目录，不提取标题或消息内容。
    算法复杂度：时间 O(1)，空间 O(1)，字段数固定。
    应用场景：无 `--session-id` 的 inspect 候选输出。
    uuid: 84764D05-D9D3-494F-AD63-43C36BAD730B
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str
    jsonl: Path
    project_dir: Path


class DesktopTarget(BaseModel):
    """记录被明确选中或唯一推断的 Desktop 账号/组织目录。

    Attributes:
        desktop_root: `claude-code-sessions` 根目录。
        account_dir: 两层账号/组织目标目录。
        template_candidates: 该目录内可用的 `local_*.json`。

    作用简述：把 Desktop 写入边界冻结为单一目录。
    具体逻辑：只接受根目录下恰好两层的现有目录。
    算法复杂度：时间 O(t)，空间 O(t)，t 为模板文件数。
    应用场景：inspect、plan 和目标冲突检查。
    uuid: 3E4110FB-1B4C-4C00-AB86-F87333CA5860
    """

    model_config = ConfigDict(extra="forbid")

    desktop_root: Path
    account_dir: Path
    template_candidates: list[Path] = Field(default_factory=list)


class CliToDesktopRequest(BaseModel):
    """定义一次纯 CLI 会话离线转换请求。

    Attributes:
        cli_root: `~/.claude/projects` 根目录。
        desktop_root: Desktop `claude-code-sessions` 根目录。
        session_id: 用户精确选择的 CLI Session ID。
        template: 当前账号、当前版本的一份 Desktop 元数据。
        desktop_account_dir: 显式账号/组织目标；唯一时可省略。
        plan_root: 只存转换计划和暂存元数据的目录。

    作用简述：收敛离线 plan 所需的全部显式输入。
    具体逻辑：Pydantic 拒绝额外参数，不自动修改任何源或目标。
    算法复杂度：时间 O(f)，空间 O(f)，f 为固定字段数。
    应用场景：`build_cli_to_desktop_plan` 和 CLI plan 命令。
    uuid: 06B5356B-F8C1-4B22-86D7-806273F87B40
    """

    model_config = ConfigDict(extra="forbid")

    cli_root: Path
    desktop_root: Path
    session_id: str
    template: Path
    desktop_account_dir: Path | None = None
    plan_root: Path


class CliConversionContext(BaseModel):
    """保存 RestorePlan 之外的 CLI 数据不变式。

    Attributes:
        session_id: 原 CLI Session ID。
        cli_root: 转换前 CLI 项目树根目录。
        source_jsonl: 被 Desktop 元数据引用的现有 JSONL。
        source_jsonl_sha256: plan 时 JSONL 哈希。
        cli_tree_hashes: plan 时整个 CLI 项目树哈希。
        metadata_target: 唯一待创建的 Desktop 元数据目标。

    作用简述：让安装和验证确认 CLI 正文树从未被转换器改动。
    具体逻辑：作为 plan sidecar 保存，不进入写入操作集合。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 CLI 文件数。
    应用场景：install 前检查与 verify 后不变式检查。
    uuid: 9C86F778-6C6E-4C92-8C5A-377954140B12
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str
    cli_root: Path
    source_jsonl: Path
    source_jsonl_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cli_tree_hashes: dict[str, str]
    metadata_target: Path


# endregion｜Conversion contracts
#
#
#
#
# region｜Target discovery
# 1--------------------------------------------------｜'Target discovery'｜--------------------------------------------------  #
def find_current_desktop_target(
    desktop_root: Path,
    explicit_account_dir: Path | None,
) -> DesktopTarget:
    """选择唯一或用户显式指定的 Desktop 账号/组织目录。

    Args:
        desktop_root: `claude-code-sessions` 根目录。
        explicit_account_dir: 用户显式提供的两层目标目录。

    Returns:
        已解析且包含模板候选的 DesktopTarget。

    Raises:
        MigrationBlocked: 根目录、显式目录或唯一性门禁不满足时抛出。

    作用简述：禁止在多个账号目录之间猜测当前写入目标。
    具体逻辑：显式路径检查边界和层级；自动模式仅统计含模板的两层目录。
    算法复杂度：时间 O(d + t)，空间 O(d + t)，d 为目录数、t 为模板数。
    应用场景：CLI inspect 与 plan 的首个 Desktop 边界检查。
    uuid: D6DF8863-998B-439F-91BA-7763608F8628
    """
    root = desktop_root.expanduser().resolve()
    if not root.is_dir():
        raise MigrationBlocked(f"Desktop session root does not exist: {root}")

    if explicit_account_dir is not None:
        account_dir = explicit_account_dir.expanduser().resolve()
        _validate_account_dir(root, account_dir)
        return DesktopTarget(
            desktop_root=root,
            account_dir=account_dir,
            template_candidates=sorted(account_dir.glob("local_*.json")),
        )

    candidates = sorted(
        directory.resolve()
        for directory in root.glob("*/*")
        if directory.is_dir() and any(directory.glob("local_*.json"))
    )
    if len(candidates) != 1:
        raise MigrationBlocked(
            "Desktop has zero or multiple usable account targets; "
            "explicit target is required"
        )
    account_dir = candidates[0]
    return DesktopTarget(
        desktop_root=root,
        account_dir=account_dir,
        template_candidates=sorted(account_dir.glob("local_*.json")),
    )


def _validate_account_dir(root: Path, account_dir: Path) -> None:
    """验证显式 Desktop 目标位于根目录下恰好两层。

    Args:
        root: 已解析的 Desktop 会话根目录。
        account_dir: 已解析的显式账号/组织目录。

    Returns:
        None。

    Raises:
        MigrationBlocked: 路径不存在、越界或层级错误时抛出。

    作用简述：限制离线写入范围为一个账号下的一个组织。
    具体逻辑：检查目录存在、is_relative_to，并要求相对路径恰好两个分段。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：`find_current_desktop_target` 的显式路径分支。
    uuid: B41DA7F5-C08C-44A5-A9D6-E1B14177C7CA
    """
    if not account_dir.is_dir() or not account_dir.is_relative_to(root):
        raise MigrationBlocked("explicit target must be an existing directory inside Desktop root")
    if len(account_dir.relative_to(root).parts) != 2:
        raise MigrationBlocked("explicit target must be an account/organization directory")


# endregion｜Target discovery
#
#
#
#
# region｜CLI session inspection
# 1--------------------------------------------------｜'CLI session inspection'｜--------------------------------------------------  #
def list_cli_candidates(
    cli_root: Path,
    desktop_account_dir: Path,
) -> list[CliSessionCandidate]:
    """列出当前尚未在 Desktop 可见的规范 CLI 会话文件。

    Args:
        cli_root: `~/.claude/projects` 根目录。
        desktop_account_dir: 当前账号/组织的 Desktop 会话目录。

    Returns:
        按 Session ID 与路径排序的纯 CLI 候选列表。

    Raises:
        MigrationBlocked: 任一现有 Desktop 元数据不可解析时抛出。

    作用简述：先列候选，再让用户按完整 Session ID 选择。
    具体逻辑：收集 Desktop cliSessionId，遍历两层 JSONL，跳过非 UUID 和已引用项。
    算法复杂度：时间 O(f + d)，空间 O(f + d)，f 为 JSONL 数、d 为 Desktop 元数据数。
    应用场景：`claude-cli-to-desktop inspect` 未提供 Session ID 时。
    uuid: DFC0C8B3-8BC2-4608-AC71-61D799589A9E
    """
    root = cli_root.expanduser().resolve()
    visible = _desktop_session_references(desktop_account_dir.expanduser().resolve())
    candidates: list[CliSessionCandidate] = []
    for jsonl in sorted(root.glob("*/*.jsonl")):
        session_id = jsonl.stem
        try:
            _validate_cli_session_id(session_id)
        except MigrationBlocked:
            continue
        if session_id in visible:
            continue
        candidates.append(
            CliSessionCandidate(
                session_id=session_id,
                jsonl=jsonl.resolve(),
                project_dir=jsonl.parent.resolve(),
            )
        )
    return sorted(candidates, key=lambda item: (item.session_id, str(item.jsonl)))


def inspect_cli_session(
    cli_root: Path,
    desktop_account_dir: Path,
    session_id: str,
) -> CliSessionInspection:
    """精确盘点一条尚未出现在 Desktop 的纯 CLI 会话。

    Args:
        cli_root: `~/.claude/projects` 根目录。
        desktop_account_dir: 当前账号/组织的 Desktop 会话目录。
        session_id: 用户选择的完整 CLI Session ID。

    Returns:
        不含正文的会话统计与源哈希。

    Raises:
        MigrationBlocked: 匹配数、JSONL 结构、Session ID、时间或重复索引异常时抛出。

    作用简述：只允许一个真实 JSONL 且当前没有 Desktop 元数据引用。
    具体逻辑：精确匹配文件名、扫描 Desktop cliSessionId，再逐行提取统计。
    算法复杂度：时间 O(n + d)，空间 O(l)，n 为 JSONL 字节数、d 为元数据字节数、l 为单行大小。
    应用场景：候选确认和 `build_cli_to_desktop_plan`。
    uuid: 5AD62A7D-F2E3-432C-9163-D3DE9CC52E45
    """
    _validate_cli_session_id(session_id)
    resolved_cli_root = cli_root.expanduser().resolve()
    matches = sorted(resolved_cli_root.glob(f"*/{session_id}.jsonl"))
    if len(matches) != 1:
        raise MigrationBlocked(
            f"CLI session must match exactly one JSONL; found {len(matches)}"
        )
    _ensure_not_visible(desktop_account_dir.expanduser().resolve(), session_id)
    return _inspect_jsonl(matches[0].resolve(), session_id)


def _validate_cli_session_id(session_id: str) -> None:
    """验证 CLI Session ID 是规范小写 UUID 文本。

    Args:
        session_id: 用户提供的 Session ID。

    Returns:
        None。

    Raises:
        MigrationBlocked: 文本不是 UUID 或不是规范小写格式时抛出。

    作用简述：在把 Session ID 拼入 glob 前消除路径分段和模糊表示。
    具体逻辑：使用 UUID 解析后要求其规范字符串与原输入完全一致。
    算法复杂度：时间 O(k)，空间 O(k)，k 为输入字符串长度。
    应用场景：CLI 会话 inspect 和离线 plan。
    uuid: DFCF314D-B776-4E59-B8B8-0B5863F688DB
    """
    try:
        canonical = str(UUID(session_id))
    except ValueError as exc:
        raise MigrationBlocked("CLI session ID must be a canonical UUID") from exc
    if canonical != session_id:
        raise MigrationBlocked("CLI session ID must be a canonical UUID")


def _ensure_not_visible(desktop_account_dir: Path, session_id: str) -> None:
    """检查当前 Desktop 目录没有引用所选 CLI Session。

    Args:
        desktop_account_dir: 当前账号/组织目录。
        session_id: 待检查 CLI Session ID。

    Returns:
        None。

    Raises:
        MigrationBlocked: 元数据不可解析或已存在精确引用时抛出。

    作用简述：避免重复侧边栏条目。
    具体逻辑：解析所有 local JSON，只读取顶层 cliSessionId 进行精确比较。
    算法复杂度：时间 O(d)，空间 O(m)，d 为元数据总字节数、m 为单文件大小。
    应用场景：CLI 会话 inspect 的重复检查。
    uuid: 0D589C20-A525-4692-B760-A4CD0923CC8D
    """
    if session_id in _desktop_session_references(desktop_account_dir):
        raise MigrationBlocked("CLI session is already visible in Desktop")


def _desktop_session_references(desktop_account_dir: Path) -> set[str]:
    """读取当前 Desktop 目录引用的 CLI 与 local Session UUID。

    Args:
        desktop_account_dir: 当前账号/组织目录。

    Returns:
        元数据顶层 Session 引用去除 `local_` 后的 UUID 集合。

    Raises:
        MigrationBlocked: 任一 local JSON 不可解析或顶层不是对象时抛出。

    作用简述：避免把已被 Desktop 使用的 CLI 或 local 同名 JSONL 误判为纯 CLI。
    具体逻辑：逐个解析 local JSON，收集 sessionId、cliSessionId、forkedFromSessionId。
    算法复杂度：时间 O(d)，空间 O(s)，d 为元数据总字节数、s 为 Session 数。
    应用场景：`list_cli_candidates` 与 `_ensure_not_visible`。
    uuid: 69DA30F1-54FB-4AB1-8076-429082D755AB
    """
    session_ids: set[str] = set()
    for metadata_path in sorted(desktop_account_dir.glob("local_*.json")):
        try:
            value = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise MigrationBlocked(
                f"Desktop metadata is unreadable: {metadata_path.name}"
            ) from exc
        if not isinstance(value, dict):
            raise MigrationBlocked(
                f"Desktop metadata is not an object: {metadata_path.name}"
            )
        for key in ("sessionId", "cliSessionId", "forkedFromSessionId"):
            referenced_id = value.get(key)
            if isinstance(referenced_id, str):
                session_ids.add(referenced_id.removeprefix("local_"))
    return session_ids


def _inspect_jsonl(jsonl: Path, session_id: str) -> CliSessionInspection:
    """逐行解析 CLI JSONL 并计算元数据统计。

    Args:
        jsonl: 唯一匹配的会话 JSONL。
        session_id: 文件名对应的 CLI Session ID。

    Returns:
        已完成的 CliSessionInspection。

    Raises:
        MigrationBlocked: 行结构、cwd 或时间不满足要求时抛出。

    作用简述：在不改写正文的前提下提取 Desktop 索引必要字段。
    具体逻辑：按行解析对象，保留 fork 历史 Session ID，收集 cwd、时间、轮次和标题候选。
    算法复杂度：时间 O(n)，空间 O(l + t)，n 为文件字节数、l 为单行大小、t 为标题长度。
    应用场景：`inspect_cli_session` 的正文扫描实现。
    uuid: 10F266A1-CAFB-423C-B0F0-2E5467C9DF0A
    """
    cwd: Path | None = None
    created_at: int | None = None
    last_activity_at: int | None = None
    completed_turns = 0
    latest_custom_title: str | None = None
    latest_summary: str | None = None
    first_user_text: str | None = None

    try:
        with jsonl.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except ValueError as exc:
                    raise MigrationBlocked(
                        f"CLI JSONL line {line_number} is invalid"
                    ) from exc
                if not isinstance(record, dict):
                    raise MigrationBlocked(
                        f"CLI JSONL line {line_number} is not an object"
                    )
                record_cwd = record.get("cwd")
                if cwd is None and isinstance(record_cwd, str) and record_cwd:
                    cwd = Path(record_cwd)
                timestamp = _timestamp_millis(record.get("timestamp"), line_number)
                if timestamp is not None:
                    created_at = (
                        timestamp if created_at is None else min(created_at, timestamp)
                    )
                    last_activity_at = (
                        timestamp
                        if last_activity_at is None
                        else max(last_activity_at, timestamp)
                    )

                record_type = record.get("type")
                if record_type == "custom-title":
                    custom_title = record.get("customTitle")
                    if isinstance(custom_title, str) and custom_title.strip():
                        latest_custom_title = custom_title.strip()
                if record_type == "summary":
                    summary = record.get("summary")
                    if isinstance(summary, str) and summary.strip():
                        latest_summary = summary.strip()
                if (
                    record_type == "user"
                    and record.get("isSidechain") is not True
                    and record.get("isMeta") is not True
                ):
                    completed_turns += 1
                    if first_user_text is None:
                        first_user_text = _user_text(record)
    except OSError as exc:
        raise MigrationBlocked(f"CLI JSONL is unreadable: {jsonl}") from exc

    if cwd is None:
        raise MigrationBlocked("CLI JSONL has no cwd")
    if created_at is None or last_activity_at is None:
        raise MigrationBlocked("CLI JSONL has no valid timestamp")
    title = (
        latest_custom_title
        or latest_summary
        or first_user_text
        or "Imported CLI session"
    )
    return CliSessionInspection(
        session_id=session_id,
        jsonl=jsonl,
        cwd=cwd,
        created_at=created_at,
        last_activity_at=last_activity_at,
        completed_turns=completed_turns,
        title=title[:80],
        source_sha256=sha256_file(jsonl),
    )


def _timestamp_millis(value: object, line_number: int) -> int | None:
    """把可选 ISO 或数值时间转换为毫秒。

    Args:
        value: JSONL 顶层 timestamp 值。
        line_number: 当前行号，仅用于脱敏错误定位。

    Returns:
        缺失时返回 None，否则返回非负毫秒整数。

    Raises:
        MigrationBlocked: 时间存在但格式无效时抛出。

    作用简述：统一 Claude JSONL 的 ISO 字符串与数值时间格式。
    具体逻辑：ISO 字符串经 datetime 解析；较小数值按秒换算为毫秒。
    算法复杂度：时间 O(k)，空间 O(k)，k 为时间字符串长度。
    应用场景：CLI 会话最早和最晚活动时间统计。
    uuid: C51AF6CB-BCBB-4935-A246-E5BF4EE5E5DA
    """
    if value is None:
        return None
    try:
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            result = int(parsed.timestamp() * 1000)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            result = int(value * 1000 if value < 100_000_000_000 else value)
        else:
            raise ValueError
    except (OverflowError, ValueError) as exc:
        raise MigrationBlocked(f"CLI JSONL line {line_number} has invalid timestamp") from exc
    if result < 0:
        raise MigrationBlocked(f"CLI JSONL line {line_number} has invalid timestamp")
    return result


def _user_text(record: dict[str, Any]) -> str | None:
    """提取一条 user 记录中的首段非空纯文本。

    Args:
        record: 已解析的 JSONL user 对象。

    Returns:
        首段规范化文本；不存在时返回 None。

    作用简述：为没有 summary 的 CLI 会话生成可读标题。
    具体逻辑：支持 message.content 字符串或 text block 数组，合并空白后截取 80 字符。
    算法复杂度：时间 O(c)，空间 O(c)，c 为首段用户文本长度。
    应用场景：`_inspect_jsonl` 的标题回退。
    uuid: C40DC6A4-B38F-48AA-B42E-E49C37C0B93C
    """
    message = record.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    candidates: list[str] = []
    if isinstance(content, str):
        candidates.append(content)
    elif isinstance(content, list):
        for block in content:
            if (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ):
                candidates.append(block["text"])
    for candidate in candidates:
        normalized = " ".join(candidate.split())
        if normalized:
            return normalized[:80]
    return None


# endregion｜CLI session inspection
#
#
#
#
# region｜Offline plan
# 1--------------------------------------------------｜'Offline plan'｜--------------------------------------------------  #
def build_cli_to_desktop_plan(request: CliToDesktopRequest) -> RestorePlan:
    """生成只创建一个 Desktop 索引文件的离线转换计划。

    Args:
        request: 精确 Session、当前模板、目标目录和 plan 根目录。

    Returns:
        含唯一 create 操作及稳定 SHA-256 的 RestorePlan。

    Raises:
        MigrationBlocked: 目标、模板或 CLI 会话未通过门禁时抛出。

    作用简述：不触碰 CLI JSONL，仅在独立 plan 目录暂存新元数据。
    具体逻辑：选择目标、检查模板、盘点会话、生成 local UUID 与 context/plan sidecar。
    算法复杂度：时间 O(n + d)，空间 O(n + d)，n 为 CLI 树字节数、d 为 Desktop 元数据字节数。
    应用场景：`claude-cli-to-desktop plan`。
    uuid: 9714BF4D-91FC-45DD-8BCC-195E6B97FEC5
    """
    cli_root = request.cli_root.expanduser().resolve()
    desktop_root = request.desktop_root.expanduser().resolve()
    plan_root = request.plan_root.expanduser().resolve()
    if cli_root.name != "projects" or cli_root.parent.name != ".claude":
        raise MigrationBlocked("CLI root must be a .claude/projects directory")
    if plan_root.is_relative_to(cli_root) or plan_root.is_relative_to(desktop_root):
        raise MigrationBlocked("plan root must stay outside CLI and Desktop session trees")
    target = find_current_desktop_target(
        desktop_root,
        request.desktop_account_dir,
    )
    template_path = request.template.expanduser().resolve()
    if template_path.parent != target.account_dir:
        raise MigrationBlocked("template must belong to the selected current Desktop target")
    template_report = inspect_desktop_template(template_path)
    if not template_report.ok:
        raise MigrationBlocked(
            "Desktop template schema is unsupported; use official /desktop mode"
        )
    template = DesktopSessionMetadata.model_validate_json(
        template_path.read_text(encoding="utf-8")
    )
    inspection = inspect_cli_session(
        cli_root,
        target.account_dir,
        request.session_id,
    )
    metadata = build_desktop_metadata(
        template=template,
        cli_session_id=inspection.session_id,
        cwd=inspection.cwd,
        title=inspection.title,
        created_at=inspection.created_at,
        last_activity_at=inspection.last_activity_at,
        completed_turns=inspection.completed_turns,
    )

    conversion_root = plan_root / str(uuid4())
    staging = conversion_root / "staging"
    staging.mkdir(parents=True, mode=0o700)
    metadata_target = target.account_dir / f"{metadata.session_id}.json"
    metadata_source = staging / metadata_target.name
    _write_json(
        metadata_source,
        metadata.model_dump(mode="json", by_alias=True, exclude_none=True),
    )
    operation = PlannedOperation(
        action="create",
        source=metadata_source,
        target=metadata_target,
        expected_sha256=sha256_file(metadata_source),
        reason="为选定纯 CLI 会话创建 Desktop Code 本地索引",
    )
    target_home = cli_root.parents[1]
    context = CliConversionContext(
        session_id=inspection.session_id,
        cli_root=cli_root,
        source_jsonl=inspection.jsonl,
        source_jsonl_sha256=inspection.source_sha256,
        cli_tree_hashes=tree_hashes(cli_root),
        metadata_target=metadata_target,
    )
    context_path = conversion_root / "conversion-context.json"
    _write_json(
        context_path,
        context.model_dump(mode="json"),
    )
    plan = RestorePlan(
        backup_root=conversion_root,
        target_home=target_home,
        target_desktop_root=desktop_root,
        path_map={},
        sessions=[],
        operations=[operation],
        blocked=[],
        context_sha256=sha256_file(context_path),
    )
    _write_json(
        conversion_root / "restore-plan.json",
        plan.model_dump(mode="json", exclude_none=True),
    )
    return plan


def _write_json(path: Path, value: object) -> None:
    """以原子替换方式写入 UTF-8 JSON 文件。

    Args:
        path: 目标文件。
        value: JSON 兼容对象。

    Returns:
        None。

    作用简述：避免中断时留下半写入的 plan、context 或元数据。
    具体逻辑：创建父目录，写入同目录临时文件，chmod 0600 后 os.replace。
    算法复杂度：时间 O(n)，空间 O(n)，n 为序列化 JSON 字节数。
    应用场景：离线转换暂存和计划工件持久化。
    uuid: 391512BC-0906-4D66-840F-CE142DB5F095
    """
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(f".{path.name}.{uuid4()}.partial")
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        temporary.write_text(payload, encoding="utf-8")
        temporary.chmod(0o600)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


# endregion｜Offline plan


#
#
#
#
# region｜Install, verify and rollback
# 1--------------------------------------------------｜'Install, verify and rollback'｜--------------------------------------------------  #
def install_cli_to_desktop(
    plan: RestorePlan,
    confirmed_sha256: str,
) -> RestoreReceipt:
    """确认计划与 CLI 不变式后原子创建 Desktop 索引。

    Args:
        plan: `build_cli_to_desktop_plan` 生成的单操作计划。
        confirmed_sha256: 用户审核后确认的计划 SHA-256。

    Returns:
        共享恢复器生成的可验证、可回滚回执。

    Raises:
        PlanHashMismatch: 确认哈希与当前计划不一致时抛出。
        MigrationBlocked: context、CLI 树、目标状态或 Desktop 进程门禁失败时抛出。

    作用简述：保证转换器只新增一个索引且不覆盖 Desktop 或改写 CLI 数据。
    具体逻辑：验证 plan 绑定的 context 和源树，拒绝既有目标，再调用共享原子恢复器。
    算法复杂度：时间 O(n + d)，空间 O(f)，n 为 CLI 树字节数、d 为元数据字节数、f 为文件数。
    应用场景：`claude-cli-to-desktop install`。
    uuid: 1828FC47-657C-4B35-8D94-0E50D9529FEA
    """
    if plan.sha256() != confirmed_sha256:
        raise PlanHashMismatch("计划 SHA-256 与确认值不一致")
    context = _load_bound_context(plan)
    operation = _conversion_operation(plan, context)
    if operation.target.exists() or operation.target.is_symlink():
        raise MigrationBlocked("Desktop metadata target already exists; no force mode")
    if not context.source_jsonl.is_file():
        raise MigrationBlocked("CLI source changed: selected JSONL is missing")
    if sha256_file(context.source_jsonl) != context.source_jsonl_sha256:
        raise MigrationBlocked("CLI source changed: selected JSONL hash differs from plan")
    if tree_hashes(context.cli_root) != context.cli_tree_hashes:
        raise MigrationBlocked("CLI source changed: projects tree differs from plan")
    _validate_staged_metadata(operation, context)

    receipt = apply_restore(plan, confirmed_sha256)
    if tree_hashes(context.cli_root) != context.cli_tree_hashes:
        rollback_restore(receipt, receipt.sha256())
        raise MigrationBlocked(
            "CLI source changed during install; Desktop metadata was rolled back"
        )
    return receipt


def verify_cli_to_desktop(receipt: RestoreReceipt) -> VerificationReport:
    """校验 Desktop 新索引、CLI 引用和原项目树不变式。

    Args:
        receipt: `install_cli_to_desktop` 返回或持久化的恢复回执。

    Returns:
        包含机器错误和四项 UI 验收提醒的 VerificationReport。

    作用简述：确认索引可解析、cliSessionId 唯一可达且 CLI 树未被转换器改变。
    具体逻辑：重载 plan/context，检查哈希、schema、cwd、时间、清空字段和源树。
    算法复杂度：时间 O(n + d)，空间 O(f)，n 为 CLI 树字节数、d 为元数据字节数、f 为文件数。
    应用场景：安装后、启动 Desktop 前的机器验收。
    uuid: 9A2DB274-B968-4F94-A2BB-AB74DB24F199
    """
    errors: list[str] = []
    try:
        plan = _plan_for_receipt(receipt)
        context = _load_bound_context(plan)
        operation = _conversion_operation(plan, context)
    except (MigrationBlocked, OSError, ValueError) as exc:
        return VerificationReport(ok=False, errors=[str(exc)], warnings=[])

    if receipt.plan_sha256 != plan.sha256():
        errors.append("回执 planSha256 与转换计划不一致")
    if receipt.operations != plan.operations:
        errors.append("回执操作集合与转换计划不一致")
    expected_after = receipt.after_hashes.get(str(operation.target))
    if not operation.target.is_file():
        errors.append("Desktop 元数据目标缺失")
    elif expected_after is None or sha256_file(operation.target) != expected_after:
        errors.append("Desktop 元数据目标哈希不匹配")

    metadata: DesktopSessionMetadata | None = None
    if operation.target.is_file():
        try:
            metadata = DesktopSessionMetadata.model_validate_json(
                operation.target.read_text(encoding="utf-8")
            )
        except ValueError:
            errors.append("Desktop 元数据 schema 无效")

    matches = sorted(context.cli_root.glob(f"*/{context.session_id}.jsonl"))
    inspection: CliSessionInspection | None = None
    if len(matches) != 1 or matches[0].resolve() != context.source_jsonl.resolve():
        errors.append("Desktop cliSessionId 未唯一关联原 CLI JSONL")
    elif sha256_file(matches[0]) != context.source_jsonl_sha256:
        errors.append("Desktop cliSessionId 关联的 CLI JSONL 已变化")
    else:
        try:
            inspection = _inspect_jsonl(matches[0].resolve(), context.session_id)
        except MigrationBlocked as exc:
            errors.append(str(exc))

    if tree_hashes(context.cli_root) != context.cli_tree_hashes:
        errors.append("CLI projects 树与 plan 时不一致")
    if metadata is not None:
        errors.extend(_metadata_invariant_errors(metadata, context, inspection))

    return VerificationReport(
        ok=not errors,
        errors=errors,
        warnings=[
            "请依次验收 Desktop 侧边栏、正文与工具渲染、Desktop 继续一轮、CLI /resume"
        ],
    )


def _load_bound_context(plan: RestorePlan) -> CliConversionContext:
    """加载并校验被 RestorePlan 哈希绑定的转换上下文。

    Args:
        plan: 待安装或验证的转换计划。

    Returns:
        Pydantic 验证通过的 CliConversionContext。

    Raises:
        MigrationBlocked: context 哈希缺失、不匹配或结构无效时抛出。

    作用简述：防止 plan 确认后替换 JSONL 路径、CLI 树哈希或目标。
    具体逻辑：读取固定文件名，比较 plan.context_sha256，再严格解析模型。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 context JSON 字节数。
    应用场景：install 和 verify 的共享完整性门禁。
    uuid: 518D1C77-027B-4A18-AFC1-8A9129B79E81
    """
    context_path = plan.backup_root / "conversion-context.json"
    if plan.context_sha256 is None or not context_path.is_file():
        raise MigrationBlocked("转换计划缺少受哈希保护的 context")
    if sha256_file(context_path) != plan.context_sha256:
        raise MigrationBlocked("转换 context 哈希与计划不一致")
    try:
        return CliConversionContext.model_validate_json(
            context_path.read_text(encoding="utf-8")
        )
    except ValueError as exc:
        raise MigrationBlocked("转换 context 结构无效") from exc


def _conversion_operation(
    plan: RestorePlan,
    context: CliConversionContext,
) -> PlannedOperation:
    """验证转换计划恰好含一个与 context 一致的 create 操作。

    Args:
        plan: 待检查 RestorePlan。
        context: 已绑定的转换上下文。

    Returns:
        唯一 Desktop 元数据创建操作。

    Raises:
        MigrationBlocked: 操作数量、动作、目标或 source 不满足边界时抛出。

    作用简述：拒绝把通用恢复计划误用于 CLI → Desktop 安装器。
    具体逻辑：要求单 create、目标等于 context 且 source 为 plan 内 staging 文件。
    算法复杂度：时间 O(1)，空间 O(1)，转换操作数固定为一。
    应用场景：install 与 verify 的操作边界确认。
    uuid: 719C8F35-3B4B-4B89-A02E-8D33EC58DFC0
    """
    if len(plan.operations) != 1:
        raise MigrationBlocked("转换计划必须只有一个 Desktop create 操作")
    operation = plan.operations[0]
    if operation.action != "create" or operation.target != context.metadata_target:
        raise MigrationBlocked("转换计划操作与 context 目标不一致")
    if (
        operation.source is None
        or not operation.source.resolve().is_relative_to(plan.backup_root.resolve())
    ):
        raise MigrationBlocked("转换计划 source 不在 plan 目录内")
    return operation


def _validate_staged_metadata(
    operation: PlannedOperation,
    context: CliConversionContext,
) -> None:
    """验证暂存 Desktop 元数据符合 schema 和所选 CLI Session。

    Args:
        operation: 唯一 create 操作。
        context: 受哈希保护的 CLI 转换上下文。

    Returns:
        None。

    Raises:
        MigrationBlocked: 暂存文件无效、哈希变化或 cliSessionId 不一致时抛出。

    作用简述：在 Desktop 写入前复核 staging 没有被替换。
    具体逻辑：比较 operation 哈希，严格解析 schema，再精确比较 cliSessionId。
    算法复杂度：时间 O(n)，空间 O(n)，n 为暂存元数据字节数。
    应用场景：install 写入前门禁。
    uuid: E6586327-A098-485E-AB7D-E23690813791
    """
    if operation.source is None or not operation.source.is_file():
        raise MigrationBlocked("暂存 Desktop 元数据缺失")
    if (
        operation.expected_sha256 is None
        or sha256_file(operation.source) != operation.expected_sha256
    ):
        raise MigrationBlocked("暂存 Desktop 元数据哈希变化")
    try:
        metadata = DesktopSessionMetadata.model_validate_json(
            operation.source.read_text(encoding="utf-8")
        )
    except ValueError as exc:
        raise MigrationBlocked("暂存 Desktop 元数据 schema 无效") from exc
    if metadata.cli_session_id != context.session_id:
        raise MigrationBlocked("暂存 Desktop cliSessionId 与所选会话不一致")


def _plan_for_receipt(receipt: RestoreReceipt) -> RestorePlan:
    """从回执中唯一 create 操作的 source 定位原转换计划。

    Args:
        receipt: 安装器持久化的恢复回执。

    Returns:
        严格解析的 RestorePlan。

    Raises:
        MigrationBlocked: 回执结构或 plan 文件无法定位时抛出。

    作用简述：让 verify 无需用户重复传入 plan 路径。
    具体逻辑：要求单操作和 source，按 staging 父目录定位 restore-plan.json。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 plan JSON 字节数。
    应用场景：`verify_cli_to_desktop`。
    uuid: 718D14F5-D0CB-4657-844B-37C5A8BCFF3E
    """
    if len(receipt.operations) != 1 or receipt.operations[0].source is None:
        raise MigrationBlocked("转换回执必须只有一个带 source 的操作")
    source = receipt.operations[0].source
    plan_path = source.parent.parent / "restore-plan.json"
    if not plan_path.is_file():
        raise MigrationBlocked("转换回执无法定位原计划")
    try:
        return RestorePlan.model_validate_json(plan_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise MigrationBlocked("原转换计划结构无效") from exc


def _metadata_invariant_errors(
    metadata: DesktopSessionMetadata,
    context: CliConversionContext,
    inspection: CliSessionInspection | None,
) -> list[str]:
    """检查生成元数据的 ID、路径、时间和会话态清空规则。

    Args:
        metadata: 安装后的 Desktop 元数据。
        context: 原 CLI Session 与目标上下文。
        inspection: 重新扫描原 JSONL 的统计；源无效时为 None。

    Returns:
        不包含账号值或正文的错误列表。

    作用简述：防止合法 JSON 仍携带模板 Session 状态或错误引用。
    具体逻辑：比较 cliSessionId、cwd、时间顺序和六类必须为空的字段。
    算法复杂度：时间 O(1)，空间 O(1)，检查字段数固定。
    应用场景：`verify_cli_to_desktop` 的语义校验。
    uuid: DFC38733-102B-44F0-97DA-D61923968853
    """
    errors: list[str] = []
    if metadata.cli_session_id != context.session_id:
        errors.append("Desktop cliSessionId 与转换 context 不一致")
    if metadata.created_at > metadata.last_activity_at:
        errors.append("Desktop 元数据时间顺序无效")
    if inspection is not None:
        if Path(metadata.cwd).resolve() != inspection.cwd.expanduser().resolve():
            errors.append("Desktop cwd 与 CLI JSONL 不一致")
        if (
            metadata.created_at != inspection.created_at
            or metadata.last_activity_at != inspection.last_activity_at
        ):
            errors.append("Desktop 时间统计与 CLI JSONL 不一致")
    if any(
        (
            metadata.remote_mcp_servers_config,
            metadata.bridge_session_ids,
            metadata.always_allowed_reasons,
            metadata.session_permission_updates,
            metadata.spawn_seed,
            metadata.session_settings,
            metadata.written_branches,
        )
    ):
        errors.append("Desktop 新元数据继承了模板会话状态")
    if (
        metadata.forked_from_session_id is not None
        or metadata.error is not None
        or metadata.error_at is not None
    ):
        errors.append("Desktop 新元数据包含派生或错误状态")
    return errors


# endregion｜Install, verify and rollback


#
#
#
#
# region｜Command-line interface
# 1--------------------------------------------------｜'Command-line interface'｜--------------------------------------------------  #
def main(argv: Sequence[str] | None = None) -> int:
    """执行 CLI → Desktop 的 inspect/plan/install/verify/rollback 命令。

    Args:
        argv: 不含程序名的命令行参数；None 时使用 sys.argv。

    Returns:
        成功为 0，门禁、结构或文件错误为 2。

    作用简述：为第四子技能提供稳定的五命令离线执行入口。
    具体逻辑：argparse 解析并分派；预期错误转换为不含秘密值的 stderr JSON。
    算法复杂度：时间 O(n)，空间 O(n)，n 由具体命令的数据量决定。
    应用场景：`claude-cli-to-desktop` console script。
    uuid: 4E02F85C-3517-43AF-8684-9980D24139BA
    """
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    try:
        return _dispatch(arguments)
    except (MigrationBlocked, PlanHashMismatch, OSError, ValueError) as exc:
        _print_json(
            {"error": type(exc).__name__, "message": str(exc)},
            stream=sys.stderr,
        )
        return 2


def _build_parser() -> argparse.ArgumentParser:
    """构建五个离线转换子命令及路径参数。

    Args:
        None。

    Returns:
        完整配置的 ArgumentParser。

    作用简述：集中定义第四技能公开 CLI 契约。
    具体逻辑：inspect/plan 共享源路径，install/verify/rollback 使用工件路径。
    算法复杂度：时间 O(1)，空间 O(1)，命令和参数数固定。
    应用场景：`main` 参数解析和 `--help`。
    uuid: 2D48C933-486F-4B68-881E-F1F4D1C2E377
    """
    parser = argparse.ArgumentParser(
        prog="claude-cli-to-desktop",
        description="把明确选定的纯 CLI 会话暴露到 Claude Desktop Code 侧边栏。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="列出候选或盘点选定 CLI 会话")
    _add_source_arguments(inspect_parser, require_session=False)

    plan_parser = subparsers.add_parser("plan", help="生成离线转换计划")
    _add_source_arguments(plan_parser, require_session=True)
    plan_parser.add_argument("--template", type=Path, required=True)
    plan_parser.add_argument(
        "--plan-root",
        type=Path,
        default=Path.home() / ".claude/cli-to-desktop-plans",
    )

    install_parser = subparsers.add_parser("install", help="确认计划哈希后创建索引")
    install_parser.add_argument("--plan", type=Path, required=True)
    install_parser.add_argument("--confirm-plan-sha256", required=True)

    verify_parser = subparsers.add_parser("verify", help="校验 Desktop 索引和 CLI 不变式")
    verify_parser.add_argument("--receipt", type=Path, required=True)

    rollback_parser = subparsers.add_parser("rollback", help="确认回执哈希后移除新索引")
    rollback_parser.add_argument("--receipt", type=Path, required=True)
    rollback_parser.add_argument("--confirm-receipt-sha256", required=True)
    return parser


def _add_source_arguments(
    parser: argparse.ArgumentParser,
    *,
    require_session: bool,
) -> None:
    """添加 inspect 与 plan 共用的 Session 和本地目录参数。

    Args:
        parser: 待补充参数的子命令解析器。
        require_session: 是否把 Session ID 设为必填。

    Returns:
        None。

    作用简述：让默认真实路径与测试显式路径使用同一语义。
    具体逻辑：添加 session-id、cli-root、desktop-root 与可选 account-dir。
    算法复杂度：时间 O(1)，空间 O(1)，参数数固定。
    应用场景：`_build_parser` 的 inspect 和 plan 子命令。
    uuid: ED9AF6AF-488C-4798-B743-662A52F7B18A
    """
    parser.add_argument("--session-id", required=require_session)
    parser.add_argument(
        "--cli-root",
        type=Path,
        default=Path.home() / ".claude/projects",
    )
    parser.add_argument(
        "--desktop-root",
        type=Path,
        default=(
            Path.home()
            / "Library/Application Support/Claude/claude-code-sessions"
        ),
    )
    parser.add_argument("--desktop-account-dir", type=Path)


def _dispatch(arguments: argparse.Namespace) -> int:
    """把已解析参数分派到五个固定命令处理器。

    Args:
        arguments: argparse 生成的 Namespace。

    Returns:
        被选命令的退出码。

    Raises:
        ValueError: command 不属于固定集合时抛出。

    作用简述：保持 CLI 错误边界与各命令实现分离。
    具体逻辑：从固定映射按 command 取处理器并调用。
    算法复杂度：时间 O(1)，空间 O(1)，命令数固定。
    应用场景：`main` 完成参数解析后。
    uuid: 827C2EC6-D3C3-446F-9D96-2F04FE751710
    """
    handlers = {
        "inspect": _handle_inspect,
        "plan": _handle_plan,
        "install": _handle_install,
        "verify": _handle_verify,
        "rollback": _handle_rollback,
    }
    handler = handlers.get(arguments.command)
    if handler is None:
        raise ValueError(f"未知命令：{arguments.command}")
    return handler(arguments)


def _handle_inspect(arguments: argparse.Namespace) -> int:
    """执行目标发现和 CLI 会话只读盘点。

    Args:
        arguments: 含源路径、Session ID 和可选目标目录的参数。

    Returns:
        盘点成功为 0。

    作用简述：在 plan 前展示精确会话路径和无正文统计。
    具体逻辑：选择 Desktop 目标，调用 inspect_cli_session 并输出模型 JSON。
    算法复杂度：时间 O(n + d)，空间 O(l)，n/d 为 CLI 与元数据字节数、l 为单行大小。
    应用场景：技能离线模式的第一条命令。
    uuid: 8A9F9E37-543C-4DB8-A8B5-78E45328F923
    """
    target = find_current_desktop_target(
        arguments.desktop_root,
        arguments.desktop_account_dir,
    )
    if arguments.session_id is None:
        candidates = list_cli_candidates(arguments.cli_root, target.account_dir)
        _print_json(
            {
                "desktopAccountDir": str(target.account_dir),
                "candidateCount": len(candidates),
                "candidates": [
                    candidate.model_dump(mode="json") for candidate in candidates
                ],
            }
        )
        return 0
    report = inspect_cli_session(
        arguments.cli_root,
        target.account_dir,
        arguments.session_id,
    )
    _print_json(
        {
            "desktopAccountDir": str(target.account_dir),
            "inspection": report.model_dump(mode="json"),
        }
    )
    return 0


def _handle_plan(arguments: argparse.Namespace) -> int:
    """生成离线转换计划并输出计划路径与确认哈希。

    Args:
        arguments: 含 Session、模板、目标和 plan 根目录的参数。

    Returns:
        计划成功为 0。

    作用简述：在实际 Desktop 写入前冻结唯一 create 操作。
    具体逻辑：构造请求、调用计划器，再输出 plan/target/context 哈希摘要。
    算法复杂度：时间 O(n + d)，空间 O(f)，n/d 为 CLI 与 Desktop 数据量、f 为文件数。
    应用场景：用户明确选择离线模式后的 dry-run。
    uuid: 16CFCA8A-82B1-4D32-8B57-4B7FF79C2268
    """
    request = CliToDesktopRequest(
        cli_root=arguments.cli_root,
        desktop_root=arguments.desktop_root,
        session_id=arguments.session_id,
        template=arguments.template,
        desktop_account_dir=arguments.desktop_account_dir,
        plan_root=arguments.plan_root,
    )
    plan = build_cli_to_desktop_plan(request)
    plan_path = plan.backup_root / "restore-plan.json"
    _print_json(
        {
            "planPath": str(plan_path),
            "planSha256": plan.sha256(),
            "contextSha256": plan.context_sha256,
            "metadataTarget": str(plan.operations[0].target),
            "operationCount": len(plan.operations),
        }
    )
    return 0


def _handle_install(arguments: argparse.Namespace) -> int:
    """加载计划、安装 Desktop 索引并持久化回执。

    Args:
        arguments: 含 plan 路径和确认 SHA-256 的参数。

    Returns:
        安装并写回执成功为 0。

    作用简述：为 verify 和 rollback 保存唯一事实回执。
    具体逻辑：严格解析计划，执行安装；回执持久化失败则立即自动回滚。
    算法复杂度：时间 O(n + d)，空间 O(f)，n/d 为 CLI 与元数据字节数、f 为文件数。
    应用场景：用户关闭 Desktop 后的实际离线写入。
    uuid: 2B859507-F7DB-4A76-8F2D-A0CD3C24CC26
    """
    plan = RestorePlan.model_validate_json(
        arguments.plan.read_text(encoding="utf-8")
    )
    receipt = install_cli_to_desktop(plan, arguments.confirm_plan_sha256)
    receipt_path = receipt.target_backup_root / "restore-receipt.json"
    try:
        _write_json(receipt_path, receipt.model_dump(mode="json", exclude_none=True))
    except OSError:
        rollback_restore(receipt, receipt.sha256())
        raise
    _print_json(
        {
            "receiptPath": str(receipt_path),
            "receiptSha256": receipt.sha256(),
            "operationCount": len(receipt.operations),
        }
    )
    return 0


def _handle_verify(arguments: argparse.Namespace) -> int:
    """加载回执并输出转换专用机器校验报告。

    Args:
        arguments: 含 receipt 路径的参数。

    Returns:
        全部机器不变式通过为 0，否则为 2。

    作用简述：在启动 Desktop 和执行 UI 验收前检查本地文件关系。
    具体逻辑：解析回执，调用 verify_cli_to_desktop 并输出 JSON。
    算法复杂度：时间 O(n + d)，空间 O(f)，n/d 为 CLI 与元数据字节数、f 为文件数。
    应用场景：install 后立即执行的第四技能步骤。
    uuid: D891319C-D145-4FC6-B5B4-0E2B69321096
    """
    receipt = _load_receipt(arguments.receipt)
    report = verify_cli_to_desktop(receipt)
    _print_json(report.model_dump(mode="json"))
    return 0 if report.ok else 2


def _handle_rollback(arguments: argparse.Namespace) -> int:
    """关闭 Desktop 后按确认回执哈希移除转换索引。

    Args:
        arguments: 含 receipt 路径和确认 SHA-256 的参数。

    Returns:
        回滚成功为 0。

    Raises:
        MigrationBlocked: Claude Desktop 仍在运行时抛出。

    作用简述：避免与 Desktop 并发，精确撤销唯一新建元数据。
    具体逻辑：检查进程、加载回执、调用共享 rollback_restore。
    算法复杂度：时间 O(n)，空间 O(1)，n 为元数据与回执字节数。
    应用场景：机器或 UI 验收失败后的撤销。
    uuid: A2935890-28ED-447C-BF6A-E75683DAEEEA
    """
    if restore_services.is_claude_desktop_running():
        raise MigrationBlocked("Claude Desktop 仍在运行，已阻止回滚")
    receipt = _load_receipt(arguments.receipt)
    rollback_restore(receipt, arguments.confirm_receipt_sha256)
    _print_json({"rolledBack": True})
    return 0


def _load_receipt(path: Path) -> RestoreReceipt:
    """从私有目标备份目录加载转换回执。

    Args:
        path: install 输出的 receipt 文件。

    Returns:
        严格 Pydantic 解析的 RestoreReceipt。

    作用简述：统一 verify 与 rollback 的回执输入。
    具体逻辑：读取 UTF-8 JSON 并调用模型验证。
    算法复杂度：时间 O(n)，空间 O(n)，n 为回执 JSON 字节数。
    应用场景：两个回执消费命令。
    uuid: 14E6D02E-CE98-4C66-A31B-84BE251C5D99
    """
    return RestoreReceipt.model_validate_json(path.read_text(encoding="utf-8"))


def _print_json(value: Any, *, stream: TextIO | None = None) -> None:
    """以稳定、中文友好的格式输出 JSON。

    Args:
        value: JSON 可序列化对象。
        stream: 目标文本流；None 时在调用时读取 stdout。

    Returns:
        None。

    作用简述：让技能和测试可靠消费命令结果。
    具体逻辑：按键排序、两空格缩进并禁用 ASCII 转义后输出。
    算法复杂度：时间 O(n log n)，空间 O(n)，n 为输出节点数。
    应用场景：全部命令成功结果和预期错误。
    uuid: E23D4245-C52D-444A-86AA-914453132427
    """
    print(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True),
        file=stream or sys.stdout,
    )


# endregion｜Command-line interface
