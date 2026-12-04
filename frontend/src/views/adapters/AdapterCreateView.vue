<script setup lang="ts">
/** 新建 Adapter：名称 + 接入方式 → Environment → 创建并打开目录 → 刷新插件实现 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CheckCircle2Icon,
  CheckIcon,
  FolderOpenIcon,
  GlobeIcon,
  PackageIcon,
  RefreshCwIcon,
  RocketIcon,
  ServerIcon,
  TerminalIcon,
  XIcon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/common/PageHeader.vue'
import FormSection from '@/components/common/FormSection.vue'
import SelectField from '@/components/common/SelectField.vue'
import { useCatalogStore } from '@/stores/catalog'
import { openFolder, scaffoldPlugin, writeConfig } from '@/lib/host-api'
import { refreshAdapter, type SkillDiff, type SkillMeta } from '@/lib/backend-api'
import { ENVIRONMENT_TYPE_LABEL, RUNTIME_TYPE_LABEL, type RuntimeType } from '@/types'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

const steps = [
  { id: 1, title: '基本信息' },
  { id: 2, title: 'Environment' },
  { id: 3, title: '创建' },
]

const step = ref(1)
const submitting = ref(false)

interface RuntimeOption {
  type: RuntimeType
  icon: typeof TerminalIcon
  desc: string
}

const runtimeOptions: RuntimeOption[] = [
  { type: 'local_script', icon: TerminalIcon, desc: '本地脚本/命令行调用' },
  { type: 'web_service', icon: ServerIcon, desc: '本地 Web 服务' },
  { type: 'external_api', icon: GlobeIcon, desc: '外部已运行的服务' },
  { type: 'embedded', icon: PackageIcon, desc: '进程内导入库调用' },
]

const form = ref({
  name: '',
  description: '',
  runtimeType: 'embedded' as RuntimeType,
  environmentId: '',
})

const errors = ref<Record<string, string>>({})

const environmentOptions = computed(() =>
  catalog.environments.map((e) => ({
    label: `${e.name}（${ENVIRONMENT_TYPE_LABEL[e.type]} · Python ${e.pythonVersion}）`,
    value: e.id,
  })),
)

const selectedEnvironment = computed(() =>
  form.value.environmentId ? catalog.environmentById(form.value.environmentId) : undefined,
)

function stepErrors(target: number): Record<string, string> {
  const e: Record<string, string> = {}
  if (target === 1) {
    const name = form.value.name.trim()
    if (!name) e.name = '请填写 Adapter 名称'
    else if (!/^[a-z][a-z0-9-]*$/.test(name))
      e.name = '名称需为小写字母开头，仅含小写字母、数字和连字符'
    else if (catalog.adapters.some((a) => a.id === name))
      e.name = `该名称已存在（目录 plugin/${name}）`
  }
  if (target === 2 && !form.value.environmentId) e.environmentId = '请选择 Environment'
  return e
}

function applyStepValidation(target: number): boolean {
  const found = stepErrors(target)
  const next = { ...errors.value }
  if (target === 1) delete next.name
  if (target === 2) delete next.environmentId
  Object.assign(next, found)
  errors.value = next
  return Object.keys(found).length === 0
}

function next() {
  if (!applyStepValidation(step.value)) {
    const first = Object.keys(stepErrors(step.value))[0]
    toast.error('请检查表单填写', { description: errors.value[first] })
    return
  }
  if (step.value < steps.length) step.value += 1
}

function prev() {
  if (step.value > 1) step.value -= 1
}

/* ───────────────────────── 创建 ───────────────────────── */

interface CreatedAdapter {
  id: string
  dir: string
  skills: SkillMeta[]
  syncedAt: string
}

const created = ref<CreatedAdapter | null>(null)
const refreshing = ref(false)

async function submit() {
  if (created.value) return
  for (const target of [1, 2]) {
    if (!applyStepValidation(target)) {
      step.value = target
      const first = Object.keys(stepErrors(target))[0]
      toast.error('请检查表单填写', { description: errors.value[first] })
      return
    }
  }

  submitting.value = true
  const name = form.value.name.trim()
  const now = new Date().toISOString()

  // 1) 生成 plugin/<name>/adapter.py（只这一个文件，含 @profile）
  const profile = {
    name,
    description: form.value.description.trim(),
    version: '1.0.0',
    runtime: form.value.runtimeType,
    python: selectedEnvironment.value?.pythonVersion || '',
  }
  const scaffold = await scaffoldPlugin(name, profile)
  if (!scaffold?.ok) {
    submitting.value = false
    toast.error('创建失败', { description: '无法生成 plugin 目录，请确认 Host API 可用' })
    return
  }
  if (scaffold.existed) {
    submitting.value = false
    toast.error('目录已存在', {
      description: `plugin/${name} 下已经有 adapter.py，请换个名称或先删除旧目录`,
    })
    return
  }

  // 2) 写平台记录（Node 是 config 的唯一写者）
  const record = {
    schema_version: 2,
    id: name,
    name,
    description: form.value.description.trim(),
    runtimeType: form.value.runtimeType,
    environmentId: form.value.environmentId,
    version: '1.0.0',
    projectPath: `plugin/${name}`,
    skills: [],
    syncedAt: '',
    createdAt: now,
    updatedAt: now,
  }
  const saved = await writeConfig('adapters', name, record)
  if (!saved) {
    submitting.value = false
    toast.error('创建失败', { description: '写入 config/adapters 失败' })
    return
  }

  // 3) 打开目录，让用户开始写代码
  await openFolder(`plugin/${name}`)

  created.value = { id: name, dir: `plugin/${name}`, skills: [], syncedAt: '' }
  submitting.value = false
  await catalog.loadAll()

  toast.success('Adapter 已创建', {
    description: `已生成 ${scaffold.dir}/adapter.py 并打开目录，写完后点「刷新插件实现」`,
  })
}

/* ───────────────────────── 刷新插件实现 ───────────────────────── */

function describeDiff(diff: SkillDiff, total: number): { title: string; description: string } {
  const parts: string[] = []
  if (diff.added.length) parts.push(`新增 ${diff.added.length} 个（${diff.added.join('、')}）`)
  if (diff.changed.length) parts.push(`修改 ${diff.changed.length} 个（${diff.changed.join('、')}）`)
  if (diff.removed.length) parts.push(`移除 ${diff.removed.length} 个（${diff.removed.join('、')}）`)

  if (!parts.length) {
    return { title: '无更新', description: `${total} 个 Skill 与上次一致` }
  }
  return { title: '已更新', description: parts.join('；') }
}

async function refreshImplementation() {
  if (!created.value || refreshing.value) return
  refreshing.value = true
  try {
    const result = await refreshAdapter(created.value.id)
    created.value.skills = result.skills
    created.value.syncedAt = result.syncedAt

    // 把最新 Skill 快照写回平台记录（Node 唯一写者）
    await catalog.saveSkillsSnapshot(created.value.id, result.skills, result.syncedAt)

    const { title, description } = describeDiff(result.diff, result.skills.length)
    toast.success(title, { description })
  } catch (err) {
    toast.error('刷新失败', {
      description:
        (err instanceof Error ? err.message : String(err)) +
        '（确认已启动 Controller：python backend/main.py）',
    })
  } finally {
    refreshing.value = false
  }
}

async function openProjectDir() {
  if (!created.value) return
  await openFolder(created.value.dir)
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="新建 Adapter" description="填写名称并选择接入方式，再绑定运行环境。">
      <template #actions>
        <Button variant="outline" size="sm" @click="router.push('/adapters')">
          <XIcon />
          取消
        </Button>
      </template>
    </PageHeader>

    <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
      <ol class="flex flex-nowrap items-center gap-1.5 whitespace-nowrap">
        <li v-for="(s, i) in steps" :key="s.id" class="flex items-center gap-1.5">
          <span
            :class="[
              'flex size-5 shrink-0 items-center justify-center rounded-full border text-[10px] font-medium',
              step > s.id || created
                ? 'border-primary bg-primary text-primary-foreground'
                : step === s.id
                  ? 'border-primary text-primary'
                  : 'border-border text-muted-foreground',
            ]"
          >
            <CheckIcon v-if="step > s.id" class="size-3" />
            <template v-else>{{ s.id }}</template>
          </span>
          <span :class="['text-sm', step === s.id ? 'font-medium' : 'text-muted-foreground']">
            {{ s.title }}
          </span>
          <span v-if="i < steps.length - 1" class="mx-1 inline-block h-px w-8 shrink-0 bg-border" />
        </li>
      </ol>
      <span class="text-xs text-muted-foreground">第 {{ step }} / {{ steps.length }} 步</span>
    </div>

    <!-- 第 1 步 -->
    <FormSection
      v-if="step === 1"
      title="基本信息"
      description="名称就是目录名，创建后不能修改；接入方式决定平台如何与你的项目通信。"
    >
      <div class="grid gap-4">
        <div class="grid gap-1.5">
          <Label for="adapter-name">名称 <span class="text-destructive">*</span></Label>
          <Input
            id="adapter-name"
            v-model="form.name"
            class="h-9"
            placeholder="例如 image-ocr"
            :aria-invalid="!!errors.name"
          />
          <p class="text-xs text-muted-foreground">
            目录约定：<span class="font-mono">plugin/{{ form.name || '<名称>' }}/adapter.py</span>
          </p>
          <p v-if="errors.name" class="text-xs text-destructive">{{ errors.name }}</p>
        </div>

        <div class="grid gap-1.5">
          <Label>接入方式</Label>
          <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <button
              v-for="opt in runtimeOptions"
              :key="opt.type"
              type="button"
              :class="[
                'flex flex-col items-start gap-1.5 rounded-lg border p-3 text-left transition-colors',
                form.runtimeType === opt.type
                  ? 'border-primary bg-primary/5 ring-1 ring-primary'
                  : 'border-border hover:bg-muted/50',
              ]"
              @click="form.runtimeType = opt.type"
            >
              <component :is="opt.icon" class="size-4" />
              <span class="text-sm font-medium">{{ RUNTIME_TYPE_LABEL[opt.type] }}</span>
              <span class="text-xs text-muted-foreground">{{ opt.desc }}</span>
            </button>
          </div>
        </div>

        <div class="grid gap-1.5">
          <Label for="adapter-desc">描述</Label>
          <Textarea
            id="adapter-desc"
            v-model="form.description"
            :rows="2"
            placeholder="一句话说明这个项目提供什么能力（可选）"
          />
        </div>
      </div>
    </FormSection>

    <!-- 第 2 步 -->
    <FormSection
      v-if="step === 2"
      title="Environment"
      description="选择这个项目使用的 Python 运行环境，可与其它 Adapter 共享。"
    >
      <div class="grid gap-4 sm:grid-cols-2">
        <div class="grid gap-1.5">
          <Label for="adapter-env">运行环境 <span class="text-destructive">*</span></Label>
          <SelectField
            id="adapter-env"
            v-model="form.environmentId"
            :options="environmentOptions"
            placeholder="请选择 Environment"
          />
          <p v-if="errors.environmentId" class="text-xs text-destructive">{{ errors.environmentId }}</p>
        </div>

        <div v-if="selectedEnvironment" class="grid content-start gap-1">
          <p class="text-xs text-muted-foreground">Python {{ selectedEnvironment.pythonVersion }}</p>
          <p class="break-all font-mono text-xs">{{ selectedEnvironment.pythonExecutable }}</p>
          <p class="text-xs text-muted-foreground">
            已被 {{ catalog.environmentUsageCount(selectedEnvironment.id) }} 个 Adapter 使用
          </p>
        </div>
      </div>

      <p class="mt-3 text-xs text-muted-foreground">
        没有合适的环境？<RouterLink to="/environments/create" class="text-primary hover:underline">
          去创建
        </RouterLink>
      </p>
    </FormSection>

    <!-- 第 3 步：创建前 -->
    <FormSection
      v-if="step === 3 && !created"
      title="确认创建"
      description="创建后会生成 plugin/<名称>/adapter.py 并打开目录，你只需要实现这个文件。"
    >
      <dl class="grid gap-3 text-sm sm:grid-cols-2">
        <div>
          <dt class="text-xs text-muted-foreground">名称</dt>
          <dd class="font-medium">{{ form.name }}</dd>
        </div>
        <div>
          <dt class="text-xs text-muted-foreground">接入方式</dt>
          <dd><Badge variant="secondary">{{ RUNTIME_TYPE_LABEL[form.runtimeType] }}</Badge></dd>
        </div>
        <div class="sm:col-span-2">
          <dt class="text-xs text-muted-foreground">描述</dt>
          <dd>{{ form.description || '—' }}</dd>
        </div>
        <div>
          <dt class="text-xs text-muted-foreground">Environment</dt>
          <dd>{{ selectedEnvironment?.name ?? '—' }}</dd>
        </div>
        <div>
          <dt class="text-xs text-muted-foreground">插件目录</dt>
          <dd class="font-mono text-xs">plugin/{{ form.name }}</dd>
        </div>
      </dl>

      <p class="mt-3 rounded-lg bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
        依赖请装在上面的 Environment 里；Adapter 不需要写启动代码，平台负责拉起进程、端口与日志。
      </p>

      <div class="mt-4 flex justify-end">
        <Button size="sm" :disabled="submitting" @click="submit">
          <RocketIcon />
          {{ submitting ? '创建中…' : '创建并打开目录' }}
        </Button>
      </div>
    </FormSection>

    <!-- 第 3 步：创建后 -->
    <FormSection
      v-if="step === 3 && created"
      title="已创建"
      description="在打开的目录里实现 adapter.py，保存后点「刷新插件实现」让平台读取新的 Skill。"
    >
      <div class="flex items-start gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2">
        <CheckCircle2Icon class="mt-0.5 size-4 text-primary" />
        <div class="grid gap-1 text-xs">
          <p class="text-foreground">
            已生成 <span class="font-mono">{{ created.dir }}/adapter.py</span>，并写入
            <span class="font-mono">config/adapters/{{ created.id }}.json</span>
          </p>
          <p class="text-muted-foreground">
            Controller 未启动时无法刷新：先运行 <span class="font-mono">python backend/main.py</span>
          </p>
        </div>
      </div>

      <div class="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" @click="openProjectDir">
          <FolderOpenIcon />
          打开目录
        </Button>
        <Button size="sm" :disabled="refreshing" @click="refreshImplementation">
          <RefreshCwIcon :class="refreshing && 'animate-spin'" />
          {{ refreshing ? '读取中…' : '刷新插件实现' }}
        </Button>
        <Button variant="ghost" size="sm" @click="router.push('/adapters')">去 Adapter 列表</Button>
        <span v-if="created.syncedAt" class="text-xs text-muted-foreground">
          上次同步：{{ new Date(created.syncedAt).toLocaleTimeString() }}
        </span>
      </div>

      <div v-if="created.skills.length" class="mt-4 grid gap-2">
        <p class="text-xs text-muted-foreground">已读取 {{ created.skills.length }} 个 Skill：</p>
        <div class="flex flex-wrap gap-2">
          <Badge v-for="s in created.skills" :key="s.id" variant="secondary">
            {{ s.name }}（{{ s.id }}）
          </Badge>
        </div>
      </div>
    </FormSection>

    <!-- 底部操作 -->
    <div v-if="!created" class="flex items-center justify-between">
      <Button variant="outline" size="sm" :disabled="step === 1 || submitting" @click="prev">
        <ArrowLeftIcon />
        上一步
      </Button>

      <Button v-if="step < steps.length" size="sm" @click="next">
        下一步
        <ArrowRightIcon />
      </Button>
      <span v-else />
    </div>
  </div>
</template>