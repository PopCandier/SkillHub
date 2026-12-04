"""装饰器元数据解析单测（不启进程）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from skillhub_sdk.decorators import ImagePath, _build_meta  # noqa: E402
from skillhub_sdk import skill  # noqa: E402


class DocstringParamTest(unittest.TestCase):
    def test_rest_style_params(self) -> None:
        @skill(returns={"text": "string"})
        def image_ocr(image_path: ImagePath, lang: str = "ch") -> dict:
            """识别图片里的文字。

            :param image_path: 待识别的图片路径
            :param lang: 语言提示
            :return: 识别结果
            """
            return {"text": ""}

        meta = _build_meta(image_ocr, returns={"text": "string"})
        self.assertEqual(meta["description"], "识别图片里的文字。")
        params = {p["name"]: p for p in meta["parameters"]}
        self.assertEqual(params["image_path"]["type"], "image")
        self.assertTrue(params["image_path"]["required"])
        self.assertEqual(params["image_path"]["description"], "待识别的图片路径")
        self.assertEqual(params["lang"]["description"], "语言提示")
        self.assertEqual(params["lang"]["default"], "ch")

    def test_google_style_params(self) -> None:
        @skill()
        def detect(image_path: ImagePath) -> dict:
            """检测图片。

            Args:
                image_path (ImagePath): 图片路径
            """
            return {}

        meta = _build_meta(detect)
        param = meta["parameters"][0]
        self.assertEqual(param["description"], "图片路径")
        self.assertEqual(param["type"], "image")

    def test_decorator_params_override_docstring(self) -> None:
        @skill(params={"a": "来自装饰器"})
        def demo(a: str) -> dict:
            """:param a: 来自 docstring"""
            return {}

        meta = _build_meta(demo, params={"a": "来自装饰器"})
        self.assertEqual(meta["parameters"][0]["description"], "来自装饰器")

    def test_summary_ignores_sections(self) -> None:
        @skill()
        def demo(x: int) -> dict:
            """做点事。

            Args:
                x (int): 数量
            """
            return {}

        meta = _build_meta(demo)
        self.assertEqual(meta["description"], "做点事。")
        self.assertEqual(meta["parameters"][0]["type"], "number")


class ReturnsTest(unittest.TestCase):
    def test_returns_list_with_desc(self) -> None:
        def image_ocr(image_path: ImagePath) -> dict:
            return {}

        meta = _build_meta(
            image_ocr,
            returns=[
                {"name": "text", "type": "string", "desc": "OCR 返回的文本内容"},
                {"name": "blocks", "type": "array", "desc": "逐块结果"},
            ],
        )
        self.assertEqual(meta["returns"][0]["description"], "OCR 返回的文本内容")
        self.assertEqual(meta["returns"][1]["type"], "array")

    def test_returns_dict_compatible(self) -> None:
        @skill(returns={"text": "string"})
        def demo() -> dict:
            return {}

        meta = _build_meta(demo, returns={"text": "string"})
        self.assertEqual(meta["returns"], [{"name": "text", "type": "string", "description": ""}])

    def test_returns_default(self) -> None:
        @skill()
        def demo() -> dict:
            return {}

        meta = _build_meta(demo)
        self.assertEqual(meta["returns"][0]["name"], "result")
        self.assertEqual(meta["returns"][0]["type"], "object")


if __name__ == "__main__":
    unittest.main()