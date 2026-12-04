"""`python -m skillhub` 入口：起 Controller，或用 --doctor 检查环境。"""
from __future__ import annotations

import argparse

from .controller.api import App, make_server, web_dir
from .controller.manager import Manager, ManagerError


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
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8300)
    parser.add_argument("--plugin-dir", default=None, help="默认 <workspace>/plugin")
    parser.add_argument("--lab", action="store_true", help="提供 / 上的 Adapter Lab 调试页")
    parser.add_argument("--doctor", action="store_true", help="只检查环境，不起服务")
    args = parser.parse_args(argv)

    manager = Manager(plugin_dir=args.plugin_dir)
    if args.doctor:
        return doctor(manager)

    app = App(manager, web_dir(), lab=args.lab, port=args.port)
    server = make_server(app, args.host, args.port)
    host, port = server.server_address[0], server.server_address[1]

    print(f"SkillHub Controller  http://{host}:{port}")
    print(f"  workspace : {manager.root}")
    print(f"  plugins   : {manager.plugin_dir}")
    print(f"  adapter lab: http://{host}:{port}/")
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