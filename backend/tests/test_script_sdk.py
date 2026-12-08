"""script.run（Local Script 助手）测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub_sdk import script  # noqa: E402
from skillhub_sdk.protocol import SkillError  # noqa: E402
from skillhub_sdk.workspace import workspace  # noqa: E402

PY = sys.executable


class ScriptRunTest(unittest.TestCase):
    def test_text_output(self) -> None:
        result = script.run([PY, "-c", "print('hello')"], parse="text")
        self.assertEqual(result["code"], 0)
        self.assertEqual(result["stdout"].strip(), "hello")
        self.assertEqual(result["parsed"].strip(), "hello")
        self.assertIsInstance(result["duration_ms"], int)

    def test_json_parsed(self) -> None:
        result = script.run([PY, "-c", "import json;print(json.dumps({'a': 1}))"])
        self.assertEqual(result["parsed"], {"a": 1})

    def test_non_json_is_none(self) -> None:
        result = script.run([PY, "-c", "print('not json')"])
        self.assertIsNone(result["parsed"])

    def test_lines(self) -> None:
        result = script.run([PY, "-c", "print('a');print('b')"], parse="lines")
        self.assertEqual(result["parsed"], ["a", "b"])

    def test_placeholder(self) -> None:
        result = script.run(
            [PY, "-c", "print('{value}')"],
            params={"value": "注入的值"},
            parse="text",
        )
        self.assertEqual(result["stdout"].strip(), "注入的值")

    def test_env_merged(self) -> None:
        result = script.run(
            [PY, "-c", "import os;print(os.environ['SKILLHUB_TEST_VAR'])"],
            env={"SKILLHUB_TEST_VAR": "abc"},
            parse="text",
        )
        self.assertEqual(result["stdout"].strip(), "abc")

    def test_default_cwd_is_workspace_root(self) -> None:
        result = script.run([PY, "-c", "import os;print(os.getcwd())"], parse="text")
        self.assertEqual(
            Path(result["stdout"].strip()).resolve(), workspace.root.resolve()
        )

    def test_nonzero_exit_raises(self) -> None:
        with self.assertRaises(SkillError) as ctx:
            script.run([PY, "-c", "import sys;sys.stderr.write('boom');sys.exit(3)"])
        self.assertIn("3", str(ctx.exception))
        self.assertIn("boom", str(ctx.exception))

    def test_nonzero_exit_no_check(self) -> None:
        result = script.run([PY, "-c", "import sys;sys.exit(2)"], check=False)
        self.assertEqual(result["code"], 2)

    def test_timeout(self) -> None:
        with self.assertRaises(SkillError) as ctx:
            script.run([PY, "-c", "import time;time.sleep(5)"], timeout=0.5)
        self.assertEqual(ctx.exception.code, "EXECUTION_TIMEOUT")

    def test_missing_executable(self) -> None:
        with self.assertRaises(SkillError) as ctx:
            script.run(["definitely-not-a-real-exe-xyz"])
        self.assertEqual(ctx.exception.code, "INVALID_INPUT")

    def test_rejects_string_cmd(self) -> None:
        with self.assertRaises(SkillError):
            script.run("echo hi")  # type: ignore[arg-type]

    def test_which(self) -> None:
        self.assertIsNotNone(script.which(Path(PY).name))
        self.assertIsNone(script.which("definitely-not-a-real-exe-xyz"))


if __name__ == "__main__":
    unittest.main()