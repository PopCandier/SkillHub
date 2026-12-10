# SkillHub

本地 AI Skill 管理平台：用 Adapter 定义能力，用 Skill 描述能力，再把这些能力同步给各种 Agent。

- **无需数据库**：配置用 JSON 文件，任务记录用 JSONL。
- **无需写启动代码**：Adapter 只写 `@skill` 函数，进程、端口、并发与日志都由平台负责。
- **一套契约接入所有 Agent**：SKILL.md、HTTP API 和 MCP（规划中）。

---

## 功能概览

| 模块 | 说明 |
| --- | --- |
| **Adapter** | 一个项目一个目录（`plugin/<id>/adapter.py`），提供若干 Skill |
| **Skill** | 能力的元数据定义（参数、返回值、说明），由代码定义，平台不可编辑 |
| **Environment** | Python 解释器与依赖，可被多个 Adapter 共享 |
| **Agent** | 把启用的 Skill 同步到 Claude Code、OpenCode、Codex、DeepSeek Harness 等 |
| **组合 Skill** | 平台编排多个 Skill（`steps` + 绑定表达式） |
| **任务记录** | 每次调用的参数、结果、耗时与错误 |
| **平台 API** | 供 Agent 与外部工具接入的稳定接口 |

### 四种接入方式

| 接入方式 | 适用场景 | 元数据来源 |
| --- | --- | --- |
| **Embedded** | 在 Adapter 进程内实现能力 | `@skill` 装饰器 |
| **本地 Web（直连）** | 已有 Web 服务，愿意嵌入 SDK | `skillhub_web` 的 `@hub.skill` |
| **本地/外部 Web（代理）** | 已有 Web 服务或第三方 API，不想改代码 | `@skill(http=...)` |
| **Local Script** | 调用本机命令行脚本 | `@skill` 加 `script.run` |

---

## 架构

```
skill-hub/
├── backend/                    # Python Controller
│   ├── main.py                # 入口：python backend/main.py
│   ├── src/
│   │   ├── skillhub/          # Controller（扫描 / 启停 / 调用 / 刷新）
│   │   └── skillhub_sdk/      # Adapter SDK（@skill + workspace + script + http）
│   ├── sdk/web/               # Web 接入 SDK（skillhub_web.py + 示例）
│   ├── tools/                 # call_skill.py / gen_sdk_hint.py / smoke.py
│   └── tests/                 # unittest 测试
├── frontend/                   # Vue 3 + shadcn-vue
│   ├── src/
│   │   ├── views/             # Adapter / Skill / Agent / Environment / 任务 / 平台 API
│   │   ├── stores/            # Pinia catalog store
│   │   └── lib/               # backend-api / host-api / agent-api / markdown
│   └── server/                # Host API（config CRUD + plugin 脚手架）
├── config/                    # 平台配置（Host API 是唯一写者）
│   ├── adapters/              # Adapter 记录（名称 / 环境 / Skill 快照）
│   ├── environments/          # Python 环境
│   └── skills/                # 组合 Skill 定义
└── plugin/                    # Adapter 代码（每个子目录一个 Adapter）
```

数据分工：

- `config/`：由 Node/Host API 写入
- `data/`：由 Python Controller 写入（任务记录、工作区）
- `plugin/`：由用户编写

---

## 快速开始

### 1. 启动 Controller

```bash
python backend/main.py
# SkillHub Controller  http://127.0.0.1:8300
```

### 2. 启动前端

```bash
cd frontend
npm install
npm run dev
# http://127.0.0.1:5173
```

一键启动（Controller + Vite）：

```bash
cd frontend
npm run dev:all
```

### 3. 接入 Adapter

1. 前端 → Adapter → 添加 Adapter，填写名称并选接入方式。
2. 平台生成 `plugin/<id>/adapter.py`（以及 IDE 提示副本）。
3. 实现 `@skill` 函数。
4. 点「更新 Adapter」，平台读取 Skill 元数据。

---

## Adapter 开发

### Embedded（进程内实现）

```python
# plugin/my-adapter/adapter.py
from skillhub_sdk import ImagePath, profile, skill, workspace

@profile(name="my-adapter", description="示例", version="1.0.0", runtime="embedded")
def _profile():
    """由 SkillHub 写入，请勿删除。"""
    pass

@skill(
    name="图片文字识别",
    description="识别图片中的文字",
    returns=[{"name": "text", "type": "string", "desc": "整图文本"}],
)
def image_ocr(image_path: ImagePath, request_id: str = "") -> dict:
    out = workspace.new_output(request_id, "result.txt")
    out.write_text("识别结果")
    return {"text": "识别结果"}
```

### 调用外部 HTTP API

```python
@skill(
    name="查询城市天气",
    params={"city": "string"},
    returns=[{"name": "weather", "type": "string"}],
    http={
        "method": "GET",
        "url": "https://restapi.amap.com/v3/weather/weatherInfo",
        "query": {"key": "${env:AMAP_KEY}", "extensions": "base"},
        "result": {"weather": "lives.0.weather"},
    },
)
def city_weather(city: str):
    ...
```

需要加工响应时，声明 `response` 参数：

```python
@skill(name="查询城市天气", params={"city": "string"},
       http={"method": "GET", "url": "https://restapi.amap.com/v3/weather/weatherInfo",
             "query": {"key": "${env:AMAP_KEY}"}})
def city_weather(city: str, response: dict):
    live = response["lives"][0]
    return {"weather": live["weather"], "tip": f"{city} {live['temperature']}°C"}
```

### 调用本地命令行

```python
@skill(name="本地 OCR", params={"image": "image"})
def run_ocr(image: ImagePath) -> dict:
    from skillhub_sdk import script
    result = script.run(
        ["tesseract", "{image}", "stdout"],
        params={"image": image},
        parse="text",
    )
    return {"text": result["stdout"].strip()}
```

执行时的工作目录默认是该 Adapter 的 workspace 根目录：

```
plugin/<adapter_id>/workspace
```

所以 `["python", "tools/ocr.py"]` 会执行 `plugin/<id>/workspace/tools/ocr.py`。
需要其它目录时显式传 `cwd`：

```python
script.run(["python", "D:/projects/ocr/main.py"], cwd="D:/projects/ocr")
```

`@startup` 适合注入临时环境变量或检查依赖：

```python
@startup
def prepare():
    import os
    os.environ["TESSDATA_PREFIX"] = r"D:/tools/tesseract/tessdata"
```

---

## Agent 接入

平台提供以下稳定 HTTP 接口（详见前端「平台 API」页面）：

| 接口 | 用途 |
| --- | --- |
| `GET /api/agent/v1/skills` | 获取所有启用的 Skill |
| `GET /api/agent/v1/skills/<id>` | 获取 Skill 元数据 + Markdown |
| `POST /api/agent/v1/skills/<id>/invoke` | 调用 Skill（自动找 Adapter，支持 base64 附件） |
| `GET /api/agent/v1/system` | 本机信息、CPU/内存/磁盘/GPU 与任务概览 |
| `GET /api/agent/v1/tasks/running` | 正在执行的任务列表 |

```json
POST /api/agent/v1/skills/image_ocr/invoke
{
  "params": {},
  "attachments": [
    { "param": "image_path", "filename": "a.png", "data_base64": "iVBORw0..." }
  ]
}
```

Agent 同步：前端 → Agent → 选 Agent → 同步 Skill，平台会写入：

| Agent | Skill 目录 | 人设文件 |
| --- | --- | --- |
| Claude Code | `~/.claude/skills/` | `~/.claude/CLAUDE.md` |
| OpenCode | `~/.config/opencode/skill/` | `AGENTS.md` |
| Codex | `~/.agents/skills/` | `AGENTS.md` |
| DeepSeek Harness | `~/.dsh/skills/` | `~/.dsh/AGENTS.md` |

---

## CLI 调用

```bash
python backend/tools/call_skill.py image_ocr --image D:/photo.png
python backend/tools/call_skill.py custom_card --param "text=Hello"
python backend/tools/call_skill.py ocr2image --image D:/photo.png --json
```

---

## Web 接入 SDK

如果已有 Web 服务并想直连（不需要 Adapter 进程），在服务端嵌入 SDK：

```bash
# 平台 → Adapter → 本地 Web → 直连 → 下载 SDK
# 或在 Controller 运行时：
curl -O http://127.0.0.1:8300/api/backend/sdk/web
```

```python
from flask import Flask
from skillhub_web import SkillHub

app = Flask(__name__)
hub = SkillHub(app, api_key="sk-xxxx", prefix="/skillhub")

@hub.skill(id="ocr", name="图片文字识别",
           params=[{"name": "image_path", "type": "image", "required": True}],
           returns=[{"name": "text", "type": "string"}])
def ocr(image_path: str):
    return {"text": "..."}

app.run(host="127.0.0.1", port=9000)
```

SDK 会自动注册 `{prefix}/skills`、`{prefix}/health`、`{prefix}/invoke` 三个接口。

---

## 测试

```bash
python -m unittest discover -s backend/tests   # 单元测试
python backend/tools/smoke.py                 # 全链路 smoke
```

---

## 技术栈

- **后端**：Python 标准库（`http.server`），无第三方依赖
- **前端**：Vue 3.5 + TypeScript + Vite 8 + Tailwind 4 + shadcn-vue 2.9
- **数据**：JSON 文件（`config/` + `data/`），无数据库
- **SDK**：`skillhub_sdk`（装饰器 + workspace + script + http）
- **Web SDK**：`skillhub_web`（单文件、零依赖，Flask / FastAPI）

## License

MIT
