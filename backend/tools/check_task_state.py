"""任务状态机端到端自测：异步、排队、取消、回调。"""
import json
import pathlib
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8300"
ROOT = pathlib.Path(__file__).resolve().parents[2]


def _token() -> str:
    sys.path.insert(0, str(ROOT / "backend" / "src"))
    try:
        from skillhub.controller import identity

        return identity.derive(identity.load_or_create_secret(ROOT), "agent")
    except Exception:  # noqa: BLE001
        return ""


TOKEN = _token()
HEADERS = {"Content-Type": "application/json", "X-SkillHub-Token": TOKEN}


def get(path):
    try:
        req = urllib.request.Request(f"{BASE}{path}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def post(path, payload=None, timeout=30):
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(payload or {}).encode(),
        method="POST",
        headers=HEADERS,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def wait_ready():
    for _ in range(60):
        if get("/api/backend/health").get("ok"):
            return True
        time.sleep(1)
    return False


def task_state(task_id):
    return get(f"/api/agent/v1/tasks/{task_id}")


def main():
    if not wait_ready():
        print("Controller 未就绪")
        return 1

    failures = []

    print("== 1. 异步调用：立即返回 task_id ==")
    t0 = time.time()
    res = post(
        "/api/backend/skills/slow_task/invoke",
        {"adapter_id": "queue-demo", "params": {"seconds": 8}},
    )
    took = round(time.time() - t0, 2)
    task_id = res.get("task_id") or ""
    print(f"  {took}s | async={res.get('async')} | {task_id}")
    if not res.get("async") or took > 2:
        failures.append("异步没有立即返回")

    time.sleep(1)
    state = task_state(task_id)
    print("  状态:", state.get("status"))
    if state.get("status") not in ("pending", "running"):
        failures.append(f"异步任务状态异常：{state.get('status')}")

    print("== 2. 取消正在执行的任务 ==")
    cancel = post(f"/api/backend/tasks/{task_id}/cancel", {})
    print("  取消:", cancel)
    final = None
    for _ in range(30):
        time.sleep(0.5)
        final = task_state(task_id)
        if final.get("status") not in ("pending", "running"):
            break
    print("  最终状态:", final.get("status"), "| error:", final.get("error"))
    if final.get("status") != "cancelled":
        failures.append(f"取消后状态应为 cancelled，实际 {final.get('status')}")

    print("== 3. 队列快照 ==")
    queue = get("/api/backend/queue").get("queues", {}).get("queue-demo", {})
    print("  ", queue)

    print("== 4. 历史任务重跑 ==")
    retry = post(f"/api/backend/tasks/{task_id}/retry", {})
    print("  重跑:", retry.get("ok"), retry.get("task", {}).get("id") if retry.get("ok") else retry)
    if not retry.get("ok"):
        failures.append("重跑失败")

    print("\n结果:", "通过" if not failures else "失败：" + "；".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
