"""平台配置与端口自检测试（不启动任何服务）。"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.__main__ import _port_taken, _running_instance  # noqa: E402
from skillhub.controller import platform_config  # noqa: E402


class PlatformConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())

    def test_defaults_when_missing(self) -> None:
        cfg = platform_config.load(self.root)
        self.assertEqual(cfg["port"], 8300)
        self.assertEqual(cfg["host"], "127.0.0.1")
        self.assertEqual(cfg["attachmentMaxMb"], 20)

    def test_file_overrides_and_merges(self) -> None:
        path = self.root / "config" / "platform.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"port": 8400, "logLevel": "debug"}), encoding="utf-8")

        cfg = platform_config.load(self.root)
        self.assertEqual(cfg["port"], 8400)
        self.assertEqual(cfg["logLevel"], "debug")
        # 未写的字段保持默认
        self.assertEqual(cfg["requestTimeoutSeconds"], 120)

    def test_invalid_values_fall_back(self) -> None:
        path = self.root / "config" / "platform.json"
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps({"port": "abc", "requestTimeoutSeconds": -5, "host": ""}),
            encoding="utf-8",
        )
        cfg = platform_config.load(self.root)
        self.assertEqual(cfg["port"], 8300)
        self.assertEqual(cfg["requestTimeoutSeconds"], 120)
        self.assertEqual(cfg["host"], "127.0.0.1")

    def test_broken_json_falls_back(self) -> None:
        path = self.root / "config" / "platform.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(platform_config.load(self.root), platform_config.DEFAULTS)

    def test_save_merges(self) -> None:
        saved = platform_config.save(self.root, {"port": 8500})
        self.assertEqual(saved["port"], 8500)
        on_disk = json.loads((self.root / "config" / "platform.json").read_text("utf-8"))
        self.assertEqual(on_disk["port"], 8500)


class PortCheckTest(unittest.TestCase):
    def _free_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def test_free_port(self) -> None:
        self.assertFalse(_port_taken("127.0.0.1", self._free_port()))

    def test_taken_port(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            port = sock.getsockname()[1]
            self.assertTrue(_port_taken("127.0.0.1", port))
        finally:
            sock.close()


class RunningInstanceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.data = self.root / "data"
        self.data.mkdir()

    def _marker(self, payload: dict) -> None:
        (self.data / "controller.json").write_text(json.dumps(payload), encoding="utf-8")

    def test_alive_instance(self) -> None:
        self._marker({"pid": os.getpid(), "port": 8300, "version": "0.2.0"})
        info = _running_instance(type("M", (), {"data_dir": self.data})(), "127.0.0.1", 8300)
        self.assertIsNotNone(info)
        self.assertEqual(info["pid"], os.getpid())

    def test_wrong_port_ignored(self) -> None:
        self._marker({"pid": os.getpid(), "port": 8300})
        self.assertIsNone(_running_instance(type("M", (), {"data_dir": self.data})(), "127.0.0.1", 8301))

    def test_dead_pid_ignored(self) -> None:
        self._marker({"pid": 999999, "port": 8300})
        self.assertIsNone(_running_instance(type("M", (), {"data_dir": self.data})(), "127.0.0.1", 8300))

    def test_missing_marker(self) -> None:
        self.assertIsNone(_running_instance(type("M", (), {"data_dir": self.data})(), "127.0.0.1", 8300))


if __name__ == "__main__":
    unittest.main()