"""Claude CLI 与 Desktop Code 历史会话的分类、主键变换和暂存安装。"""

import json
import shutil
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from claude_migration.models import (
    SessionKind,
    SessionMapping,
    SessionSource,
)
from claude_migration.restorer import scan_forbidden_fields


# region｜Session inventory and mapping
# 1--------------------------------------------------｜'Session inventory and mapping'｜--------------------------------------------------  #
def classify_sessions(cli_root: Path, desktop_root: Path) -> list[SessionSource]:
    """按 `cliSessionId` 将 CLI JSONL 分类为纯 CLI 或 Desktop Code 会话。

    Args:
        cli_root: 包含各项目编码目录的 CLI 会话根目录。
        desktop_root: 包含旧账号/组织目录的 Desktop Code 元数据根目录。

    Returns:
        按 CLI JSONL 路径排序的 SessionSource 列表。

    Raises:
        ValueError: Desktop 元数据无有效 cliSessionId，或同一 CLI ID 重复关联时抛出。

    作用简述：保持纯 CLI 与 Desktop Code 历史在迁移后的原界面归属。
    具体逻辑：索引 `local_*.json` 的 cliSessionId，再匹配 UUID 文件名的顶层 JSONL。
    算法复杂度：时间 O(c log c + d)，空间 O(c + d)，c、d 为两类会话文件数。
    应用场景：恢复计划生成和 CLI `/resume`/Desktop 侧边栏分流。
    uuid: 1700A770-83D5-432F-86BF-28D027665F81
    """
    desktop_by_cli_id = _index_desktop_metadata(desktop_root)
    sources: list[SessionSource] = []
    if not cli_root.is_dir():
        return sources

    for jsonl in sorted(cli_root.glob("*/*.jsonl")):
        if not _is_uuid(jsonl.stem):
            continue
        cli_session_id = jsonl.stem
        metadata = desktop_by_cli_id.get(cli_session_id)
        kind = SessionKind.DESKTOP if metadata is not None else SessionKind.CLI
        companion = jsonl.parent / cli_session_id
        sources.append(
            SessionSource(
                kind=kind,
                cli_session_id=cli_session_id,
                project_dir=jsonl.parent,
                jsonl=jsonl,
                companion_dir=companion if companion.is_dir() else None,
                desktop_metadata=metadata,
                desktop_account_dir=metadata.parent if metadata is not None else None,
            )
        )
    return sources


def build_session_mapping(
    source: SessionSource,
    target_project_dir: Path,
    staging_root: Path,
    *,
    path_map: Mapping[str, str] | None = None,
) -> SessionMapping:
    """为一条会话生成新的 CLI/Desktop 本地主键和暂存路径。

    Args:
        source: 已分类的源会话。
        target_project_dir: 新账号的目标项目编码目录。
        staging_root: 备份包中的 plan 暂存根目录。
        path_map: 用户已审核的额外旧路径到新路径映射。

    Returns:
        包含 UUID4 新主键和完整伴随目录映射的 SessionMapping。

    Raises:
        ValueError: Desktop 会话缺少 `local_*.json` 元数据时抛出。

    作用简述：集中生成所有允许改变的会话主键和路径。
    具体逻辑：创建 CLI UUID4，Desktop 另建 local_UUID4，并补充备份路径与目标逻辑伴随目录映射。
    算法复杂度：时间 O(p)，空间 O(p)，p 为用户路径映射条目数。
    应用场景：plan 阶段生成可审核的 SessionMapping。
    uuid: 1111A689-382C-4891-965E-78347E38570F
    """
    new_cli_id = str(uuid4())
    old_desktop_id: str | None = None
    new_desktop_id: str | None = None
    if source.kind is SessionKind.DESKTOP:
        if source.desktop_metadata is None or not source.desktop_metadata.stem.startswith(
            "local_"
        ):
            raise ValueError("Desktop 会话缺少有效 local_*.json 元数据")
        old_desktop_id = source.desktop_metadata.stem
        new_desktop_id = f"local_{uuid4()}"

    combined_paths = dict(path_map or {})
    combined_paths.setdefault(str(source.project_dir), str(target_project_dir))
    if source.companion_dir is not None:
        combined_paths.setdefault(
            str(target_project_dir / source.cli_session_id),
            str(target_project_dir / new_cli_id),
        )
        combined_paths.setdefault(
            str(source.companion_dir),
            str(target_project_dir / new_cli_id),
        )
    staging_jsonl = staging_root / target_project_dir.name / f"{new_cli_id}.jsonl"
    return SessionMapping(
        kind=source.kind,
        old_cli_id=source.cli_session_id,
        new_cli_id=new_cli_id,
        old_desktop_id=old_desktop_id,
        new_desktop_id=new_desktop_id,
        source_project_dir=source.project_dir,
        target_project_dir=target_project_dir,
        source_jsonl=source.jsonl,
        staging_jsonl=staging_jsonl,
        path_map=combined_paths,
    )


def _index_desktop_metadata(desktop_root: Path) -> dict[str, Path]:
    """按 cliSessionId 索引 Desktop Code 本地元数据。

    Args:
        desktop_root: Desktop Code 元数据根目录。

    Returns:
        CLI Session ID 到 `local_*.json` 路径的映射。

    Raises:
        ValueError: 元数据根不是对象、cliSessionId 无效或重复时抛出。

    作用简述：建立 Desktop 侧边栏记录与底层 CLI JSONL 的确定性关系。
    具体逻辑：递归读取 `local_*.json`，验证 UUID 并拒绝重复键。
    算法复杂度：时间 O(d)，空间 O(d)，d 为 Desktop 元数据文件数。
    应用场景：`classify_sessions` 的 Desktop 索引阶段。
    uuid: 020B14EF-105F-46C9-814E-2CD350186DDB
    """
    index: dict[str, Path] = {}
    if not desktop_root.is_dir():
        return index
    for metadata_path in sorted(desktop_root.rglob("local_*.json")):
        metadata = _read_json_object(metadata_path)
        cli_session_id = metadata.get("cliSessionId")
        if not isinstance(cli_session_id, str) or not _is_uuid(cli_session_id):
            raise ValueError(f"Desktop 元数据 cliSessionId 无效：{metadata_path}")
        if cli_session_id in index:
            raise ValueError(f"Desktop 元数据重复关联 CLI Session：{cli_session_id}")
        index[cli_session_id] = metadata_path
    return index


def _is_uuid(value: str) -> bool:
    """判断字符串是否为规范 UUID 文本。

    Args:
        value: 待检查字符串。

    Returns:
        可解析且与规范小写 UUID 相同则返回 True。

    作用简述：排除 Subagent 等非主会话 JSONL 文件。
    具体逻辑：调用 UUID 解析并比较规范化字符串，解析失败返回 False。
    算法复杂度：时间 O(1)，空间 O(1)，UUID 长度固定。
    应用场景：CLI 主会话发现和 Desktop cliSessionId 校验。
    uuid: C0A20A1B-DA6D-4212-8198-FE6B34FBDE90
    """
    try:
        return str(UUID(value)) == value.lower()
    except ValueError:
        return False


# endregion｜Session inventory and mapping
#
#
#
#
# region｜JSONL transform and install
# 1--------------------------------------------------｜'JSONL transform and install'｜--------------------------------------------------  #
def transform_jsonl(source: Path, target: Path, mapping: SessionMapping) -> None:
    """逐行变换会话 JSONL 中受控的 Session ID 与路径前缀。

    Args:
        source: 主会话或 Subagent JSONL 源文件。
        target: 变换后的目标 JSONL 文件。
        mapping: 已审核的新旧主键和路径映射。

    Returns:
        None。

    Raises:
        ValueError: 任一非空行不是 JSON 对象时抛出。
        json.JSONDecodeError: 任一非空行不是有效 JSON 时抛出。

    作用简述：重建本地主键且保护历史消息图、工具配对和签名。
    具体逻辑：只替换完全等于旧 CLI ID 的字符串和匹配 path_map 的字符串前缀。
    算法复杂度：时间 O(n * p)，空间 O(n)，n 为 JSONL 字节数，p 为路径映射数。
    应用场景：CLI 主记录与伴随 Subagent 记录迁移。
    uuid: 5C2C8052-EE96-4768-9B1C-19956E21DEAB
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.partial")
    transformed_lines: list[str] = []
    for line_number, line in enumerate(
        source.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"JSONL 第 {line_number} 行必须是对象：{source}")
        transformed = _transform_value(value, mapping)
        transformed_lines.append(
            json.dumps(transformed, ensure_ascii=False, separators=(",", ":"))
        )
    partial.write_text("\n".join(transformed_lines) + "\n", encoding="utf-8")
    partial.replace(target)


def install_session(
    source: SessionSource,
    target_project_dir: Path,
    mapping: SessionMapping,
) -> None:
    """将一条已映射 CLI 会话及其伴随目录安装到暂存或目标项目目录。

    Args:
        source: 主 JSONL 与可选伴随目录。
        target_project_dir: 安装目标项目编码目录。
        mapping: 已审核的新旧会话主键和路径映射。

    Returns:
        None。

    Raises:
        FileExistsError: 新 Session ID 的目标伴随目录已经存在时抛出。

    作用简述：同步重命名主 JSONL、tool-results 父目录与 Subagent 记录。
    具体逻辑：先变换主 JSONL，再复制伴随树并原位变换其中所有 JSONL。
    算法复杂度：时间 O(n * p)，空间 O(n)，n 为会话总字节数，p 为路径映射数。
    应用场景：plan 暂存生成和恢复器原子安装前准备。
    uuid: 0EAB5FFF-6714-4319-8FC3-E7DD3CE44BCE
    """
    target_project_dir.mkdir(parents=True, exist_ok=True)
    target_jsonl = target_project_dir / f"{mapping.new_cli_id}.jsonl"
    transform_jsonl(source.jsonl, target_jsonl, mapping)

    if source.companion_dir is None:
        return
    target_companion = target_project_dir / mapping.new_cli_id
    if target_companion.exists() or target_companion.is_symlink():
        raise FileExistsError(f"目标伴随目录已存在：{target_companion}")
    shutil.copytree(source.companion_dir, target_companion, symlinks=True)
    for jsonl in sorted(target_companion.rglob("*.jsonl")):
        transform_jsonl(jsonl, jsonl, mapping)


def _transform_value(value: Any, mapping: SessionMapping) -> Any:
    """递归变换一个 JSON 值中的受控字符串。

    Args:
        value: 当前 JSON 值。
        mapping: 已审核的新旧会话主键和路径映射。

    Returns:
        结构不变、仅受控字符串改变的新 JSON 值。

    作用简述：避免对任意 UUID 子串执行全局文本替换。
    具体逻辑：对象/数组递归；字符串先匹配完整旧 ID，再按最长旧路径前缀匹配一次。
    算法复杂度：时间 O(k * p)，空间 O(k)，k 为 JSON 节点数，p 为路径映射数。
    应用场景：`transform_jsonl` 的逐行结构化变换。
    uuid: 4FE5FAB8-4D3D-43DB-9978-1027D37C3F10
    """
    if isinstance(value, dict):
        return {key: _transform_value(nested, mapping) for key, nested in value.items()}
    if isinstance(value, list):
        return [_transform_value(nested, mapping) for nested in value]
    if not isinstance(value, str):
        return value
    if value == mapping.old_cli_id:
        return mapping.new_cli_id
    for old_prefix, new_prefix in sorted(
        mapping.path_map.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        normalized_prefix = old_prefix.rstrip("/")
        if value == normalized_prefix or value.startswith(f"{normalized_prefix}/"):
            return f"{new_prefix.rstrip('/')}{value[len(normalized_prefix):]}"
    return value


# endregion｜JSONL transform and install
#
#
#
#
# region｜Desktop metadata transform
# 1--------------------------------------------------｜'Desktop metadata transform'｜--------------------------------------------------  #
def transform_desktop_metadata(
    source: Path,
    mapping: SessionMapping,
    *,
    bridge_id_map: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """重建一条 Desktop Code 元数据的本地 ID 与 CLI 关联。

    Args:
        source: 旧 `local_*.json` 元数据文件。
        mapping: Desktop 类型会话的新旧 ID 映射。
        bridge_id_map: 同批 Desktop bridge ID 的完整新旧映射。

    Returns:
        保留历史展示字段、重置远端状态后的新元数据对象。

    Raises:
        ValueError: 映射类型/ID 无效、源 ID 不匹配或元数据含身份字段时抛出。

    作用简述：使旧 Desktop Code 会话在新账号目录下引用新 CLI JSONL。
    具体逻辑：验证结构与禁止字段，替换两个本地主键，清空远端 MCP，不完整 bridge 映射归零。
    算法复杂度：时间 O(k + b)，空间 O(k)，k 为元数据节点数，b 为 bridge ID 数。
    应用场景：Desktop 侧边栏会话恢复计划的暂存文件生成。
    uuid: F2168752-06DC-4458-A2D2-DA507E40D3C4
    """
    if (
        mapping.kind is not SessionKind.DESKTOP
        or mapping.old_desktop_id is None
        or mapping.new_desktop_id is None
        or not mapping.new_desktop_id.startswith("local_")
    ):
        raise ValueError("Desktop 元数据变换需要完整 local_ ID 映射")

    metadata = _read_json_object(source)
    if metadata.get("sessionId") != mapping.old_desktop_id:
        raise ValueError("Desktop 元数据 sessionId 与映射不一致")
    scan_target = {
        key: value
        for key, value in metadata.items()
        if key not in {"remoteMcpServersConfig", "bridgeSessionIds"}
    }
    findings = scan_forbidden_fields(scan_target)
    if findings:
        raise ValueError(f"Desktop 元数据包含禁止字段：{', '.join(findings)}")

    transformed: dict[str, object] = deepcopy(metadata)
    transformed["sessionId"] = mapping.new_desktop_id
    transformed["cliSessionId"] = mapping.new_cli_id
    transformed["remoteMcpServersConfig"] = []
    transformed["bridgeSessionIds"] = _transform_bridge_ids(
        metadata.get("bridgeSessionIds"),
        bridge_id_map,
    )
    return transformed


def _transform_bridge_ids(
    value: object,
    bridge_id_map: Mapping[str, str] | None,
) -> list[str]:
    """仅在映射完整时变换 Desktop bridgeSessionIds。

    Args:
        value: 元数据中的原 bridgeSessionIds 值。
        bridge_id_map: 同批旧 bridge ID 到新 ID 的映射。

    Returns:
        映射完整时返回新 ID 列表，否则返回空列表。

    作用简述：避免保留指向旧账号或未迁移会话的桥接引用。
    具体逻辑：验证值为字符串列表，并要求每个旧 ID 都存在显式映射。
    算法复杂度：时间 O(b)，空间 O(b)，b 为 bridge ID 数。
    应用场景：Desktop 元数据安全变换。
    uuid: 74578E8C-4FBF-4B0E-856E-A0F51725D16D
    """
    if not isinstance(value, list) or not bridge_id_map:
        return []
    if not all(isinstance(item, str) and item in bridge_id_map for item in value):
        return []
    return [bridge_id_map[item] for item in value]


def _read_json_object(path: Path) -> dict[str, object]:
    """读取并确认会话 JSON 根节点为对象。

    Args:
        path: Desktop 元数据 JSON 文件。

    Returns:
        解析后的字符串键对象。

    Raises:
        ValueError: 根节点不是对象时抛出。
        json.JSONDecodeError: 文件不是有效 JSON 时抛出。

    作用简述：统一 Desktop 会话分类和变换的结构约束。
    具体逻辑：UTF-8 读取、json.loads 后检查 dict 类型。
    算法复杂度：时间 O(n)，空间 O(n)，n 为文件字节数。
    应用场景：Desktop 元数据索引与变换。
    uuid: 2B662E30-C32D-429C-AB3D-85BE8C9C6498
    """
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Desktop 元数据根节点必须是对象：{path}")
    return value


# endregion｜Desktop metadata transform
