---
name: claude-account-migration
description: Use when exporting Claude local configuration and CLI/Desktop Code sessions before an account switch, or restoring them after the new Claude account has logged in. Requires a Markdown restore-scope summary and explicit category selection before the final plan, keeps pure CLI sessions in CLI /resume, restores Desktop Code sessions to the current Desktop account directory, merges only account-independent MCP/Desktop fields, and provides plan-hash-gated restore, verification, and rollback.
---

# Claude Account Migration

## SOP

1. 进入本子技能目录 `account-migration/`，后续 `uv run`、测试和类型检查均从该目录执行；阅读同目录 `README.md` 中与当前阶段相关的章节，先判断当前是旧账号导出阶段，还是新账号恢复阶段。
2. 旧账号导出阶段：
   1. 执行 `audit`，只汇报包含项、排除项、告警和 blocked 数量，不输出配置值、Token、账号 UUID 或组织 UUID。
   2. blocked 为零后执行 `export`。
   3. 确认最终目录名包含 `claude-backup-`，不存在 `.partial`，且 `manifest.json` 可逐项通过哈希校验。
   4. 记录备份目录；随后才可转入 `claude-cleanup-audit` 的清理流程。
3. 新账号恢复阶段：
   1. 确认 Claude Code/CLI 与 Claude Desktop 已登录新账号；此时可保持 Desktop 打开。
   2. 读取迁移包清单；必要时生成只读候选 plan 以取得准确类别和会话数量，但不得把候选 plan 当作用户已同意恢复。
   3. 在对话中先输出“候选恢复范围”Markdown 表格，至少包含恢复类别、可恢复状态或数量、处理方式；配置仅写文件/类别名称，Session 仅写“纯 CLI 会话 N 条，恢复到 CLI `/resume`”和“Desktop Code 会话 N 条，恢复到 Desktop 侧边栏”，不得展开标题、正文、项目路径、Session ID、account/org 目录名或配置值。
   4. 等待用户明确选择全量恢复、仅恢复某些类别或排除某些类别；没有明确选择时不得默认全量恢复，也不得进入最终 plan 或 restore。
   5. 在对话中用 Markdown 记录用户选择的“纳入”和“排除”类别；Session 的 Auto Memory、file-history、tool-results 和 Subagent 记录作为所选 Session 的伴随数据，不另行展示具体内容。
   6. 依据用户选择生成最终 `plan`，提供明确的旧 cwd → 新 cwd JSON 路径映射；若现有 plan 范围与用户选择不一致，废弃该 plan 并重新生成，不得手工编辑 plan、manifest 或复用旧哈希。
   7. 读取本地 diff，确认操作范围与用户选择逐类一致；存在 blocked 时停止，不执行 restore，不猜测未知字段或路径。
   8. 在对话中输出“最终恢复计划”Markdown 概述，列出纳入/排除类别、纯 CLI/Desktop Code 会话数量及去向、操作数、blocked 数量，并同时展示 plan 路径、diff 路径和完整计划哈希；不得只提供 JSON/文件链接。
   9. 确认纯 CLI 会话没有 Desktop 元数据操作；Desktop Code 会话同时具有新 CLI JSONL 和当前 account/org 下的新 `local_*.json` 操作。
4. 实际写入前：
   1. 等待用户基于“最终恢复计划”Markdown 概述和完整计划哈希明确要求执行恢复；恢复范围选择不等于执行确认。
   2. 若 plan 包含任一 Desktop 偏好或 Desktop Code 会话操作，要求用户退出 Claude Desktop；不得使用 `--force` 或绕过进程检查。
   3. 使用 plan 文件旁的完整 SHA-256 执行 `restore`。
5. 恢复后立即执行 `verify`；机器校验失败时停止使用目标数据，并向用户提供 rollback 回执路径和哈希。
6. 机器校验通过后，请用户完成两项 UI 验收：
   1. 纯 CLI 会话只在 CLI `/resume` 中出现并可继续。
   2. Desktop Code 会话在新账号 Desktop 侧边栏出现，可打开并继续。
7. UI 验收通过前保留 `restore-receipt.json` 与 `.claude-migration-backup/<UUID>/`；若用户要求撤销，使用完整回执 SHA-256 执行 `rollback`。
8. 插件只依据 `plugins.json` 的 ID/marketplace 清单通过官方命令重新安装；MCP/本地环境中的敏感值只提示用户手动重录，绝不从旧备份自动写入。
9. 不把纯 CLI 会话转换为 Desktop Code 会话；该需求转交独立的 `claude-cli-to-desktop` 子技能。

## 完成条件

1. export 的 manifest 校验通过。
2. 对话中已展示候选范围，用户已明确选择恢复类别；最终 plan 与选择一致且无 blocked。
3. 对话中已展示最终 Markdown 概述，用户确认完整计划哈希，Desktop 写入时应用已退出。
4. verify 返回 `ok=true`。
5. 用户完成 CLI `/resume` 与 Desktop 侧边栏的原界面验收。
6. 回执保留到用户确认无需回滚。
