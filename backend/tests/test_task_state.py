"""任务状态机：队列、异步、取消、重启恢复、统计缓存。"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.manager import AdapterQueue, Manager  # noqa: E402


def _root() -> Path:
    root = Path(tempfile.mkdtemp())
    (root / "config").mkdir()
    (root / "plugin").mkdir()
    return root


class QueueTest(unittest.TestCase):
    def test_fifo_order(self) -> None:
        q = AdapterQueue(1)
        q.enqueue("a")
        q.enqueue("b")
        self.assertEqual(q.position("a"), 1)
        self.assertEqual(q.position("b"), 2)
        self.assertTrue(q.acquire("a"))
        q.release("a")
        self.assertTrue(q.acquire("b"))
        q.release("b")

    def test_capacity(self) -> None:
        q = AdapterQueue(2)
        for rid in ("a", "b", "c"):
            q.enqueue(rid)
        self.assertTrue(q.acquire("a"))
        self.assertTrue(q.acquire("b"))
        # c 仍在等待（容量已满）
        self.assertEqual(q.position("c"), 1)
        done = []
        threading.Thread(target=lambda: (q.acquire("c"), done.append("c")), daemon=True).start()
        time.sleep(0.3)
        self.assertEqual(done, [])
        q.release("a")
        time.sleep(0.5)
        self.assertEqual(done, ["c"])
        q.release("b")
        q.release("c")

    def test_cancel_waiting(self) -> None:
        q = AdapterQueue(1)
        q.enqueue("a")
        q.enqueue("b")
        self.assertTrue(q.acquire("a"))
        self.assertTrue(q.cancel_waiting("b"))
        self.assertFalse(q.acquire("b"))
        q.release("a")

    def test_cancel_missing(self) -> None:
        q = AdapterQueue(1)
        self.assertFalse(q.cancel_waiting("nope"))


class UpsertTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()
        self.manager = Manager(root=self.root)

    def _write(self, task: dict) -> None:
        with self.manager._lock:
            self.manager.tasks.appendleft(task)
        self.manager._persist_task(task)

    def test_last_write_wins(self) -> None:
        base = {"id": "t1", "createdAt": "2026-12-14T10:00:00+08:00", "skillId": "x"}
        self._write({**base, "status": "running"})
        self._write({**base, "status": "success", "data": {"a": 1}})

        items = self.manager.tasks_of_day("2026-12-14")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "success")
        self.assertEqual(items[0]["data"], {"a": 1})

        # 清空内存，只靠文件也要拿到最新那条
        self.manager.tasks.clear()
        self.assertEqual(self.manager.task_by_id("t1")["status"], "success")

    def test_interrupted_marked_on_restart(self) -> None:
        self._write({"id": "t2", "createdAt": "2026-12-14T10:00:00+08:00", "status": "running"})
        fresh = Manager(root=self.root)
        self.assertIn("t2", fresh.interrupted_tasks)
        task = fresh.task_by_id("t2")
        self.assertEqual(task["status"], "failed")
        self.assertIn("中断", task["error"])


class CancelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()
        self.manager = Manager(root=self.root)

    def test_cancel_finished_task(self) -> None:
        with self.manager._lock:
            self.manager.tasks.appendleft(
                {"id": "t3", "createdAt": "2026-12-14T10:00:00+08:00", "status": "success"}
            )
        self.manager._persist_task(self.manager.tasks[0])
        result = self.manager.cancel_task("t3")
        self.assertFalse(result["ok"])
        self.assertIn("已结束", result["error"])

    def test_cancel_unknown(self) -> None:
        self.assertFalse(self.manager.cancel_task("nope")["ok"])

    def test_cancel_queued_marks_cancelled(self) -> None:
        """排队中被取消：任务直接标记 cancelled，不再执行。"""
        adapter_dir = self.root / "plugin" / "demo"
        adapter_dir.mkdir(parents=True)
        (adapter_dir / "adapter.py").write_text("from skillhub_sdk import skill\n", encoding="utf-8")

        queue = self.manager._queue_for("demo")
        queue.enqueue("t4")  # 占住容量
        self.assertTrue(queue.acquire("t4"))

        result_box: dict = {}
        thread = threading.Thread(
            target=lambda: result_box.update(
                self.manager._run_task("demo", "skill_x", {}, "ui", "t5", "2026-12-14T10:00:00+08:00")
            ),
            daemon=True,
        )
        thread.start()
        time.sleep(0.4)
        self.manager.cancel_task("t5")
        thread.join(timeout=5)
        task = result_box.get("task") or {}
        self.assertEqual(task.get("status"), "cancelled")
        queue.release("t4")


class StatsCacheTest(unittest.TestCase):
    def test_summary_counts_and_invalidates(self) -> None:
        root = _root()
        manager = Manager(root=root)
        base = {"createdAt": "2026-12-14T10:00:00+08:00"}
        for i, status in enumerate(["success", "success", "failed"]):
            manager._persist_task({**base, "id": f"t{i}", "status": status})
        summary = manager.task_summary()
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["success"], 2)
        self.assertEqual(summary["failed"], 1)

        # 新任务落盘后缓存失效，能算进新数据
        manager._persist_task({**base, "id": "t9", "status": "failed"})
        self.assertEqual(manager.task_summary()["total"], 4)


if __name__ == "__main__":
    unittest.main()
