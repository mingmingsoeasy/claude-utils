# Claude Cleanup Audit

## 清理前备份与迁移的关系

`cleanup-audit` 负责发现和删除旧账号本地残留，`claude-account-migration` 负责生成可审核、可恢复的迁移包。删除前必须先完成后者的 audit 与 export；普通整目录复制不具备字段白名单、身份排除、manifest 或后续 restore 契约，不能代替迁移包。

迁移包固定输出到：

```text
~/Desktop/Claude Backup/claude-backup-YYYYMMDD-HHMMSS/
```

## 迁移包覆盖范围

| 类别 | 主要来源 | 导出结果 |
| --- | --- | --- |
| Claude Code 设置 | `~/.claude/settings.json` | 禁止字段扫描后进入配置备份 |
| 全局规则与用户资产 | `CLAUDE.md`、`skills/`、`agents/`、`commands/`、`rules/`、`output-styles/`、`statusline-command.sh` | 保留文件和软链接语义 |
| MCP | `~/.claude.json` 中的全局和项目 `mcpServers` | 敏感字段剔除后的字段级数据 |
| 插件 | 已安装插件 ID 与 marketplace | 生成重装清单，不复制缓存和旧安装路径 |
| 纯 CLI 会话 | `~/.claude/projects/`、`file-history/` | 进入 CLI 会话备份，恢复后仍由 CLI `/resume` 使用 |
| Desktop Code 会话 | CLI JSONL 与 `claude-code-sessions/.../local_*.json` | 同时保存正文和 Desktop 元数据，供新账号侧边栏恢复 |
| Desktop D01–D04 | `config.json`、`window-state.json`、`claude_desktop_config.json.preferences`、Electron `Preferences` | 只导出 locale、主题、窗口、菜单栏、侧边栏和拼写检查白名单字段 |

## 明确排除

下列内容会被排除或阻止，不得为追求“全量”而改成 raw copy：

| 数据 | 原因 |
| --- | --- |
| OAuth、Cookie、Token、API Key | 旧账号凭证，必须重新登录或手动录入 |
| 账号 UUID、组织 UUID、设备 ID | 旧身份或设备关联字段 |
| telemetry、debug、tasks、jobs、session-env、security | 运行态或诊断数据，不属于迁移配置 |
| Desktop Cookies、Local Storage、WebStorage、cache | 登录态和缓存，不进入新账号 |
| 插件缓存与 installPath | 可能包含旧路径和运行状态，改用官方重装 |

## 删除放行条件

只有同时满足以下条件，`cleanup-audit` 才能继续执行 AI删除：

1. audit 返回成功且 blocked 为零。
2. export 返回成功。
3. 最终目录名为 `claude-backup-<时间戳>`，不存在同名 `.partial`。
4. `manifest.json` 中每个 payload 的类型、大小与 SHA-256 校验通过。
5. 已记录最终备份目录，供新账号登录后执行 plan、restore、verify 或 rollback。
