"""`python -m skillhub` 入口：起 Controller，或用 --doctor 检查环境。"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

from .controller import identity, platform_config
from .controller.api import App, make_server, web_dir
from .controller.manager import Manager, ManagerError
from .version import __version__


def _port_taken(host: str, port: int) -> bool:
    """尝试独占绑定，判断端口是否已被占用。"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
        return False
    except OSError:
        return True
    finally:
        probe.close()


def _pid_alive(pid: int) -> bool:
    """判断进程是否存活。

    注意：Windows 上 os.kill(pid, 0) 不是探测，而是 TerminateProcess，
    会直接把目标进程杀掉，所以必须用 OpenProcess。
    """
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _running_instance(manager: Manager, host: str, port: int) -> dict | None:
    """已有一个 SkillHub 在跑时返回它的信息。"""
    marker = Path(manager.data_dir) / "controller.json"
    if not marker.is_file():
        return None
    try:
        info = json.loads(marker.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if int(info.get("port") or 0) != port:
        return None
    pid = int(info.get("pid") or 0)
    if pid <= 0:
        return None
    if not _pid_alive(pid):
        return None  # 进程已退出，标记过期
    return info


def _write_marker(manager: Manager, host: str, port: int) -> None:
    marker = Path(manager.data_dir) / "controller.json"
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "host": host,
                    "port": port,
                    "version": __version__,
                    "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass


def doctor(manager: Manager) -> int:
    print(f"workspace : {manager.root}")
    print(f"plugins   : {manager.plugin_dir}")
    print(f"config    : {manager.config_dir}")

    found = manager.scan()
    if not found:
        print("未发现 adapter（需要 plugin/<id>/adapter.py）")
        return 1

    print(f"发现 {len(found)} 个 adapter：")
    for entry in found:
        meta = manager.adapter_meta(entry.name)
        proc = manager.get(entry.name)
        try:
            python, source = proc.resolved_python()
        except ManagerError as exc:
            python, source = "—", f"解析失败：{exc}"
        print(
            f"  - {entry.name:<16} "
            f"{str(meta.get('runtime') or '?'):<10} "
            f"{str(meta.get('lifecycle') or '?'):<10} "
            f"env={meta.get('environmentId') or '—':<12} "
            f"python={python} ({source})"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    # Windows 控制台默认 GBK，中文输出会乱码
    import sys

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass

    parser = argparse.ArgumentParser(prog="skillhub", description="SkillHub Controller")
    base = platform_config.load(Path.cwd())
    parser.add_argument("--host", default=base["host"])
    parser.add_argument("--port", type=int, default=int(base["port"]))
    parser.add_argument("--plugin-dir", default=None, help="默认 <workspace>/plugin")
    parser.add_argument("--lab", action="store_true", help="提供 / 上的 Adapter Lab 调试页")
    parser.add_argument("--doctor", action="store_true", help="只检查环境，不起服务")
    args = parser.parse_args(argv)

    manager = Manager(plugin_dir=args.plugin_dir)
    if args.doctor:
        return doctor(manager)

    # 设备身份与主密钥：缺失时生成，之后一直复用
    device = identity.ensure_identity(manager.root)

    config = platform_config.load(manager.root)
    host = args.host or config["host"]
    port = args.port or int(config["port"])

    running = _running_instance(manager, host, port)
    if running:
        print(
            f"SkillHub 已在运行：PID {running.get('pid')} "
            f"http://{host}:{port}（版本 {running.get('version') or '?'}）\n"
            f"如需重启，先停止它，或使用 --port 换端口。",
            file=sys.stderr,
        )
        return 2

    if _port_taken(host, port):
        print(
            f"端口 {port} 已被占用（可能是另一个程序或残留的 SkillHub 进程）。\n"
            f"请先释放端口，或使用：python backend/main.py --port {port + 1}",
            file=sys.stderr,
        )
        return 2

    app = App(manager, web_dir(), lab=args.lab, port=port)
    server = make_server(app, host, port)
    _write_marker(manager, host, port)
    host, port = server.server_address[0], server.server_address[1]

    print(f"SkillHub Controller v{__version__}  http://{host}:{port}")
    print(f"  workspace : {manager.root}")
    print(f"  plugins   : {manager.plugin_dir}")
    print(f"  adapter lab: http://{host}:{port}/")
    print(f"  device    : {device['deviceId']}（Agent 令牌见 设置 → 设备与授权）")

    # Web adapter 心跳：每 15 秒探测一次 /health，结果写进 adapter 状态
    def web_heartbeat() -> None:
        interval = float(os.environ.get("SKILLHUB_WEB_HEARTBEAT_SECONDS") or 15)
        while True:
            try:
                manager.check_web_adapters()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(interval)

    threading.Thread(target=web_heartbeat, daemon=True, name="web-heartbeat").start()

    # 清理过期任务日志（不是运行中的任务）：启动时一次，之后每天一次
    def task_cleanup() -> None:
        last_day = ""
        while True:
            today = time.strftime("%Y-%m-%d")
            if today != last_day:
                last_day = today
                try:
                    days = int(platform_config.load(manager.root).get("taskRetentionDays", 7))
                    manager.cleanup_tasks(days)
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(600)

    threading.Thread(target=task_cleanup, daemon=True, name="task-cleanup").start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        manager.stop_all()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())