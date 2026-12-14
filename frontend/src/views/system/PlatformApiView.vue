<script setup lang="ts">
import { ref, computed } from 'vue'
import { cn } from '@/lib/utils'
import PageHeader from '@/components/common/PageHeader.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'

interface DocSection {
  id: string
  title: string
  content: string
}

const sections: DocSection[] = [
  {
    id: 'overview',
    title: '概述',
    content: `# 平台 API 概述

SkillHub 提供三个稳定的 HTTP 接口，供 Agent / 外部工具调用 Skill。

所有接口仅监听 \`127.0.0.1\`，无需鉴权（本地单用户）。

\`\`\`http
POST http://127.0.0.1:8300/api/agent/v1/skills/<skill_id>/invoke
\`\`\`

| 接口 | 方法 | 用途 |
| --- | --- | --- |
| \`/api/agent/v1/skills\` | GET | 获取所有启用的 Skill 列表 |
| \`/api/agent/v1/skills/<id>\` | GET | 获取单个 Skill 的元数据 + Markdown |
| \`/api/agent/v1/skills/<id>/invoke\` | POST | 调用 Skill（自动找 Adapter，支持 base64 附件） |

## 响应格式

成功：
\`\`\`json
{ "ok": true, "request_id": "req_xxx", "data": { ... } }
\`\`\`

失败：
\`\`\`json
{ "ok": false, "error": { "code": "INVALID_INPUT", "message": "缺少必填参数：image_path", "details": { "missing": [...] } } }
\`\`\`
`,
  },
  {
    id: 'list-skills',
    title: '获取 Skill 列表',
    content: `# GET /api/agent/v1/skills

获取当前所有启用的 Skill（含单点 + 组合）。

## 请求

\`\`\`http
GET http://127.0.0.1:8300/api/agent/v1/skills
\`\`\`

无参数。

## 响应

\`\`\`json
{
  "ok": true,
  "controller": "http://127.0.0.1:8300",
  "skills": [
    {
      "id": "image_ocr",
      "name": "图片文字识别",
      "description": "识别图片中的文字",
      "file": "image_ocr.md",
      "adapter": "image-ocr",
      "params": [
        { "name": "image_path", "type": "image", "required": true, "description": "待识别的图片绝对路径" },
        { "name": "lang", "type": "string", "required": false, "default": "ch", "description": "语言提示" }
      ],
      "returns": [
        { "name": "text", "type": "string" },
        { "name": "blocks", "type": "array" }
      ]
    }
  ]
}
\`\`\`

## 用途

Agent 启动时调用一次，缓存 Skill 列表。匹配到目标 Skill 后，再读 \`<id>.md\` 拿完整定义。`,
  },
  {
    id: 'get-skill',
    title: '获取 Skill 定义',
    content: `# GET /api/agent/v1/skills/<skill_id>

获取单个 Skill 的元数据 + 完整 Markdown 定义。

## 请求

\`\`\`http
GET http://127.0.0.1:8300/api/agent/v1/skills/image_ocr
\`\`\`

## 响应

\`\`\`json
{
  "ok": true,
  "skill": { ... 元数据 ... },
  "markdown": "# 图片文字识别\\n\\n> 由 SkillHub 自动生成...\\n\\n## 参数\\n\\n| 参数 | 类型 | 必填 | ... |\\n..."
}
\`\`\`

## 用途

Agent 匹配到 Skill 后调用，拿参数表 + 调用方式 + 约束。`,
  },
  {
    id: 'invoke',
    title: '调用 Skill',
    content: `# POST /api/agent/v1/skills/<skill_id>/invoke

调用 Skill，平台自动启动 Adapter 进程、注入 request_id、支持 base64 附件。

## 请求

\`\`\`http
POST http://127.0.0.1:8300/api/agent/v1/skills/image_ocr/invoke
Content-Type: application/json
\`\`\`

### 简单调用（路径参数）

\`\`\`json
{
  "params": {
    "image_path": "D:/photos/photo.png",
    "lang": "ch"
  }
}
\`\`\`

### 带附件调用（base64，免手工拷贝）

\`\`\`json
{
  "params": {},
  "attachments": [
    {
      "param": "image_path",
      "filename": "photo.png",
      "data_base64": "iVBORw0KGgo..."
    }
  ]
}
\`\`\`

平台自动：
1. 按 \`param\` 字段把 base64 落成文件到 \`workspace/input/<request_id>/photo.png\`
2. 把绝对路径填进 \`params.image_path\`
3. 注入 \`request_id\`（skill 可用它定位工作区）

## 响应

\`\`\`json
{
  "ok": true,
  "request_id": "req_1796372049515",
  "data": {
    "text": "识别出的文字...",
    "blocks": [{ "text": "...", "score": 0.99 }]
  }
}
\`\`\`

## 必填参数缺失

\`\`\`json
{
  "ok": false,
  "error": {
    "code": "INVALID_INPUT",
    "message": "缺少必填参数：image_path、title",
    "details": {
      "missing": [
        { "name": "image_path", "type": "image", "description": "待识别的图片绝对路径" },
        { "name": "title", "type": "string", "description": "卡片标题" }
      ]
    }
  }
}
\`\`\`

Agent 拿到 \`missing\` 列表后，直接列给用户："请提供 image_path（图片路径）和 title（卡片标题）"。`,
  },
  {
    id: 'workspace',
    title: '工作区读写',
    content: `# 工作区约定

每个 Adapter 有独立工作区：

\`\`\`
plugin/<adapter_id>/workspace/
├── input/<request_id>/   ← Agent/用户传入的资源（只读）
├── output/<request_id>/  ← Adapter 产出的资源（Agent 在这里取）
└── logs/                 ← 运行日志
\`\`\`

## Adapter 内使用 SDK

\`\`\`python
from skillhub_sdk import workspace

@skill(name="...")
def my_skill(request_id: str) -> dict:
    # 读输入
    data = workspace.read_input(request_id, "photo.png")
    
    # 写输出（自动建目录、防重名）
    out = workspace.new_output(request_id)  # output/<req>/card-20261204-150000.png
    out.write_text("result")
    
    return {"result_path": str(out)}
\`\`\`

## SDK API

| 方法 | 用途 |
| --- | --- |
| \`workspace.root\` | 工作区根目录 |
| \`workspace.input_path(request_id, filename)\` | 输入文件路径 |
| \`workspace.output_path(request_id, filename)\` | 输出文件路径 |
| \`workspace.read_input(request_id, filename)\` | 读取输入文件 |
| \`workspace.write_output(request_id, filename, data)\` | 写入输出文件 |
| \`workspace.new_output(request_id, prefix)\` | 生成不冲突的输出路径 |
| \`workspace.ensure()\` | 确保目录存在 |

## 降级

若 \`plugin/<id>/workspace\` 不可写（ACL 受限），SDK 自动降级到 \`data/workspace/<id>/\`。`,
  },
  {
    id: 'http-skill',
    title: 'HTTP Skill',
    content: `# HTTP Skill（调用外部 API）

Adapter 里给 \`@skill\` 加一个 \`http=\` 配置，请求由平台代发，**不用写 urllib / requests**。

\`\`\`python
@skill(
    name="查询城市天气",
    description="调用高德天气 API",
    params=[{"name": "city", "type": "string", "required": True, "description": "城市名"}],
    returns=[{"name": "weather", "type": "string"}],
    http={
        "method": "GET",
        "url": "https://restapi.amap.com/v3/weather/weatherInfo",
        "query": {"key": "\${env:AMAP_KEY}", "extensions": "base"},
        "result": {"weather": "lives.0.weather"},
    },
)
def city_weather(city: str): ...
\`\`\`

## 参数放置（in）

| in | 行为 | 默认 |
| --- | --- | --- |
| \`query\` | 参数拼进 query string | GET |
| \`json\` | 参数放进 JSON body | POST |
| \`form\` | form-urlencoded | — |
| \`path\` | 替换 URL 里的 \`{name}\` 占位 | — |

## 固定字段

\`\`\`python
http={
    "method": "POST",
    "url": "https://api.example.com/v1/chat",
    "in": "json",
    "query": {"version": "2024-01"},            # 固定 query
    "body": {"model": "gpt-4o"},                # 固定 body
    "headers": {"Authorization": "Bearer \${env:TOKEN}"},
    "timeout": 30,
}
\`\`\`

## 两种产出方式（二选一）

### ① result 映射（不写代码）

\`\`\`python
http={..., "result": {"weather": "lives.0.weather", "temp": "lives.0.temperature"}}
def city_weather(city: str): ...
\`\`\`

路径语法：\`a.b.0.c\`（数组用下标），\`$\` 表示整个响应。取不到返回 \`null\`。

### ② response 参数（写代码）

\`\`\`python
http={...}                                  # 不配 result
def city_weather(city: str, response: dict):
    live = response["lives"][0]
    return {"weather": live["weather"], "tip": f"{city} {live['temperature']}°C"}
\`\`\`

平台把上游响应传给函数，**函数返回什么就是什么**。两者同时配置时以代码为准（\`result\` 被忽略）。

## 附件（图片 / 文件）

\`\`\`python
params=[{"name": "image", "type": "image", "required": True}],
http={
    "method": "POST",
    "url": "https://api.example.com/ocr",
    "in": "json",
    "files": {"image": "base64"},       # 读文件 → base64 → 放进 JSON 字段 image
}
\`\`\`

\`\`\`python
http={"in": "form", "files": {"image": "multipart"}}   # multipart/form-data 上传
\`\`\`

参数类型为 \`image\` / \`file\` 时，值是工作区里的文件路径（平台自动落地 Agent 上传的附件）。

## 凭据

用 \`\${env:变量名}\` 引用环境变量：

\`\`\`python
"headers": {"X-Api-Key": "\${env:API_KEY}"}
\`\`\`

- 变量配在 Adapter 绑定的 Environment 里
- 未配置时直接报错，**不会发出空凭据**
- 变量名不会出现在 SKILL.md / Agent 可见的元数据里

## 错误映射

| 上游 | 返回 |
| --- | --- |
| HTTP 4xx | \`INVALID_INPUT\`，带状态码与响应片段 |
| HTTP 5xx | \`EXECUTION_FAILED\` |
| 网络失败 / 超时 | \`EXECUTION_FAILED\` |
`,
  },
  {
    id: 'composite',
    title: '组合 Skill',
    content: `# 组合 Skill

组合 Skill 由平台编排：定义 steps 顺序执行多个单点 Skill，绑定 \`$input\` / \`$steps\`。

## 调用方式

与单点 Skill 完全一致：

\`\`\`http
POST http://127.0.0.1:8300/api/agent/v1/skills/ocr2image/invoke
Content-Type: application/json

{
  "params": {
    "image_path": "D:/photos/photo.png"
  }
}
\`\`\`

平台自动：
1. 补默认值（parameters 里有 defaultValue 但没传的）
2. 按 steps 顺序执行：
   - s0: image_ocr(image_path=..., lang=ch) → data.text
   - s1: custom_card(text=$steps.s0.data.text, title="OCR识别") → data.card_path
3. 返回映射后的 returns：card_path

## 绑定表达式

| 表达式 | 含义 | 例子 |
| --- | --- | --- |
| \`$input.xxx\` | 组合入参 | \`"image_path": "$input.image_path"\` |
| \`$steps.s0.data.text\` | 上一步输出 | \`"text": "$steps.s0.data.text"\` |
| 字面量 | 固定值 | \`"title": "OCR识别文字"\` |

## 附件

组合 Skill 也支持 \`attachments\`，平台落到组合自己的工作区
\`plugin/_composite/<skill-id>/workspace/input/<request_id>/\`（不是某个步骤的 Adapter 工作区）。

## 任务轨迹

每次组合调用只落一条组合任务（\`type: composite\`），\`steps\` 记录每一步的
skill / 子任务 id / 状态 / 耗时；各步骤的日志留在对应子任务里，按 \`taskId\` 关联，
任务详情页会把它们汇总展示。失败也会落盘。`,
  },
  {
    id: 'async',
    title: '异步任务、队列与回调',
    content: `# 异步任务、队列与回调

> 推荐：可能耗时较长的能力都写成异步（\`mode="async"\`）并声明 \`cancellable=True\`，
> 运行时默认仍是同步，只有声明了才走异步。

## 在代码里声明

\`\`\`python
from skillhub_sdk import skill, on_complete, on_cancel, on_error

@skill(description="慢任务", mode="async", cancellable=True)
def slow_task(seconds: int = 10, ctx=None) -> dict:
    """:param seconds: 运行秒数"""
    started = time.time()
    while time.time() - started < seconds:
        time.sleep(0.2)
        ctx.check_cancelled()      # 被取消时抛 Cancelled，函数立刻退出
    return {"elapsed": round(time.time() - started, 2)}

@on_complete("slow_task")
def after(ctx):
    print(ctx.request_id, ctx.res, ctx.is_composite())
\`\`\`

| 参数 | 含义 |
| --- | --- |
| \`mode="async"\` | 调用立即返回 task_id，后台执行（仅 embedded / local_script 生效） |
| \`cancellable=True\` | 声明已实现 \`ctx.check_cancelled()\` 检查点，平台可做协作取消 |
| \`queue_enabled=False\` | 队列满时直接拒绝，而不是排队 |

## 调用与轮询

\`\`\`http
POST /api/backend/skills/slow_task/invoke
{"adapter_id": "demo", "params": {"seconds": 10}}

→ {"ok": true, "async": true, "task_id": "req_...", "task": {...}}
\`\`\`

\`\`\`http
GET /api/agent/v1/tasks/req_...        （需 X-SkillHub-Token）
→ {"status": "running | success | failed | cancelled", "data": ..., "steps": [...]}
\`\`\`

## 取消与重跑

\`\`\`http
POST /api/backend/tasks/<task_id>/cancel     {"force": false}
POST /api/backend/tasks/<task_id>/retry
\`\`\`

取消分三档：
1. 还在排队 → 直接出队，不执行
2. 执行中 → 置取消标记并通知 adapter；skill 在 \`check_cancelled()\` 处退出
3. \`force: true\` → 终止该 Adapter 进程（其上**所有**正在执行的请求都会失败）

被取消的任务仍保留已产出的 data，状态记为 \`cancelled\`。

## 队列

\`\`\`http
GET /api/backend/queue
→ {"queues": {"image-ocr": {"limit": 1, "running": 1, "waiting": ["req_..."]}}}
\`\`\`

同一 Adapter 的请求按 FIFO 排队，容量 = Adapter「运行配置」里的**并发上限**（重启 Adapter 生效）。
\`max_concurrency\` 调高后，多个 Skill 共享这些槽位；Skill 自己的 \`max_concurrency\` 限制它最多占几个槽。

## 回调

| 装饰器 | 时机 |
| --- | --- |
| \`@on_complete("skill_id")\` | 执行成功 |
| \`@on_error("skill_id")\` | 执行失败 |
| \`@on_cancel("skill_id")\` | 被执行中取消 |

- 同一个 Skill 可以挂**多个**同种回调，按定义顺序**串行**执行
- 首个失败即终止后续（快速失败），失败只记日志，不改变任务结果
- 单个回调默认 30 秒超时

## ctx（执行上下文）

一次执行内有效，随任务创建和销毁，不落盘、不放进返回值。

| 成员 | 说明 |
| --- | --- |
| \`ctx.res\` | 已完成步骤的返回值 \`[{step, skill, data}]\`（组合时由平台累积） |
| \`ctx.vars\` / \`ctx.set\` / \`ctx.get\` | 本次执行的临时便签 |
| \`ctx.result(step_id)\` | 按步骤 id 取返回 |
| \`ctx.is_composite()\` | true = 由组合编排触发 |
| \`ctx.check_cancelled()\` | 取消检查点，被取消时抛 \`Cancelled\` |

Skill 函数只要声明了 \`ctx\` 参数就会自动注入，不需要在元数据里声明，也不会出现在 Agent 可见的参数表里。`,
  },
  {
    id: 'local-script',
    title: 'Local Script',
    content: `# Local Script（调用本地命令行）

Adapter 里用 \`script.run\` 执行本机脚本：占位符替换、编码兜底、超时、退出码检查都由 SDK 处理。

\`\`\`python
from skillhub_sdk import script, skill, startup

@startup
def prepare():
    # 进程启动时执行一次：可注入临时环境变量、校验工具是否存在
    import os
    os.environ["TESSDATA_PREFIX"] = r"D:/tools/tesseract/tessdata"
    if not script.which("tesseract"):
        raise RuntimeError("未找到 tesseract")

@skill(name="本地 OCR", params={"image": "image"},
       returns=[{"name": "text", "type": "string"}])
def run_ocr(image: ImagePath) -> dict:
    result = script.run(
        ["tesseract", "{image}", "stdout", "-l", "chi_sim"],
        params={"image": image},
        timeout=60,
        parse="text",
    )
    return {"text": result["stdout"].strip()}
\`\`\`

## script.run

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| \`cmd\` | 必填 | **命令列表**（不支持字符串） |
| \`params\` | \`{}\` | 替换命令里的 \`{name}\`（单层） |
| \`cwd\` | \`plugin/<id>/workspace\` | 工作目录；相对路径基于它解析 |
| \`env\` | \`None\` | 追加变量，同名覆盖 |
| \`stdin\` | \`None\` | 标准输入 |
| \`timeout\` | \`60\` | 超时秒数 |
| \`parse\` | \`"json"\` | \`json\` / \`text\` / \`lines\` |
| \`check\` | \`True\` | 非零退出码是否抛错 |

返回值：

\`\`\`python
{ "code": 0, "stdout": "...", "stderr": "", "parsed": {...}, "duration_ms": 42 }
\`\`\`

- 非 JSON 输出时 \`parsed\` 为 \`None\`
- 超时 → \`EXECUTION_TIMEOUT\`
- 非零退出码 → \`EXECUTION_FAILED\`（带 stderr 末尾）

## 工作目录

默认 cwd 是该 Adapter 的 workspace 根目录，实际路径：

\`\`\`
plugin/<adapter_id>/workspace
\`\`\`

所以 \`["python", "tools/ocr.py"]\` 会执行
\`plugin/<id>/workspace/tools/ocr.py\`；脚本里写 \`./out/a.txt\` 也会落到这个目录下。

需要其它目录时显式指定：

\`\`\`python
script.run(["python", "D:/projects/ocr/main.py"], cwd="D:/projects/ocr")
\`\`\`

## 环境变量注入

\`@startup\` 在 adapter 进程启动时执行一次，改 \`os.environ\` 后子进程自然继承：

\`\`\`python
@startup
def prepare():
    os.environ["MY_TOOL_HOME"] = r"D:/tools/mytool"
\`\`\`

只对单次调用生效的变量，用 \`script.run(env={...})\`。
`,
  },
  {
    id: 'sdk-hint',
    title: 'SDK 提示副本',
    content: `# SDK 提示副本（IDE 补全）

创建 Adapter 时，平台会在 \`plugin/<id>/skillhub_sdk/\` 生成一份**纯声明的 SDK 副本**：

- 编辑器里 \`from skillhub_sdk import skill\` 不再爆红
- 悬停能看到参数、类型、文档说明
- 可以跳转查阅

## 它不是运行时代码

- 平台把 Adapter 目录**追加**到 \`sys.path\` 末尾，真实 SDK 永远优先
- 副本不参与执行，改了也不影响行为
- 每次「更新 Adapter」会自动重新生成
- 已自动加入 Adapter 的 \`.gitignore\`

## 命令行手动生成

\`\`\`bash
python backend/tools/gen_sdk_hint.py --target plugin/<id>
\`\`\`
`,
  },
  {
    id: 'auth',
    title: '鉴权',
    content: `# 鉴权

除 \`/health\` 外，\`/api/agent/v1/*\` 的所有接口都需要本机令牌：

\`\`\`http
X-SkillHub-Token: sk-xxxxxxxx
\`\`\`

也支持标准写法：

\`\`\`http
Authorization: Bearer sk-xxxxxxxx
\`\`\`

## 令牌从哪来

前端「系统设置 → 设备与授权」可以查看掩码、复制完整令牌或轮换。

- 令牌由本机主密钥（\`data/secret.key\`）派生，**与这台机器绑定**
- 换机器或轮换密钥后，旧令牌立即失效
- 同步 Skill 时，令牌会写进 Agent 人设（\`AGENTS.md\` / \`CLAUDE.md\`）
- CLI \`backend/tools/call_skill.py\` 会���动读取，不需要手填

## 关闭校验（仅调试）

\`\`\`json
// config/platform.json
{ "requireAgentToken": false }
\`\`\`

\`/api/backend/*\`（前端）不校验令牌；\`/api/host/*\` 由本机 Node 服务提供。
`,
  },
  {
    id: 'system',
    title: '系统信息',
    content: `# 系统信息

用于查询**当前部署的这台电脑**的信息、资源占用和正在执行的任务。

| 接口 | 说明 |
| --- | --- |
| \`GET /api/backend/system\` | 机器信息 + CPU / 内存 / 磁盘 / GPU + 任务概览 |
| \`GET /api/backend/tasks/running\` | 正在执行的任务列表 |
| \`GET /api/agent/v1/system\` | Agent 用的别名（同上） |
| \`GET /api/agent/v1/tasks/running\` | Agent 用的别名（同上） |

## GET /system

\`\`\`bash
curl http://127.0.0.1:8300/api/backend/system
\`\`\`

返回：

\`\`\`json
{
  "ok": true,
  "os": {
    "system": "Windows", "release": "11", "machine": "AMD64",
    "hostname": "DESKTOP", "processor": "Intel64 Family 6 ...",
    "python": "3.13.5", "cpuCount": 16
  },
  "cpu": { "usagePct": 32.4, "loadAvg": [0.8, 0.6, 0.5] },
  "memory": { "totalBytes": 17179869184, "usedBytes": 10995116277,
              "availableBytes": 6184752907, "usagePct": 64.0 },
  "disk": { "path": "E:/project", "totalBytes": 512107737088,
            "usedBytes": 378999058432, "freeBytes": 133108678656, "usagePct": 74.0 },
  "gpu": { "name": "RTX 4060", "usagePct": 41.0, "memUsedMb": 3276, "memTotalMb": 8192 },
  "controller": { "pid": 1234, "uptimeSeconds": 720, "version": "0.1.0" },
  "tasks": { "running": 1, "total": 57, "success": 54, "failed": 3 }
}
\`\`\`

说明：

- \`cpu.usagePct\` 为短采样（约 150ms）计算的使用率
- \`memory\` / \`gpu\` 在取不到时为 \`null\`（GPU 需要 \`nvidia-smi\`）
- \`loadAvg\` 仅 Linux / macOS 有
- \`tasks\` 为 Controller 内存中的任务概览

## GET /tasks/running

\`\`\`bash
curl http://127.0.0.1:8300/api/backend/tasks/running
\`\`\`

\`\`\`json
{
  "ok": true,
  "count": 1,
  "tasks": [
    {
      "id": "run_1765260000000_140",
      "adapterId": "image-ocr",
      "skillId": "image_ocr",
      "source": "agent",
      "startedAt": "2026-12-09T16:20:00+08:00",
      "elapsedMs": 1234
    }
  ]
}
\`\`\`

只包含**正在执行**的调用；完成后会进入任务记录（\`/tasks\`）。
`,
  },
  {
    id: 'cli',
    title: 'CLI 一行调用',
    content: `# CLI 调用

\`\`\`bash
# 识别图片
python backend/tools/call_skill.py image_ocr --image D:/photos/a.png

# 生成卡片
python backend/tools/call_skill.py custom_card --param "text=Hello" --param "title=Card"

# 组合 skill（自动串联）
python backend/tools/call_skill.py ocr2image --image D:/photos/a.png

# 输出完整 JSON
python backend/tools/call_skill.py image_ocr --image a.png --json
\`\`\`

参数：
- \`--image\` / \`--file\`：附件（base64 自动上传）
- \`--param key=value\`：额外参数（可多次）
- \`--json\`：输出完整 JSON（默认只输出结果文本）
- \`--controller\`：Controller 地址（默认 http://127.0.0.1:8300）`,
  },
]

const activeId = ref('overview')
const activeSection = computed(() => sections.find((s) => s.id === activeId.value) ?? sections[0])

/** 当前章节的大纲（标题 → 锚点） */
const outline = computed(() => {
  const items: { id: string; level: number; text: string }[] = []
  let idx = 0
  for (const line of activeSection.value.content.split('\n')) {
    const m = line.match(/^(#{1,4})\s+(.*)$/)
    if (m) items.push({ id: `md-h-${idx++}`, level: m[1].length, text: m[2] })
  }
  return items.filter((it) => it.level >= 2)
})

function jumpTo(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="平台 API" description="SkillHub 提供的 HTTP 接口文档，供 Agent / 外部工具接入。" />

    <div class="grid gap-4 lg:grid-cols-[180px_1fr_170px]">
      <!-- 左侧目录 -->
      <nav class="flex flex-col gap-0.5">
        <button
          v-for="s in sections"
          :key="s.id"
          :class="cn(
            'rounded-md px-3 py-1.5 text-left text-sm transition-colors',
            activeId === s.id
              ? 'bg-primary/10 text-primary font-medium'
              : 'text-muted-foreground hover:bg-accent hover:text-foreground',
          )"
          @click="activeId = s.id"
        >
          {{ s.title }}
        </button>
      </nav>

      <!-- 中间内容 -->
      <div class="min-h-[500px] max-h-[calc(100vh-220px)] overflow-y-auto rounded-lg border border-border bg-card p-6">
        <MarkdownView :source="activeSection.content" />
      </div>

      <!-- 右侧大纲 -->
      <aside class="hidden lg:block">
        <div class="sticky top-20 flex flex-col gap-1 border-l border-border pl-3">
          <p class="mb-1 text-xs font-medium text-muted-foreground">大纲</p>
          <button
            v-for="item in outline"
            :key="item.id"
            :class="cn(
              'truncate text-left text-xs transition-colors hover:text-foreground',
              item.level >= 3 ? 'pl-3 text-muted-foreground/80' : 'text-muted-foreground',
            )"
            :title="item.text"
            @click="jumpTo(item.id)"
          >
            {{ item.text }}
          </button>
          <p v-if="!outline.length" class="text-xs text-muted-foreground">—</p>
        </div>
      </aside>
    </div>
  </div>
</template>