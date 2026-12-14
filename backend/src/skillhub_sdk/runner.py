"""Adapter 侧运行时：导入 adapter.py、收集 @skill、暴露本机 HTTP。

由 Controller 启动，用户不需要写任何启动代码：

    python -m skillhub_sdk.runner --adapter-dir plugin/xxx --port 0

生命周期：绑定端口 → 打印握手行 → 后台执行 @startup（health=warming）
→ 接收请求 → 空闲超时 / 父进程退出 / 收到 shutdown 时退出。
"""
from __future__ import annotations

import argparse
import asyncio
import hmac
import importlib.util
import json
import logging
import os
import re
import signal
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from .base import BaseAdapter
from .context import Cancelled, SkillContext
from .decorators import FunctionAdapter, collect
# Controller 启动时通过环境变量注入；手动运行时为空（不校验，方便调试）
ADAPTER_TOKEN = os.environ.get("SKILLHUB_ADAPTER_TOKEN", "")


def _authorized(headers: dict[str, str]) -> bool:
    """校验 X-SkillHub-Token；未配置令牌时放行。"""
    if not ADAPTER_TOKEN:
        return True
    provided = headers.get("x-skillhub-token") or ""
    return hmac.compare_digest(provided, ADAPTER_TOKEN)


from .protocol import (
    Codes,
    SkillError,
    apply_defaults,
    check_params,
    fail,
    ok,
)

log = logging.getLogger("skillhub.adapter")

MAX_BODY = 8 * 1024 * 1024
QUEUE_WAIT_SECONDS = 30
REASONS = {
    200: "OK",
    400: "Bad Request",
    404: "Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
}


class AdapterServer:
    def __init__(self, adapter: BaseAdapter, meta: dict, args: argparse.Namespace) -> None:
        self.adapter = adapter
        self.meta = meta
        self.args = args
        self.skills: list[dict] = []
        self.skill_map: dict[str, dict] = {}
        self.stop_event = asyncio.Event()
        self._sem = asyncio.Semaphore(max(1, int(args.max_concurrency or 1)))
        self._active = 0
        self._last_activity = time.monotonic()
        self._started_at = time.monotonic()
        # 正在执行的请求：request_id -> SkillContext（供 /v1/cancel 置位清标记）
        self._contexts: dict[str, Any] = {}

    # ───────────────────── 初始化 ─────────────────────

    async def initialize(self) -> None:
        log.info("初始化开始：adapter=%s", self.adapter.id)
        try:
            await self.adapter.initialize(self.adapter.config)
            skills = await self.adapter.list_skills()
            self.skills = [s for s in skills if isinstance(s, dict)]
            # 把已实现的生命周期回调带进元数据，界面据此列出可选回调
            for item in self.skills:
                item["callbacks"] = self.adapter.list_callbacks(str(item.get("id")))
            self.skill_map = {str(s.get("id")): s for s in self.skills}
            if self.adapter.runtime_state == "warming":
                self.adapter.mark_runtime_ready("initialized")
            log.info("已就绪：adapter=%s skills=%s", self.adapter.id, list(self.skill_map))
        except Exception as exc:  # noqa: BLE001
            log.exception("adapter 初始化失败")
            self.adapter.mark_runtime_error(str(exc))

    async def idle_loop(self) -> None:
        while not self.stop_event.is_set():
            await asyncio.sleep(5)
            if self.args.idle_timeout <= 0 or self._active:
                continue
            if time.monotonic() - self._last_activity >= self.args.idle_timeout:
                log.info("空闲 %ss，adapter 退出", self.args.idle_timeout)
                self.stop_event.set()
                return

    # ───────────────────── HTTP ─────────────────────

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            method, target, body, headers = await asyncio.wait_for(
                self._read_request(reader), timeout=15
            )
            if not _authorized(headers):
                await self._send(writer, 401, {"ok": False, "error": "未授权（401）"})
                self._last_activity = time.monotonic()
                return
            status, payload = await self.dispatch(method, target, body)
        except asyncio.IncompleteReadError:
            return
        except Exception:  # noqa: BLE001
            log.exception("请求处理异常")
            status, payload = 500, {"ok": False, "error": "internal error"}
        await self._send(writer, status, payload)
        self._last_activity = time.monotonic()

    async def _read_request(
        self, reader: asyncio.StreamReader
    ) -> tuple[str, str, bytes, dict[str, str]]:
        raw = await reader.readuntil(b"\r\n\r\n")
        head = raw.decode("latin-1")
        lines = head.split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 2:
            raise ValueError("bad request line")
        method, target = parts[0].upper(), parts[1]

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if not line:
                continue
            key, _, value = line.partition(":")
            headers[key.strip().lower()] = value.strip()

        try:
            length = int(headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length < 0 or length > MAX_BODY:
            raise ValueError("body too large")
        body = await reader.readexactly(length) if length else b""
        return method, target, body, headers

    async def _send(self, writer: asyncio.StreamWriter, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        header = (
            f"HTTP/1.1 {status} {REASONS.get(status, 'OK')}\r\n"
            "Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n"
        ).encode("latin-1")
        try:
            writer.write(header + body)
            await writer.drain()
        except (ConnectionError, RuntimeError):
            pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass

    # ───────────────────── 路由 ─────────────────────

    async def dispatch(self, method: str, target: str, body: bytes) -> tuple[int, dict]:
        path = target.split("?", 1)[0].rstrip("/") or "/"

        if method == "GET" and path == "/v1/health":
            return 200, self.health()
        if method == "GET" and path == "/v1/metadata":
            return 200, self.metadata()
        if method == "GET" and path == "/v1/skills":
            return 200, {"adapter_id": self.adapter.id, "skills": self.skills}
        if method == "POST" and path == "/v1/shutdown":
            self.stop_event.set()
            return 200, {"ok": True}
        if method == "POST" and path == "/v1/cancel":
            try:
                req = self._json_body(body)
            except (ValueError, UnicodeDecodeError):
                return 400, {"ok": False, "error": "请求体不是合法 JSON"}
            request_id = str(req.get("request_id") or "")
            ctx = self._contexts.get(request_id)
            if ctx is None:
                return 404, {"ok": False, "error": f"没有正在执行的请求：{request_id}"}
            ctx.cancel()
            log.info("收到取消请求 request_id=%s", request_id)
            return 200, {"ok": True, "request_id": request_id}
        if method == "POST" and path == "/v1/callbacks/invoke":
            try:
                req = self._json_body(body)
            except (ValueError, UnicodeDecodeError):
                return 400, {"ok": False, "error": "请求体不是合法 JSON"}
            return 200, await self.invoke_callback(req)
        if method == "GET" and path == "/":
            return 200, {
                "service": "skillhub-adapter",
                "adapter_id": self.adapter.id,
                "endpoints": ["/v1/health", "/v1/metadata", "/v1/skills"],
            }

        match = re.fullmatch(r"/v1/skills/([^/]+)/(validate|execute)", path)
        if match and method == "POST":
            skill_id, action = match.group(1), match.group(2)
            if action == "validate":
                return 200, await self.validate(skill_id, body)
            return 200, await self.execute(skill_id, body)

        return 404, {"ok": False, "error": f"unknown route: {method} {path}"}

    # ───────────────────── 业务 ─────────────────────

    def health(self) -> dict:
        state = self.adapter.runtime_state
        payload = {
            "ok": True,
            "adapter": {
                "id": self.adapter.id,
                "status": "ready" if state == "ready" else "starting",
                "uptime_seconds": self.adapter.uptime_seconds,
            },
            "runtime": {"state": state, "message": self.adapter.runtime_message},
            "pid": os.getpid(),
            "skills": list(self.skill_map.keys()),
            "active_requests": self._active,
        }
        return payload

    def metadata(self) -> dict:
        return {
            "ok": True,
            "id": self.adapter.id,
            "name": self.meta.get("name") or self.adapter.id,
            "version": self.meta.get("version") or "0.0.0",
            "runtime": self.meta.get("runtime") or "embedded",
            "lifecycle": self.meta.get("lifecycle") or "resident",
            "description": self.meta.get("description") or "",
            "profile": self.meta.get("profile") or {},
            "capabilities": [s.get("category") for s in self.skills if s.get("category")],
        }

    @asynccontextmanager
    async def _slot(self):
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=QUEUE_WAIT_SECONDS)
        except asyncio.TimeoutError as exc:
            raise SkillError(
                Codes.RESOURCE_EXHAUSTED, "adapter 并发已满且排队超时", retryable=True
            ) from exc
        self._active += 1
        try:
            yield
        finally:
            self._active -= 1
            self._sem.release()

    async def validate(self, skill_id: str, body: bytes) -> dict:
        request_id = self._request_id(body)
        started = time.perf_counter()
        skill = self.skill_map.get(skill_id)
        if skill is None:
            return fail(
                request_id,
                self.adapter.id,
                skill_id,
                {"code": Codes.SKILL_NOT_FOUND, "message": f"未知 Skill：{skill_id}", "details": None, "retryable": False},
                self._ms(started),
            )
        try:
            req = self._json_body(body)
            params = apply_defaults(skill, req.get("params") or {})
            check_params(skill, params)
            await self.adapter.validate(skill_id, params)
            return ok(request_id, self.adapter.id, skill_id, {"valid": True, "params": params}, self._ms(started))
        except SkillError as exc:
            return fail(request_id, self.adapter.id, skill_id, exc.to_dict(), self._ms(started))

    async def execute(self, skill_id: str, body: bytes) -> dict:
        request_id = self._request_id(body)
        started = time.perf_counter()

        skill = self.skill_map.get(skill_id)
        if skill is None:
            return fail(
                request_id,
                self.adapter.id,
                skill_id,
                {"code": Codes.SKILL_NOT_FOUND, "message": f"未知 Skill：{skill_id}", "details": None, "retryable": False},
                self._ms(started),
            )
        if skill.get("enabled") is False:
            return fail(
                request_id,
                self.adapter.id,
                skill_id,
                {"code": Codes.SKILL_DISABLED, "message": "该 Skill 已禁用", "details": None, "retryable": False},
                self._ms(started),
            )

        # 每次执行一个临时 ctx：与任务同生共死，不落盘
        ctx: SkillContext | None = None
        envelope: dict
        try:
            try:
                req = self._json_body(body)
                params = apply_defaults(skill, req.get("params") or {})
                check_params(skill, params)

                # 组合编排会带上 composite 标记与已完成步骤的返回值
                raw_ctx = req.get("ctx") or {}
                ctx = SkillContext(
                    request_id=request_id, composite=bool(raw_ctx.get("composite"))
                )
                for item in raw_ctx.get("res") or []:
                    if isinstance(item, dict):
                        ctx.add_result(
                            str(item.get("step") or ""),
                            str(item.get("skill") or ""),
                            item.get("data"),
                        )
                for key, value in (raw_ctx.get("vars") or {}).items():
                    ctx.set(str(key), value)
                self._contexts[request_id] = ctx

                if self.adapter.runtime_state == "error":
                    raise SkillError(
                        Codes.RUNTIME_NOT_READY,
                        self.adapter.runtime_message or "runtime 未就绪",
                        retryable=True,
                    )

                timeout = float(
                    (skill.get("execution") or {}).get("timeout_seconds")
                    or self.args.request_timeout
                    or 120
                )
                async with self._slot():
                    data = await asyncio.wait_for(
                        self.adapter.execute(skill_id, params, request_id, ctx),
                        timeout=timeout,
                    )
                ctx.add_result(skill_id, skill_id, data)
                log.info(
                    "execute ok skill=%s request_id=%s duration_ms=%s",
                    skill_id,
                    request_id,
                    self._ms(started),
                )
                envelope = ok(request_id, self.adapter.id, skill_id, data, self._ms(started))

            except Cancelled:
                # 协作取消：skill 在检查点主动退出，不是错误，不打 traceback
                log.info("execute 已取消 skill=%s request_id=%s", skill_id, request_id)
                envelope = fail(
                    request_id,
                    self.adapter.id,
                    skill_id,
                    {"code": "TASK_CANCELLED", "message": "任务已取消", "details": None, "retryable": False},
                    self._ms(started),
                )
            except SkillError as exc:
                log.warning("execute 失败 skill=%s code=%s msg=%s", skill_id, exc.code, exc.message)
                envelope = fail(request_id, self.adapter.id, skill_id, exc.to_dict(), self._ms(started))
            except asyncio.TimeoutError:
                log.error("execute 超时 skill=%s request_id=%s", skill_id, request_id)
                envelope = fail(
                    request_id,
                    self.adapter.id,
                    skill_id,
                    {"code": Codes.EXECUTION_TIMEOUT, "message": "执行超时", "details": None, "retryable": True},
                    self._ms(started),
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("execute 异常 skill=%s request_id=%s", skill_id, request_id)
                # 把真实异常写进响应：任务记录要能直接看到原因，而不是让人去翻日志
                detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                envelope = fail(
                    request_id,
                    self.adapter.id,
                    skill_id,
                    {"code": Codes.EXECUTION_FAILED, "message": f"执行失败：{detail}", "details": None, "retryable": False},
                    self._ms(started),
                )
        finally:
            self._contexts.pop(request_id, None)

        # 生命周期回调（快速失败，失败只记日志，不改变本次执行结果）
        if ctx is None:
            return envelope
        cancelled = ctx.cancelled
        await self._run_callbacks(
            skill_id,
            "on_cancel" if cancelled else ("on_complete" if envelope.get("success") else "on_error"),
            ctx,
        )
        return envelope

    async def _run_callbacks(self, skill_id: str, kind: str, ctx: SkillContext) -> None:
        """执行该 skill 注册的回调；首个失败即终止，不影响任务结果。"""
        try:
            await asyncio.wait_for(
                self.adapter.call_hook(skill_id, kind, ctx),
                timeout=float(self.args.callback_timeout or 30),
            )
        except asyncio.TimeoutError:
            log.error("回调超时 skill=%s kind=%s", skill_id, kind)
        except Exception:  # noqa: BLE001
            log.exception("回调失败 skill=%s kind=%s", skill_id, kind)

    async def invoke_callback(self, req: dict) -> dict:
        """组合结束节点触发某个 skill 的回调（ctx 由平台构造并传入）。"""
        skill_id = str(req.get("skill_id") or "")
        kind = str(req.get("kind") or "on_complete")
        raw_ctx = req.get("ctx") or {}
        ctx = SkillContext(request_id=str(raw_ctx.get("request_id") or ""), composite=True)
        for item in raw_ctx.get("res") or []:
            if isinstance(item, dict):
                ctx.add_result(
                    str(item.get("step") or ""),
                    str(item.get("skill") or ""),
                    item.get("data"),
                )
        for key, value in (raw_ctx.get("vars") or {}).items():
            ctx.set(str(key), value)
        try:
            await self.adapter.call_hook(skill_id, kind, ctx)
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            log.exception("组合回调失败 skill=%s kind=%s", skill_id, kind)
            detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            return {"ok": False, "error": f"回调失败：{detail}"}

    # ───────────────────── 工具 ─────────────────────

    @staticmethod
    def _json_body(body: bytes) -> dict:
        if not body:
            return {}
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise SkillError(Codes.INVALID_INPUT, "请求体不是合法 JSON") from exc
        if not isinstance(data, dict):
            raise SkillError(Codes.INVALID_INPUT, "请求体必须是 JSON 对象")
        return data

    def _request_id(self, body: bytes) -> str:
        try:
            data = json.loads(body.decode("utf-8")) if body else {}
            rid = str(data.get("request_id") or "")
        except Exception:  # noqa: BLE001
            rid = ""
        return rid or f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"

    @staticmethod
    def _ms(started: float) -> int:
        return int((time.perf_counter() - started) * 1000)


# ───────────────────────── 启动 ─────────────────────────


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="skillhub-adapter", add_help=True)
    parser.add_argument("--adapter-dir", default=".")
    parser.add_argument("--adapter-id", default="")
    parser.add_argument("--parent-pid", type=int, default=0)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--idle-timeout", type=int, default=600)
    parser.add_argument("--max-concurrency", type=int, default=1)
    parser.add_argument("--request-timeout", type=float, default=120)
    parser.add_argument("--callback-timeout", type=float, default=30)
    parser.add_argument("--log-level", default="INFO")
    return parser.parse_args(argv)


def _configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))


def _install_signals(loop: asyncio.AbstractEventLoop, event: asyncio.Event) -> None:
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, event.set)
        except (NotImplementedError, RuntimeError):
            try:
                signal.signal(sig, lambda *_: loop.call_soon_threadsafe(event.set))
            except (ValueError, OSError):
                pass


def _load_module(adapter_dir: Path):
    entry = adapter_dir / "adapter.py"
    if not entry.is_file():
        raise SystemExit(f"缺少 adapter.py：{entry}")

    # append 而不是 insert(0)：adapter 目录里的 skillhub_sdk/ 只是 IDE 提示副本，
    # 平台真实 SDK 必须优先，否则副本会覆盖运行时实现。
    sys.path.append(str(adapter_dir))
    spec = importlib.util.spec_from_file_location("skillhub_adapter_entry", entry)
    if spec is None or spec.loader is None:
        raise SystemExit(f"无法加载：{entry}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001
        log.exception("导入 adapter.py 失败")
        raise SystemExit(f"adapter.py 导入失败：{exc}") from exc
    return module


def _build_adapter(adapter_dir: Path, adapter_id: str) -> tuple[BaseAdapter, dict]:
    module = _load_module(adapter_dir)
    registry = collect(module)
    meta = {
        "id": adapter_id or adapter_dir.name,
        "profile": registry.get("profile") or {},
    }

    if registry["skills"]:
        return FunctionAdapter(meta, registry), meta

    legacy = getattr(module, "Adapter", None)
    if isinstance(legacy, type) and issubclass(legacy, BaseAdapter):
        log.warning("检测到旧式 Adapter 类，建议改用 @skill 装饰器")
        return legacy(meta), meta

    raise SystemExit(
        "adapter.py 里没有找到 @skill 函数。示例：\n"
        "    from skillhub_sdk import skill\n"
        "    @skill(description='示例')\n"
        "    def hello(name: str = 'world') -> dict:\n"
        "        return {'message': f'hello {name}'}"
    )


def _parent_alive(pid: int) -> bool:
    """跨平台判断父进程是否还活着（不读 stdin，避免阻塞工作线程）。"""
    if pid <= 0:
        return True
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


async def _watch_parent(stop_event: asyncio.Event, parent_pid: int) -> None:
    while not stop_event.is_set():
        await asyncio.sleep(2)
        if not _parent_alive(parent_pid):
            log.info("父进程 %s 已退出，adapter 关闭", parent_pid)
            stop_event.set()
            return


async def _serve(adapter: BaseAdapter, meta: dict, args: argparse.Namespace) -> int:
    server = AdapterServer(adapter, meta, args)
    http = await asyncio.start_server(server.handle, host=args.host, port=args.port, limit=MAX_BODY)
    port = http.sockets[0].getsockname()[1]

    print(
        json.dumps(
            {
                "event": "ready",
                "adapter_id": adapter.id,
                "port": port,
                "pid": os.getpid(),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    log.info("监听 http://%s:%s（adapter=%s）", args.host, port, adapter.id)

    loop = asyncio.get_running_loop()
    _install_signals(loop, server.stop_event)
    parent_task = None
    if args.parent_pid > 0 and not os.environ.get("SKILLHUB_NO_PARENT_WATCH"):
        parent_task = asyncio.create_task(_watch_parent(server.stop_event, args.parent_pid))
    # 必须持有 init_task 引用：事件循环只保留弱引用，可能被 GC
    init_task = asyncio.create_task(server.initialize())
    idle_task = asyncio.create_task(server.idle_loop())

    await server.stop_event.wait()

    idle_task.cancel()
    init_task.cancel()
    if parent_task is not None:
        parent_task.cancel()
    http.close()
    try:
        await http.wait_closed()
    except Exception:  # noqa: BLE001
        pass
    try:
        await asyncio.wait_for(adapter.shutdown(), timeout=5)
    except Exception:  # noqa: BLE001
        log.warning("adapter.shutdown 超时或失败")
    log.info("adapter 已退出")
    return 0


def run_adapter(adapter_cls: type[BaseAdapter], argv: list[str] | None = None) -> None:
    """旧式入口（不推荐）：用户自己写 main 时使用。"""
    _configure_stdio()
    args = _parse_args(argv)
    _configure_logging(args.log_level)
    adapter = adapter_cls({"id": args.adapter_id or Path(args.adapter_dir).name})
    raise SystemExit(asyncio.run(_serve(adapter, {"id": adapter.id}, args)))


def main(argv: list[str] | None = None) -> None:
    _configure_stdio()
    args = _parse_args(argv)
    _configure_logging(args.log_level)

    adapter_dir = Path(args.adapter_dir).resolve()
    try:
        adapter, meta = _build_adapter(adapter_dir, args.adapter_id or adapter_dir.name)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("加载 adapter 失败")
        raise SystemExit(f"加载 adapter 失败：{exc}") from exc

    raise SystemExit(asyncio.run(_serve(adapter, meta, args)))


if __name__ == "__main__":
    main()