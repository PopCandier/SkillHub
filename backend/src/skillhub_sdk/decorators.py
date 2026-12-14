"""装饰器式 Adapter API —— 用户只写 @skill 函数，进程/端口/并发/日志全由平台管。

一个 adapter 目录里只需要一个 adapter.py：

    from skillhub_sdk import skill, health, startup, ImagePath

    @startup
    def load():
        ...

    @skill(name="图片文字识别", description="识别图片中的文字",
           returns={"text": "string"})
    def image_ocr(image_path: ImagePath) -> dict:
        return {"text": "..."}
"""
from __future__ import annotations

import asyncio
import inspect
import re
import typing
from typing import Any, Callable

from .base import BaseAdapter
from .protocol import Codes, SkillError


class ImagePath(str):
    """标注：参数是图片路径（Skill 元数据里记为 image）。"""


class FilePath(str):
    """标注：参数是文件路径（Skill 元数据里记为 file）。"""


SKILL_ATTR = "__skillhub_skill__"
HEALTH_ATTR = "__skillhub_health__"
STARTUP_ATTR = "__skillhub_startup__"
SHUTDOWN_ATTR = "__skillhub_shutdown__"
PROFILE_ATTR = "__skillhub_profile__"
# 生命周期回调：同一个 skill 可以挂多个，按定义顺序串行执行
CALLBACK_ATTR = "__skillhub_callbacks__"

_KNOWN_TYPES = ("string", "number", "boolean", "object", "array", "file", "image")

_PLAIN_TYPES = {
    str: "string",
    int: "number",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
    ImagePath: "image",
    FilePath: "file",
}

_NAME_TYPES = {
    "str": "string",
    "int": "number",
    "float": "number",
    "bool": "boolean",
    "list": "array",
    "List": "array",
    "Sequence": "array",
    "dict": "object",
    "Dict": "object",
    "ImagePath": "image",
    "FilePath": "file",
}


# ───────────────────────── 类型解析 ─────────────────────────


def _unwrap_optional(annotation: Any) -> Any:
    origin = typing.get_origin(annotation)
    if origin is typing.Union:
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0]
    return annotation


def _resolve_type(annotation: Any) -> str:
    if annotation is inspect.Signature.empty or annotation is None:
        return "string"

    annotation = _unwrap_optional(annotation)

    if typing.get_origin(annotation) is typing.Annotated:
        args = typing.get_args(annotation)
        annotation = args[0] if args else str

    if annotation in _PLAIN_TYPES:
        return _PLAIN_TYPES[annotation]

    origin = typing.get_origin(annotation)
    if origin in (list, tuple, set, frozenset):
        return "array"
    if origin is dict:
        return "object"

    if isinstance(annotation, str):
        name = annotation.split(".")[-1].strip("\"'")
        return _NAME_TYPES.get(name, "string")

    if isinstance(annotation, type):
        if issubclass(annotation, bool):
            return "boolean"
        if issubclass(annotation, str):
            return "string"
        if issubclass(annotation, int) or issubclass(annotation, float):
            return "number"
        if issubclass(annotation, (list, tuple, set)):
            return "array"
        if issubclass(annotation, dict):
            return "object"

    return "string"


def _type_hints(fn: Callable) -> dict[str, Any]:
    try:
        return typing.get_type_hints(fn, include_extras=True)
    except Exception:  # noqa: BLE001 - 类型解析失败就退回原始注解
        return {}


# ───────────────────────── 元数据构建 ─────────────────────────

_REST_PARAM = re.compile(r"^\s*:param\s+([A-Za-z_]\w*)\s*:\s*(.*)$")
_REST_RETURN = re.compile(r"^\s*:returns?\s*:\s*(.*)$")
_GOOGLE_HEADER = re.compile(r"^\s*(Args|Arguments|Parameters|参数)\s*:\s*$", re.IGNORECASE)
_GOOGLE_ENTRY = re.compile(r"^\s*([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*:\s*(.*)$")


def _parse_docstring(fn: Callable) -> tuple[str, dict[str, str], str]:
    """解析 docstring：摘要、参数说明（:param / Google Args）、返回说明。

    支持两种常见写法：
        :param image_path: 图片路径
        :return: 识别结果

        Args:
            image_path (str): 图片路径
    """
    doc = inspect.getdoc(fn) or ""
    if not doc:
        return "", {}, ""

    lines = doc.splitlines()
    summary_lines: list[str] = []
    params: dict[str, str] = {}
    returns_desc = ""
    mode = "summary"
    current = ""

    for line in lines:
        stripped = line.strip()

        if not stripped:
            if mode == "summary" and summary_lines:
                mode = "after"
            continue

        match = _REST_PARAM.match(line)
        if match:
            current = match.group(1)
            params[current] = match.group(2).strip()
            mode = "params"
            continue

        match = _REST_RETURN.match(line)
        if match:
            returns_desc = match.group(1).strip()
            current = ""
            mode = "returns"
            continue

        if _GOOGLE_HEADER.match(line):
            mode = "google"
            current = ""
            continue

        if mode == "summary":
            summary_lines.append(stripped)
            continue

        if mode == "params" and current:
            params[current] = f"{params[current]} {stripped}".strip()
            continue

        if mode == "google":
            match = _GOOGLE_ENTRY.match(line)
            if match:
                current = match.group(1)
                params[current] = match.group(3).strip()
            elif current and line[:1].isspace():
                params[current] = f"{params[current]} {stripped}".strip()
            continue

        if mode == "returns" and stripped:
            returns_desc = f"{returns_desc} {stripped}".strip()

    return " ".join(summary_lines).strip(), params, returns_desc


def _build_parameters(fn: Callable, descriptions: dict[str, str] | None) -> list[dict]:
    hints = _type_hints(fn)
    signature = inspect.signature(fn)
    descriptions = descriptions or {}
    parameters: list[dict] = []

    for name, param in signature.parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        annotation = hints.get(name, param.annotation)
        required = param.default is inspect.Signature.empty
        default = None if required else param.default
        if default is not None and not isinstance(default, (str, int, float, bool, list, dict)):
            default = str(default)
        parameters.append(
            {
                "name": name,
                "type": _resolve_type(annotation),
                "required": required,
                "default": default,
                "description": str(descriptions.get(name) or ""),
            }
        )
    return parameters


def _build_returns(returns: Any) -> list[dict]:
    if returns is None:
        return [{"name": "result", "type": "object", "description": ""}]

    def _desc(value: dict) -> str:
        return str(value.get("desc") or value.get("description") or "")

    if isinstance(returns, dict):
        out = []
        for name, value in returns.items():
            if isinstance(value, dict):
                item = {
                    "name": str(name),
                    "type": str(value.get("type") or "object"),
                    "description": _desc(value),
                }
            else:
                item = {"name": str(name), "type": str(value), "description": ""}
            if item["type"] not in _KNOWN_TYPES:
                raise TypeError(f"returns.{name} 的类型 {item['type']} 不受支持：{_KNOWN_TYPES}")
            out.append(item)
        return out or [{"name": "result", "type": "object", "description": ""}]

    if isinstance(returns, (list, tuple)):
        out = []
        for item in returns:
            if not isinstance(item, dict) or not item.get("name"):
                raise TypeError("returns 列表里每项需要 {name, type, desc}")
            out.append(
                {
                    "name": str(item["name"]),
                    "type": str(item.get("type") or "object"),
                    "description": _desc(item),
                }
            )
        return out

    raise TypeError("returns 需要是 dict（字段→类型）或 list（[{name, type, desc}]）")


def _build_meta(
    fn: Callable,
    *,
    name: str | None = None,
    description: str | None = None,
    category: str = "",
    returns: Any = None,
    params: dict[str, str] | None = None,
    timeout_seconds: float = 120,
    max_concurrency: int = 1,
    examples: list | None = None,
    http: dict | None = None,
    mode: str = "sync",
    cancellable: bool = False,
    queue_enabled: bool = True,
) -> dict:
    skill_id = fn.__name__
    summary, doc_params, _return_doc = _parse_docstring(fn)
    desc = (description or summary).strip()

    # 参数说明优先级：装饰器 params= 覆盖 docstring
    parameter_descriptions = {**doc_params, **(params or {})}
    if mode not in ("sync", "async"):
        raise ValueError("mode 只能是 'sync' 或 'async'")

    meta = {
        "id": skill_id,
        "name": name or skill_id,
        "description": desc,
        "category": category,
        "version": "1.0.0",
        "enabled": True,
        "parameters": [
            p
            for p in _build_parameters(fn, parameter_descriptions)
            # response 是平台注入的保留参数，不作为 Agent 可填参数暴露
            if not (http is not None and p.get("name") == "response")
        ],
        "returns": _build_returns(returns),
        "execution": {
            "mode": mode,
            "timeout_seconds": timeout_seconds,
            "max_concurrency": max_concurrency,
            "queue_enabled": queue_enabled,
        },
        # 作者是否实现了 ctx.check_cancelled() 检查点
        "cancellable": bool(cancellable),
        "examples": examples or [],
    }

    if http is not None:
        if not isinstance(http, dict):
            raise TypeError("http 需要是 dict")
        meta["http"] = dict(http)
    return meta


# ───────────────────────── 公开装饰器 ─────────────────────────


def skill(
    fn: Callable | None = None,
    *,
    name: str | None = None,
    description: str | None = None,
    category: str = "",
    returns: Any = None,
    params: dict[str, str] | None = None,
    timeout_seconds: float = 120,
    max_concurrency: int = 1,
    examples: list | None = None,
    http: dict | None = None,
    mode: str = "sync",
    cancellable: bool = False,
    queue_enabled: bool = True,
):
    """把一个函数声明成 Skill（函数名 = Skill ID，返回值必须是 dict）。

    mode="async"   调用立即返回 task_id，后台执行（仅 embedded / local_script 生效）
    cancellable    声明已实现 ctx.check_cancelled() 检查点，平台可做协作取消
    queue_enabled  adapter 队列满时排队（True）还是直接拒绝（False）
    """

    def decorate(target: Callable) -> Callable:
        setattr(
            target,
            SKILL_ATTR,
            _build_meta(
                target,
                name=name,
                description=description,
                category=category,
                returns=returns,
                params=params,
                timeout_seconds=timeout_seconds,
                max_concurrency=max_concurrency,
                examples=examples,
                http=http,
                mode=mode,
                cancellable=cancellable,
                queue_enabled=queue_enabled,
            ),
        )
        return target

    if fn is not None and callable(fn):
        return decorate(fn)
    return decorate


def _callback_decorator(kind: str):
    def register(skill_id: str):
        """把函数注册成某个 skill 的生命周期回调（同一个 skill 可挂多个，按定义顺序串行）。"""

        def decorate(target: Callable) -> Callable:
            existing = getattr(target, CALLBACK_ATTR, None) or []
            setattr(target, CALLBACK_ATTR, [*existing, (str(skill_id), kind)])
            return target

        return decorate

    return register


# 执行完成、被取消、执行失败；都接收 ctx 参数
on_complete = _callback_decorator("on_complete")
on_cancel = _callback_decorator("on_cancel")
on_error = _callback_decorator("on_error")


def health(fn: Callable) -> Callable:
    """自定义健康检查：返回 bool 或 dict；不写则默认进程存活即健康。"""
    setattr(fn, HEALTH_ATTR, True)
    return fn


def startup(fn: Callable) -> Callable:
    """进程启动后执行一次（加载模型、建连接）。抛异常会让 adapter 进入 error。"""
    setattr(fn, STARTUP_ATTR, True)
    return fn


def shutdown(fn: Callable) -> Callable:
    """进程退出前执行一次（释放资源）。"""
    setattr(fn, SHUTDOWN_ATTR, True)
    return fn


def profile(fn: Callable | None = None, **metadata: Any):
    """记录 Adapter 的基本信息，供平台在“未绑定环境”时也能展示。

    只放 UI 需要的信息（name/description/version/runtime/python），
    依赖与解释器路径属于 Environment，不写在这里。
    """

    def decorate(target: Callable) -> Callable:
        setattr(target, PROFILE_ATTR, dict(metadata))
        return target

    if fn is not None and callable(fn) and not metadata:
        return decorate(fn)
    return decorate


# ───────────────────────── 收集与适配 ─────────────────────────


def collect(module: Any) -> dict:
    skills: list[dict] = []
    fns: dict[str, Callable] = {}
    hooks: dict[str, Callable] = {}
    profile_meta: dict = {}
    # skill_id -> {on_complete: [fn, ...], on_cancel: [...], on_error: [...]}
    callbacks: dict[str, dict[str, list[Callable]]] = {}

    for value in vars(module).values():
        if not callable(value):
            continue

        prof = getattr(value, PROFILE_ATTR, None)
        if isinstance(prof, dict) and not profile_meta:
            profile_meta = dict(prof)

        # 生命周期回调：同一函数可以注册多个 skill / 多种 kind
        for skill_id, kind in getattr(value, CALLBACK_ATTR, []) or []:
            bucket = callbacks.setdefault(skill_id, {})
            bucket.setdefault(kind, []).append(value)

        meta = getattr(value, SKILL_ATTR, None)
        if isinstance(meta, dict):
            skill_id = meta["id"]
            if skill_id in fns:
                raise ValueError(f"Skill id 重复：{skill_id}（函数名不能同名）")
            skills.append(meta)
            fns[skill_id] = value
            continue

        for attr, hook in (
            (HEALTH_ATTR, "health"),
            (STARTUP_ATTR, "startup"),
            (SHUTDOWN_ATTR, "shutdown"),
        ):
            if getattr(value, attr, False):
                if hook in hooks:
                    raise ValueError(f"@{hook} 只能标记一个函数")
                hooks[hook] = value

    return {"skills": skills, "fns": fns, "profile": profile_meta, "callbacks": callbacks, **hooks}


async def _call(fn: Callable, *args: Any, **kwargs: Any) -> Any:
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


class FunctionAdapter(BaseAdapter):
    """把收集到的函数包装成 BaseAdapter。"""

    def __init__(self, manifest: dict, registry: dict) -> None:
        super().__init__(manifest)
        self._registry = registry
        self._skills: list[dict] = registry["skills"]
        self._fns: dict[str, Callable] = registry["fns"]

    async def initialize(self, config: dict) -> None:
        hook = self._registry.get("startup")
        if hook is not None:
            args = () if not _takes_args(hook) else (config,)
            try:
                await _call(hook, *args)
            except Exception as exc:  # noqa: BLE001
                self.mark_runtime_error(f"@startup 失败：{exc}")
                raise
        self.mark_runtime_ready(f"skills={len(self._skills)}")

    async def list_skills(self) -> list[dict]:
        # http 是 adapter 内部实现细节，不对外暴露
        return [{k: v for k, v in s.items() if k != "http"} for s in self._skills]

    async def execute(self, skill_id: str, params: dict, request_id: str, ctx: Any = None) -> dict:
        fn = self._fns.get(skill_id)
        if fn is None:
            raise SkillError(Codes.SKILL_NOT_FOUND, f"未知 Skill：{skill_id}")

        meta = next((s for s in self._skills if s["id"] == skill_id), {})
        allowed = {p["name"] for p in meta.get("parameters") or []}
        kwargs = {k: v for k, v in params.items() if k in allowed}
        # ctx 是 SDK 注入的保留参数，不算 Agent 可见参数
        if ctx is not None and _accepts(fn, "ctx"):
            kwargs["ctx"] = ctx

        http_spec = meta.get("http")
        if http_spec:
            from .http_client import has_response_param, map_result, perform_http

            response = await asyncio.to_thread(perform_http, http_spec, kwargs)
            if has_response_param(fn):
                # 代码优先：函数拿到原始响应，返回什么就是什么
                result = await _call(fn, **kwargs, response=response)
            else:
                result = map_result(http_spec, response)
            if not isinstance(result, dict):
                raise SkillError(
                    Codes.EXECUTION_FAILED,
                    f"@skill 函数必须返回 dict，实际返回 {type(result).__name__}",
                )
            return result

        result = await _call(fn, **kwargs)
        if not isinstance(result, dict):
            raise SkillError(
                Codes.EXECUTION_FAILED,
                f"@skill 函数必须返回 dict，实际返回 {type(result).__name__}",
            )
        return result

    async def call_hook(self, skill_id: str, kind: str, ctx: Any) -> None:
        """执行某个 skill 注册的生命周期回调（按定义顺序，串行）。

        任一回调抛异常即终止后续回调（快速失败），由调用方记录日志。
        """
        bucket = (self._registry.get("callbacks") or {}).get(skill_id) or {}
        for hook in bucket.get(kind, []):
            if _accepts(hook, "ctx"):
                await _call(hook, ctx=ctx)
            else:
                await _call(hook)

    async def health_check(self) -> dict:
        fn = self._registry.get("health")
        if fn is None:
            return {"ok": True}
        result = await _call(fn)
        if isinstance(result, bool):
            return {"ok": result}
        if isinstance(result, dict):
            return result
        return {"ok": True, "detail": str(result)}

    async def shutdown(self) -> None:
        fn = self._registry.get("shutdown")
        if fn is not None:
            await _call(fn)


    def list_callbacks(self, skill_id: str) -> list[str]:
        bucket = (self._registry.get("callbacks") or {}).get(skill_id) or {}
        # 按固定顺序返回，界面展示稳定
        order = ("on_complete", "on_error", "on_cancel")
        return [kind for kind in order if bucket.get(kind)]


def _takes_args(fn: Callable) -> bool:
    try:
        params = [
            p
            for p in inspect.signature(fn).parameters.values()
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        ]
    except (TypeError, ValueError):
        return False
    return len(params) >= 1


def _accepts(fn: Callable, name: str) -> bool:
    """函数签名里是否声明了某个保留参数（ctx / response）。"""
    try:
        return name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False