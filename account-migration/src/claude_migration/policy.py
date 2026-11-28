"""Claude 账号迁移的导出白名单与敏感字段策略。"""

from typing import Final


# region｜Claude Code export policy
# 1--------------------------------------------------｜'Claude Code export policy'｜--------------------------------------------------  #
CLAUDE_CONFIG_NAMES: Final[tuple[str, ...]] = (
    "settings.json",
    "CLAUDE.md",
    "skills",
    "agents",
    "commands",
    "rules",
    "output-styles",
    "statusline-command.sh",
)

CLAUDE_SESSION_NAMES: Final[tuple[str, ...]] = (
    "projects",
    "file-history",
)

CLAUDE_RUNTIME_NAMES: Final[tuple[str, ...]] = (
    "tasks",
    "jobs",
    "session-env",
    "telemetry",
    "security",
    "shell-snapshots",
    "debug",
    "downloads",
    "cache",
)


# endregion｜Claude Code export policy
#
#
#
#
# region｜Desktop export policy
# 1--------------------------------------------------｜'Desktop export policy'｜--------------------------------------------------  #
DESKTOP_CONFIG_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "locale",
        "userThemeMode",
    }
)

DESKTOP_WINDOW_STATE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "width",
        "height",
        "x",
        "y",
        "isMaximized",
        "isFullScreen",
        "displayBounds",
    }
)

DESKTOP_PREFERENCE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "menuBarEnabled",
        "sidebarMode",
    }
)

ELECTRON_PREFERENCE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "spellcheck",
    }
)

DESKTOP_EXCLUDED_NAMES: Final[tuple[str, ...]] = (
    "Cookies",
    "Local Storage",
    "Session Storage",
    "WebStorage",
    "Network Persistent State",
    "TransportSecurity",
    "DIPS",
    "Cache",
    "Code Cache",
    "GPUCache",
)


# endregion｜Desktop export policy
#
#
#
#
# region｜Secret detection
# 1--------------------------------------------------｜'Secret detection'｜--------------------------------------------------  #
SENSITIVE_KEY_TERMS: Final[tuple[str, ...]] = (
    "token",
    "secret",
    "password",
    "credential",
    "cookie",
    "authorization",
    "apikey",
    "api_key",
    "accesskey",
    "access_key",
    "privatekey",
    "private_key",
    "headers",
    "env",
)

FORBIDDEN_IDENTITY_TERMS: Final[tuple[str, ...]] = (
    "oauth",
    "accountuuid",
    "organizationuuid",
    "machineid",
    "deviceid",
    "anthropic_api_key",
    "anthropic_auth_token",
    "byaccount",
)

FORBIDDEN_SECRET_SUFFIXES: Final[tuple[str, ...]] = (
    "token",
    "cookie",
    "secret",
    "password",
    "credential",
    "authorization",
    "apikey",
    "api_key",
)


def is_sensitive_key(key: str) -> bool:
    """判断配置字段名是否可能直接承载凭证。

    Args:
        key: 待检查的 JSON 对象字段名。

    Returns:
        字段名包含任一敏感词时返回 True。

    作用简述：统一 MCP 配置的字段级脱敏边界。
    具体逻辑：字段名转小写后执行敏感词包含匹配。
    算法复杂度：时间 O(t * k)，空间 O(k)，t 为敏感词数，k 为字段名长度。
    应用场景：导出 `~/.claude.json` 中 MCP 配置前的递归清洗。
    uuid: 20CC92D0-EFE8-45E8-B2F7-D2B8185E8AE9
    """
    normalized = key.lower()
    return any(term in normalized for term in SENSITIVE_KEY_TERMS)


def is_forbidden_field(key: str) -> bool:
    """判断字段名是否携带旧账号身份、设备状态或凭证。

    Args:
        key: 待检查的 JSON 对象字段名。

    Returns:
        字段必须阻止自动恢复时返回 True。

    作用简述：为 settings、MCP 和 Desktop 配置提供统一恢复门禁。
    具体逻辑：规范为小写，排除普通协作署名开关后匹配禁止词，并将 `env` 容器整体视为敏感输入。
    算法复杂度：时间 O(t * k)，空间 O(k)，t 为禁止词数，k 为字段名长度。
    应用场景：恢复计划扫描和配置字段级合并。
    uuid: 70395F5F-7C71-450F-9B24-789EE1BE26C8
    """
    normalized = key.lower()
    if normalized == "includecoauthoredby":
        return False
    return (
        normalized == "env"
        or any(term in normalized for term in FORBIDDEN_IDENTITY_TERMS)
        or any(normalized.endswith(term) for term in FORBIDDEN_SECRET_SUFFIXES)
    )


# endregion｜Secret detection
