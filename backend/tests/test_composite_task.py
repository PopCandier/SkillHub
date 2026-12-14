"""组合任务记录：一条组合任务只记链路，失败也要落盘，按 taskId 关联子任务。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.composite import CompositeCancelled, run_composite  # noqa: E402
from skillhub.controller.manager import Manager, ManagerError  # noqa: E402


def _root() -> Path:
    root = Path(tempfile.mkdtemp())
    (root / "config").mkdir()
    (root / "plugin").mkdir()
    return root


def _composite(steps: list[dict], returns: list[dict] | None = None) -> dict:
    return {
        "id": "skl_demo",
        "key": "demo_composite",
        "name": "演示组合",
        "type": "composite",
        "parameters": [],
        "steps": steps,
        "returns": returns if returns is not None else [],
    }


class CompositeTaskTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()
        self.manager = Manager(root=self.root)

    def test_missing_adapter_is_recorded(self) -> None:
        result = self.manager.invoke_composite(
            _composite([{"id": "s0", "skillId": "no_such_skill", "bindings": {}}]), {}
        )
        task = result["task"]

        self.assertFalse(result["envelope"]["success"])
        self.assertEqual(task["type"], "composite")
        self.assertEqual(task["status"], "failed")
        self.assertIn("没有对应的 Adapter", task["error"])

        step = task["steps"][0]
        self.assertEqual(step["id"], "s0")
        self.assertEqual(step["skillId"], "no_such_skill")
        self.assertEqual(step["status"], "failed")
        self.assertIn("没有对应的 Adapter", step["error"])

    def test_failed_run_is_persisted(self) -> None:
        self.manager.invoke_composite(
            _composite([{"id": "s0", "skillId": "missing", "bindings": {}}]), {}
        )
        day = self.manager._task_day({"createdAt": self.manager.tasks[0]["createdAt"]})
        saved = self.manager.tasks_of_day(day)
        self.assertTrue(any(t.get("type") == "composite" for t in saved))

    def test_no_steps(self) -> None:
        result = self.manager.invoke_composite(_composite([]), {})
        self.assertFalse(result["envelope"]["success"])
        self.assertIn("没有定义任何步骤", result["task"]["error"])

    def test_binding_error_marks_step(self) -> None:
        class _Stub:
            """只为验证轨迹：不启动任何 adapter。"""

            def adapter_for_skill(self, key: str) -> str:
                return "adp_stub"

            def invoke(self, adapter_id: str, skill_key: str, bound: dict) -> dict:
                return {
                    "task": {
                        "id": f"req_{skill_key}",
                        "durationMs": 7,
                        "finishedAt": "2026-12-11T10:00:00+08:00",
                    },
                    "envelope": {"success": True, "data": {"text": "hi"}},
                }

        trace: list[dict] = []
        with self.assertRaises(ManagerError):
            run_composite(
                _Stub(),  # type: ignore[arg-type]
                _composite(
                    [{"id": "s0", "skillId": "any_skill", "bindings": {"x": "$input.not_there"}}]
                ),
                {},
                "req_test",
                trace=trace,
            )
        self.assertEqual(trace[0]["status"], "failed")
        self.assertIn("绑定失败", trace[0]["error"])

    def test_success_trace_links_child_task(self) -> None:
        class _Stub:
            def adapter_for_skill(self, key: str) -> str:
                return "adp_stub"

            def invoke(
                self, adapter_id: str, skill_key: str, bound: dict, ctx: dict | None = None
            ) -> dict:
                return {
                    "task": {
                        "id": f"req_{skill_key}",
                        "durationMs": 7,
                        "finishedAt": "2026-12-11T10:00:00+08:00",
                    },
                    "envelope": {"success": True, "data": {"text": "hi"}},
                }

        trace: list[dict] = []
        run_composite(
            _Stub(),  # type: ignore[arg-type]
            _composite(
                [{"id": "s0", "skillId": "any_skill", "bindings": {}}],
                returns=[{"name": "text", "type": "string", "description": "", "from": "$steps.s0.data.text"}],
            ),
            {},
            "req_test",
            trace=trace,
        )
        self.assertEqual(trace[0]["status"], "success")
        self.assertEqual(trace[0]["taskId"], "req_any_skill")
        self.assertEqual(trace[0]["durationMs"], 7)

    def test_cancel_stops_flow(self) -> None:
        """取消标记置位后，不再启动下一步。"""
        calls: list[str] = []

        class _Stub:
            def adapter_for_skill(self, key: str) -> str:
                return "adp_stub"

            def invoke(
                self, adapter_id: str, skill_key: str, bound: dict, ctx: dict | None = None
            ) -> dict:
                calls.append(skill_key)
                return {
                    "task": {"id": f"req_{skill_key}", "durationMs": 1, "finishedAt": ""},
                    "envelope": {"success": True, "data": {}},
                }

        with self.assertRaises(CompositeCancelled):
            run_composite(
                _Stub(),  # type: ignore[arg-type]
                _composite([{"id": "s0", "skillId": "any_skill", "bindings": {}}]),
                {},
                "req_test",
                should_stop=lambda: True,
            )
        self.assertEqual(calls, [])

    def test_cancel_between_steps(self) -> None:
        """第一步跑完后取消：第二步不执行。"""
        calls: list[str] = []
        stop = {"value": False}

        class _Stub:
            def adapter_for_skill(self, key: str) -> str:
                return "adp_stub"

            def invoke(
                self, adapter_id: str, skill_key: str, bound: dict, ctx: dict | None = None
            ) -> dict:
                calls.append(skill_key)
                stop["value"] = True  # 第一步结束后被取消
                return {
                    "task": {"id": f"req_{skill_key}", "durationMs": 1, "finishedAt": ""},
                    "envelope": {"success": True, "data": {}},
                }

        with self.assertRaises(CompositeCancelled):
            run_composite(
                _Stub(),  # type: ignore[arg-type]
                _composite(
                    [
                        {"id": "s0", "skillId": "first", "bindings": {}},
                        {"id": "s1", "skillId": "second", "bindings": {}},
                    ]
                ),
                {},
                "req_test",
                should_stop=lambda: stop["value"],
            )
        self.assertEqual(calls, ["first"])

    def test_duration_measured(self) -> None:
        task = self.manager.invoke_composite(_composite([]), {})["task"]
        self.assertIsInstance(task["durationMs"], int)
        self.assertGreaterEqual(task["durationMs"], 0)

    def test_task_by_id_reads_file(self) -> None:
        task = self.manager.invoke_composite(
            _composite([{"id": "s0", "skillId": "missing", "bindings": {}}]), {}
        )["task"]
        # 清空内存，模拟重启后只靠文件
        self.manager.tasks.clear()
        found = self.manager.task_by_id(task["id"])
        self.assertIsNotNone(found)
        self.assertEqual(found["id"], task["id"])
        self.assertIsNone(self.manager.task_by_id("req_nope"))


if __name__ == "__main__":
    unittest.main()
