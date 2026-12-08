"""端到端测试用的 OCR Adapter（不进 plugin/，不影响用户走查）。"""
from __future__ import annotations

import os
import time
from pathlib import Path

from skillhub_sdk import ImagePath, health, profile, skill, startup

_engine = None
_engine_name = ""
_started = 0.0


@profile(
    name="测试用 OCR",
    description="端到端测试用 adapter",
    version="0.1.0",
    runtime="embedded",
    python="3.11",
)
def _profile():
    """由 SkillHub 写入，请勿删除。"""
    pass


@startup
def load_engine():
    global _engine, _engine_name, _started
    _started = time.perf_counter()
    if os.environ.get("SKILLHUB_TEST_ENGINE", "rapidocr") == "rapidocr":
        from rapidocr import RapidOCR

        _engine = RapidOCR()
        _engine_name = "rapidocr"
    else:
        from paddleocr import PaddleOCR

        _engine = PaddleOCR(lang="ch")
        _engine_name = "paddleocr"


@health
def check():
    return {
        "engine": _engine_name,
        "ready": _engine is not None,
        "load_ms": int((time.perf_counter() - _started) * 1000) if _started else None,
    }


@skill(
    name="图片文字识别",
    description="识别图片中的文字，返回整图文本与逐块结果。",
    category="OCR",
    returns=[
        {"name": "text", "type": "string", "desc": "整图文本，按行以换行符连接"},
        {"name": "blocks", "type": "array", "desc": "逐块结果 [{text, score}]"},
        {"name": "elapsed_ms", "type": "number", "desc": "本次识别耗时（毫秒）"},
    ],
)
def image_ocr(image_path: ImagePath, lang: str = "ch") -> dict:
    """识别本地图片中的文字。

    :param image_path: 待识别的图片绝对路径（png/jpg/bmp/webp）
    :param lang: 语言提示；rapidocr 内置模型时仅透传
    :return: text / blocks / elapsed_ms
    """
    started = time.perf_counter()
    path = str(image_path)
    if not Path(path).is_file():
        raise FileNotFoundError(f"图片不存在：{path}")
    result = _engine(path)
    texts = list(result.txts or [])
    scores = list(result.scores or [])
    return {
        "text": "\n".join(texts),
        "blocks": [{"text": t, "score": float(s)} for t, s in zip(texts, scores)],
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
    }