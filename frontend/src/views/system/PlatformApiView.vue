<script setup lang="ts">
import { ref, computed } from 'vue'
import { cn } from '@/lib/utils'
import PageHeader from '@/components/common/PageHeader.vue'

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

组合 Skill 也支持 \`attachments\`，平台用第一个 step 的 Adapter 落盘。`,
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
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="平台 API" description="SkillHub 提供的 HTTP 接口文档，供 Agent / 外部工具接入。" />

    <div class="grid gap-4 lg:grid-cols-[200px_1fr]">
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

      <!-- 右侧内容 -->
      <div class="rounded-lg border border-border bg-card p-6 min-h-[500px]">
        <div class="prose prose-sm max-w-none whitespace-pre-wrap text-sm leading-relaxed font-mono">
          {{ activeSection.content }}
        </div>
      </div>
    </div>
  </div>
</template>