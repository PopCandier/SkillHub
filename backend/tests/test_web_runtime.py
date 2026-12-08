"""Web 接入：SDK 核心 + Controller 侧 web 运行时。"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "backend" / "sdk" / "web"))

from skillhub_web import SkillHub, SkillHubError  # noqa: E402
from skillhub.controller.manager import Manager  # noqa: E402

SKILL_META = {
    "id": "echo",
    "name": "回显",
    "description": "返回传入文本",
    "params": [{"name": "text", "type": "string", "required": True, "description": "文本"}],
    "returns": [{"name": "text", "type": "string", "description": "原样返回"}],
}


class WebSdkCoreTest(unittest.TestCase):
    """不依赖 Flask/FastAPI，直接测 SDK 核心。"""

    def make_hub(self) -> SkillHub:
        hub = SkillHub.__new__(SkillHub)  # 跳过框架注册
        hub.api_key = "sk-test"
        hub.prefix = "/skillhub"
        hub.service = "demo"
        hub.workspace = None
        hub._skills = {}
        return hub

    def register_echo(self, hub: SkillHub) -> None:
        @hub.skill(
            id="echo",
            name="回显",
            description="返回传入文本",
            params=SKILL_META["params"],
            returns=SKILL_META["returns"],
        )
        def echo(text: str):
            return {"text": text}

    def test_skills_payload(self) -> None:
        hub = self.make_hub()
        self.register_echo(hub)
        payload = hub.skills_payload()
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["skills"][0]["id"], "echo")
        self.assertEqual(payload["skills"][0]["params"][0]["name"], "text")

    def test_invoke_success(self) -> None:
        hub = self.make_hub()
        self.register_echo(hub)
        status, payload = hub.invoke_sync({"skill_id": "echo", "params": {"text": "hi"}})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["text"], "hi")

    def test_missing_required_lists_names(self) -> None:
        hub = self.make_hub()
        self.register_echo(hub)
        status, payload = hub.invoke_sync({"skill_id": "echo", "params": {}})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "INVALID_INPUT")
        self.assertEqual(payload["error"]["details"]["missing"][0]["name"], "text")

    def test_unknown_skill(self) -> None:
        hub = self.make_hub()
        status, payload = hub.invoke_sync({"skill_id": "nope", "params": {}})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "SKILL_NOT_FOUND")

    def test_unauthorized(self) -> None:
        hub = self.make_hub()
        self.assertFalse(hub._authorized(""))
        self.assertTrue(hub._authorized("sk-test"))

    def test_attachment_written(self) -> None:
        hub = self.make_hub()
        hub.workspace = Path(tempfile.mkdtemp())
        self.register_echo(hub)
        import base64

        status, payload = hub.invoke_sync(
            {
                "skill_id": "echo",
                "request_id": "req_1",
                "params": {},
                "attachments": [
                    {
                        "param": "text",
                        "filename": "a.txt",
                        "data_base64": base64.b64encode(b"hello").decode(),
                    }
                ],
            }
        )
        self.assertEqual(status, 200, payload)
        saved = hub.workspace / "input" / "req_1" / "a.txt"
        self.assertTrue(saved.is_file())
        self.assertEqual(saved.read_text(encoding="utf-8"), "hello")


class _WebHandler(BaseHTTPRequestHandler):
    """最小 Web 服务：实现 SkillHub web 协议。"""

    api_key = "sk-test"

    def log_message(self, *args):  # noqa: D401, ANN002
        return

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        return self.headers.get("X-SkillHub-Key") == self.api_key

    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            return self._json(401, {"ok": False, "error": {"code": "UNAUTHORIZED", "message": "bad key"}})
        if self.path == "/skillhub/health":
            return self._json(200, {"ok": True, "sdk_version": "0.1.0", "skills": 1})
        if self.path == "/skillhub/skills":
            return self._json(
                200,
                {"schema_version": 1, "sdk_version": "0.1.0", "skills": [SKILL_META]},
            )
        return self._json(404, {"ok": False, "error": {"code": "NOT_FOUND", "message": "nope"}})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if not self._authorized():
            return self._json(401, {"ok": False, "error": {"code": "UNAUTHORIZED", "message": "bad key"}})
        if self.path != "/skillhub/invoke":
            return self._json(404, {"ok": False, "error": {"code": "NOT_FOUND", "message": "nope"}})
        params = body.get("params") or {}
        if not params.get("text"):
            return self._json(
                400,
                {
                    "ok": False,
                    "error": {
                        "code": "INVALID_INPUT",
                        "message": "缺少必填参数：text",
                        "details": {"missing": [{"name": "text", "type": "string", "description": "文本"}]},
                    },
                },
            )
        return self._json(200, {"ok": True, "request_id": body.get("request_id"), "data": {"text": params["text"]}})


class WebManagerTest(unittest.TestCase):
    """Controller 侧：识别 web 记录、启动（健康检查）、刷新、调用。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _WebHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "config" / "adapters").mkdir(parents=True)
        (self.tmp / "config" / "adapters" / "web-demo.json").write_text(
            json.dumps(
                {
                    "id": "web-demo",
                    "name": "Web Demo",
                    "runtimeType": "external_api",
                    "baseUrl": f"http://127.0.0.1:{self.port}",
                    "prefix": "/skillhub",
                    "apiKey": "sk-test",
                    "skills": [],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (self.tmp / "plugin").mkdir()
        self.manager = Manager(root=self.tmp, plugin_dir=self.tmp / "plugin")

    def test_web_adapter_listed(self) -> None:
        adapters = self.manager.adapters()
        self.assertEqual([a["id"] for a in adapters], ["web-demo"])
        self.assertEqual(adapters[0]["runtime"], "external_api")
        self.assertEqual(adapters[0]["baseUrl"], f"http://127.0.0.1:{self.port}")

    def test_start_health_check(self) -> None:
        snap = self.manager.start("web-demo")
        self.assertEqual(snap["status"], "ready")
        self.assertIsNone(snap["pid"])
        self.assertEqual(snap["sdkVersion"], "0.1.0")

    def test_refresh_pulls_skills(self) -> None:
        result = self.manager.refresh("web-demo")
        self.assertEqual(result["diff"]["added"], ["echo"])
        self.assertEqual(result["skills"][0]["id"], "echo")
        self.assertEqual(result["sdkVersion"], "0.1.0")

    def test_invoke_proxies_web(self) -> None:
        self.manager.refresh("web-demo")
        result = self.manager.invoke("web-demo", "echo", {"text": "hello"})
        envelope = result["envelope"]
        self.assertTrue(envelope["success"], envelope)
        self.assertEqual(envelope["data"]["text"], "hello")
        self.assertEqual(result["task"]["status"], "success")

    def test_invoke_reports_missing_param(self) -> None:
        self.manager.refresh("web-demo")
        result = self.manager.invoke("web-demo", "echo", {})
        envelope = result["envelope"]
        self.assertFalse(envelope["success"])
        self.assertEqual(envelope["error"]["code"], "INVALID_INPUT")
        self.assertEqual(envelope["error"]["details"]["missing"][0]["name"], "text")

    def test_stop_keeps_service_running(self) -> None:
        self.manager.start("web-demo")
        snap = self.manager.stop("web-demo")
        self.assertEqual(snap["status"], "stopped")
        # 服务本身仍在跑，可以再次启动
        again = self.manager.start("web-demo")
        self.assertEqual(again["status"], "ready")


if __name__ == "__main__":
    unittest.main()