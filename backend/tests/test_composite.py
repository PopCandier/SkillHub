"""组合 Skill 端到端：OCR 单点 → 组合映射（真实起 adapter 进程）。"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.manager import Manager  # noqa: E402
from skillhub.controller import composite as composite_mod  # noqa: E402

FIXTURES = ROOT / "backend" / "tests" / "fixtures"


def pick_python() -> str:
    from skillhub.controller.manager import _read_json

    for path in sorted((ROOT / "config" / "environments").glob("*.json")):
        data = _read_json(path, {}) or {}
        exe = str(data.get("pythonExecutable") or "")
        if exe and Path(exe).is_file():
            return exe
    return ""


class CompositeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.python = pick_python()
        if cls.python:
            os.environ["SKILLHUB_PYTHON"] = cls.python
        cls.manager = Manager(plugin_dir=FIXTURES)

    def test_compose_ocr(self) -> None:
        skill = {
            "key": "smoke_composite",
            "steps": [
                {
                    "id": "s0",
                    "skillId": "image_ocr",
                    "bindings": {"image_path": "$input.image_path"},
                }
            ],
            "returns": [{"name": "text", "type": "string", "from": "$steps.s0.data.text"}],
        }
        image = str(ROOT / ".workbuddy" / "shots" / "login.png")
        if not Path(image).is_file():
            self.skipTest("测试图片不存在")

        result = self.manager.invoke_composite(skill, {"image_path": image})
        envelope = result["envelope"]
        self.assertTrue(envelope["success"], envelope)
        text = str(envelope["data"]["text"])
        self.assertIn("SkillHub", text)

    def test_missing_input_binding(self) -> None:
        skill = {
            "key": "smoke_composite_bad",
            "steps": [
                {"id": "s0", "skillId": "image_ocr", "bindings": {"image_path": "$input.missing"}}
            ],
            "returns": [],
        }
        # 组合执行失败不再抛异常，而是返回失败 envelope，并留下组合任务记录
        result = self.manager.invoke_composite(skill, {})
        envelope = result["envelope"]
        self.assertFalse(envelope["success"])

        message = str((envelope.get("error") or {}).get("message") or "")
        # 干净环境（plugin/ 为空）下会先报「没有对应的 Adapter」
        if "Adapter" in message:
            self.skipTest("未安装 image_ocr 适配器，跳过绑定校验")
        self.assertIn("missing", message)

        task = result["task"]
        self.assertEqual(task["status"], "failed")
        self.assertEqual(task["type"], "composite")
        self.assertEqual(task["steps"][0]["status"], "failed")

    def test_parse_binding(self) -> None:
        self.assertEqual(composite_mod.parse_binding("ch")["kind"], "literal")
        self.assertEqual(composite_mod.parse_binding("$input.x")["kind"], "input")
        self.assertEqual(composite_mod.parse_binding("$steps.s0.data.text")["kind"], "step")
        with self.assertRaises(composite_mod.BindingError):
            composite_mod.parse_binding("$steps.bad")


if __name__ == "__main__":
    unittest.main()