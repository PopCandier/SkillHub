"""工作区路径安全、附件路径、文件上传、任务日志分天与清理。"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller import platform_config  # noqa: E402
from skillhub.controller.api import App, _safe_workspace_path  # noqa: E402
from skillhub.controller.manager import Manager, ManagerError, _classify_level  # noqa: E402


def _root() -> Path:
    root = Path(tempfile.mkdtemp())
    (root / "config").mkdir()
    (root / "plugin").mkdir()
    return root


class WorkspacePathTest(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Path(tempfile.mkdtemp())
        (self.ws / "input" / "req_1").mkdir(parents=True)
        (self.ws / "input" / "req_1" / "a.png").write_bytes(b"png")

    def test_relative_path(self) -> None:
        target = _safe_workspace_path(self.ws, "input/req_1/a.png")
        self.assertEqual(target, (self.ws / "input" / "req_1" / "a.png").resolve())

    def test_root(self) -> None:
        self.assertEqual(_safe_workspace_path(self.ws, ""), self.ws.resolve())

    def test_traversal_rejected(self) -> None:
        with self.assertRaises(ManagerError):
            _safe_workspace_path(self.ws, "../../secret.txt")
        with self.assertRaises(ManagerError):
            _safe_workspace_path(self.ws, "input/../../../x")


class AttachmentPathTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()
        self.app = App(Manager(root=self.root), Path("."), port=8300)

    def test_accepts_workspace_file(self) -> None:
        file = self.root / "a.png"
        file.write_bytes(b"x")
        self.assertEqual(self.app._resolve_attachment(str(file)), file.resolve())

    def test_rejects_relative(self) -> None:
        with self.assertRaises(ValueError):
            self.app._resolve_attachment("a.png")

    def test_rejects_missing(self) -> None:
        with self.assertRaises(ValueError):
            self.app._resolve_attachment(str(self.root / "nope.png"))


class TaskLogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = _root()
        self.manager = Manager(root=self.root)

    def _task(self, task_id: str, day: str, status: str = "success") -> dict:
        return {
            "id": task_id,
            "status": status,
            "createdAt": f"{day}T10:00:00+08:00",
            "finishedAt": f"{day}T10:00:01+08:00",
        }

    def test_writes_daily_files(self) -> None:
        self.manager._persist_task(self._task("t1", "2026-12-08"))
        self.manager._persist_task(self._task("t2", "2026-12-09", "failed"))
        files = sorted(p.name for p in self.manager.tasks_dir.glob("tasks-*.jsonl"))
        self.assertEqual(files, ["tasks-2026-12-08.jsonl", "tasks-2026-12-09.jsonl"])

    def test_tasks_of_day(self) -> None:
        self.manager._persist_task(self._task("t1", "2026-12-08"))
        self.manager._persist_task(self._task("t2", "2026-12-09", "failed"))
        self.manager._persist_task(self._task("t3", "2026-12-09"))

        ids = [t["id"] for t in self.manager.tasks_of_day("2026-12-09")]
        self.assertEqual(ids, ["t3", "t2"])
        self.assertEqual(self.manager.tasks_of_day("2026-12-01"), [])

    def test_rejects_bad_day(self) -> None:
        with self.assertRaises(ManagerError):
            self.manager.tasks_of_day("2026-12")
        with self.assertRaises(ManagerError):
            self.manager.tasks_of_day("../../etc/passwd")

    def test_archived_by_created_at(self) -> None:
        """跨零点任务按开始时间归档，不能落到第二天。"""
        task = {
            "id": "cross",
            "status": "success",
            "createdAt": "2026-12-08T23:59:30+08:00",
            "finishedAt": "2026-12-09T00:00:40+08:00",
        }
        self.manager._persist_task(task)
        files = sorted(p.name for p in self.manager.tasks_dir.glob("tasks-*.jsonl"))
        self.assertEqual(files, ["tasks-2026-12-08.jsonl"])
        ids = [t["id"] for t in self.manager.tasks_of_day("2026-12-08")]
        self.assertEqual(ids, ["cross"])

    def test_skips_broken_lines(self) -> None:
        path = self.manager.tasks_dir / "tasks-2026-12-08.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '{"id": "ok", "status": "success", "createdAt": "2026-12-08T10:00:00+08:00"}\n'
            '{"id": "truncated", "status": "suc\n',
            encoding="utf-8",
        )
        ids = [t["id"] for t in self.manager.tasks_of_day("2026-12-08")]
        self.assertEqual(ids, ["ok"])

    def test_migrates_legacy_file(self):
        legacy = self.root / "data" / "tasks.jsonl"
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text(
            '{"id": "a", "status": "success", "createdAt": "2026-12-01T10:00:00+08:00"}\n'
            '{"id": "b", "status": "failed", "createdAt": "2026-12-02T10:00:00+08:00"}\n',
            encoding="utf-8",
        )
        manager = Manager(root=self.root)
        self.assertFalse(legacy.exists())
        self.assertTrue((self.root / "data" / "tasks.jsonl.migrated").exists())
        files = sorted(p.name for p in manager.tasks_dir.glob("tasks-*.jsonl"))
        self.assertEqual(files, ["tasks-2026-12-01.jsonl", "tasks-2026-12-02.jsonl"])

    def test_cleanup_removes_old_files(self) -> None:
        today = time.strftime("%Y-%m-%d")
        old = time.strftime("%Y-%m-%d", time.localtime(time.time() - 10 * 86400))
        self.manager._persist_task(self._task("new", today))
        self.manager._persist_task(self._task("old", old))

        removed = self.manager.cleanup_tasks(3)
        self.assertEqual(removed, 1)
        remaining = [p.name for p in self.manager.tasks_dir.glob("tasks-*.jsonl")]
        self.assertEqual(remaining, [f"tasks-{today}.jsonl"])

    def test_task_summary_reads_history(self) -> None:
        self.manager._persist_task(self._task("t1", "2026-12-08"))
        self.manager._persist_task(self._task("t2", "2026-12-09", "failed"))
        summary = self.manager.task_summary()
        self.assertEqual(summary["success"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["total"], 2)


class QuotaFallbackTest(unittest.TestCase):
    """未单独设置配额时使用平台默认值，前端与告警保持一致。"""

    def setUp(self) -> None:
        self.root = _root()
        self.manager = Manager(root=self.root)

    def _adapter(self, adapter_id: str, quota: int | None = None) -> None:
        adapter_dir = self.root / "config" / "adapters"
        adapter_dir.mkdir(parents=True, exist_ok=True)
        payload: dict = {"id": adapter_id, "name": adapter_id}
        if quota is not None:
            payload["workspaceQuotaMb"] = quota
        (adapter_dir / f"{adapter_id}.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def test_platform_default_applies(self) -> None:
        self._adapter("adp_default")
        self.assertEqual(self.manager.effective_quota_mb("adp_default"), 1024)

    def test_explicit_quota_wins(self) -> None:
        self._adapter("adp_explicit", 200)
        self.assertEqual(self.manager.effective_quota_mb("adp_explicit"), 200)

    def test_zero_means_use_default(self) -> None:
        self._adapter("adp_zero", 0)
        self.assertEqual(self.manager.effective_quota_mb("adp_zero"), 1024)

    def test_follows_platform_setting(self) -> None:
        self._adapter("adp_follow")
        platform_config.save(self.root, {"workspaceQuotaMb": 512})
        self.assertEqual(self.manager.effective_quota_mb("adp_follow"), 512)

    def test_unknown_adapter_uses_default(self) -> None:
        self.assertEqual(self.manager.effective_quota_mb("nope"), 1024)


class WorkspaceUploadTest(unittest.TestCase):
    """界面选文件 → 写进工作区 → 回填相对路径。"""

    def setUp(self) -> None:
        self.root = _root()
        adapter_dir = self.root / "plugin" / "demo"
        adapter_dir.mkdir(parents=True)
        (adapter_dir / "adapter.py").write_text(
            "from skillhub_sdk import skill, profile\n", encoding="utf-8"
        )
        self.app = App(Manager(root=self.root), Path("."), port=8300)

    @staticmethod
    def _b64(payload: bytes) -> str:
        return base64.b64encode(payload).decode()

    def test_writes_file(self) -> None:
        res = self.app._workspace_upload(
            "demo", {"filename": "a.txt", "data_base64": self._b64(b"hello"), "path": "input"}
        )
        self.assertEqual(res["path"], "input/a.txt")
        self.assertEqual(res["size"], 5)
        saved = self.root / "plugin" / "demo" / "workspace" / "input" / "a.txt"
        self.assertEqual(saved.read_bytes(), b"hello")

    def test_duplicate_name_gets_suffix(self) -> None:
        for _ in range(2):
            self.app._workspace_upload(
                "demo", {"filename": "a.txt", "data_base64": self._b64(b"x")}
            )
        self.app._workspace_upload(
            "demo", {"filename": "a.txt", "data_base64": self._b64(b"x")}
        )
        names = sorted(
            p.name for p in (self.root / "plugin" / "demo" / "workspace").rglob("a*.txt")
        )
        self.assertEqual(names, ["a-1.txt", "a-2.txt", "a.txt"])

    def test_rejects_traversal(self) -> None:
        with self.assertRaises(ManagerError):
            self.app._workspace_upload(
                "demo", {"filename": "a.txt", "data_base64": self._b64(b"x"), "path": "../.."}
            )

    def test_rejects_empty(self) -> None:
        with self.assertRaises(ValueError):
            self.app._workspace_upload("demo", {"filename": "a.txt"})

    def test_rejects_oversized(self) -> None:
        platform_config.save(self.root, {"attachmentMaxMb": 1})
        with self.assertRaises(ValueError):
            self.app._workspace_upload(
                "demo", {"filename": "big.bin", "data_base64": self._b64(b"x" * (2 * 1024 * 1024))}
            )


class LogLevelTest(unittest.TestCase):
    """stderr 里的 INFO 不能被标成错误。"""

    def test_stderr_info_is_info(self) -> None:
        self.assertEqual(_classify_level("ERR", "[INFO] 2026-12-11 [RapidOCR] base.py:23"), "INFO")

    def test_error_detected(self) -> None:
        self.assertEqual(_classify_level("OUT", "ERROR skillhub: boom"), "ERROR")
        self.assertEqual(_classify_level("ERR", "Traceback (most recent call last):"), "ERROR")

    def test_warning(self) -> None:
        self.assertEqual(_classify_level("OUT", "WARNING: deprecated"), "WARN")

    def test_plain_stderr_is_warn(self) -> None:
        self.assertEqual(_classify_level("ERR", "something odd happened"), "WARN")

    def test_plain_stdout_is_info(self) -> None:
        self.assertEqual(_classify_level("OUT", "done"), "INFO")


class CompositeWorkspaceTest(unittest.TestCase):
    """组合 Skill 的独立工作区：plugin/_composite/<skill-id>/workspace。"""

    def setUp(self) -> None:
        self.root = _root()
        self.app = App(Manager(root=self.root), Path("."), port=8300)

    def _expected_root(self, skill_id: str = "skl_test") -> Path:
        return (self.root / "plugin" / "_composite" / skill_id / "workspace").resolve()

    def test_workspace_root_and_structure(self) -> None:
        ws = self.app._composite_workspace("skl_test")
        self.assertEqual(ws.root.resolve(), self._expected_root())
        for name in ("input", "output", "logs"):
            self.assertTrue((ws.root / name).is_dir(), name)

    def test_upload_list_read_delete_purge(self) -> None:
        data = base64.b64encode(b"hello").decode()
        uploaded = self.app._composite_workspace_upload(
            "skl_test", {"filename": "a.txt", "data_base64": data, "path": "input"}
        )
        self.assertEqual(uploaded["path"], "input/a.txt")
        self.assertEqual(uploaded["size"], 5)

        listing = self.app._composite_workspace_list("skl_test", "input")
        self.assertEqual([i["name"] for i in listing["items"]], ["a.txt"])
        self.assertEqual(listing["quotaMb"], 0)
        self.assertGreaterEqual(listing["previewMaxMb"], 1)

        file = self.app._composite_workspace_file("skl_test", "input/a.txt")
        self.assertEqual(file.data, b"hello")

        deleted = self.app._composite_workspace_delete("skl_test", ["input/a.txt"])
        self.assertEqual(deleted["removed"], ["input/a.txt"])

        self.app._composite_workspace_upload("skl_test", {"filename": "b.txt", "data_base64": data})
        purged = self.app._composite_workspace_purge("skl_test")
        self.assertTrue(purged["ok"])
        self.assertGreaterEqual(purged["removedFiles"], 1)
        self.assertFalse((self.root / "plugin" / "_composite" / "skl_test").exists())

    def test_attachments_land_in_composite_workspace(self) -> None:
        ws = self.app._composite_workspace("skl_test")
        paths = self.app._materialize_into(
            ws,
            "req_1",
            [{"param": "image", "filename": "x.png", "data_base64": base64.b64encode(b"png").decode()}],
        )
        target = Path(paths["image"])
        self.assertTrue(target.is_file())
        self.assertEqual(target.parent, ws.root / "input" / "req_1")

    def test_route_dispatch(self) -> None:
        body = json.dumps(
            {"filename": "c.txt", "data_base64": base64.b64encode(b"c").decode()}
        ).encode()
        code, payload = self.app.handle(
            "POST", "/api/backend/composites/skl_test/upload", body
        )
        self.assertEqual(code, 200)
        self.assertEqual(payload["path"], "c.txt")

        code, listing = self.app.handle(
            "GET", "/api/backend/composites/skl_test/workspace?path=", b""
        )
        self.assertEqual(code, 200)
        files = [i["name"] for i in listing["items"] if not i["dir"]]
        self.assertEqual(files, ["c.txt"])

        code, _ = self.app.handle(
            "POST", "/api/backend/composites/skl_test/workspace-purge", b"{}"
        )
        self.assertEqual(code, 200)


class ParamResolutionTest(unittest.TestCase):
    """相对路径参数解析成工作区绝对路径。"""

    def setUp(self) -> None:
        self.root = _root()
        self.manager = Manager(root=self.root)

    def test_relative_resolved_to_absolute(self) -> None:
        ws_dir = self.root / "plugin" / "demo"
        ws_dir.mkdir(parents=True)
        (ws_dir / "adapter.py").write_text(
            "from skillhub_sdk import skill\n", encoding="utf-8"
        )
        file = ws_dir / "workspace" / "input" / "a.png"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"png")
        file.parent / "b.png"  # 目录不触发解析

        resolved = self.manager._resolve_params("demo", {"image_path": "input/a.png", "lang": "ch"})
        self.assertTrue(Path(resolved["image_path"]).is_absolute())
        self.assertTrue(Path(resolved["image_path"]).is_file())
        self.assertEqual(resolved["lang"], "ch")

    def test_missing_file_stays_relative(self) -> None:
        ws_dir = self.root / "plugin" / "demo"
        ws_dir.mkdir(parents=True)
        (ws_dir / "adapter.py").write_text(
            "from skillhub_sdk import skill\n", encoding="utf-8"
        )
        resolved = self.manager._resolve_params("demo", {"image_path": "nope.png"})
        self.assertEqual(resolved["image_path"], "nope.png")


class RequestLogTest(unittest.TestCase):
    """请求级日志 logs/<request_id>.log，总日志 adapter.log 保留。"""

    def test_writes_request_log(self) -> None:
        root = _root()
        adapter_dir = root / "plugin" / "demo"
        adapter_dir.mkdir(parents=True)
        (adapter_dir / "adapter.py").write_text(
            "from skillhub_sdk import skill\n", encoding="utf-8"
        )
        manager = Manager(root=root)

        manager._write_request_log("demo", "req_1", [
            {"time": "2026-12-11T10:00:00+08:00", "level": "INFO",
             "source": "OUT", "message": "hello"},
            {"time": "2026-12-11T10:00:01+08:00", "level": "ERROR",
             "source": "ERR", "message": "boom"},
        ])
        path = adapter_dir / "logs" / "req_1.log"
        self.assertTrue(path.is_file())
        content = path.read_text("utf-8")
        self.assertIn("hello", content)
        self.assertIn("boom", content)

        manager._write_request_log("demo", "req_2", [])
        self.assertTrue((adapter_dir / "logs" / "req_2.log").is_file())
        self.assertIn("没有进程输出", (adapter_dir / "logs" / "req_2.log").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()