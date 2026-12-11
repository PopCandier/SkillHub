<script setup lang="ts">
/** 新建 Adapter：名称 + 接入方式 → Environment → 创建并打开目录 → 刷新插件实现 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CheckCircle2Icon,
  CheckIcon,
  DownloadIcon,
  FolderOpenIcon,
  GlobeIcon,
  PackageIcon,
  RefreshCwIcon,
  RocketIcon,
  ServerIcon,
  TerminalIcon,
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
import { systemInfo } from '@/lib/backend-api'
import { useSettingsStore } from '@/stores/settings'
import { refreshAdapter, type SkillDiff, type SkillMeta } from '@/lib/backend-api'
import { copyText } from '@/lib/utils'
import { ENVIRONMENT_TYPE_LABEL, RUNTIME_TYPE_LABEL, type RuntimeType } from '@/types'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

/** 模板里直接用索引访问联合类型时 vue-tsc 会误判，这里收敛成 computed */
const runtimeLabel = computed(() => RUNTIME_TYPE_LABEL[form.value.runtimeType])
const visibleSteps = computed(() =>
  steps.filter((s) => s.id !== 2 || needsEnvironment.value),
)
const maxStep = computed(() => visibleSteps.value[visibleSteps.value.length - 1]?.id ?? 1)
const stepCount = computed(() => visibleSteps.value.length)
const visibleIndex = computed(() => {
  const idx = visibleSteps.value.findIndex((s) => s.id === step.value)
  return idx < 0 ? 1 : idx + 1
})

function goAdapters() {
  router.push('/adapters')
}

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

function newApiKey(): string {
  const bytes = new Uint8Array(18)
  crypto.getRandomValues(bytes)
  return 'sk-' + Array.from(bytes).map((b) => b.toString(16).padStart(2, '0')).join('')
}

const form = ref({
  name: '',
  description: '',
  runtimeType: 'embedded' as RuntimeType,
  environmentId: '',
  // web 的两种实现：direct（直连 SDK）| adapter（写 adapter.py）
  integration: 'direct' as 'direct' | 'adapter',
  // Web 接入：主机与端口分开填，默认 http://127.0.0.1:9000
  webHost: '127.0.0.1',
  webPort: '9000',
  prefix: '/skillhub',
  apiKey: newApiKey(),
})

/** 本地 Web / 外部 Web（用户可见的分类） */
const isWeb = computed(
  () => form.value.runtimeType === 'web_service' || form.value.runtimeType === 'external_api',
)

/** 只有本地 Web 提供两种实现；外部 Web 只能用 adapter 代理 */
const canChooseIntegration = computed(() => form.value.runtimeType === 'web_service')

/** 直连 SDK：平台只连接，不起进程 */
const isDirectWeb = computed(() => isWeb.value && form.value.integration === 'direct')

/** adapter 代理：需要 Environment + plugin 目录 */
const isAdapter = computed(() => !isWeb.value || !isDirectWeb.value)

/** 需要选择 Environment：local_script 和直连 Web 都不需要 */
const needsEnvironment = computed(
  () => isAdapter.value && form.value.runtimeType !== 'local_script',
)

function pickRuntime(type: RuntimeType) {
  form.value.runtimeType = type
  // 外部 Web 固定走 adapter；本地 Web 默认直连
  form.value.integration = type === 'external_api' ? 'adapter' : 'direct'
}

const sdkDownloadUrl = '/api/backend/sdk/web'

/** 由主机 + 端口拼出 Base URL */
const webBaseUrl = computed(() => {
  const host = form.value.webHost.trim() || '127.0.0.1'
  const port = form.value.webPort.trim()
  return port ? `http://${host}:${port}` : `http://${host}`
})

function normalizePrefix(value: string): string {
  const trimmed = (value || '').trim()
  if (!trimmed) return '/skillhub'
  return '/' + trimmed.replace(/^\/+/, '').replace(/\/+$/, '')
}

async function copyApiKey() {
  await copyText(form.value.apiKey)
  toast.success('已复制 API Key')
}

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
  if (target === 2) {
    if (isDirectWeb.value) {
      if (!form.value.webHost.trim()) e.webHost = '请填写主机'
      if (!/^\d+$/.test(form.value.webPort.trim())) e.webPort = '端口需为数字'
      if (!normalizePrefix(form.value.prefix)) e.prefix = 'Prefix 不能为空'
      if (!form.value.apiKey.trim()) e.apiKey = 'API Key 不能为空'
    } else if (needsEnvironment.value && !form.value.environmentId) {
      e.environmentId = '请选择 Environment'
    }
  }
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
  const ids = visibleSteps.value.map((s) => s.id)
  const idx = ids.indexOf(step.value)
  if (idx >= 0 && idx < ids.length - 1) step.value = ids[idx + 1]
}

function prev() {
  const ids = visibleSteps.value.map((s) => s.id)
  const idx = ids.indexOf(step.value)
  if (idx > 0) step.value = ids[idx - 1]
}

/* ───────────────────────── 创建 ───────────────────────── */

interface CreatedAdapter {
  id: string
  dir: string
  skills: SkillMeta[]
  syncedAt: string
}

const appSettings = useSettingsStore()

/** 新建 Adapter 的运行参数：取自「系统设置 → 运行默认值」 */
const defaultLimits = computed(() => ({
  idleTimeoutSeconds: appSettings.settings.idleTimeoutSeconds || 600,
  requestTimeoutSeconds: appSettings.settings.defaultTimeoutSeconds || 120,
  maxConcurrency: appSettings.settings.maxConcurrency || 1,
}))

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

  const name = form.value.name.trim()
  if (catalog.adapters.some((a) => a.id === name)) {
    step.value = 1
    errors.value = { ...errors.value, name: `该名称已存在（${name}），请换一个` }
    toast.error('名称重复', { description: `Adapter ${name} 已存在` })
    return
  }

  submitting.value = true
  const now = new Date().toISOString()

  // 工作区配额：取系统设置里的默认值（只影响本次新建）
  let workspaceQuotaMb = 0
  try {
    workspaceQuotaMb = (await systemInfo()).platform?.workspaceQuotaMb ?? 0
  } catch {
    /* Controller 离线时默认不限制 */
  }

  // ── 直连 Web：只写平台记录，不生成 plugin 目录 ──
  if (isDirectWeb.value) {
    const record = {
      schema_version: 2,
      id: name,
      name,
      description: form.value.description.trim(),
      runtimeType: form.value.runtimeType,
      environmentId: '',
      integration: 'direct',
      baseUrl: webBaseUrl.value,
      prefix: normalizePrefix(form.value.prefix),
      apiKey: form.value.apiKey.trim(),
      version: '1.0.0',
      projectPath: '',
      skills: [],
      syncedAt: '',
      limits: defaultLimits.value,
      createdAt: now,
      updatedAt: now,
    }
    const saved = await writeConfig('adapters', name, record)
    submitting.value = false
    if (!saved) {
      toast.error('创建失败', { description: '写入 config/adapters 失败' })
      return
    }
    created.value = { id: name, dir: '', skills: [], syncedAt: '' }
    await catalog.loadAll()
    toast.success('Web 接入已创建', {
      description: '按右侧指引把 SDK 接入你的服务，然后在下方点「刷新」拉取 Skill',
    })
    return
  }

  // ── SDK 接入（embedded / 未来的 cli）：生成 plugin 目录 ──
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
  if (!scaffold.hint?.ok) {
    toast.warning('SDK 提示副本未生成', {
      description: scaffold.hint?.error || 'IDE 补全可能标红，可稍后点「更新 Adapter」重试',
    })
  }
  if (scaffold.existed) {
    submitting.value = false
    toast.error('目录已存在', {
      description: `plugin/${name} 下已经有 adapter.py，请换个名称或先删除旧目录`,
    })
    return
  }

  const record = {
    schema_version: 2,
    id: name,
    name,
    description: form.value.description.trim(),
    runtimeType: form.value.runtimeType,
    integration: isWeb.value ? 'adapter' : 'adapter',
    environmentId: form.value.environmentId,
    version: '1.0.0',
    projectPath: `plugin/${name}`,
    skills: [],
    syncedAt: '',
    workspaceQuotaMb,
    createdAt: now,
    updatedAt: now,
  }
  const saved = await writeConfig('adapters', name, record)
  if (!saved) {
    submitting.value = false
    toast.error('创建失败', { description: '写入 config/adapters 失败' })
    return
  }

  await openFolder(`plugin/${name}`)

  created.value = { id: name, dir: `plugin/${name}`, skills: [], syncedAt: '' }
  submitting.value = false
  await catalog.loadAll()

  toast.success('Adapter 已创建', {
    description: isWeb.value
      ? `已生成 ${scaffold.dir}/adapter.py：用 @skill(http=...) 调用你的 Web 服务，写完点「刷新插件实现」`
      : `已生成 ${scaffold.dir}/adapter.py 并打开目录，写完后点「刷新插件实现」`,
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
    const raw = err instanceof Error ? err.message : String(err)
    // 只有网络层失败才提示 Controller；401/400 等是服务本身的问题
    const network = /failed to fetch|networkerror|load failed|aborted|econnrefused|10061/i.test(raw)
    toast.error('刷新失败', {
      description: network ? `${raw}（确认已启动 Controller：python backend/main.py）` : raw,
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
    <PageHeader
      title="新建 Adapter"
      description="填写名称并选择接入方式，再绑定运行环境。"
      :back="true"
    />

    <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
      <ol class="flex flex-nowrap items-center gap-1.5 whitespace-nowrap">
        <li v-for="(s, i) in visibleSteps" :key="s.id" class="flex items-center gap-1.5">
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
          <span v-if="i < visibleSteps.length - 1" class="mx-1 inline-block h-px w-8 shrink-0 bg-border" />
        </li>
      </ol>
      <span class="text-xs text-muted-foreground">第 {{ visibleIndex }} / {{ stepCount }} 步</span>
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
              @click="pickRuntime(opt.type)"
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

    <!-- 第 2 步：实现方式（仅本地 Web 可选） -->
    <FormSection
      v-if="step === 2 && canChooseIntegration"
      title="实现方式"
      description="本地 Web 有两种接法：直连（服务端装 SDK）或写 Adapter 代理（不改你的服务）。"
    >
      <div class="grid gap-2 sm:grid-cols-2">
        <button
          type="button"
          :class="[
            'flex flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors',
            form.integration === 'direct'
              ? 'border-primary bg-primary/5 ring-1 ring-primary'
              : 'border-border hover:bg-muted/50',
          ]"
          @click="form.integration = 'direct'"
        >
          <span class="text-sm font-medium">直连 SDK</span>
          <span class="text-xs text-muted-foreground">
            在服务端嵌入 SkillHub SDK，平台直接读 /skills、调 /invoke；少一个进程
          </span>
        </button>
        <button
          type="button"
          :class="[
            'flex flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors',
            form.integration === 'adapter'
              ? 'border-primary bg-primary/5 ring-1 ring-primary'
              : 'border-border hover:bg-muted/50',
          ]"
          @click="form.integration = 'adapter'"
        >
          <span class="text-sm font-medium">写 Adapter 代理</span>
          <span class="text-xs text-muted-foreground">
            不改你的服务：在 adapter.py 里用 @skill(http=...) 转发请求，平台管理进程
          </span>
        </button>
      </div>
      <p v-if="form.integration === 'adapter'" class="mt-3 text-xs text-muted-foreground">
        接下来选择 Environment，平台会生成 adapter.py 供你填写 HTTP 配置。
      </p>
    </FormSection>

    <!-- 外部 Web 提示 -->
    <div
      v-if="step === 2 && form.runtimeType === 'external_api'"
      class="rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground"
    >
      外部 Web 服务无法改造，统一用「写 Adapter 代理」：在 adapter.py 里用
      <code class="font-mono">@skill(http=...)</code> 声明并转发请求。
    </div>

    <!-- 第 2 步 -->
    <FormSection
      v-if="step === 2 && needsEnvironment"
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

    <!-- 第 2 步：Web 接入 -->
    <FormSection
      v-if="step === 2 && isDirectWeb"
      title="直连 Web 服务"
      description="平台只连接你已启动的服务，不负责启动它。按下面三步完成接入。"
    >
      <div class="grid gap-4">
        <div class="grid gap-4 sm:grid-cols-3">
          <div class="grid gap-1.5">
            <Label for="web-host">主机 / IP <span class="text-destructive">*</span></Label>
            <Input
              id="web-host"
              v-model="form.webHost"
              class="h-8 font-mono text-xs"
              placeholder="127.0.0.1"
            />
            <p v-if="errors.webHost" class="text-xs text-destructive">{{ errors.webHost }}</p>
            <p v-else class="text-xs text-muted-foreground">本地服务填 127.0.0.1</p>
          </div>
          <div class="grid gap-1.5">
            <Label for="web-port">端口 <span class="text-destructive">*</span></Label>
            <Input
              id="web-port"
              v-model="form.webPort"
              class="h-8 font-mono text-xs"
              placeholder="9000"
            />
            <p v-if="errors.webPort" class="text-xs text-destructive">{{ errors.webPort }}</p>
            <p v-else class="text-xs text-muted-foreground">你的服务监听端口</p>
          </div>
          <div class="grid gap-1.5">
            <Label for="web-prefix">Prefix</Label>
            <Input
              id="web-prefix"
              v-model="form.prefix"
              class="h-8 font-mono text-xs"
              placeholder="/skillhub"
            />
            <p class="text-xs text-muted-foreground">SDK 接口前缀，默认 /skillhub</p>
          </div>
        </div>

        <p class="text-xs text-muted-foreground">
          将生成 Base URL：
          <code class="font-mono text-foreground">{{ webBaseUrl }}{{ normalizePrefix(form.prefix) }}</code>
        </p>

        <div class="grid gap-1.5">
          <Label>API Key <span class="text-destructive">*</span></Label>
          <div class="flex items-center gap-2">
            <Input :model-value="form.apiKey" readonly class="h-8 font-mono text-xs" />
            <Button variant="outline" size="sm" @click="copyApiKey">复制</Button>
            <Button variant="ghost" size="sm" @click="form.apiKey = newApiKey()">重新生成</Button>
          </div>
          <p class="text-xs text-muted-foreground">
            填到你的 <code class="font-mono">SkillHub(api_key=...)</code> 里；平台只在这里显示一次
          </p>
        </div>

        <div class="rounded-lg border border-border bg-muted/30 p-3">
          <p class="text-sm font-medium">接入步骤</p>
          <ol class="mt-2 grid gap-1 text-xs text-muted-foreground">
            <li>
              1. 下载 SDK：
              <a :href="sdkDownloadUrl" class="text-primary hover:underline">skillhub-web-sdk.zip</a>
              （含 skillhub_web.py、README、Flask/FastAPI 示例）
            </li>
            <li>2. 把 skillhub_web.py 放进你的项目，按示例写 @hub.skill</li>
            <li>3. 启动你的服务，然后创建 Adapter 并点「刷新」拉取 Skill</li>
          </ol>
        </div>
      </div>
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
          <dd><Badge variant="secondary">{{ runtimeLabel }}</Badge></dd>
        </div>
        <div class="sm:col-span-2">
          <dt class="text-xs text-muted-foreground">描述</dt>
          <dd>{{ form.description || '—' }}</dd>
        </div>
        <template v-if="isWeb">
          <div>
            <dt class="text-xs text-muted-foreground">实现方式</dt>
            <dd>{{ isDirectWeb ? '直连 SDK' : 'Adapter 代理' }}</dd>
          </div>
          <div v-if="isDirectWeb">
            <dt class="text-xs text-muted-foreground">Base URL</dt>
            <dd class="break-all font-mono text-xs">{{ webBaseUrl }}</dd>
          </div>
          <div v-else>
            <dt class="text-xs text-muted-foreground">插件目录</dt>
            <dd class="font-mono text-xs">plugin/{{ form.name }}</dd>
          </div>
        </template>
        <template v-else>
          <div>
            <dt class="text-xs text-muted-foreground">Environment</dt>
            <dd>{{ selectedEnvironment?.name ?? '—' }}</dd>
          </div>
          <div>
            <dt class="text-xs text-muted-foreground">插件目录</dt>
            <dd class="font-mono text-xs">plugin/{{ form.name }}</dd>
          </div>
        </template>
      </dl>

      <p class="mt-3 rounded-lg bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
        <template v-if="isWeb">
          平台不会启动你的服务；创建后请确保服务已运行，再点「刷新」拉取 Skill。
        </template>
        <template v-else>
          依赖请装在上面的 Environment 里；Adapter 不需要写启动代码，平台负责拉起进程、端口与日志。
        </template>
      </p>

      <div class="mt-4 flex justify-end">
        <Button size="sm" :disabled="submitting" @click="submit">
          <RocketIcon />
          {{ submitting ? '创建中…' : isDirectWeb ? '创建' : '创建并打开目录' }}
        </Button>
      </div>
    </FormSection>

    <!-- 第 3 步：创建后 -->
    <FormSection
      v-if="step === 3 && created"
      title="已创建"
      :description="
        isDirectWeb
          ? '先把 SDK 接入你的服务并启动它，再点「刷新」让平台拉取 Skill。'
          : '在打开的目录里实现 adapter.py，保存后点「刷新插件实现」让平台读取新的 Skill。'
      "
    >
      <div class="flex items-start gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2">
        <CheckCircle2Icon class="mt-0.5 size-4 text-primary" />
        <div class="grid gap-1 text-xs">
          <p v-if="isDirectWeb" class="text-foreground">
            已写入 <span class="font-mono">config/adapters/{{ created.id }}.json</span>：
            <span class="font-mono">{{ webBaseUrl }}{{ normalizePrefix(form.prefix) }}</span>
          </p>
          <p v-else class="text-foreground">
            已生成 <span class="font-mono">{{ created.dir }}/adapter.py</span>，并写入
            <span class="font-mono">config/adapters/{{ created.id }}.json</span>
          </p>
          <p class="text-muted-foreground">
            Controller 未启动时无法刷新：先运行 <span class="font-mono">python backend/main.py</span>
          </p>
        </div>
      </div>

      <div class="mt-3 flex flex-wrap items-center gap-2">
        <Button v-if="!isDirectWeb" variant="outline" size="sm" @click="openProjectDir">
          <FolderOpenIcon />
          打开目录
        </Button>
        <a
          v-if="isDirectWeb"
          :href="sdkDownloadUrl"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-input bg-background px-3 text-sm shadow-sm hover:bg-accent"
        >
          <DownloadIcon class="size-4" />
          下载 SDK
        </a>
        <Button size="sm" :disabled="refreshing" @click="refreshImplementation">
          <RefreshCwIcon :class="refreshing && 'animate-spin'" />
          {{ refreshing ? '读取中…' : isDirectWeb ? '刷新（拉取 Skill）' : '刷新插件实现' }}
        </Button>
        <Button variant="ghost" size="sm" @click="goAdapters">去 Adapter 列表</Button>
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

      <Button v-if="step < maxStep" size="sm" @click="next">
        下一步
        <ArrowRightIcon />
      </Button>
      <span v-else />
    </div>
  </div>
</template>