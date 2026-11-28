"""Claude 账号无关配置的扫描与字段级合并服务。"""

import json
import os
import shutil
import subprocess
from collections.abc import Set
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from claude_migration.exporter import sha256_file
from claude_migration.models import (
    MigrationManifest,
    PlannedOperation,
    RestorePlan,
    RestoreReceipt,
    SessionKind,
    SessionMapping,
    SessionSource,
    ValidationReport,
    VerificationReport,
)
from claude_migration.policy import (
    DESKTOP_CONFIG_FIELDS,
    DESKTOP_PREFERENCE_FIELDS,
    DESKTOP_WINDOW_STATE_FIELDS,
    ELECTRON_PREFERENCE_FIELDS,
    is_forbidden_field,
)


# region｜Forbidden field scan
# 1--------------------------------------------------｜'Forbidden field scan'｜--------------------------------------------------  #
def scan_forbidden_fields(value: object, pointer: str = "") -> list[str]:
    """递归定位身份、设备或凭证字段且不读取其值到报告。

    Args:
        value: 待扫描的 JSON 兼容值。
        pointer: 当前值的 JSON Pointer 根路径。

    Returns:
        排序、去重后的禁止字段叶子 JSON Pointer。

    作用简述：让恢复计划能 fail-closed，同时避免错误报告泄露秘密值。
    具体逻辑：遇到禁止容器时只枚举其叶子路径，否则递归检查对象键和数组下标。
    算法复杂度：时间 O(k log k)，空间 O(k)，k 为 JSON 节点数。
    应用场景：settings、MCP 和 Desktop 偏好恢复前的 blocked 检查。
    uuid: 94F36060-F688-4EEC-94C7-68212D65E8F9
    """
    findings = _scan_value(value, pointer)
    return sorted(set(findings))


def _scan_value(value: object, pointer: str) -> list[str]:
    """执行禁止字段扫描的递归步骤。

    Args:
        value: 当前 JSON 兼容值。
        pointer: 当前值的 JSON Pointer。

    Returns:
        当前子树发现的禁止字段路径。

    作用简述：区分普通递归与禁止字段容器的叶子路径收集。
    具体逻辑：对象检查键名，数组检查各元素，标量不产生新发现。
    算法复杂度：时间 O(k)，空间 O(k)，k 为当前子树节点数。
    应用场景：`scan_forbidden_fields` 的内部遍历。
    uuid: 0560203B-B6F7-4B90-8E39-07784D870506
    """
    if isinstance(value, dict):
        findings: list[str] = []
        for key, nested in value.items():
            child_pointer = f"{pointer}/{_escape_json_pointer(str(key))}"
            if is_forbidden_field(str(key)):
                findings.extend(_leaf_pointers(nested, child_pointer))
            else:
                findings.extend(_scan_value(nested, child_pointer))
        return findings
    if isinstance(value, list):
        findings = []
        for index, nested in enumerate(value):
            findings.extend(_scan_value(nested, f"{pointer}/{index}"))
        return findings
    return []


def _leaf_pointers(value: object, pointer: str) -> list[str]:
    """只枚举敏感容器的叶子路径。

    Args:
        value: 禁止字段下的 JSON 兼容值。
        pointer: 禁止字段自身的 JSON Pointer。

    Returns:
        容器所有叶子路径；空容器或标量返回自身路径。

    作用简述：报告秘密所在位置而不序列化秘密值。
    具体逻辑：递归展开对象键和数组下标，抵达标量时返回当前路径。
    算法复杂度：时间 O(k)，空间 O(k)，k 为敏感子树节点数。
    应用场景：env、oauthAccount 和 `*ByAccount` 字段扫描。
    uuid: 4C35A1D7-E8C8-4BC0-9584-1365F39681E1
    """
    if isinstance(value, dict) and value:
        result: list[str] = []
        for key, nested in value.items():
            child_pointer = f"{pointer}/{_escape_json_pointer(str(key))}"
            result.extend(_leaf_pointers(nested, child_pointer))
        return result
    if isinstance(value, list) and value:
        result = []
        for index, nested in enumerate(value):
            result.extend(_leaf_pointers(nested, f"{pointer}/{index}"))
        return result
    return [pointer or "/"]


def _escape_json_pointer(value: str) -> str:
    """转义 JSON Pointer 路径分段。

    Args:
        value: 原始对象键。

    Returns:
        符合 RFC 6901 的路径分段。

    作用简述：确保禁止字段报告可准确定位包含特殊字符的键。
    具体逻辑：先将波浪号替换为 `~0`，再将斜杠替换为 `~1`。
    算法复杂度：时间 O(k)，空间 O(k)，k 为字段名长度。
    应用场景：配置扫描生成 JSON Pointer。
    uuid: 28AF7DEE-92EE-403B-BFEC-F3B8B4AD3EC5
    """
    return value.replace("~", "~0").replace("/", "~1")


# endregion｜Forbidden field scan
#
#
#
#
# region｜Field-level merge
# 1--------------------------------------------------｜'Field-level merge'｜--------------------------------------------------  #
def merge_mcp(
    current: dict[str, object],
    exported: dict[str, object],
) -> dict[str, object]:
    """将脱敏 MCP 配置合并到新账号 `.claude.json`。

    Args:
        current: 新账号当前 `.claude.json` 对象。
        exported: 备份包 `config/mcp.json` 对象。

    Returns:
        保留新账号其他字段、合并全局与项目 MCP 后的新对象。

    Raises:
        ValueError: 导出 MCP 含禁止字段或任一 MCP 节点不是对象时抛出。

    作用简述：避免用旧 `.claude.json` 覆盖新账号身份和本地状态。
    具体逻辑：先扫描秘密字段，再深复制输入并只更新两类 `mcpServers` 字段。
    算法复杂度：时间 O(k)，空间 O(k)，k 为当前与导出配置节点总数。
    应用场景：新账号登录后的 MCP 字段级恢复。
    uuid: CF6B0063-823D-485A-AE5C-D394780DF742
    """
    global_mcp = _object_field(exported, "mcpServers")
    project_mcp = _object_field(exported, "projectMcpServers")
    findings = scan_forbidden_fields(
        {"mcpServers": global_mcp, "projectMcpServers": project_mcp}
    )
    if findings:
        raise ValueError(f"MCP 导出数据包含禁止字段：{', '.join(findings)}")

    merged = deepcopy(current)
    current_global = _object_field(merged, "mcpServers")
    merged["mcpServers"] = _merge_objects(current_global, global_mcp)

    if project_mcp:
        projects = _object_field(merged, "projects")
        for project_path, exported_servers in project_mcp.items():
            if not isinstance(exported_servers, dict):
                raise ValueError(f"项目 MCP 必须是对象：{project_path}")
            project_config = projects.get(project_path, {})
            if not isinstance(project_config, dict):
                raise ValueError(f"项目配置必须是对象：{project_path}")
            project_copy: dict[str, object] = deepcopy(project_config)
            current_servers = _object_field(project_copy, "mcpServers")
            project_copy["mcpServers"] = _merge_objects(
                current_servers,
                exported_servers,
            )
            projects[project_path] = project_copy
        merged["projects"] = projects
    return merged


def merge_desktop_preferences(
    current: dict[str, object],
    exported: dict[str, object],
    *,
    allowed: Set[str],
) -> dict[str, object]:
    """按字段白名单合并一份 Claude Desktop 偏好对象。

    Args:
        current: 新账号当前偏好对象。
        exported: 旧账号导出的已过滤偏好对象。
        allowed: 当前存储明确允许迁移的字段集合。

    Returns:
        保留所有新账号字段并覆盖允许字段后的新对象。

    作用简述：恢复 UI 偏好且不覆盖新账号凭证或设备状态。
    具体逻辑：深复制当前对象，只从 exported 复制 allowed 中存在的键。
    算法复杂度：时间 O(k + n)，空间 O(n)，k 为允许字段数，n 为配置节点数。
    应用场景：Desktop config、窗口状态和 Electron Preferences 恢复。
    uuid: BAA5A341-D0E4-4C08-A655-7F8DE69BF9CF
    """
    merged = deepcopy(current)
    for key in allowed:
        if key in exported:
            merged[key] = deepcopy(exported[key])
    return merged


def _object_field(source: dict[str, object], key: str) -> dict[str, object]:
    """读取可选对象字段并拒绝非对象值。

    Args:
        source: 父 JSON 对象。
        key: 待读取字段名。

    Returns:
        字段缺失时返回空对象，存在时返回深复制对象。

    Raises:
        ValueError: 字段存在但不是对象时抛出。

    作用简述：统一 MCP 合并入口的结构要求。
    具体逻辑：读取字段，检查 dict 类型，然后深复制以避免修改输入。
    算法复杂度：时间 O(k)，空间 O(k)，k 为字段子树节点数。
    应用场景：全局 MCP、项目映射和单个项目配置读取。
    uuid: 7E1BFEF5-0507-4735-947B-16AFDA068051
    """
    value = source.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"{key} 必须是对象")
    return deepcopy(value)


def _merge_objects(
    current: dict[str, object],
    exported: dict[str, Any],
) -> dict[str, object]:
    """以导出字段覆盖同名当前字段并返回新对象。

    Args:
        current: 当前对象。
        exported: 待合并对象。

    Returns:
        合并后的深复制对象。

    作用简述：集中处理 MCP server 映射的浅层字段更新。
    具体逻辑：深复制 current 后调用 update 写入 exported 的深复制。
    算法复杂度：时间 O(k)，空间 O(k)，k 为两个对象节点总数。
    应用场景：全局和项目级 `mcpServers` 合并。
    uuid: 8490A092-28D9-4A19-B2AA-A6EB661BC046
    """
    merged = deepcopy(current)
    merged.update(deepcopy(exported))
    return merged


# endregion｜Field-level merge
#
#
#
#
# region｜Restore errors and validation
# 1--------------------------------------------------｜'Restore errors and validation'｜--------------------------------------------------  #
class MigrationBlocked(RuntimeError):
    """表示恢复或回滚因安全门禁未通过而停止。

    作用简述：区分可修正计划问题与底层文件系统异常。
    具体逻辑：异常文本只包含路径、字段位置和规则，不应包含秘密值。
    算法复杂度：时间 O(1)，空间 O(1)，与单条错误文本长度相关。
    应用场景：blocked 计划、Desktop 运行、目标冲突与回滚冲突。
    uuid: DCD8CBBC-A369-4F07-9E55-F42E63F9F5D1
    """


class PlanHashMismatch(RuntimeError):
    """表示用户确认哈希与当前计划或回执不一致。

    作用简述：阻止执行未经用户审核或执行后被修改的操作集合。
    具体逻辑：由 restore 和 rollback 在任何目标写入前抛出。
    算法复杂度：时间 O(1)，空间 O(1)，与固定哈希长度相关。
    应用场景：计划确认与回滚回执确认。
    uuid: FDCED26A-588D-42BA-BEAC-3CA30D6185F4
    """


def validate_restore_plan(plan: RestorePlan) -> ValidationReport:
    """验证恢复计划的阻断项、路径边界、源文件和预期哈希。

    Args:
        plan: 待执行的恢复计划。

    Returns:
        包含所有阻止性错误和非阻止警告的 ValidationReport。

    作用简述：在任何目标备份或写入前集中执行 fail-closed 检查。
    具体逻辑：检查 blocked、重复目标、根目录边界、source 归属、节点类型和 SHA-256。
    算法复杂度：时间 O(n + b)，空间 O(o)，n 为源总字节数，b 为路径分段数，o 为操作数。
    应用场景：plan 展示和 `apply_restore` 写入门禁。
    uuid: 9B5EF523-D890-4CDF-A959-F9E07537B759
    """
    errors = [f"blocked: {item}" for item in plan.blocked]
    warnings: list[str] = []
    targets: set[str] = set()
    backup_root = plan.backup_root.resolve()
    allowed_roots = (
        plan.target_home.resolve(),
        plan.target_desktop_root.resolve(),
    )
    if not _path_within(plan.target_desktop_root, plan.target_home):
        errors.append("target_desktop_root 必须位于 target_home 内")

    for operation in plan.operations:
        target_key = str(operation.target)
        if target_key in targets:
            errors.append(f"恢复目标重复：{operation.target}")
        targets.add(target_key)

        if not any(
            _lexical_path_within(operation.target, root) for root in allowed_roots
        ):
            errors.append(f"目标路径越界：{operation.target}")
        if operation.action == "skip":
            warnings.append(f"需人工处理：{operation.reason}")
            continue
        if operation.action == "reinstall":
            warnings.append(f"需人工处理：{operation.reason}")
            if operation.source is None or operation.expected_sha256 is None:
                errors.append(f"重装清单缺少 source 或哈希：{operation.target}")
            elif not _lexical_path_within(operation.source, backup_root):
                errors.append(f"重装清单路径越界：{operation.source}")
            elif not operation.source.is_file():
                errors.append(f"重装清单不存在：{operation.source}")
            elif sha256_file(operation.source) != operation.expected_sha256:
                errors.append(f"重装清单哈希不匹配：{operation.source}")
            continue
        if operation.source is None:
            errors.append(f"恢复操作缺少 source：{operation.target}")
            continue
        if operation.action == "create" and (
            operation.target.exists() or operation.target.is_symlink()
        ):
            errors.append(f"创建目标已存在：{operation.target}")
            continue
        if not _lexical_path_within(operation.source, backup_root):
            errors.append(f"恢复源路径越界：{operation.source}")
            continue
        if not operation.source.exists() and not operation.source.is_symlink():
            errors.append(f"恢复源不存在：{operation.source}")
            continue
        if operation.source.is_dir() and not operation.source.is_symlink():
            errors.append(f"恢复源必须是文件或软链接：{operation.source}")
            continue
        if operation.expected_sha256 is None:
            errors.append(f"恢复操作缺少预期哈希：{operation.target}")
            continue
        if sha256_file(operation.source) != operation.expected_sha256:
            errors.append(f"恢复源哈希不匹配：{operation.source}")
        if operation.target.is_dir() and not operation.target.is_symlink():
            errors.append(f"目标类型冲突：{operation.target}")

    return ValidationReport(ok=not errors, errors=errors, warnings=warnings)


def is_claude_desktop_running() -> bool:
    """检查 macOS Claude Desktop 主进程是否正在运行。

    Args:
        None。

    Returns:
        `pgrep -x Claude` 找到进程时返回 True；工具不存在时返回 False。

    作用简述：避免 Desktop 与迁移器并发写入偏好和会话元数据。
    具体逻辑：无 shell 调用 pgrep，并只判断退出码是否为 0。
    算法复杂度：时间 O(p)，空间 O(1)，p 为系统进程数。
    应用场景：包含 Desktop 目标的 `apply_restore` 前置门禁。
    uuid: 42B0CC73-D94A-4AFE-A9C7-9A1169060D50
    """
    try:
        result = subprocess.run(
            ["pgrep", "-x", "Claude"],
            check=False,
            capture_output=True,
        )
    except FileNotFoundError:
        return False
    return result.returncode == 0


def _path_within(path: Path, root: Path) -> bool:
    """判断解析软链接后的路径是否位于允许根目录。

    Args:
        path: 待检查目标路径。
        root: 允许根目录。

    Returns:
        路径等于或位于根目录下时返回 True。

    作用简述：阻止目标借助 `..` 或已有父目录软链接逃逸。
    具体逻辑：对两条路径执行 resolve 后调用 `is_relative_to`。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：恢复目标边界验证和 Desktop 操作识别。
    uuid: F8122E97-2512-4861-A534-3E0D3D2B075C
    """
    return path.resolve().is_relative_to(root.resolve())


def _lexical_path_within(path: Path, root: Path) -> bool:
    """不跟随最终软链接判断源节点是否位于备份根目录。

    Args:
        path: 源文件或软链接路径。
        root: 迁移包根目录。

    Returns:
        源节点父目录解析后位于根目录且文件名非父级分段时返回 True。

    作用简述：允许备份中的合法软链接节点，同时阻止 source 路径越界。
    具体逻辑：解析父目录、拼接文件名，再使用 `is_relative_to`。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：RestorePlan source 安全校验。
    uuid: 505C2793-E25C-4D13-A769-6CF8E535A72B
    """
    lexical = path.parent.resolve() / path.name
    return lexical.is_relative_to(root.resolve())


# endregion｜Restore errors and validation
#
#
#
#
# region｜Restore plan builder
# 1--------------------------------------------------｜'Restore plan builder'｜--------------------------------------------------  #
def build_restore_plan(
    backup_root: Path,
    target_home: Path,
    target_desktop_root: Path,
    path_map: dict[str, str],
) -> RestorePlan:
    """从已导出的迁移包生成只写 staging 的完整恢复计划。

    Args:
        backup_root: 含 manifest、配置与会话分区的迁移包根目录。
        target_home: 已登录新账号的用户 Home。
        target_desktop_root: 新账号 Claude Desktop 数据目录。
        path_map: 用户审核的旧项目路径前缀到新路径前缀映射。

    Returns:
        已写入 `migration-staging/<plan-id>` 且可由哈希确认的 RestorePlan。

    作用简述：把配置合并、会话新主键和所有目标写入冻结为可审核计划。
    具体逻辑：校验 manifest，生成配置/会话暂存文件，收集逐文件操作和 blocked，再写计划、哈希与 diff。
    算法复杂度：时间 O(n)，空间 O(f)，n 为备份与暂存总字节数，f 为文件和会话数。
    应用场景：`claude-account-migration plan`，此阶段不修改新账号目标。
    uuid: F1B89B41-123F-476C-A546-D2A6176DD550
    """
    backup_root = backup_root.expanduser().resolve()
    target_home = target_home.expanduser().resolve()
    target_desktop_root = target_desktop_root.expanduser().resolve()
    if not backup_root.is_dir():
        raise MigrationBlocked(f"备份目录不存在：{backup_root}")
    blocked = _validate_backup_manifest(backup_root)
    effective_path_map = dict(path_map)
    manifest = _load_manifest(backup_root, blocked)
    if manifest is not None and manifest.source_home != target_home:
        effective_path_map.setdefault(str(manifest.source_home), str(target_home))

    staging_root = backup_root / "migration-staging" / str(uuid4())
    staging_root.mkdir(parents=True, mode=0o700)
    operations: list[PlannedOperation] = []
    sessions = []

    _plan_claude_config(
        backup_root,
        target_home,
        operations,
        blocked,
    )
    _plan_mcp(
        backup_root,
        target_home,
        staging_root,
        effective_path_map,
        operations,
        blocked,
    )
    _plan_desktop_preferences(
        backup_root,
        target_desktop_root,
        staging_root,
        operations,
        blocked,
    )
    sessions.extend(
        _plan_sessions(
            backup_root,
            target_home,
            target_desktop_root,
            staging_root,
            effective_path_map,
            operations,
            blocked,
        )
    )

    plugins = backup_root / "config/plugins.json"
    if plugins.is_file():
        operations.append(
            PlannedOperation(
                action="reinstall",
                source=plugins,
                target=target_home / ".claude/plugins",
                expected_sha256=sha256_file(plugins),
                reason="按插件 ID 清单使用官方命令重装，不复制缓存",
            )
        )

    plan = RestorePlan(
        backup_root=backup_root,
        target_home=target_home,
        target_desktop_root=target_desktop_root,
        path_map=effective_path_map,
        sessions=sessions,
        operations=operations,
        blocked=sorted(set(blocked)),
    )
    _write_plan_artifacts(staging_root, plan)
    return plan


def _validate_backup_manifest(backup_root: Path) -> list[str]:
    """校验迁移包 manifest 中每个文件或软链接。

    Args:
        backup_root: 迁移包根目录。

    Returns:
        不含文件内容的阻止项列表。

    作用简述：拒绝缺失、篡改或类型变化的备份包。
    具体逻辑：解析 MigrationManifest，逐项检查路径、节点类型和 SHA-256。
    算法复杂度：时间 O(n)，空间 O(f)，n 为 manifest 文件总字节数，f 为记录数。
    应用场景：恢复计划生成的首个门禁。
    uuid: 1A29069E-E8D6-47C6-8F42-C9CE6F6CED01
    """
    blocked: list[str] = []
    manifest = _load_manifest(backup_root, blocked)
    if manifest is None:
        return blocked
    for record in manifest.files:
        path = backup_root / record.relative_path
        if not path.exists() and not path.is_symlink():
            blocked.append(f"manifest 文件缺失：{record.relative_path}")
            continue
        expected_type = path.is_symlink() if record.kind == "symlink" else path.is_file()
        if not expected_type:
            blocked.append(f"manifest 文件类型变化：{record.relative_path}")
            continue
        if sha256_file(path) != record.sha256:
            blocked.append(f"manifest 文件哈希不匹配：{record.relative_path}")
    recorded = {record.relative_path.as_posix() for record in manifest.files}
    actual: set[str] = set()
    for path in _iter_tree_nodes(backup_root):
        relative = path.relative_to(backup_root)
        if relative.as_posix() == "manifest.json" or relative.parts[0] == "migration-staging":
            continue
        actual.add(relative.as_posix())
    for relative_path in sorted(actual - recorded):
        blocked.append(f"发现 manifest 未记录文件：{relative_path}")
    return blocked


def _load_manifest(
    backup_root: Path,
    blocked: list[str],
) -> MigrationManifest | None:
    """解析 manifest 并把结构错误转换为无敏感值阻止项。

    Args:
        backup_root: 迁移包根目录。
        blocked: 待追加错误的共享列表。

    Returns:
        解析成功的 MigrationManifest，失败时返回 None。

    作用简述：避免计划构建因 manifest 错误直接写入目标或泄露内容。
    具体逻辑：检查文件存在后调用 Pydantic 解析，异常只记录文件级说明。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 manifest 字节数。
    应用场景：manifest 完整性校验和 Home 路径映射生成。
    uuid: 201CF965-EC0A-4408-9368-E7F2B6066A87
    """
    manifest_path = backup_root / "manifest.json"
    if not manifest_path.is_file():
        blocked.append("迁移包缺少 manifest.json")
        return None
    try:
        return MigrationManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
    except ValueError:
        blocked.append("manifest.json 结构无效")
        return None


def _plan_claude_config(
    backup_root: Path,
    target_home: Path,
    operations: list[PlannedOperation],
    blocked: list[str],
) -> None:
    """为全量替换的 Claude Code 配置生成逐文件操作。

    Args:
        backup_root: 迁移包根目录。
        target_home: 新账号用户 Home。
        operations: 待追加计划操作列表。
        blocked: 待追加禁止字段位置的列表。

    Returns:
        None。

    作用简述：恢复 settings、规则、技能、命令和状态栏配置。
    具体逻辑：先扫描 settings 禁止字段，再把 config/claude 树展平为文件/软链接操作。
    算法复杂度：时间 O(n)，空间 O(f)，n 为配置总字节数，f 为节点数。
    应用场景：账号迁移中用户指定的全量配置恢复。
    uuid: 2FD9BA53-0360-4B23-8D33-C54FF7519950
    """
    source_root = backup_root / "config/claude"
    settings = source_root / "settings.json"
    if settings.is_file():
        try:
            findings = scan_forbidden_fields(_read_json_object_file(settings))
        except ValueError:
            blocked.append("config/claude/settings.json 不是有效 JSON 对象")
        else:
            blocked.extend(
                f"config/claude/settings.json:{pointer}" for pointer in findings
            )
    _append_tree_operations(
        source_root,
        target_home / ".claude",
        operations,
        "全量恢复 Claude Code 用户配置",
    )


def _plan_mcp(
    backup_root: Path,
    target_home: Path,
    staging_root: Path,
    path_map: dict[str, str],
    operations: list[PlannedOperation],
    blocked: list[str],
) -> None:
    """生成保留新账号身份的 `.claude.json` MCP 合并操作。

    Args:
        backup_root: 迁移包根目录。
        target_home: 新账号用户 Home。
        staging_root: 当前 plan 暂存目录。
        path_map: 已审核项目路径映射。
        operations: 待追加计划操作列表。
        blocked: 待追加结构/敏感字段阻止项。

    Returns:
        None。

    作用简述：只更新全局和项目 MCP，不覆盖身份、信任或设备字段。
    具体逻辑：读取当前和导出对象，映射项目键，调用 merge_mcp 后写入 staging。
    算法复杂度：时间 O(k)，空间 O(k)，k 为两个配置对象节点总数。
    应用场景：`~/.claude.json` 字段级恢复。
    uuid: 1E0DB7B7-F97E-4B3F-8455-FE3BC5EE3D60
    """
    exported_path = backup_root / "config/mcp.json"
    if not exported_path.is_file():
        return
    target = target_home / ".claude.json"
    try:
        exported = _read_json_object_file(exported_path)
        current = _read_json_object_file(target) if target.is_file() else {}
        if target.is_symlink():
            raise ValueError("目标不得是软链接")
        exported = _map_project_mcp_paths(exported, path_map)
        merge_mcp(current, exported)
    except ValueError:
        blocked.append("config/mcp.json 或目标 .claude.json 结构无效/含禁止字段")
        return
    staged = staging_root / "config/mcp-merge.json"
    _write_merge_patch(staged, "mcp", target, exported)
    operations.append(_planned_merge_operation(staged, target, "字段级合并 MCP"))


def _map_project_mcp_paths(
    exported: dict[str, object],
    path_map: dict[str, str],
) -> dict[str, object]:
    """按用户映射更新导出 MCP 的项目路径键。

    Args:
        exported: 备份包 MCP 对象。
        path_map: 旧项目路径到新项目路径映射。

    Returns:
        不修改输入的 MCP 对象副本。

    Raises:
        ValueError: projectMcpServers 存在但不是对象时抛出。

    作用简述：避免把项目 MCP 重新写回旧项目路径。
    具体逻辑：深复制对象，仅对 projectMcpServers 顶层键执行精确映射。
    算法复杂度：时间 O(p), 空间 O(p)，p 为项目 MCP 数量。
    应用场景：MCP 合并暂存文件生成。
    uuid: 36127EC6-227D-478E-A8C6-98B22FB4AA45
    """
    result = deepcopy(exported)
    projects = result.get("projectMcpServers", {})
    if not isinstance(projects, dict):
        raise ValueError("projectMcpServers 必须是对象")
    result["projectMcpServers"] = {
        path_map.get(str(project), str(project)): servers
        for project, servers in projects.items()
    }
    return result


def _plan_desktop_preferences(
    backup_root: Path,
    target_desktop_root: Path,
    staging_root: Path,
    operations: list[PlannedOperation],
    blocked: list[str],
) -> None:
    """为四类 Desktop 本地偏好生成白名单合并操作。

    Args:
        backup_root: 迁移包根目录。
        target_desktop_root: 新账号 Desktop 数据目录。
        staging_root: 当前 plan 暂存目录。
        operations: 待追加计划操作列表。
        blocked: 待追加结构或禁止字段阻止项。

    Returns:
        None。

    作用简述：恢复 D01-D04 UI 偏好并保留新账号非白名单状态。
    具体逻辑：逐文件解析、扫描导出对象、按各自 allowlist 合并后写入 staging。
    算法复杂度：时间 O(k)，空间 O(k)，k 为四个偏好文件节点总数。
    应用场景：Claude Desktop 本地配置恢复。
    uuid: 3D4636B0-1527-498E-AC21-F7E0622C6A81
    """
    source_root = backup_root / "desktop-preferences"
    policies = {
        "config.json": DESKTOP_CONFIG_FIELDS,
        "window-state.json": DESKTOP_WINDOW_STATE_FIELDS,
        "Preferences": ELECTRON_PREFERENCE_FIELDS,
    }
    for name, allowed in policies.items():
        exported_path = source_root / name
        if not exported_path.is_file():
            continue
        target = target_desktop_root / name
        try:
            exported = _read_json_object_file(exported_path)
            findings = scan_forbidden_fields(exported)
            if findings:
                blocked.extend(f"desktop-preferences/{name}:{item}" for item in findings)
                continue
            current = _read_json_object_file(target) if target.is_file() else {}
            if target.is_symlink():
                raise ValueError("目标不得是软链接")
        except ValueError:
            blocked.append(f"desktop-preferences/{name} 或目标文件结构无效")
            continue
        merge_desktop_preferences(current, exported, allowed=allowed)
        staged = staging_root / "desktop-preferences" / f"{name}.merge.json"
        patch_kind = {
            "config.json": "desktop-config",
            "window-state.json": "desktop-window",
            "Preferences": "electron-preferences",
        }[name]
        _write_merge_patch(staged, patch_kind, target, exported)
        operations.append(
            _planned_merge_operation(staged, target, f"白名单合并 {name}")
        )

    _plan_nested_desktop_preferences(
        source_root,
        target_desktop_root,
        staging_root,
        operations,
        blocked,
    )


def _plan_nested_desktop_preferences(
    source_root: Path,
    target_desktop_root: Path,
    staging_root: Path,
    operations: list[PlannedOperation],
    blocked: list[str],
) -> None:
    """合并 `claude_desktop_config.json.preferences` 白名单字段。

    Args:
        source_root: 迁移包 Desktop 偏好目录。
        target_desktop_root: 新账号 Desktop 数据目录。
        staging_root: 当前 plan 暂存目录。
        operations: 待追加计划操作列表。
        blocked: 待追加结构或禁止字段阻止项。

    Returns:
        None。

    作用简述：保留 Desktop 配置其他新账号字段，仅恢复菜单/侧边栏偏好。
    具体逻辑：分别读取外层对象，验证 preferences 对象并调用通用白名单合并。
    算法复杂度：时间 O(k)，空间 O(k)，k 为配置节点数。
    应用场景：Desktop D03 配置恢复。
    uuid: 7817DF6A-31CE-4584-A955-F925572511F3
    """
    name = "claude_desktop_config.json"
    exported_path = source_root / name
    if not exported_path.is_file():
        return
    target = target_desktop_root / name
    try:
        exported = _read_json_object_file(exported_path)
        current = _read_json_object_file(target) if target.is_file() else {}
        if target.is_symlink():
            raise ValueError("目标不得是软链接")
        exported_preferences = exported.get("preferences", {})
        current_preferences = current.get("preferences", {})
        if not isinstance(exported_preferences, dict) or not isinstance(
            current_preferences,
            dict,
        ):
            raise ValueError("preferences 必须是对象")
        findings = scan_forbidden_fields(exported_preferences)
        if findings:
            blocked.extend(f"desktop-preferences/{name}:{item}" for item in findings)
            return
    except ValueError:
        blocked.append(f"desktop-preferences/{name} 或目标文件结构无效")
        return
    merge_desktop_preferences(
        current_preferences,
        exported_preferences,
        allowed=DESKTOP_PREFERENCE_FIELDS,
    )
    staged = staging_root / "desktop-preferences" / f"{name}.merge.json"
    _write_merge_patch(
        staged,
        "desktop-nested",
        target,
        {"preferences": exported_preferences},
    )
    operations.append(_planned_merge_operation(staged, target, f"白名单合并 {name}"))


def _plan_sessions(
    backup_root: Path,
    target_home: Path,
    target_desktop_root: Path,
    staging_root: Path,
    path_map: dict[str, str],
    operations: list[PlannedOperation],
    blocked: list[str],
) -> list[SessionMapping]:
    """生成 CLI 与 Desktop Code 会话的新主键、暂存文件和恢复操作。

    Args:
        backup_root: 迁移包根目录。
        target_home: 新账号用户 Home。
        target_desktop_root: 新账号 Desktop 数据目录。
        staging_root: 当前 plan 暂存目录。
        path_map: 已审核路径前缀映射。
        operations: 待追加计划操作列表。
        blocked: 待追加目标账号目录解析错误。

    Returns:
        为所有主会话生成的 SessionMapping 列表。

    作用简述：保持纯 CLI/ Desktop 归属，同时重建本地 Session 主键。
    具体逻辑：分类会话，逐条映射/安装 staging，并为 Desktop 另写新 local 元数据。
    算法复杂度：时间 O(n)，空间 O(f)，n 为会话总字节数，f 为会话文件数。
    应用场景：账号迁移恢复计划的历史会话部分。
    uuid: 620B37EA-66B7-4D75-8C44-E35C87129B02
    """
    from claude_migration.sessions import (
        build_session_mapping,
        classify_sessions,
        install_session,
        transform_desktop_metadata,
    )

    try:
        sources = classify_sessions(
            backup_root / "cli-sessions/projects",
            backup_root / "desktop-code-sessions",
        )
    except ValueError:
        blocked.append("CLI/Desktop 会话索引结构无效或存在重复关联")
        return []
    desktop_target_dir = _resolve_desktop_account_dir(target_desktop_root)
    if any(source.kind is SessionKind.DESKTOP for source in sources) and desktop_target_dir is None:
        blocked.append("无法唯一确定新账号 Desktop account/org 目录")

    prepared: list[tuple[SessionSource, SessionMapping, Path]] = []
    for source in sources:
        target_project = (
            target_home
            / ".claude/projects"
            / _mapped_project_directory(source.project_dir.name, path_map)
        )
        try:
            mapping = build_session_mapping(
                source,
                target_project,
                staging_root / "sessions",
                path_map=path_map,
            )
        except ValueError:
            blocked.append("某 Desktop 会话缺少有效 local 元数据")
            continue
        stage_project = staging_root / "sessions/projects" / target_project.name
        mapping = mapping.model_copy(
            update={
                "staging_jsonl": stage_project / f"{mapping.new_cli_id}.jsonl"
            }
        )
        prepared.append((source, mapping, stage_project))

    bridge_id_map = {
        mapping.old_desktop_id: mapping.new_desktop_id
        for _, mapping, _ in prepared
        if mapping.old_desktop_id is not None and mapping.new_desktop_id is not None
    }
    mappings: list[SessionMapping] = []
    planned_memory: set[Path] = set()
    for source, mapping, stage_project in prepared:
        try:
            install_session(source, stage_project, mapping)
        except (OSError, ValueError):
            blocked.append("某 CLI 会话或伴随 JSONL 无法安全转换")
            continue
        mappings.append(mapping)
        operations.append(
            _planned_file_operation(
                mapping.staging_jsonl,
                mapping.target_project_dir / mapping.staging_jsonl.name,
                "恢复 CLI 会话主 JSONL",
            )
        )
        stage_companion = stage_project / mapping.new_cli_id
        _append_tree_operations(
            stage_companion,
            mapping.target_project_dir / mapping.new_cli_id,
            operations,
            "恢复 CLI 会话伴随目录",
        )

        memory = source.project_dir / "memory"
        target_memory = mapping.target_project_dir / "memory"
        if memory.is_dir() and target_memory not in planned_memory:
            _append_tree_operations(
                memory,
                target_memory,
                operations,
                "恢复项目 Auto Memory",
            )
            planned_memory.add(target_memory)

        file_history = backup_root / "cli-sessions/file-history" / mapping.old_cli_id
        _append_tree_operations(
            file_history,
            target_home / ".claude/file-history" / mapping.new_cli_id,
            operations,
            "恢复会话 file-history",
        )

        if source.kind is SessionKind.DESKTOP and desktop_target_dir is not None:
            if source.desktop_metadata is None:
                blocked.append("某 Desktop 会话缺少元数据文件")
                continue
            try:
                transformed = transform_desktop_metadata(
                    source.desktop_metadata,
                    mapping,
                    bridge_id_map=bridge_id_map,
                )
            except ValueError:
                blocked.append("某 Desktop 会话元数据结构无效或含禁止字段")
                continue
            stage_metadata = (
                staging_root / "sessions/desktop" / f"{mapping.new_desktop_id}.json"
            )
            _write_json_file(stage_metadata, transformed)
            operations.append(
                _planned_file_operation(
                    stage_metadata,
                    desktop_target_dir / stage_metadata.name,
                    "恢复 Desktop Code 侧边栏元数据",
                )
            )
    return mappings


def _mapped_project_directory(source_name: str, path_map: dict[str, str]) -> str:
    """根据 cwd 路径映射计算 Claude 项目编码目录名。

    Args:
        source_name: 备份中的项目编码目录名。
        path_map: 旧 cwd 到新 cwd 路径映射。

    Returns:
        命中旧路径编码时返回新路径编码，否则保持源目录名。

    作用简述：路径变化时避免把会话安装到旧 cwd 的编码目录。
    具体逻辑：将路径中的 `/` 替换为 `-`，与 source_name 精确比较。
    算法复杂度：时间 O(p * k)，空间 O(k)，p 为映射数，k 为路径长度。
    应用场景：CLI `/resume` 项目会话目标定位。
    uuid: 063E3F28-258A-4B00-9329-C474F77368C8
    """
    for old_path, new_path in path_map.items():
        if old_path.replace("/", "-") == source_name:
            return new_path.replace("/", "-")
    return source_name


def _resolve_desktop_account_dir(target_desktop_root: Path) -> Path | None:
    """解析新账号唯一的 Desktop account/org 二级目录。

    Args:
        target_desktop_root: 新账号 Claude Desktop 数据目录。

    Returns:
        恰有一个 account/org 目录时返回该路径，否则返回 None。

    作用简述：确保旧 Desktop 元数据只进入当前新账号目录。
    具体逻辑：枚举 `claude-code-sessions/*/*` 的真实目录并要求唯一。
    算法复杂度：时间 O(d)，空间 O(d)，d 为二级目录数。
    应用场景：Desktop Code 侧边栏元数据目标定位。
    uuid: 7E11F684-2283-4392-A372-3BF1C683DC84
    """
    sessions_root = target_desktop_root / "claude-code-sessions"
    if not sessions_root.is_dir():
        return None
    candidates = sorted(
        path
        for account in sessions_root.iterdir()
        if account.is_dir()
        for path in account.iterdir()
        if path.is_dir()
    )
    return candidates[0] if len(candidates) == 1 else None


def _append_tree_operations(
    source_root: Path,
    target_root: Path,
    operations: list[PlannedOperation],
    reason: str,
) -> None:
    """把目录树展平为保留软链接的逐节点计划操作。

    Args:
        source_root: 普通目录、普通文件或软链接源。
        target_root: 对应目标根节点。
        operations: 待追加操作列表。
        reason: 每项操作的人类可读原因。

    Returns:
        None。

    作用简述：使 apply/rollback 只处理可独立哈希的文件和软链接。
    具体逻辑：单节点直接追加；目录用 os.walk 枚举文件和目录软链接且不跟随链接。
    算法复杂度：时间 O(f log f + n)，空间 O(f)，f 为节点数，n 为哈希字节数。
    应用场景：配置、伴随目录、Memory 和 file-history 计划生成。
    uuid: D6719714-D112-4AF6-B3D3-02696C32773A
    """
    if not source_root.exists() and not source_root.is_symlink():
        return
    if source_root.is_symlink() or source_root.is_file():
        operations.append(_planned_file_operation(source_root, target_root, reason))
        return
    for source in _iter_tree_nodes(source_root):
        target = target_root / source.relative_to(source_root)
        operations.append(_planned_file_operation(source, target, reason))


def _iter_tree_nodes(root: Path) -> list[Path]:
    """按相对路径列出目录树内文件和目录软链接。

    Args:
        root: 待遍历真实目录。

    Returns:
        不包含真实目录、不跟随目录软链接的排序 Path 列表。

    作用简述：为计划构建提供与 manifest 一致的节点粒度。
    具体逻辑：os.walk 中摘除软链接目录，合并文件后按相对路径排序。
    算法复杂度：时间 O(f log f)，空间 O(f)，f 为文件与软链接数。
    应用场景：`_append_tree_operations`。
    uuid: A799E96F-4562-476E-86A9-06DDAE759E5D
    """
    nodes: list[Path] = []
    for directory, directory_names, file_names in os.walk(root, followlinks=False):
        parent = Path(directory)
        for name in tuple(directory_names):
            node = parent / name
            if node.is_symlink():
                nodes.append(node)
                directory_names.remove(name)
        nodes.extend(parent / name for name in file_names)
    return sorted(nodes, key=lambda path: path.relative_to(root).as_posix())


def _planned_file_operation(
    source: Path,
    target: Path,
    reason: str,
) -> PlannedOperation:
    """为一个普通文件或软链接创建带预期哈希的计划操作。

    Args:
        source: 备份包或 staging 中的源节点。
        target: 新账号目标节点。
        reason: 操作目的说明。

    Returns:
        action 按目标是否存在选择 copy/create 的 PlannedOperation。

    作用简述：统一所有可执行文件操作的哈希与动作类型。
    具体逻辑：重算 source 哈希，目标存在用 copy，不存在用 create。
    算法复杂度：时间 O(n)，空间 O(1)，n 为源文件或链接目标字节数。
    应用场景：配置、会话与 Desktop 元数据计划构建。
    uuid: 114993AE-20A9-4623-BB68-3CB98C6F6825
    """
    action: Literal["copy", "create"] = (
        "copy" if target.exists() or target.is_symlink() else "create"
    )
    return PlannedOperation(
        action=action,
        source=source,
        target=target,
        expected_sha256=sha256_file(source),
        reason=reason,
    )


def _planned_merge_operation(
    source: Path,
    target: Path,
    reason: str,
) -> PlannedOperation:
    """为脱敏字段级补丁创建 merge 计划操作。

    Args:
        source: staging 中不含新账号值的合并补丁。
        target: 新账号现有或待创建的配置文件。
        reason: 操作目的说明。

    Returns:
        带补丁 SHA-256 的 PlannedOperation。

    作用简述：区分原样复制与执行时内存合并。
    具体逻辑：固定 action=merge，并以补丁内容而非新账号配置计算预期哈希。
    算法复杂度：时间 O(n)，空间 O(1)，n 为补丁文件字节数。
    应用场景：MCP 与四类 Desktop 偏好恢复计划。
    uuid: 4933E97D-49F7-4339-9C7E-5262B2823D1D
    """
    return PlannedOperation(
        action="merge",
        source=source,
        target=target,
        expected_sha256=sha256_file(source),
        reason=reason,
    )


def _read_json_object_file(path: Path) -> dict[str, object]:
    """读取并确认配置 JSON 根节点为对象。

    Args:
        path: JSON 文件路径。

    Returns:
        解析后的字符串键对象。

    Raises:
        ValueError: JSON 无效或根节点不是对象时抛出。

    作用简述：统一计划构建阶段的配置结构输入。
    具体逻辑：UTF-8 读取、json.loads 后检查 dict 类型。
    算法复杂度：时间 O(n)，空间 O(n)，n 为文件字节数。
    应用场景：settings、MCP 与 Desktop 偏好合并。
    uuid: 6819A6DF-9103-46F4-96BE-583B0E8B20DB
    """
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"JSON 无效：{path}") from error
    if not isinstance(value, dict):
        raise ValueError(f"JSON 根节点必须是对象：{path}")
    return value


def _write_json_file(path: Path, value: object) -> None:
    """以稳定 JSON 格式写入 plan 暂存文件。

    Args:
        path: staging 中的目标文件。
        value: JSON 兼容值。

    Returns:
        None。

    作用简述：让计划哈希、diff 和目标文件内容可重复审核。
    具体逻辑：创建私有父目录并以排序、缩进 UTF-8 JSON 写入。
    算法复杂度：时间 O(n log n)，空间 O(n)，n 为 JSON 节点数。
    应用场景：MCP、Desktop 偏好、Desktop 会话和 restore-plan 写入。
    uuid: 3A82ED93-FB1D-4CF0-A97F-B10C8EA5E84A
    """
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(path, 0o600)


def _write_merge_patch(
    path: Path,
    kind: str,
    target: Path,
    exported: dict[str, object],
) -> None:
    """写入不包含新账号配置值的字段级合并补丁。

    Args:
        path: staging 中的补丁文件。
        kind: 固定的 MCP 或 Desktop 合并策略名称。
        target: 实际执行时的目标配置文件。
        exported: 旧备份中经过白名单/脱敏的允许字段。

    Returns:
        None。

    Raises:
        ValueError: 目标是软链接时抛出，避免读取链接外配置。

    作用简述：避免把新账号身份、Token 或设备状态写入旧备份 staging。
    具体逻辑：只记录策略、目标当前文件哈希和旧侧允许字段，不序列化当前对象。
    算法复杂度：时间 O(n)，空间 O(n)，n 为导出允许字段字节数。
    应用场景：MCP 与 Desktop 偏好 plan 暂存。
    uuid: 29F972BA-A543-48EA-B1F0-CB76D0D446D5
    """
    if target.is_symlink():
        raise ValueError(f"字段合并目标不得是软链接：{target}")
    expected_current = sha256_file(target) if target.is_file() else None
    _write_json_file(
        path,
        {
            "schemaVersion": 1,
            "kind": kind,
            "expectedCurrentSha256": expected_current,
            "exported": exported,
        },
    )


def _write_plan_artifacts(staging_root: Path, plan: RestorePlan) -> None:
    """写入恢复计划、确认哈希和人类可读 diff。

    Args:
        staging_root: 当前 plan 的唯一暂存目录。
        plan: 已完成操作收集与 blocked 汇总的 RestorePlan。

    Returns:
        None。

    作用简述：为用户审核和后续 CLI restore 提供固定输入文件。
    具体逻辑：写 Pydantic JSON、单行 SHA-256 和按操作列出的 Markdown 报告。
    算法复杂度：时间 O(o + n)，空间 O(o + n)，o 为操作数，n 为计划 JSON 字节数。
    应用场景：`plan` 命令交付物生成。
    uuid: 7F90C214-8F44-4401-B1EE-AF34A22FD279
    """
    plan_path = staging_root / "restore-plan.json"
    plan_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    (staging_root / "restore-plan.sha256").write_text(
        f"{plan.sha256()}\n",
        encoding="utf-8",
    )
    report_lines = ["# 恢复计划差异", "", "## 阻止项", ""]
    report_lines.extend(f"- {item}" for item in plan.blocked)
    if not plan.blocked:
        report_lines.append("- 无")
    report_lines.extend(["", "## 操作", ""])
    report_lines.extend(
        f"- {operation.action}: `{operation.target}` — {operation.reason}"
        for operation in plan.operations
    )
    report_path = staging_root / "reports/diff.md"
    report_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    for path in (
        plan_path,
        staging_root / "restore-plan.sha256",
        report_path,
    ):
        os.chmod(path, 0o600)


# endregion｜Restore plan builder
#
#
#
#
# region｜Apply, verify and rollback
# 1--------------------------------------------------｜'Apply, verify and rollback'｜--------------------------------------------------  #
def apply_restore(plan: RestorePlan, confirmed_sha256: str) -> RestoreReceipt:
    """在计划哈希确认后备份目标并原子执行恢复操作。

    Args:
        plan: 已生成并展示给用户的恢复计划。
        confirmed_sha256: 用户明确确认的计划 SHA-256。

    Returns:
        包含已执行操作、目标备份和前后哈希的 RestoreReceipt。

    Raises:
        PlanHashMismatch: 确认哈希与当前计划不一致时抛出。
        MigrationBlocked: 计划校验失败或 Desktop 仍在运行时抛出。
        OSError: 文件写入失败且自动回滚完成后重新抛出。

    作用简述：把恢复变成可审核、可校验、失败可撤销的事务式流程。
    具体逻辑：校验计划，备份每个既有目标，以同目录临时节点 + os.replace 写入并记录哈希。
    算法复杂度：时间 O(n)，空间 O(n)，n 为备份与恢复文件总字节数。
    应用场景：`claude-account-migration restore`。
    uuid: 4608585E-8E26-408C-B090-4B7090152D00
    """
    if plan.sha256() != confirmed_sha256:
        raise PlanHashMismatch("计划 SHA-256 与确认值不一致")
    validation = validate_restore_plan(plan)
    if not validation.ok:
        raise MigrationBlocked("；".join(validation.errors))
    desktop_operations = [
        operation
        for operation in plan.operations
        if operation.action not in {"skip", "reinstall"}
        and _lexical_path_within(operation.target, plan.target_desktop_root)
    ]
    if desktop_operations and is_claude_desktop_running():
        raise MigrationBlocked("Claude Desktop 仍在运行，已阻止实际恢复")

    target_backup_root = (
        plan.target_home / ".claude-migration-backup" / str(uuid4())
    )
    target_backup_root.mkdir(parents=True, mode=0o700)
    before_hashes: dict[str, str] = {}
    after_hashes: dict[str, str] = {}
    completed: list[PlannedOperation] = []
    try:
        for operation in plan.operations:
            if operation.action in {"skip", "reinstall"}:
                completed.append(operation)
                continue
            if operation.source is None:
                raise OSError(f"恢复操作缺少 source：{operation.target}")
            target_key = str(operation.target)
            if operation.target.exists() or operation.target.is_symlink():
                before_hashes[target_key] = sha256_file(operation.target)
                _copy_node(
                    operation.target,
                    _receipt_backup_path(target_backup_root, operation.target),
                )
            if operation.action == "merge":
                _atomic_apply_merge_patch(operation.source, operation.target)
            else:
                _atomic_replace_node(operation.source, operation.target)
            completed.append(operation)
            after_hashes[target_key] = sha256_file(operation.target)
    except Exception:
        partial_receipt = RestoreReceipt(
            plan_sha256=plan.sha256(),
            target_backup_root=target_backup_root,
            operations=completed,
            before_hashes=before_hashes,
            after_hashes=after_hashes,
        )
        _rollback_without_confirmation(partial_receipt, check_after=False)
        raise

    return RestoreReceipt(
        plan_sha256=plan.sha256(),
        target_backup_root=target_backup_root,
        operations=completed,
        before_hashes=before_hashes,
        after_hashes=after_hashes,
    )


def verify_restore(receipt: RestoreReceipt) -> VerificationReport:
    """校验恢复后目标哈希、JSON 可解析性和 Desktop/CLI 关联。

    Args:
        receipt: `apply_restore` 返回的恢复回执。

    Returns:
        包含阻止错误和 UI 验收提醒的 VerificationReport。

    作用简述：以回执记录为唯一依据检查恢复结果是否仍完整。
    具体逻辑：重算 after 哈希，解析 JSON/JSONL，校验 persistedOutputPath 与 Desktop cliSessionId。
    算法复杂度：时间 O(n)，空间 O(f)，n 为目标总字节数，f 为操作数。
    应用场景：恢复后机器验收和 UI 验收前门禁。
    uuid: 81769347-C858-4F44-B6CC-4917ED86411E
    """
    errors: list[str] = []
    restored_cli_ids = {
        operation.target.stem
        for operation in receipt.operations
        if operation.target.suffix == ".jsonl"
    }
    for target_text, expected_hash in receipt.after_hashes.items():
        target = Path(target_text)
        if not target.exists() and not target.is_symlink():
            errors.append(f"恢复目标缺失：{target}")
            continue
        if sha256_file(target) != expected_hash:
            errors.append(f"恢复目标哈希不匹配：{target}")
            continue
        if target.is_symlink():
            continue
        if target.suffix == ".jsonl":
            errors.extend(_verify_jsonl(target))
        elif target.suffix == ".json" or target.name == "Preferences":
            errors.extend(_verify_json_file(target, restored_cli_ids))

    return VerificationReport(
        ok=not errors,
        errors=errors,
        warnings=["请在 CLI /resume 与 Claude Desktop 侧边栏完成 UI 验收"],
    )


def rollback_restore(
    receipt: RestoreReceipt,
    confirmed_sha256: str,
) -> None:
    """在回执哈希确认且目标未再变化时撤销恢复。

    Args:
        receipt: 待撤销恢复的完整回执。
        confirmed_sha256: 用户明确确认的回执 SHA-256。

    Returns:
        None。

    Raises:
        PlanHashMismatch: 确认哈希与回执不一致时抛出。
        MigrationBlocked: 任一恢复后目标已被修改或备份损坏时抛出。

    作用简述：精确恢复旧文件并移除恢复前不存在的新文件。
    具体逻辑：先校验全部 after 哈希，再逆序恢复目标备份，最后清理本次备份目录。
    算法复杂度：时间 O(n)，空间 O(1)，n 为校验与恢复文件总字节数。
    应用场景：恢复验收失败或用户决定撤销时。
    uuid: 60D1A096-6105-4628-A48E-0E7EA53AC916
    """
    if receipt.sha256() != confirmed_sha256:
        raise PlanHashMismatch("回执 SHA-256 与确认值不一致")
    _rollback_without_confirmation(receipt, check_after=True)


def _rollback_without_confirmation(
    receipt: RestoreReceipt,
    *,
    check_after: bool,
) -> None:
    """执行内部或已确认回滚的共享文件操作。

    Args:
        receipt: 恢复回执或失败过程中构造的部分回执。
        check_after: 是否要求目标仍匹配恢复后的哈希。

    Returns:
        None。

    Raises:
        MigrationBlocked: 目标在恢复后被修改或旧备份哈希不匹配时抛出。

    作用简述：支持手动安全回滚和 apply 失败后的自动回滚。
    具体逻辑：可选预检所有 after 哈希，逆序恢复/删除，验证 before 哈希并清理备份。
    算法复杂度：时间 O(n)，空间 O(1)，n 为回滚文件总字节数。
    应用场景：`rollback_restore` 和 `apply_restore` 异常处理。
    uuid: 4A01AE45-1394-460C-855F-AE2517EB645C
    """
    _validate_receipt_scope(receipt)
    if check_after:
        for target_text, expected_hash in receipt.after_hashes.items():
            target = Path(target_text)
            if (
                (not target.exists() and not target.is_symlink())
                or sha256_file(target) != expected_hash
            ):
                raise MigrationBlocked(f"恢复后又被修改，拒绝回滚覆盖：{target}")

    for operation in receipt.operations:
        target_key = str(operation.target)
        if target_key not in receipt.before_hashes:
            continue
        backup = _receipt_backup_path(receipt.target_backup_root, operation.target)
        if (
            (not backup.exists() and not backup.is_symlink())
            or sha256_file(backup) != receipt.before_hashes[target_key]
        ):
            raise MigrationBlocked(f"回滚备份缺失或哈希不匹配：{operation.target}")

    for operation in reversed(receipt.operations):
        if operation.action in {"skip", "reinstall"}:
            continue
        target = operation.target
        target_key = str(target)
        if target_key in receipt.before_hashes:
            backup = _receipt_backup_path(receipt.target_backup_root, target)
            _atomic_replace_node(backup, target)
        elif target.exists() or target.is_symlink():
            if target.is_dir() and not target.is_symlink():
                raise MigrationBlocked(f"回滚目标意外变为目录：{target}")
            target.unlink()

    for target_text, expected_hash in receipt.before_hashes.items():
        target = Path(target_text)
        if sha256_file(target) != expected_hash:
            raise MigrationBlocked(f"回滚后哈希不匹配：{target}")
    _remove_receipt_backup(receipt.target_backup_root)


def _validate_receipt_scope(receipt: RestoreReceipt) -> None:
    """验证回执备份目录形状和所有可写目标范围。

    Args:
        receipt: 待用于回滚的回执。

    Returns:
        None。

    Raises:
        MigrationBlocked: 备份目录不是预期 UUID 子目录或目标越出推导 Home 时抛出。

    作用简述：防止被篡改但重新确认哈希的回执删除或覆盖任意路径。
    具体逻辑：要求 `.claude-migration-backup/<UUID>` 结构，并将其上级 Home 作为唯一目标根。
    算法复杂度：时间 O(o * p)，空间 O(p)，o 为操作数，p 为路径分段数。
    应用场景：手动回滚和 apply 失败后的内部回滚。
    uuid: B361562A-1E5F-41CD-9BA8-D7224938AD0C
    """
    backup_root = receipt.target_backup_root
    if (
        not backup_root.is_absolute()
        or backup_root.parent.name != ".claude-migration-backup"
        or not _is_uuid_text(backup_root.name)
    ):
        raise MigrationBlocked("回执 target_backup_root 不符合安全目录结构")
    target_home = backup_root.parent.parent.resolve()
    for operation in receipt.operations:
        if operation.action in {"skip", "reinstall"}:
            continue
        if not _lexical_path_within(operation.target, target_home):
            raise MigrationBlocked(f"回执目标路径越界：{operation.target}")


def _is_uuid_text(value: str) -> bool:
    """判断字符串是否为规范 UUID 文本。

    Args:
        value: 待检查目录名。

    Returns:
        可由 UUID 解析且与规范小写文本相同则返回 True。

    作用简述：限制回执备份删除目标为 apply 生成的单一 UUID 目录。
    具体逻辑：调用 UUID 构造器，解析失败返回 False。
    算法复杂度：时间 O(1)，空间 O(1)，UUID 文本长度固定。
    应用场景：回滚 destructive cleanup 前的精确目标验证。
    uuid: 65A38010-AE4D-4B4D-A91C-0197B6F40888
    """
    try:
        return str(UUID(value)) == value.lower()
    except ValueError:
        return False


def _copy_node(source: Path, target: Path) -> None:
    """保留软链接语义复制一个文件系统节点。

    Args:
        source: 普通文件或软链接源节点。
        target: 目标备份节点。

    Returns:
        None。

    作用简述：创建回滚所需的恢复前目标副本。
    具体逻辑：软链接用 readlink/symlink 重建，普通文件用 copy2。
    算法复杂度：时间 O(n)，空间 O(1)，n 为文件或链接目标字节数。
    应用场景：`apply_restore` 的逐目标备份。
    uuid: 92DBCE0D-C9BF-4267-B484-0803D613E372
    """
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if source.is_symlink():
        target.symlink_to(os.readlink(source))
    else:
        shutil.copy2(source, target, follow_symlinks=False)


def _atomic_replace_node(source: Path, target: Path) -> None:
    """用同目录临时节点原子替换普通文件或软链接。

    Args:
        source: 已验证哈希的普通文件或软链接。
        target: 恢复目标路径。

    Returns:
        None。

    作用简述：避免进程中断留下半写文件。
    具体逻辑：在目标目录复制临时节点，使用 os.replace 原子发布，异常时清理临时节点。
    算法复杂度：时间 O(n)，空间 O(n)，n 为源文件或链接目标字节数。
    应用场景：恢复写入和回滚恢复旧目标。
    uuid: 271C5DE1-F1FE-4C7B-B767-C33E7C4B8F96
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.parent / f".{target.name}.{uuid4()}.partial"
    try:
        _copy_node(source, partial)
        os.replace(partial, target)
    finally:
        if partial.exists() or partial.is_symlink():
            partial.unlink()


def _atomic_apply_merge_patch(source: Path, target: Path) -> None:
    """在内存中合并脱敏补丁并原子写入新账号配置。

    Args:
        source: staging 中的字段级合并补丁。
        target: 新账号 MCP 或 Desktop 配置文件。

    Returns:
        None。

    Raises:
        MigrationBlocked: 目标自 plan 后变化、补丁结构无效或目标是软链接时抛出。

    作用简述：让新账号身份和凭证只存在于目标侧，不落入旧备份 staging。
    具体逻辑：校验目标当前哈希，按固定 kind 合并允许字段，写同目录临时 JSON 后 os.replace。
    算法复杂度：时间 O(n)，空间 O(n)，n 为当前配置与补丁节点总数。
    应用场景：apply 阶段执行 MCP 与 Desktop 偏好 merge 操作。
    uuid: 0614C8E6-9F43-4A7D-9D10-37BF7E648D46
    """
    if target.is_symlink():
        raise MigrationBlocked(f"字段合并目标不得是软链接：{target}")
    try:
        patch = _read_json_object_file(source)
        merged = _render_merge_patch(patch, target)
    except ValueError as error:
        raise MigrationBlocked("字段合并补丁或目标配置结构无效") from error

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.parent / f".{target.name}.{uuid4()}.partial"
    try:
        partial.write_text(
            json.dumps(merged, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.chmod(partial, 0o600)
        os.replace(partial, target)
    finally:
        if partial.exists() or partial.is_symlink():
            partial.unlink()


def _render_merge_patch(
    patch: dict[str, object],
    target: Path,
) -> dict[str, object]:
    """校验目标版本并按固定策略渲染字段级合并结果。

    Args:
        patch: 已解析的脱敏合并补丁。
        target: 新账号当前配置文件。

    Returns:
        仅在内存中存在的完整目标配置对象。

    Raises:
        ValueError: schema/kind/字段类型无效或目标哈希已变化时抛出。

    作用简述：把安全补丁转换为最终文件而不持久化新账号原值到备份。
    具体逻辑：验证固定 schema 与当前哈希，再调用 MCP 或 Desktop 白名单合并器。
    算法复杂度：时间 O(n)，空间 O(n)，n 为当前配置和导出字段节点总数。
    应用场景：`_atomic_apply_merge_patch` 写入前渲染。
    uuid: 95DC64A5-779B-4147-9A3F-A7531E2FF852
    """
    if patch.get("schemaVersion") != 1:
        raise ValueError("不支持的合并补丁 schema")
    kind = patch.get("kind")
    expected_current = patch.get("expectedCurrentSha256")
    if expected_current is not None and not isinstance(expected_current, str):
        raise ValueError("expectedCurrentSha256 必须是字符串或 null")
    actual_current = sha256_file(target) if target.is_file() else None
    if actual_current != expected_current:
        raise ValueError("目标配置自 plan 后已变化")
    exported = patch.get("exported")
    if not isinstance(exported, dict):
        raise ValueError("exported 必须是对象")
    current = _read_json_object_file(target) if target.is_file() else {}

    if kind == "mcp":
        return merge_mcp(current, exported)
    policies = {
        "desktop-config": DESKTOP_CONFIG_FIELDS,
        "desktop-window": DESKTOP_WINDOW_STATE_FIELDS,
        "electron-preferences": ELECTRON_PREFERENCE_FIELDS,
    }
    if isinstance(kind, str) and kind in policies:
        return merge_desktop_preferences(current, exported, allowed=policies[kind])
    if kind == "desktop-nested":
        exported_preferences = exported.get("preferences")
        current_preferences = current.get("preferences", {})
        if not isinstance(exported_preferences, dict) or not isinstance(
            current_preferences,
            dict,
        ):
            raise ValueError("preferences 必须是对象")
        merged = deepcopy(current)
        merged["preferences"] = merge_desktop_preferences(
            current_preferences,
            exported_preferences,
            allowed=DESKTOP_PREFERENCE_FIELDS,
        )
        return merged
    raise ValueError("未知合并补丁 kind")


def _receipt_backup_path(backup_root: Path, target: Path) -> Path:
    """将绝对目标路径映射到本次回执备份目录。

    Args:
        backup_root: 本次恢复的私有备份根目录。
        target: 被恢复操作修改的绝对目标路径。

    Returns:
        `targets/` 下保留原绝对路径分段的备份路径。

    作用简述：无需额外映射表即可由操作目标定位旧副本。
    具体逻辑：移除 POSIX 根分段后拼接到固定 targets 目录。
    算法复杂度：时间 O(p)，空间 O(p)，p 为目标路径分段数。
    应用场景：目标备份、回滚读取和哈希验证。
    uuid: C37414B2-098B-4E87-8D97-0C0043BA2D25
    """
    parts = target.absolute().parts
    relative_parts = parts[1:] if target.is_absolute() else parts
    return backup_root / "targets" / Path(*relative_parts)


def _remove_receipt_backup(backup_root: Path) -> None:
    """在回滚成功后清理本次目标备份及空父目录。

    Args:
        backup_root: 本次恢复的精确 UUID 备份目录。

    Returns:
        None。

    作用简述：使完整回滚后的目标 Home 文件树恢复到初始状态。
    具体逻辑：只删除精确回执目录；父目录为空时再删除一级父目录。
    算法复杂度：时间 O(n)，空间 O(d)，n 为备份节点数，d 为目录深度。
    应用场景：手动回滚和失败自动回滚完成后。
    uuid: 2451AA70-47F8-4542-9225-0B10D93019D9
    """
    if backup_root.is_dir():
        shutil.rmtree(backup_root)
    parent = backup_root.parent
    if parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()


def _verify_jsonl(path: Path) -> list[str]:
    """验证 JSONL 可解析并检查 persistedOutputPath 存在。

    Args:
        path: 恢复后的主会话或 Subagent JSONL。

    Returns:
        当前文件的解析和路径引用错误。

    作用简述：检测哈希正确但结构或外部工具结果引用失效的会话。
    具体逻辑：逐行解析对象，递归提取 persistedOutputPath 并检查绝对路径。
    算法复杂度：时间 O(n)，空间 O(k)，n 为文件字节数，k 为单行节点数。
    应用场景：`verify_restore` 的 CLI 会话检查。
    uuid: 17B58BD8-97DA-4D07-9FF5-BF86BB82B4A7
    """
    errors: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"JSONL 无法解析：{path}:{line_number}")
            continue
        if not isinstance(value, dict):
            errors.append(f"JSONL 行不是对象：{path}:{line_number}")
            continue
        for output_path in _find_string_fields(value, "persistedOutputPath"):
            candidate = Path(output_path)
            if candidate.is_absolute() and not candidate.exists():
                errors.append(f"persistedOutputPath 不存在：{candidate}")
    return errors


def _verify_json_file(path: Path, restored_cli_ids: set[str]) -> list[str]:
    """验证 JSON 可解析以及 Desktop local 元数据指向已恢复 CLI ID。

    Args:
        path: 恢复后的 JSON 或 Electron Preferences 文件。
        restored_cli_ids: 本次恢复操作中的 JSONL 文件名集合。

    Returns:
        当前文件的解析和关联错误。

    作用简述：检测损坏配置和 Desktop 侧边栏孤儿记录。
    具体逻辑：解析对象；仅对 claude-code-sessions 下 local_*.json 校验 cliSessionId。
    算法复杂度：时间 O(n)，空间 O(n)，n 为 JSON 文件字节数。
    应用场景：`verify_restore` 的配置与 Desktop 元数据检查。
    uuid: 96732138-263C-4422-92AE-7FF605853B48
    """
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return [f"JSON 无法解析：{path}"]
    if (
        path.name.startswith("local_")
        and "claude-code-sessions" in path.parts
        and isinstance(value, dict)
    ):
        cli_session_id = value.get("cliSessionId")
        if not isinstance(cli_session_id, str) or cli_session_id not in restored_cli_ids:
            return [f"Desktop cliSessionId 未关联本次恢复 JSONL：{path}"]
    return []


def _find_string_fields(value: object, field: str) -> list[str]:
    """递归收集 JSON 中指定字段名的字符串值。

    Args:
        value: 待遍历 JSON 兼容值。
        field: 待收集字段名。

    Returns:
        所有匹配字段的字符串值列表。

    作用简述：复用会话外部路径引用检查。
    具体逻辑：对象收集同名字符串并递归值，数组递归元素，标量忽略。
    算法复杂度：时间 O(k)，空间 O(k)，k 为 JSON 节点数。
    应用场景：JSONL persistedOutputPath 和后续引用校验。
    uuid: B1DF9224-AB5D-445E-BCB1-A9B1D7C4DBCC
    """
    if isinstance(value, dict):
        found = [value[field]] if isinstance(value.get(field), str) else []
        for nested in value.values():
            found.extend(_find_string_fields(nested, field))
        return found
    if isinstance(value, list):
        found = []
        for nested in value:
            found.extend(_find_string_fields(nested, field))
        return found
    return []


# endregion｜Apply, verify and rollback
