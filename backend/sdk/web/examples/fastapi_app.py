"""FastAPI 示例：把接口暴露给 SkillHub（async handler）。

运行：
    pip install fastapi uvicorn
    python fastapi_app.py
    # http://127.0.0.1:9000

平台侧配置：
    Base URL  http://127.0.0.1:9000
    Prefix    /skillhub
    API Key   sk-your-key（与下面 api_key 一致）
"""
import uvicorn
from fastapi import FastAPI

from skillhub_web import SkillHub

app = FastAPI()
hub = SkillHub(
    app,
    api_key="sk-your-key",
    prefix="/skillhub",
    service="fastapi-demo",
    workspace_dir="./skillhub-workspace",
)


@hub.skill(
    id="ocr",
    name="图片文字识别",
    description="识别图片中的文字（示例：返回固定文本）",
    params=[
        {"name": "image_path", "type": "image", "required": True,
         "description": "待识别图片的绝对路径"},
        {"name": "lang", "type": "string", "required": False,
         "default": "ch", "description": "语言，默认 ch"},
    ],
    returns=[{"name": "text", "type": "string", "description": "整图文本"}],
)
async def ocr(image_path: str, lang: str = "ch"):
    # async handler 原生支持，不会阻塞事件循环
    return {"text": f"[{lang}] 识别结果（{image_path}）"}


@hub.skill(
    id="echo",
    name="回显文本",
    description="原样返回传入的文本，用于联调",
    params=[{"name": "text", "type": "string", "required": True,
             "description": "要回显的文本"}],
    returns=[{"name": "text", "type": "string"}],
)
async def echo(text: str):
    return {"text": text}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=9000)