"""Controller 的 HTTP 接口 + 一个极简的 Adapter Lab 页面（免构建）。

只用标准库 http.server：本地单用户工具，不引入 web 框架。
前端（Vite）通过 /api/backend 代理访问这里；也可以直接打开 http://127.0.0.1:8300/。
"""
from __future__ import annotations

import base64
import mimetypes
import shutil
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
from ..version import __version__
from . import identity, platform_config
from .agent_sync import AgentSync
from .workspace import WorkspaceManager

ADAPTER_RE = re.compile(r"^/api/backend/adapters/([A-Za-z0-9._-]+)(?:/([a-z-]+))?$")
# 组合 Skill 的工作区与 Adapter 同构，单独一组路由（组合没有 adapter）
COMPOSITE_RE = re.compile(r"^/api/backend/composites/([A-Za-z0-9._-]+)(?:/([a-z-]+))?$")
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

    def handle(
        self, method: str, path: str, body: bytes, headers: Any = None
    ) -> tuple[int, Any]:
        parsed = urlsplit(path)
        path = parsed.path
        query = parsed.query

        # Agent API 鉴权：/health 保持公开（探活），其余需要 X-SkillHub-Token
        if path.startswith("/api/agent/v1") and path != "/api/agent/v1/health":
            if platform_config.load(self.manager.root).get("requireAgentToken", True):
                if not self._authorized(headers):
                    return 401, {
                        "ok": False,
                        "error": "未授权（401）：缺少或无效的 X-SkillHub-Token",
                    }

        if method == "GET" and path in ("/", "/index.html", "/health", "/healthz", "/api/health"):
            if not self.lab:
                return 200, self._health()
            return self._static()

        if method == "POST" and path == "/api/backend/platform":
            payload = self._json_body(body)
            return 200, {"ok": True, "platform": platform_config.save(self.manager.root, payload)}

        if method == "GET" and path == "/api/backend/device":
            return 200, self._device_info()

        if method == "GET" and path == "/api/backend/device/token":
            return 200, {"ok": True, "token": identity.agent_token(self._agent_secret())}

        if method == "POST" and path == "/api/backend/device/rotate":
            return 200, {"ok": True, **identity.rotate(self.manager.root)}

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
            return self._adapter_route(method, adapter_id, action, body, query)

        match = COMPOSITE_RE.match(path)
        if match:
            skill_id, action = match.group(1), match.group(2)
            return self._composite_route(method, skill_id, action, body, query)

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
            day = _query_value(query, "day") or time.strftime("%Y-%m-%d")
            try:
                tasks = self.manager.tasks_of_day(day)
            except ManagerError as exc:
                return 400, {"ok": False, "error": str(exc)}
            return 200, {"ok": True, "day": day, "count": len(tasks), "tasks": tasks}

        # 单个任务：组合任务的步骤可能跨天，按 id 兜底查找
        if path.startswith("/api/backend/tasks/") and method in ("GET", "POST"):
            rest = path[len("/api/backend/tasks/"):].strip("/")
            task_id, _, verb = rest.rpartition("/")
            if verb in ("cancel", "retry"):
                if method != "POST":
                    return 405, {"ok": False, "error": "请用 POST"}
                if verb == "cancel":
                    payload = self._json_body(body)
                    return 200, self.manager.cancel_task(task_id, force=bool(payload.get("force")))
                return 200, self.manager.retry_task(task_id)
            task = self.manager.task_by_id(rest) if rest else None
            if task is None:
                return 404, {"ok": False, "error": f"任务不存在：{rest}"}
            return 200, {"ok": True, "task": task}

        # 队列快照：每个 adapter 的并发上限 / 正在跑 / 排队中
        if method == "GET" and path == "/api/backend/queue":
            return 200, {"ok": True, "queues": self.manager.queue_snapshot()}

        # 上次进程中断的任务（启动时标记），前端据此提示用户是否重跑
        if method == "GET" and path == "/api/backend/tasks-interrupted":
            return 200, {"ok": True, "tasks": list(getattr(self.manager, "interrupted_tasks", []))}

        # Agent 侧异步结果：轮询任务
        if method == "GET" and path.startswith("/api/agent/v1/tasks/"):
            task_id = path[len("/api/agent/v1/tasks/"):].strip("/")
            task = self.manager.task_by_id(task_id) if task_id else None
            if task is None:
                return 404, {"ok": False, "error": f"任务不存在：{task_id}"}
            return 200, {
                "ok": True,
                "task_id": task.get("id"),
                "status": task.get("status"),
                "data": task.get("data"),
                "error": task.get("error"),
                "steps": task.get("steps") or [],
                "durationMs": task.get("durationMs"),
            }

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
        """读取组合 skill 配置：文件名 / id / key 任一匹配即可。

        Agent 侧只认 key，而文件按 id 命名（config/skills/<id>.json），
        只按文件名查会找不到。
        """
        skills_dir = self.manager.config_dir / "skills"
        if not skills_dir.is_dir():
            return None

        candidate = skills_dir / f"{skill_id}.json"
        paths = [candidate] if candidate.is_file() else sorted(skills_dir.glob("*.json"))
        for path in paths:
            try:
                data = json.loads(path.read_text("utf-8"))
            except (ValueError, OSError):
                continue
            if not isinstance(data, dict) or data.get("type") != "composite":
                continue
            if path == candidate or data.get("id") == skill_id or data.get("key") == skill_id:
                return data
        return None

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
            # 附件落到组合自己的工作区（plugin/_composite/<id>/workspace），
            # 不再借用第一个步骤 Adapter 的工作区
            attachments = payload.get("attachments") or []
            if attachments:
                try:
                    ws = self._composite_workspace(str(composite.get("id") or skill_id))
                    params.update(self._materialize_into(ws, request_id, attachments))
                except Exception as exc:  # noqa: BLE001
                    return 400, {"ok": False, "error": f"附件写入失败：{exc}"}
            result = self.manager.invoke_composite(composite, {**params, "__request_id__": request_id})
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

        # 异步 skill：立即返回 task_id，后台线程执行；调用方用 /api/agent/v1/tasks/<id> 取结果
        if self._wants_async(adapter_id, skill_id, payload):
            try:
                result = self.manager.invoke(
                    adapter_id, skill_id, params, source="agent", wait=False, request_id=request_id
                )
            except ManagerError as exc:
                return 400, {"ok": False, "error": str(exc)}
            task = result["task"]
            return 200, {
                "ok": True,
                "async": True,
                "task_id": task["id"],
                "status": task["status"],
                "poll": f"/api/agent/v1/tasks/{task['id']}",
            }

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
            "warnings": result.get("warnings") or [],
        }

    def _wants_async(self, adapter_id: str, skill_id: str, payload: dict) -> bool:
        """skill 声明了 mode=async 且 runtime 支持（embedded / local_script）才走异步。"""
        if payload.get("wait") is True:  # 调用方显式要求等待
            return False
        runtime = str(self.manager.adapter_meta(adapter_id).get("runtime") or "")
        if runtime not in ("embedded", "local_script"):
            return False
        meta = self.manager.skill_meta(adapter_id, skill_id)
        mode = str((meta.get("execution") or {}).get("mode") or "sync")
        return mode == "async"

    def _attachment_limit(self) -> int:
        """单个附件的字节上限（config/platform.json: attachmentMaxMb）。"""
        return int(platform_config.load(self.manager.root).get("attachmentMaxMb", 20)) * 1024 * 1024

    def _resolve_attachment(self, raw: str) -> Path:
        """本机路径附件：必须是绝对路径，且位于工作区或用户目录下。"""
        path = Path(raw).expanduser()
        if not path.is_absolute():
            raise ValueError(f"path 必须是绝对路径：{raw}")
        path = path.resolve()
        if not path.is_file():
            raise ValueError(f"文件不存在：{raw}")
        allowed = [self.manager.root.resolve(), Path.home().resolve()]
        if not any(path == root or root in path.parents for root in allowed):
            raise ValueError(f"只允许工作区或用户目录下的文件：{raw}")
        return path

    def _materialize_attachments(
        self, adapter_id: str, request_id: str, attachments: list
    ) -> dict[str, str]:
        """处理附件：

        - path：不拷贝，直接把原始路径交给 Skill（需本机可读）
        - data_base64：分块解码写入 workspace/input/<request_id>/
        """
        ws = self.manager.get(adapter_id).workspace
        return self._materialize_into(ws, request_id, attachments)

    def _materialize_into(
        self, ws: WorkspaceManager, request_id: str, attachments: list
    ) -> dict[str, str]:
        """把附件写进指定工作区（Adapter 或组合都适用）。"""
        ws.ensure()
        target = ws.input_path(request_id)
        target.mkdir(parents=True, exist_ok=True)
        limit = self._attachment_limit()

        paths: dict[str, str] = {}
        for item in attachments:
            if not isinstance(item, dict):
                continue
            param = str(item.get("param") or "image_path")

            origin = item.get("path")
            if origin:
                source = self._resolve_attachment(str(origin))
                if source.stat().st_size > limit:
                    raise ValueError(
                        f"{source.name} 超过附件上限 {limit // 1024 // 1024} MB"
                    )
                paths[param] = str(source)
                continue

            raw = str(item.get("data_base64") or "")
            if not raw:
                continue
            if len(raw) * 3 // 4 > limit:
                raise ValueError(f"附件超过上限 {limit // 1024 // 1024} MB")

            filename = Path(str(item.get("filename") or "upload.bin")).name
            dest = target / filename
            chunk = 4 * 1024 * 1024  # 4MB，且是 4 的倍数
            with dest.open("wb") as fh:
                for start in range(0, len(raw), chunk):
                    fh.write(base64.b64decode(raw[start : start + chunk]))
            paths[param] = str(dest.resolve())
        return paths

    # ───────────────── 工作区 ─────────────────

    def _composite_workspace(self, skill_id: str) -> WorkspaceManager:
        """组合 Skill 的独立工作区：plugin/_composite/<skill-id>/workspace。

        组合没有 Adapter，但步骤之间传递的文件需要一个归属；
        目录结构与 Adapter 工作区完全一致（input / output / logs）。
        以 _composite 包裹，不参与 adapter 扫描，也不出现在 Adapter 列表。
        """
        ws = WorkspaceManager(skill_id, self.manager.plugin_dir / "_composite" / skill_id)
        ws.ensure()
        return ws

    @staticmethod
    def _dir_size(root: Path) -> int:
        total = 0
        if root.is_dir():
            for dirpath, _dirnames, filenames in os.walk(root):
                for name in filenames:
                    try:
                        total += (Path(dirpath) / name).stat().st_size
                    except OSError:
                        pass
        return total

    def _workspace_list(self, adapter_id: str, rel: str) -> dict:
        proc = self.manager.get(adapter_id)
        # 用户进入工作区页面：强制重新统计一次
        proc.invalidate_workspace_cache()
        return self._list_workspace(
            proc.workspace, rel, usage=proc.workspace_usage(), adapter_id=adapter_id
        )

    def _composite_workspace_list(self, skill_id: str, rel: str) -> dict:
        ws = self._composite_workspace(skill_id)
        return self._list_workspace(ws, rel, usage=self._dir_size(ws.root))

    def _list_workspace(
        self,
        ws: WorkspaceManager,
        rel: str,
        usage: int,
        adapter_id: str = "",
    ) -> dict:
        ws.ensure()
        root = ws.root.resolve()
        target = _safe_workspace_path(root, rel)
        if not target.is_dir():
            raise ManagerError(f"目录不存在：{rel or '/'}")

        items = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            try:
                stat = child.stat()
            except OSError:
                continue
            items.append(
                {
                    "name": child.name,
                    "path": child.relative_to(root).as_posix(),
                    "dir": child.is_dir(),
                    "size": 0 if child.is_dir() else stat.st_size,
                    "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(stat.st_mtime)),
                }
            )

        parent = ""
        if rel:
            parent_posix = Path(rel).parent.as_posix()
            parent = "" if parent_posix == "." else parent_posix

        config = self.manager.adapter_config(adapter_id) if adapter_id else {}
        platform_cfg = platform_config.load(self.manager.root)
        return {
            "ok": True,
            "root": str(root),
            "path": rel,
            "parent": parent,
            "items": items,
            "usageBytes": usage,
            "quotaMb": int(config.get("workspaceQuotaMb") or 0),
            "defaultQuotaMb": int(platform_cfg.get("workspaceQuotaMb") or 0) if adapter_id else 0,
            # 预览上限属于平台限制，和附件上限一起配置；前端不再单独存浏览器本地
            "previewMaxMb": int(platform_cfg.get("previewMaxMb") or 20),
        }

    def _workspace_file(self, adapter_id: str, rel: str) -> Any:
        return self._read_workspace_file(self.manager.get(adapter_id).workspace, rel)

    def _composite_workspace_file(self, skill_id: str, rel: str) -> Any:
        return self._read_workspace_file(self._composite_workspace(skill_id), rel)

    def _read_workspace_file(self, ws: WorkspaceManager, rel: str) -> Any:
        root = ws.root.resolve()
        target = _safe_workspace_path(root, rel)
        if not target.is_file():
            raise ManagerError(f"文件不存在：{rel}")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return _File(target.read_bytes(), target.name, ctype)

    def _workspace_delete(self, adapter_id: str, paths: list) -> dict:
        proc = self.manager.get(adapter_id)
        result = self._delete_workspace_paths(proc.workspace, paths)
        proc.invalidate_workspace_cache()
        result["usageBytes"] = proc.workspace_usage()
        return result

    def _composite_workspace_delete(self, skill_id: str, paths: list) -> dict:
        ws = self._composite_workspace(skill_id)
        result = self._delete_workspace_paths(ws, paths)
        result["usageBytes"] = self._dir_size(ws.root)
        return result

    def _delete_workspace_paths(self, ws: WorkspaceManager, paths: list) -> dict:
        root = ws.root.resolve()
        removed: list[str] = []
        errors: list[str] = []

        for rel in paths:
            try:
                target = _safe_workspace_path(root, str(rel))
            except ManagerError as exc:
                errors.append(f"{rel}: {exc}")
                continue
            if target == root:
                errors.append("不能删除工作区根目录")
                continue
            try:
                if target.is_dir():
                    shutil.rmtree(target)
                elif target.is_file():
                    target.unlink()
                else:
                    continue
                removed.append(str(rel))
            except OSError as exc:
                errors.append(f"{rel}: {exc}")

        return {"removed": removed, "errors": errors}

    def _workspace_upload(self, adapter_id: str, payload: dict) -> dict:
        """把界面上选择的文件写进工作区：{filename, data_base64, path?}。

        浏览器拿不到用户本机的绝对路径，所以先传一份到工作区，
        再把相对路径交给 Skill 参数使用。
        """
        proc = self.manager.get(adapter_id)
        result = self._save_upload(proc.workspace, payload)
        proc.invalidate_workspace_cache()
        result["usageBytes"] = proc.workspace_usage()
        return result

    def _composite_workspace_upload(self, skill_id: str, payload: dict) -> dict:
        ws = self._composite_workspace(skill_id)
        result = self._save_upload(ws, payload)
        result["usageBytes"] = self._dir_size(ws.root)
        return result

    def _save_upload(self, ws: WorkspaceManager, payload: dict) -> dict:
        ws.ensure()
        root = ws.root.resolve()

        filename = Path(str(payload.get("filename") or "upload.bin")).name
        if not filename or filename in (".", ".."):
            raise ValueError("文件名无效")
        raw = str(payload.get("data_base64") or "")
        if not raw:
            raise ValueError("缺少文件内容")

        limit = self._attachment_limit()
        if len(raw) * 3 // 4 > limit:
            raise ValueError(f"文件超过上限 {limit // 1024 // 1024} MB")

        rel_dir = str(payload.get("path") or "").strip("/")
        target_dir = _safe_workspace_path(root, rel_dir)
        if target_dir.exists() and not target_dir.is_dir():
            raise ManagerError(f"不是目录：{rel_dir}")
        target_dir.mkdir(parents=True, exist_ok=True)

        # 重名自动加序号，绝不覆盖用户已有文件
        dest = target_dir / filename
        stem, suffix = Path(filename).stem, Path(filename).suffix
        index = 1
        while dest.exists():
            dest = target_dir / f"{stem}-{index}{suffix}"
            index += 1

        chunk = 4 * 1024 * 1024  # 4MB，且是 4 的倍数
        try:
            with dest.open("wb") as fh:
                for start in range(0, len(raw), chunk):
                    fh.write(base64.b64decode(raw[start : start + chunk]))
        except (OSError, ValueError) as exc:
            raise ManagerError(f"写入失败：{exc}") from exc

        return {
            "ok": True,
            "name": dest.name,
            "path": dest.relative_to(root).as_posix(),
            # Skill 执行需要绝对路径（同一台机器、可访问任意路径，不依赖 cwd）
            "absPath": str(dest.resolve()),
            "size": dest.stat().st_size,
        }

    def _json_body(self, body: bytes) -> dict:
        """解析 JSON 请求体，容忍 UTF-8 BOM（PowerShell 常见）。"""
        if not body:
            return {}
        data = json.loads(body.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("body must be an object")
        return data

    def _agent_secret(self) -> str:
        return identity.load_or_create_secret(self.manager.root)

    def _authorized(self, headers: Any) -> bool:
        """校验 X-SkillHub-Token 或 Authorization: Bearer。"""
        if headers is None:
            return False
        get = getattr(headers, "get", None)
        if get is None:
            return False
        token = get("X-SkillHub-Token") or ""
        if not token:
            auth = get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                token = auth[7:].strip()
        return identity.verify(self._agent_secret(), token)

    def _device_info(self) -> dict:
        info = identity.ensure_identity(self.manager.root)
        token = identity.agent_token(self._agent_secret())
        config = platform_config.load(self.manager.root)
        return {
            "ok": True,
            "deviceId": info.get("deviceId"),
            "licensed": bool(info.get("licensed", True)),
            "createdAt": info.get("createdAt"),
            "tokenMasked": identity.mask(token),
            "requireAgentToken": bool(config.get("requireAgentToken", True)),
        }

    def _system_info(self) -> dict:
        """机器信息 + 资源占用 + 运行中任务。"""
        from .system_info import collect

        return collect(
            self.manager.root,
            pid=os.getpid(),
            uptime_seconds=int(time.time() - self.started_at),
            version=__version__,
            tasks=self.manager.task_summary(),
            platform_info=platform_config.load(self.manager.root),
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
            "version": __version__,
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
        self, method: str, adapter_id: str, action: str | None, body: bytes, query: str = ""
    ) -> tuple[int, Any]:
        if method == "GET" and action == "workspace":
            return 200, self._workspace_list(adapter_id, _query_value(query, "path"))

        if method == "GET" and action == "workspace-file":
            return 200, self._workspace_file(adapter_id, _query_value(query, "path"))

        if method == "POST" and action == "workspace-delete":
            payload = self._json_body(body)
            result = self._workspace_delete(adapter_id, payload.get("paths") or [])
            return 200, {"ok": not result["errors"], **result}

        if method == "POST" and action == "upload":
            payload = self._json_body(body)
            try:
                return 200, self._workspace_upload(adapter_id, payload)
            except ValueError as exc:
                return 400, {"ok": False, "error": str(exc)}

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

        # 组合失败也返回 200：任务记录已落盘，前端据 envelope.success 展示错误
        # wait=false 时立即返回任务，前端轮询 /tasks/<id> 看步骤进度
        wait = payload.get("wait", True) is not False
        result = self.manager.invoke_composite(skill, params, wait=wait)
        envelope = result.get("envelope") or {}
        if not wait:
            return 200, {"ok": True, "async": True, "task_id": result["task"]["id"], **result}
        return 200, {"ok": bool(envelope.get("success")), **result}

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

        if self._wants_async(adapter_id, skill_id, payload):
            result = self.manager.invoke(adapter_id, skill_id, params, wait=False)
            return 200, {"ok": True, "async": True, "task_id": result["task"]["id"], "task": result["task"]}

        return 200, {"ok": True, **self.manager.invoke(adapter_id, skill_id, params)}

    def _composite_route(
        self, method: str, skill_id: str, action: str | None, body: bytes, query: str = ""
    ) -> tuple[int, Any]:
        """组合 Skill 的工作区接口（没有配额概念，结构与 Adapter 一致）。"""
        if method == "GET" and action == "workspace":
            return 200, self._composite_workspace_list(skill_id, _query_value(query, "path"))

        if method == "GET" and action == "workspace-file":
            return 200, self._composite_workspace_file(skill_id, _query_value(query, "path"))

        if method == "POST" and action == "workspace-delete":
            payload = self._json_body(body)
            result = self._composite_workspace_delete(skill_id, payload.get("paths") or [])
            return 200, {"ok": not result["errors"], **result}

        if method == "POST" and action == "upload":
            payload = self._json_body(body)
            try:
                return 200, self._composite_workspace_upload(skill_id, payload)
            except ValueError as exc:
                return 400, {"ok": False, "error": str(exc)}

        if method == "POST" and action == "workspace-purge":
            return 200, self._composite_workspace_purge(skill_id)

        return 404, {"ok": False, "error": f"未知操作：{action or 'workspace'}"}

    def _composite_workspace_purge(self, skill_id: str) -> dict:
        """删除组合 Skill 时一并清掉它的工作区（不可恢复）。"""
        ws = self._composite_workspace(skill_id)
        root = ws.root
        removed = 0
        if root.is_dir():
            removed = sum(1 for p in root.rglob("*") if p.is_file())
            shutil.rmtree(root, ignore_errors=True)

        # 连同 plugin/_composite/<id> 一起删干净；降级到 data/workspace 时不动上级目录
        expected = self.manager.plugin_dir / "_composite" / skill_id
        if root.parent.resolve() == expected.resolve() and expected.is_dir():
            shutil.rmtree(expected, ignore_errors=True)

        return {"ok": True, "removedFiles": removed, "root": str(root)}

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

        app: App = self.server.app
        # 早于读取就拒绝超大请求体，避免整个 body 进内存
        max_mb = int(platform_config.load(app.manager.root).get("attachmentMaxMb", 20))
        max_body = max_mb * 1024 * 1024 * 4 // 3 + 1024 * 1024
        if length > max_body:
            self.close_connection = True
            self._send(413, {"ok": False, "error": f"请求体过大（附件上限 {max_mb} MB）"})
            return

        body = self.rfile.read(length) if length else b""  # type: ignore[attr-defined]
        try:
            status, payload = app.handle(method, self.path, body, self.headers)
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
        # 只允许本地页面跨域访问（不再使用 *）
        origin = self.headers.get("Origin") or ""
        if origin.startswith(
            ("http://127.0.0.1:", "http://localhost:", "http://[::1]:")
        ):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, X-SkillHub-Key, X-SkillHub-Token, Authorization",
            )
        self.send_header("Access-Control-Expose-Headers", "Content-Disposition")
        for key, value in extra_headers:
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 上 True 会允许两个进程同时 bind 同一端口（请求随机落到旧进程），
    # 这正是「改了代码不生效」的根因，必须关掉。
    allow_reuse_address = False


def _query_value(query: str, name: str, default: str = "") -> str:
    values = parse_qs(query).get(name)
    return values[0] if values else default


def _safe_workspace_path(root: Path, rel: str) -> Path:
    """把相对路径解析到工作区内，拒绝目录穿越。"""
    root = root.resolve()
    cleaned = str(rel or "").replace("\\", "/").lstrip("/")
    target = (root / cleaned).resolve() if cleaned else root
    if target != root and root not in target.parents:
        raise ManagerError("路径不在工作区内")
    return target


def make_server(app: App, host: str = "127.0.0.1", port: int = 8300) -> _Server:
    server = _Server((host, port), _Handler)
    server.app = app  # type: ignore[attr-defined]
    return server


def web_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "web"