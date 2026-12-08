"""SDK 提示副本测试：生成内容、运行时不参与执行。"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.hint import generate, sync_gitignore  # noqa: E402


class SdkHintTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.adapter = self.tmp / "my-adapter"
        self.adapter.mkdir()

    def test_generates_stub_files(self) -> None:
        written = generate(self.adapter)
        hint_dir = self.adapter / "skillhub_sdk"
        self.assertTrue(hint_dir.is_dir())
        for name in ("__init__.py", "decorators.py", "protocol.py", "workspace.py", "script.py"):
            self.assertIn(name, written)
            self.assertTrue((hint_dir / name).is_file(), name)
        self.assertTrue((hint_dir / "HINT_VERSION").is_file())

    def test_stub_has_signatures_but_no_implementation(self) -> None:
        generate(self.adapter)
        decorators = (self.adapter / "skillhub_sdk" / "decorators.py").read_text("utf-8")
        self.assertIn("def skill(", decorators)
        self.assertIn("class ImagePath(str):", decorators)
        # 只有声明，没有真实实现
        self.assertNotIn("_build_meta", decorators)
        self.assertIn("...", decorators)

    def test_protocol_enum_values(self) -> None:
        generate(self.adapter)
        protocol = (self.adapter / "skillhub_sdk" / "protocol.py").read_text("utf-8")
        self.assertIn("INVALID_INPUT", protocol)
        self.assertIn("class Codes:", protocol)

    def test_gitignore_added_once(self) -> None:
        sync_gitignore(self.adapter)
        sync_gitignore(self.adapter)
        content = (self.adapter / ".gitignore").read_text("utf-8")
        self.assertEqual(content.count("skillhub_sdk/"), 1)

    def test_runtime_prefers_platform_sdk(self) -> None:
        """adapter 目录 append 到 sys.path 末尾时，平台 SDK 优先。"""
        generate(self.adapter)
        # 故意把副本改坏：如果运行时长到了它就会报错
        (self.adapter / "skillhub_sdk" / "__init__.py").write_text(
            "raise RuntimeError('hint copy should not be imported')\n", encoding="utf-8"
        )

        code = (
            "import sys;"
            f"sys.path.insert(0, {str(ROOT / 'backend' / 'src')!r});"
            f"sys.path.append({str(self.adapter)!r});"
            "import skillhub_sdk;"
            "print(skillhub_sdk.__file__)"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, timeout=60
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(str(ROOT / "backend" / "src" / "skillhub_sdk"), out.stdout)

    def test_runner_appends_adapter_dir(self) -> None:
        source = (ROOT / "backend" / "src" / "skillhub_sdk" / "runner.py").read_text("utf-8")
        self.assertIn("sys.path.append(str(adapter_dir))", source)
        self.assertNotIn("sys.path.insert(0, str(adapter_dir))", source)


if __name__ == "__main__":
    unittest.main()