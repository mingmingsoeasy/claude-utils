"""Claude 本地配置、CLI 会话与 Desktop Code 会话的安全导出器。"""

import hashlib
import json
import os
import shutil
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from claude_migration.models import AuditReport, FileRecord, MigrationManifest
from claude_migration.policy import (
    CLAUDE_CONFIG_NAMES,
    CLAUDE_RUNTIME_NAMES,
    CLAUDE_SESSION_NAMES,
    DESKTOP_CONFIG_FIELDS,
    DESKTOP_EXCLUDED_NAMES,
    DESKTOP_PREFERENCE_FIELDS,
    DESKTOP_WINDOW_STATE_FIELDS,
    ELECTRON_PREFERENCE_FIELDS,
    is_sensitive_key,
)


# region｜Public export workflow
# 1--------------------------------------------------｜'Public export workflow'｜--------------------------------------------------  #
def audit_source(source_home: Path, desktop_root: Path) -> AuditReport:
    """盘点 Claude 源数据并按迁移策略分类。

    Args:
        source_home: 包含 `.claude` 和 `.claude.json` 的用户主目录。
        desktop_root: Claude Desktop 的 Application Support 目录。

    Returns:
        不含配置值的包含、排除、告警和阻断报告。

    作用简述：在任何写入前明确备份边界。
    具体逻辑：检查白名单源、运行态黑名单和 Desktop 会话/偏好文件是否存在。
    算法复杂度：时间 O(c + r + d)，空间 O(c + r + d)，对应三类策略项数量。
    应用场景：`export_backup` 的前置审计和 CLI `audit` 命令。
    uuid: 9DA0E5E8-3650-49A4-9857-B7F438ECE311
    """
    report = AuditReport()
    claude_root = source_home / ".claude"
    if not source_home.is_dir():
        report.blocked.append(f"源 Home 不存在：{source_home}")
        return report

    for name in CLAUDE_CONFIG_NAMES:
        _record_existing(report.included, claude_root / name)
    for name in CLAUDE_SESSION_NAMES:
        _record_existing(report.included, claude_root / name)
    for name in CLAUDE_RUNTIME_NAMES:
        _record_existing(report.excluded, claude_root / name)

    claude_json = source_home / ".claude.json"
    _record_existing(report.included, claude_json)

    if desktop_root.is_dir():
        _record_existing(report.included, desktop_root / "claude-code-sessions")
        for name in (
            "config.json",
            "window-state.json",
            "claude_desktop_config.json",
            "Preferences",
        ):
            _record_existing(report.included, desktop_root / name)
        for name in DESKTOP_EXCLUDED_NAMES:
            _record_existing(report.excluded, desktop_root / name)
    else:
        report.warnings.append(f"Claude Desktop 数据目录不存在：{desktop_root}")

    if not claude_root.is_dir():
        report.warnings.append(f"Claude Code 数据目录不存在：{claude_root}")
    return report


def export_backup(source_home: Path, desktop_root: Path, output_parent: Path) -> Path:
    """原子导出账号关联最小化的 Claude 迁移包。

    Args:
        source_home: 待读取的用户主目录。
        desktop_root: 待读取的 Claude Desktop 数据目录。
        output_parent: 最终备份目录的父目录。

    Returns:
        已校验并完成原子改名的备份包路径。

    Raises:
        ValueError: 输出目录位于 Claude 源目录内，或审计存在阻断项时抛出。
        FileExistsError: 同秒命名的临时或最终备份目录已存在时抛出。
        OSError: 复制、校验或原子改名失败时抛出，并保留 `.partial`。

    作用简述：只导出允许的配置、会话和脱敏元数据。
    具体逻辑：审计源数据，写入 0700 临时目录，生成并验证 manifest，最后原子改名。
    算法复杂度：时间 O(n)，空间 O(f)，n 为总文件字节数，f 为文件数量。
    应用场景：退出旧账号后、清理本地数据前生成可恢复备份。
    uuid: C15A913D-5331-45D5-B267-B5F8D4A8410D
    """
    source_home = source_home.expanduser()
    desktop_root = desktop_root.expanduser()
    output_parent = output_parent.expanduser()
    _validate_output_location(source_home, desktop_root, output_parent)

    report = audit_source(source_home, desktop_root)
    if report.blocked:
        raise ValueError("；".join(report.blocked))

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    final_root = output_parent / f"claude-backup-{timestamp}"
    partial_root = output_parent / f"claude-backup-{timestamp}.partial"
    output_parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if final_root.exists() or partial_root.exists():
        raise FileExistsError(f"备份目录已存在：{final_root}")
    partial_root.mkdir(mode=0o700)

    _create_layout(partial_root)
    _export_claude_config(source_home, partial_root)
    _export_cli_sessions(source_home, partial_root)
    _export_desktop_sessions(desktop_root, partial_root)
    _export_desktop_preferences(desktop_root, partial_root)
    _write_json(partial_root / "config/mcp.json", _export_mcp(source_home))
    _write_json(partial_root / "config/plugins.json", _export_plugins(source_home))
    _write_json(partial_root / "reports/audit.json", report.model_dump(mode="json"))
    source_versions = {"migrationTool": "claude-migration/0.1.0"}
    _write_json(
        partial_root / "source-version.json",
        {"schemaVersion": 1, "versions": source_versions},
    )
    _restrict_directory_modes(partial_root)

    records = _build_file_records(partial_root)
    manifest = MigrationManifest(
        created_at=datetime.now(UTC),
        source_home=source_home,
        source_versions=source_versions,
        files=records,
        warnings=report.warnings,
    )
    _verify_records(partial_root, records)
    (partial_root / "manifest.json").write_text(
        manifest.model_dump_json(indent=2),
        encoding="utf-8",
    )
    os.chmod(partial_root / "manifest.json", 0o600)
    partial_root.replace(final_root)
    return final_root


def sha256_file(path: Path) -> str:
    """计算普通文件内容或软链接目标的 SHA-256。

    Args:
        path: 待计算哈希的普通文件或软链接。

    Returns:
        64 位小写十六进制 SHA-256。

    Raises:
        OSError: 路径无法读取或不是支持的文件类型时抛出。

    作用简述：为 manifest 构建和恢复前校验提供统一哈希语义。
    具体逻辑：软链接哈希其原始目标字符串，普通文件按 1 MiB 分块读取。
    算法复杂度：时间 O(n)，空间 O(1)，n 为文件或链接目标字节数。
    应用场景：导出完整性记录、备份验证和恢复收据。
    uuid: 64236B31-48F6-4858-9830-F43EE74B8E8C
    """
    digest = hashlib.sha256()
    if path.is_symlink():
        digest.update(os.readlink(path).encode())
        return digest.hexdigest()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_hashes(root: Path) -> dict[str, str]:
    """计算目录内所有普通文件与软链接的相对路径哈希表。

    Args:
        root: 待遍历目录。

    Returns:
        按相对 POSIX 路径排序构造的 SHA-256 映射。

    作用简述：快速比较导出前后或恢复前后的文件树内容。
    具体逻辑：不跟随目录软链接，逐项调用 `sha256_file`。
    算法复杂度：时间 O(n + f log f)，空间 O(f)，n 为总字节数，f 为文件数。
    应用场景：测试、导出验证和恢复后验收。
    uuid: 3BF4A4E7-5B8D-448B-BAE8-B0C44090A160
    """
    return {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in _iter_files(root)
    }


# endregion｜Public export workflow
#
#
#
#
# region｜Payload exporters
# 1--------------------------------------------------｜'Payload exporters'｜--------------------------------------------------  #
def _export_claude_config(source_home: Path, backup_root: Path) -> None:
    """复制 Claude Code 配置白名单。

    Args:
        source_home: 源用户主目录。
        backup_root: 临时备份包根目录。

    Returns:
        None。

    作用简述：导出用户规则、技能和状态栏配置。
    具体逻辑：逐个检查策略常量中的相对名称并保留软链接复制。
    算法复杂度：时间 O(n)，空间 O(1)，n 为配置总字节数。
    应用场景：账号切换后的配置恢复。
    uuid: 5064E1E7-BBE8-4BE7-9315-12B44F55B1E4
    """
    source_root = source_home / ".claude"
    target_root = backup_root / "config/claude"
    for name in CLAUDE_CONFIG_NAMES:
        _copy_path_if_present(source_root / name, target_root / name)


def _export_cli_sessions(source_home: Path, backup_root: Path) -> None:
    """复制只应恢复到 CLI `/resume` 的本地会话数据。

    Args:
        source_home: 源用户主目录。
        backup_root: 临时备份包根目录。

    Returns:
        None。

    作用简述：保留 JSONL、同 ID 伴随目录、memory 和可选 file-history。
    具体逻辑：将 `.claude/projects` 与 `.claude/file-history` 原样复制到独立分区。
    算法复杂度：时间 O(n)，空间 O(1)，n 为 CLI 会话总字节数。
    应用场景：新账号登录后恢复 CLI 历史记录。
    uuid: 7ABCC3C7-531F-49E4-8A22-11E4E5593118
    """
    source_root = source_home / ".claude"
    target_root = backup_root / "cli-sessions"
    for name in CLAUDE_SESSION_NAMES:
        _copy_path_if_present(source_root / name, target_root / name)


def _export_desktop_sessions(desktop_root: Path, backup_root: Path) -> None:
    """复制 Claude Desktop Code 侧边栏会话元数据。

    Args:
        desktop_root: Claude Desktop 源数据目录。
        backup_root: 临时备份包根目录。

    Returns:
        None。

    作用简述：保留旧账号/组织层级中的 `local_*.json` 映射数据。
    具体逻辑：遍历 `claude-code-sessions`，只复制匹配的本地 Code 会话元数据。
    算法复杂度：时间 O(n)，空间 O(1)，n 为 Desktop Code 元数据总字节数。
    应用场景：迁移旧 Desktop Code 会话至新账号侧边栏。
    uuid: EE36777F-83E8-421A-A298-98FBB1A7DCB9
    """
    source_root = desktop_root / "claude-code-sessions"
    if not source_root.is_dir():
        return
    for directory, _, names in os.walk(source_root, followlinks=False):
        parent = Path(directory)
        for name in names:
            if not name.startswith("local_") or not name.endswith(".json"):
                continue
            source = parent / name
            target = backup_root / "desktop-code-sessions" / source.relative_to(source_root)
            _copy_path_if_present(source, target)


def _export_desktop_preferences(desktop_root: Path, backup_root: Path) -> None:
    """按字段白名单导出 Claude Desktop 界面偏好。

    Args:
        desktop_root: Claude Desktop 源数据目录。
        backup_root: 临时备份包根目录。

    Returns:
        None。

    作用简述：保留通用界面习惯并剔除账号、设备和凭证状态。
    具体逻辑：分别过滤 config、窗口状态、应用 preferences 和 Electron Preferences。
    算法复杂度：时间 O(k)，空间 O(k)，k 为四个 JSON 文件字段总量。
    应用场景：新账号登录后恢复 Desktop 本地 UI 配置。
    uuid: A8340091-3DF5-4376-B557-E405554878CC
    """
    target_root = backup_root / "desktop-preferences"
    _filter_json_file(
        desktop_root / "config.json",
        target_root / "config.json",
        DESKTOP_CONFIG_FIELDS,
    )
    _filter_json_file(
        desktop_root / "window-state.json",
        target_root / "window-state.json",
        DESKTOP_WINDOW_STATE_FIELDS,
    )

    desktop_config_path = desktop_root / "claude_desktop_config.json"
    if desktop_config_path.is_file():
        desktop_config = _read_json_object(desktop_config_path)
        preferences = desktop_config.get("preferences", {})
        safe_preferences = (
            _select_fields(preferences, DESKTOP_PREFERENCE_FIELDS)
            if isinstance(preferences, dict)
            else {}
        )
        _write_json(
            target_root / "claude_desktop_config.json",
            {"preferences": safe_preferences},
        )

    _filter_json_file(
        desktop_root / "Preferences",
        target_root / "Preferences",
        ELECTRON_PREFERENCE_FIELDS,
    )


def _export_mcp(source_home: Path) -> dict[str, Any]:
    """从 `~/.claude.json` 提取并脱敏 MCP 配置。

    Args:
        source_home: 源用户主目录。

    Returns:
        全局 MCP、项目 MCP 和待人工填写字段路径。

    作用简述：仅迁移 MCP 定义，不同步账号、信任和设备状态。
    具体逻辑：读取两个 MCP 入口，递归删除敏感字段并记录 JSON Pointer。
    算法复杂度：时间 O(k)，空间 O(k)，k 为 MCP 配置节点数。
    应用场景：新账号环境中的 MCP 字段级合并。
    uuid: 79EED6F9-226D-46BC-9226-50184382F3B5
    """
    claude_json = source_home / ".claude.json"
    if not claude_json.is_file():
        return {"mcpServers": {}, "projectMcpServers": {}, "manualFields": []}

    source = _read_json_object(claude_json)
    manual_fields: list[str] = []
    global_mcp = _sanitize_json(source.get("mcpServers", {}), "/mcpServers", manual_fields)
    project_mcp: dict[str, Any] = {}
    projects = source.get("projects", {})
    if isinstance(projects, dict):
        for project_path, project_config in projects.items():
            if not isinstance(project_config, dict) or "mcpServers" not in project_config:
                continue
            pointer = f"/projectMcpServers/{_escape_json_pointer(str(project_path))}"
            project_mcp[str(project_path)] = _sanitize_json(
                project_config["mcpServers"],
                pointer,
                manual_fields,
            )
    return {
        "mcpServers": global_mcp,
        "projectMcpServers": project_mcp,
        "manualFields": sorted(manual_fields),
    }


def _export_plugins(source_home: Path) -> dict[str, Any]:
    """导出可重装的插件 ID 与 marketplace 名称。

    Args:
        source_home: 源用户主目录。

    Returns:
        固定 schemaVersion、插件 ID 和 marketplace 名称。

    作用简述：提供插件恢复清单且不复制缓存、安装路径或运行文件。
    具体逻辑：仅读取两个插件索引 JSON 的对象键并排序去重。
    算法复杂度：时间 O(p log p + m log m)，空间 O(p + m)，对应插件和市场数量。
    应用场景：恢复阶段通过官方命令重新安装插件。
    uuid: A3590CFF-CA2D-4188-8486-FA956EAE43EC
    """
    plugin_root = source_home / ".claude/plugins"
    installed_path = plugin_root / "installed_plugins.json"
    marketplace_path = plugin_root / "known_marketplaces.json"
    installed = _read_json_object(installed_path) if installed_path.is_file() else {}
    marketplaces = _read_json_object(marketplace_path) if marketplace_path.is_file() else {}
    plugins = installed.get("plugins", {})
    return {
        "schemaVersion": 1,
        "installedPluginIds": sorted(plugins) if isinstance(plugins, dict) else [],
        "marketplaceNames": sorted(marketplaces),
    }


# endregion｜Payload exporters
#
#
#
#
# region｜JSON policy helpers
# 1--------------------------------------------------｜'JSON policy helpers'｜--------------------------------------------------  #
def _filter_json_file(source: Path, target: Path, fields: frozenset[str]) -> None:
    """读取 JSON 对象并只写出指定顶层字段。

    Args:
        source: 源 JSON 文件。
        target: 备份包目标 JSON 文件。
        fields: 允许保留的顶层字段名。

    Returns:
        None。

    作用简述：复用 Desktop 偏好的白名单过滤。
    具体逻辑：文件存在时解析对象、选择允许字段并以稳定格式写出。
    算法复杂度：时间 O(k)，空间 O(k)，k 为源对象字段数。
    应用场景：config、window-state 和 Electron Preferences 导出。
    uuid: 36AEF7BC-E380-42BF-A635-01BB802D144A
    """
    if source.is_file():
        _write_json(target, _select_fields(_read_json_object(source), fields))


def _select_fields(source: dict[str, Any], fields: frozenset[str]) -> dict[str, Any]:
    """从 JSON 对象中选择允许的字段。

    Args:
        source: 待过滤对象。
        fields: 字段白名单。

    Returns:
        按源数据取值构造的新对象。

    作用简述：避免复制未明确审核的 Desktop 配置。
    具体逻辑：遍历白名单并保留源对象中存在的字段。
    算法复杂度：时间 O(k)，空间 O(k)，k 为白名单字段数。
    应用场景：Desktop 四类偏好文件的字段级过滤。
    uuid: 27B7D6F2-6E6F-4532-9482-961489DD40A9
    """
    return {key: source[key] for key in sorted(fields) if key in source}


def _sanitize_json(value: Any, pointer: str, manual_fields: list[str]) -> Any:
    """递归删除 JSON 中可能承载凭证的字段。

    Args:
        value: 当前 JSON 值。
        pointer: 当前值在导出结构中的 JSON Pointer。
        manual_fields: 收集被删除字段路径的列表。

    Returns:
        不含敏感字段的新 JSON 值。

    作用简述：保留 MCP 结构，同时让秘密值只能由用户重新填写。
    具体逻辑：对象按字段名过滤，数组逐项递归，标量原样保留。
    算法复杂度：时间 O(k)，空间 O(k)，k 为 JSON 节点数。
    应用场景：全局和项目级 MCP 配置导出。
    uuid: 835CE1A0-CF68-443C-8935-1A0FE2FE002C
    """
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, nested in value.items():
            child_pointer = f"{pointer}/{_escape_json_pointer(str(key))}"
            if is_sensitive_key(str(key)):
                manual_fields.append(child_pointer)
                continue
            result[str(key)] = _sanitize_json(nested, child_pointer, manual_fields)
        return result
    if isinstance(value, list):
        return [
            _sanitize_json(item, f"{pointer}/{index}", manual_fields)
            for index, item in enumerate(value)
        ]
    return value


def _escape_json_pointer(value: str) -> str:
    """转义 JSON Pointer 路径分段。

    Args:
        value: 原始对象键。

    Returns:
        将 `~` 和 `/` 转义后的路径分段。

    作用简述：使人工补填字段路径可无歧义定位。
    具体逻辑：按 RFC 6901 顺序替换波浪号和斜杠。
    算法复杂度：时间 O(k)，空间 O(k)，k 为字段名长度。
    应用场景：记录被 MCP 脱敏器剔除的字段。
    uuid: 5D0E2026-8D25-49DA-8C49-60B9ECE34747
    """
    return value.replace("~", "~0").replace("/", "~1")


def _read_json_object(path: Path) -> dict[str, Any]:
    """读取并确认 JSON 根节点为对象。

    Args:
        path: JSON 文件路径。

    Returns:
        解析后的 JSON 对象。

    Raises:
        ValueError: JSON 根节点不是对象时抛出。
        json.JSONDecodeError: 文件内容不是有效 JSON 时抛出。

    作用简述：统一配置输入的结构约束。
    具体逻辑：UTF-8 读取、json.loads 后检查 dict 类型。
    算法复杂度：时间 O(n)，空间 O(n)，n 为文件字节数。
    应用场景：MCP、插件和 Desktop 偏好读取。
    uuid: 8B0480A3-67FC-4465-8E08-53C637E1B2AE
    """
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON 根节点必须是对象：{path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    """以稳定格式和私有权限写入 JSON 文件。

    Args:
        path: 目标 JSON 文件。
        value: 可序列化 JSON 值。

    Returns:
        None。

    作用简述：确保 manifest 哈希稳定且备份默认不可被其他用户读取。
    具体逻辑：创建 0700 父目录，写入排序缩进 JSON，再设置 0600。
    算法复杂度：时间 O(n)，空间 O(n)，n 为序列化后字节数。
    应用场景：导出所有生成型报告与配置清单。
    uuid: E3E5CA53-7080-46E9-AD95-D10B606B2577
    """
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(path, 0o600)


# endregion｜JSON policy helpers
#
#
#
#
# region｜Filesystem and integrity helpers
# 1--------------------------------------------------｜'Filesystem and integrity helpers'｜--------------------------------------------------  #
def _validate_output_location(
    source_home: Path,
    desktop_root: Path,
    output_parent: Path,
) -> None:
    """阻止把备份输出放入会被复制的源目录。

    Args:
        source_home: 源用户主目录。
        desktop_root: Claude Desktop 源目录。
        output_parent: 请求的备份父目录。

    Returns:
        None。

    Raises:
        ValueError: 输出位于 `.claude` 或 Desktop 源目录内时抛出。

    作用简述：避免复制过程递归包含正在生成的备份。
    具体逻辑：对绝对规范路径执行 `is_relative_to` 检查。
    算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
    应用场景：`export_backup` 创建输出目录之前。
    uuid: 0C5E72F8-E6F7-4B2A-BD19-E073965EF6CF
    """
    output = output_parent.resolve()
    protected_roots = ((source_home / ".claude").resolve(), desktop_root.resolve())
    if any(output.is_relative_to(root) for root in protected_roots):
        raise ValueError("备份输出目录不得位于 Claude 源数据目录内")


def _record_existing(collection: list[Path], path: Path) -> None:
    """将存在的普通路径或软链接加入审计集合。

    Args:
        collection: 待追加的路径列表。
        path: 待检查路径。

    Returns:
        None。

    作用简述：让审计同时识别正常文件与断链软链接。
    具体逻辑：使用 exists 或 is_symlink 判断并追加原路径。
    算法复杂度：时间 O(1)，空间 O(1)，与目录内容数量无关。
    应用场景：源数据包含和排除项盘点。
    uuid: 74FEFF04-8078-4345-9218-0B575773713E
    """
    if path.exists() or path.is_symlink():
        collection.append(path)


def _create_layout(root: Path) -> None:
    """创建固定的迁移包目录骨架。

    Args:
        root: 临时备份包根目录。

    Returns:
        None。

    作用简述：使缺失可选源数据时仍有稳定备份结构。
    具体逻辑：按 schema 创建七个一级/二级目录并设为 0700。
    算法复杂度：时间 O(d)，空间 O(1)，d 为固定目录数量。
    应用场景：导出各类 payload 之前。
    uuid: F1EC6B57-AF22-4370-85E7-78EF621615FB
    """
    for relative in (
        "config/claude",
        "cli-sessions",
        "desktop-code-sessions",
        "desktop-preferences",
        "reports",
        "migration-staging",
    ):
        path = root / relative
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path, 0o700)


def _copy_path_if_present(source: Path, target: Path) -> None:
    """保留软链接语义复制一个存在的文件系统节点。

    Args:
        source: 源文件、目录或软链接。
        target: 目标路径。

    Returns:
        None。

    作用简述：统一白名单 payload 的复制行为。
    具体逻辑：软链接用 readlink/symlink 重建，目录用 copytree，文件用 copy2。
    算法复杂度：时间 O(n)，空间 O(1)，n 为节点总字节数。
    应用场景：配置、CLI 会话和 Desktop Code 元数据复制。
    uuid: 36123EBA-976D-4FA4-B923-6E9B0C0A3E4B
    """
    if not source.exists() and not source.is_symlink():
        return
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if source.is_symlink():
        target.symlink_to(os.readlink(source))
    elif source.is_dir():
        shutil.copytree(source, target, symlinks=True, dirs_exist_ok=True)
    else:
        shutil.copy2(source, target, follow_symlinks=False)


def _restrict_directory_modes(root: Path) -> None:
    """将备份包内真实目录权限统一收紧为 0700。

    Args:
        root: 临时备份包根目录。

    Returns:
        None。

    作用简述：阻止组用户或其他本机用户读取备份目录。
    具体逻辑：不跟随软链接遍历目录并逐个 chmod 0700。
    算法复杂度：时间 O(d)，空间 O(d)，d 为真实目录数。
    应用场景：复制完成后、生成 manifest 前的权限收口。
    uuid: 71BD3209-32B5-4361-BADE-3C02EF60C43B
    """
    os.chmod(root, 0o700)
    for directory, _, _ in os.walk(root, followlinks=False):
        os.chmod(directory, 0o700)


def _iter_files(root: Path) -> list[Path]:
    """按相对路径排序列出目录内文件与目录软链接。

    Args:
        root: 待遍历目录。

    Returns:
        不包含真实目录且不跟随目录软链接的 Path 列表。

    作用简述：为哈希与 manifest 提供一致的文件枚举。
    具体逻辑：os.walk 中提取并阻止遍历软链接目录，再合并普通文件排序。
    算法复杂度：时间 O(f log f)，空间 O(f)，f 为文件与链接数。
    应用场景：`tree_hashes` 和 `_build_file_records`。
    uuid: D4315D56-9D20-4B77-B887-292329B050B9
    """
    paths: list[Path] = []
    for directory, directory_names, file_names in os.walk(root, followlinks=False):
        parent = Path(directory)
        for name in tuple(directory_names):
            path = parent / name
            if path.is_symlink():
                paths.append(path)
                directory_names.remove(name)
        paths.extend(parent / name for name in file_names)
    return sorted(paths, key=lambda path: path.relative_to(root).as_posix())


def _build_file_records(root: Path) -> list[FileRecord]:
    """为备份包 payload 构建完整性记录。

    Args:
        root: 临时备份包根目录。

    Returns:
        按相对路径排序的 FileRecord 列表。

    作用简述：记录所有生成与复制文件的类型、权限、大小和哈希。
    具体逻辑：遍历文件树，软链接读取目标，普通文件读取 lstat 元数据。
    算法复杂度：时间 O(n + f log f)，空间 O(f)，n 为总字节数，f 为文件数。
    应用场景：写入 `manifest.json` 之前。
    uuid: B1EF5E38-8601-4738-80E5-3CC748AE0B65
    """
    records: list[FileRecord] = []
    for path in _iter_files(root):
        metadata = path.lstat()
        link_target = os.readlink(path) if path.is_symlink() else None
        size = len(link_target.encode()) if link_target is not None else metadata.st_size
        records.append(
            FileRecord(
                relative_path=path.relative_to(root),
                kind="symlink" if link_target is not None else "file",
                size=size,
                sha256=sha256_file(path),
                mode=stat.S_IMODE(metadata.st_mode),
                link_target=link_target,
            )
        )
    return records


def _verify_records(root: Path, records: list[FileRecord]) -> None:
    """逐项重算并验证备份包完整性记录。

    Args:
        root: 临时备份包根目录。
        records: 待校验的 manifest 文件记录。

    Returns:
        None。

    Raises:
        OSError: 文件缺失、类型变化或哈希不一致时抛出。

    作用简述：保证原子改名只发生在 payload 完整时。
    具体逻辑：检查节点类型与 SHA-256，任一不符立即终止。
    算法复杂度：时间 O(n)，空间 O(1)，n 为备份包总字节数。
    应用场景：manifest 构建后、最终目录发布前。
    uuid: 6408D5C7-D489-483B-A925-A8A3291E1BDD
    """
    for record in records:
        path = root / record.relative_path
        is_expected_type = path.is_symlink() if record.kind == "symlink" else path.is_file()
        if not is_expected_type:
            raise OSError(f"备份文件类型校验失败：{record.relative_path}")
        if sha256_file(path) != record.sha256:
            raise OSError(f"备份文件哈希校验失败：{record.relative_path}")


# endregion｜Filesystem and integrity helpers
