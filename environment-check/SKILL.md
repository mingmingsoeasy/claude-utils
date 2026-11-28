---
name: claude-environment-check
description: Use when checking safety readiness before registering, logging into, or installing Claude for traveling staff or company users in any specified region, covering network exit identity, proxy/VPN/TUN, DNS/WebRTC leak, official download source, browser and Google connections, local Claude/Anthropic credentials, and conflicting auth configuration.
parent: claude-utils
---

# Claude Environment Check

## 使用边界

1. 只检查安全相关配置：网络出口身份、代理/VPN/TUN、DNS/WebRTC、TLS/证书、官方安装源、浏览器状态、Google 连接、本地 Claude/Anthropic 凭证。
2. 不检查硬件、内存、CPU、系统版本、设备型号等普通兼容性项目，除非用户明确要求。
3. 不自动删除文件、不修改配置、不输出 API key、OAuth token、cookie、Keychain 密码或代理密码。
4. 不用于绕过服务条款、服务地区限制、封禁、风控或账号限制；只用于确认注册/安装前的本机安全状态。
5. 面向出差同事时，默认检查目标是：出口网络身份与实际出差地点或公司要求一致，浏览器无泄漏，安装来源官方，旧凭证不污染当前注册/登录流程。

## 资料依据

| 类型 | 链接 | 用法 |
| --- | --- | --- |
| 官方 | `https://code.claude.com/docs/en/setup` | 官方安装入口、验证命令、认证入口 |
| 官方 | `https://code.claude.com/docs/zh-CN/quickstart` | 初次使用前置条件和安装入口 |
| 官方 | `https://code.claude.com/docs/zh-CN/env-vars` | 环境变量、设置文件、优先级 |
| 官方 | `https://code.claude.com/docs/en/corporate-proxy` | 网络 allowlist、HTTP/HTTPS 代理、CA 证书配置 |
| 官方 | `https://code.claude.com/docs/en/iam` | 认证方式、凭证存储、凭证优先级 |
| 第三方 | `https://ipcheck.ing/` | 出口 IP、ASN/ISP、DNS/WebRTC、浏览器网络身份人工确认 |

## 输出格式

所有检查完成后一次性输出报告，不要分段要求用户继续。

报告结构固定为：

1. 结论总览
2. 分类判定
3. 高风险问题
4. 检查明细
5. 需人工确认
6. 建议操作

结论总览固定用一句话说明：

```text
总判定：{emoji} {判定}。{一句话原因}
```

分类判定表字段固定为：

| 分类 | 判定 | 关键证据 | 影响 | 下一步 |
| --- | --- | --- | --- | --- |

判定取值固定为：

| 判定 | 含义 |
| --- | --- |
| ✅ 通过 | 安全状态清晰，符合用户目标环境或官方来源 |
| ⚠️ 警告 | 可能可用，但存在代理/TUN、旧配置、浏览器状态或安装来源不确定 |
| ❌ 失败 | 明确存在安全风险、来源不可信、关键网络不可达或凭证冲突 |
| 👀 需人工确认 | 需要用户在浏览器、Google 账号、Keychain、公司 IT 或组织后台确认 |

分类名称固定优先使用：

| 分类 | 覆盖范围 |
| --- | --- |
| 🌐 网络出口 | 官方域名、allowlist、ipcheck 终端探测、浏览器出口 |
| 🧩 代理/VPN/TUN | 代理环境变量、系统代理、fake-ip、utun、代理进程 |
| 🛡️ TLS/证书 | 自定义 CA、证书文件、TLS 检查 |
| 🔐 凭证与旧配置 | 环境变量、settings、Keychain、本地 Claude 残留 |
| 🧭 浏览器人工确认 | ipcheck 浏览器页面、Google connections、站点数据、扩展 |

检查明细表字段固定为：

| 分类 | 检查项 | 判定 | 证据 | 建议 |
| --- | --- | --- | --- | --- |

输出规则：

- 先输出失败和警告，再输出通过项。
- 每个分类最多保留 1-3 条关键证据，避免把原始命令输出整段贴出来。
- 证据中脱敏公网 IP、token、cookie、代理账号密码和个人邮箱。
- 对用户必须打开浏览器确认的项目，统一使用 `👀 需人工确认`。
- 不要把 `403`、`404`、`426` 机械判为失败；结合 TLS 是否正常、站点用途和浏览器确认项判断。

## 执行步骤

### 1. 说明检查边界

开始前说明：

- 本检查不会清理本机文件。
- 本检查不会读取或展示密钥值。
- 本检查不判断服务端风控结论。
- 本检查只回答：当前本机环境是否适合安全注册、登录、安装 Claude。
- 若用户需要清理旧残留，应另用 `claude-cleanup-audit`。

### 2. 确认目标环境

向用户确认或从上下文读取：

| 项 | 说明 |
| --- | --- |
| 使用地点 | 例如指定出差地区、公司办公室、酒店网络、家庭网络 |
| 注册/安装目标 | Claude.ai、Claude Desktop、Claude Code、Anthropic Console |
| 允许的网络方式 | 公司 VPN、公司代理、普通本地网络、指定网关 |
| 不允许的状态 | 未知代理、公共 Wi-Fi 未隔离、浏览器泄漏、旧账号凭证污染 |

如果用户没有说明目标地区或公司策略，不要猜测；报告中标为“需人工确认”。

### 3. 检查官方入口和安装源

执行：

```bash
for u in \
  https://claude.ai \
  https://claude.ai/download \
  https://code.claude.com \
  https://docs.anthropic.com \
  https://downloads.claude.ai; do
  printf '%s\t' "$u"
  curl -LIsS --max-time 8 "$u" -o /dev/null \
    -w 'http=%{http_code}\tssl=%{ssl_verify_result}\tremote=%{remote_ip}\n' \
    2>/dev/null || printf 'curl_failed\n'
done
```

检查本机是否已有 Claude Code，以及来源是否清晰：

```bash
command -v claude >/dev/null 2>&1 && command -v claude || true
claude --version 2>/dev/null || true
printf 'homebrew='
brew list --cask 2>/dev/null | /usr/bin/grep -E '^claude-code(@latest)?$' || true
printf 'npm_global='
npm list -g @anthropic-ai/claude-code --depth=0 2>/dev/null || true
```

判定：

- 官方入口 TLS 正常且可访问：通过；HTTP 403/404 不一定失败，结合站点性质判断。
- 官方下载域名不可达或 TLS 失败：失败。
- 已安装 Claude Code 但来源不明：警告。
- 安装包来自非官方镜像、网盘、未知脚本：失败，建议停用并改用官方入口。

### 4. 检查 Claude 官方网络 allowlist

执行：

```bash
for u in \
  https://api.anthropic.com \
  https://claude.ai \
  https://platform.claude.com \
  https://downloads.claude.ai \
  https://storage.googleapis.com \
  https://bridge.claudeusercontent.com; do
  printf '%s\t' "$u"
  curl -LIsS --max-time 8 "$u" -o /dev/null \
    -w 'http=%{http_code}\tssl=%{ssl_verify_result}\tremote=%{remote_ip}\n' \
    2>/dev/null || printf 'curl_failed\n'
done
```

判定：

- TLS 验证成功且能得到 HTTP 状态码：通过；不要求全部为 200。
- DNS、连接、TLS 任一失败：失败。
- remote IP 为 `127.0.0.1`：说明终端走本地代理，列为警告，继续检查代理来源。
- remote IP 或 DNS 结果为 `198.18.0.x`：说明处于 fake-ip/TUN 环境，列为警告，继续检查 TUN。

### 5. 检查出口 IP 与浏览器网络身份

执行终端探测：

```bash
curl -LIsS --max-time 10 https://ipcheck.ing/ -o /dev/null \
  -w 'http=%{http_code}\tssl=%{ssl_verify_result}\tremote=%{remote_ip}\tcontent_type=%{content_type}\n' \
  2>/dev/null || printf 'curl_failed\n'
curl -LsS --max-time 10 https://ipcheck.ing/ 2>/dev/null \
  | /usr/bin/head -c 300 \
  | /usr/bin/sed -E 's/[0-9]{1,3}(\.[0-9]{1,3}){3}/<redacted-ip>/g'
```

要求用户用实际注册/安装时使用的浏览器打开：

```text
https://ipcheck.ing/
```

人工记录这些字段，不要输出完整公网 IP：

| 字段 | 安全判断 |
| --- | --- |
| 地区 | 应与用户实际出差地点或公司指定出口一致；不同出差地区都应按用户目标地区或公司认可出口人工确认 |
| ASN/ISP | 应为用户预期的运营商、公司出口、VPN/代理服务商 |
| Proxy/VPN/Tor | 与公司要求一致才通过；未知状态列为警告 |
| WebRTC | 不应泄漏非预期本地公网 IP |
| DNS | DNS 出口应与网络出口策略一致，不应泄漏到非预期本地运营商 |

判定：

- 浏览器页面能正常打开，且出口、DNS、WebRTC 与目标环境一致：通过。
- curl 返回 403、Cloudflare challenge、要求启用 JavaScript 或 cookies：终端项列为需人工确认，不等于失败。
- 浏览器页面显示地区、ASN、DNS、WebRTC 与目标环境不一致：失败。

### 6. 检查代理、VPN、TUN 和 fake-ip

执行：

```bash
env | /usr/bin/grep -E '^(HTTPS?_PROXY|https?_proxy|NO_PROXY|no_proxy|ALL_PROXY|all_proxy)=' \
  | /usr/bin/sed -E 's#//[^/@]+@#//***@#; s#(https?://)([^/:]+):[0-9]+#\1\2:<port>#; s#(socks[0-9a-z]*://)([^/:]+):[0-9]+#\1\2:<port>#' || true
scutil --proxy 2>/dev/null | /usr/bin/sed -n '1,120p'
for h in api.anthropic.com claude.ai platform.claude.com downloads.claude.ai ipcheck.ing; do
  printf 'HOST\t%s\n' "$h"
  /usr/bin/dscacheutil -q host -a name "$h" 2>/dev/null | /usr/bin/head -20
done
```

检查路由和常见代理进程：

```bash
for h in api.anthropic.com claude.ai ipcheck.ing; do
  ip=$(/usr/bin/dscacheutil -q host -a name "$h" 2>/dev/null | /usr/bin/awk '/ip_address:/ {print $2; exit}')
  [ -n "$ip" ] && route -n get "$ip" 2>/dev/null | /usr/bin/sed -n '1,20p'
done
pgrep -af 'Clash|clash|mihomo|Surge|Quantumult|Stash|sing-box|v2ray|xray|V2ray|Loon|Shadowrocket|Proxifier|WireGuard|Tailscale|Mullvad|Tunnelblick|OpenVPN|outline|Outline' 2>/dev/null \
  | /usr/bin/sed -E 's#(/[[:alnum:]_. -]+)+/#<path>/#g' || true
```

判定：

- 没有未知代理变量，系统代理与公司策略一致：通过。
- 环境变量存在 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`：警告，确认是否为公司或用户预期代理。
- SOCKS 代理用于 Claude Code：失败；Claude Code 官方文档说明不支持 SOCKS 代理。
- DNS 返回 `198.18.0.x` 或路由走 `utun*`：警告，说明处于 fake-ip/TUN 环境；需要与浏览器 ipcheck 结果一起判断。
- 检测到代理/VPN/TUN 进程但用户不知情：失败。

### 7. 检查 TLS 与证书配置

执行：

```bash
env | /usr/bin/grep -E '^(NODE_EXTRA_CA_CERTS|CLAUDE_CODE_CERT_STORE|SSL_CERT_FILE|REQUESTS_CA_BUNDLE)=' \
  | /usr/bin/sed -E 's/=.*$/=<set>/' || true
for f in "$NODE_EXTRA_CA_CERTS" "$SSL_CERT_FILE" "$REQUESTS_CA_BUNDLE"; do
  [ -n "$f" ] && [ ! -e "$f" ] && printf 'MISSING_CERT_FILE\t%s\n' "$f"
done
```

判定：

- 未设置自定义证书，官方站点 TLS 正常：通过。
- 设置了自定义 CA 且文件存在、来源为公司 IT 或用户明确配置：通过或警告。
- 自定义 CA 文件不存在：失败。
- 公司网络做 TLS inspection 但用户不知情：警告或失败，按公司安全策略判断。

### 8. 检查认证变量与旧账号配置

执行：

```bash
env | /usr/bin/grep -E '^(ANTHROPIC_|CLAUDE_|AWS_|GOOGLE_|GCLOUD_)=' \
  | /usr/bin/sed -E 's/=.*$/=<set>/' || true
for f in \
  "$HOME/.claude/settings.json" \
  "$HOME/.claude/settings.local.json" \
  "$PWD/.claude/settings.json" \
  "$PWD/.claude/settings.local.json" \
  "$PWD/.mcp.json"; do
  [ -f "$f" ] && printf 'SETTINGS_FOUND\t%s\n' "$f"
done
for f in \
  "$HOME/.claude/settings.json" \
  "$HOME/.claude/settings.local.json" \
  "$PWD/.claude/settings.json" \
  "$PWD/.claude/settings.local.json" \
  "$PWD/.mcp.json"; do
  [ -f "$f" ] || continue
  printf 'SETTINGS_KEYS\t%s\n' "$f"
  /usr/bin/grep -En '"(env|apiKeyHelper|ANTHROPIC_|CLAUDE_|Authorization|x-api-key|token|secret|cookie)"' "$f" 2>/dev/null \
    | /usr/bin/sed -E 's/("([^"]|\\")*"[[:space:]]*:[[:space:]]*)".*"/\1"<redacted>"/'
done
```

判定：

- 没有 Claude/Anthropic 认证变量、没有旧 settings：通过。
- 存在 `ANTHROPIC_API_KEY`、`ANTHROPIC_AUTH_TOKEN`、`CLAUDE_CODE_OAUTH_TOKEN`：警告；注册/登录前必须确认来源。
- 存在 `ANTHROPIC_BASE_URL` 或网关变量：警告；确认是否为公司指定网关。
- 同时存在多个认证来源：失败，先厘清当前会被使用的凭证。
- 项目级 `.claude/settings.local.json` 含个人 token、secret、cookie：失败。

### 9. 检查 Keychain 与本地 Claude 残留

macOS 执行：

```bash
/usr/bin/security find-generic-password -s "Claude Code" >/dev/null 2>&1 && printf 'KEYCHAIN_FOUND\tClaude Code\n' || true
/usr/bin/security find-generic-password -s "Claude" >/dev/null 2>&1 && printf 'KEYCHAIN_FOUND\tClaude\n' || true
/usr/bin/security find-generic-password -s "Anthropic" >/dev/null 2>&1 && printf 'KEYCHAIN_FOUND\tAnthropic\n' || true
for p in \
  "$HOME/.claude" \
  "$HOME/.claude.json" \
  "$HOME/.claude.json.backup" \
  "$HOME/.claude-profiles" \
  "$HOME/.cli-proxy-api" \
  "$HOME/Library/Application Support/Claude" \
  "$HOME/Library/HTTPStorages/com.anthropic.claudefordesktop"; do
  [ -e "$p" ] && printf 'FOUND_PATH\t%s\n' "$p"
done
```

判定：

- 未发现 Keychain 和本地 Claude 残留：通过。
- Keychain 中存在 Claude/Anthropic：需人工确认，不读取密码。
- 发现 `.claude`、`.claude.json`、`.claude-profiles`、Desktop HTTPStorages：警告；如目标是干净注册/登录，应先运行 `claude-cleanup-audit`。

### 10. 检查浏览器、Google 连接与扩展

提醒用户在实际注册/安装使用的浏览器中手工检查：

| 位置 | 操作 |
| --- | --- |
| `https://myaccount.google.com/connections` | 检查 Claude、Anthropic 或相关第三方连接是否符合预期 |
| Chrome `chrome://settings/content/all` | 搜索 `claude.ai`、`anthropic.com`，确认站点数据是否符合预期 |
| Chrome `chrome://extensions` | 检查 Claude、Anthropic、Claude Code Chat、AI usage monitor、proxy、gateway 类扩展 |
| `https://ipcheck.ing/` | 用实际浏览器确认出口、DNS、WebRTC 状态 |

判定：

- Google 连接、站点数据、扩展、ipcheck 页面均符合预期：通过。
- 存在未知 Claude/Anthropic 连接或第三方扩展：警告。
- 浏览器页面与终端检查明显不一致：警告或失败，按用户实际注册使用的浏览器结果优先。

### 11. 汇总建议

按优先级输出：

1. ❌ 失败：未知代理/VPN、TLS 失败、官方域名不可达、凭证冲突、非官方安装源、浏览器泄漏。
2. ⚠️ 警告：TUN/fake-ip、旧 Claude 残留、公司网关、浏览器和终端出口不一致。
3. 👀 需人工确认：ipcheck 浏览器页面、Google connections、Keychain、公司 IT 网络策略。
4. ✅ 通过：只保留与安全结论有关的关键通过项，不要罗列无关系统信息。

报告中不要输出“万无一失”“保证不关联”“保证解封”等结论。
