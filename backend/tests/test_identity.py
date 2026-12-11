"""设备身份、令牌派生与 Agent API 鉴权测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller import identity, platform_config  # noqa: E402
from skillhub.controller.api import App  # noqa: E402
from skillhub.controller.manager import Manager  # noqa: E402


class IdentityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())

    def test_device_id_deterministic(self) -> None:
        first = identity.device_id("fingerprint-a")
        self.assertEqual(first, identity.device_id("fingerprint-a"))
        self.assertEqual(len(first), 16)
        self.assertNotEqual(first, identity.device_id("fingerprint-b"))

    def test_secret_created_once(self) -> None:
        first = identity.load_or_create_secret(self.root)
        second = identity.load_or_create_secret(self.root)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        self.assertTrue((self.root / "data" / "secret.key").is_file())

    def test_derive_tokens(self) -> None:
        secret = "a" * 64
        self.assertEqual(identity.agent_token(secret), identity.agent_token(secret))
        self.assertTrue(identity.agent_token(secret).startswith("sk-"))
        self.assertNotEqual(identity.agent_token(secret), identity.adapter_token(secret, "x"))
        self.assertNotEqual(
            identity.adapter_token(secret, "x"), identity.adapter_token(secret, "y")
        )
        self.assertNotEqual(identity.agent_token(secret), identity.agent_token("b" * 64))

    def test_verify(self) -> None:
        secret = identity.load_or_create_secret(self.root)
        token = identity.agent_token(secret)
        self.assertTrue(identity.verify(secret, token))
        self.assertFalse(identity.verify(secret, token[:-1] + ("0" if token[-1] != "0" else "1")))
        self.assertFalse(identity.verify(secret, ""))
        self.assertFalse(identity.verify(secret, "sk-xxx"))

    def test_rotate_invalidates_old_token(self) -> None:
        old = identity.agent_token(identity.load_or_create_secret(self.root))
        result = identity.rotate(self.root)
        self.assertNotEqual(result["token"], old)
        current = identity.agent_token(identity.load_or_create_secret(self.root))
        self.assertEqual(result["token"], current)
        self.assertEqual(result["tokenMasked"], identity.mask(current))

    def test_ensure_identity_writes_file(self) -> None:
        info = identity.ensure_identity(self.root)
        self.assertTrue(info["deviceId"])
        self.assertTrue(info["licensed"])
        self.assertTrue((self.root / "data" / "identity.json").is_file())
        # 再次调用不改变设备码
        self.assertEqual(info["deviceId"], identity.ensure_identity(self.root)["deviceId"])

    def test_mask(self) -> None:
        masked = identity.mask("sk-1234567890abcdef")
        self.assertTrue(masked.startswith("sk-123"))
        self.assertTrue(masked.endswith("cdef"))
        self.assertNotIn("4567890ab", masked)


class AgentApiAuthTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        (self.root / "config").mkdir()
        (self.root / "plugin").mkdir()
        self.app = App(Manager(root=self.root), Path("."), port=8300)
        self.secret = identity.load_or_create_secret(self.root)
        self.token = identity.agent_token(self.secret)

    def test_requires_token(self) -> None:
        status, payload = self.app.handle("GET", "/api/agent/v1/skills", b"", {})
        self.assertEqual(status, 401)
        self.assertFalse(payload["ok"])

    def test_wrong_token(self) -> None:
        status, _ = self.app.handle(
            "GET", "/api/agent/v1/skills", b"", {"X-SkillHub-Token": "sk-wrong"}
        )
        self.assertEqual(status, 401)

    def test_header_token(self) -> None:
        status, _ = self.app.handle(
            "GET", "/api/agent/v1/skills", b"", {"X-SkillHub-Token": self.token}
        )
        self.assertEqual(status, 200)

    def test_bearer_token(self) -> None:
        status, _ = self.app.handle(
            "GET", "/api/agent/v1/skills", b"", {"Authorization": f"Bearer {self.token}"}
        )
        self.assertEqual(status, 200)

    def test_health_is_public(self) -> None:
        status, _ = self.app.handle("GET", "/api/agent/v1/health", b"", {})
        self.assertEqual(status, 200)

    def test_backend_api_not_protected(self) -> None:
        status, _ = self.app.handle("GET", "/api/backend/adapters", b"", {})
        self.assertEqual(status, 200)

    def test_can_disable_token(self) -> None:
        platform_config.save(self.root, {"requireAgentToken": False})
        status, _ = self.app.handle("GET", "/api/agent/v1/skills", b"", {})
        self.assertEqual(status, 200)

    def test_device_endpoints(self) -> None:
        status, payload = self.app.handle("GET", "/api/backend/device", b"", {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["deviceId"], identity.device_id())
        self.assertTrue(payload["tokenMasked"].startswith("sk-"))

        status, payload = self.app.handle("GET", "/api/backend/device/token", b"", {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["token"], self.token)

        status, payload = self.app.handle("POST", "/api/backend/device/rotate", b"{}", {})
        self.assertEqual(status, 200)
        self.assertNotEqual(payload["token"], self.token)


if __name__ == "__main__":
    unittest.main()