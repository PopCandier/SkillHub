# SkillHub

本地 AI Skill 管理平台 —— 管理 Adapter / Skill / Environment，把能力同步给 Agent。

## 架构

```
skill-hub/
├── backend/              # Python Controller（管理 Adapter 进程）
│   ├── main.py          # 入口：python backend/main.py
│   ├── src/
│   │   ├── skillhub/    # Controller（扫描/启停/调用/刷新）
│   │   └── skillhub_sdk/ # Adapter SDK（@skill 装饰器 + workspace 工具）
│   └── tools/
│       └── call_skill.py # CLI 一行调用
├── frontend-shadcn/      # Vue 3 + shadcn-vue 前端
│   ├── src/
│   │   ├── views/       # Adapter / Skill / Agent / Environment / 任务记录 / 平台 API
│   │   ├── stores/      # Pinia catalog store
│   │   └── lib/         # backend-api / host-api / agent-api
│   └── server/          # Host API（config CRUD + plugin 脚手架）
├── config/               # 平台配置（Node/Host API 唯一写者）
│   ├── adapters/         # Adapter 记录（名称/环境/skill 快照）
│   ├── environments/     # Python 环境
│   └── skills/           # 组合 Skill 定义
└── plugin/               # Adapter 代码（每个子目录一个 adapter）
```

## 快速开始

### 1. 启动 Controller

```bash
python backend/main.py
# SkillHub Controller  http://127.0.0.1:8300
```

### 2. 启动前端

```bash
cd frontend-shadcn
npm install
npm run dev
# http://127.0.0.1:5173
```

或一键启动（Controller + Vite）：

```bash
cd frontend-shadcn
npm run dev:all
```

### 3. 接入 Adapter

1. 前端 → Adapter → 添加 Adapter（生成 `plugin/<id>/adapter.py` 骨架）
2. 在 `adapter.py` 里写 `@skill` 函数
3. 点「刷新插件实现」→ 平台读取 Skill 元数据

## Adapter 开发

```python
# plugin/my-adapter/adapter.py
from skillhub_sdk import skill, workspace

@skill(
    name="图片文字识别",
    description="识别图片中的文字",
    returns=[{"name": "text", "type": "string"}],
)
def image_ocr(image_path: str, request_id: str = "") -> dict:
    data = workspace.read_input(request_id, image_path)
    # ... 识别逻辑 ...
    out = workspace.new_output(request_id, "result.txt")
    out.write_text("识别结果")
    return {"text": "识别结果"}
```

## Agent 接入

平台提供三个稳定 HTTP 接口（详见前端「平台 API」页面）：

| 接口 | 用途 |
| --- | --- |
| `GET /api/agent/v1/skills` | 获取所有启用 Skill |
| `GET /api/agent/v1/skills/<id>` | 获取 Skill 定义 + Markdown |
| `POST /api/agent/v1/skills/<id>/invoke` | 调用 Skill（支持 base64 附件） |

Agent 同步：前端 → Agent → 选 Agent → 同步 Skill（写入 `~/.claude/skills/` / `~/.dsh/skills/` 等）。

## CLI 调用

```bash
python backend/tools/call_skill.py image_ocr --image D:/photo.png
python backend/tools/call_skill.py custom_card --param "text=Hello"
```

## 技术栈

- **后端**：Python 标准库（http.server），无第三方依赖
- **前端**：Vue 3.5 + TypeScript + Vite 8 + Tailwind 4 + shadcn-vue 2.9
- **数据**：JSON 文件（config/ + data/），无数据库
- **SDK**：skillhub_sdk（装饰器 + workspace 工作区工具）

## License

MIT
