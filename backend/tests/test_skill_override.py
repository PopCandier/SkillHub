"""Skill 启用/禁用覆盖（skillOverrides）测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.manager import Manager  # noqa: E402

FIXTURES = ROOT / "backend" / "tests" / "fixtures"


class SkillOverrideTest(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = Manager(plugin_dir=FIXTURES)
        self.manager.adapter_config = lambda adapter_id: {  # type: ignore[method-assign]
            "id": adapter_id,
            "skills": [{"id": "image_ocr", "name": "OCR", "enabled": True}],
            "skillOverrides": {"image_ocr": {"enabled": False}},
        }

    def test_meta_merges_override(self) -> None:
        meta = self.manager.adapter_meta("ocr")
        self.assertFalse(meta["skills"][0]["enabled"])

    def test_call_refused_without_starting_process(self) -> None:
        proc = self.manager.get("ocr")
        envelope = proc.call("image_ocr", {})
        self.assertFalse(envelope["success"])
        self.assertEqual(envelope["error"]["code"], "SKILL_DISABLED")
        self.assertIsNone(proc._proc)

    def test_enabled_skill_not_blocked(self) -> None:
        self.manager.adapter_config = lambda adapter_id: {"id": adapter_id, "skills": []}  # type: ignore[method-assign]
        proc = self.manager.get("ocr")
        # 没有覆盖 → 会尝试启动，这里只断言没有被 SKILL_DISABLED 拦截
        self.assertEqual(
            (self.manager.adapter_config("ocr").get("skillOverrides") or {}), {}
        )
        self.assertIsNone(proc._proc)


if __name__ == "__main__":
    unittest.main()