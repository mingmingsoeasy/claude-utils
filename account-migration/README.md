# Claude Account Migration

## 目标

在 Claude 账号切换前后，迁移账号无关配置、本地规则和用户明确选择的历史会话，同时尽量减少旧账号身份、组织、凭证、设备和远端状态进入新账号环境。

该工具只处理本地文件，不修改设备/浏览器指纹，不绕过平台风控，也不承诺账号之间不可关联。相同的对话正文、规则、技能、项目路径和写作风格本身仍可能形成内容关联。

## 推荐顺序

```mermaid
flowchart LR
    A["account-migration export"] --> B["cleanup-audit"]
    B --> C["environment-check"]
    C --> D["用户登录新账号"]
    D --> E["候选范围 Markdown 摘要"]
    E --> F["用户选择恢复类别"]
    F --> G["最终 plan + Markdown 概述"]
    G --> H["用户确认 SHA/diff"]
    H --> I["退出 Claude Desktop"]
    I --> J["restore"]
    J --> K["verify + UI 验收"]
    K --> L["保留或 rollback"]
```

## 安装与运行

在本子技能目录 `claude-utils/account-migration/` 中使用 uv：

```bash
cd /Users/example/path/to/claude-utils/account-migration
~/.local/bin/uv run claude-account-migration --help
```

源码、测试和依赖锁均由本技能独立维护：

| 内容 | 路径 |
| --- | --- |
| Python 源码 | `account-migration/src/claude_migration/` |
| 测试与 fixture | `account-migration/tests/` |
| 项目与依赖锁 | `account-migration/pyproject.toml`、`account-migration/uv.lock` |

固定子命令：

```text
claude-account-migration audit
claude-account-migration export
claude-account-migration plan
claude-account-migration restore
claude-account-migration verify
claude-account-migration rollback
```

工具没有 `--force`，不能跳过 blocked、计划/回执哈希、目标当前哈希或 Desktop 运行检查。

## 命令

### audit

```bash
~/.local/bin/uv run claude-account-migration audit \
  --source-home /Users/example \
  --desktop-root '/Users/example/Library/Application Support/Claude'
```

只读盘点允许导出的源路径、排除的运行态、告警和阻止项。

### export

```bash
~/.local/bin/uv run claude-account-migration export \
  --source-home /Users/example \
  --desktop-root '/Users/example/Library/Application Support/Claude' \
  --output-parent '/Users/example/Desktop/Claude Backup'
```

输出目录格式：`claude-backup-YYYYMMDD-HHMMSS/`。写入期间使用同名 `.partial`，所有 manifest 记录通过校验后才原子改名。

### plan

```bash
~/.local/bin/uv run claude-account-migration plan \
  --backup '/Users/example/Desktop/Claude Backup/claude-backup-20260807-120000' \
  --target-home /Users/example \
  --target-desktop-root '/Users/example/Library/Application Support/Claude' \
  --path-map '{"/old/project":"/new/project"}'
```

plan 只写备份包的 `migration-staging/<UUID>/`，不修改新账号 Home 或 Desktop 数据。输出：

| 字段 | 含义 |
| --- | --- |
| `planPath` | `restore-plan.json` |
| `diffPath` | 本地 Markdown 差异清单 |
| `planSha256` | restore 必须完整确认的哈希 |
| `operationCount` | 配置、会话和插件清单操作数 |
| `sessionCount` | 迁移的 CLI 主会话数 |
| `blockedCount` | 未解决阻止项数量 |

### 恢复范围选择门禁

恢复前必须先在对话中给出类别级 Markdown 摘要，再由用户明确选择。计划文件和 diff 是审计依据，不能代替对话说明；没有用户选择时不得默认全量恢复。

候选摘要使用以下结构，不展示配置值或具体会话内容：

| 恢复类别 | 可恢复状态或数量 | 处理方式 |
| --- | --- | --- |
| `settings.json` | 存在/不存在 | 全量覆盖或排除 |
| `CLAUDE.md` | 存在/不存在 | 全量覆盖或排除 |
| 用户扩展资产 | 按 `skills/`、`agents/`、`commands/`、`rules/`、`output-styles/` 分别列出是否存在 | 用户可按子目录选择，不展开文件名或内容 |
| 状态栏 | 存在/不存在 | 恢复 `statusline-command.sh` 或排除 |
| MCP | 存在/不存在 | 仅字段级合并账号无关内容 |
| 插件 | 清单项数量 | 仅按 ID/marketplace 使用官方命令重装 |
| 纯 CLI Session | N 条 | 仅恢复到 CLI `/resume` |
| Desktop Code Session | N 条 | 仅恢复到 Desktop 侧边栏 |
| Desktop D01–D04 | 分别标记存在/不存在 | 仅白名单字段合并 |

Session 摘要只允许说明类型、数量、恢复界面和是否包含伴随数据。不得列出标题、正文摘要、项目路径、时间、Session ID、tool-use ID、Thinking signature、account/org UUID；Auto Memory、file-history、tool-results 和 Subagent 记录随所选 Session 迁移，不逐项展开。

用户选择后，再输出一张“纳入/排除”Markdown 表格作为选择记录。最终 plan 必须与该记录逐类一致；不一致时废弃并重新生成，禁止直接修改 `restore-plan.json`、manifest 或旧计划哈希。

最终执行前还要在对话中给出类别级 Markdown 概述、CLI/Desktop 会话数量与去向、操作数、blocked 数量、plan/diff 路径和完整 SHA-256。用户选择恢复范围与用户确认执行是两个独立动作，不能合并推断。

### restore

```bash
~/.local/bin/uv run claude-account-migration restore \
  --plan '/path/to/restore-plan.json' \
  --confirm-plan-sha256 '<64位计划哈希>'
```

写入前把所有既有目标保存到新账号 Home 下的 `.claude-migration-backup/<UUID>/`。普通文件和软链接均使用目标同目录临时节点与 `os.replace` 原子发布。

若 plan 包含 Desktop 偏好或 Desktop Code 会话，Claude Desktop 必须已退出；audit、export 和 plan 不要求退出。

### verify

```bash
~/.local/bin/uv run claude-account-migration verify \
  --receipt '/path/to/restore-receipt.json'
```

检查目标哈希、JSON/JSONL 可解析性、`persistedOutputPath` 和 Desktop `cliSessionId` 对应的已恢复 JSONL。机器校验后仍需人工检查 CLI `/resume` 和 Desktop 侧边栏。

### rollback

```bash
~/.local/bin/uv run claude-account-migration rollback \
  --receipt '/path/to/restore-receipt.json' \
  --confirm-receipt-sha256 '<64位回执哈希>'
```

回滚前确认所有目标仍等于恢复后的哈希；如果用户在恢复后又修改了目标，回滚停止，避免覆盖新变化。回滚成功后删除本次精确 UUID 备份目录。

## 迁移矩阵

| 类别 | 源 | 策略 | 新账号结果 |
| --- | --- | --- | --- |
| Claude Code 设置 | `~/.claude/settings.json` | 禁止字段扫描后全量恢复 | 覆盖同名文件 |
| 全局规则 | `~/.claude/CLAUDE.md` | 全量恢复 | 覆盖同名文件 |
| 用户扩展资产 | `skills/`、`agents/`、`commands/`、`rules/`、`output-styles/` | 保留普通文件与软链接语义 | 原目录写入 |
| 状态栏 | `statusline-command.sh` | 全量恢复 | 覆盖同名文件 |
| MCP | 旧 `~/.claude.json` 的全局/项目 `mcpServers` | 字段级合并 | 保留新账号其他字段 |
| 插件 | installed plugin ID 与 marketplace 名称 | 官方命令重新安装 | 不复制 cache/installPath |
| 纯 CLI 会话 | `~/.claude/projects/` + 伴随目录 | 新 CLI Session ID | 只出现在 CLI `/resume` |
| Desktop Code 会话 | CLI JSONL + `claude-code-sessions/.../local_*.json` | 新 CLI ID + 新 local ID | 当前账号 Desktop 侧边栏 |
| Auto Memory | 项目 `memory/` | 随项目恢复 | 目标项目编码目录 |
| file-history | Session ID 目录 | 随新 CLI ID 重命名 | `~/.claude/file-history/<新ID>` |
| Desktop D01 | `config.json` | `locale`、`userThemeMode` 白名单合并 | 保留新账号其他字段 |
| Desktop D02 | `window-state.json` | 窗口位置/尺寸/最大化状态白名单合并 | 不带账号状态 |
| Desktop D03 | `claude_desktop_config.json.preferences` | 菜单栏、侧边栏允许字段合并 | `*ByAccount` 拒绝 |
| Desktop D04 | Electron `Preferences` | `spellcheck` 白名单合并 | 设备、媒体、认证状态不迁移 |

## 永不自动迁移

| 数据 | 处理 |
| --- | --- |
| OAuth、Cookie、Token、API Key | 排除或 blocked；用户手动重新登录/录入 |
| 账号 UUID、组织 UUID | 不从旧配置写入；Desktop 目标只使用新账号当前目录 |
| machine/device ID | 不迁移 |
| `*ByAccount` 映射 | blocked |
| telemetry、debug、tasks、jobs、session-env、security | 不进入迁移包 |
| Desktop Cookies/Local Storage/WebStorage/cache | 不进入迁移包 |
| 插件缓存与 installPath | 不复制 |
| `remoteMcpServersConfig` | Desktop 会话变换时清空 |
| 未完整映射的 `bridgeSessionIds` | 清空 |

## 备份包结构

```text
claude-backup-YYYYMMDD-HHMMSS/
├── manifest.json
├── source-version.json
├── config/
│   ├── claude/
│   ├── mcp.json
│   └── plugins.json
├── cli-sessions/
├── desktop-code-sessions/
├── desktop-preferences/
├── reports/audit.json
└── migration-staging/
```

根目录和内部真实目录使用 `0700`。普通文件权限不比源文件更宽；软链接哈希计算其 link target UTF-8 字节。

恢复前会拒绝：

- manifest 记录缺失、类型变化或哈希变化；
- 备份包中出现 manifest 未记录的额外 payload；
- source/target 路径越界；
- staging source 自 plan 后变化；
- 当前目标自 plan 后变化。

## 脱敏 merge patch

MCP 和 Desktop 偏好不能把完整新账号配置写入旧备份 staging，否则会在本地形成新旧账号身份共存记录。

plan 因此只保存：

```json
{
  "schemaVersion": 1,
  "kind": "mcp",
  "expectedCurrentSha256": "<目标当前文件哈希或null>",
  "exported": {
    "mcpServers": {},
    "projectMcpServers": {},
    "manualFields": []
  }
}
```

新账号当前完整对象只在 restore 进程内存中参与合并，最终直接写回目标；旧备份 staging 不保存新账号 OAuth、Token、账号 UUID 或设备字段。

`restore-plan.json` 仍会包含本地目标路径和新生成的 Session ID，用于可审核恢复。它不会被 Claude 应用自动读取或上传，但仍应按敏感本地迁移资产保管；验收完成后可归档或删除对应 staging 计划。

## 会话 ID 规则

| 字段 | 行为 |
| --- | --- |
| CLI JSONL 文件名 | 新 UUID4 |
| JSONL 中完全等于旧 Session ID 的字符串 | 替换为新 CLI ID |
| 任意正文中只包含旧 UUID 的子串 | 不替换 |
| 已审核路径前缀 | 只在完整目录边界命中时替换 |
| 消息 `uuid/parentUuid` | 保留 |
| Tool-use / Tool-result ID | 保留 |
| Thinking block 与 signature | 保留 |
| API message/request ID | 保留 |
| 历史时间戳 | 保留 |
| Desktop `sessionId` | 新 `local_UUID4` |
| Desktop `cliSessionId` | 新 CLI ID |

修改 Tool-use ID、Thinking signature、消息图或历史时间会破坏本地记录内部一致性，却不能证明服务端不可关联，因此本工具明确不做。

## 路径映射

`--path-map` 必须是字符串到字符串的 JSON 对象。建议至少覆盖 cwd 变化：

```json
{
  "/Users/old/project-a": "/Users/new/project-a"
}
```

替换只接受：

1. 字符串完全等于旧 CLI Session ID；
2. 字符串等于旧路径，或以下一字符为 `/` 的旧路径目录前缀。

例如旧前缀 `/Users/old/project` 不会误改 `/Users/old/projectile`。

## 插件与手动字段

`config/plugins.json` 只含插件 ID 和 marketplace 名称。恢复计划的 `reinstall` 操作不复制缓存，也不会自动执行网络安装；技能应使用 Claude 官方插件命令逐项重新安装。

`config/mcp.json.manualFields` 只记录被移除秘密的 JSON Pointer，不包含秘密值。对应 Token、header、env 值由用户在新账号环境手动重新录入。

## blocked 处理

| blocked 类型 | 处理 |
| --- | --- |
| settings 身份/凭证字段 | 查看 JSON Pointer，先移除或更新规则；不输出值 |
| manifest 不一致 | 重新从源导出；不要修补哈希 |
| 多个 Desktop account/org 目录 | 确认当前新账号目录，清理旧本地残留后重新 plan |
| Desktop 元数据 schema 无效 | 更新支持规则或保留备份，不猜测字段 |
| cwd 未映射 | 补全 `--path-map` 后重新 plan |
| 目标自 plan 后改变 | 重新 plan，不复用旧哈希 |
| Desktop 正在运行 | 退出应用后重新 restore，不强制覆盖 |

## 回执与清理

回执位于：

```text
<target-home>/.claude-migration-backup/<UUID>/restore-receipt.json
```

它记录操作、before/after 哈希和本次备份目录，不保存配置值。UI 验收前不要删除。

验收通过后：

1. 确认不再需要 rollback；
2. 归档或删除备份包中的对应 `migration-staging/<plan-id>/`；
3. 按用户的数据保留策略处理原始迁移包；
4. 不把迁移包放入项目 Git 仓库、云同步或会被 Claude 自动读取的工作目录。

## 已知限制

1. Claude 本地数据结构可能随版本变化；未知结构默认 blocked。
2. 机器校验不能代替 CLI `/resume` 和 Desktop 侧边栏的真实 UI 验收。
3. 恢复相同正文、规则、技能、路径或操作习惯仍可能造成内容层关联。
4. 本工具不知道 Anthropic 服务端保留了哪些信号，不能承诺避免风控或封号。
5. 纯 CLI → Desktop Code 是独立的第四子技能，不属于账号迁移。

## 故障处理

| 现象 | 处理 |
| --- | --- |
| 导出留下 `.partial` | 不删除源数据；检查错误后重新导出，不能把 partial 当完成备份 |
| plan `blockedCount > 0` | 查看本地 diff，修正根因后重新 plan |
| restore 返回 PlanHashMismatch | 重新读取当前 plan 哈希；不要复用旧确认值 |
| restore 后 verify 失败 | 停止使用目标，保留回执并评估 rollback |
| rollback 提示目标又被修改 | 先备份新变化，人工决定冲突，不强制覆盖 |
| rollback 提示备份目录不安全 | 回执被修改或来源不可信；停止执行 |
| Desktop 侧边栏未显示 | 确认当前 account/org 目录、local 元数据与新 CLI JSONL，再决定 rollback |
| CLI `/resume` 未显示 | 检查目标项目编码目录和 cwd path-map，不创建 Desktop 元数据补救 |
