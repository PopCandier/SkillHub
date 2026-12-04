"""端到端冒烟：Controller → adapter 进程（装饰器版）→ 刷新 / 调用 / 错误路径 / 组合。

测试用 adapter 放在 backend/tests/fixtures/，不会出现在 plugin/ 里。
解释器借 config/environments 里第一个可用的 conda 环境（这里就是 local-ocr）。

    python backend/tools/smoke.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.api import App, make_server, web_dir  # noqa: E402
from skillhub.controller.manager import Manager, _read_json  # noqa: E402

FIXTURES = ROOT / "backend" / "tests" / "fixtures"


def call(url: str, payload: dict | None = None, timeout: float = 240) -> dict:
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        method = "POST"
    req = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {exc.code}: {body}") from None


def fail(step: str, detail: object) -> int:
    print(f"\n[FAIL] {step}")
    print(json.dumps(detail, ensure_ascii=False, indent=2) if not isinstance(detail, str) else detail)
    return 1


def pick_python() -> str:
    env_dir = ROOT / "config" / "environments"
    for path in sorted(env_dir.glob("*.json")):
        data = _read_json(path, {}) or {}
        exe = str(data.get("pythonExecutable") or "")
        if exe and Path(exe).is_file():
            return exe
    return ""


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default=str(ROOT / ".workbuddy" / "shots" / "login.png"))
    args = parser.parse_args()

    image = Path(args.image)
    if not image.is_file():
        return fail("找不到测试图片", str(image))

    python = pick_python()
    if not python:
        return fail("config/environments 里没有可用的 pythonExecutable", str(ROOT / "config" / "environments"))
    os.environ["SKILLHUB_PYTHON"] = python

    manager = Manager(plugin_dir=FIXTURES)
    app = App(manager, web_dir())
    server = make_server(app, "127.0.0.1", 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    started_at = time.time()
    try:
        health = call(f"{base}/api/backend/health")
        print(f"[1/10] controller  ready  root={health['root']}")

        listing = call(f"{base}/api/backend/adapters")
        ids = [a["id"] for a in listing.get("adapters") or []]
        print(f"[2/10] adapters    {ids}  (fixtures)")
        if "ocr" not in ids:
            return fail("fixtures 下没有 ocr adapter", ids)

        adapter = next(a for a in listing["adapters"] if a["id"] == "ocr")
        print(
            f"      name={adapter['name']!r} bound={adapter['bound']} "
            f"pythonHint={adapter['pythonHint']!r}"
        )
        if adapter["name"] != "测试用 OCR" or adapter["bound"] or adapter["pythonHint"] != "3.11":
            return fail("@profile 解析或未绑定标记不正确", adapter)

        started = call(f"{base}/api/backend/adapters/ocr/start", {})
        a = started["adapter"]
        print(f"[3/10] start       python={a['python']} ({a['pythonSource']}) port={a['port']}")
        if a["status"] != "ready":
            return fail("adapter 未就绪", a)

        skills = call(f"{base}/api/backend/adapters/ocr/skills")["skills"]
        print(f"[4/10] skills      {[s['id'] for s in skills]}")
        if not any(s["id"] == "image_ocr" for s in skills):
            return fail("缺少 image_ocr", skills)

        meta = next(s for s in skills if s["id"] == "image_ocr")
        param_desc = (meta["parameters"][0] or {}).get("description")
        return_desc = (meta["returns"][0] or {}).get("description")
        print(f"      param_desc={param_desc!r}  return_desc={return_desc!r}")
        if not param_desc or not return_desc:
            return fail("docstring / returns desc 没有被解析进元数据", meta)

        invoked = call(
            f"{base}/api/backend/skills/image_ocr/invoke",
            {"adapter_id": "ocr", "params": {"image_path": str(image)}},
        )
        envelope = invoked.get("envelope") or {}
        if not envelope.get("success"):
            return fail("调用失败", invoked)
        text = str((envelope.get("data") or {}).get("text") or "")
        blocks = (envelope.get("data") or {}).get("blocks") or []
        print(f"[5/10] invoke      blocks={len(blocks)} "
              f"{(envelope.get('metadata') or {}).get('duration_ms')}ms")
        for line in [l for l in text.splitlines() if l.strip()][:2]:
            print(f"      | {line}")
        if not text.strip():
            return fail("OCR 返回空文本", envelope)

        first = call(f"{base}/api/backend/adapters/ocr/refresh", {})
        print(f"[6/10] refresh#1   diff={first['diff']} restarted={first['restarted']}")
        if first["diff"]["added"] != ["image_ocr"]:
            return fail("首次刷新应按新增处理", first["diff"])

        second = call(f"{base}/api/backend/adapters/ocr/refresh", {})
        diff = second["diff"]
        print(f"[7/10] refresh#2   diff={diff}")
        if diff["added"] or diff["removed"] or diff["changed"]:
            return fail("内容没变时刷新应无更新", diff)

        bad = call(
            f"{base}/api/backend/skills/image_ocr/invoke",
            {"adapter_id": "ocr", "params": {"image_path": str(image) + ".missing"}},
        )
        code = ((bad.get("envelope") or {}).get("error") or {}).get("code")
        print(f"[8/10] error path  code={code}")
        if code != "EXECUTION_FAILED":
            return fail("缺图应返回 EXECUTION_FAILED", bad)

        stopped = call(f"{base}/api/backend/adapters/ocr/stop", {})
        print(f"[9/10] stop        status={stopped['adapter']['status']}")
        print("[10/10] composite  covered by backend/tests/test_composite.py")

        print(f"\n[OK] 全链路通过（{time.time() - started_at:.1f}s）")
    finally:
        try:
            manager.stop_all()
        except Exception:  # noqa: BLE001
            pass
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())