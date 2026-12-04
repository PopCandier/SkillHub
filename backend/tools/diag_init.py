"""直接调用 FunctionAdapter，定位 initialize 卡住的位置。"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "backend" / "tests" / "fixtures" / "ocr"))

import adapter as mod  # noqa: E402
from skillhub_sdk.decorators import FunctionAdapter, collect  # noqa: E402


def watchdog(limit: float) -> None:
    def run() -> None:
        time.sleep(limit)
        print("WATCHDOG: still running, exit", flush=True)
        os._exit(9)

    threading.Thread(target=run, daemon=True).start()


async def main() -> None:
    registry = collect(mod)
    print("skills:", [s["id"] for s in registry["skills"]], flush=True)
    print("startup:", bool(registry.get("startup")), flush=True)

    fa = FunctionAdapter({"id": "ocr"}, registry)
    t0 = time.time()
    await fa.initialize({})
    print("initialize done", fa.runtime_state, round(time.time() - t0, 2), flush=True)


if __name__ == "__main__":
    watchdog(30)
    asyncio.run(main())