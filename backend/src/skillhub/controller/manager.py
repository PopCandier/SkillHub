"""Controller：扫描 plugin/*/adapter.py、拉起进程、转发调用。

数据分工：
- 只读 config/（Node 是唯一写者）：adapters 记录提供名称/环境/接入方式/技能快照
- 只写 data/ 与 plugin/<id>/logs/
- adapter 目录名 = adapter id（不再有 manifest.json）
"""
from __future__ import annotations

import ast
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

from . import platform_config
from .workspace import WorkspaceManager


class ManagerError(RuntimeError):
    """可预期的管理错误（启动失败、未注册、刷新失败等）。"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


_LEVEL_PATTERN = re.compile(r"\b(TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|CRITICAL|FATAL)\b")
_LEVEL_ALIAS = {"WARNING": "WARN", "CRITICAL": "ERROR", "FATAL": "ERROR", "TRACE": "DEBUG"}


def _classify_level(channel: str, message: str) -> str:
    """按内容判级别：很多库把 INFO 写到 stderr，不能一律当错误。"""
    upper = message.upper()
    if "TRACEBACK" in upper or "EXCEPTION" in upper:
        return "ERROR"
    found = _LEVEL_PATTERN.search(upper)
    if found:
        level = found.group(1)
        level = _LEVEL_ALIAS.get(level, level)
        if level in ("ERROR", "WARN", "INFO", "DEBUG"):
            return level
    return "WARN" if channel == "ERR" else "INFO"


def _capture_logs(proc: "AdapterProcess", before_ids: set[int]) -> list[dict]:
    """取出本次调用窗口内新增的进程输出，压成任务记录里的 logs。

    只保留调用期间产生的行（调用前已有的不算）；条目上限 100 行、
    总字符上限 20000，避免任务 JSONL 被日志撑大。
    """
    fresh = [entry for entry in proc.logs(tail=400) if id(entry) not in before_ids]

    rows: list[dict] = []
    budget = 20_000
    for entry in fresh[-100:]:
        channel = str(entry.get("channel") or "OUT")
        message = str(entry.get("message") or "")
        if len(message) > 2_000:
            message = message[:2_000] + "…"
        if budget <= 0:
            rows.append({"time": entry.get("time"), "level": "INFO", "source": channel,
                         "message": "（后续日志已省略）"})
            break
        budget -= len(message)
        rows.append(
            {
                "time": entry.get("time"),
                "level": _classify_level(channel, message),
                "source": channel,
                "message": message,
            }
        )
    return rows


class AdapterQueue:
    """per-adapter 的 FIFO 执行队列：容量 = max_concurrency。

    平台侧先排队（能看到队列位置），再让 adapter 执行；
    adapter 自己的 `--max-concurrency` 与这里保持一致，避免"平台放进来、adapter 仍串行"。
    """

    def __init__(self, limit: int = 1) -> None:
        self.limit = max(1, int(limit or 1))
        self._cond = threading.Condition()
        self._waiting: list[str] = []
        self._running: set[str] = set()
        self._cancelled: set[str] = set()

    def enqueue(self, request_id: str) -> int:
        """入队，返回当前排队位置（1 表示在队首）。"""
        with self._cond:
            self._cancelled.discard(request_id)
            if request_id not in self._waiting:
                self._waiting.append(request_id)
            return self._waiting.index(request_id) + 1

    def position(self, request_id: str) -> int:
        with self._cond:
            return self._waiting.index(request_id) + 1 if request_id in self._waiting else 0

    def acquire(self, request_id: str) -> bool:
        """阻塞到轮到自己；等待期间被取消则返回 False。"""
        with self._cond:
            while True:
                if request_id in self._cancelled:
                    self._cancelled.discard(request_id)
                    return False
                idx = self._waiting.index(request_id) if request_id in self._waiting else -1
                if idx == 0 and len(self._running) < self.limit:
                    self._waiting.pop(0)
                    self._running.add(request_id)
                    return True
                self._cond.wait(0.2)

    def release(self, request_id: str) -> None:
        with self._cond:
            self._running.discard(request_id)
            self._cond.notify_all()

    def cancel_waiting(self, request_id: str) -> bool:
        """把还在排队的请求拉出队列；返回是否确实在队列里。"""
        with self._cond:
            if request_id in self._waiting:
                self._waiting.remove(request_id)
                self._cancelled.add(request_id)
                self._cond.notify_all()
                return True
            return False

    def snapshot(self) -> dict:
        with self._cond:
            return {
                "limit": self.limit,
                "running": len(self._running),
                "waiting": list(self._waiting),
            }


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return default


def find_root(start: Path | None = None) -> Path:
    override = os.environ.get("SKILLHUB_ROOT")
    if override:
        return Path(override).resolve()

    here = (start or Path(__file__)).resolve()
    for parent in here.parents:
        if (parent / "config").is_dir() and (parent / "plugin").is_dir():
            return parent
    return here.parents[4]


def _skill_signature(skill: dict) -> str:
    return json.dumps(skill, ensure_ascii=False, sort_keys=True)


def apply_overrides(skills: list, overrides: dict) -> list:
    """把平台侧启停覆盖合并进 Skill 快照。"""
    if not isinstance(overrides, dict) or not skills:
        return skills
    merged = []
    for item in skills:
        if isinstance(item, dict):
            item = dict(item)
            ov = overrides.get(str(item.get("id")))
            if isinstance(ov, dict) and "enabled" in ov:
                item["enabled"] = bool(ov["enabled"])
        merged.append(item)
    return merged


def read_profile(adapter_py: Path) -> dict:
    """静态解析 adapter.py 里的 @profile(...)，不执行代码。

    拷贝来的项目没有平台记录时，靠它把名称/描述/接入方式展示出来。
    """
    try:
        tree = ast.parse(adapter_py.read_text("utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return {}

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(target, ast.Name):
                name = target.id
            elif isinstance(target, ast.Attribute):
                name = target.attr
            else:
                name = ""
            if name != "profile" or not isinstance(dec, ast.Call):
                continue

            meta: dict = {}
            for keyword in dec.keywords:
                if not keyword.arg:
                    continue
                try:
                    meta[keyword.arg] = ast.literal_eval(keyword.value)
                except (ValueError, SyntaxError):
                    continue
            return meta
    return {}


class AdapterProcess:
    """一个 adapter 进程的生命周期 + 调用客户端。"""

    DEFAULT_LIMITS = {
        "startup_timeout_seconds": 90,
        "idle_timeout_seconds": 600,
        "request_timeout_seconds": 120,
        "max_concurrency": 1,
    }

    def __init__(self, manager: "Manager", meta: dict, plugin_dir: Path) -> None:
        self.manager = manager
        self.meta = meta
        self.id = str(meta["id"])
        self.dir = plugin_dir
        self.limits = {**self.DEFAULT_LIMITS, **(meta.get("limits") or {})}

        self.status = "stopped"
        self.port: int | None = None
        self.pid: int | None = None
        self.started_at: str | None = None
        self.last_error = ""
        self.python_exe = ""
        self.python_source = ""

        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._stdout_q: "queue.Queue[str]" = queue.Queue()
        self._logs: deque[dict] = deque(maxlen=400)
        # 每天的日志文件：logs/adapter-YYYY-MM-DD.log（按写入日期切换，跨天自动换）
        self._log_file: Path | None = None
        self._log_day: str = ""
        # 当前进程里读到的实时 Skill（与 meta["skills"] 的平台快照分开）
        self.live_skills: list[dict] = []
        # workspace 管理器
        self.workspace = WorkspaceManager(self.id, self.dir)

        # ── 运行时类型：embedded（SDK 进程）/ web_service / external_api（HTTP 接入）──
        self._apply_runtime(meta)

    def _apply_runtime(self, meta: dict) -> None:
        self.runtime = str(meta.get("runtime") or "embedded")
        # integration: adapter（写 adapter.py，平台起进程）| direct（直连服务端 SDK）
        # 兼容旧记录：web 类型 + 有 baseUrl + 没有 adapter.py → 直连
        legacy_direct = bool(meta.get("baseUrl")) and not (self.dir / "adapter.py").is_file()
        default_integration = (
            "direct"
            if self.runtime in ("web_service", "external_api") and legacy_direct
            else "adapter"
        )
        self.integration = str(meta.get("integration") or default_integration)
        # 只有「直连」才走 web 执行器；adapter 代理走普通进程
        self.is_web = (
            self.runtime in ("web_service", "external_api")
            and self.integration == "direct"
        )
        self.base_url = str(meta.get("baseUrl") or "").rstrip("/")
        self.prefix = "/" + str(meta.get("prefix") or "/skillhub").strip("/")
        self.api_key = str(meta.get("apiKey") or "")
        self.sdk_version = str(meta.get("sdkVersion") or "")

    def update_meta(self, meta: dict) -> None:
        self.meta = meta
        self._apply_runtime(meta)

    # ───────────────── 解释器解析 ─────────────────

    def resolved_python(self) -> tuple[str, str]:
        """Environment 指定的解释器优先，其次 SKILLHUB_PYTHON，最后兜底。"""
        env_id = str(self.meta.get("environmentId") or "")
        if env_id:
            env = self.manager.environment(env_id)
            if env is None:
                raise ManagerError(f"找不到 Environment：{env_id}")
            exe = str(env.get("pythonExecutable") or "")
            if not exe:
                raise ManagerError(f"Environment {env_id} 没有配置 pythonExecutable")
            if not Path(exe).is_file():
                raise ManagerError(f"Environment {env_id} 的 pythonExecutable 不存在：{exe}")
            return exe, f"environment:{env_id}"

        override = os.environ.get("SKILLHUB_PYTHON")
        if override and Path(override).is_file():
            return override, "SKILLHUB_PYTHON"

        return sys.executable, "sys.executable"

    def _startup_timeout(self) -> float:
        return float(self.limits.get("startup_timeout_seconds") or 90)

    # ───────────────── 生命周期 ─────────────────

    def start(self, wait_ready: bool = True) -> dict:
        if getattr(self, "is_web", False):
            with self._lock:
                return self._start_web(wait_ready)
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return self.snapshot()

            self.python_exe, self.python_source = self.resolved_python()
            if self.python_source == "sys.executable":
                if self.runtime == "local_script":
                    self._append_log("SYS", "本地脚本模式：使用 Controller 自己的 python 运行 adapter.py")
                else:
                    self._append_log(
                        "WARN",
                        "未绑定 Environment，退化用 Controller 自己的 python（可能找不到依赖）",
                    )

            entry = self.dir / "adapter.py"
            if not entry.is_file():
                self.status = "error"
                self.last_error = f"缺少 adapter.py：{entry}"
                raise ManagerError(self.last_error)

            # local_script 不需要 Environment：直接用 Controller 自己的解释器
            needs_env = self.runtime != "local_script"
            if (
                needs_env
                and not self.meta.get("environmentId")
                and not os.environ.get("SKILLHUB_PYTHON")
            ):
                self.status = "error"
                self.last_error = "未绑定 Environment：请先在 Adapter 详情里选择运行环境"
                raise ManagerError(self.last_error)

            # 用 -c 引导而不是 -m：-m 会把 cwd（adapter 目录）放到 sys.path[0]，
            # 导致 adapter 里的 skillhub_sdk/ 提示副本遮蔽真实 SDK（缺 runner 等模块）。
            bootstrap = (
                "import sys;"
                f"sys.path.insert(0, {str(self.manager.src_dir)!r});"
                "from skillhub_sdk.runner import main as _run;"
                "raise SystemExit(_run())"
            )
            cmd = [
                self.python_exe,
                "-u",
                "-c",
                bootstrap,
                "--adapter-dir",
                str(self.dir),
                "--adapter-id",
                self.id,
                "--parent-pid",
                str(os.getpid()),
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                "--idle-timeout",
                str(int(self.limits.get("idle_timeout_seconds") or 600)),
                "--max-concurrency",
                str(int(self.limits.get("max_concurrency") or 1)),
                "--request-timeout",
                str(float(self.limits.get("request_timeout_seconds") or 120)),
                "--log-level",
                "INFO",
            ]
            env = os.environ.copy()
            env["PYTHONPATH"] = os.pathsep.join(
                [str(self.manager.src_dir), str(self.dir), env.get("PYTHONPATH", "")]
            )
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"
            env["SKILLHUB_ADAPTER_ID"] = self.id
            # 平台与 Adapter 之间的令牌（插件目录里不存密钥）
            env["SKILLHUB_ADAPTER_TOKEN"] = self._adapter_token()

            # 确保 workspace 目录存在
            self.workspace.ensure()

            self.status = "starting"
            self.last_error = ""
            self._append_log("SYS", f"启动：{self.python_exe}（{self.python_source}）")

            try:
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=str(self.dir),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                self.status = "error"
                self.last_error = f"无法启动进程：{exc}"
                raise ManagerError(self.last_error) from exc

            self.pid = self._proc.pid
            self.started_at = _now()
            threading.Thread(target=self._pump_stdout, daemon=True).start()
            threading.Thread(target=self._pump_stderr, daemon=True).start()

            timeout = self._startup_timeout()
            try:
                self.port = self._wait_handshake(timeout)
                if wait_ready:
                    self._wait_healthy(timeout)
                    self.status = "ready"
                self.last_error = ""
                self._append_log("SYS", f"已就绪：port={self.port}")
            except ManagerError as exc:
                self.last_error = str(exc)
                self.status = "error"
                self._append_log("ERR", f"启动失败：{exc}")
                self._terminate()
                raise
            return self.snapshot()

    def stop(self) -> dict:
        with self._lock:
            if getattr(self, "is_web", False):
                self.status = "stopped"
                self.started_at = None
                self._append_log("SYS", "Web 接入已断开（服务本身不受影响）")
                return self.snapshot()
            if self._proc is None:
                self.status = "stopped"
                return self.snapshot()

            self.status = "stopping"
            if self._proc.poll() is None and self.port:
                try:
                    self.post("/v1/shutdown", {}, timeout=2)
                except Exception:  # noqa: BLE001
                    pass
            try:
                self._proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            self._proc = None
            self.port = None
            self.pid = None
            self.status = "stopped"
            self._append_log("SYS", "已停止")
            return self.snapshot()

    def _terminate(self) -> None:
        proc = self._proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        finally:
            self._proc = None
            self.port = None
            self.pid = None

    def _refresh_state(self) -> None:
        if getattr(self, "is_web", False):
            return
        proc = self._proc
        if proc is None or proc.poll() is None:
            return
        code = proc.returncode
        if self.status in ("ready", "starting", "stopping"):
            if code == 0:
                self.status = "stopped"
                self.last_error = self.last_error or "进程已退出（空闲回收或正常关闭）"
            else:
                self.status = "error"
                self.last_error = self.last_error or f"进程异常退出（code={code}）"
        self._proc = None
        self.port = None
        self.pid = None

    # ───────────────── 进程输出 ─────────────────

    def _pump_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            self._append_log("OUT", line)
            self._stdout_q.put(line)

    def _pump_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        for raw in proc.stderr:
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            self._append_log("ERR", line)

    def _append_log(self, channel: str, message: str) -> None:
        entry = {"time": _now(), "channel": channel, "message": message}
        self._logs.append(entry)
        try:
            # 按写入日期分文件：adapter-YYYY-MM-DD.log，跨天自动切新文件
            day = time.strftime("%Y-%m-%d")
            if self._log_file is None or self._log_day != day:
                log_dir = self.dir / "logs"
                log_dir.mkdir(parents=True, exist_ok=True)
                self._log_file = log_dir / f"adapter-{day}.log"
                self._log_day = day
            with self._log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"{entry['time']} [{channel}] {message}\n")
        except OSError:
            pass

    # ───────────────── 握手 / 健康 ─────────────────

    def _dead(self) -> ManagerError:
        code = self._proc.returncode if self._proc is not None else "?"
        tail = "\n".join(x["message"] for x in list(self._logs)[-6:])
        return ManagerError(f"adapter 进程已退出（code={code}）\n{tail}".strip())

    def _wait_handshake(self, timeout: float) -> int:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise self._dead()
            try:
                line = self._stdout_q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("event") == "ready" and msg.get("port"):
                return int(msg["port"])
        raise ManagerError(f"启动超时：{timeout}s 内未收到 ready 握手")

    def _wait_healthy(self, timeout: float) -> dict:
        deadline = time.time() + timeout
        last_state = ""
        while time.time() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise self._dead()
            try:
                health = self.get("/v1/health", timeout=2)
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
                continue
            runtime = health.get("runtime") or {}
            state = str(runtime.get("state") or "").lower()
            last_state = state
            if state == "ready":
                return health
            if state == "error":
                raise ManagerError(f"runtime 未就绪：{runtime.get('message') or self.last_error}")
            time.sleep(0.2)
        raise ManagerError(f"启动超时：{timeout}s 内 runtime 未就绪（最后状态 {last_state or 'unknown'}）")

    # ───────────────── HTTP 客户端 ─────────────────


    # ───────────────── Web 接入（web_service / external_api）─────────────────

    def _web_url(self, suffix: str) -> str:
        if not self.base_url:
            raise ManagerError(f"Adapter {self.id} 未配置 Base URL")
        return f"{self.base_url}{self.prefix}{suffix}"

    def _web_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-SkillHub-Key"] = self.api_key
        return headers

    def _web_get(self, suffix: str, timeout: float = 5) -> dict:
        req = urllib.request.Request(
            self._web_url(suffix), method="GET", headers=self._web_headers()
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8-sig"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            if exc.code == 401:
                raise ManagerError(
                    "未授权（401）：API Key 与服务端不一致，请检查 Adapter 配置里的 API Key"
                ) from exc
            raise ManagerError(
                f"Web 服务返回 HTTP {exc.code}：{raw[:200] or exc.reason}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise ManagerError(
                f"无法连接 Web 服务 {self.base_url}{self.prefix}：{reason}"
            ) from exc

    def _web_post(self, suffix: str, payload: dict, timeout: float = 30) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self._web_url(suffix), data=data, method="POST", headers=self._web_headers()
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8-sig"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except ValueError as parse_exc:
                raise ManagerError(
                    f"Web 服务返回 HTTP {exc.code}：{raw[:200]}"
                ) from parse_exc

    def _start_web(self, wait_ready: bool = True) -> dict:
        """web 接入没有进程：只做健康检查。"""
        if not self.base_url:
            self.status = "error"
            self.last_error = "未配置 Base URL：请到 Adapter 详情填写 Web 地址"
            raise ManagerError(self.last_error)
        try:
            payload = self._web_get("/health", timeout=5)
        except ManagerError as exc:
            self.status = "error"
            self.last_error = str(exc)
            raise ManagerError(self.last_error) from exc
        except Exception as exc:  # noqa: BLE001
            self.status = "error"
            self.last_error = f"Web 服务不可达：{exc}"
            raise ManagerError(self.last_error) from exc
        if not payload.get("ok", True):
            self.status = "error"
            self.last_error = "Web 服务健康检查未通过"
            raise ManagerError(self.last_error)
        self.status = "ready"
        self.started_at = _now()
        self.pid = None
        self.port = None
        self.last_error = ""
        self.sdk_version = str(payload.get("sdk_version") or self.sdk_version or "")
        self._append_log(
            "SYS",
            f"Web 接入就绪：{self.base_url}{self.prefix}（SDK {self.sdk_version or '?'}）",
        )
        return self.snapshot()

    def _web_fetch_skills(self) -> list[dict]:
        payload = self._web_get("/skills", timeout=10)
        schema = payload.get("schema_version")
        if schema is not None and int(schema) != 1:
            raise ManagerError(f"Web SDK schema_version 不支持：{schema}（平台支持 1）")
        raw = payload.get("skills")
        if not isinstance(raw, list):
            raise ManagerError("Web 服务 /skills 返回格式不正确（缺少 skills 数组）")

        normalized: list[dict] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            normalized.append(
                {
                    "id": str(item.get("id") or ""),
                    "name": str(item.get("name") or item.get("id") or ""),
                    "description": str(item.get("description") or ""),
                    "category": str(item.get("category") or ""),
                    "version": str(item.get("version") or "1.0.0"),
                    "parameters": item.get("params") or item.get("parameters") or [],
                    "returns": item.get("returns") or [],
                    "execution": item.get("execution")
                    or {
                        "mode": "sync",
                        "timeout_seconds": 120,
                        "max_concurrency": 1,
                    },
                }
            )

        overrides = self.manager.adapter_config(self.id).get("skillOverrides") or {}
        if isinstance(overrides, dict):
            normalized = apply_overrides(normalized, overrides)
        self.live_skills = normalized
        self.sdk_version = str(payload.get("sdk_version") or self.sdk_version or "")
        self.status = "ready"
        return normalized

    def _refresh_web(self) -> dict:
        old = {str(s.get("id")): s for s in (self.meta.get("skills") or []) if isinstance(s, dict)}
        skills = self._web_fetch_skills()
        new = {str(s.get("id")): s for s in skills}
        diff = {
            "added": [k for k in new if k not in old],
            "removed": [k for k in old if k not in new],
            "changed": [
                k for k in new if k in old and _skill_signature(old[k]) != _skill_signature(new[k])
            ],
        }
        self.meta["skills"] = skills
        self.meta["syncedAt"] = _now()
        self.meta["sdkVersion"] = self.sdk_version
        return {
            "adapter": self.snapshot(),
            "skills": skills,
            "diff": diff,
            "restarted": False,
            "syncedAt": self.meta.get("syncedAt"),
            "runtime": self.runtime,
            "sdkVersion": self.sdk_version,
            "online": True,
        }

    def _call_web(self, skill_id: str, params: dict, timeout: float | None = None) -> dict:
        override = (self.manager.adapter_config(self.id).get("skillOverrides") or {}).get(skill_id)
        if isinstance(override, dict) and override.get("enabled") is False:
            return {
                "success": False,
                "request_id": f"req_{int(time.time() * 1000)}",
                "adapter_id": self.id,
                "skill_id": skill_id,
                "data": None,
                "error": {
                    "code": "SKILL_DISABLED",
                    "message": "该 Skill 已被平台禁用",
                    "details": None,
                    "retryable": False,
                },
                "metadata": {"duration_ms": 0, "runtime": self.runtime},
            }

        request_id = f"req_{int(time.time() * 1000)}"
        wait = float(timeout or (self.limits.get("request_timeout_seconds") or 120) + 15)
        try:
            payload = self._web_post(
                "/invoke",
                {"skill_id": skill_id, "request_id": request_id, "params": params},
                timeout=wait,
            )
        except ManagerError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ManagerError(f"调用 Web 服务失败：{exc}") from exc

        return {
            "success": bool(payload.get("ok")),
            "request_id": payload.get("request_id") or request_id,
            "adapter_id": self.id,
            "skill_id": skill_id,
            "data": payload.get("data"),
            "error": payload.get("error"),
            "metadata": {"duration_ms": 0, "runtime": self.runtime},
        }

    def _url(self, path: str) -> str:
        if not self.port:
            raise ManagerError("adapter 未运行")
        return f"http://127.0.0.1:{self.port}{path}"

    def workspace_usage(self) -> int:
        """工作区总大小（字节），60 秒缓存避免频繁遍历。"""
        cached = getattr(self, "_ws_cache", None)
        now = time.time()
        if cached and now - cached[0] < 60:
            return cached[1]
        total = 0
        root = self.workspace.root
        if root.is_dir():
            for dirpath, _dirnames, filenames in os.walk(root):
                for name in filenames:
                    try:
                        total += (Path(dirpath) / name).stat().st_size
                    except OSError:
                        pass
        self._ws_cache = (now, total)
        return total

    def invalidate_workspace_cache(self) -> None:
        self._ws_cache = None

    def add_workspace_delta(self, request_id: str) -> int:
        """把本次请求新写入的文件大小累加到缓存，不做全量扫描。"""
        cached = getattr(self, "_ws_cache", None)
        if not cached or not request_id:
            return self.workspace_usage()

        delta = 0
        for folder in (
            self.workspace.input_path(request_id),
            self.workspace.output_path(request_id),
        ):
            if not folder.is_dir():
                continue
            for dirpath, _dirnames, filenames in os.walk(folder):
                for name in filenames:
                    try:
                        delta += (Path(dirpath) / name).stat().st_size
                    except OSError:
                        pass
        self._ws_cache = (time.time(), cached[1] + delta)
        return self._ws_cache[1]

    def _adapter_token(self) -> str:
        from .identity import adapter_token, load_or_create_secret

        return adapter_token(load_or_create_secret(self.manager.root), self.id)

    def _auth_headers(self, base: dict | None = None) -> dict:
        headers = dict(base or {})
        headers["X-SkillHub-Token"] = self._adapter_token()
        return headers

    def get(self, path: str, timeout: float = 5) -> dict:
        req = urllib.request.Request(
            self._url(path), method="GET", headers=self._auth_headers()
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def post(self, path: str, payload: dict, timeout: float = 5) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self._url(path),
            data=data,
            method="POST",
            headers=self._auth_headers({"Content-Type": "application/json"}),
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    # ───────────────── 对外操作 ─────────────────

    def fetch_skills(self) -> list[dict]:
        """读取当前进程里的 Skill 元数据（不修改平台快照）。

        平台侧的启用/禁用覆盖（config 里的 skillOverrides）会合并进 enabled 字段，
        被禁用的 Skill 仍会出现在列表里，但 execute 会拒绝执行。
        """
        if getattr(self, "is_web", False):
            return self._web_fetch_skills()

        self._refresh_state()
        if self._proc is None or self.status != "ready":
            self.start(wait_ready=True)
        payload = self.get("/v1/skills", timeout=5)
        skills = payload.get("skills")
        if not isinstance(skills, list):
            return []

        overrides = (self.manager.adapter_config(self.id).get("skillOverrides") or {})
        if isinstance(overrides, dict):
            skills = apply_overrides(skills, overrides)
        self.live_skills = skills
        return skills

    def refresh(self) -> dict:
        """重新 import adapter.py → 对比新旧 Skill。

        为了读取 Skill 元数据必须短暂启动进程；刷新结束后恢复到刷新前的状态
        （之前是停止的就再停掉），由用户决定何时启动。
        """
        if getattr(self, "is_web", False):
            return self._refresh_web()

        old = {str(s.get("id")): s for s in (self.meta.get("skills") or []) if isinstance(s, dict)}
        was_running = self._proc is not None and self._proc.poll() is None
        if was_running:
            self.stop()

        self.start(wait_ready=True)
        skills = self.fetch_skills()

        new = {str(s.get("id")): s for s in skills}
        diff = {
            "added": [k for k in new if k not in old],
            "removed": [k for k in old if k not in new],
            "changed": [
                k for k in new if k in old and _skill_signature(old[k]) != _skill_signature(new[k])
            ],
        }
        self.meta["skills"] = skills
        self.meta["syncedAt"] = _now()

        # 刷新前是停止的 → 读完就停，不替用户启动
        if not was_running:
            self.stop()

        # 同步 IDE 提示副本（失败不影响刷新）
        try:
            from .hint import generate, sync_gitignore

            generate(self.dir)
            sync_gitignore(self.dir)
        except Exception:  # noqa: BLE001
            pass

        return {
            "adapter": self.snapshot(),
            "skills": skills,
            "diff": diff,
            "restarted": was_running,
            "syncedAt": self.meta.get("syncedAt"),
        }

    def health(self) -> dict:
        self._refresh_state()
        if getattr(self, "is_web", False):
            try:
                return self._web_get("/health", timeout=3)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "status": self.status, "error": str(exc)}
        if self._proc is None:
            return {"ok": False, "status": self.status, "error": "未运行"}
        try:
            return self.get("/v1/health", timeout=3)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "status": self.status, "error": str(exc)}

    def call(
        self,
        skill_id: str,
        params: dict,
        timeout: float | None = None,
        request_id: str = "",
        ctx: dict | None = None,
    ) -> dict:
        # 平台侧禁用覆盖（config/adapters/<id>.json 的 skillOverrides）
        override = (self.manager.adapter_config(self.id).get("skillOverrides") or {}).get(skill_id)
        if isinstance(override, dict) and override.get("enabled") is False:
            return {
                "success": False,
                "request_id": f"req_{int(time.time() * 1000)}",
                "adapter_id": self.id,
                "skill_id": skill_id,
                "data": None,
                "error": {
                    "code": "SKILL_DISABLED",
                    "message": "该 Skill 已被平台禁用",
                    "details": None,
                    "retryable": False,
                },
                "metadata": {"duration_ms": 0},
            }

        if getattr(self, "is_web", False):
            return self._call_web(skill_id, params, timeout)

        self._refresh_state()
        if self._proc is None or self.status != "ready":
            self.start(wait_ready=True)

        wait = float(timeout or (self.limits.get("request_timeout_seconds") or 120) + 15)
        rid = request_id or f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
        payload: dict = {"params": params, "request_id": rid}
        if ctx:
            payload["ctx"] = ctx
        try:
            envelope = self.post(
                f"/v1/skills/{skill_id}/execute",
                payload,
                timeout=wait,
            )
        except Exception as exc:  # noqa: BLE001
            self._refresh_state()
            raise ManagerError(f"调用 adapter 失败：{exc}") from exc
        return envelope

    def logs(self, tail: int = 200) -> list[dict]:
        return list(self._logs)[-tail:]

    def snapshot(self) -> dict:
        self._refresh_state()
        if getattr(self, "is_web", False):
            python, source = "", "web"
        else:
            python, source = self.python_exe, self.python_source
            if not python:
                try:
                    python, source = self.resolved_python()
                except ManagerError as exc:
                    python, source = "", f"解析失败：{exc}"

        base = self.live_skills or self.meta.get("skills") or []
        overrides = self.manager.adapter_config(self.id).get("skillOverrides") or {}
        skills = apply_overrides(
            list(base), overrides if isinstance(overrides, dict) else {}
        )

        return {
            "id": self.id,
            "name": self.meta.get("name") or self.id,
            "version": self.meta.get("version") or "1.0.0",
            "description": self.meta.get("description") or "",
            "runtime": self.meta.get("runtime") or "embedded",
            "lifecycle": self.meta.get("lifecycle") or "resident",
            "environmentId": self.meta.get("environmentId") or "",
            "bound": bool(self.meta.get("environmentId"))
            or bool(getattr(self, "is_web", False))
            or self.runtime == "local_script",
            "profile": self.meta.get("profile") or {},
            "pythonHint": self.meta.get("pythonHint") or "",
            "status": self.status,
            "pid": self.pid,
            "port": self.port,
            "python": python,
            "pythonSource": source,
            "skills": skills,
            "syncedAt": self.meta.get("syncedAt") or "",
            "limits": self.limits,
            "workspaceBytes": self.workspace_usage(),
            "workspaceQuotaMb": self.manager.effective_quota_mb(self.id),
            "pluginPath": str(self.dir),
            "baseUrl": self.base_url if getattr(self, "is_web", False) else "",
            "prefix": self.prefix if getattr(self, "is_web", False) else "",
            "sdkVersion": self.sdk_version if getattr(self, "is_web", False) else "",
            "integration": getattr(self, "integration", "adapter"),
            "startedAt": self.started_at,
            "lastError": self.last_error,
            "uptimeSeconds": self._uptime(),
            "recentLogs": self.logs(8),
        }

    def _uptime(self) -> int | None:
        if getattr(self, "is_web", False):
            if self.started_at is None:
                return None
            try:
                return int(time.time() - datetime.fromisoformat(self.started_at).timestamp())
            except ValueError:
                return None
        if self._proc is None or self.started_at is None:
            return None
        try:
            return int(time.time() - datetime.fromisoformat(self.started_at).timestamp())
        except ValueError:
            return None


class Manager:
    def __init__(self, root: Path | str | None = None, plugin_dir: Path | str | None = None) -> None:
        self.root = Path(root).resolve() if root else find_root()
        self.src_dir = Path(__file__).resolve().parents[2]  # backend/src
        self.config_dir = self.root / "config"
        self.data_dir = self.root / "data"
        self.plugin_dir = Path(
            plugin_dir or os.environ.get("SKILLHUB_PLUGIN_DIR") or (self.root / "plugin")
        ).resolve()

        self._adapters: dict[str, AdapterProcess] = {}
        self._lock = threading.RLock()
        self.tasks: deque[dict] = deque(maxlen=200)
        self.tasks_dir = self.data_dir / "tasks"
        self._migrate_tasks()
        # 正在执行的调用：{task_id: {adapterId, skillId, source, startedAt, cancel}}
        self._inflight: dict[str, dict] = {}
        # per-adapter 执行队列（容量 = adapter 的 max_concurrency）
        self._queues: dict[str, AdapterQueue] = {}
        # 统计缓存：None 表示还没算过
        self._task_stats: dict | None = None
        # 被取消的任务（执行中收到取消，结果丢弃）
        self._cancel_flags: dict[str, threading.Event] = {}
        # 组合任务当前正在执行的子任务：组合 id → 子任务 id（取消时向下传播）
        self._composite_current: dict[str, str] = {}
        self._orphan_checked = False  # 孤儿进程检测只在启动时跑一次
        self._recently_stopped: dict[str, float] = {}  # adapter_id → stop timestamp
        # 上次进程留下的 pending/running 记录：标记为中断，交给用户决定是否重跑
        self.interrupted_tasks: list[str] = []
        try:
            self.interrupted_tasks = self._mark_interrupted_tasks()
        except Exception:  # noqa: BLE001
            self.interrupted_tasks = []

    # ───────────────── 配置读取 ─────────────────

    def environment(self, env_id: str) -> dict | None:
        env_dir = self.config_dir / "environments"
        if not env_dir.is_dir():
            return None
        for path in env_dir.glob("*.json"):
            data = _read_json(path, {}) or {}
            if data.get("id") == env_id:
                return data
        fallback = _read_json(env_dir / f"{env_id}.json", None)
        return fallback if isinstance(fallback, dict) else None

    def adapter_config(self, adapter_id: str) -> dict:
        """Adapter 平台记录：文件名/ id / 名称 / 项目路径 任一匹配即可。"""
        adapter_dir = self.config_dir / "adapters"
        if not adapter_dir.is_dir():
            return {}
        files = sorted(adapter_dir.glob("*.json"))
        for path in files:
            data = _read_json(path, {}) or {}
            if data.get("id") == adapter_id:
                return data
        for path in files:
            data = _read_json(path, {}) or {}
            if data.get("name") == adapter_id:
                return data
        for path in files:
            data = _read_json(path, {}) or {}
            project = str(data.get("projectPath") or "")
            if project and Path(project).name == adapter_id:
                return data
        return {}

    def effective_quota_mb(self, adapter_id: str) -> int:
        """工作区配额：Adapter 单独设置优先，未设置时回落到平台默认值。"""
        explicit = int((self.adapter_config(adapter_id) or {}).get("workspaceQuotaMb") or 0)
        if explicit > 0:
            return explicit
        try:
            return int(platform_config.load(self.root).get("workspaceQuotaMb") or 0)
        except (OSError, ValueError, TypeError):
            return 0

    def adapter_meta(self, adapter_id: str) -> dict:
        cfg = self.adapter_config(adapter_id)
        prof = read_profile(self.plugin_dir / adapter_id / "adapter.py")

        runtime = cfg.get("runtimeType") or prof.get("runtime")
        if not runtime:
            raw = cfg.get("runtime")
            if isinstance(raw, dict):
                runtime = raw.get("type")
            elif isinstance(raw, str):
                runtime = raw
        runtime = runtime or "embedded"

        environment_id = str(cfg.get("environmentId") or "")

        skills = cfg.get("skills") if isinstance(cfg.get("skills"), list) else []
        overrides = cfg.get("skillOverrides") or {}
        skills = apply_overrides(skills, overrides if isinstance(overrides, dict) else {})

        return {
            "id": adapter_id,
            "name": cfg.get("name") or prof.get("name") or adapter_id,
            "description": cfg.get("description") or prof.get("description") or "",
            "version": cfg.get("version") or prof.get("version") or "1.0.0",
            "runtime": runtime,
            "lifecycle": cfg.get("lifecycle") or prof.get("lifecycle") or "resident",
            "environmentId": environment_id,
            "bound": bool(environment_id),
            "profile": prof,
            "pythonHint": str(prof.get("python") or ""),
            "limits": cfg.get("limits") or {},
            "skills": skills,
            "syncedAt": cfg.get("syncedAt") or "",
            "baseUrl": str(cfg.get("baseUrl") or ""),
            "prefix": str(cfg.get("prefix") or "/skillhub"),
            "apiKey": str(cfg.get("apiKey") or ""),
            "sdkVersion": str(cfg.get("sdkVersion") or ""),
            "integration": str(cfg.get("integration") or ""),
        }

    # ───────────────── 发现 ─────────────────

    def scan(self) -> list[Path]:
        found: list[Path] = []
        if not self.plugin_dir.is_dir():
            return found
        for entry in sorted(self.plugin_dir.iterdir()):
            if not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name.startswith("_"):
                continue
            if not (entry / "adapter.py").is_file():
                continue
            found.append(entry)
        return found

    def _web_adapter_ids(self) -> list[str]:
        """config 里声明为 web 接入、且填了 baseUrl 的 adapter。"""
        ids: list[str] = []
        adapters_dir = self.config_dir / "adapters"
        if not adapters_dir.is_dir():
            return ids
        for path in sorted(adapters_dir.glob("*.json")):
            data = _read_json(path, {}) or {}
            runtime = data.get("runtimeType")
            if not runtime:
                raw = data.get("runtime")
                if isinstance(raw, dict):
                    runtime = raw.get("type")
                elif isinstance(raw, str):
                    runtime = raw
            legacy_direct = not (self.plugin_dir / str(data.get("id") or path.stem) / "adapter.py").is_file()
            integration = str(
                data.get("integration")
                or (
                    "direct"
                    if runtime in ("web_service", "external_api")
                    and data.get("baseUrl")
                    and legacy_direct
                    else "adapter"
                )
            )
            if (
                runtime in ("web_service", "external_api")
                and integration == "direct"
                and data.get("baseUrl")
            ):
                ids.append(str(data.get("id") or path.stem))
        return ids

    def _sync(self) -> None:
        seen: set[str] = set()
        for entry in self.scan():
            adapter_id = entry.name
            seen.add(adapter_id)
            proc = self._adapters.get(adapter_id)
            if proc is None or proc.dir != entry:
                proc = AdapterProcess(self, self.adapter_meta(adapter_id), entry)
                self._adapters[adapter_id] = proc
            else:
                meta = self.adapter_meta(adapter_id)
                # 保留进程/上次刷新的快照，但把平台侧启停覆盖合并上去
                live = proc.meta.get("skills") or []
                if live:
                    cfg = self.adapter_config(adapter_id)
                    overrides = cfg.get("skillOverrides") or {}
                    meta["skills"] = apply_overrides(
                        live, overrides if isinstance(overrides, dict) else {}
                    )
                    meta["syncedAt"] = proc.meta.get("syncedAt") or meta.get("syncedAt") or ""
                proc.meta = meta

        # 懒加载：默认所有 adapter 都是 stopped，只有用户/Agent 调用时才启动。
        # 需要认领上次遗留的进程时，设置 SKILLHUB_ADOPT_ORPHANS=1。
        if not self._orphan_checked:
            self._orphan_checked = True
            if os.environ.get("SKILLHUB_ADOPT_ORPHANS") == "1":
                now_ts = time.time()
                self._recently_stopped = {
                    k: v for k, v in self._recently_stopped.items()
                    if now_ts - v < 60
                }
                for adapter_id in list(self._adapters):
                    if adapter_id in self._recently_stopped:
                        continue
                    proc = self._adapters[adapter_id]
                    if proc.status == "stopped" and proc._proc is None:
                        pid = self._find_orphan_pid(adapter_id)
                        if pid:
                            proc.status = "ready"
                            proc.pid = pid
                            proc.started_at = _now()
                            proc.last_error = ""
                            port = self._probe_adapter_port(adapter_id)
                            if port:
                                proc.port = port

        # Web 接入：没有 plugin 目录，靠 config 记录里的 baseUrl
        for web_id in self._web_adapter_ids():
            seen.add(web_id)
            meta = self.adapter_meta(web_id)
            proc = self._adapters.get(web_id)
            if proc is None:
                self._adapters[web_id] = AdapterProcess(self, meta, self.plugin_dir / web_id)
            else:
                proc.update_meta(meta)

        for adapter_id in list(self._adapters):
            if adapter_id not in seen:
                try:
                    self._adapters[adapter_id].stop()
                finally:
                    self._adapters.pop(adapter_id, None)

    def _find_orphan_pid(self, adapter_id: str) -> int | None:
        """查找上次 Controller 启动的 adapter 孤儿进程（Windows）。"""
        import subprocess
        try:
            result = subprocess.run(
                [
                    "wmic", "process", "where",
                    f"CommandLine like '%--adapter-dir%{adapter_id}%'",
                    "get", "ProcessId", "/value",
                ],
                capture_output=True, text=True, timeout=5,
            )
            for line in result.stdout.splitlines():
                line = line.strip()
                if line.startswith("ProcessId="):
                    return int(line.split("=", 1)[1].strip())
        except Exception:
            pass
        return None

    def _probe_adapter_port(self, adapter_id: str) -> int | None:
        """尝试探测孤儿 adapter 的端口（通过 /v1/skills 握手）。"""
        import socket
        # 扫描常见端口范围
        for port in range(8300, 8400):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    # 尝试握手
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/v1/skills",
                        method="GET",
                    )
                    with urllib.request.urlopen(req, timeout=1) as resp:
                        data = json.loads(resp.read())
                        if isinstance(data, dict) and "skills" in data:
                            return port
            except Exception:
                continue
        return None

    def adapters(self) -> list[dict]:
        with self._lock:
            self._sync()
            return [proc.snapshot() for proc in self._adapters.values()]

    # ───────────────── Web 心跳 ─────────────────

    def check_web_adapters(self) -> dict[str, str]:
        """探测所有 web adapter 的 /health，更新 status（ready=在线 / stopped=离线）。

        前端、Agent、外部工具都能通过 adapters 列表看到结果。
        """
        results: dict[str, str] = {}
        with self._lock:
            self._sync()
            procs = [
                proc for proc in self._adapters.values() if getattr(proc, "is_web", False)
            ]
        for proc in procs:
            try:
                payload = proc._web_get("/health", timeout=3)
                online = bool(payload.get("ok", True))
            except Exception:  # noqa: BLE001
                online = False
            proc.status = "ready" if online else "stopped"
            if online:
                proc.sdk_version = str(payload.get("sdk_version") or proc.sdk_version or "")
                if not proc.started_at:
                    proc.started_at = _now()
            else:
                proc.started_at = None
                proc.last_error = "Web 服务离线（健康检查失败）"
            results[proc.id] = proc.status
        return results

    def get(self, adapter_id: str) -> AdapterProcess:
        with self._lock:
            self._sync()
            proc = self._adapters.get(adapter_id)
        if proc is None:
            raise ManagerError(f"未找到 Adapter：{adapter_id}（检查 plugin/{adapter_id}/adapter.py）")
        return proc

    def start(self, adapter_id: str) -> dict:
        return self.get(adapter_id).start(wait_ready=True)

    def stop(self, adapter_id: str) -> dict:
        result = self.get(adapter_id).stop()
        # 记录停止时间，孤儿检测跳过最近停止的 adapter
        self._recently_stopped[adapter_id] = time.time()
        return result

    def refresh(self, adapter_id: str) -> dict:
        return self.get(adapter_id).refresh()

    def stop_all(self) -> None:
        with self._lock:
            procs = list(self._adapters.values())
        for proc in procs:
            try:
                proc.stop()
            except Exception:  # noqa: BLE001
                pass

    def skills(self, adapter_id: str) -> list[dict]:
        return self.get(adapter_id).fetch_skills()

    def logs(self, adapter_id: str, tail: int = 200) -> list[dict]:
        return self.get(adapter_id).logs(tail)

    # ───────────────── 调用与任务 ─────────────────

    def _resolve_params(self, adapter_id: str, params: dict) -> dict:
        """相对路径解析成工作区绝对路径。

        Skill 和 Controller 是同一台机器、同一用户，完全可以直接访问任意路径；
        传绝对路径最稳，避免 adapter 进程 cwd（plugin/<id>）带来的相对路径歧义。
        解析不出来的保持原样（字面量、文件不存在等情形原样透传）。
        """
        root = self.get(adapter_id).workspace.root
        resolved: dict = {}
        for key, value in params.items():
            if isinstance(value, str) and not Path(value).is_absolute():
                candidate = (root / value).resolve()
                if candidate.is_file():
                    resolved[key] = str(candidate)
                    continue
            resolved[key] = value
        return resolved

    def _write_request_log(self, adapter_id: str, request_id: str, logs: list[dict]) -> None:
        """把本次调用的进程输出写成 logs/<request_id>.log（与任务 id 一一对应）。

        总日志 adapter.log 保留进程级事件（启动/就绪/回收/崩溃诊断），
        这里只放一次调用的输出，方便按请求名直接定位文件。
        """
        if not request_id:
            return
        log_dir = self.plugin_dir / adapter_id / "logs"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            path = log_dir / f"{request_id}.log"
            with path.open("w", encoding="utf-8") as fh:
                if logs:
                    for row in logs:
                        fh.write(f"{row.get('time')} [{row.get('source') or 'OUT'}] {row.get('message')}\n")
                else:
                    fh.write(f"{_now()} [SYS] 本次调用没有进程输出\n")
        except OSError:
            pass

    def _queue_for(self, adapter_id: str) -> AdapterQueue:
        """该 adapter 的执行队列（容量取 adapter 配置的 max_concurrency）。"""
        with self._lock:
            queue = self._queues.get(adapter_id)
            if queue is None:
                limits = (self.adapter_config(adapter_id) or {}).get("limits") or {}
                limit = int(limits.get("max_concurrency") or 1)
                queue = AdapterQueue(limit)
                self._queues[adapter_id] = queue
            return queue

    def queue_snapshot(self) -> dict:
        with self._lock:
            queues = dict(self._queues)
        return {adapter_id: queue.snapshot() for adapter_id, queue in queues.items()}

    def skill_meta(self, adapter_id: str, skill_id: str) -> dict:
        """读某个 skill 的元数据（mode/cancellable/queue_enabled）。

        快照里没有（adapter 还没启动过）就先拉一次，否则拿不到 mode。
        """
        proc = self.get(adapter_id)
        for item in proc.live_skills or proc.meta.get("skills") or []:
            if str(item.get("id")) == skill_id:
                return item
        try:
            for item in proc.fetch_skills():
                if str(item.get("id")) == skill_id:
                    return item
        except Exception:  # noqa: BLE001
            pass
        return {}

    def invoke(
        self,
        adapter_id: str,
        skill_id: str,
        params: dict,
        source: str = "ui",
        wait: bool = True,
        request_id: str = "",
        ctx: dict | None = None,
    ) -> dict:
        """执行 Skill。

        wait=False 时立即返回 task（status=pending/running），后台线程继续跑，
        由轮询或回调拿结果；`mode="async"` 的 skill 由调用方决定是否等待。
        """
        proc = self.get(adapter_id)
        params = self._resolve_params(adapter_id, params)
        task_id = request_id or f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
        created_at = _now()

        if not wait:
            task = {
                "id": task_id,
                "adapterId": adapter_id,
                "skillId": skill_id,
                "status": "pending",
                "params": params,
                "data": None,
                "durationMs": None,
                "createdAt": created_at,
                "finishedAt": None,
                "elapsedMs": 0,
                "error": None,
                "source": source,
                "async": True,
            }
            with self._lock:
                self.tasks.appendleft(task)
            self._persist_task(task)
            threading.Thread(
                target=self._run_task_guarded,
                args=(adapter_id, skill_id, params, source, task_id, created_at, ctx),
                name=f"task-{task_id}",
                daemon=True,
            ).start()
            return {"task": task, "envelope": None, "warnings": []}

        return self._run_task(adapter_id, skill_id, params, source, task_id, created_at, ctx)

    def _run_task_guarded(
        self, adapter_id, skill_id, params, source, task_id, created_at, ctx=None
    ) -> None:
        """后台线程入口：异常也要落一条失败记录，不能静默消失。"""
        try:
            self._run_task(adapter_id, skill_id, params, source, task_id, created_at, ctx)
        except Exception as exc:  # noqa: BLE001
            task = {
                "id": task_id,
                "adapterId": adapter_id,
                "skillId": skill_id,
                "status": "failed",
                "params": params,
                "data": None,
                "durationMs": None,
                "createdAt": created_at,
                "finishedAt": _now(),
                "elapsedMs": None,
                "error": f"后台执行异常：{exc}",
                "source": source,
                "async": True,
            }
            with self._lock:
                self.tasks.appendleft(task)
            self._persist_task(task)

    def _run_task(
        self, adapter_id, skill_id, params, source, task_id, created_at, ctx=None
    ) -> dict:
        proc = self.get(adapter_id)
        queue = self._queue_for(adapter_id)
        cancel = threading.Event()
        with self._lock:
            self._inflight[task_id] = {
                "id": task_id,
                "adapterId": adapter_id,
                "skillId": skill_id,
                "source": source,
                "startedAt": created_at,
                "cancel": cancel,
            }
            self._cancel_flags[task_id] = cancel

        queued_at = time.time()
        queue.enqueue(task_id)
        acquired = queue.acquire(task_id)
        queue_ms = int((time.time() - queued_at) * 1000)
        if not acquired:
            with self._lock:
                self._inflight.pop(task_id, None)
                self._cancel_flags.pop(task_id, None)
            task = {
                "id": task_id,
                "adapterId": adapter_id,
                "skillId": skill_id,
                "status": "cancelled",
                "params": params,
                "data": None,
                "durationMs": queue_ms,
                "createdAt": created_at,
                "finishedAt": _now(),
                "elapsedMs": queue_ms,
                "error": "排队中被取消",
                "source": source,
                "async": False,
            }
            with self._lock:
                self.tasks.appendleft(task)
            self._persist_task(task)
            return {"task": task, "envelope": None, "warnings": []}

        started = time.time()
        # 拿到槽位：把 pending 更新成 running，前端能看到「排队结束、开始执行」
        running_task = {
            "id": task_id,
            "adapterId": adapter_id,
            "skillId": skill_id,
            "status": "running",
            "params": params,
            "data": None,
            "durationMs": None,
            "createdAt": created_at,
            "startedAt": _now(),
            "finishedAt": None,
            "elapsedMs": 0,
            "queueMs": queue_ms,
            "error": None,
            "source": source,
            "async": False,
        }
        with self._lock:
            self.tasks.appendleft(running_task)
        self._persist_task(running_task)

        before_ids = {id(entry) for entry in proc.logs(tail=400)}
        envelope = None
        try:
            envelope = proc.call(skill_id, params, request_id=task_id, ctx=ctx)
        finally:
            queue.release(task_id)
            with self._lock:
                self._inflight.pop(task_id, None)
                self._cancel_flags.pop(task_id, None)

        envelope = envelope or {}
        cancelled = cancel.is_set()
        success = bool(envelope.get("success")) and not cancelled
        meta = envelope.get("metadata") or {}
        task = {
            "id": task_id,
            "adapterId": adapter_id,
            "skillId": skill_id,
            "status": "cancelled" if cancelled else ("success" if success else "failed"),
            "params": params,
            "data": envelope.get("data"),  # 取消也保留结果，便于排查
            "durationMs": meta.get("duration_ms"),
            "createdAt": created_at,
            "finishedAt": _now(),
            "elapsedMs": int((time.time() - started) * 1000),
            "queueMs": queue_ms,
            "error": "任务已取消" if cancelled else (envelope.get("error") or {}).get("message"),
            "source": source,
            "async": False,
            "logs": _capture_logs(proc, before_ids),
        }
        with self._lock:
            self.tasks.appendleft(task)
        self._persist_task(task)
        # 请求级日志：logs/<request_id>.log，文件名与任务 id 一致
        self._write_request_log(adapter_id, task_id, task.get("logs") or [])
        # 只累计本次请求目录的大小，避免每次调用都全盘重扫
        proc.add_workspace_delta(task_id)

        warnings: list[str] = []
        quota_mb = self.effective_quota_mb(adapter_id)
        if quota_mb > 0:
            used = proc.workspace_usage()
            if used > quota_mb * 1024 * 1024:
                warnings.append(
                    f"工作区已用 {used / 1024 / 1024:.0f} MB，"
                    f"超过配额 {quota_mb} MB，建议清理"
                )
        return {"task": task, "envelope": envelope, "warnings": warnings}

    def cancel_task(self, task_id: str, force: bool = False) -> dict:
        """取消任务：排队中直接出队；执行中置标记并通知 adapter；force 则杀进程。"""
        queue_hit = False
        with self._lock:
            item = self._inflight.get(task_id)
            flags = self._cancel_flags.get(task_id)
            child_id = self._composite_current.get(task_id) or ""
        # 组合任务：置标记，并把取消传播给当前正在执行的步骤
        if flags is not None and item is None:
            flags.set()
            child = self.cancel_task(child_id, force=force) if child_id else {"ok": False}
            if force and child.get("adapterId"):
                return {"ok": True, "mode": "killed", "adapterId": child["adapterId"]}
            return {
                "ok": True,
                "mode": "composite-signalled",
                "currentStep": child_id,
                "stepCancelled": bool(child.get("ok")),
            }
        if item is not None:
            adapter_id = str(item.get("adapterId") or "")
            queue_hit = self._queue_for(adapter_id).cancel_waiting(task_id)
            if flags is not None:
                flags.set()
            if force:
                proc = self._adapters.get(adapter_id)
                if proc is not None:
                    proc._terminate()
                    return {"ok": True, "mode": "killed", "adapterId": adapter_id}
            # 通知 adapter 走协作取消（skill 检查 ctx.check_cancelled()）
            proc = self._adapters.get(adapter_id)
            if proc is not None and not queue_hit:
                try:
                    proc.post("/v1/cancel", {"request_id": task_id}, timeout=2)
                except Exception:  # noqa: BLE001
                    pass
            return {"ok": True, "mode": "dequeued" if queue_hit else "signalled", "adapterId": adapter_id}

        # 不在执行中：已经是历史任务
        task = self.task_by_id(task_id)
        if task is None:
            return {"ok": False, "error": f"任务不存在：{task_id}"}
        if task.get("status") in ("pending", "running"):
            patched = {
                **task,
                "status": "cancelled",
                "finishedAt": _now(),
                "error": "任务已取消",
            }
            self._persist_task(patched)
            with self._lock:
                self.tasks.appendleft(patched)
            return {"ok": True, "mode": "marked"}
        return {"ok": False, "error": f"任务已结束（{task.get('status')}），无法取消"}

    def retry_task(self, task_id: str) -> dict:
        """用原参数重跑一次，结果记为新任务；原任务保留。"""
        task = self.task_by_id(task_id)
        if task is None:
            return {"ok": False, "error": f"任务不存在：{task_id}"}
        params = task.get("params") or {}
        if task.get("type") == "composite":
            return {"ok": False, "error": "组合任务请从 Skill 详情重新发起"}
        adapter_id = str(task.get("adapterId") or "")
        skill_id = str(task.get("skillId") or "")
        if not adapter_id or not skill_id:
            return {"ok": False, "error": "任务缺少 adapter/skill 信息，无法重跑"}
        result = self.invoke(adapter_id, skill_id, dict(params), source="retry")
        return {"ok": True, "task": result["task"]}

    def _mark_interrupted_tasks(self) -> list[str]:
        """上次进程中断遗留的 pending/running 记录 → 标 failed，供前端提示用户重跑。"""
        repaired: list[str] = []
        for task in self.all_tasks():
            if task.get("status") not in ("pending", "running"):
                continue
            patched = {
                **task,
                "status": "failed",
                "finishedAt": _now(),
                "error": "Controller 重启，任务被中断",
                "interrupted": True,
            }
            self._persist_task(patched)
            repaired.append(str(task.get("id") or ""))
        return repaired

    def running_tasks(self) -> list[dict]:
        """正在执行的调用（耗时中的请求）。"""
        with self._lock:
            items = list(self._inflight.values())
        now = time.time()
        for item in items:
            try:
                started = time.mktime(time.strptime(item["startedAt"][:19], "%Y-%m-%dT%H:%M:%S"))
                item["elapsedMs"] = int((now - started) * 1000)
            except (ValueError, KeyError):
                item["elapsedMs"] = None
        return items

    def task_summary(self) -> dict:
        """任务概览：执行中 / 总数 / 失败数（含历史记录）。"""
        with self._lock:
            running = len(self._inflight)
        recent = self.all_tasks()
        return {
            "running": running,
            "total": len(recent),
            "failed": sum(1 for t in recent if t.get("status") == "failed"),
            "success": sum(1 for t in recent if t.get("status") == "success"),
        }

    def _task_day(self, task: dict) -> str:
        """任务归档到哪一天：只看创建时间。

        用结束时间归档会让跨零点的任务落到第二天，而界面是按天取文件，
        只选开始那天就查不到这条记录。
        """
        stamp = str(task.get("createdAt") or task.get("finishedAt") or "")
        day = stamp[:10]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            return day
        return time.strftime("%Y-%m-%d")

    def _persist_task(self, task: dict) -> bool:
        """追加一条任务记录（同 id 后写入的覆盖前面的）。"""
        try:
            self.tasks_dir.mkdir(parents=True, exist_ok=True)
            path = self.tasks_dir / f"tasks-{self._task_day(task)}.jsonl"
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(task, ensure_ascii=False) + "\n")
        except OSError:
            return False
        # 统计缓存失效：下次查询概览时重算（Dashboard 已不轮询，重算频率很低）
        with self._lock:
            self._task_stats = None
        return True

    def _migrate_tasks(self) -> None:
        """把旧的单文件 tasks.jsonl 按日期拆成 tasks/tasks-YYYY-MM-DD.jsonl。"""
        legacy = self.data_dir / "tasks.jsonl"
        if not legacy.is_file():
            return
        try:
            lines = legacy.read_text("utf-8").splitlines()
        except OSError:
            return
        try:
            self.tasks_dir.mkdir(parents=True, exist_ok=True)
            buckets: dict[str, list[str]] = {}
            for line in lines:
                if not line.strip():
                    continue
                try:
                    task = json.loads(line)
                except ValueError:
                    continue
                buckets.setdefault(self._task_day(task), []).append(line)
            for day, items in buckets.items():
                with (self.tasks_dir / f"tasks-{day}.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write("\n".join(items) + "\n")
            legacy.rename(legacy.with_name("tasks.jsonl.migrated"))
        except OSError:
            pass

    def cleanup_tasks(self, days: int) -> int:
        """删除早于保留期的任务日志，返回删除的文件数。

        顺带清理同保留期的运行日志：`logs/adapter-YYYY-MM-DD.log`
        和请求级 `logs/<request_id>.log`（按修改时间判断），避免无限增长。
        """
        if days <= 0:
            return 0
        cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
        cutoff_ts = time.time() - days * 86400
        removed = 0
        if self.tasks_dir.is_dir():
            for path in self.tasks_dir.glob("tasks-*.jsonl"):
                day = path.stem.replace("tasks-", "")
                if day < cutoff:
                    try:
                        path.unlink()
                        removed += 1
                    except OSError:
                        pass

        if self.plugin_dir.is_dir():
            for path in self.plugin_dir.glob("*/logs/*.log"):
                try:
                    if path.name == "adapter.log":  # 历史遗留文件，不再写入也不动它
                        continue
                    if path.stat().st_mtime < cutoff_ts:
                        path.unlink()
                except OSError:
                    pass
        with self._lock:
            self._task_stats = None
        return removed

    def adapter_for_skill(self, skill_key: str) -> str | None:
        """根据单点 Skill 的 key 找到拥有它的 adapter id（必要时启动 adapter 读取 Skill）。"""
        with self._lock:
            self._sync()
            for adapter_id, proc in self._adapters.items():
                if any(str(m.get("id")) == skill_key for m in proc.meta.get("skills") or []):
                    return adapter_id
            # 快照可能还没读（如 adapter 未启动过）：逐个读取一次
            for adapter_id, proc in list(self._adapters.items()):
                try:
                    skills = proc.fetch_skills()
                except Exception:  # noqa: BLE001
                    continue
                if any(str(m.get("id")) == skill_key for m in skills):
                    return adapter_id
        return None

    def invoke_composite(self, skill: dict, params: dict, wait: bool = True) -> dict:
        """组合 Skill：顺序调用各步骤，返回映射后的 data。

        无论成功失败都写一条组合任务记录（只含链路 steps，
        各步骤的日志留在对应子任务里，按 taskId 关联）。
        组合整体天然异步：wait=False 时立即返回任务，后台执行。
        """
        payload = dict(params or {})
        request_id = payload.pop("__request_id__", f"req_{int(time.time() * 1000)}")
        skill_map = payload.pop("__skill_map__", {}) or {}
        created_at = _now()

        if not wait:
            task = {
                "id": request_id,
                "type": "composite",
                "adapterId": "",
                "skillId": skill.get("key") or skill.get("id"),
                "status": "pending",
                "params": payload,
                "data": None,
                "durationMs": None,
                "createdAt": created_at,
                "finishedAt": None,
                "elapsedMs": 0,
                "error": None,
                "source": "composite",
                "steps": [],
            }
            with self._lock:
                self.tasks.appendleft(task)
            self._persist_task(task)
            threading.Thread(
                target=self._run_composite_task,
                args=(skill, payload, request_id, created_at, skill_map),
                name=f"composite-{request_id}",
                daemon=True,
            ).start()
            return {"task": task, "envelope": None}

        return self._run_composite_task(skill, payload, request_id, created_at, skill_map)

    def _run_composite_task(
        self,
        skill: dict,
        payload: dict,
        request_id: str,
        created_at: str,
        skill_map: dict,
    ) -> dict:
        """执行一次组合（同步/后台共用）：边跑边 upsert，结束后触发回调。"""
        from .composite import CompositeCancelled, run_composite

        started = time.time()
        trace: list[dict] = []
        results: list[dict] = []
        data = None
        error: str | None = None
        cancelled = False
        last_emit = 0.0

        cancel = threading.Event()
        with self._lock:
            self._cancel_flags[request_id] = cancel
            self._composite_current[request_id] = ""

        def emit_step(current: list[dict]) -> None:
            """每步后写一条 running 记录（节流 0.5s，避免刷爆任务文件）。"""
            nonlocal last_emit
            # 记录当前子任务，取消时向下传播
            current_task_id = str((current[-1] or {}).get("taskId") or "") if current else ""
            with self._lock:
                self._composite_current[request_id] = current_task_id
            now = time.time()
            if now - last_emit < 0.5:
                return
            last_emit = now
            self._upsert_composite(
                skill, payload, request_id, created_at, started, current, None, None, "running"
            )

        try:
            data = run_composite(
                self,
                skill,
                payload,
                request_id,
                skill_map,
                trace=trace,
                results=results,
                on_step=emit_step,
                should_stop=cancel.is_set,
            )
        except CompositeCancelled:
            cancelled = True
        except ManagerError as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001
            error = f"组合执行异常：{exc}"
        finally:
            with self._lock:
                self._cancel_flags.pop(request_id, None)
                self._composite_current.pop(request_id, None)

        callbacks = None
        if not cancelled:
            callbacks = self._run_composite_callbacks(skill, request_id, trace, results, error)
        task = self._persist_composite_task(
            skill,
            payload,
            request_id,
            created_at,
            started,
            trace,
            data,
            "组合任务已取消" if cancelled else error,
            callbacks,
            status="cancelled" if cancelled else ("success" if error is None else "failed"),
        )

        success = error is None and not cancelled
        envelope = {
            "success": success,
            "request_id": request_id,
            "adapter_id": "",
            "skill_id": task["skillId"],
            "data": data,
            "error": None if success else {
                "code": "TASK_CANCELLED" if cancelled else "EXECUTION_FAILED",
                "message": "组合任务已取消" if cancelled else error,
            },
            "metadata": {"duration_ms": task["durationMs"], "composite": True},
        }
        return {"task": task, "envelope": envelope}

    def _upsert_composite(
        self,
        skill: dict,
        payload: dict,
        request_id: str,
        created_at: str,
        started: float,
        trace: list[dict],
        data: Any,
        error: str | None,
        status: str,
    ) -> dict:
        elapsed_ms = int((time.time() - started) * 1000)
        task = {
            "id": request_id,
            "type": "composite",
            "adapterId": "",
            "skillId": skill.get("key") or skill.get("id"),
            "status": status,
            "params": payload,
            "data": data,
            "durationMs": elapsed_ms if status != "running" else None,
            "createdAt": created_at,
            "finishedAt": None if status == "running" else _now(),
            "elapsedMs": elapsed_ms,
            "error": error,
            "source": "composite",
            "steps": [dict(item) for item in trace],
        }
        with self._lock:
            self.tasks.appendleft(task)
        self._persist_task(task)
        return task

    def _persist_composite_task(
        self,
        skill: dict,
        payload: dict,
        request_id: str,
        created_at: str,
        started: float,
        trace: list[dict],
        data: Any,
        error: str | None,
        callbacks: list[dict] | None = None,
        status: str = "",
    ) -> dict:
        task = self._upsert_composite(
            skill,
            payload,
            request_id,
            created_at,
            started,
            trace,
            data,
            error,
            status or ("success" if error is None else "failed"),
        )
        if callbacks is not None:
            task["callbacks"] = callbacks
            with self._lock:
                self.tasks.appendleft(task)
            self._persist_task(task)
        return task

    def _run_composite_callbacks(
        self,
        skill: dict,
        request_id: str,
        trace: list[dict],
        results: list[dict],
        error: str | None,
    ) -> list[dict]:
        """按结束节点的配置依次触发回调；首个失败即终止，不影响任务状态。"""
        config = skill.get("callbacks") or {}
        kind = "on_complete" if error is None else "on_error"
        entries = config.get(kind) or []
        if not entries:
            return []

        ctx = {"request_id": request_id, "res": list(results), "vars": {}}
        records: list[dict] = []
        stopped = False
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            skill_key = str(entry.get("skillId") or "")
            name = str(entry.get("name") or kind)
            record = {"skillId": skill_key, "name": name, "status": "pending", "durationMs": None}
            if stopped:
                record["status"] = "skipped"
                records.append(record)
                continue

            started = time.time()
            adapter_id = self.adapter_for_skill(skill_key)
            if not adapter_id:
                record.update(status="failed", error=f"找不到 Adapter：{skill_key}")
                stopped = True
                records.append(record)
                continue
            try:
                response = self.get(adapter_id).post(
                    "/v1/callbacks/invoke",
                    {"skill_id": skill_key, "kind": name, "ctx": ctx},
                    timeout=35,
                )
                if response.get("ok"):
                    record["status"] = "success"
                else:
                    record.update(status="failed", error=str(response.get("error") or "未知错误"))
                    stopped = True
            except Exception as exc:  # noqa: BLE001
                record.update(status="failed", error=str(exc))
                stopped = True
            record["durationMs"] = int((time.time() - started) * 1000)
            records.append(record)
        return records

    def _read_task_file(self, day: str) -> list[dict]:
        """读某一天的任务文件；文件不存在或整行损坏都不抛错。"""
        path = self.tasks_dir / f"tasks-{day}.jsonl"
        if not path.is_file():
            return []
        try:
            lines = path.read_text("utf-8").splitlines()
        except OSError:
            return []
        items: list[dict] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                task = json.loads(line)
            except ValueError:
                continue  # 写到一半被截断的行，跳过就好
            if isinstance(task, dict):
                items.append(task)
        return items

    @staticmethod
    def _task_sort_key(task: dict) -> tuple[str, str]:
        stamp = str(task.get("createdAt") or task.get("finishedAt") or "")
        return stamp, str(task.get("id") or "")

    def tasks_of_day(self, day: str = "") -> list[dict]:
        """某一天的任务记录（按创建时间倒序）。day 为空表示今天。

        一天只读一个文件，不存在跨文件合并的问题；内存里还没落盘的
        记录按同样的归档口径并进来。
        """
        day = day or time.strftime("%Y-%m-%d")
        if len(day) != 10 or day[4] != "-" or day[7] != "-":
            raise ManagerError(f"日期格式应为 YYYY-MM-DD：{day}")

        with self._lock:
            memory = [t for t in self.tasks if self._task_day(t) == day]

        # 同 id 追加（upsert）：后写入的覆盖前面的，内存里的是最新状态
        merged: dict[str, dict] = {}
        for task in self._read_task_file(day):
            merged[str(task.get("id"))] = task
        # deque 左边最新，按时间正序覆盖 → 最新的赢
        for task in reversed(memory):
            merged[str(task.get("id"))] = task
        items = list(merged.values())
        items.sort(key=self._task_sort_key, reverse=True)
        return items

    def task_by_id(self, task_id: str) -> dict | None:
        """按 id 找任务：先看内存，再按天从新到旧扫文件（步骤可能跨天）。"""
        if not task_id:
            return None
        with self._lock:
            for task in self.tasks:
                if str(task.get("id")) == task_id:
                    return task
        if self.tasks_dir.is_dir():
            for path in sorted(self.tasks_dir.glob("tasks-*.jsonl"), reverse=True):
                for task in reversed(self._read_task_file(path.stem.replace("tasks-", ""))):
                    if str(task.get("id")) == task_id:
                        return task
        return None

    def all_tasks(self) -> list[dict]:
        """全部历史任务（去重），供概览统计使用。"""
        with self._lock:
            memory = list(self.tasks)

        # 同 id 后者覆盖：文件按天升序读，内存里的最新
        merged: dict[str, dict] = {}
        if self.tasks_dir.is_dir():
            for path in sorted(self.tasks_dir.glob("tasks-*.jsonl")):
                for task in self._read_task_file(path.stem.replace("tasks-", "")):
                    merged[str(task.get("id"))] = task
        for task in reversed(memory):
            merged[str(task.get("id"))] = task
        return list(merged.values())