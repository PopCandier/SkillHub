"""@profile AST 解析测试（不导入 adapter，不依赖环境）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from skillhub.controller.manager import read_profile  # noqa: E402


def write_adapter(source: str) -> Path:
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "adapter.py"
    path.write_text(source, encoding="utf-8")
    return path


class ReadProfileTest(unittest.TestCase):
    def test_reads_basic_fields(self) -> None:
        path = write_adapter(
            '''
from skillhub_sdk import profile

@profile(name="OCR", description="识别", version="1.2.0", runtime="embedded", python="3.11")
def _profile():
    pass
'''
        )
        meta = read_profile(path)
        self.assertEqual(meta["name"], "OCR")
        self.assertEqual(meta["version"], "1.2.0")
        self.assertEqual(meta["python"], "3.11")

    def test_missing_profile(self) -> None:
        path = write_adapter(
            '''
def hello():
    return {}
'''
        )
        self.assertEqual(read_profile(path), {})

    def test_syntax_error_is_tolerated(self) -> None:
        path = write_adapter("def broken(:\n")
        self.assertEqual(read_profile(path), {})

    def test_ignores_non_literal_values(self) -> None:
        path = write_adapter(
            '''
from skillhub_sdk import profile

VERSION = "1.0"

@profile(name="OCR", version=VERSION)
def _profile():
    pass
'''
        )
        meta = read_profile(path)
        self.assertEqual(meta["name"], "OCR")
        self.assertNotIn("version", meta)


if __name__ == "__main__":
    unittest.main()