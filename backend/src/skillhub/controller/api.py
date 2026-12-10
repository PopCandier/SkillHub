"""Controller 的 HTTP 接口 + 一个极简的 Adapter Lab 页面（免构建）。

只用标准库 http.server：本地单用户工具，不引入 web 框架。
前端（Vite）通过 /api/backend 代理访问这里；也可以直接打开 http://127.0.0.1:8300/。
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .manager import Manager, ManagerError
from .skillmd import build_skill_md
from .agent_sync import AgentSync
from .workspace import WorkspaceManager

ADAPTER_RE = re.compile(r"^/api/backend/adapters/([A-Za-z0-9._-]+)(?:/([a-z-]+))?$")
SKILL_RE = re.compile(r"^/api/backend/skills/([A-Za-z0-9._-]+)/(invoke|composite)$")
# 给 Agent 用的稳定接口：不需要知道 adapter_id，也不需要自己拷文件
AGENT_SKILL_RE = re.compile(r"^/api/agent/v1/skills/([A-Za-z0-9._-]+)(?:/(invoke|meta))?$")


class App:
    def __init__(self, manager: Manager, web_dir: Path, lab: bool = False, port: int = 8300) -> None:
        self.manager = manager
        self.web_dir = web_dir
        self.lab = lab
        self.port = port
        self.started_at = time.time()
        self.agent_sync = AgentSync(manager, controller_port=port)

    # ───────────────── 路由 ─────────────────

    def handle(self, method: str, path: str, body: bytes) -> tuple[int, Any]:
        parsed = urlsplit(path)
        path = parsed.path
        query = parsed.query

        if method == "GET" and path in ("/", "/index.html", "/health", "/healthz", "/api/health"):
            if not self.lab:
                return 200, self._health()
            return self._static()

        if method == "GET" and path in (
            "/api/backend/system",
            "/api/agent/v1/system",
        ):
            return 200, self._system_info()

        if method == "GET" and path in (
            "/api/backend/tasks/running",
            "/api/agent/v1/tasks/running",
        ):
            running = self.manager.running_tasks()
            return 200, {"ok": True, "count": len(running), "tasks": running}

        if method == "GET" and path in ("/api/backend/health", "/api/agent/v1/health"):
            return 200, self._health()
        if method == "GET" and path == "/api/backend/adapters":
            return 200, {"ok": True, "adapters": self.manager.adapters()}

        match = ADAPTER_RE.match(path)
        if match:
            adapter_id, action = match.group(1), match.group(2)
            return self._adapter_route(method, adapter_id, action, body)

        match = SKILL_RE.match(path)
        if match and method == "POST":
            skill_id, action = match.group(1), match.group(2)
            if action == "composite":
                return self._composite(skill_id, body)
            return self._invoke(skill_id, body)

        if method == "GET" and path == "/api/agent/v1/skills":
            return 200, {
                "ok": True,
                "controller": f"http://127.0.0.1:{self.port}",
                "skills": self.agent_sync._get_enabled_skills(),
            }

        match = AGENT_SKILL_RE.match(path)
        if match:
            skill_id, action = match.group(1), match.group(2)
            if method == "GET" and action in (None, "meta"):
                return self._agent_skill_meta(skill_id)
            if method == "POST" and action == "invoke":
                return self._agent_invoke(skill_id, body)

        if method == "GET" and path == "/api/backend/tasks":
            limit = 50
            if query:
                try:
                    limit = int(parse_qs(query).get("limit", ["50"])[0])
                except ValueError:
                    limit = 50
            return 200, {"ok": True, "tasks": self.manager.recent_tasks(limit)}

        # Agent 同步 API
        if method == "GET" and path == "/api/backend/agents":
            return 200, {"ok": True, "agents": self.agent_sync.list_agents()}

        if method == "GET" and path == "/api/backend/agents/installed":
            return 200, {"ok": True, "installed": self.agent_sync.list_installed()}

        if method == "POST" and path == "/api/backend/agents/sync":
            try:
                body = self._json_body(body)
            except (ValueError, UnicodeDecodeError):
                return 400, {"ok": False, "error": "请求体不是合法 JSON"}
            agent_id = str(body.get("agentId") or "")
            if not agent_id:
                return 400, {"ok": False, "error": "缺少 agentId"}
            return 200, {"ok": True, **self.agent_sync.sync(agent_id)}

        if method == "POST" and path == "/api/backend/agents/unsync":
            try:
                body = self._json_body(body)
            except (ValueError, UnicodeDecodeError):
                return 400, {"ok": False, "error": "请求体不是合法 JSON"}
            agent_id = str(body.get("agentId") or "")
            if not agent_id:
                return 400, {"ok": False, "error": "缺少 agentId"}
            return 200, {"ok": True, **self.agent_sync.unsync(agent_id)}

        if method == "POST" and path == "/api/backend/agents/custom":
            try:
                body = self._json_body(body)
            except (ValueError, UnicodeDecodeError):
                return 400, {"ok": False, "error": "请求体不是合法 JSON"}
            agent_id = str(body.get("id") or "")
            name = str(body.get("name") or agent_id)
            skill_dirs = body.get("skillDirs") or [{}]
            fmt = body.get("format", "flat-md")
            integration = body.get("integration", "file")
            if not agent_id:
                return 400, {"ok": False, "error": "缺少 id"}
            # 写入 config/agents/<id>.json
            agents_dir = self.manager.root / "config" / "agents"
            agents_dir.mkdir(parents=True, exist_ok=True)
            (agents_dir / f"{agent_id}.json").write_text(
                json.dumps({
                    "id": agent_id, "name": name,
                    "skillDirs": skill_dirs, "format": fmt,
                    "integration": integration,
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return 200, {"ok": True, "agentId": agent_id}

        # Web 接入 SDK 下载
        if method == "GET" and path in ("/api/backend/sdk/web", "/api/backend/sdk/web.zip"):
            return self._sdk_web_zip()

        if method == "GET" and path == "/api/backend/sdk/web/file":
            return self._sdk_web_file()

        return 404, {"ok": False, "error": f"unknown route: {method} {path}"}

    def _sdk_web_dir(self) -> Path:
        return self.manager.src_dir.parent / "sdk" / "web"

    def _sdk_web_file(self) -> tuple[int, Any]:
        """返回单文件 SDK（方便前端直接展示 / 复制）。"""
        path = self._sdk_web_dir() / "skillhub_web.py"
        if not path.is_file():
            return 404, {"ok": False, "error": "SDK 文件缺失：backend/sdk/web/skillhub_web.py"}
        return 200, {"ok": True, "filename": "skillhub_web.py",
                     "content": path.read_text("utf-8")}

    def _sdk_web_zip(self) -> tuple[int, Any]:
        """把整个 SDK 目录打成 zip 下载（含 README 与示例）。"""
        import io
        import zipfile

        root = self._sdk_web_dir()
        if not root.is_dir():
            return 404, {"ok": False, "error": "SDK 目录缺失：backend/sdk/web"}

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(root.rglob("*")):
                if not path.is_file():
                    continue
                if "__pycache__" in path.parts:
                    continue
                arcname = f"skillhub-web-sdk/{path.relative_to(root).as_posix()}"
                zf.write(path, arcname)
        return 200, _File(buf.getvalue(), "skillhub-web-sdk.zip", "application/zip")

    def _agent_skill_meta(self, skill_id: str) -> tuple[int, Any]:
        skill = next(
            (s for s in self.agent_sync._get_enabled_skills() if s["id"] == skill_id),
            None,
        )
        if not skill:
            return 404, {"ok": False, "error": f"没有启用的 Skill：{skill_id}"}
        md = self.agent_sync._build_skill_md(skill)
        return 200, {"ok": True, "skill": skill, "markdown": md}

    def _load_composite(self, skill_id: str) -> dict | None:
        """读取组合 skill 配置（config/skills/<key>.json）。"""
        path = self.manager.config_dir / "skills" / f"{skill_id}.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text("utf-8"))
        except (ValueError, OSError):
            return None
        return data if isinstance(data, dict) and data.get("type") == "composite" else None

    def _agent_invoke(self, skill_id: str, body: bytes) -> tuple[int, Any]:
        """Agent 调用入口：按 skill key 自动找 adapter，支持 base64 附件。"""
        try:
            payload = self._json_body(body)
        except ValueError:
            return 400, {"ok": False, "error": "请求体不是合法 JSON"}

        adapter_id = self.manager.adapter_for_skill(skill_id)

        request_id = str(payload.get("request_id") or f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}")
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            return 400, {"ok": False, "error": "params 必须是对象"}

        # 组合 skill（config/skills/*.json）：平台按 steps 编排执行
        composite = self._load_composite(skill_id)
        if composite is not None:
            if not composite.get("enabled", True):
                return 409, {"ok": False, "error": f"组合 Skill 未启用：{skill_id}"}
            # 附件：组合 skill 没有 adapter_id，从第一个 step 的 skill 找 adapter
            attachments = payload.get("attachments") or []
            if attachments:
                try:
                    # 用第一个 step 的 skill 解析 adapter_id 来落盘附件
                    first_step = (composite.get("steps") or [{}])[0]
                    raw_skill = str(first_step.get("skillId") or "")
                    step_adapter = raw_skill.split("__", 1)[0] if "__" in raw_skill else ""
                    if not step_adapter:
                        step_adapter = self.manager.adapter_for_skill(
                            raw_skill.split("__", 1)[1] if "__" in raw_skill else raw_skill
                        )
                    params.update(self._materialize_attachments(step_adapter, request_id, attachments))
                except Exception as exc:  # noqa: BLE001
                    return 400, {"ok": False, "error": f"附件写入失败：{exc}"}
            try:
                result = self.manager.invoke_composite(composite, params)
            except ManagerError as exc:
                return 400, {"ok": False, "error": str(exc)}
            envelope = result.get("envelope") or {}
            return 200, {
                "ok": bool(envelope.get("success")),
                "request_id": envelope.get("request_id") or request_id,
                "data": envelope.get("data"),
                "error": envelope.get("error"),
            }

        if not adapter_id:
            return 404, {"ok": False, "error": f"没有启用的 Skill：{skill_id}"}

        # 注入 request_id：skill 可用它定位工作区读写文件
        params.setdefault("request_id", request_id)

        # 附件：写成请求工作区里的文件，再把路径填进对应参数
        attachments = payload.get("attachments") or []
        if attachments:
            try:
                params.update(self._materialize_attachments(adapter_id, request_id, attachments))
            except Exception as exc:  # noqa: BLE001
                return 400, {"ok": False, "error": f"附件写入失败：{exc}"}

        try:
            result = self.manager.invoke(adapter_id, skill_id, params, source="agent")
        except ManagerError as exc:
            return 400, {"ok": False, "error": str(exc)}
        envelope = result.get("envelope") or {}
        # 给 Agent 的响应保持简短：直接给 data / error
        return 200, {
            "ok": bool(envelope.get("success")),
            "request_id": envelope.get("request_id") or request_id,
            "data": envelope.get("data"),
            "error": envelope.get("error"),
        }

    def _materialize_attachments(
        self, adapter_id: str, request_id: str, attachments: list
    ) -> dict[str, str]:
        ws = self.manager.get(adapter_id).workspace
        ws.ensure()
        target = ws.input_path(request_id)
        target.mkdir(parents=True, exist_ok=True)

        paths: dict[str, str] = {}
        for item in attachments:
            if not isinstance(item, dict):
                continue
            param = str(item.get("param") or "image_path")
            filename = Path(str(item.get("filename") or "upload.bin")).name
            raw = item.get("data_base64") or ""
            if not raw:
                continue
            (target / filename).write_bytes(base64.b64decode(raw))
            paths[param] = str(target / filename)
        return paths

    def _json_body(self, body: bytes) -> dict:
        """解析 JSON 请求体，容忍 UTF-8 BOM（PowerShell 常见）。"""
        if not body:
            return {}
        data = json.loads(body.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("body must be an object")
        return data

    def _system_info(self) -> dict:
        """机器信息 + 资源占用 + 运行中任务。"""
        from .system_info import collect

        return collect(
            self.manager.root,
            pid=os.getpid(),
            uptime_seconds=int(time.time() - self.started_at),
            version="0.1.0",
            tasks=self.manager.task_summary(),
        )

    def _health(self) -> dict:
        sample = None
        for rel in (".workbuddy/shots/login.png", ".workbuddy/shots/dashboard.png"):
            candidate = self.manager.root / rel
            if candidate.is_file():
                sample = str(candidate)
                break
        adapters = self.manager.adapters()
        running = sum(1 for a in adapters if a.get("status") == "ready")
        now = time.time()
        return {
            "ok": True,
            "status": "healthy",
            "service": "skillhub-controller",
            "version": "0.1.0",
            "time": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "uptime_s": int(now - self.started_at),
            "pid": os.getpid(),
            "root": str(self.manager.root),
            "pluginDir": str(self.manager.plugin_dir),
            "srcDir": str(self.manager.src_dir),
            "counts": {"adapters": len(adapters), "running": running},
            "sampleImage": sample,
        }

    def _adapter_route(
        self, method: str, adapter_id: str, action: str | None, body: bytes
    ) -> tuple[int, Any]:
        if method == "GET" and action is None:
            return 200, {"ok": True, "adapter": self.manager.get(adapter_id).snapshot()}

        if method == "GET" and action == "skills":
            skills = self.manager.skills(adapter_id)
            return 200, {"ok": True, "adapterId": adapter_id, "skills": skills}

        if method == "GET" and action == "skill-md":
            skills = self.manager.skills(adapter_id)
            adapter = self.manager.get(adapter_id).snapshot()
            env_id = adapter.get("environmentId") or ""
            environment = self.manager.environment(env_id) if env_id else None
            markdown = "\n\n---\n\n".join(
                build_skill_md(skill, adapter, environment) for skill in skills
            )
            return 200, {
                "ok": True,
                "adapterId": adapter_id,
                "count": len(skills),
                "markdown": markdown,
            }

        if method == "GET" and action == "health":
            proc = self.manager.get(adapter_id)
            result = proc.health()
            return 200, {
                "ok": bool(result.get("ok")),
                "adapterId": adapter_id,
                "online": bool(result.get("ok")),
                "health": result,
                "adapter": proc.snapshot(),
            }

        if method == "POST" and action == "start":
            return 200, {"ok": True, "adapter": self.manager.start(adapter_id)}

        if method == "POST" and action == "stop":
            return 200, {"ok": True, "adapter": self.manager.stop(adapter_id)}

        if method == "POST" and action == "refresh":
            result = self.manager.refresh(adapter_id)
            # adapter 刷新后自动同步到所有 agent
            sync_errors = []
            for agent in self.agent_sync.list_agents():
                try:
                    self.agent_sync.sync(agent["id"])
                except Exception as exc:
                    sync_errors.append(f"{agent['id']}: {exc}")
            result["agentSync"] = "ok" if not sync_errors else "; ".join(sync_errors)
            return 200, {"ok": True, **result}

        if method == "GET" and action == "logs":
            return 200, {"ok": True, "logs": self.manager.logs(adapter_id)}

        return 404, {"ok": False, "error": f"unknown adapter action: {method} {action}"}

    def _composite(self, skill_id: str, body: bytes) -> tuple[int, Any]:
        skill_path = self.manager.config_dir / "skills" / f"{skill_id}.json"
        try:
            skill = json.loads(skill_path.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            skill = None
        if not isinstance(skill, dict):
            return 404, {"ok": False, "error": f"组合 Skill 不存在：{skill_id}"}

        try:
            payload = self._json_body(body)
        except (ValueError, UnicodeDecodeError):
            return 400, {"ok": False, "error": "请求体不是合法 JSON"}
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            return 400, {"ok": False, "error": "params 必须是对象"}
        if isinstance(payload.get("skillMap"), dict):
            params["__skill_map__"] = payload["skillMap"]

        return 200, {"ok": True, **self.manager.invoke_composite(skill, params)}

    def _invoke(self, skill_id: str, body: bytes) -> tuple[int, Any]:
        try:
            payload = self._json_body(body)
        except (ValueError, UnicodeDecodeError):
            return 400, {"ok": False, "error": "请求体不是合法 JSON"}

        adapter_id = str(payload.get("adapter_id") or payload.get("adapterId") or "").strip()
        params = payload.get("params") or {}
        if not adapter_id:
            return 400, {"ok": False, "error": "缺少 adapter_id"}
        if not isinstance(params, dict):
            return 400, {"ok": False, "error": "params 必须是对象"}

        return 200, {"ok": True, **self.manager.invoke(adapter_id, skill_id, params)}

    def _static(self) -> tuple[int, Any]:
        index = self.web_dir / "index.html"
        if not index.is_file():
            return 200, {"ok": True, "service": "skillhub-controller"}
        return 200, _HTML(index.read_text("utf-8"))


class _HTML(str):
    """标记返回 HTML 而不是 JSON。"""


class _File:
    """标记返回二进制文件（下载）。"""

    def __init__(self, data: bytes, filename: str, ctype: str = "application/octet-stream") -> None:
        self.data = data
        self.filename = filename
        self.ctype = ctype


class _Handler(BaseHTTPRequestHandler):
    server_version = "SkillHubController/0.1"
    protocol_version = "HTTP/1.1"

    # 关掉默认的 stderr 访问日志（太吵，adapter 日志才是重点）
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        return

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(204, None)

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def handle_one_request(self) -> None:
        # 客户端（curl / agent 沙箱）中途断开时不要打印整段 traceback
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.close_connection = True

    def _dispatch(self, method: str) -> None:
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length) if length else b""

        app: App = self.server.app  # type: ignore[attr-defined]
        try:
            status, payload = app.handle(method, self.path, body)
        except ManagerError as exc:
            status, payload = 400, {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            status, payload = 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        self._send(status, payload)

    def _send(self, status: int, payload: Any) -> None:
        extra_headers: list[tuple[str, str]] = []
        if payload is None:
            body = b""
            ctype = "text/plain; charset=utf-8"
        elif isinstance(payload, _HTML):
            body = str(payload).encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif isinstance(payload, _File):
            body = payload.data
            ctype = payload.ctype
            extra_headers.append(
                ("Content-Disposition", f'attachment; filename="{payload.filename}"')
            )
        else:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"

        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers", "Content-Type, X-SkillHub-Key"
        )
        self.send_header("Access-Control-Expose-Headers", "Content-Disposition")
        for key, value in extra_headers:
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(app: App, host: str = "127.0.0.1", port: int = 8300) -> _Server:
    server = _Server((host, port), _Handler)
    server.app = app  # type: ignore[attr-defined]
    return server


def web_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "web"