---
name: claude-utils
description: 手动调用 claude-utils 时使用。当用户明确要求导出或恢复 Claude 账号切换数据、清理 Claude 本地残留、审计 Claude Desktop/Claude Code/Claude CLI 环境、检查 Claude 注册/登录环境，或把选定的纯 CLI 会话显示到 Desktop Code 侧边栏时使用。
---

## 触发条件

仅在用户明确要求 Claude 账号迁移、本地清理、环境审计、注册/登录前检查或 CLI → Desktop 会话转换时手动触发。

## 推荐流程

账号切换的通用顺序：先使用 `claude-account-migration` 导出并验证迁移包，再使用 `claude-cleanup-audit` 清理本机 Claude 相关残留，随后使用 `claude-environment-check` 检查环境。用户登录新账号后，再使用 `claude-account-migration` 执行 plan、restore、verify 和必要时 rollback。只有用户还要求把纯 CLI 会话显示到 Desktop 侧边栏时，最后可选使用 `claude-cli-to-desktop`。

注意：该流程只用于本机残留清理和环境健康检查，不承诺规避服务端风控、封禁或账号限制。

| 子技能 | 路径 | 使用场景 |
| --- | --- | --- |
| claude-account-migration | account-migration/SKILL.md | 账号切换前安全导出配置、CLI/Desktop Code 会话，登录新账号后按原界面恢复、校验与回滚 |
| claude-cleanup-audit | cleanup-audit/SKILL.md | 审计并清理本机 Claude Desktop、Claude Code、Claude CLI、浏览器、Keychain、第三方工具等残留 |
| claude-environment-check | environment-check/SKILL.md | 检查注册、登录、安装 Claude 前的安全环境：网络出口、代理/VPN/TUN、DNS/WebRTC、官方来源、旧凭证、浏览器和 Google 连接 |
| claude-cli-to-desktop | cli-to-desktop/SKILL.md | 可选：把用户精确选择的纯 CLI 会话显示到 Desktop Code；优先内置 `/desktop`，离线模式只新建可回滚索引，不复制正文 |
