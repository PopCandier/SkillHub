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

## 功能完成度清单

> 更新于 2026-12-15。`[x]` = 已完成并验证；`[ ]` = 未完成（等待开发 / 未来规划）。

### 已完成

**平台与接入**
- [x] 四层结构：Agent → Skill → Adapter → Environment
- [x] 四种接入方式：Embedded / 本地 Web 直连 / Web 代理（`@skill(http=...)`）/ Local Script
- [x] Adapter 只写 `plugin/<id>/adapter.py`，平台负责进程、端口、并发与日志
- [x] `@profile` 静态解析（不执行代码），拷贝来的项目刷新即可反显
- [x] Environment 解释器解析与依赖检测
- [x] Adapter 启停、健康检查、刷新（含 diff 提示）
- [x] 垃圾站：删除可恢复（`.trash` + 记录快照）
- [x] Adapter 导出 / 导入 zip（排除 workspace、日志、密钥）

**Skill**
- [x] 单点 Skill 元数据由代码定义，平台不可编辑
- [x] Skill 启用 / 禁用、Adapter 与 Skill 启停级联
- [x] 组合 Skill：画布编排、绑定表达式、参数/返回字段
- [x] 组合 Skill 编辑回填（节点、连线、布局坐标持久化）
- [x] 组合结束节点配置生命周期回调（`on_complete` / `on_error`）
- [x] SKILL.md 自动生成

**任务与执行**
- [x] 任务记录按天分文件（`data/tasks/tasks-YYYY-MM-DD.jsonl`），按创建时间归档
- [x] 任务状态机：`pending → running → success / failed / cancelled`
- [x] 同 id 追加、后者覆盖（异步进度可更新）
- [x] 单点 Skill 异步执行（`mode="async"`，仅 embedded / local_script）
- [x] per-adapter FIFO 队列，容量 = `max_concurrency`（界面可改，重启生效）
- [x] 取消三档：排队出队 / 执行中通知 / 强制终止进程
- [x] 协作取消：`ctx.check_cancelled()` + 多个 `@on_cancel`
- [x] 组合任务异步化与步骤进度（`wait=false` + 轮询）
- [x] 组合取消向下传播到当前步骤
- [x] 任务重跑、Controller 重启残留任务标记为中断
- [x] 真实进程日志进任务记录；请求级日志 `logs/<request_id>.log`
- [x] 进程日志按天分文件 `logs/adapter-YYYY-MM-DD.log`
- [x] 日志跟随保留期自动清理
- [x] `ctx` 执行上下文：`res` / `vars` / `is_composite()` / `check_cancelled()`

**工作区**
- [x] 每个 Adapter 独立工作区（`plugin/<id>/workspace`），不可写时降级
- [x] 组合 Skill 独立工作区（`plugin/_composite/<id>/workspace`），删除组合时一并清理
- [x] 工作区浏览、预览（图片/音频/视频/文本/PDF）、上传、多选删除
- [x] 工作区配额与用量提示（超限只告警，不阻断）
- [x] 文件参数统一传绝对路径

**Agent 与 API**
- [x] Agent 同步（Claude Code / OpenCode / Codex / DeepSeek Harness）+ 自定义 Agent
- [x] Agent 调用契约：列表 / 元数据 + Markdown / 调用（支持 base64 附件）
- [x] 异步任务轮询接口 `GET /api/agent/v1/tasks/<id>`
- [x] 设备令牌（`sk-` 派生）与轮换，CORS 限定本机
- [x] 平台 API 页面文档（含异步 / 队列 / 回调 / ctx）

**测试与工程**
- [x] 后端单元测试 151 条
- [x] 前端单元测试 16 条（含 Markdown 高亮、组件引用扫描）
- [x] 端到端测试 24 项断言（真浏览器，自动起服务）
- [x] 代码块语法高亮（浅色 / 深色两套配色）

### 等待开发

- [ ] **真实账号体系**：登录目前是 mock，实际生效的是设备级令牌，多人使用需补
- [ ] **E2E 覆盖异步与取消链路**：现有 24 项未包含异步任务、取消按钮、重跑
- [ ] **Web direct 接入的日志**：直连外部 HTTP 服务没有本地进程，抓不到 stdout/stderr
- [ ] **组合 Skill 的 Agent 介入（checkpoint）**：链路中间的暂停 / 恢复，依赖任务状态机，设计待定
- [ ] **任务存储方案**：JSONL 按天全量读文件，量级上来后换 SQLite / 索引

### 未来规划

- [ ] **远程 Agent**：跨机器接入
- [ ] **MCP 协议接入**：让支持 MCP 的客户端直接发现并调用 Skill
- [ ] **条件步骤 / 分支编排**：组合里按上一步结果走不同分支（不依赖 Agent 介入）
- [ ] **组合 Skill 的并行分支（DAG 执行）**：现在的组合严格串行，每一步都要等上一步返回。
      目标是支持 `A → B 和 C → D` 这类结构：B、C 由同一步派生，各自发出独立的 Skill 请求
      并行执行（等同同时发起两个异步调用），D 等 B、C 中最后一个返回后再启动，
      并能同时拿到两者的结果；等待时间按最后返回的那个计算
- [ ] **历史 `adapter.log` 清理**：旧文件已停止写入，需手动删除或加一次性迁移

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
