"""SDK 协议层单测（纯逻辑，不启进程）。

    python -m unittest discover -s backend/tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from skillhub_sdk import Codes, SkillError, apply_defaults, check_params, fail, ok  # noqa: E402

SKILL = {
    "id": "image_ocr",
    "parameters": [
        {"name": "image_path", "type": "image", "required": True, "default": None},
        {"name": "lang", "type": "string", "required": False, "default": "ch"},
        {"name": "retry", "type": "number", "required": False, "default": 0},
    ],
    "returns": [{"name": "text", "type": "string"}],
}


class ApplyDefaultsTest(unittest.TestCase):
    def test_fills_optional_defaults(self) -> None:
        params = apply_defaults(SKILL, {"image_path": "a.png"})
        self.assertEqual(params["lang"], "ch")
        self.assertEqual(params["retry"], 0)

    def test_does_not_mutate_input(self) -> None:
        original = {"image_path": "a.png"}
        apply_defaults(SKILL, original)
        self.assertEqual(original, {"image_path": "a.png"})


class CheckParamsTest(unittest.TestCase):
    def test_requires_missing_param(self) -> None:
        with self.assertRaises(SkillError) as ctx:
            check_params(SKILL, {"lang": "en"})
        self.assertEqual(ctx.exception.code, Codes.INVALID_INPUT)
        missing = ctx.exception.details["missing"]
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["name"], "image_path")

    def test_rejects_wrong_type(self) -> None:
        with self.assertRaises(SkillError) as ctx:
            check_params(SKILL, {"image_path": "a.png", "retry": "3"})
        self.assertEqual(ctx.exception.details["field"], "retry")

    def test_bool_is_not_number(self) -> None:
        with self.assertRaises(SkillError):
            check_params(SKILL, {"image_path": "a.png", "retry": True})

    def test_accepts_valid(self) -> None:
        check_params(SKILL, {"image_path": "a.png", "lang": "ch", "retry": 2})


class EnvelopeTest(unittest.TestCase):
    def test_ok_shape(self) -> None:
        env = ok("req_1", "paddleocr", "image_ocr", {"text": "hi"}, 12)
        self.assertTrue(env["success"])
        self.assertIsNone(env["error"])
        self.assertEqual(env["metadata"]["duration_ms"], 12)
        self.assertEqual(env["adapter_id"], "paddleocr")

    def test_fail_shape(self) -> None:
        err = SkillError(Codes.INVALID_INPUT, "bad", {"field": "x"}).to_dict()
        env = fail("req_1", "paddleocr", "image_ocr", err, 3)
        self.assertFalse(env["success"])
        self.assertIsNone(env["data"])
        self.assertEqual(env["error"]["code"], Codes.INVALID_INPUT)


if __name__ == "__main__":
    unittest.main()