# SkillHub Web 接入 SDK

把已有 Web 项目的接口暴露给 SkillHub，让 Agent 能发现并调用它们。

- **单文件、零依赖**：`skillhub_web.py` 直接放进你的项目即可
- **支持框架**：Flask、FastAPI
- **支持 handler**：同步函数、`async` 函数

---

## 1. 安装

把 `skillhub_web.py` 复制到你的项目根目录（与 `app.py` 同级）。

```
your-project/
├── app.py
├── skillhub_web.py      ← 复制到这里
└── requirements.txt
```

### 依赖

`skillhub_web.py` **本身零依赖**，不需要安装任何包。需要安装的是你项目所用的 Web 框架：

```bash
pip install -r requirements.txt
```

`requirements.txt` 里按方案分组，选一组即可：

| 方案 | 依赖 | 对应示例 |
| --- | --- | --- |
| **A. Flask** | `flask>=3.0` | `examples/flask_app.py` |
| **B. FastAPI** | `fastapi>=0.110`、`uvicorn>=0.29` | `examples/fastapi_app.py` |

用 FastAPI 时，把 `requirements.txt` 里的 `flask` 注释掉，取消 `fastapi` / `uvicorn` 两行。

## 2. 接入（Flask）

先确保已安装 Flask（见上面的依赖说明）。

```python
from flask import Flask
from skillhub_web import SkillHub

app = Flask(__name__)

hub = SkillHub(
    app,
    api_key="sk-xxxxxxxx",            # 平台生成的密钥
    prefix="/skillhub",               # 元数据/调用统一前缀
    service="my-ocr-service",         # 可选，标识你的服务
    workspace_dir="./skillhub-workspace",  # 可选，接收平台传来的附件
)


@hub.skill(
    id="ocr",
    name="图片文字识别",
    description="识别图片中的文字",
    params=[
        {"name": "image_path", "type": "image", "required": True,
         "description": "待识别图片的绝对路径"},
        {"name": "lang", "type": "string", "required": False,
         "default": "ch", "description": "语言，默认 ch"},
    ],
    returns=[
        {"name": "text", "type": "string", "description": "整图文本"},
    ],
)
def ocr(image_path: str, lang: str = "ch"):
    # 你原有的业务逻辑
    return {"text": "识别结果"}


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=9000)
```

## 3. 接入（FastAPI）

先确保已安装 FastAPI 与 uvicorn（见上面的依赖说明）。

```python
import uvicorn
from fastapi import FastAPI
from skillhub_web import SkillHub

app = FastAPI()
hub = SkillHub(app, api_key="sk-xxxxxxxx", prefix="/skillhub")


@hub.skill(
    id="ocr",
    name="图片文字识别",
    description="识别图片中的文字",
    params=[{"name": "image_path", "type": "image", "required": True,
             "description": "待识别图片的绝对路径"}],
    returns=[{"name": "text", "type": "string"}],
)
async def ocr(image_path: str):
    # async handler 原生支持，不会阻塞事件循环
    return {"text": "识别结果"}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=9000)
```

## 4. SDK 暴露的接口

| 接口 | 方法 | 用途 |
| --- | --- | --- |
| `{prefix}/skills` | GET | 列出所有 `@hub.skill` 声明的能力 |
| `{prefix}/health` | GET | 健康检查 |
| `{prefix}/invoke` | POST | 统一调用入口 |

所有接口都需要请求头：

```
X-SkillHub-Key: sk-xxxxxxxx
```

## 5. 协议

### `GET {prefix}/skills`

```json
{
  "schema_version": 1,
  "sdk_version": "0.1.0",
  "service": "my-ocr-service",
  "skills": [
    {
      "id": "ocr",
      "name": "图片文字识别",
      "description": "识别图片中的文字",
      "params": [
        {"name": "image_path", "type": "image", "required": true,
         "default": null, "description": "待识别图片的绝对路径"}
      ],
      "returns": [{"name": "text", "type": "string", "description": "整图文本"}]
    }
  ]
}
```

### `POST {prefix}/invoke`

```json
// 请求
{
  "skill_id": "ocr",
  "request_id": "req_123",
  "params": { "image_path": "D:/photos/a.png" }
}

// 成功
{ "ok": true, "request_id": "req_123", "data": { "text": "..." } }

// 失败
{ "ok": false, "error": {
    "code": "INVALID_INPUT",
    "message": "缺少必填参数：image_path",
    "details": { "missing": [{"name": "image_path", "type": "image",
                              "description": "待识别图片的绝对路径"}] }
} }
```

### 附件（跨机器传文件）

```json
{
  "skill_id": "ocr",
  "params": {},
  "attachments": [
    { "param": "image_path", "filename": "a.png", "data_base64": "iVBORw0..." }
  ]
}
```

SDK 会把文件写到 `workspace_dir/input/<request_id>/a.png`，并把绝对路径填进
`params.image_path`。未配置 `workspace_dir` 时收到附件会返回 `INVALID_INPUT`。

## 6. 参数类型

| type | 说明 |
| --- | --- |
| `string` | 文本 |
| `number` | 数字 |
| `boolean` | 布尔 |
| `object` | JSON 对象 |
| `array` | 数组 |
| `file` | 文件路径 |
| `image` | 图片路径 |

必填参数缺失时，SDK 返回 `INVALID_INPUT`，并在 `details.missing` 里列出缺失项，
平台会把这份列表转给 Agent，由 Agent 向用户询问。

## 7. 在平台侧接入

1. 平台 → Adapter → 添加 Adapter → 选择「本地 Web」或「外部 Web」
2. 填写：
   - **Base URL**：`http://127.0.0.1:9000`
   - **Prefix**：`/skillhub`
   - **API Key**：平台生成，复制到你的 `SkillHub(api_key=...)`
3. 启动你的服务
4. 平台点「刷新」→ 平台拉取 `GET {base}{prefix}/skills`，生成 Skill 列表
5. Agent 调用 → 平台转发到 `POST {base}{prefix}/invoke`

## 8. 常见问题

**Q: 平台刷新报 401**
`X-SkillHub-Key` 与平台配置不一致。检查 `SkillHub(api_key=...)`。

**Q: 刷新报「schema_version 不支持」**
SDK 版本过旧或过新。重新从平台下载 `skillhub_web.py`。

**Q: Flask 里能用 `async def` 吗**
可以，但 SDK 会用 `asyncio.run()` 兜底，会阻塞 worker。建议 Flask 用同步函数，
FastAPI 用 `async def`。

**Q: 我的服务在远程，图片怎么传**
用附件（base64）。平台在跨机器时自动改用 base64，并把 `workspace_dir` 作为落地目录。

---

SDK 版本：`0.1.0`（对应 `schema_version: 1`）