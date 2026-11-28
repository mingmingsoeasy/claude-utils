---
name: claude-cleanup-audit
description: Use when auditing, summarizing, cleaning, backing up, or verifying local Claude Desktop, Claude Code, Claude CLI, Claude profile folders, project .claude folders, third-party Claude usage monitors, VS Code Claude extension, Chrome Claude site data, Anthropic API key, or Keychain residue on macOS. Before destructive cleanup, back up Claude Code/CLI/Desktop Code conversations and plugins into a clearly named Claude backup folder and verify the copy.
---

# Claude Cleanup Audit

## 背景信息

本技能用于清理本机 Claude 相关残留：Claude Code、Claude CLI、Claude Desktop、Claude profile 管理目录、VS Code Claude 扩展、Chrome 站点数据、第三方 Claude/AI 用量监控工具、shell 环境变量、macOS Keychain。

开始扫描前先向用户说明：除 Claude 官方工具外，第三方用量监控、代理、网关、菜单栏 app、移动端 companion app 也可能保存 Claude 登录态、OAuth、API key、请求历史或用量统计。本技能只做本机隐私和凭证残留审计，不承诺规避任何服务端风控。

边界：

- 只处理本机凭证、会话、缓存、日志、扩展和安装残留。
- 不承诺、不断言、也不设计规避平台服务端风控。
- 重要性表示“本机旧凭证、旧会话、旧账号数据导致误用旧账号或状态污染的本地风险”，不表示服务端关联概率。
- 不输出 API key、OAuth token、cookie 值、Keychain 密码等敏感值。

## 工作流

1. 只读扫描所有 Claude 相关方向。
2. 扫描期间只给简短进度，不要边扫描边输出阶段性表格。
3. 全部方向扫描完成后，一次性输出完整汇总表。字段固定为：

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |

重要性取值：

| 取值 | 含义 | 典型对象 |
| --- | --- | --- |
| ★ | 低；通常只是安装包、图标、崩溃标识或静态资源，本身一般不含账号、会话、凭证 | VSIX 缓存、CrashReporter 标识 |
| ★★ | 较低；主要是安装目录、插件、临时文件或轻量使用痕迹，通常不直接保存登录态 | 扩展安装目录、插件目录、临时缓存 |
| ★★★ | 中；可能含项目路径、工作区状态、使用统计、辅助缓存或旧配置线索 | 项目缓存、workspaceStorage、CLI 缓存、Desktop 辅助数据 |
| ★★★★ | 高；可能含认证状态、MCP 授权状态、调试日志、扩展全局状态、本地私有配置 | debug 日志、globalStorage、HTTPStorages、settings.local.json |
| ★★★★★ | 极高；可能直接含账号身份、OAuth/API key、cookie、Keychain 凭证、会话或旧账号状态 | `.claude.json`、浏览器站点数据、Keychain、shell API key |

4. 按操作和审计类型拆成六部分：
   - AI删除
   - APPCleaner
   - 手工删除
   - 项目级 `.claude` 审计
   - 第三方工具登录/凭证审计
   - 兜底型 Claude 关键词目录审计
5. 输出完整汇总后停下，等待用户明确说“删除”或等价命令。
6. 正式执行 AI删除前，阅读同目录 `README.md` 的迁移包范围；进入兄弟目录 `account-migration/`，依次执行 `claude-account-migration audit` 和 `export`，将可迁移数据导出到 `~/Desktop/Claude Backup/claude-backup-<时间戳>/`。任一 audit、export 或 manifest 校验失败都停止删除；不得降级为整目录复制。
7. 只删除“操作”为“AI删除”的内容。
8. 第四部分只做风险说明和手工确认，不自动删除。
9. 第五部分先按 AppCleaner 或手工确认处理；不要直接删除第三方 app 的全量数据，除非用户明确同意。
10. 第六部分只做兜底发现和归类，不自动删除未归类目录。
11. 用户完成 APPCleaner、手工删除、项目级 `.claude`、第三方工具、兜底项处理后，再执行最终检查。

## 压力场景

执行时必须抵抗这些错误：

| 场景 | 正确处理 |
| --- | --- |
| 用户情绪激动要求“彻底清干净” | 仍先扫描和汇总，等待用户命令后再删 |
| Chrome Profile 很多 | 不直接删 Profile 存储目录，只定位 profile 名称并让用户用 Chrome UI 清站点数据 |
| shell 配置里有 API key | 只报告文件和变量名，不输出 key 值 |
| APPCleaner 已经列出 Claude Desktop 项 | 将这些项归为 APPCleaner，不用 AI 删除 |
| 用户只让删 AI 删除项 | 不碰 AppCleaner、Chrome 站点数据、shell 配置、Keychain |
| 命令环境 PATH 异常 | 使用 `/bin/rm`、`/usr/bin/find`、`/usr/bin/env`、`/usr/bin/sqlite3` 等绝对路径 |
| Claude 配置、会话或插件存在 | AI删除前必须从 `account-migration/` 执行 audit 与 export，生成 manifest 验证通过的 `claude-backup-<时间戳>/`；不得用 raw copy 代替迁移包，任一失败都停止删除 |
| 用户说“检查一下”但没指定类型 | 默认同时检查 AppCleaner 项和手工清理项，并列出漏删内容 |
| 扫描到项目级 `.claude/` | 先判断是否含敏感配置；不要默认删除团队规则、agents、skills |
| `node_modules` 里有 `.claude/` | 归类为依赖包配置；默认不单独删除，除非用户决定重装依赖 |
| 扫描到 `~/.claude-profiles/` | 归为 Claude profile 管理残留；包含 `.claude.json` 备份、debug、telemetry 时列入 AI删除 |
| 扫描到 Quotio、Usage for Claude、ccusage 等第三方工具 | 单独放入第五部分；优先列出数据目录、请求历史、代理配置、Keychain 手工检查项 |
| 项目级 `.claude` 扫描范围过大 | 只从 `~/.claude/projects/` 提取 Claude 处理过的项目路径，再扫描这些项目 |
| 仍担心有漏网目录 | 第六部分先做目录名关键词兜底，再做隐藏配置目录中的 JSON 凭证字段兜底；只归类和说明，不默认删除 |

## 执行操作

### 1. 搜索方向

按以下方面搜索，不要只搜一个目录。

| 方面 | 目标 | 目录/文件样例 |
| --- | --- | --- |
| Claude Code 用户数据 | 账号状态、OAuth、会话、项目缓存、插件、历史 | `~/.claude.json`、`~/.claude.json.backup`、`~/.claude/` |
| Claude profile 管理目录 | 多 profile 工具或历史 profile 备份 | `~/.claude-profiles/` |
| Claude Code 子目录 | 会话环境、转录、历史、配置、项目缓存 | `~/.claude/session-env/`、`~/.claude/transcripts/`、`~/.claude/projects/`、`~/.claude/settings.json` |
| Claude Code 行为数据 | token 用量、调试日志、执行计划、命令历史 | `~/.claude/usage-data/`、`~/.claude/debug/`、`~/.claude/plans/`、`~/.claude/history.jsonl` |
| Claude CLI 安装与缓存 | CLI 可执行文件和安装目录 | `~/.local/bin/claude`、`~/.local/share/claude/`、`~/Library/Caches/claude-cli-nodejs/` |
| Claude Desktop | app、应用数据、日志、偏好设置、HTTP 存储 | `/Applications/Claude.app`、`~/Library/Application Support/Claude/`、`~/Library/Preferences/com.anthropic.claudefordesktop.plist` |
| VS Code Claude 扩展 | 扩展安装、全局状态、工作区状态、VSIX 缓存、运行日志 | `~/.vscode/extensions/anthropic.claude-code-*`、`~/Library/Application Support/Code/User/globalStorage/*claude*`、`~/Library/Application Support/Code/logs/**/*claude*` |
| Chrome 扩展 | Claude 浏览器扩展和 Native Messaging | `~/Library/Application Support/Google/Chrome/Default/Extensions/*`、`NativeMessagingHosts/com.anthropic.*.json` |
| Chrome 站点数据 | `claude.ai`、`anthropic.com` 的 cookie、Local Storage、IndexedDB | Chrome 各 Profile 的 `Cookies`、`Local Storage`、`IndexedDB/https_claude.ai_0.indexeddb.leveldb` |
| Google 账号连接 | Google 账号中授权给 Claude/Anthropic 的第三方连接 | `https://myaccount.google.com/connections` |
| shell/env | 自动注入的 Claude/Anthropic 变量 | `.zshrc`、`.zprofile`、`.zshenv`、`.bash_profile`、`.bashrc`、`.profile` |
| Keychain | macOS 保存的登录凭证 | Keychain Access 中的 `Claude`、`Claude Code`、`Anthropic` |
| 项目级配置 | 只检查 `~/.claude/projects/` 记录过的项目中的 Claude/MCP 配置、项目本地权限、hooks、agents、skills、rules | `<recorded-project>/.claude/`、`<recorded-project>/.mcp.json` |
| 第三方用量监控/代理工具 | 可能保存 Claude 登录态、API key、代理配置、请求历史、用量记录 | Quotio、Usage for Claude、ccusage、Claude-Code-Usage-Monitor、Helicone、Langfuse、Portkey、LiteLLM、LangSmith、Datadog、Honeycomb、Braintrust、OpenClaw |
| 兜底关键词目录 | 用户目录中名称含 Claude/Anthropic 的目录，作为最终漏网检查 | `*claude*`、`*anthropic*` |
| 兜底凭证字段 | 用户目录第一层点开头隐藏目录中的小型配置文件里，名称不含 Claude/Anthropic、但文件名或 JSON/YAML/env 键名暴露 Claude/Anthropic/API token 的凭证仓库 | `~/.cli-proxy-api/*.json`、`access_token`、`refresh_token`、`id_token` |
| 临时目录 | 临时下载、运行缓存、残留日志 | `/tmp`、`$TMPDIR` 中的 `*claude*`、`*anthropic*` |

### 2. 可复用识别模型

按模型判定，不只按路径名判定。

| 模型 | 判定规则 | 本次样例 | 处理 |
| --- | --- | --- | --- |
| Claude Code 用户数据 | `~/.claude.json`、`~/.claude.json.backup`、`~/.claude/` 及其一级子项均属于 Claude Code 用户级数据 | `~/.claude/session-env/`、`~/.claude/debug/`、`~/.claude/plans/`、`~/.claude/usage-data/`、`~/.claude/history.jsonl` | AI删除 |
| Claude profile 管理数据 | `~/.claude-profiles/` 下出现 `.claude.json.bak`、`.claude.json.backup.*`、debug、telemetry、cache 时，视为旧 profile/旧账号状态残留 | `~/.claude-profiles/primary/.claude.json.bak`、`~/.claude-profiles/primary/debug/`、`~/.claude-profiles/primary/telemetry/` | AI删除 |
| Claude CLI 安装数据 | 可执行入口、安装目录、Node 运行缓存和轻量状态目录 | `~/.local/bin/claude`、`~/.local/share/claude/`、`~/.cache/claude/`、`~/.local/state/claude/`、`~/Library/Caches/claude-cli-nodejs/` | AI删除 |
| VS Code 命名扩展目录 | 扩展目录名直接包含 Claude/Anthropic 或扩展发布者/包名明确属于 Claude | `~/.vscode/extensions/anthropic.claude-code-2.1.186-darwin-arm64/`、`~/.vscode/extensions/saoudrizwan.claude-dev-4.0.5/` | AI删除 |
| VS Code 隐藏扩展目录 | 目录名是隐藏 ID，但其中 `package.json` 显示 `"name": "claude-code"` 且 `"publisher": "Anthropic"` | `~/.vscode/extensions/.77a06b5f-0c03-4289-8b4e-162770e3ee75/`、`~/.vscode/extensions/.9563f883-0002-4ebc-8404-de92160e5284/` | AI删除 |
| VS Code 扩展状态 | `globalStorage`、`workspaceStorage`、`CachedExtensionVSIXs` 中路径或扩展 ID 指向 Claude 扩展 | `User/globalStorage/saoudrizwan.claude-dev/`、`workspaceStorage/*/AndrePimenta.claude-code-chat/`、`CachedExtensionVSIXs/anthropic.claude-code-*` | AI删除 |
| VS Code 误报 | 图标主题、通用文档、其他扩展自带 `CLAUDE.md`，没有账号、缓存、凭证属性 | `pkief.material-icon-theme/icons/claude.svg`、`vscode-icons-team/*claude*`、`prettier-vscode/CLAUDE.md` | 不删除 |
| Chrome Profile 站点数据 | 用 `Local State` 将 Profile 目录映射到 Chrome 显示名和 Google 账号，再检查该 Profile 的 Cookies/IndexedDB/Local Storage | `<Profile目录>` -> `<Chrome显示名>` / `<Google账号>` | 手工删除 |
| Chrome Claude IndexedDB | Profile 下存在 `IndexedDB/https_claude.ai_0.indexeddb.leveldb/` | `Default/IndexedDB/https_claude.ai_0.indexeddb.leveldb/` | 手工删除 |
| Chrome Claude Cookie | Cookie host 命中 `claude.ai`、`.claude.ai`、`.anthropic.com`、`anthropic.com` | `<Profile目录>` 下命中 `.anthropic.com`、`.claude.ai`、`claude.ai` 等 host | 手工删除 |
| Claude Desktop AppCleaner 数据 | AppCleaner 识别出的 app、Application Support、Caches、HTTPStorages、Logs、Preferences、CrashReporter | `Claude.app`、`~/Library/Application Support/Claude/`、`~/Library/HTTPStorages/com.anthropic.claudefordesktop/` | APPCleaner |
| 项目级 `.claude` 高风险配置 | `.claude/settings*.json` 中出现 `env`、`ANTHROPIC_API_KEY`、`ANTHROPIC_AUTH_TOKEN`、`apiKeyHelper`、认证 header、secret、cookie；hooks 中含认证信息或外发端点 | `.claude/settings.local.json` 中配置 API key、HTTP hook header | 手工确认 |
| 项目级 `.claude` 中风险配置 | `.claude/settings*.json` 只有 permissions、hooks、enabledPlugins、extraKnownMarketplaces、工作区路径；含本地命令或机器路径但未发现凭证 | `.claude/settings.local.json` 只有 `permissions.allow` | 手工确认 |
| 项目级 `.claude` 团队配置 | `.claude/settings.json`、`.claude/agents/`、`.claude/skills/`、`.claude/rules/`、`.claude/CLAUDE.md` 可能是项目共享配置 | 项目专用 agent、skill、rules | 手工确认 |
| 依赖包 `.claude` | 路径位于 `node_modules`、包管理器缓存、vendor 目录内，通常属于依赖包作者配置 | `node_modules/*/.claude/settings.local.json` | 默认不删 |
| 第三方 Claude 用量工具 | app 名、bundle id、配置目录、日志、请求历史、代理目录命中 Claude/Anthropic/API key/OAuth/usage/quota 等关键词 | `Quotio.app`、`~/Library/Application Support/Quotio/config.yaml`、`request-history.json`、`~/.claude-monitor/`、`~/.config/ccusage` | 手工确认或 APPCleaner |
| 第三方 AI 客户端/编辑器扩展 | 非 Claude 官方客户端中出现 Claude agent、Claude Code Chat 或 `.claude/` 目录 | `CherryStudio/Data/Agents/*/.claude/`、`Antigravity/User/workspaceStorage/*/AndrePimenta.claude-code-chat/` | 手工确认 |
| 通用 CLI/API 代理凭证仓库 | 目录名不含 Claude/Anthropic，但 JSON 文件名或键名出现 `claude`、`anthropic`、`access_token`、`refresh_token`、`id_token`、`account_id`、`email` 等组合 | `~/.cli-proxy-api/claude-*.json`、`~/.cli-proxy-api/*/access_token` | 手工确认 |
| 兜底关键词目录 | 目录名命中 Claude/Anthropic，但不属于前五部分任一模型；先归类来源，再决定操作 | `~/.claude-profiles`、`~/.claude-monitor`、第三方 app 数据目录、下载目录残留、源码目录 | 手工确认 |

### 3. 只读扫描命令

先扫描核心路径：

```bash
for p in \
  "$HOME/.claude" \
  "$HOME/.claude.json" \
  "$HOME/.claude.json.backup" \
  "$HOME/.claude-profiles" \
  "$HOME/.claude-monitor" \
  "$HOME/.cache/claude" \
  "$HOME/.local/bin/claude" \
  "$HOME/.local/share/claude" \
  "$HOME/.local/state/claude" \
  "$HOME/Applications/Claude Code URL Handler.app" \
  "$HOME/Library/Caches/claude-cli-nodejs" \
  "$HOME/Library/Application Support/Claude" \
  "$HOME/Library/Application Support/Claude-3p" \
  "$HOME/Library/HTTPStorages/com.anthropic.claudefordesktop" \
  "$HOME/Library/Logs/Claude" \
  "$HOME/Library/Preferences/com.anthropic.claudefordesktop.plist"; do
  [ -e "$p" ] && printf 'FOUND\t%s\n' "$p"
done
```

扫描 `~/.claude-profiles`：

```bash
if [ -d "$HOME/.claude-profiles" ]; then
  /usr/bin/find "$HOME/.claude-profiles" -maxdepth 4 -print 2>/dev/null
fi
```

扫描 `~/.claude` 一级内容：

```bash
if [ -d "$HOME/.claude" ]; then
  /usr/bin/find "$HOME/.claude" -maxdepth 1 -mindepth 1 -print
fi
```

扫描 VS Code：

```bash
/usr/bin/find "$HOME/.vscode/extensions" -maxdepth 2 \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null
/usr/bin/find "$HOME/Library/Application Support/Code" -maxdepth 6 \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null
```

识别 VS Code 隐藏扩展目录：

```bash
/usr/bin/find "$HOME/.vscode/extensions" -maxdepth 2 -name package.json -print 2>/dev/null | while IFS= read -r pkg; do
  if /usr/bin/grep -Eq '"name"[[:space:]]*:[[:space:]]*"claude-code"|"publisher"[[:space:]]*:[[:space:]]*"Anthropic"' "$pkg"; then
    printf 'VSCODE_CLAUDE_EXTENSION\t%s\n' "$(/usr/bin/dirname "$pkg")"
  fi
done
```

重点包含日志目录：

```bash
/usr/bin/find "$HOME/Library/Application Support/Code/logs" -maxdepth 7 \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null
```

扫描 Chrome 路径残留：

```bash
/usr/bin/find "$HOME/Library/Application Support/Google/Chrome" -maxdepth 7 \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null
```

重点包含 IndexedDB：

```bash
/usr/bin/find "$HOME/Library/Application Support/Google/Chrome" -maxdepth 7 -path '*IndexedDB*https_claude.ai_0.indexeddb.leveldb*' -print 2>/dev/null
```

扫描项目级配置：

```bash
project_index="$HOME/.claude/projects"
if [ -d "$project_index" ]; then
  {
    /usr/bin/find "$project_index" -type f \( -name '*.jsonl' -o -name '*.json' \) -print 2>/dev/null | while IFS= read -r f; do
      /usr/bin/perl -ne 'while (/"(?:cwd|projectDir|project_dir)"[[:space:]]*:[[:space:]]*"([^"]+)"/g) { print "$1\n" }' "$f" 2>/dev/null
    done
    /usr/bin/find "$project_index" -mindepth 1 -maxdepth 1 -type d -print 2>/dev/null | while IFS= read -r d; do
      base=$(/usr/bin/basename "$d")
      case "$base" in
        -*)
          candidate="/${base#-}"
          candidate=${candidate//-/\/}
          [ -d "$candidate" ] && printf '%s\n' "$candidate"
          ;;
      esac
    done
  } | /usr/bin/sort -u | while IFS= read -r project; do
    [ -d "$project/.claude" ] && printf 'PROJECT_CLAUDE_DIR\t%s\n' "$project/.claude"
    [ -f "$project/.mcp.json" ] && printf 'PROJECT_MCP_FILE\t%s\n' "$project/.mcp.json"
  done
fi
```

扫描项目级 `.claude` 风险，不输出敏感值：

```bash
project_index="$HOME/.claude/projects"
if [ -d "$project_index" ]; then
  {
    /usr/bin/find "$project_index" -type f \( -name '*.jsonl' -o -name '*.json' \) -print 2>/dev/null | while IFS= read -r f; do
      /usr/bin/perl -ne 'while (/"(?:cwd|projectDir|project_dir)"[[:space:]]*:[[:space:]]*"([^"]+)"/g) { print "$1\n" }' "$f" 2>/dev/null
    done
    /usr/bin/find "$project_index" -mindepth 1 -maxdepth 1 -type d -print 2>/dev/null | while IFS= read -r d; do
      base=$(/usr/bin/basename "$d")
      case "$base" in
        -*)
          candidate="/${base#-}"
          candidate=${candidate//-/\/}
          [ -d "$candidate" ] && printf '%s\n' "$candidate"
          ;;
      esac
    done
  } | /usr/bin/sort -u | while IFS= read -r project; do
    [ -d "$project/.claude" ] || continue
    /usr/bin/find "$project/.claude" -maxdepth 8 -type f -print 2>/dev/null
  done
fi | while IFS= read -r f; do
  risk=$(/usr/bin/perl -ne '
    if (/ANTHROPIC_API_KEY|ANTHROPIC_AUTH_TOKEN|apiKeyHelper|Authorization|Bearer|cookie|secret|token|credential|password/i) { $hit=1 }
    END { print $hit ? "SENSITIVE_PATTERN" : "NO_SECRET_PATTERN" }
  ' "$f" 2>/dev/null)

  keys=$(/usr/bin/perl -ne '
    if (/"(env|hooks|permissions|enabledPlugins|extraKnownMarketplaces|apiKeyHelper)"/) { print "$1," }
  ' "$f" 2>/dev/null | /usr/bin/tr -d '\n')

  printf 'PROJECT_CLAUDE\t%s\t%s\t%s\n' "$risk" "$keys" "$f"
done
```

扫描第三方 Claude/AI 用量监控、代理、观测工具：

```bash
tool_patterns='*quotio* *ccusage* *Claude-Code-Usage-Monitor* *claude-monitor* *usage*claude* *claude*usage* *claude-code-chat* *cherrystudio* *antigravity* *helicone* *langfuse* *langsmith* *portkey* *litellm* *openclaw* *datadog* *honeycomb* *braintrust* *lunary* *traceloop* *arize* *phoenix*'

for p in \
  "$HOME/.claude-monitor" \
  "$HOME/Library/Application Support/CherryStudio/Data/Agents" \
  "$HOME/Library/Application Support/Antigravity/User/workspaceStorage"; do
  [ -e "$p" ] && printf 'THIRD_PARTY_CANDIDATE\t%s\n' "$p"
done

for root in \
  /Applications \
  /System/Volumes/Data/Applications \
  "$HOME/Applications" \
  "$HOME/Library/Application Support" \
  "$HOME/Library/Caches" \
  "$HOME/Library/HTTPStorages" \
  "$HOME/Library/Preferences" \
  "$HOME/Library/Logs" \
  "$HOME/Library/Containers" \
  "$HOME/Library/Group Containers" \
  "$HOME/.config" \
  "$HOME/.cache" \
  "$HOME/.local/share"; do
  [ -d "$root" ] || continue
  for pat in $tool_patterns; do
    /usr/bin/find "$root" -maxdepth 4 -iname "$pat" -print 2>/dev/null
  done
done
```

兜底扫描用户目录下名称含 Claude/Anthropic 的目录：

```bash
/usr/bin/find "$HOME" -maxdepth 8 \( \
  -path "$HOME/.Trash" -o \
  -path "$HOME/Library/Mobile Documents" -o \
  -path "$HOME/Library/Containers/com.apple.*" -o \
  -path "$HOME/Library/Group Containers/group.com.apple.*" -o \
  -path "$HOME/.bun/install/cache" -o \
  -path "$HOME/.cache/uv" -o \
  -path '*/node_modules' -o \
  -path '*/.pnpm' -o \
  -path '*/vendor' -o \
  -path '*/.git' \
\) -prune -o -type d \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null
```

兜底扫描用户目录第一层点开头隐藏目录中的凭证字段，不输出敏感值。不要全盘扫描文件内容；不要扫 `~/Library`；不要扫描 `$HOME` 下的点开头隐藏文件本身；只进入 `$HOME/.*/` 目录并检查其中的小型配置文件：

```bash
{
  /usr/bin/find "$HOME" -maxdepth 1 \( \
    -name '.Trash' -o \
    -name '.cache' -o \
    -name '.npm' -o \
    -name '.pnpm-store' -o \
    -name '.bun' -o \
    -name '.cargo' -o \
    -name '.rustup' -o \
    -name '.gradle' \
  \) -prune -o -type d -name '.*' -print 2>/dev/null
} | while IFS= read -r p; do
  case "$p" in
    "$HOME/."|"$HOME/.."|"$HOME/.git"|"$HOME/.ssh"|"$HOME/.gnupg") continue ;;
  esac
  /usr/bin/find "$p" -maxdepth 3 -type f \( -name '*.json' -o -name '*.yaml' -o -name '*.yml' -o -name '.env' -o -name '*.env' \) -size -2M -print 2>/dev/null
done | /usr/bin/sort -u | while IFS= read -r f; do
  /usr/bin/perl -MJSON::PP -e '
    my $file = shift;
    local $/;
    open my $fh, "<", $file or exit 0;
    my $raw = <$fh>;
    my $hit_text = ($file =~ /claude|anthropic|antigravity|codex|proxy/i || $raw =~ /claude|anthropic|access_token|refresh_token|id_token|api[_-]?key|oauth|credential|secret|account_id|email/i);
    exit 0 unless $hit_text;
    my $keys = "";
    eval {
      my $data = JSON::PP->new->decode($raw);
      my @todo = ($data);
      my %seen;
      while (@todo) {
        my $v = shift @todo;
        if (ref($v) eq "HASH") {
          for my $k (keys %$v) {
            $seen{$k} = 1;
            push @todo, $v->{$k};
          }
        } elsif (ref($v) eq "ARRAY") {
          push @todo, @$v;
        }
      }
      $keys = join(",", sort grep { /access_token|refresh_token|id_token|api[_-]?key|oauth|credential|secret|account_id|email|type|disabled|expired/i } keys %seen);
    };
    print "CREDENTIAL_JSON\t$keys\t$file\n";
  ' "$f" 2>/dev/null
done
```

扫描第三方工具配置风险，不输出敏感值：

```bash
for dir in \
  "$HOME/.cli-proxy-api" \
  "$HOME/.claude-monitor" \
  "$HOME/Library/Application Support/Quotio" \
  "$HOME/Library/Application Support/Usage for Claude" \
  "$HOME/Library/Application Support/CherryStudio/Data/Agents" \
  "$HOME/Library/Application Support/Antigravity/User/workspaceStorage" \
  "$HOME/.config/ccusage" \
  "$HOME/.config/claude-code-usage-monitor" \
  "$HOME/.config/litellm" \
  "$HOME/.cache/litellm" \
  "$HOME/.config/langfuse" \
  "$HOME/.config/langsmith" \
  "$HOME/.config/portkey" \
  "$HOME/.config/helicone"; do
  [ -d "$dir" ] || continue
  /usr/bin/find "$dir" -maxdepth 5 -type f -print 2>/dev/null | while IFS= read -r f; do
    risk=$(/usr/bin/perl -ne '
      if (/claude|anthropic|oauth|token|api[_-]?key|cookie|credential|secret|auth|email|account|session|quota|usage|proxy/i) { $hit=1 }
      END { print $hit ? "THIRD_PARTY_RISK" : "THIRD_PARTY_INFO" }
    ' "$f" 2>/dev/null)
    [ "$risk" = "THIRD_PARTY_RISK" ] && printf 'THIRD_PARTY_RISK\t%s\n' "$f"
  done
done
```

扫描临时目录：

```bash
/usr/bin/find /tmp "${TMPDIR:-/tmp}" -maxdepth 4 \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null
```

扫描当前环境变量，不输出值：

```bash
/usr/bin/env | /usr/bin/awk -F= '/^(ANTHROPIC|CLAUDE)/ { print "ENV\t" $1 }'
```

扫描 shell 配置，不输出整行内容：

```bash
for f in "$HOME/.zshrc" "$HOME/.zprofile" "$HOME/.zshenv" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.profile" "$HOME/.config/fish/config.fish"; do
  [ -f "$f" ] || continue
  /usr/bin/perl -ne 'print "$ARGV:$.:MATCH\n" if /ANTHROPIC|CLAUDE|apiKeyHelper|anthropic|claude/' "$f"
done
```

扫描 Chrome cookie 数量，不输出 cookie 值：

```bash
chrome_root="$HOME/Library/Application Support/Google/Chrome"
/usr/bin/find "$chrome_root" -maxdepth 3 \( -name 'Cookies' -o -path '*/Network/Cookies' \) -type f -print 2>/dev/null | while IFS= read -r db; do
  count=$(/usr/bin/sqlite3 "$db" "select count(*) from cookies where host_key like '%claude%' or host_key like '%anthropic%';" 2>/dev/null || printf 'ERR')
  [ "$count" != "0" ] && [ "$count" != "ERR" ] && printf 'COOKIE_REMAINING\t%s\t%s\n' "$count" "$db"
done
```

映射 Chrome Profile 到显示名：

```bash
/usr/bin/ruby -rjson -e '
path = File.expand_path("~/Library/Application Support/Google/Chrome/Local State")
state = JSON.parse(File.read(path))
info = state.dig("profile", "info_cache") || {}
info.keys.sort.each do |dir|
  p = info[dir] || {}
  puts [dir, p["name"], p["gaia_name"], p["user_name"]].compact.join("\t")
end
'
```

## 内容汇总

本章节是最终输出模板，不代表扫描或执行顺序。执行时先完成“搜索方向”中的全部扫描，再一次性输出本章节所有适用项目；不要扫描一类就输出一类。

### 第一部分：AI删除

将适合由 AI 用命令删除的内容列在这里。包含 Claude Code、CLI、VS Code 状态、VSIX 缓存、明确的 Chrome 扩展文件。不要列 Chrome 站点数据、Keychain、shell 配置行。

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 文件 | `/Users/<user>/` | `.claude.json` | Claude Code 用户级状态文件；可能含 OAuth、账号状态、项目记录、MCP 配置 | ★★★★★ | AI删除 |
| 2 | 文件 | `/Users/<user>/` | `.claude.json.backup` | Claude Code 用户级状态备份；可能含旧账号状态 | ★★★★★ | AI删除 |
| 3 | 目录 | `/Users/<user>/` | `.claude/` | Claude Code 主数据目录；含配置、历史、项目缓存、插件、会话环境 | ★★★★★ | AI删除 |
| 4 | 目录 | `/Users/<user>/` | `.claude/backups/` | `.claude.json` 历史备份 | ★★★★★ | AI删除 |
| 5 | 目录 | `/Users/<user>/` | `.claude/session-env/` | 会话环境快照；可能保留旧环境变量 | ★★★★★ | AI删除 |
| 6 | 目录 | `/Users/<user>/` | `.claude/transcripts/` | 会话转录记录 | ★★★ | AI删除 |
| 7 | 目录 | `/Users/<user>/` | `.claude/file-history/` | 文件编辑历史 | ★★ | AI删除 |
| 8 | 目录 | `/Users/<user>/` | `.claude/projects/` | Claude Code 项目缓存 | ★★★ | AI删除 |
| 9 | 目录 | `/Users/<user>/` | `.claude/plugins/` | Claude Code 插件缓存与安装数据 | ★★ | AI删除 |
| 10 | 目录 | `/Users/<user>/` | `.claude/security/` | Claude Code 安全相关状态缓存 | ★★★ | AI删除 |
| 11 | 目录 | `/Users/<user>/` | `.claude/usage-data/` | 会话统计与 token 用量 | ★★★ | AI删除 |
| 12 | 目录 | `/Users/<user>/` | `.claude/debug/` | Claude Code 调试日志 | ★★★★ | AI删除 |
| 13 | 目录 | `/Users/<user>/` | `.claude/plans/` | Claude Code 执行计划与临时计划数据 | ★★ | AI删除 |
| 14 | 文件 | `/Users/<user>/` | `.claude/history.jsonl` | Claude Code 命令/会话历史 | ★★★ | AI删除 |
| 15 | 文件 | `/Users/<user>/` | `.claude/settings.json` | Claude Code 用户配置 | ★★★★ | AI删除 |
| 16 | 文件 | `/Users/<user>/` | `.claude/settings.local.json` | Claude Code 本地私有配置 | ★★★★ | AI删除 |
| 17 | 文件 | `/Users/<user>/` | `.claude/settings.json.bak` | Claude Code 配置备份 | ★★★★ | AI删除 |
| 18 | 文件 | `/Users/<user>/` | `.claude/config.json` | Claude Code 配置文件 | ★★★★ | AI删除 |
| 19 | 文件 | `/Users/<user>/` | `.claude/mcp-needs-auth-cache.json` | MCP 授权状态缓存 | ★★★★ | AI删除 |
| 20 | 文件 | `/Users/<user>/` | `.claude/stats-cache.json` | 使用统计缓存 | ★★ | AI删除 |
| 21 | 目录 | `/Users/<user>/` | `.claude-profiles/` | Claude profile 管理残留；可能含 `.claude.json` 备份、OAuth 账号状态、debug、telemetry | ★★★★★ | AI删除 |
| 22 | 目录 | `/Users/<user>/Library/Caches/` | `claude-cli-nodejs/` | Claude CLI Node.js 运行缓存 | ★★★ | AI删除 |
| 23 | 文件 | `/Users/<user>/` | `.local/bin/claude` | Claude Code 可执行入口；仅卸载 CLI 时删除 | ★★ | AI删除 |
| 24 | 目录 | `/Users/<user>/` | `.local/share/claude/` | Claude Code 本地安装数据；仅卸载 CLI 时删除 | ★★★ | AI删除 |
| 25 | 目录 | `/Users/<user>/` | `.cache/claude/` | Claude CLI 或相关工具缓存目录 | ★★ | AI删除 |
| 26 | 目录 | `/Users/<user>/` | `.local/state/claude/` | Claude CLI 或相关工具本地状态、锁文件 | ★★ | AI删除 |
| 27 | APP | `/Users/<user>/Applications/` | `Claude Code URL Handler.app` | Claude Code 深链处理器；协议通常为 `claude-cli` | ★★ | AI删除 |
| 28 | 目录 | `/Users/<user>/Library/Application Support/Code/User/globalStorage/` | `saoudrizwan.claude-dev/` | VS Code Claude Dev 扩展全局状态 | ★★★★ | AI删除 |
| 29 | 文件 | `/Users/<user>/Library/Application Support/Code/CachedExtensionVSIXs/` | `anthropic.claude-code-*` | VS Code Claude Code 扩展安装包缓存 | ★ | AI删除 |
| 30 | 文件 | `/Users/<user>/Library/Application Support/Code/CachedExtensionVSIXs/` | `saoudrizwan.claude-dev-*` | VS Code Claude Dev 扩展安装包缓存 | ★ | AI删除 |
| 31 | 文件 | `/Users/<user>/Library/Application Support/Code/CachedExtensionVSIXs/` | `andrepimenta.claude-code-chat-*` | VS Code Claude Code Chat 扩展安装包缓存 | ★ | AI删除 |
| 32 | 目录 | `/Users/<user>/Library/Application Support/Code/User/workspaceStorage/` | `*/AndrePimenta.claude-code-chat/` | VS Code Claude Code Chat 工作区状态 | ★★★ | AI删除 |
| 33 | 目录 | `/Users/<user>/Library/Application Support/Code/logs/` | `**/*claude*` 或 `**/*anthropic*` | VS Code Claude 扩展运行日志 | ★★★ | AI删除 |
| 34 | 目录 | `/Users/<user>/.vscode/extensions/` | `anthropic.claude-code-*/` | VS Code 官方 Claude Code 扩展安装目录 | ★★ | AI删除 |
| 35 | 目录 | `/Users/<user>/.vscode/extensions/` | `saoudrizwan.claude-dev-*/` | VS Code Claude Dev / Cline 类扩展安装目录 | ★★ | AI删除 |
| 36 | 文件 | `/Users/<user>/Library/Application Support/Google/Chrome/NativeMessagingHosts/` | `com.anthropic.claude_browser_extension.json` | Chrome Claude 浏览器扩展 Native Messaging 配置 | ★★★ | AI删除 |
| 37 | 目录 | `/Users/<user>/Library/Application Support/Google/Chrome/Default/Extensions/` | `<Claude 扩展 ID>/` | Chrome Claude 浏览器扩展安装目录 | ★★ | AI删除 |
| 38 | 临时目录项 | `/tmp` 或 `$TMPDIR` | `*claude*`、`*anthropic*` | 临时下载、运行缓存、残留日志 | ★★ | AI删除 |
| 39 | 环境变量 | 当前执行环境或 launchctl 环境 | `ANTHROPIC*`、`CLAUDE*` 变量名 | 旧环境变量；只能影响当前命令子进程或尝试清理 launchctl，持久 shell 配置仍需手工处理 | ★★★★★ | AI删除 |

AI删除说明：

1. 输出汇总表后停下，等待用户明确同意。
2. 正式删除前，阅读同目录 `README.md`，确认迁移包覆盖用户配置、MCP、插件清单、纯 CLI 会话、Desktop Code 会话和 Desktop D01–D04 偏好。
3. 从兄弟目录 `account-migration/` 执行 audit 与 export；备份目录固定命名为 `~/Desktop/Claude Backup/claude-backup-<时间戳>/`。
4. 确认 audit 无 blocked、export 返回成功、最终目录不存在 `.partial`，且 `manifest.json` 逐项校验通过。任一 audit、export 或 manifest 校验失败都停止删除。
5. 删除父目录时，不重复对子目录执行删除；报告中说明子项已由父目录覆盖。
6. 删除 VS Code 隐藏扩展目录前，必须先用 `package.json` 确认 `name` 或 `publisher` 属于 Claude/Anthropic。
7. 不删除 VS Code 图标主题、其他扩展的 `CLAUDE.md`、源码资产中的 Claude 图标。
8. 不删除 Chrome Profile 数据目录；Chrome 站点数据归入手工删除。
9. 使用 `/bin/rm`、`/usr/bin/find` 等绝对路径，避免 PATH 异常。

AI删除前迁移包导出命令：

```bash
account_migration_dir="$HOME/.skills-manager/skills/agent/claude-utils/account-migration"
[ -f "$account_migration_dir/pyproject.toml" ] || exit 1
cd "$account_migration_dir" || exit 1

~/.local/bin/uv run claude-account-migration audit \
  --source-home "$HOME" \
  --desktop-root "$HOME/Library/Application Support/Claude" || exit 1

~/.local/bin/uv run claude-account-migration export \
  --source-home "$HOME" \
  --desktop-root "$HOME/Library/Application Support/Claude" \
  --output-parent "$HOME/Desktop/Claude Backup" || exit 1
```

### 第二部分：APPCleaner

将 Claude Desktop 主应用和 AppCleaner 能识别的应用残留列在这里。交给用户用 AppCleaner 删除，不用 AI 删除。

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |
| 40 | APP | `/Applications/` 或 `/System/Volumes/Data/Applications/` | `Claude.app` | Claude Desktop 主应用 | ★★★ | APPCleaner |
| 41 | 目录 | `/Users/<user>/Library/Application Support/` | `Claude/` | Claude Desktop 应用数据；含登录状态、本地数据库、缓存 | ★★★★★ | APPCleaner |
| 42 | 目录 | `/Users/<user>/Library/Application Support/` | `Claude-3p/` | Claude Desktop 相关辅助数据 | ★★★ | APPCleaner |
| 43 | 文件 | `/Users/<user>/Library/Application Support/CrashReporter/` | `Claude_*.plist` | Claude Desktop 崩溃报告标识 | ★ | APPCleaner |
| 44 | 目录 | `/Users/<user>/Library/Caches/` | `com.anthropic.claudefordesktop/` | Claude Desktop 缓存 | ★★★ | APPCleaner |
| 45 | 目录 | `/Users/<user>/Library/Caches/` | `com.anthropic.claudefordesktop.ShipIt/` | Claude Desktop 更新器缓存 | ★★ | APPCleaner |
| 46 | 目录 | `/Users/<user>/Library/HTTPStorages/` | `com.anthropic.claudefordesktop/` | Claude Desktop HTTP 存储 | ★★★★ | APPCleaner |
| 47 | 目录 | `/Users/<user>/Library/Logs/` | `Claude/` | Claude Desktop 日志 | ★★ | APPCleaner |
| 48 | 文件 | `/Users/<user>/Library/Preferences/ByHost/` | `com.anthropic.claudefordesktop.ShipIt.*.plist` | Claude Desktop 更新器偏好设置 | ★★ | APPCleaner |
| 49 | 文件 | `/Users/<user>/Library/Preferences/` | `com.anthropic.claudefordesktop.plist` | Claude Desktop 偏好设置 | ★★★ | APPCleaner |

APPCleaner 删除说明：

1. 让用户打开 AppCleaner。
2. 将 `Claude.app` 拖入 AppCleaner。
3. 勾选 AppCleaner 识别出的 Claude 相关项目，重点包括 `Application Support/Claude`、`Caches/com.anthropic.claudefordesktop`、`HTTPStorages/com.anthropic.claudefordesktop`、`Logs/Claude`、`Preferences/com.anthropic.claudefordesktop.plist`。
4. 用户自行执行删除。
5. 用户完成后，再用最终检查命令验证这些路径是否不存在。
6. 如果 AppCleaner 没列出某一项，不要强行替用户删除；把它列为“APPCleaner 未处理残留”，等待用户确认。

### 第三部分：手工删除

将必须由用户确认的内容列在这里。不要自动删除。

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |
| 50 | 浏览器站点数据 | Chrome 各 Profile | `claude.ai`、`anthropic.com`、`console.anthropic.com` 的 Cookies / Local Storage / IndexedDB / Session Storage / Service Worker | 浏览器登录态与站点本地缓存；不要直接删 Profile 存储目录 | ★★★★★ | 手工删除 |
| 51 | Google 账号连接 | Google Account | `https://myaccount.google.com/connections` 中的 Claude / Anthropic 连接 | Google 账号层面的第三方授权；不属于本机文件，但可能保留 OAuth/账号连接关系 | ★★★★★ | 手工删除 |
| 52 | shell 配置行 | `/Users/<user>/` | `.zshrc` 中启用的 `ANTHROPIC_API_KEY` 或 Claude 变量行 | shell 启动时自动注入旧 API key 或配置 | ★★★★★ | 手工删除 |
| 53 | shell 配置行 | `/Users/<user>/` | `.bash_profile` 等文件中已注释或未注释的旧 Claude/Anthropic 配置行 | 明文旧 key 或旧配置记录 | ★★★ | 手工删除 |
| 54 | 钥匙串条目 | macOS Keychain | `Claude` / `Claude Code` / `Anthropic` | 可能保存桌面端或 CLI 登录凭证 | ★★★★★ | 手工删除 |

手工删除说明：

1. Chrome：先用 `Local State` 映射 Profile 和 Google 账号，再告诉用户进入对应 Chrome 头像。
2. Chrome：打开 `chrome://settings/siteData`，分别搜索 `claude.ai`、`anthropic.com`、`console.anthropic.com` 并删除。
3. Chrome：如果复查发现残留，必须用 `Local State` 输出该 Profile 对应的 Chrome 显示名和 Google 账号；不要在技能文档中写入真实个人账号。
4. Chrome：不要让 AI 直接删除 `Cookies`、`IndexedDB`、`Local Storage` 整个目录。
5. Google 账号连接：让用户打开 `https://myaccount.google.com/connections`，在当前 Google 账号下搜索或查找 `Claude`、`Anthropic`，关闭或移除相关第三方连接。
6. Google 账号连接：如果用户有多个 Chrome Profile 或 Google 账号，逐个切换账号重复检查；AI 只提醒，不代替用户操作。
7. shell：只输出文件和行号，不输出 API key 明文；用户自行编辑 `.zshrc`、`.bash_profile` 等文件。
8. Keychain：让用户打开 Keychain Access，搜索 `Claude`、`Claude Code`、`Anthropic`，自行确认并删除。

### 第四部分：项目级 `.claude` 审计

将用户项目目录下的 `.claude/` 单独列在这里。项目级 `.claude/` 可能只是项目规则，也可能包含本地权限、hooks、env、apiKeyHelper 或项目专用 agents/skills。不要自动删除；先说明风险，再让用户按项目确认。

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |
| 55 | 项目本地配置 | `<project>/` | `.claude/settings.local.json` | 项目本地 Claude Code 配置；可能含 permissions、hooks、env、apiKeyHelper | ★★ 至 ★★★★★，按命中字段判断 | 手工确认 |
| 56 | 项目共享配置 | `<project>/` | `.claude/settings.json` | 项目共享 Claude Code 配置；可能影响团队协作、权限、插件市场 | ★★ 至 ★★★★，按命中字段判断 | 手工确认 |
| 57 | 项目规则/记忆 | `<project>/` | `.claude/CLAUDE.md`、`.claude/rules/` | 项目说明、规则、上下文；通常不含账号凭证，但可能含项目敏感信息 | ★★ 至 ★★★ | 手工确认 |
| 58 | 项目 agents/skills | `<project>/` | `.claude/agents/`、`.claude/skills/`、`.claude/commands/` | 项目专用 agent、skill、命令；可能含工具权限、外部接口说明 | ★★ 至 ★★★★ | 手工确认 |
| 59 | 项目 hooks | `<project>/` | `.claude/settings*.json` 中的 `hooks` | 自动执行命令、HTTP hook 或 MCP hook；若含 headers/token/env 插值则高风险 | ★★★ 至 ★★★★★ | 手工确认 |
| 60 | 项目 env/API key | `<project>/` | `.claude/settings*.json` 中的 `env`、`apiKeyHelper`、`ANTHROPIC_*` | 可能直接或间接提供 API key、认证 token、代理端点 | ★★★★★ | 手工确认 |
| 61 | 依赖包配置 | `<project>/node_modules/` 或包管理器缓存 | `.claude/` | 依赖包自带 Claude 配置；通常不是用户账号数据 | ★ | 默认不删 |

项目级 `.claude` 判断规则：

1. 命中 `ANTHROPIC_API_KEY`、`ANTHROPIC_AUTH_TOKEN`、`Authorization`、`Bearer`、`cookie`、`secret`、`token`、`credential`、`password` 时，列为高风险。
2. 命中 `env`、`apiKeyHelper`、HTTP hook headers、外发 URL，列为高风险或中高风险，取决于是否直接出现凭证字段。
3. 只有 `permissions.allow`、`enabledPlugins`、`extraKnownMarketplaces` 时，通常是中低风险；如果包含本机绝对路径，说明为“本机路径痕迹”。
4. `.claude/agents/`、`.claude/skills/`、`.claude/rules/` 可能是团队资产，删除前必须让用户确认是否保留。
5. `node_modules`、`.pnpm`、`vendor` 下的 `.claude/` 默认归为依赖包配置，不为账号清理单独删除。
6. 报告时只输出命中的字段名、文件路径、风险原因；不要输出 API key、token、cookie、Authorization header 的值。

项目级 `.claude` 手工处理说明：

1. 对高风险文件，建议用户打开文件，删除凭证行或删除整个 `.claude/settings.local.json`。
2. 对只有 permissions 的 `settings.local.json`，可删除以重置 Claude Code 对该项目的本地授权；代价是下次使用时需要重新授权命令。
3. 对团队共享的 `.claude/settings.json`、`.claude/agents/`、`.claude/skills/`、`.claude/rules/`，默认保留；除非用户明确要清理项目内 Claude 配置。
4. 对依赖包 `.claude/`，不逐个删；如需清理，删除整个 `node_modules` 并重新安装依赖。

### 第五部分：第三方工具登录/凭证审计

将第三方 Claude/AI 用量监控、代理、网关、观测工具单独列在这里。先向用户说明这些工具可能保存 Claude 登录态、OAuth、API key、代理配置、请求历史、用量统计；不要和 Claude 官方客户端残留混在一起。

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |
| 62 | APP | `/Applications/` 或 `/System/Volumes/Data/Applications/` | `Quotio.app` | macOS 菜单栏用量/额度监控工具，可能关联 Claude、Gemini、OpenAI 等账号 | ★★★★★ | APPCleaner 或手工确认 |
| 63 | 目录 | `/Users/<user>/Library/Application Support/` | `Quotio/` | Quotio 主数据目录，可能含代理、配置、日志、请求历史 | ★★★★★ | 手工确认 |
| 64 | 文件 | `/Users/<user>/Library/Application Support/Quotio/` | `config.yaml` | Quotio 配置；命中 `auth-dir`、`proxy-url`、`api-keys`、`oauth-model-alias` 等字段时高风险 | ★★★★★ | 手工确认 |
| 65 | 文件 | `/Users/<user>/Library/Application Support/Quotio/` | `request-history.json` | 第三方代理/用量工具请求历史，可能含 Claude/Anthropic 调用记录 | ★★★★ | 手工确认 |
| 66 | 目录 | `/Users/<user>/Library/Application Support/Quotio/` | `logs/` | 第三方工具运行日志，可能含错误上下文、账号标识、请求信息 | ★★★★ | 手工确认 |
| 67 | 目录 | `/Users/<user>/Library/Caches/`、`/Users/<user>/Library/HTTPStorages/`、`/Users/<user>/Library/Preferences/` | `*quotio*`、`dev.quotio.desktop*`、`proseek.io.vn.Quotio*` | Quotio 缓存、HTTP 存储、偏好设置 | ★★★★ | APPCleaner 或手工确认 |
| 68 | CLI/目录 | `/Users/<user>/`、`/Users/<user>/.config/`、`/Users/<user>/.cache/`、项目目录 | `.claude-monitor`、`ccusage`、`Claude-Code-Usage-Monitor`、`claude-monitor` | Claude Code 用量监控工具，可能读取本地 usage/session 数据 | ★★★ 至 ★★★★★ | 手工确认 |
| 69 | 第三方客户端数据 | `/Users/<user>/Library/Application Support/` | `CherryStudio/Data/Agents/*/.claude/` | 第三方 AI 客户端 agent 配置，可能保存 Claude 相关插件或 agent 状态 | ★★ 至 ★★★★ | 手工确认 |
| 70 | 编辑器扩展状态 | `/Users/<user>/Library/Application Support/Antigravity/User/workspaceStorage/` | `*/AndrePimenta.claude-code-chat/` | Antigravity 中 Claude Code Chat 扩展工作区状态 | ★★★ | 手工确认 |
| 71 | 代理/网关配置 | `/Users/<user>/.config/`、项目目录、服务配置目录 | `litellm`、`portkey`、`helicone`、`langfuse`、`langsmith`、`braintrust`、`lunary`、`traceloop`、`arize`、`phoenix` | LLM 代理、网关、观测工具；可能含 Anthropic/OpenAI key、trace、请求日志 | ★★★ 至 ★★★★★ | 手工确认 |
| 72 | SaaS/监控集成 | App 配置、agent 配置、Keychain | Datadog、Honeycomb、Usage for Claude、OpenClaw | 可能保存 Anthropic Admin API key、Claude 登录态、用量 API 凭证或本地 app 会话 | ★★★ 至 ★★★★★ | 手工确认 |

第三方工具判断规则：

1. 命中 `api-keys`、`ANTHROPIC_API_KEY`、`ANTHROPIC_AUTH_TOKEN`、`oauth`、`Authorization`、`Bearer`、`cookie`、`credential`、`secret`、`request-history`、`proxy-url` 时，列为高风险。
2. 只命中 app 图标、CrashReporter、普通缓存时，列为低到中风险。
3. 二进制文件可能误命中 key-like 模式；不要只凭二进制误报判断为凭证泄露，优先看配置、日志、请求历史。
4. Keychain 不用命令导出密码；只提示用户手工搜索第三方工具名和 `Claude`、`Anthropic`。

第三方工具处理说明：

1. 如果用户仍要保留第三方工具，只建议在 app 内登出 Claude/Anthropic，并删除请求历史、日志和缓存。
2. 如果用户要卸载第三方工具，优先用 AppCleaner 删除 app 和关联文件。
3. 对 `config.yaml`、`request-history.json`、日志文件，AI 不输出具体内容；只报告字段名、路径、风险原因。
4. 对 LiteLLM、Portkey、Helicone、Langfuse、LangSmith 等项目级配置，默认不删除源码依赖；只清理用户确认的配置文件或环境变量。

### 第六部分：兜底型 Claude 关键词目录审计

将前五部分未覆盖的漏网项列在这里。该部分包含两类兜底：

1. 目录名关键词兜底：目录名直接命中 `claude`、`anthropic`。
2. 隐藏目录凭证字段兜底：用户目录第一层点开头隐藏目录中，目录名不含 Claude/Anthropic，但其中小型配置文件的文件名或键名命中 Claude/Anthropic/API 凭证字段。

第二类用于覆盖 `~/.cli-proxy-api/` 这类目录：目录名只体现“CLI 代理/API 仓库”，但内部 JSON 文件可能按服务和账号保存 `claude-*.json`、`access_token`、`refresh_token`、`id_token`、`account_id`、`email` 等字段。报告时只输出路径和字段名，不输出字段值。

| 步骤 | 类型 | 目录/文件 | 子目录/文件 | 作用 | 重要性 | 操作 |
| --- | --- | --- | --- | --- | --- | --- |
| 73 | 兜底目录 | `/Users/<user>/` | `*claude*`、`*anthropic*` | 用户目录下名称命中 Claude/Anthropic 的未知目录 | ★ 至 ★★★★★，按归类判断 | 手工确认 |
| 74 | 下载/源码残留 | `/Users/<user>/Downloads/`、`/Users/<user>/Develop/` | `*claude*`、`*anthropic*` | 可能是源码、插件、文档、临时下载或残留配置 | ★ 至 ★★★ | 手工确认 |
| 75 | 工具缓存残留 | `/Users/<user>/Library/`、`/Users/<user>/.cache/`、`/Users/<user>/.local/` 等已扫描目录 | `*claude*`、`*anthropic*` | 可能是第三方工具缓存、旧安装残留或包缓存噪音 | ★★ 至 ★★★★★ | 手工确认 |
| 76 | 隐藏目录凭证仓库 | `/Users/<user>/` | `.<tool-or-proxy>/` 中的 `*.json`、`*.yaml`、`*.yml`、`.env`、`*.env` | 目录名未必含 Claude/Anthropic，但小型配置文件可能保存多 CLI/API 的 token、OAuth、账号 ID、邮箱或代理凭证 | ★★★ 至 ★★★★★，按命中字段判断 | 手工确认 |

兜底判断规则：

1. 已归入 AI删除、APPCleaner、手工删除、项目级 `.claude`、第三方工具的路径，不在第六部分重复列出。
2. 源码、文档、依赖、图标、课程资料通常低风险。
3. 配置、缓存、日志、HTTP 存储、profile、request history、session 目录按中高风险处理。
4. 隐藏目录凭证字段兜底只扫描 `$HOME` 第一层点开头隐藏目录，不扫描 `$HOME` 下的点开头隐藏文件本身。
5. 隐藏目录凭证字段兜底只检查小型配置文件；不要全盘 grep 用户目录，不扫媒体、源码依赖、包缓存、浏览器 Profile 全量文件。
6. 命中 `access_token`、`refresh_token`、`id_token`、`api_key`、`oauth`、`credential`、`secret`、`account_id`、`email` 时，只输出字段名和文件路径，不输出字段值。
7. 第六部分只做发现和归类；删除前必须让用户确认。

输出完整汇总表后必须停下，并问用户是否执行“AI删除”项。

## 自动删除与手动清理

### AI删除

只有用户明确要求删除时才执行。使用绝对命令路径。删除父目录时，不需要重复删除其子目录，但最终报告要说明子项被父目录覆盖删除。

示例删除函数：

```bash
delete_path() {
  path="$1"
  if [ -e "$path" ]; then
    /bin/rm -rf "$path"
    if [ -e "$path" ]; then
      printf 'FAILED\t%s\n' "$path"
    else
      printf 'DELETED\t%s\n' "$path"
    fi
  else
    printf 'MISSING\t%s\n' "$path"
  fi
}
```

删除 VS Code workspaceStorage 中的 Claude Code Chat 状态：

```bash
workspace_root="$HOME/Library/Application Support/Code/User/workspaceStorage"
if [ -d "$workspace_root" ]; then
  /usr/bin/find "$workspace_root" -maxdepth 2 -type d -name 'AndrePimenta.claude-code-chat' -print -exec /bin/rm -rf {} +
fi
```

尝试清理当前会话环境变量：

```bash
/usr/bin/env | /usr/bin/awk -F= '/^(ANTHROPIC|CLAUDE)/ { print $1 }' | while IFS= read -r name; do
  unset "$name"
  /bin/launchctl unsetenv "$name" 2>/dev/null || true
done
```

说明：这只能影响当前命令子进程或 launchctl 注入的后续进程，不能修改用户已经打开的父 shell。如果变量来自 `.zshrc`、`.bash_profile` 等文件，把持久配置列入手工删除。

### APPCleaner

让用户使用 AppCleaner 删除 Claude Desktop 主应用及其关联文件。用户完成后再验证，不替用户删除这些路径。

### 手工删除

Chrome 站点数据：

1. 先用 `Local State` 映射 Profile。
2. 告诉用户切换到对应 Chrome 头像/账号。
3. 打开 `chrome://settings/siteData`。
4. 搜索并删除 `claude.ai`、`anthropic.com`、`console.anthropic.com`。
5. 复查 cookie 数量。

Google 账号连接：

1. 让用户打开 `https://myaccount.google.com/connections`。
2. 搜索或查找 `Claude`、`Anthropic`。
3. 让用户手动关闭或移除相关第三方连接。
4. 如果用户有多个 Google 账号或 Chrome Profile，逐个账号重复检查。
5. AI 不代替用户点击、不断言已关闭；最终报告以用户确认为准。

shell 配置：

1. 只告诉用户文件和行号。
2. 不输出整行 key。
3. 用户说不需要删除时，尊重用户决定，只在最终报告中标注“未处理，按用户要求保留”。

Keychain：

1. 让用户打开 Keychain Access。
2. 搜索 `Claude`、`Claude Code`、`Anthropic`。
3. 用户自行确认并删除。

### 项目级 `.claude`

项目级 `.claude/` 不自动删除。让用户逐项确认：

1. 高风险 `settings.local.json`：用户手工删除凭证行，或删除整个文件。
2. 只有 permissions 的 `settings.local.json`：用户可删除以重置本项目授权。
3. 团队共享配置：默认保留，除非用户明确要求清理项目内 Claude 配置。
4. 扫描范围只限 `~/.claude/projects/` 记录过的项目；不在用户目录中泛扫项目 `.claude/`。

### 第三方工具

第三方工具不自动删除。让用户逐项确认：

1. Quotio、Usage for Claude、OpenClaw 等桌面 app：用户决定保留、登出，或用 AppCleaner 卸载。
2. Claude-Code-Usage-Monitor、ccusage、`.claude-monitor` 等 CLI/监控工具：先确认是否仍在使用；只删除用户确认的配置、日志、报告。
3. Cherry Studio、Antigravity 等第三方客户端/编辑器：优先在 app 或扩展内登出、清缓存；只报告 workspace/agent 目录，不直接删除整套 app 数据。
4. `config.yaml`、`request-history.json`、logs：只报告路径和字段命中，不输出内容。
5. LiteLLM、Portkey、Helicone、Langfuse、LangSmith、Datadog、Honeycomb、Braintrust 等：先确认是项目依赖、服务端配置还是本机登录/代理配置，再决定处理。
6. Keychain：让用户手工搜索第三方工具名、`Claude`、`Anthropic`，不导出密码。

### 兜底目录

兜底目录不自动删除。让用户逐项确认：

1. 先把命中路径归入前五部分之一。
2. 无法归类的目录只报告路径和可能来源。
3. 源码、课程、文档、图标默认保留。
4. 配置、缓存、日志、profile、request history 再进入对应清理流程。

## 最终检查

检查时机：

1. AI删除执行后，立即验证 AI删除项。
2. 用户通过 AppCleaner 删除后，验证 APPCleaner 项。
3. 用户手工删除浏览器、Google 账号连接、shell、Keychain 后，验证手工清理项。
4. 用户处理项目级 `.claude/` 后，只基于 `~/.claude/projects/` 记录过的项目重新扫描项目级 `.claude` 风险项。
5. 用户处理第三方工具后，重新扫描第三方工具数据目录和 Keychain 手工检查提醒。
6. 用户处理兜底目录后，重新运行 Claude/Anthropic 关键词目录查找。
7. 如果用户只说“检查一下”但没指定检查类型，默认同时检查 APPCleaner 项、手工清理项、项目级 `.claude` 风险项、第三方工具项、兜底目录项。
8. 检查结果必须列出漏删项；没有残留时明确说明对应类别已清干净。

验证 AI删除项：

```bash
check_absent() {
  path="$1"
  if [ -e "$path" ]; then
    printf 'REMAINING\t%s\n' "$path"
  else
    printf 'ABSENT\t%s\n' "$path"
  fi
}

for p in \
  "$HOME/.claude.json" \
  "$HOME/.claude.json.backup" \
  "$HOME/.claude" \
  "$HOME/.claude-profiles" \
  "$HOME/.cache/claude" \
  "$HOME/.local/bin/claude" \
  "$HOME/.local/share/claude" \
  "$HOME/.local/state/claude" \
  "$HOME/Applications/Claude Code URL Handler.app" \
  "$HOME/Library/Caches/claude-cli-nodejs"; do
  check_absent "$p"
done
```

验证 APPCleaner 项：

```bash
for p in \
  "/Applications/Claude.app" \
  "/System/Volumes/Data/Applications/Claude.app" \
  "$HOME/Library/Application Support/Claude" \
  "$HOME/Library/Application Support/Claude-3p" \
  "$HOME/Library/Caches/com.anthropic.claudefordesktop" \
  "$HOME/Library/Caches/com.anthropic.claudefordesktop.ShipIt" \
  "$HOME/Library/HTTPStorages/com.anthropic.claudefordesktop" \
  "$HOME/Library/Logs/Claude" \
  "$HOME/Library/Preferences/com.anthropic.claudefordesktop.plist"; do
  [ -e "$p" ] && printf 'REMAINING\t%s\n' "$p" || printf 'ABSENT\t%s\n' "$p"
done

/usr/bin/find "$HOME/Library/Application Support/CrashReporter" -maxdepth 1 -name 'Claude_*.plist' -print 2>/dev/null | /usr/bin/sed 's#^#REMAINING\t#'
/usr/bin/find "$HOME/Library/Preferences/ByHost" -maxdepth 1 -name 'com.anthropic.claudefordesktop*.plist' -print 2>/dev/null | /usr/bin/sed 's#^#REMAINING\t#'
```

验证 Chrome cookie：

```bash
chrome_root="$HOME/Library/Application Support/Google/Chrome"
/usr/bin/find "$chrome_root" -maxdepth 3 \( -name 'Cookies' -o -path '*/Network/Cookies' \) -type f -print 2>/dev/null | while IFS= read -r db; do
  count=$(/usr/bin/sqlite3 "$db" "select count(*) from cookies where host_key like '%claude%' or host_key like '%anthropic%';" 2>/dev/null || printf 'ERR')
  [ "$count" != "0" ] && [ "$count" != "ERR" ] && printf 'COOKIE_REMAINING\t%s\t%s\n' "$count" "$db"
done
```

如果发现 Chrome cookie 残留，查询 host，不输出值：

```bash
/usr/bin/sqlite3 "$db" "select distinct host_key from cookies where host_key like '%claude%' or host_key like '%anthropic%' order by host_key;" 2>/dev/null
```

验证 Chrome IndexedDB 与 Local Storage 路径：

```bash
/usr/bin/find "$HOME/Library/Application Support/Google/Chrome" -maxdepth 8 \( \
  -path '*IndexedDB*https_claude.ai_0.indexeddb.leveldb*' -o \
  -path '*Local Storage*claude*' -o \
  -path '*Session Storage*claude*' -o \
  -path '*Service Worker*claude*' \
\) -print 2>/dev/null | /usr/bin/sed 's#^#REMAINING\t#'
```

残留 Profile 映射：

```bash
/usr/bin/ruby -rjson -e '
path = File.expand_path("~/Library/Application Support/Google/Chrome/Local State")
state = JSON.parse(File.read(path))
info = state.dig("profile", "info_cache") || {}
info.keys.sort.each do |dir|
  p = info[dir] || {}
  puts [dir, p["name"], p["gaia_name"], p["user_name"]].compact.join("\t")
end
'
```

验证项目级 `.claude` 风险：

```bash
project_index="$HOME/.claude/projects"
if [ -d "$project_index" ]; then
  {
    /usr/bin/find "$project_index" -type f \( -name '*.jsonl' -o -name '*.json' \) -print 2>/dev/null | while IFS= read -r f; do
      /usr/bin/perl -ne 'while (/"(?:cwd|projectDir|project_dir)"[[:space:]]*:[[:space:]]*"([^"]+)"/g) { print "$1\n" }' "$f" 2>/dev/null
    done
    /usr/bin/find "$project_index" -mindepth 1 -maxdepth 1 -type d -print 2>/dev/null | while IFS= read -r d; do
      base=$(/usr/bin/basename "$d")
      case "$base" in
        -*)
          candidate="/${base#-}"
          candidate=${candidate//-/\/}
          [ -d "$candidate" ] && printf '%s\n' "$candidate"
          ;;
      esac
    done
  } | /usr/bin/sort -u | while IFS= read -r project; do
    [ -d "$project/.claude" ] || continue
    /usr/bin/find "$project/.claude" -maxdepth 8 -type f -print 2>/dev/null
  done
fi | while IFS= read -r f; do
  risk=$(/usr/bin/perl -ne '
    if (/ANTHROPIC_API_KEY|ANTHROPIC_AUTH_TOKEN|apiKeyHelper|Authorization|Bearer|cookie|secret|token|credential|password/i) { $hit=1 }
    END { print $hit ? "PROJECT_CLAUDE_RISK" : "PROJECT_CLAUDE_INFO" }
  ' "$f" 2>/dev/null)

  [ "$risk" = "PROJECT_CLAUDE_RISK" ] && printf 'REMAINING\tPROJECT_CLAUDE\t%s\n' "$f"
done
```

验证第三方工具项：

```bash
for p in \
  "$HOME/.claude-monitor" \
  "/Applications/Quotio.app" \
  "/System/Volumes/Data/Applications/Quotio.app" \
  "$HOME/Library/Application Support/Quotio" \
  "$HOME/Library/Application Support/CherryStudio/Data/Agents" \
  "$HOME/Library/Application Support/Antigravity/User/workspaceStorage" \
  "$HOME/Library/Caches/dev.quotio.desktop" \
  "$HOME/Library/Caches/proseek.io.vn.Quotio" \
  "$HOME/Library/HTTPStorages/dev.quotio.desktop" \
  "$HOME/Library/HTTPStorages/proseek.io.vn.Quotio" \
  "$HOME/Library/Preferences/dev.quotio.desktop.plist" \
  "$HOME/Library/Preferences/proseek.io.vn.Quotio.plist"; do
  [ -e "$p" ] && printf 'REMAINING\tTHIRD_PARTY\t%s\n' "$p"
done
```

验证兜底关键词目录：

```bash
/usr/bin/find "$HOME" -maxdepth 8 \( \
  -path "$HOME/.Trash" -o \
  -path "$HOME/Library/Mobile Documents" -o \
  -path "$HOME/Library/Containers/com.apple.*" -o \
  -path "$HOME/Library/Group Containers/group.com.apple.*" -o \
  -path "$HOME/.bun/install/cache" -o \
  -path "$HOME/.cache/uv" -o \
  -path '*/node_modules' -o \
  -path '*/.pnpm' -o \
  -path '*/vendor' -o \
  -path '*/.git' \
\) -prune -o -type d \( -iname '*claude*' -o -iname '*anthropic*' \) -print 2>/dev/null | /usr/bin/sed 's#^#REMAINING\tFALLBACK\t#'
```

最终输出：

- 已删除并验证不存在的项目。
- 仍残留的项目。
- 用户明确要求保留的项目。
- 需要用户继续手工处理的项目。

## 常见错误

| 错误 | 修正 |
| --- | --- |
| 把 Chrome Profile 目录整删 | 改为让用户用 Chrome UI 删除指定站点数据 |
| 输出 API key 明文 | 只输出变量名、文件名、行号 |
| 用户还没确认就删除 | 先汇总表格，等待命令 |
| APPCleaner 项由 AI 删除 | 交给用户用 AppCleaner |
| 项目级 `.claude/` 在整个用户目录泛扫 | 只从 `~/.claude/projects/` 记录过的项目中查找 |
| 第三方工具数据混进官方 Claude 数据 | 单独列入第五部分，按 app/代理/观测工具处理 |
| 兜底关键词命中后直接删除 | 先归类，再让用户确认 |
| 扫描一部分就输出表格 | 完成所有方向扫描后，一次性输出六部分汇总 |
| 删除后不验证 | 必须复查并输出最终检查情况 |
| 用普通 `rm` 因 PATH 异常失败 | 使用 `/bin/rm` |
