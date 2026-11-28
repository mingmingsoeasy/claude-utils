# Claude CLI to Desktop

## 目标

把用户明确选择的一条纯 Claude CLI 会话显示到当前 Claude Desktop Code 侧边栏，同时继续使用原 `~/.claude/projects/<project>/<cliSessionId>.jsonl`，保持 CLI `--resume` 可用。

本技能不属于账号迁移必选步骤，不处理账号清理、配置恢复、凭证、设备指纹或网络环境。

## 模式选择

| 模式 | 原理 | 兼容性 | 写入控制 | 推荐 |
| --- | --- | --- | --- | --- |
| 产品内置模式 | `claude --resume <id>` 后执行 `/desktop`，由 Claude Code 保存并用 Desktop deep link 打开 | 最高，随产品版本维护 | 由 Claude Code/Desktop 管理 | 默认 |
| 离线模式 | 依据当前账号同版本模板，新建一个 `local_UUID.json` 引用原 CLI JSONL | 依赖未公开本地 schema | plan/context 哈希、原子 create、verify、rollback | 仅显式要求时，experimental |

Anthropic 的公开 CLI 参考确认 `claude --resume <session-id>` 是受支持入口；当前本机 Claude Code 2.1.222 的内置命令实现还包含 `/desktop`，会保存当前 Session 并打开 Claude Desktop。`/desktop` 未在当前公开 CLI 参考中单独列出，因此每次使用前仍要以本机 `/help` 和实际结果为准。

官方参考：

- https://docs.anthropic.com/en/docs/claude-code/cli-usage

## 安装与运行

离线工具在本子技能目录 `claude-utils/cli-to-desktop/` 中使用 uv：

```bash
cd /Users/example/path/to/claude-utils/cli-to-desktop
~/.local/bin/uv run claude-cli-to-desktop --help
```

源码、测试和依赖锁均由本技能独立维护；账户迁移核心通过本地项目依赖复用，不在本技能内复制：

| 内容 | 路径 |
| --- | --- |
| Python 源码 | `cli-to-desktop/src/claude_cli_to_desktop/` |
| 测试与 fixture | `cli-to-desktop/tests/` |
| 项目与依赖锁 | `cli-to-desktop/pyproject.toml`、`cli-to-desktop/uv.lock` |

## 关键边界

```mermaid
flowchart LR
    A["现有 CLI JSONL"] --> B["原 cliSessionId 保持不变"]
    B --> C["CLI --resume 继续可用"]
    B --> D["新 local_UUID.json"]
    D --> E["Desktop Code 侧边栏"]
```

离线模式只新建 D，不复制 A。它不会：

- 修改 JSONL 文件名或正文；
- 重命名 `<sessionId>/tool-results/` 等伴随目录；
- 修改消息 UUID、父子图、Tool-use/Tool-result ID；
- 修改 Thinking block、signature 或历史时间；
- 把旧账号/组织 UUID 写入当前 Desktop 目录；
- 承诺相同正文不会形成内容层关联。

## 候选分类

不带 Session ID 的 inspect：

```bash
cd /Users/example/path/to/claude-utils/cli-to-desktop
~/.local/bin/uv run claude-cli-to-desktop inspect
```

输出只包含候选数量、Session ID、JSONL 和项目编码目录，不输出正文或标题。

候选必须满足：

1. 文件位于 `~/.claude/projects/<encoded-project>/<canonical-uuid>.jsonl`；
2. 文件 UUID 不等于当前 Desktop 元数据的 `cliSessionId`；
3. 文件 UUID 不等于 Desktop `sessionId` 去除 `local_` 后的值；
4. 文件 UUID 不等于 `forkedFromSessionId` 去除 `local_` 后的值。

第 2–4 条用于排除当前 Desktop 会话、Desktop fork 暂存数据和已有关联。合法 fork JSONL 内可以保留多个历史 Session ID；离线转换按文件名引用，不改正文。

选定后执行：

```bash
~/.local/bin/uv run claude-cli-to-desktop inspect \
  --session-id '<完整UUID>'
```

标题回退顺序：最新 `custom-title` → 最新 `summary` → 首条非空 user 纯文本前 80 字 → `Imported CLI session`。

## 产品内置模式

在原项目目录：

```bash
claude --resume '<完整UUID>'
```

进入交互界面后输入：

```text
/desktop
```

当前本机实现会先保存 Session，再尝试打开 Desktop。若提示 Desktop 未安装、版本过低或打开失败，停止并处理提示；不要改为手工复制 JSONL。

## 离线模式

### 1. inspect

```bash
~/.local/bin/uv run claude-cli-to-desktop inspect \
  --session-id '<完整UUID>' \
  --desktop-account-dir '<inspect 返回的当前账号目录>'
```

多个账号/组织目标时必须显式提供 `--desktop-account-dir`，工具不猜测。

### 2. plan

从同一当前账号目录选一份能通过 inspect 的 `local_*.json` 模板：

```bash
~/.local/bin/uv run claude-cli-to-desktop plan \
  --session-id '<完整UUID>' \
  --template '<当前账号目录/local_UUID.json>' \
  --desktop-account-dir '<当前账号目录>'
```

默认 plan 目录：`~/.claude/cli-to-desktop-plans/<UUID>/`。

产物：

```text
<plan-id>/
├── conversion-context.json
├── restore-plan.json
└── staging/local_UUID.json
```

| 哈希 | 保护范围 |
| --- | --- |
| `contextSha256` | 原 Session ID、JSONL 路径/哈希、CLI 全树哈希、Desktop 目标 |
| `planSha256` | context 哈希、唯一 create 操作、source/target 和预期元数据哈希 |

plan 目录不能位于 CLI `projects/` 或 Desktop `claude-code-sessions/` 内。

### 3. install

先退出 Claude Desktop，然后执行：

```bash
~/.local/bin/uv run claude-cli-to-desktop install \
  --plan '<plan-id>/restore-plan.json' \
  --confirm-plan-sha256 '<完整64位哈希>'
```

写入前重新检查：

- plan/context 哈希；
- 原 JSONL 和整个 CLI projects 树未变化；
- 暂存元数据 schema 与哈希；
- 目标 `local_UUID.json` 不存在；
- Claude Desktop 已退出。

工具没有 `--force`。`create` 操作绝不覆盖已有目标。

### 4. verify

Desktop 仍关闭时执行：

```bash
~/.local/bin/uv run claude-cli-to-desktop verify \
  --receipt '<receipt-path>'
```

机器检查：

- receipt、plan、context 和目标哈希一致；
- 元数据符合当前严格 schema；
- `cliSessionId` 唯一对应原 JSONL；
- cwd、创建/活动时间与 JSONL 统计一致；
- MCP、bridge、权限更新、spawn、fork/error 等模板会话态为空或缺失；
- CLI projects 树与 plan 时一致。

### 5. 四项真实验收

| 验收项 | 通过标准 |
| --- | --- |
| 侧边栏 | 新标题可见，没有重复条目 |
| 正文与工具 | 历史顺序、Thinking 和 Tool Result 正常渲染 |
| Desktop 继续 | 发送一轮新消息成功 |
| CLI Resume | 同一原 Session ID 再次 `claude --resume` 可打开，并包含新轮次 |

### 6. rollback

任一验收失败时先退出 Desktop：

```bash
~/.local/bin/uv run claude-cli-to-desktop rollback \
  --receipt '<receipt-path>' \
  --confirm-receipt-sha256 '<完整64位哈希>'
```

回滚只删除本次新建的 `local_UUID.json`。若目标在 install 后已变化，回滚停止，避免覆盖 Desktop 新写入。

## 当前 Desktop schema

当前本机 Claude Desktop 1.26832.0 实测 6 条元数据、6 种可选字段组合。严格模型允许以下字段，其他字段默认 blocked：

| 分类 | 字段 | 新元数据策略 |
| --- | --- | --- |
| 主引用 | `sessionId`、`cliSessionId` | 新 local UUID；保留原 CLI ID |
| 路径 | `cwd`、`originCwd` | 从原 JSONL 提取 |
| 时间 | `createdAt`、`lastActivityAt`、`lastFocusedAt` | 从 JSONL 最早/最晚时间生成 |
| 当前偏好 | `model`、`effort`、`permissionMode`、`chromePermissionMode` | 从当前账号模板复制 |
| 显示 | `title`、`titleSource`、`isArchived`、`completedTurns` | 由 CLI 统计生成；归档固定 false |
| 稳定布尔偏好 | `classifierSummaryEnabled`、`reportFindingsCard` | 从当前模板复制 |
| 固定清空 | `remoteMcpServersConfig`、`bridgeSessionIds`、`alwaysAllowedReasons`、`sessionPermissionUpdates`、`spawnSeed` | 空数组/空对象 |
| 可选且省略 | `promptSuggestion`、`sessionSettings`、`writtenBranches`、`forkedFromSessionId`、`error`、`errorAt` | 不写入新元数据 |

schema 出现未知字段或类型变化时，离线模式停止，优先改用产品内置 `/desktop`。

## 安全与关联说明

离线模式减少的是本地旧账号身份字段，不是内容关联：

| 信号 | 本技能行为 |
| --- | --- |
| 账号/组织 UUID | 只使用当前 Desktop 目标目录；不写入元数据正文 |
| OAuth、Token、Cookie、设备 ID | 不读取、不复制 |
| CLI Session ID | 原样保留，因为 CLI 与 Desktop 必须引用同一 JSONL |
| 历史正文、路径、写作风格 | 原样保留，仍可能形成内容层关联 |
| 服务端记录 | 不可见；不作“不会风控/封号”的承诺 |

若目标是最大化账号隔离，而不是恢复工作连续性，最安全的选择仍是不把旧正文暴露给新账号环境。

## 故障处理

| 现象 | 处理 |
| --- | --- |
| 候选为零 | 确认会话是否已在 Desktop 可见、路径是否为标准 `~/.claude/projects` |
| 多个 Desktop 目标 | 显式指定当前账号/组织目录，不按修改时间猜测 |
| template schema unsupported | 使用产品内置 `/desktop`；不要忽略未知字段 |
| CLI source changed | 重新 inspect/plan，不复用旧哈希 |
| Desktop metadata target exists | 重新 plan 生成新 local UUID，不覆盖 |
| Desktop 正在运行 | 退出应用后重试 install/rollback |
| verify 失败 | 保持 Desktop 关闭并 rollback |
| Desktop 继续后 verify 报 CLI 树变化 | 这是继续对话后的预期变化；以四项 UI 验收为准，不复用旧 plan 重装 |
