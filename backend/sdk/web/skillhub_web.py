"""skillhub_web.py —— SkillHub Web 接入 SDK（单文件、零依赖）。

把已有 Web 项目的部分接口暴露给 SkillHub：

    from flask import Flask
    from skillhub_web import SkillHub

    app = Flask(__name__)
    hub = SkillHub(app, api_key="sk-xxx", prefix="/skillhub")

    @hub.skill(
        id="ocr",
        name="图片文字识别",
        description="识别图片中的文字",
        params=[{"name": "image_path", "type": "image", "required": True,
                 "description": "待识别图片的绝对路径"}],
        returns=[{"name": "text", "type": "string", "description": "整图文本"}],
    )
    def ocr(image_path: str, lang: str = "ch"):
        return {"text": "..."}

SDK 会自动在你的 app 上注册三个接口：

    GET  {prefix}/skills   列出所有声明的 skill（平台刷新时拉取）
    GET  {prefix}/health   健康检查
    POST {prefix}/invoke   统一调用入口

支持 Flask 与 FastAPI；handler 可以是同步函数或 async 函数。
"""
from __future__ import annotations

import asyncio
import base64
import inspect
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

__all__ = ["SkillHub", "SkillHubError", "SDK_VERSION"]

SDK_VERSION = "0.1.0"
SCHEMA_VERSION = 1
KEY_HEADER = "X-SkillHub-Key"

CODES = {
    "INVALID_INPUT": "INVALID_INPUT",
    "SKILL_NOT_FOUND": "SKILL_NOT_FOUND",
    "EXECUTION_FAILED": "EXECUTION_FAILED",
    "UNAUTHORIZED": "UNAUTHORIZED",
    "SKILL_DISABLED": "SKILL_DISABLED",
}


class SkillHubError(Exception):
    """handler 里抛出它会转成标准错误响应。"""

    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}


class _Skill:
    """一个被暴露的 skill 定义 + handler。"""

    def __init__(
        self,
        skill_id: str,
        name: str,
        description: str,
        params: list[dict],
        returns: list[dict],
        handler: Callable,
    ) -> None:
        self.id = skill_id
        self.name = name
        self.description = description
        self.params = params
        self.returns = returns
        self.handler = handler

    def meta(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "params": [
                {
                    "name": p.get("name"),
                    "type": p.get("type", "string"),
                    "required": bool(p.get("required", False)),
                    "default": p.get("default"),
                    "description": p.get("description", ""),
                }
                for p in self.params
            ],
            "returns": [
                {
                    "name": r.get("name"),
                    "type": r.get("type", "string"),
                    "description": r.get("description", ""),
                }
                for r in self.returns
            ],
        }


class SkillHub:
    """注册到 Flask / FastAPI 的 SkillHub 接入层。"""

    def __init__(
        self,
        app: Any,
        api_key: str | None = None,
        prefix: str = "/skillhub",
        service: str | None = None,
        workspace_dir: str | Path | None = None,
    ) -> None:
        self.app = app
        self.api_key = api_key or ""
        self.prefix = "/" + prefix.strip("/")
        self.service = service or "skillhub-web-adapter"
        self.workspace = Path(workspace_dir) if workspace_dir else None
        self._skills: dict[str, _Skill] = {}
        self._framework = self._detect_framework(app)
        self._register()

    # ───────────────────── 注册 ─────────────────────

    @staticmethod
    def _detect_framework(app: Any) -> str:
        if hasattr(app, "add_url_rule"):
            return "flask"
        if hasattr(app, "add_api_route"):
            return "fastapi"
        raise RuntimeError(
            "无法识别 Web 框架：SkillHub 目前只支持 Flask（add_url_rule）与 FastAPI（add_api_route）"
        )

    def _register(self) -> None:
        if self._framework == "flask":
            self._register_flask()
        else:
            self._register_fastapi()

    def _register_flask(self) -> None:
        from flask import jsonify, request

        hub = self

        def skills_view():
            if not hub._authorized(request.headers.get(KEY_HEADER)):
                return jsonify(_unauthorized()), 401
            return jsonify(hub.skills_payload())

        def health_view():
            if not hub._authorized(request.headers.get(KEY_HEADER)):
                return jsonify(_unauthorized()), 401
            return jsonify(hub.health_payload())

        def invoke_view():
            if not hub._authorized(request.headers.get(KEY_HEADER)):
                return jsonify(_unauthorized()), 401
            body = request.get_json(silent=True) or {}
            status, payload = hub.invoke_sync(body)
            return jsonify(payload), status

        self.app.add_url_rule(
            f"{self.prefix}/skills", "skillhub_skills", skills_view, methods=["GET"]
        )
        self.app.add_url_rule(
            f"{self.prefix}/health", "skillhub_health", health_view, methods=["GET"]
        )
        self.app.add_url_rule(
            f"{self.prefix}/invoke", "skillhub_invoke", invoke_view, methods=["POST"]
        )

    def _register_fastapi(self) -> None:
        from fastapi import Request
        from fastapi.responses import JSONResponse

        hub = self

        async def skills_view(request: Request):
            if not hub._authorized(request.headers.get(KEY_HEADER)):
                return JSONResponse(_unauthorized(), status_code=401)
            return JSONResponse(hub.skills_payload())

        async def health_view(request: Request):
            if not hub._authorized(request.headers.get(KEY_HEADER)):
                return JSONResponse(_unauthorized(), status_code=401)
            return JSONResponse(hub.health_payload())

        async def invoke_view(request: Request):
            if not hub._authorized(request.headers.get(KEY_HEADER)):
                return JSONResponse(_unauthorized(), status_code=401)
            body = await request.json()
            status, payload = await hub.invoke_async(body)
            return JSONResponse(payload, status_code=status)

        self.app.add_api_route(f"{self.prefix}/skills", skills_view, methods=["GET"])
        self.app.add_api_route(f"{self.prefix}/health", health_view, methods=["GET"])
        self.app.add_api_route(f"{self.prefix}/invoke", invoke_view, methods=["POST"])

    # ───────────────────── 声明 skill ─────────────────────

    def skill(
        self,
        *,
        id: str,
        name: str,
        description: str = "",
        params: list[dict] | None = None,
        returns: list[dict] | None = None,
    ):
        """装饰器：把一个普通函数暴露成 Skill。"""

        def decorator(fn: Callable) -> Callable:
            skill_id = str(id or fn.__name__)
            if not re.match(r"^[A-Za-z0-9._-]+$", skill_id):
                raise ValueError(f"skill id 不合法：{skill_id}")
            self._skills[skill_id] = _Skill(
                skill_id=skill_id,
                name=name or fn.__name__,
                description=description,
                params=list(params or []),
                returns=list(returns or []),
                handler=fn,
            )
            return fn

        return decorator

    # ───────────────────── 协议 ─────────────────────

    def skills_payload(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "sdk_version": SDK_VERSION,
            "service": self.service,
            "skills": [s.meta() for s in self._skills.values()],
        }

    def health_payload(self) -> dict:
        return {
            "ok": True,
            "status": "healthy",
            "service": self.service,
            "sdk_version": SDK_VERSION,
            "skills": len(self._skills),
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }

    def _authorized(self, key: str | None) -> bool:
        if not self.api_key:
            return True  # 未设置密钥：本地开发模式
        return (key or "") == self.api_key

    def _validate(self, skill: _Skill, params: dict) -> dict:
        out: dict[str, Any] = {}
        missing: list[dict] = []
        for p in skill.params:
            name = p.get("name")
            if not name:
                continue
            value = params.get(name)
            if value is None or value == "":
                if p.get("required"):
                    missing.append(
                        {
                            "name": name,
                            "type": p.get("type", "string"),
                            "description": p.get("description", ""),
                        }
                    )
                elif p.get("default") is not None:
                    out[name] = p["default"]
                continue
            out[name] = value
        # 按 handler 真实签名再补一次：@hub.skill 里没声明但函数必需的参数
        try:
            signature = inspect.signature(skill.handler)
        except (TypeError, ValueError):
            signature = None
        if signature is not None:
            known = {m["name"] for m in missing} | set(out)
            for name, item in signature.parameters.items():
                if item.kind not in (
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                ):
                    continue
                if item.default is not inspect.Parameter.empty:
                    continue
                if name in known:
                    continue
                missing.append({"name": name, "type": "string", "description": ""})

        if missing:
            raise SkillHubError(
                CODES["INVALID_INPUT"],
                "缺少必填参数：" + "、".join(m["name"] for m in missing),
                {"missing": missing},
            )
        return out

    def _prepare_files(self, request_id: str, attachments: list) -> dict[str, str]:
        """把 base64 附件落到 workspace/input/<request_id>/，返回参数名 → 路径。"""
        if not attachments:
            return {}
        if self.workspace is None:
            raise SkillHubError(
                CODES["INVALID_INPUT"],
                "收到了附件，但 SkillHub 初始化时没有配置 workspace_dir",
            )
        target = self.workspace / "input" / _safe(request_id)
        target.mkdir(parents=True, exist_ok=True)
        paths: dict[str, str] = {}
        for item in attachments:
            if not isinstance(item, dict):
                continue
            param = str(item.get("param") or "image_path")
            filename = os.path.basename(str(item.get("filename") or "upload.bin"))
            raw = item.get("data_base64") or ""
            if not raw:
                continue
            path = target / filename
            path.write_bytes(base64.b64decode(raw))
            paths[param] = str(path)
        return paths

    def _prepare(self, body: dict) -> tuple[_Skill, dict, str]:
        skill_id = str(body.get("skill_id") or "")
        request_id = str(body.get("request_id") or f"req_{int(time.time() * 1000)}")
        skill = self._skills.get(skill_id)
        if skill is None:
            raise SkillHubError(CODES["SKILL_NOT_FOUND"], f"未知 Skill：{skill_id}")
        params = dict(body.get("params") or {})
        params.update(self._prepare_files(request_id, body.get("attachments") or []))
        return skill, self._validate(skill, params), request_id

    def invoke_sync(self, body: dict) -> tuple[int, dict]:
        try:
            skill, params, request_id = self._prepare(body)
            result = skill.handler(**params)
            if inspect.isawaitable(result):
                result = asyncio.run(result)
            return 200, {"ok": True, "request_id": request_id, "data": result}
        except SkillHubError as exc:
            return 400, {"ok": False, "error": exc.to_dict()}
        except TypeError as exc:
            return 400, _error(CODES["INVALID_INPUT"], f"参数不匹配：{exc}")
        except Exception as exc:  # noqa: BLE001
            return 500, _error(CODES["EXECUTION_FAILED"], str(exc))

    async def invoke_async(self, body: dict) -> tuple[int, dict]:
        try:
            skill, params, request_id = self._prepare(body)
            result = skill.handler(**params)
            if inspect.isawaitable(result):
                result = await result
            return 200, {"ok": True, "request_id": request_id, "data": result}
        except SkillHubError as exc:
            return 400, {"ok": False, "error": exc.to_dict()}
        except TypeError as exc:
            return 400, _error(CODES["INVALID_INPUT"], f"参数不匹配：{exc}")
        except Exception as exc:  # noqa: BLE001
            return 500, _error(CODES["EXECUTION_FAILED"], str(exc))


def _error(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message, "details": None}}


def _unauthorized() -> dict:
    return _error(CODES["UNAUTHORIZED"], "X-SkillHub-Key 无效")


def _safe(value: str) -> str:
    """request_id 只留安全字符，防目录穿越。"""
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(value)) or "default"