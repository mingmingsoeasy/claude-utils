"""Claude 账号无关配置的字段扫描与合并测试。"""

import copy

import pytest

from claude_migration.restorer import (
    merge_desktop_preferences,
    merge_mcp,
    scan_forbidden_fields,
)


# region｜Forbidden field scan
# 1--------------------------------------------------｜'Forbidden field scan'｜--------------------------------------------------  #
def test_forbidden_field_report_never_contains_secret_value() -> None:
    """验证禁止字段报告只返回位置而不返回值。

    Args:
        None。

    Returns:
        None。

    作用简述：防止审计输出二次泄露配置中的秘密。
    具体逻辑：扫描 env 中的 API Key，断言只产生叶子 JSON Pointer。
    算法复杂度：时间 O(k)，空间 O(k)，k 为样本 JSON 节点数。
    应用场景：settings、MCP 与 Desktop 偏好恢复前的安全门禁。
    uuid: 6550B534-B634-4458-98E9-1649458736D8
    """
    findings = scan_forbidden_fields(
        {"env": {"ANTHROPIC_API_KEY": "secret-value"}}
    )

    assert findings == ["/env/ANTHROPIC_API_KEY"]
    assert "secret-value" not in repr(findings)


def test_forbidden_field_scan_detects_identity_and_by_account_fields() -> None:
    """验证账号、设备与 ByAccount 字段均被识别。

    Args:
        None。

    Returns:
        None。

    作用简述：锁定 Claude Code 与 Desktop 的身份拒绝规则。
    具体逻辑：扫描嵌套对象并比较排序后的 JSON Pointer 列表。
    算法复杂度：时间 O(k)，空间 O(k)，k 为样本 JSON 节点数。
    应用场景：配置恢复计划 blocked 项生成。
    uuid: C6A9C307-BE92-40DE-80F5-B579B517D46A
    """
    findings = scan_forbidden_fields(
        {
            "oauthAccount": {"accountUuid": "old-account"},
            "preferences": {
                "bypassPermissionsOptInByAccount": {"old-account": True},
                "deviceId": "old-device",
            },
        }
    )

    assert findings == [
        "/oauthAccount/accountUuid",
        "/preferences/bypassPermissionsOptInByAccount/old-account",
        "/preferences/deviceId",
    ]


def test_forbidden_field_scan_allows_noncredential_token_setting() -> None:
    """验证名称相近但不承载凭证的模型设置不会误报。

    Args:
        None。

    Returns:
        None。

    作用简述：避免全量恢复 settings.json 时因 `maxTokens` 被错误阻断。
    具体逻辑：扫描常见模型令牌数量设置并断言无禁止路径。
    算法复杂度：时间 O(1)，空间 O(1)，与固定样本字段数相关。
    应用场景：Claude Code 通用设置恢复前的安全扫描。
    uuid: 2B1120D9-0A43-4EA2-904B-F0DBCC3C07B7
    """
    assert scan_forbidden_fields({"maxTokens": 4096}) == []


def test_forbidden_field_scan_allows_include_coauthored_by_setting() -> None:
    """验证协作署名开关不会因包含连续字母 `oauth` 被误报。

    Args:
        None。

    Returns:
        None。

    作用简述：允许恢复 Claude Code 的普通协作署名布尔设置。
    具体逻辑：扫描 `includeCoAuthoredBy` 并断言不存在禁止路径。
    算法复杂度：时间 O(1)，空间 O(1)，与固定样本字段数相关。
    应用场景：全量恢复 `settings.json` 前的禁止字段扫描。
    uuid: 7D6C25F6-E2BC-4827-9130-D8FC2DE223D9
    """
    assert scan_forbidden_fields({"includeCoAuthoredBy": True}) == []


# endregion｜Forbidden field scan
#
#
#
#
# region｜MCP merge
# 1--------------------------------------------------｜'MCP merge'｜--------------------------------------------------  #
def test_mcp_merge_preserves_new_account_identity() -> None:
    """验证 MCP 合并不覆盖新账号身份和现有服务器。

    Args:
        None。

    Returns:
        None。

    作用简述：确保 `~/.claude.json` 采用字段级更新而不是旧文件覆盖。
    具体逻辑：合并导出 MCP 后检查身份、原服务器和新增服务器。
    算法复杂度：时间 O(k)，空间 O(k)，k 为配置节点数。
    应用场景：新账号登录后的全局 MCP 恢复。
    uuid: 52F27CAB-3CF5-4204-A106-B9DD7B492671
    """
    current = {
        "machineID": "new-machine",
        "oauthAccount": {"accountUuid": "new-account"},
        "mcpServers": {"current": {"command": "current"}},
    }
    exported = {
        "mcpServers": {
            "codegraph": {"command": "codegraph", "args": ["serve", "--mcp"]}
        },
        "projectMcpServers": {},
        "manualFields": [],
    }

    merged = merge_mcp(current, exported)

    assert merged["machineID"] == "new-machine"
    assert merged["oauthAccount"] == {"accountUuid": "new-account"}
    assert merged["mcpServers"]["current"]["command"] == "current"
    assert merged["mcpServers"]["codegraph"]["command"] == "codegraph"


def test_mcp_merge_updates_only_project_mcp_fields() -> None:
    """验证项目级 MCP 合并保留新账号的项目信任状态。

    Args:
        None。

    Returns:
        None。

    作用简述：防止迁移项目 MCP 时同步旧账号本地状态。
    具体逻辑：向现有项目写入 MCP，检查 trust 字段未变化且输入未被修改。
    算法复杂度：时间 O(k)，空间 O(k)，k 为配置节点数。
    应用场景：`~/.claude.json.projects` 字段级恢复。
    uuid: 9280EAAF-75D9-4590-9B29-1FEBC17BE08F
    """
    current = {
        "projects": {
            "/new/project": {
                "hasTrustDialogAccepted": False,
                "mcpServers": {"current": {"command": "current"}},
            }
        }
    }
    exported = {
        "mcpServers": {},
        "projectMcpServers": {
            "/new/project": {"restored": {"command": "restored"}}
        },
        "manualFields": [],
    }
    original = copy.deepcopy(current)

    merged = merge_mcp(current, exported)

    assert current == original
    assert merged["projects"]["/new/project"]["hasTrustDialogAccepted"] is False
    assert set(merged["projects"]["/new/project"]["mcpServers"]) == {
        "current",
        "restored",
    }


def test_mcp_merge_rejects_secret_fields_without_echoing_values() -> None:
    """验证未经脱敏的 MCP 配置停止合并且错误不含秘密值。

    Args:
        None。

    Returns:
        None。

    作用简述：避免被修改的备份包把旧凭证写入新账号配置。
    具体逻辑：传入 env 密钥，断言 ValueError 只包含 JSON Pointer。
    算法复杂度：时间 O(k)，空间 O(k)，k 为样本 MCP 节点数。
    应用场景：恢复计划生成前的 fail-closed 校验。
    uuid: 4D49DC06-F31D-4285-9521-408132B3A0D7
    """
    with pytest.raises(ValueError) as error:
        merge_mcp(
            {},
            {
                "mcpServers": {
                    "unsafe": {"env": {"TOKEN": "do-not-print-this"}}
                }
            },
        )

    assert "/mcpServers/unsafe/env/TOKEN" in str(error.value)
    assert "do-not-print-this" not in str(error.value)


# endregion｜MCP merge
#
#
#
#
# region｜Desktop preference merge
# 1--------------------------------------------------｜'Desktop preference merge'｜--------------------------------------------------  #
def test_desktop_preferences_only_merge_allowed_fields() -> None:
    """验证 Desktop 偏好仅覆盖明确允许字段。

    Args:
        None。

    Returns:
        None。

    作用简述：保留新账号 Token，同时恢复通用界面偏好。
    具体逻辑：使用允许集合合并 locale/theme，并忽略旧 oauth 字段。
    算法复杂度：时间 O(k)，空间 O(k)，k 为允许字段数。
    应用场景：Desktop D01-D04 偏好恢复。
    uuid: 361387D7-5BA2-4FAE-9C9A-882445561E4E
    """
    merged = merge_desktop_preferences(
        {"locale": "en-US", "oauth": "new-token"},
        {"locale": "zh-CN", "userThemeMode": "dark", "oauth": "old-token"},
        allowed={"locale", "userThemeMode"},
    )

    assert merged == {
        "locale": "zh-CN",
        "userThemeMode": "dark",
        "oauth": "new-token",
    }


# endregion｜Desktop preference merge
