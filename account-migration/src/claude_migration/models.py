"""Claude 迁移包、会话映射和恢复操作的数据契约。"""

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# region｜Session sources
# 1--------------------------------------------------｜'Session sources'｜--------------------------------------------------  #
class SessionKind(StrEnum):
    """区分纯 CLI 会话与 Desktop Code 会话。

    Attributes:
        CLI: 只恢复到 CLI `/resume` 的会话。
        DESKTOP: 同时恢复 CLI JSONL 与 Desktop 元数据的会话。

    作用简述：保持会话迁移前后的界面归属。
    具体逻辑：使用稳定字符串值参与 manifest 序列化。
    算法复杂度：时间 O(1)，空间 O(1)，与枚举项数相关。
    应用场景：会话盘点、转换、恢复计划与校验。
    uuid: 557FEDC2-B048-4363-90A1-72FFBC67D19B
    """

    CLI = "cli"
    DESKTOP = "desktop"


class SessionSource(BaseModel):
    """记录一条待迁移会话的源文件。

    Attributes:
        kind: 会话的界面归属。
        cli_session_id: CLI JSONL 使用的 Session ID。
        project_dir: JSONL 所在的项目编码目录。
        jsonl: 会话 JSONL 文件。
        companion_dir: 同 ID 的 tool-results/subagents 伴随目录。
        desktop_metadata: Desktop `local_*.json` 元数据。
        desktop_account_dir: 旧账号/组织的 Desktop 会话目录。

    作用简述：把 CLI 正文、伴随文件和 Desktop 索引聚合为单一输入。
    具体逻辑：仅保存经盘点确认的路径和类型，不执行文件写入。
    算法复杂度：时间 O(f)，空间 O(f)，f 为模型字段数。
    应用场景：`sessions.classify_sessions` 的输出和会话映射的输入。
    uuid: B7F8213A-429A-4C34-AA6F-EFD29D63D013
    """

    model_config = ConfigDict(extra="forbid")

    kind: SessionKind
    cli_session_id: str
    project_dir: Path
    jsonl: Path
    companion_dir: Path | None = None
    desktop_metadata: Path | None = None
    desktop_account_dir: Path | None = None


class SessionMapping(BaseModel):
    """定义一条会话从旧本地标识到新标识的变换。

    Attributes:
        kind: 会话的界面归属。
        old_cli_id: 源 CLI Session ID。
        new_cli_id: 目标 CLI Session ID。
        old_desktop_id: 源 Desktop `local_UUID`。
        new_desktop_id: 目标 Desktop `local_UUID`。
        source_project_dir: 源项目编码目录。
        target_project_dir: 目标项目编码目录。
        source_jsonl: 源 JSONL 路径。
        staging_jsonl: 变换后的暂存 JSONL 路径。
        path_map: 已审核的旧路径前缀到新前缀的映射。

    作用简述：将所有可替换主键与路径收敛到可审核契约。
    具体逻辑：变换器只使用模型中明确给出的 ID 和路径映射。
    算法复杂度：时间 O(p)，空间 O(p)，p 为 path_map 条目数。
    应用场景：JSONL、伴随目录与 Desktop 元数据变换。
    uuid: A8C97782-FDF6-4923-B6B9-C82C7DD2271B
    """

    model_config = ConfigDict(extra="forbid")

    kind: SessionKind
    old_cli_id: str
    new_cli_id: str
    old_desktop_id: str | None = None
    new_desktop_id: str | None = None
    source_project_dir: Path
    target_project_dir: Path
    source_jsonl: Path
    staging_jsonl: Path
    path_map: dict[str, str] = Field(default_factory=dict)


# endregion｜Session sources
#
#
#
#
# region｜Files and inventory
# 1--------------------------------------------------｜'Files and inventory'｜--------------------------------------------------  #
class FileRecord(BaseModel):
    """记录备份包内单个文件或软链接的完整性信息。

    Attributes:
        relative_path: 相对于备份包根目录的路径。
        kind: `file` 或 `symlink`。
        size: 普通文件字节数或链接目标字节数。
        sha256: 文件内容或链接目标的 SHA-256。
        mode: 源文件权限位。
        link_target: 软链接的原始目标；普通文件为 None。

    作用简述：支持备份导出后和恢复前的逐项校验。
    具体逻辑：保存可重算哈希、文件类型、权限与链接目标。
    算法复杂度：时间 O(f)，空间 O(f)，f 为模型字段数。
    应用场景：`MigrationManifest.files` 和完整性报告。
    uuid: 70EF77AF-9F9E-4417-88E8-6DD5C26BCD0E
    """

    model_config = ConfigDict(extra="forbid")

    relative_path: Path
    kind: Literal["file", "symlink"]
    size: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    mode: int = Field(ge=0)
    link_target: str | None = None

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: Path) -> Path:
        """验证 manifest 路径严格位于备份包根目录之下。

        Args:
            value: 待验证的备份包相对路径。

        Returns:
            不含绝对根或父目录分段的原 Path。

        Raises:
            ValueError: 路径为绝对路径或包含 `..` 分段时抛出。

        作用简述：防止被篡改的 manifest 把恢复读取引向备份包之外。
        具体逻辑：检查 Path.is_absolute() 和 parts 中的父目录分段。
        算法复杂度：时间 O(p)，空间 O(p)，p 为路径分段数。
        应用场景：MigrationManifest 解析和恢复计划生成之前。
        uuid: B5738F18-0364-4329-B8AD-B761E77DF0B3
        """
        if value.is_absolute() or ".." in value.parts:
            raise ValueError("relative_path must stay within the backup root")
        return value

    @model_validator(mode="after")
    def validate_link_target(self) -> Self:
        """验证文件类型与软链接目标状态一致。

        Args:
            None。

        Returns:
            通过链接状态检查的当前 FileRecord。

        Raises:
            ValueError: 软链接缺失目标，或普通文件携带链接目标时抛出。

        作用简述：使 manifest 中的普通文件与软链接状态可区分且完整。
        具体逻辑：按 kind 检查 link_target 是否必须存在或必须为 None。
        算法复杂度：时间 O(1)，空间 O(1)，与模型字段数无关。
        应用场景：导出后哈希校验与恢复时重建软链接。
        uuid: F67B38FD-51EA-4698-A002-F248D37F0AF2
        """
        if self.kind == "symlink" and self.link_target is None:
            raise ValueError("link_target is required for symlink records")
        if self.kind == "file" and self.link_target is not None:
            raise ValueError("link_target must be empty for file records")
        return self


class MigrationManifest(BaseModel):
    """描述一个完整 Claude 迁移备份包。

    Attributes:
        schema_version: manifest 结构版本，当前只支持 1。
        created_at: 备份包创建时间。
        source_home: 源用户主目录。
        source_versions: Claude Code、Desktop 和迁移器版本。
        files: 备份包内的文件完整性记录。
        warnings: 不阻止导出但需人工查看的问题。

    作用简述：作为导出、plan、restore 和 verify 的共同输入契约。
    具体逻辑：通过 Literal 版本和 extra=forbid 拒绝未支持结构。
    算法复杂度：时间 O(n)，空间 O(n)，n 为文件记录数。
    应用场景：迁移包完整性校验与版本兼容性检查。
    uuid: 4D9C9947-9D19-4381-9DBB-44C74A762C24
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    created_at: datetime
    source_home: Path
    source_versions: dict[str, str] = Field(default_factory=dict)
    files: list[FileRecord]
    warnings: list[str]


class AuditReport(BaseModel):
    """汇总导出盘点的包含、排除和阻止项。

    Attributes:
        included: 将进入迁移包的源路径。
        excluded: 按策略永久排除的路径。
        warnings: 可继续但需人工注意的问题。
        blocked: 必须解决后才能导出或恢复的问题。

    作用简述：为用户提供不包含敏感值的迁移边界报告。
    具体逻辑：保存分类后的路径和脱敏问题文本。
    算法复杂度：时间 O(n)，空间 O(n)，n 为盘点条目数。
    应用场景：`audit` 输出、`export` 门禁与用户审核。
    uuid: 54D0F31B-4A17-4890-9314-99F69EE7CC8A
    """

    model_config = ConfigDict(extra="forbid")

    included: list[Path] = Field(default_factory=list)
    excluded: list[Path] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    blocked: list[str] = Field(default_factory=list)


# endregion｜Files and inventory
#
#
#
#
# region｜Restore plans
# 1--------------------------------------------------｜'Restore plans'｜--------------------------------------------------  #
class PlannedOperation(BaseModel):
    """描述一项可审核的恢复文件操作。

    Attributes:
        action: 复制、合并、创建、重装或跳过。
        source: 暂存源文件；不需要源文件时为 None。
        target: 目标文件或目录。
        expected_sha256: 写入后的预期哈希。
        reason: 该操作的人类可读原因。

    作用简述：把实际写入拆成可展示、可校验的最小单元。
    具体逻辑：计划器生成操作，恢复器只执行已哈希确认的操作。
    算法复杂度：时间 O(f)，空间 O(f)，f 为模型字段数。
    应用场景：配置合并、会话安装、插件重装与回滚。
    uuid: D61C29B8-3CCF-41A4-B2BB-9215455459EB
    """

    model_config = ConfigDict(extra="forbid")

    action: Literal["copy", "merge", "create", "reinstall", "skip"]
    source: Path | None = None
    target: Path
    expected_sha256: str | None = None
    reason: str


class RestorePlan(BaseModel):
    """描述一次尚未执行的完整恢复计划。

    Attributes:
        schema_version: 恢复计划结构版本。
        backup_root: 通过完整性校验的备份包根目录。
        target_home: 新账号用户主目录。
        target_desktop_root: 新账号 Claude Desktop 数据目录。
        path_map: 用户审核的项目路径前缀映射。
        sessions: 已生成新主键的会话映射。
        operations: 待执行的文件操作。
        blocked: 必须解决的阻止项。
        context_sha256: 可选外部计划上下文的内容哈希。

    作用简述：在磁盘写入前冻结迁移决策与目标。
    具体逻辑：用稳定 JSON 序列化生成 SHA-256，restore 仅接受匹配哈希。
    算法复杂度：时间 O(n)，空间 O(n)，n 为会话、操作和路径映射总量。
    应用场景：`plan`、`restore`、`verify` 和 `rollback` 命令。
    uuid: 399FDDD0-9094-4DBF-A6A5-AA641FE13A2E
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    backup_root: Path
    target_home: Path
    target_desktop_root: Path
    path_map: dict[str, str]
    sessions: list[SessionMapping]
    operations: list[PlannedOperation]
    blocked: list[str]
    context_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )

    def sha256(self) -> str:
        """计算不含外部状态的稳定计划哈希。

        Args:
            None。

        Returns:
            排序后 JSON 的 SHA-256 十六进制字符串。

        作用简述：用于恢复前确认用户审核的计划未被替换。
        具体逻辑：对按键排序的紧凑 JSON 字节执行一次 SHA-256。
        算法复杂度：时间 O(n log n)，空间 O(n)，n 为计划 JSON 字节数。
        应用场景：`restore` 命令的写入门禁。
        uuid: 7F494043-5768-4FFC-82FE-8C8AB0089249
        """
        payload = json.dumps(
            self.model_dump(mode="json", exclude_none=True),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


class RestoreReceipt(BaseModel):
    """记录恢复写入的计划、备份与前后哈希。

    Attributes:
        schema_version: receipt 结构版本。
        plan_sha256: 已执行 RestorePlan 的哈希。
        target_backup_root: 写入前目标备份目录。
        operations: 实际执行的操作。
        before_hashes: 写入前的目标文件哈希。
        after_hashes: 写入后的目标文件哈希。

    作用简述：为 verify 和 rollback 提供唯一事实依据。
    具体逻辑：保存已确认计划哈希、已执行操作和可重算文件哈希。
    算法复杂度：时间 O(n)，空间 O(n)，n 为操作和文件哈希总量。
    应用场景：恢复后校验、失败自动回滚和手动 rollback。
    uuid: 90C2C054-9F25-4F32-8C8A-91058B1F162F
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    plan_sha256: str
    target_backup_root: Path
    operations: list[PlannedOperation]
    before_hashes: dict[str, str]
    after_hashes: dict[str, str]

    def sha256(self) -> str:
        """计算恢复回执的稳定 SHA-256。

        Args:
            None。

        Returns:
            排序后紧凑 JSON 的 64 位小写十六进制哈希。

        作用简述：要求用户确认精确回执后才能执行回滚。
        具体逻辑：将模型转为 JSON 兼容对象，稳定序列化后计算 SHA-256。
        算法复杂度：时间 O(n log n)，空间 O(n)，n 为回执 JSON 字节数。
        应用场景：`rollback --confirm-receipt-sha256` 写入门禁。
        uuid: 31B194C0-1344-4914-9103-37034DC2829F
        """
        payload = json.dumps(
            self.model_dump(mode="json", exclude_none=True),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


# endregion｜Restore plans
#
#
#
#
# region｜Validation reports
# 1--------------------------------------------------｜'Validation reports'｜--------------------------------------------------  #
class ValidationReport(BaseModel):
    """记录恢复计划在写入前的结构与安全检查结果。

    Attributes:
        ok: 是否没有阻止性错误。
        errors: 阻止执行的错误。
        warnings: 可继续但需用户查看的问题。

    作用简述：给 `plan` 到 `restore` 的边界提供机器可验证结论。
    具体逻辑：归一化所有计划错误和警告，不保存敏感值。
    算法复杂度：时间 O(n)，空间 O(n)，n 为错误和警告数。
    应用场景：`validate_restore_plan` 输出和 CLI 人类可读报告。
    uuid: D620FA05-170A-438E-A709-71822F9190E6
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class VerificationReport(BaseModel):
    """记录恢复后文件、引用与会话可见性的校验结果。

    Attributes:
        ok: 是否所有恢复后不变式均成立。
        errors: 哈希、JSON、路径或 ID 引用错误。
        warnings: 需要用户进行 UI 验收的项目。

    作用简述：给出恢复是否可交付或应立即回滚的机器结论。
    具体逻辑：汇总 receipt 目标的完整性与引用检查，用 ok 表示阻止性结果。
    算法复杂度：时间 O(n)，空间 O(n)，n 为校验错误和警告数。
    应用场景：`verify_restore` 输出、自动回滚判断和用户验收。
    uuid: E5240DB9-009E-4460-9805-7EC0EDE00F6F
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# endregion｜Validation reports
