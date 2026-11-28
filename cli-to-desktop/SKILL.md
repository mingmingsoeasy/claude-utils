---
name: claude-cli-to-desktop
description: Use when a user explicitly wants one or more existing pure Claude CLI sessions to appear in Claude Desktop Code while remaining resumable from CLI. Prefer the built-in /desktop transfer; use the experimental offline metadata path only after exact Session selection, current-schema inspection, plan hash review, Desktop shutdown, verification, and rollback readiness.
---

# Claude CLI to Desktop

## SOP

1. 进入本子技能目录 `cli-to-desktop/`，后续离线工具的 `uv run`、测试和类型检查均从该目录执行；阅读同目录 `README.md` 的模式选择、候选分类、当前 schema、安全边界和故障处理章节。
2. 执行不带 `--session-id` 的 `inspect`，列出尚未被当前 Desktop 元数据引用的纯 CLI 候选；不得把全部会话默认批量转换。
3. 让用户按完整 Session ID 明确选择一条已备份或可丢弃的候选；再执行带 `--session-id` 的 `inspect`，核对项目目录、标题、轮次和时间，不输出对话正文。
4. 默认使用产品内置模式：
   1. 在该会话原项目目录执行 `claude --resume <session-id>`。
   2. 在 Claude Code 交互界面输入 `/desktop`。
   3. 等待 Claude Code 保存会话并打开 Claude Desktop；命令不存在、Desktop 版本过低或打开失败时停止，不伪造成功。
   4. 完成侧边栏、正文与工具渲染、Desktop 继续一轮、CLI 再次 Resume 四项验收。
5. 只有用户明确要求离线或批量，且接受 experimental 风险时，才进入离线模式：
   1. 选择当前账号目录中的一份 `local_*.json` 作为同版本模板。
   2. 执行 `inspect --session-id` 和 `plan --template`；plan 阶段允许 Desktop 保持运行。
   3. 展示元数据目标、模板检查结果、操作数、context SHA-256、plan SHA-256 和 blocked；不得在聊天中抄写账号/组织 UUID。
   4. 确认计划只有一个 `create local_UUID.json` 操作，不复制、移动、重命名或改写 CLI JSONL。
6. 离线实际写入前要求用户退出 Claude Desktop；使用完整 plan SHA-256 执行 `install`，不得提供 `--force`。
7. Desktop 仍关闭时立即执行 `verify`；机器校验失败则保持 Desktop 关闭，并使用完整 receipt SHA-256 执行 `rollback`。
8. 机器校验通过后启动 Desktop，依次完成四项真实验收；任何一项失败都先退出 Desktop，再 rollback。
9. 单条真实验收通过前不得批量执行离线模式；通过后仍需逐条生成独立 plan、receipt 和验收记录。
10. 不修改 CLI Session ID、消息 UUID、Tool-use ID、Thinking signature、时间戳、账号/组织 ID、凭证或设备/网络身份；不承诺避免服务端关联、风控或封号。

## 完成条件

1. 用户明确选择精确 Session ID。
2. 官方模式完成四项验收，或离线模式的 plan/context/receipt 哈希和机器 verify 全部通过。
3. Desktop 和 CLI 均能打开同一原 Session ID，且没有重复 JSONL 正文。
4. 离线模式的回执保留到用户确认无需回滚。
