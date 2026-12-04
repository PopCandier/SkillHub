"""Adapter 与 Controller 之间的统一协议：错误码、响应 Envelope、参数校验。

只依赖标准库 —— adapter 运行在用户自己的 conda 环境里，
不能为了通信往那个环境里装任何第三方包。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


class Codes:
    """对外错误码。详细 traceback 只进日志，不进响应。"""

    INVALID_INPUT = "INVALID_INPUT"
    SKILL_NOT_FOUND = "SKILL_NOT_FOUND"
    SKILL_DISABLED = "SKILL_DISABLED"
    RUNTIME_NOT_READY = "RUNTIME_NOT_READY"
    MODEL_NOT_READY = "MODEL_NOT_READY"
    RESOURCE_EXHAUSTED = "RESOURCE_EXHAUSTED"
    EXECUTION_TIMEOUT = "EXECUTION_TIMEOUT"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    CANCELLED = "CANCELLED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class SkillError(Exception):
    """在 adapter 里抛出它，SDK 会自动映射成统一错误对象。

    用法：
        raise SkillError(Codes.INVALID_INPUT, "图片不存在", {"field": "image_path"})
    """

    def __init__(
        self,
        code: str,
        message: str,
        details: Any = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.retryable = retryable

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
            "retryable": self.retryable,
        }


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ok(
    request_id: str,
    adapter_id: str,
    skill_id: str,
    data: Any,
    duration_ms: int,
) -> dict[str, Any]:
    return {
        "success": True,
        "request_id": request_id,
        "adapter_id": adapter_id,
        "skill_id": skill_id,
        "data": data,
        "error": None,
        "metadata": {"duration_ms": duration_ms, "created_at": now_iso()},
    }


def fail(
    request_id: str,
    adapter_id: str,
    skill_id: str,
    error: dict[str, Any],
    duration_ms: int,
) -> dict[str, Any]:
    return {
        "success": False,
        "request_id": request_id,
        "adapter_id": adapter_id,
        "skill_id": skill_id,
        "data": None,
        "error": error,
        "metadata": {"duration_ms": duration_ms, "created_at": now_iso()},
    }


# ───────────────────────── 参数校验 ─────────────────────────

_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    # 文件/图片参数按“非空路径字符串”校验，存在性由 adapter 检查
    "file": lambda v: isinstance(v, str) and bool(v.strip()),
    "image": lambda v: isinstance(v, str) and bool(v.strip()),
}

_TYPE_LABEL = {
    "string": "字符串",
    "number": "数字",
    "boolean": "布尔值",
    "object": "对象",
    "array": "数组",
    "file": "文件路径",
    "image": "图片路径",
}


def skill_by_id(skills: list[dict], skill_id: str) -> dict | None:
    for skill in skills:
        if skill.get("id") == skill_id:
            return skill
    return None


def apply_defaults(skill: dict, params: dict | None) -> dict:
    """补默认值，不改动调用方传入的对象。"""
    out = dict(params or {})
    for p in skill.get("parameters") or []:
        name = p.get("name")
        if not name or name in out:
            continue
        if p.get("default") not in (None, ""):
            out[name] = p["default"]
    return out


def check_params(skill: dict, params: dict) -> None:
    """按 Skill 元数据校验参数；不通过抛 INVALID_INPUT。

    必填缺失时，details 里带 missing 列表（name/type/description），
    方便 Agent 直接告诉用户缺什么、要什么。
    """
    missing = []
    for p in skill.get("parameters") or []:
        name = str(p.get("name") or "")
        if not name:
            continue

        value = params.get(name)
        if value is None or value == "":
            if p.get("required"):
                missing.append({
                    "name": name,
                    "type": str(p.get("type") or "string"),
                    "description": str(p.get("description") or ""),
                })
            continue

        expected = str(p.get("type") or "string")
        check = _TYPE_CHECKS.get(expected)
        if check is not None and not check(value):
            raise SkillError(
                Codes.INVALID_INPUT,
                f"参数 {name} 类型应为{_TYPE_LABEL.get(expected, expected)}",
                {"field": name, "expected": expected, "actual": type(value).__name__},
            )

    # 所有必填缺失项收集完，一次性报错（Agent 可直接把 missing 列给用户）
    if missing:
        names = "、".join(m["name"] for m in missing)
        raise SkillError(
            Codes.INVALID_INPUT,
            f"缺少必填参数：{names}",
            {"missing": missing},
        )