<script setup lang="ts">
/** 自定义 Agent：创建接入自定义 agent（文件目录或 HTTP API） */
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  FolderOpenIcon,
  Code2Icon,
  SaveIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import PageHeader from '@/components/common/PageHeader.vue'
import { createCustomAgent } from '@/lib/agent-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const name = ref('')
const skillDir = ref('')
const integration = ref<'file' | 'http'>('file')
const creating = ref(false)

const httpExample = `import requests

# 1. 获取可用 skill 列表
resp = requests.get("http://127.0.0.1:8300/api/agent/v1/skills")
skills = resp.json()["skills"]

# 2. 调用某个 skill
result = requests.post(
    "http://127.0.0.1:8300/api/agent/v1/skills/image_ocr/invoke",
    json={"params": {"image_path": "/path/to/image.png"}},
)
print(result.json())`

const httpMdExample = `# SkillHub 接入说明

## 获取 Skill 列表
GET http://127.0.0.1:8300/api/agent/v1/skills

## 调用 Skill
POST http://127.0.0.1:8300/api/agent/v1/skills/{skill_id}/invoke
Content-Type: application/json

请求体：
{"params": { ... }}

## 约束
- 只返回启用的 Skill
- 失败返回标准错误对象，不返回堆栈`

async function doCreate() {
  if (!name.value.trim()) {
    toast.error('请填写 Agent 名称')
    return
  }
  if (integration.value === 'file' && !skillDir.value.trim()) {
    toast.error('请选择 Skill 目录')
    return
  }
  creating.value = true
  try {
    await createCustomAgent({
      name: name.value.trim(),
      skillDir: skillDir.value.trim() || 'data/agents/skills',
      integration: integration.value,
    })
    toast.success('已添加自定义 Agent', { description: name.value.trim() })
    router.push('/agents')
  } catch (err) {
    toast.error('添加失败', { description: String(err) })
  } finally {
    creating.value = false
  }
}

function onPickDir(e: Event) {
  const input = e.target as HTMLInputElement
  const files = input.files
  if (!files?.length) return
  // webkitdirectory: 取第一个文件的 webkitRelativePath 的第一段作为文件夹名
  const relPath = (files[0] as any).webkitRelativePath || ''
  const folderName = relPath.split('/')[0] || ''
  skillDir.value = folderName
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="自定义 Agent" :back="true" description="接入你自己编写的 Agent 或第三方 Agent。" />

    <div class="grid gap-4">
      <!-- 基本信息 -->
      <div class="grid gap-4 rounded-lg border border-border p-4">
        <div class="grid gap-1.5">
          <Label>Agent 名称 *</Label>
          <Input v-model="name" placeholder="例如 my-qq-bot" />
        </div>

        <div class="grid gap-1.5">
          <Label>接入方式</Label>
          <div class="flex gap-2">
            <Button
              :variant="integration === 'file' ? 'default' : 'outline'"
              size="sm"
              @click="integration = 'file'"
            >
              <FolderOpenIcon />
              文件目录
            </Button>
            <Button
              :variant="integration === 'http' ? 'default' : 'outline'"
              size="sm"
              @click="integration = 'http'"
            >
              <Code2Icon />
              HTTP API
            </Button>
          </div>
        </div>

        <!-- 文件目录模式 -->
        <div v-if="integration === 'file'" class="grid gap-1.5">
          <Label>Skill 目录 *</Label>
          <label class="inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border border-input bg-background px-3 text-sm shadow-sm transition-colors hover:bg-accent">
            <input
              type="file"
              webkitdirectory
              directory
              class="hidden"
              @change="onPickDir"
            />
            <FolderOpenIcon class="size-4 text-muted-foreground" />
            <span v-if="!skillDir" class="text-muted-foreground">选择文件夹…</span>
            <span v-else class="truncate">{{ skillDir }}</span>
          </label>
          <p class="text-xs text-muted-foreground">
            平台会把 <code class="font-mono">index.json</code>、<code class="font-mono">&lt;skill_id&gt;.md</code> 写到该目录。
            人设文件（AGENTS.md / CLAUDE.md）写到该目录的**同级目录**。
          </p>
        </div>

        <!-- HTTP API 模式 -->
        <div v-if="integration === 'http'" class="grid gap-2">
          <p class="text-sm text-muted-foreground">
            HTTP 模式：你的 Agent 通过 HTTP 调用平台接口，人设通过 system message 返回。
          </p>
          <div class="rounded-lg bg-muted p-3">
            <p class="text-xs font-medium text-muted-foreground">Python 示例</p>
            <pre class="mt-1 overflow-x-auto rounded border border-border bg-muted p-3 font-mono text-xs text-foreground">{{ httpExample }}</pre>
          </div>
          <div class="rounded-lg bg-muted p-3">
            <p class="text-xs font-medium text-muted-foreground">接入说明（MD）</p>
            <pre class="mt-1 overflow-x-auto rounded border border-border bg-muted p-3 font-mono text-xs text-foreground">{{ httpMdExample }}</pre>
          </div>
        </div>
      </div>

      <!-- 创建按钮 -->
      <div class="flex justify-end">
        <Button size="sm" :disabled="creating" @click="doCreate">
          <SaveIcon />
          {{ creating ? '创建中…' : '创建' }}
        </Button>
      </div>
    </div>
  </div>
</template>