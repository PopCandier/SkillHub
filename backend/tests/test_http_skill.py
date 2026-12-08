"""@skill(http=...) 测试：真实起一个 stdlib HTTP 服务。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub_sdk.decorators import FunctionAdapter, collect  # noqa: E402
from skillhub_sdk.http_client import dot_get, expand_env, map_result  # noqa: E402
from skillhub_sdk.protocol import SkillError  # noqa: E402

PAYLOAD = {
    "status": "1",
    "lives": [{"province": "北京", "weather": "晴", "temperature": "26"}],
}


class _Api(BaseHTTPRequestHandler):
    last_query: dict = {}
    last_body: dict = {}
    last_headers: dict = {}

    def log_message(self, *args):
        return

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        from urllib.parse import parse_qs, urlsplit

        parsed = urlsplit(self.path)
        _Api.last_query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        _Api.last_headers = dict(self.headers)
        if parsed.path == "/weather":
            return self._json(200, PAYLOAD)
        if parsed.path == "/echo/abc":
            return self._json(200, {"path": "abc"})
        if parsed.path == "/boom":
            return self._json(500, {"error": "upstream down"})
        return self._json(404, {"error": "nope"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length)
        _Api.last_headers = dict(self.headers)
        _Api.last_body = json.loads(raw or b"{}")
        return self._json(200, {"received": _Api.last_body})


def run(coro):
    return asyncio.run(coro)


class HttpSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Api)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def build(self, module_ns: dict) -> FunctionAdapter:
        """把命名空间里的 @skill 函数收集成 adapter。"""
        import types

        module = types.ModuleType("http_skill_fixture")
        for name, value in module_ns.items():
            setattr(module, name, value)
        registry = collect(module)
        return FunctionAdapter({"id": "fixture"}, registry)

    def test_result_mapping(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={"city": "string"},
            http={
                "method": "GET",
                "url": f"{self.base}/weather",
                "query": {"key": "K1", "extensions": "base"},
                "result": {
                    "weather": "lives.0.weather",
                    "temperature": "lives.0.temperature",
                },
            },
        )
        def weather(city: str):
            ...

        adapter = self.build({"weather": weather})
        data = run(adapter.execute("weather", {"city": "北京"}, "r1"))
        self.assertEqual(data, {"weather": "晴", "temperature": "26"})
        # city 进 query，固定 query 也在
        self.assertEqual(_Api.last_query["city"], "北京")
        self.assertEqual(_Api.last_query["key"], "K1")
        self.assertEqual(_Api.last_query["extensions"], "base")

    def test_response_param_overrides_result(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={"city": "string"},
            http={
                "method": "GET",
                "url": f"{self.base}/weather",
                "query": {"key": "K1"},
                "result": {"weather": "lives.0.weather"},
            },
        )
        def weather(city: str, response: dict):
            live = response["lives"][0]
            return {"tip": f"{city}{live['weather']}", "raw_temp": live["temperature"]}

        adapter = self.build({"weather": weather})
        data = run(adapter.execute("weather", {"city": "北京"}, "r2"))
        # 代码优先：返回值完全覆盖 result
        self.assertEqual(data, {"tip": "北京晴", "raw_temp": "26"})

    def test_http_hidden_from_list_skills(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={"city": "string"},
            http={"method": "GET", "url": f"{self.base}/weather"},
        )
        def weather(city: str):
            ...

        adapter = self.build({"weather": weather})
        listed = run(adapter.list_skills())
        self.assertNotIn("http", listed[0])
        self.assertEqual(listed[0]["id"], "weather")

    def test_response_param_not_exposed(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={"city": "string"},
            http={"method": "GET", "url": f"{self.base}/weather"},
        )
        def weather(city: str, response: dict):
            return {"ok": True}

        adapter = self.build({"weather": weather})
        listed = run(adapter.list_skills())
        names = [p["name"] for p in listed[0]["parameters"]]
        self.assertEqual(names, ["city"])  # response 是保留参数，不暴露

    def test_path_mode(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={"id": "string"},
            http={
                "method": "GET",
                "url": f"{self.base}/echo/{{id}}",
                "in": "path",
                "result": {"path": "path"},
            },
        )
        def fetch(id: str):
            ...

        adapter = self.build({"fetch": fetch})
        data = run(adapter.execute("fetch", {"id": "abc"}, "r3"))
        self.assertEqual(data, {"path": "abc"})

    def test_json_body(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={"text": "string"},
            http={"method": "POST", "url": f"{self.base}/echo", "in": "json"},
        )
        def send(text: str):
            ...

        adapter = self.build({"send": send})
        data = run(adapter.execute("send", {"text": "hi"}, "r4"))
        self.assertEqual(data, {"received": {"text": "hi"}})

    def test_upstream_500(self) -> None:
        from skillhub_sdk import skill

        @skill(params={}, http={"method": "GET", "url": f"{self.base}/boom"})
        def boom():
            ...

        adapter = self.build({"boom": boom})
        with self.assertRaises(SkillError) as ctx:
            run(adapter.execute("boom", {}, "r5"))
        self.assertIn("500", str(ctx.exception))

    def test_missing_env_var(self) -> None:
        from skillhub_sdk import skill

        @skill(
            params={},
            http={"method": "GET", "url": f"{self.base}/weather", "query": {"key": "${env:NO_SUCH_VAR_XYZ}"}},
        )
        def weather():
            ...

        adapter = self.build({"weather": weather})
        with self.assertRaises(SkillError) as ctx:
            run(adapter.execute("weather", {}, "r6"))
        self.assertIn("NO_SUCH_VAR_XYZ", str(ctx.exception))


class HelperTest(unittest.TestCase):
    def test_dot_get(self) -> None:
        data = {"a": {"b": [{"c": 1}]}}
        self.assertEqual(dot_get(data, "a.b.0.c"), 1)
        self.assertIsNone(dot_get(data, "a.x.c"))
        self.assertEqual(dot_get(data, "$"), data)

    def test_map_result_without_mapping(self) -> None:
        self.assertEqual(map_result({}, {"a": 1}), {"a": 1})
        self.assertEqual(map_result({}, [1, 2]), {"result": [1, 2]})

    def test_expand_env(self) -> None:
        os.environ["SKILLHUB_TEST_ENV"] = "vv"
        self.assertEqual(expand_env({"k": "${env:SKILLHUB_TEST_ENV}"}), {"k": "vv"})


if __name__ == "__main__":
    unittest.main()