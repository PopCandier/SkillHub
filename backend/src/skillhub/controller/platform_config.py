"""平台配置（config/platform.json）。

全部字段都有默认值，文件缺失或字段非法时回退默认，不影响启动。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 8300,
    "logLevel": "info",
    "requestTimeoutSeconds": 120,
    "idleTimeoutSeconds": 600,
    "attachmentMaxMb": 20,
    "previewMaxMb": 20,
    "workspaceQuotaMb": 1024,
    "taskRetentionDays": 7,
    "requireAgentToken": True,
}


def _coerce(key: str, value: Any) -> Any:
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if isinstance(default, int):
        try:
            number = int(value)
        except (TypeError, ValueError):
            return default
        return number if number > 0 else default
    if isinstance(default, str):
        text = str(value or "").strip()
        return text or default
    return value if value is not None else default


def load(root: Path) -> dict[str, Any]:
    """读取 config/platform.json，与默认值合并。"""
    config = dict(DEFAULTS)
    path = Path(root) / "config" / "platform.json"
    if not path.is_file():
        return config

    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return config
    if not isinstance(data, dict):
        return config

    for key in DEFAULTS:
        if key in data:
            config[key] = _coerce(key, data[key])
    return config


def save(root: Path, patch: dict[str, Any]) -> dict[str, Any]:
    """合并写入 config/platform.json（只接受已知字段）。"""
    current = load(root)
    for key, value in patch.items():
        if key in DEFAULTS:
            current[key] = _coerce(key, value)

    path = Path(root) / "config" / "platform.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return current